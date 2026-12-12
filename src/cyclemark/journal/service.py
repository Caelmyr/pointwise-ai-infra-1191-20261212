"""Preserve exact training positions through ingestion, viewing and diagnostics."""

from collections import Counter
from fractions import Fraction
from itertools import islice

from ..fitter.service import canonical_points
from ..transport.contracts import LayoutError, Point, RowKey, identity, integer, wire_number
from ..transport.service import decode_block, group_blocks
from .contracts import Cursor, Policy, Upload
from .coverage import observed_ranges


class IntakeJournal:
    def __init__(self, store):
        self.store = store

    def open(self, request):
        run = identity(request.get("run"), "run")
        policy = Policy.read(request.get("policy"))
        record = self.store.create_run(run, policy.to_wire())
        return {"run": record.run, "epoch": record.epoch, "policy": record.policy}

    def add(self, request):
        blocks = group_blocks(request) if "blocks" in request else (decode_block(request),)
        run = blocks[0].run
        points = [item for block in blocks for item in block.points]
        distinct = canonical_points(points)
        domain = Policy.from_wire(self.store.run(run).policy).domain
        for row in distinct:
            if not domain.contains(row.x, row.z):
                raise LayoutError(f"outside accepted feature limits at {row.key.text()}")
        count, epoch = self.store.insert_points(run, [row.to_wire() for row in distinct])
        return Upload(
            run,
            epoch,
            len(points),
            len(distinct),
            count,
            sum(block.masked for block in blocks),
            tuple(sorted({block.producer for block in blocks})),
        ).to_wire()

    def list(self, query):
        run = identity(query.get("run"), "run")
        cursor = Cursor.parse(query)
        snapshot = self.store.snapshot(run)
        items = (
            row for row in snapshot.rows
            if cursor.accepts(RowKey(row["source"], row["index"]))
        )
        candidates = tuple(islice(items, cursor.limit + 1))
        page = candidates[:cursor.limit]
        after = None
        if len(page) < len(candidates):
            after = RowKey(page[-1]["source"], page[-1]["index"]).text()
        return {"run": run, "epoch": snapshot.run.epoch, "rows": list(page), "after": after}

    def census(self, run):
        snapshot = self.store.snapshot(identity(run, "run"))
        counts = Counter()
        masses = Counter()
        largest = Fraction(0)
        for payload in snapshot.rows:
            row = Point.from_wire(payload)
            counts[row.key.source] += 1
            masses[row.key.source] += row.weight
            largest = max(largest, abs(row.y))
        return {
            "run": snapshot.run.run,
            "epoch": snapshot.run.epoch,
            "rows": sum(counts.values()),
            "max_abs_target": wire_number(largest),
            "sources": {
                name: {"rows": counts[name], "mass": wire_number(masses[name])}
                for name in sorted(counts)
            },
        }

    def compare_epoch(self, run, expected):
        record = self.store.run(identity(run, "run"))
        return {"run": run, "expected": expected, "epoch": record.epoch, "current": expected == record.epoch}

    def coverage(self, run, maximum):
        snapshot = self.store.snapshot(identity(run, "run"))
        return {
            "run": snapshot.run.run,
            "epoch": snapshot.run.epoch,
            "sources": observed_ranges(snapshot.rows, integer(maximum, "maximum ranges", maximum=100)),
        }
