from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator


@dataclass
class StageItem:
    """One attempt, whose identity survives file changes and parallel branches.

    Pair iteration/indexing supports existing path/meta consumers. Producers must
    preserve ``item_id`` when they change a path or metadata.
    """

    item_id: str
    path: Path
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        self.path = Path(self.path)

    def __iter__(self) -> Iterator[Any]:
        return iter((self.path, self.meta))

    def __getitem__(self, index: int):
        return (self.path, self.meta)[index]


@dataclass(frozen=True)
class StageError:
    item_id: str
    path: Path
    stage: str
    message: str


ErrorsDict = dict[str, StageError]
FilesWithMeta = list[StageItem]
StageResult = tuple[FilesWithMeta, FilesWithMeta, ErrorsDict]
PipesResult = dict[str, StageResult]


@dataclass(frozen=True)
class BranchResult:
    stage_name: str
    item: StageItem
    passed: bool
    errors: ErrorsDict


def normalize_items(files) -> FilesWithMeta:
    """Materialize one stage and validate identity before processing its outputs."""
    result = list(files)
    ids: set[str] = set()
    for item in result:
        _validate_item(item)
        if item.item_id in ids:
            raise ValueError("Duplicate item_id in stage input or result")
        ids.add(item.item_id)
    return result


def add_error(errors: ErrorsDict, item: StageItem, stage: str, message: str):
    key = f"{stage}:{item.item_id}"
    suffix = 1
    while key in errors:
        suffix += 1
        key = f"{stage}:{item.item_id}:{suffix}"
    errors[key] = StageError(item.item_id, item.path, stage, message)


def _validate_item(item):
    if not isinstance(item, StageItem):
        raise TypeError("Each input and output must be a StageItem")
    if not isinstance(item.item_id, str) or not item.item_id.strip():
        raise ValueError("Missing item_id in stage input or result")
