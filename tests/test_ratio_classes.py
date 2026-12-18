import json

import pytest

from terminal_app.processing_utils.statistics import calculate_stats, validate_ratios


def group(values, classes, examples=True):
    return calculate_stats(
        [(path, {"x": value}) for path, value in values],
        {
            "x": {
                "kind": "ratio",
                "classes": [{"value": key, "label": str(key)} for key in classes],
                "store_examples": examples,
            }
        },
    )


@pytest.mark.parametrize(
    "values,classes,expected",
    [
        (
            [0.5, 1, None, None, None],
            [0, 0.5, 1],
            [(0, 0, None), (1, 0.5, "0"), (1, 0.5, "1")],
        ),
        (
            ["0", False, 0, False],
            [0, "0", False],
            [(1, 0.25, "2"), (1, 0.25, "0"), (2, 0.5, "1")],
        ),
        (["a", "m"], ["z", "a", "m"], [(0, 0, None), (1, 0.5, "0"), (1, 0.5, "1")]),
        ([None], [0], [(0, None, None)]),
        ([], ["z", "b"], [(0, None, None), (0, None, None)]),
    ],
)
@pytest.mark.parametrize("examples", [True, False])
def test_order_typed_identity_and_examples(values, classes, expected, examples):
    result = group(
        [(str(i), value) for i, value in enumerate(values)], classes, examples
    )
    validate_ratios({"all": result})
    cell = result["ratios"]["x"]
    assert json.dumps([entry["value"] for entry in cell["classes"]]) == json.dumps(
        classes
    )
    count = sum(value is not None for value in values)
    assert cell["observed_count"] == count
    assert cell["observed_ratio"] == (count / len(values) if values else None)
    for entry, (n, ratio, path) in zip(cell["classes"], expected, strict=True):
        assert entry["count"] == n and entry["ratio"] == ratio
        assert entry["example"] == (path if examples else None)


def test_first_available_example():
    result = group([(None, True), ("second", True), ("third", True)], [True])
    assert result["ratios"]["x"]["classes"][0]["example"] == "second"


@pytest.mark.parametrize(
    "classes", [[], [False, False], [0, 0.0], [None], [float("inf")], [{}]]
)
def test_classes_rejected_even_without_data(classes):
    with pytest.raises(ValueError, match="class"):
        group([], classes)


@pytest.mark.parametrize("value", [0, "0", "false", 1.0, {}, float("nan")])
def test_unlisted_class_rejected(value):
    with pytest.raises(ValueError, match="class"):
        group([("p", value)], [False, True])


@pytest.mark.parametrize(
    "field,config",
    [
        ("x", {"kind": "ratio", "classes": [{"value": 0, "label": " "}]}),
        ("x", {"kind": "ratio", "classes": [{"value": 0}]}),
        ("x", {"kind": "statistics", "classes": [{"value": 0, "label": "zero"}]}),
        ("x*", {"kind": "statistics"}),
    ],
)
def test_invalid_declaration(field, config):
    with pytest.raises(ValueError):
        calculate_stats([], {field: config})


@pytest.mark.parametrize(
    "change",
    [
        {"value": True},
        {"count": False},
        {"count": 1, "ratio": 1},
        {"example": "p"},
        {"ratio": 0.1},
    ],
)
def test_modified_class_rejected(change):
    result = group([("p", True)], [False, True])
    result["ratios"]["x"]["classes"][0].update(change)
    with pytest.raises(ValueError, match="ratios.x"):
        validate_ratios({"all": result})


def test_equal_values_and_stable_nearest():
    config = {"x": {"kind": "statistics", "store_examples": True}}
    cells = calculate_stats(
        [("first", {"x": 0.1}), ("next", {"x": 0.1}), ("last", {"x": 0.1})], config
    )["statistics"]["x"]
    assert cells["std"] == {"value": 0, "example": None}
    assert all(
        c == {"value": 0.1, "example": "first"} for k, c in cells.items() if k != "std"
    )
    cells = calculate_stats([("first", {"x": 0}), ("next", {"x": 1})], config)[
        "statistics"
    ]["x"]
    assert cells["mean"] == {"value": 0.5, "example": "first"}
    assert cells["std"] == {"value": 0.5, "example": None}
