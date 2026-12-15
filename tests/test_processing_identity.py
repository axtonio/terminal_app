from pathlib import Path

import pytest

from terminal_app.processing_utils.base import Stage
from terminal_app.processing_utils.pipeline import run_stages
from terminal_app.processing_utils.types import StageItem, normalize_items


class ReversePairs(Stage):
    name = "reverse"

    def __call__(self, files):
        pairs = [(item.path, item.meta) for item in reversed(files)]
        return pairs, pairs, {}


def test_legacy_pairs_cannot_swap_same_path_attempt_identities():
    inputs = [
        StageItem("a", Path("same.stl"), {"owner": "a"}),
        StageItem("b", Path("same.stl"), {"owner": "b"}),
    ]
    with pytest.raises(TypeError, match="StageItem"):
        run_stages([ReversePairs()], filtered_files=inputs)
    assert [(item.item_id, item.meta["owner"]) for item in inputs] == [
        ("a", "a"),
        ("b", "b"),
    ]


def test_pairs_rejected_even_for_distinct_paths():
    inputs = [
        StageItem("a", Path("a.stl"), {"owner": "a"}),
        StageItem("b", Path("b.stl"), {"owner": "b"}),
    ]
    with pytest.raises(TypeError, match="StageItem"):
        run_stages([ReversePairs()], filtered_files=inputs)


def test_blank_and_duplicate_identities_fail():
    with pytest.raises(ValueError, match="Missing"):
        normalize_items([StageItem(" ", Path("a"))])
    with pytest.raises(ValueError, match="Duplicate"):
        normalize_items([StageItem("a", Path("one")), StageItem("a", Path("two"))])


def test_explicit_ids_allow_reordered_attempts_with_same_path():
    inputs = [
        StageItem("a", Path("same.stl"), {"owner": "a"}),
        StageItem("b", Path("same.stl"), {"owner": "b"}),
    ]
    result = normalize_items(list(reversed(inputs)))
    assert [(item.item_id, item.meta["owner"]) for item in result] == [
        ("b", "b"),
        ("a", "a"),
    ]


def test_stage_item_is_only_accessible_through_fields():
    item = StageItem("a", Path("one"), {"score": 0})
    with pytest.raises(TypeError):
        path, meta = item
    with pytest.raises(TypeError):
        item[0]
    with pytest.raises(TypeError):
        item[-1]
    with pytest.raises(TypeError):
        item[:]


def test_metadata_cannot_claim_a_different_identity():
    with pytest.raises(ValueError, match="item_id"):
        normalize_items([StageItem("a", Path("input"), {"item_id": "b"})])
