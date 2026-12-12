"""Local operating checks for a representative fully recorded run."""

from contextlib import closing
from fractions import Fraction
from pathlib import Path
from random import Random
from statistics import quantiles
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from ..fitter.contracts import Domain
from ..fitter.service import fit
from ..ledger.service import Store
from ..transport.contracts import Point, RowKey
from ..transport.service import envelope
from .service import Workbench


SAMPLE = [
    {"x": -1, "z": -1, "y": -3},
    {"x": -1, "z": 1, "y": -1},
    {"x": 1, "z": -1, "y": 1},
    {"x": 1, "z": 1, "y": 3},
    {"x": 2, "z": 1, "y": 5, "weight": 2},
]
DOMAIN = Domain(Fraction(2), Fraction(1))


def call(workbench, name, **input):
    answer = workbench.action(name, input)
    if answer.status != 200:
        raise ValueError(f"{name} failed: {answer.body}")
    return answer.body


def open_fixture(workbench):
    call(workbench, "open", run="nightly", policy={"domain": DOMAIN.to_wire()})
    block = envelope("nightly", "collector", SAMPLE[:3] + [None], mask=[True, True, True, False])
    tail = envelope("nightly", "collector", SAMPLE[3:], offset=3, producer="retry")
    return call(workbench, "ingest", blocks=[tail, block, block])


def demo(path):
    with closing(Store(path)) as store:
        bench = Workbench(store)
        upload = open_fixture(bench)
        program = call(bench, "compile", run="nightly")
        reference = program["image"]["id"]
        board = call(bench, "configure", board="edge-1", capability={"fast": 1, "review": 2})
        install = call(bench, "install", board="edge-1", generation=board["generation"], image=reference)
        request = {"channel": "fast", "x": 1, "z": -1, "tolerance": 2}
        call(bench, "prepare", board="edge-1", ticket="handoff", request=request)
        completed = call(bench, "complete", ticket="handoff")
    with closing(Store(path)) as store:
        replay = call(Workbench(store), "read", ticket="handoff")
    return {"upload": upload, "installed": install, "completed": completed, "reopened": replay == completed}


def sample_rows(count):
    for index in range(count):
        axis = Fraction(index % 5 - 2)
        side = Fraction(index % 3 - 1)
        yield Point(RowKey("bench", index), axis, side, 2*axis+side, Fraction((index % 3) + 1))


def bench(size, runs):
    data = tuple(sample_rows(size))
    elapsed = []
    tracemalloc.start()
    try:
        for _ in range(runs):
            started = perf_counter()
            fit(data, DOMAIN)
            elapsed.append(perf_counter()-started)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    p95 = quantiles(elapsed, n=20, method="inclusive")[-1] if len(elapsed) > 1 else elapsed[0]
    return {
        "records": size, "runs": runs, "p95_ms": p95*1000, "peak_bytes": peak,
        "rows_per_second": size*runs/sum(elapsed),
    }


def fuzz(size, turns, seed):
    data = list(sample_rows(size))
    expected = fit(data, DOMAIN)
    generator = Random(seed)
    for _ in range(turns):
        generator.shuffle(data)
        block = generator.randint(1, min(71, len(data)))
        rows = data + data[:generator.randint(0, len(data))]
        if fit(rows, DOMAIN, block_size=block) != expected:
            raise ValueError("shard, order or duplicate invariant failed")
    return {"records": size, "turns": turns, "seed": seed, "equal": True}


def temporary_demo():
    with TemporaryDirectory() as area:
        return demo(Path(area)/"cyclemark.db")
