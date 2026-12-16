from pathlib import Path

import pytest

from terminal_app.utils.utils import to_relative


@pytest.mark.parametrize("as_path", [str, Path])
def test_local_gt_and_directory_names_survive_nested_round_trip(tmp_path, as_path):
    samples = tmp_path / "samples"
    samples.mkdir()
    folder = tmp_path / "linked-directory"
    folder.symlink_to(samples, target_is_directory=True)
    physical = tmp_path / "reference.stl"
    physical.write_bytes(b"geometry")
    alias = folder / "part_gt.stl"
    alias.symlink_to("../reference.stl")
    data = {"refs": [{"gt_file": as_path(alias)}, 0, None, "opaque"]}
    assert to_relative(data, folder)["refs"][0] == {
        "gt_file": "{json_path}/../reference.stl"
    }
    assert to_relative(data, str(folder), resolve_symlinks=False) == {
        "refs": [{"gt_file": "{json_path}/part_gt.stl"}, 0, None, "opaque"]
    }
    relative = {"refs": [as_path("part_gt.stl")]}
    assert to_relative(relative, folder, reverse=True) == {"refs": [str(physical)]}
    assert to_relative(relative, folder, True, resolve_symlinks=False) == {
        "refs": [str(alias)]
    }


def test_dangling_alias_is_still_a_local_path(tmp_path):
    dangling = tmp_path / "missing_gt.stl"
    dangling.symlink_to("../unavailable.stl")
    assert to_relative(str(dangling), tmp_path) == str(dangling)
    assert to_relative(str(dangling), tmp_path, resolve_symlinks=False) == (
        "{json_path}/missing_gt.stl"
    )
    with pytest.raises(TypeError):
        to_relative(dangling, tmp_path, False, False)
