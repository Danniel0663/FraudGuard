"""Load a verified model release and score the public benchmark features."""
import json
from pathlib import Path

import numpy as np
from scipy.special import expit
from xgboost import XGBClassifier

from .dataset import FEATURES, digest

RELEASE = Path("release")


class Model:
    def __init__(self, release: Path = RELEASE):
        self.manifest = json.loads((release / "benchmark.json").read_text(encoding="utf-8"))
        if tuple(self.manifest["features"]) != FEATURES:
            raise ValueError("Release feature schema does not match the API schema.")
        self.name = self.manifest["selected"]
        artifact = self.manifest["artifacts"][self.name]
        if self.name not in {"logistic", "xgboost"} or artifact["file"] != self.name + ".json":
            raise ValueError("Invalid release model identifier.")
        path = release / artifact["file"]
        if digest(path) != artifact["sha256"]:
            raise ValueError("Model artifact failed its integrity check.")
        self.version = f"{self.name}-{artifact['sha256'][:12]}"
        self.threshold = float(self.manifest["models"][self.name]["threshold"])
        if not 0 < self.threshold <= 1:
            raise ValueError("Invalid release threshold.")
        if self.name == "xgboost":
            self.booster = XGBClassifier(n_jobs=1)
            self.booster.load_model(path)
        else:
            self.linear = json.loads(path.read_text(encoding="utf-8"))

    def score(self, values):
        matrix = np.asarray([values], dtype=np.float64)
        if self.name == "xgboost":
            score = float(self.booster.predict_proba(matrix)[0, 1])
        else:
            fitted = self.linear
            normalized = (matrix - fitted["mean"]) / fitted["scale"]
            score = float(expit(normalized @ np.asarray(fitted["coef"]) + fitted["intercept"])[0])
        if not np.isfinite(score) or not 0 <= score <= 1:
            raise ValueError("Model returned an invalid score.")
        return score

    def benchmark(self):
        return {
            **{key: self.manifest[key] for key in ("dataset", "selected", "time_splits", "models", "method")},
            "model_version": self.version, "threshold": self.threshold,
            "examples": [{"id": index, "label": demo["label"]} for index, demo in enumerate(self.manifest["examples"])],
        }
