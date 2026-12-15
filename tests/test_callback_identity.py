import json
import pickle
from pathlib import Path

import pytest

from terminal_app.processing_utils.base import Stage
from terminal_app.processing_utils.metadata_io import read_metadata
from terminal_app.processing_utils.pipeline import ParallelStages, run_stages
from terminal_app.processing_utils.stage_utils import process_meta_file
from terminal_app.processing_utils.types import StageItem
from terminal_app.processing_utils.utils import (
    save_meta_callback,
    save_pickle_callback,
    stage_stats,
)


class ReorderedBranch(Stage):
    def __init__(self, name):
        self._name = name

    @property
    def name(self):
        return self._name

    def __call__(self, items):
        for item in items:
            item.path = item.path.with_suffix("." + self.name)
            item.meta[self.name] = item.item_id + "-" + self.name
        return items[::-1], items[::-1], {}


def test_parallel_outputs_keep_original_ids_in_both_serializations(tmp_path):
    source = tmp_path / "input.py"
    source.touch()
    items = [
        StageItem(key, source, {"source": source, "score": {"value": value}})
        for key, value in (("x", 0), ("y", 1))
    ]
    branch = ParallelStages("both", [ReorderedBranch("stl"), ReorderedBranch("step")])
    result = run_stages([branch], filtered_files=items)
    assert [item.item_id for item in result["both"][0]] == ["x", "y"]
    assert all(item.path == source.with_suffix(".stl") for item in result["both"][0])
    output = tmp_path / "all.json"
    save_meta_callback(result, None, None, output_path=output, relative=True)
    records = json.loads(output.read_text())
    assert records == [
        {
            "source": "{json_path}/input.py",
            "item_id": key,
            "score": {"value": value},
            "stl": f"{key}-stl",
            "step": f"{key}-step",
        }
        for key, value in (("x", 0), ("y", 1))
    ]
    save_pickle_callback(result, tmp_path, tmp_path / "out.pkl", {"source": "file"})
    assert pickle.loads((tmp_path / "out.pkl").read_bytes()) == [
        {"item_id": "x", "file": "input.py"},
        {"item_id": "y", "file": "input.py"},
    ]
    stats = {}
    stage_stats(
        result, "both", stats, {"value": {"kind": "statistics"}}, "source", "score"
    )
    assert stats["score"]["all_source"]["statistics"]["value"]["mean"]["value"] == 0.5
    assert stats["score"]["filtered_source"]["summary"]["count"] == 2
    assert all("item_id" not in item.meta for item in items)


@pytest.mark.parametrize("item_id", ["{json_path}/input.py", "input.py"])
def test_relative_path_handling_leaves_ids_opaque(tmp_path, monkeypatch, item_id):
    monkeypatch.chdir(tmp_path)
    sample = Path("input.py")
    sample.touch()
    item = StageItem(item_id, sample, {"source": sample})
    stages = {"code": ([item], [], {})}
    save_meta_callback(
        stages, None, None, "all.json", relative=True, for_each_file=True
    )
    assert json.loads(Path("all.json").read_text())[0]["item_id"] == item_id
    assert read_metadata(Path("input_meta.json"))["item_id"] == item_id


def test_reject_ambiguous_destinations_before_any_write(tmp_path):
    items = [StageItem(key, tmp_path / "input", {"value": key}) for key in ("x", "y")]
    with pytest.raises(ValueError, match="destination"):
        save_meta_callback({"code": (items, [], {})}, None, None, for_each_file=True)
    assert not list(tmp_path.iterdir())


def test_refuse_merging_other_attempt(tmp_path):
    target = tmp_path / "input_meta.json"
    original = '{"item_id":"other","score":{"value":8}}'
    target.write_text(original)
    item = StageItem("x", tmp_path / "input", {"score": {"value": 2}})
    with pytest.raises(ValueError, match="item_id"):
        save_meta_callback({"code": ([item], [], {})}, None, None, for_each_file=True)
    assert target.read_text() == original


@pytest.mark.parametrize("old", [{}, {"item_id": "other"}, {"item_id": None}])
def test_cache_must_be_owned_by_the_attempt(tmp_path, old):
    target = tmp_path / "input_meta.json"
    target.write_text(json.dumps({**old, "score": {"value": 9}}))
    incoming = {"item_id": "x", "score": {}}
    with pytest.raises(ValueError, match="item_id"):
        process_meta_file(target, incoming, "score")
    assert incoming == {"item_id": "x", "score": {}}


def test_pickle_mapping_cannot_hide_attempt_identity(tmp_path):
    item = StageItem("x", tmp_path / "input", {"source": "input"})
    with pytest.raises(ValueError, match="item_id"):
        save_pickle_callback(
            {"code": ([item], [item], {})},
            None,
            tmp_path / "out.pkl",
            {"source": "item_id"},
        )
    assert not list(tmp_path.iterdir())


def test_duplicate_identity_cannot_be_read_or_overwritten(tmp_path):
    target = tmp_path / "input_meta.json"
    original = '{"item_id":"other","item_id":"x","score":{"value":8}}'
    target.write_text(original)
    item = StageItem("x", tmp_path / "input", {"score": {"value": 2}})
    with pytest.raises(ValueError, match="Duplicate"):
        process_meta_file(target, {"item_id": "x"}, "score")
    with pytest.raises(ValueError, match="Duplicate"):
        save_meta_callback({"code": ([item], [], {})}, None, None, for_each_file=True)
    assert target.read_text() == original
