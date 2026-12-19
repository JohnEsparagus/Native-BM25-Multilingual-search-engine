import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/python"))
import search
from miracl import metrics


def test_weights_and_overlap():
    assert search.fuse([1], [2], 0.5) == [1, 2]
    assert search.fuse([1], [2]) == [2, 1]
    assert search.fuse([1], [2], 0) == [1]
    assert search.fuse([1, 3], [2, 3])[0] == 3
    with pytest.raises(ValueError):
        search.fuse([], [], 1.1)


def test_rerank_preserves_tail(monkeypatch):
    class Fake:
        def predict(self, pairs, **kwargs):
            assert pairs == [("q", "a"), ("q", "b")]
            return np.array([0.1, 0.9])
    monkeypatch.setattr(search, "cross_encoder", Fake)
    assert search.rerank("q", ["a", "b", "c"], [0, 1, 2], 2) == [1, 0, 2]
    assert search.rerank("q", [], []) == []


def test_miracl_metrics():
    assert metrics(["a", "b"], {"a", "b"}) == (1, 1)
    assert metrics(["a", "b"], {"b"}) == pytest.approx((0.63092975, 1))
    assert metrics(list(range(101)), {10, 100}) == (0, 0.5)
