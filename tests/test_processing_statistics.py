import json
import pytest
from pathlib import Path

from terminal_app.processing_utils.statistics import calculate_stats, validate_ratios
from terminal_app.processing_utils.types import StageItem
from terminal_app.processing_utils.utils import save_meta_callback

FIELDS = {
    "CD": {"kind": "statistics", "store_examples": True},
    "flag": {
        "kind": "ratio",
        "store_examples": True,
        "classes": [{"value": True, "label": "Yes"}, {"value": False, "label": "No"}],
    },
}


def test_statistics_keep_zero_and_example_with_single_observation():
    result = calculate_stats([("one", {"CD": 0, "flag": False})], FIELDS)
    assert result["summary"] == {"count": 1}
    assert result["statistics"]["CD"]["mean"] == {"value": 0, "example": "one"}
    assert result["statistics"]["CD"]["std"] == {"value": 0, "example": None}
    assert result["ratios"]["flag"] == {
        "observed_count": 1,
        "observed_ratio": 1,
        "classes": [
            {"value": True, "count": 0, "ratio": 0, "example": None},
            {"value": False, "count": 1, "ratio": 1, "example": "one"},
        ],
    }


def test_empty_groups_are_json_safe_and_keep_declared_schema():
    result = calculate_stats([], FIELDS)
    assert result["summary"]["count"] == 0
    assert result["statistics"]["CD"]["mean"] == {"value": None, "example": None}
    assert result["ratios"]["flag"]["observed_ratio"] is None
    json.dumps(result, allow_nan=False)


def test_missing_observation_only_affects_coverage():
    result = calculate_stats(
        [("missing", {}), ("positive", {"flag": True}), ("negative", {"flag": False})],
        FIELDS,
    )
    assert result["ratios"]["flag"] == {
        "observed_count": 2,
        "observed_ratio": 2 / 3,
        "classes": [
            {"value": True, "count": 1, "ratio": 0.5, "example": "positive"},
            {"value": False, "count": 1, "ratio": 0.5, "example": "negative"},
        ],
    }


def test_representative_examples_are_nearest_and_nan_inf_excluded():
    result = calculate_stats(
        [
            ("zero", {"CD": 0}),
            ("ten", {"CD": 10}),
            ("eleven", {"CD": 11}),
            ("missing", {"CD": float("nan")}),
            ("infinite", {"CD": float("inf")}),
        ],
        FIELDS,
    )
    assert result["statistics"]["CD"]["mean"] == {"value": 7, "example": "ten"}
    assert result["statistics"]["CD"]["max"]["example"] == "eleven"
    json.dumps(result, allow_nan=False)


def test_section_save_preserves_newer_sibling_metadata(tmp_path: Path):
    path = tmp_path / "sample.stl"
    output = tmp_path / "sample_meta.json"
    output.write_text(
        json.dumps(
            {
                "cd_statistics": {"CD": 2},
                "iou_statistics": {"IoU": 0.1},
                "iou_file": "current.stl",
                "source": "keep",
            }
        )
    )
    snapshot = {
        "cd_statistics": {"CD": 1},
        "iou_statistics": {"IoU": 0.8},
        "iou_file": "stale.stl",
    }
    item = StageItem("id", path, snapshot)
    save_meta_callback(
        {"iou": ([item], [item], {})}, "iou", "iou_statistics", for_each_file=True
    )
    assert json.loads(output.read_text()) == {
        "item_id": "id",
        "cd_statistics": {"CD": 2},
        "iou_statistics": {"IoU": 0.8},
        "iou_file": "current.stl",
        "source": "keep",
    }


def test_writer_preserves_explicit_file_key_without_copying_sibling(tmp_path: Path):
    path = tmp_path / "sample"
    item = StageItem(
        "id",
        path,
        {"custom_input": str(path), "score": {"value": 0}, "sibling": {"old": 1}},
    )
    save_meta_callback(
        {"score": ([item], [item], {})},
        "score",
        "score",
        for_each_file=True,
        file_key="custom_input",
    )
    assert json.loads((tmp_path / "sample_meta.json").read_text()) == {
        "item_id": "id",
        "custom_input": str(path),
        "score": {"value": 0},
    }


def test_metric_names_do_not_select_an_aggregation():
    data = [("one", {"is_count": 2})]
    with pytest.raises(ValueError, match="is_count"):
        calculate_stats(data, {"is_count": {}})
    result = calculate_stats(data, {"is_count": {"kind": "statistics"}})
    assert result["statistics"]["is_count"]["mean"]["value"] == 2


@pytest.mark.parametrize("observations", [[], [None], [False], [True, False, None]])
def test_ratios_match_group_including_missing_observations(observations):
    group = calculate_stats(
        [(str(i), {"flag": flag}) for i, flag in enumerate(observations)], FIELDS
    )
    validate_ratios({"all": group, "empty": calculate_stats([], FIELDS)})


@pytest.mark.parametrize(
    ("count", "ratio"),
    [(0, 1), (1, 0), (1, 1), (1, None), (3, 1.5), (False, 0), (0, False)],
)
def test_inconsistent_ratio_is_localised_before_export(count, ratio):
    group = calculate_stats([("a", {"flag": True}), ("b", {"flag": None})], FIELDS)
    group["ratios"]["flag"].update(observed_count=count, observed_ratio=ratio)
    with pytest.raises(
        ValueError, match=r"results\.groups\.valid\.ratios\.flag: invalid coverage"
    ):
        validate_ratios({"valid": group})


GAPS = ("best_second_gap", "best_quantile_90_gap")


@pytest.mark.parametrize(
    "values,direction,second,p90",
    [
        ([0.2, 0.3, 0.9], "max", 0.6, 0.12),
        ([0.2, 0.3, 0.9], "min", 0.1, 0.58),
        ([0.9, 0.9, None], "max", 0, 0),
        ([0, 0, 1], "min", 0, 0.8),
        ([0], "max", None, 0),
        ([None], "min", None, None),
        ([], "min", None, None),
        ([0, 1], None, None, None),
    ],
)
def test_attempt_gaps(values, direction, second, p90):
    rows = [
        (str(i), {"CD": value, "flag": bool(i % 2)}) for i, value in enumerate(values)
    ]
    fields = {**FIELDS, "CD": {**FIELDS["CD"], "direction": direction}}
    ordinary = calculate_stats(rows, fields)
    keys = tuple(ordinary["statistics"]["CD"])
    result = calculate_stats(rows, fields, statistics=(*keys, *GAPS))
    cells = result["statistics"]["CD"]
    for gap, expected in zip(GAPS, (second, p90), strict=True):
        cell = cells.pop(gap)
        assert cell["example"] is None
        assert cell["value"] == pytest.approx(expected)
    assert result == ordinary
    if values == [0.2, 0.3, 0.9]:
        assert cells["quantile_90"]["value"] == pytest.approx(0.78)


@pytest.mark.parametrize("names", [("unknown",), ("mean", "mean")])
def test_statistics_require_known_unique_names_even_without_rows(names):
    with pytest.raises(ValueError, match="statistics"):
        calculate_stats([], FIELDS, statistics=names)


def test_statistics_reject_invalid_direction_even_for_empty_sample():
    with pytest.raises(ValueError, match="direction"):
        calculate_stats(
            [], {"cost": {"kind": "statistics", "direction": "bad"}}, statistics=GAPS
        )
