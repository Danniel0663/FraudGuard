import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from fraudguard.api import Evaluate
from fraudguard.dataset import FEATURES
from fraudguard.inference import Model
from fraudguard.training import CLOCK, LABEL, choose_threshold, chronological_split


def test_chronological_groups_are_disjoint():
    frame = pd.DataFrame({CLOCK: np.repeat(range(10), 5), LABEL: [0, 1] * 25})
    train, validation, test = chronological_split(frame)
    assert [len(part) for part in (train, validation, test)] == [30, 10, 10]
    assert train[CLOCK].max() < validation[CLOCK].min()
    assert validation[CLOCK].max() < test[CLOCK].min()


def test_threshold_respects_precision_floor():
    labels = np.array([1, 0, 1, 0, 0])
    scores = np.array([.94, .84, .72, .45, .2])
    assert choose_threshold(labels, scores, .60) == .72
    with pytest.raises(ValueError, match="No validation threshold"):
        choose_threshold([0, 1, 0], [.9, .8, .1], .7)


def test_release_metrics_and_prototypes():
    model = Model()
    benchmark = model.benchmark()
    assert benchmark["selected"] == "xgboost"
    assert sum(split["rows"] for split in benchmark["time_splits"].values()) == 284_807
    assert sum(split["frauds"] for split in benchmark["time_splits"].values()) == 492
    result = benchmark["models"]["xgboost"]["test"]
    assert result["true_positive"] + result["false_negative"] == benchmark["time_splits"]["test"]["frauds"]
    assert result["precision"] == pytest.approx(56 / 63)
    assert result["recall"] == pytest.approx(56 / 75)
    scores = [model.score([example["features"][key] for key in FEATURES]) for example in model.manifest["examples"]]
    assert 0 <= scores[0] < model.threshold <= scores[1] <= 1


def test_model_rejects_a_modified_artifact(tmp_path):
    shutil.copytree(Path("release"), tmp_path / "release")
    folder = tmp_path / "release"
    metadata = json.loads((folder / "benchmark.json").read_text(encoding="utf-8"))
    artifact = folder / metadata["artifacts"][metadata["selected"]]["file"]
    with artifact.open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="integrity"):
        Model(folder)


@pytest.mark.parametrize("change", [
    {"Amount": -1}, {"Amount": float("nan")}, {"V1": "1.0"}, {"V1": True}, {"V29": 0.0},
])
def test_input_validation(change):
    fields = dict.fromkeys(FEATURES, 0.0) | change
    with pytest.raises(ValidationError):
        Evaluate(transaction_id="fc728f25-a082-4133-8c45-e5023bb9de56", features=fields)
