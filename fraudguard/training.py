"""Train, select and test models without crossing temporal boundaries."""
import argparse
import json
import math
from pathlib import Path
import re
from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score, confusion_matrix, fbeta_score, precision_recall_curve,
    precision_score, recall_score, roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from .dataset import (
    DEFAULT_DATA, EXPECTED_FRAUD, EXPECTED_ROWS, FEATURES, OPENML_ID, OPENML_VERSION, SOURCE, digest, retrieve,
)

SEED = 42
MIN_PRECISION = 0.60
LABEL = "Class"
CLOCK = "Time"
MODEL_FILES = {"logistic": "logistic.json", "xgboost": "xgboost.json"}


def read_arff(source: Path) -> pd.DataFrame:
    attributes = []
    rows_to_skip = None
    with source.open(encoding="utf-8") as reader:
        for line_number, line in enumerate(reader, start=1):
            tag = line.strip()
            if tag.casefold().startswith("@attribute"):
                found = re.match(r"""@attribute\s+['"]?([A-Z0-9]+)['"]?\s""", tag, flags=re.IGNORECASE)
                if not found:
                    raise ValueError(f"Invalid ARFF attribute on line {line_number}.")
                attributes.append(found.group(1).casefold())
            if tag.casefold() == "@data":
                rows_to_skip = line_number
                break
    expected = [CLOCK, *FEATURES, LABEL]
    if rows_to_skip is None or attributes != [name.casefold() for name in expected]:
        raise ValueError("OpenML ARFF schema differs from the pinned benchmark.")
    frame = pd.read_csv(source, skiprows=rows_to_skip, names=expected,
                        dtype={LABEL: "string"}, skipinitialspace=True)
    labels = frame[LABEL].str.strip("'\" ")
    if len(frame) != EXPECTED_ROWS or not labels.isin(("0", "1")).all():
        raise ValueError("Unexpected dataset shape or label encoding.")
    frame[LABEL] = labels.astype("int8")
    if frame[LABEL].sum() != EXPECTED_FRAUD or not np.isfinite(frame.to_numpy(dtype=float)).all():
        raise ValueError("Unexpected fraud count or non-finite feature.")
    if (frame["Amount"] < 0).any() or (frame[CLOCK] < 0).any():
        raise ValueError("A transaction amount or clock value is negative.")
    return frame.sort_values(CLOCK, kind="stable", ignore_index=True)


def chronological_split(frame: pd.DataFrame):
    first = frame[CLOCK].iloc[int(len(frame) * 0.60)]
    second = frame[CLOCK].iloc[int(len(frame) * 0.80)]
    train = frame.loc[frame[CLOCK] < first]
    validation = frame.loc[frame[CLOCK].between(first, second, inclusive="left")]
    test = frame.loc[frame[CLOCK] >= second]
    if any(group.empty or group[LABEL].nunique() != 2 for group in (train, validation, test)):
        raise ValueError("Each chronological partition needs both classes.")
    return train, validation, test


def choose_threshold(labels, scores, min_precision=MIN_PRECISION):
    precision, recall, thresholds = precision_recall_curve(labels, scores)
    precision, recall = precision[:-1], recall[:-1]
    eligible = (precision >= min_precision) & (recall > 0)
    if not np.any(eligible):
        raise ValueError("No validation threshold reached the target precision.")
    f2 = 5 * precision * recall / np.maximum(4 * precision + recall, 1e-12)
    best = np.flatnonzero(eligible & (f2 == f2[eligible].max()))[-1]
    return float(thresholds[best])


def metrics(labels, scores, threshold):
    predictions = scores >= threshold
    tn, fp, fn, tp = confusion_matrix(labels, predictions, labels=[0, 1]).ravel()
    return {
        "average_precision": float(average_precision_score(labels, scores)),
        "roc_auc": float(roc_auc_score(labels, scores)),
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "recall": float(recall_score(labels, predictions)),
        "f2": float(fbeta_score(labels, predictions, beta=2, zero_division=0)),
        "true_negative": int(tn), "false_positive": int(fp), "false_negative": int(fn), "true_positive": int(tp),
    }


def points(values: Iterable) -> list:
    return [float(value) for value in values]


def split_details(group):
    return {"rows": len(group), "frauds": int(group[LABEL].sum()),
            "first_second": int(group[CLOCK].min()), "last_second": int(group[CLOCK].max())}


def release(source, output):
    frame = read_arff(source)
    train, validation, test = chronological_split(frame)
    x_train, y_train = train[list(FEATURES)].to_numpy(), train[LABEL].to_numpy()
    x_valid, y_valid = validation[list(FEATURES)].to_numpy(), validation[LABEL].to_numpy()
    x_test, y_test = test[list(FEATURES)].to_numpy(), test[LABEL].to_numpy()
    models = {
        "logistic": make_pipeline(StandardScaler(), LogisticRegression(
            class_weight="balanced", max_iter=1500, random_state=SEED)),
        "xgboost": XGBClassifier(
            n_estimators=200, max_depth=4, learning_rate=0.08, subsample=0.9, colsample_bytree=0.9,
            scale_pos_weight=math.sqrt(float((y_train == 0).sum() / (y_train == 1).sum())),
            eval_metric="aucpr", tree_method="hist", random_state=SEED, n_jobs=3),
    }
    results = {}
    for name, model in models.items():
        model.fit(x_train, y_train)
        scores = model.predict_proba(x_valid)[:, 1]
        threshold = choose_threshold(y_valid, scores)
        test_scores = model.predict_proba(x_test)[:, 1]
        results[name] = {"threshold": threshold, "validation": metrics(y_valid, scores, threshold),
                         "test": metrics(y_test, test_scores, threshold)}
        print(f"{name}: validation AP {results[name]['validation']['average_precision']:.4f}", flush=True)
    selected = max(results, key=lambda key: results[key]["validation"]["average_precision"])

    output.mkdir(parents=True, exist_ok=True)
    fitted = models["logistic"]
    scaler, classifier = fitted["standardscaler"], fitted["logisticregression"]
    (output / MODEL_FILES["logistic"]).write_text(json.dumps({
        "mean": points(scaler.mean_), "scale": points(scaler.scale_), "coef": points(classifier.coef_[0]),
        "intercept": float(classifier.intercept_[0]),
    }, indent=2) + "\n", encoding="utf-8")
    models["xgboost"].save_model(output / MODEL_FILES["xgboost"])

    dataset_sha = digest(source)
    manifest = {
        "dataset": {"source": SOURCE, "openml_id": OPENML_ID, "version": OPENML_VERSION, "sha256": dataset_sha,
                    "rows": len(frame), "frauds": int(frame[LABEL].sum())},
        "features": list(FEATURES),
        "time_splits": {name: split_details(group) for name, group in
                        (("train", train), ("validation", validation), ("test", test))},
        "method": {"seed": SEED, "selection": "maximize validation average precision",
                   "threshold": "maximize validation F2 with precision >= 0.60", "min_precision": MIN_PRECISION},
        "selected": selected, "models": results,
        "artifacts": {name: {"file": filename, "sha256": digest(output / filename)} for name, filename in MODEL_FILES.items()},
        "examples": [
            {"label": "Prototipo habitual" if label == 0 else "Prototipo de la clase positiva",
             "features": {name: float(value) for name, value in
                          train.loc[train[LABEL] == label, list(FEATURES)].median().items()}}
            for label in (0, 1)
        ],
    }
    path = output / "benchmark.json"
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Selected {selected}. Released {path}.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output", type=Path, default=Path("release"))
    args = parser.parse_args()
    release(retrieve(args.data), args.output)


if __name__ == "__main__":
    main()
