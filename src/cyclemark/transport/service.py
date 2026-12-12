"""Decode arbitrarily sliced blocks, applying masks before reading payload."""
from dataclasses import dataclass

from .contracts import (
    Block, LayoutError, Point, RowKey, exact, identity, integer, sequence, version,
)


MAX_SLOTS = 4096


@dataclass(frozen=True)
class Header:
    run: str
    producer: str
    schema: int
    width: int

    @classmethod
    def parse(cls, payload):
        return cls(
            identity(payload.get("run"), "run"),
            identity(payload.get("producer"), "producer"),
            version(payload.get("schema", 1)),
            integer(payload.get("stride", 1), "stride", minimum=1, maximum=64),
        )

    def position(self, offset, slot):
        return integer(offset + self.width * slot, "position")


def normalize_point(header, source, index, payload):
    if not isinstance(payload, dict):
        raise LayoutError("live slot must be an object")
    names = ("x", "z", "y", "weight") if header.schema == 1 else ("axis", "side", "target", "mass")
    weight = exact(payload.get(names[3], 1), "mass")
    if weight <= 0:
        raise LayoutError("mass must be positive")
    return Point(
        RowKey(identity(source, "source"), index),
        exact(payload.get(names[0]), "axis"),
        exact(payload.get(names[1]), "side"),
        exact(payload.get(names[2]), "target"),
        weight,
    )


def decode_block(payload):
    if not isinstance(payload, dict):
        raise LayoutError("block must be an object")
    header = Header.parse(payload)
    rows = sequence(payload.get("rows"), "slots", MAX_SLOTS)
    mask = sequence(payload.get("mask", [True] * len(rows)), "validity mask", MAX_SLOTS)
    if len(mask) != len(rows) or any(type(flag) is not bool for flag in mask):
        raise LayoutError("validity mask must match slots")
    source = identity(payload.get("source"), "source")
    offset = integer(payload.get("offset", 0), "offset")
    points = tuple(
        normalize_point(header, source, header.position(offset, slot), row)
        for slot, (flag, row) in enumerate(zip(mask, rows))
        if flag
    )
    return Block(header.run, header.producer, points, len(rows), len(rows) - len(points), header.schema)


def group_blocks(payload):
    blocks = tuple(decode_block(part) for part in sequence(payload.get("blocks"), "blocks", 256))
    runs = {block.run for block in blocks}
    if not blocks or len(runs) != 1:
        raise LayoutError("an upload must describe one run")
    if sum(block.slots for block in blocks) > MAX_SLOTS * 4:
        raise LayoutError("upload contains too many slots")
    return blocks


def envelope(run, source, rows, *, offset=0, mask=None, producer="fixture", stride=1):
    return {
        "run": run,
        "producer": producer,
        "source": source,
        "rows": list(rows),
        "offset": offset,
        "stride": stride,
        **({"mask": list(mask)} if mask is not None else {}),
    }
