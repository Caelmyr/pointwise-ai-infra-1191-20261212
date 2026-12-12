"""Re-runnable end-to-end scenario for the joint calibration release.

Run with:  PYTHONPATH=src python3 scripts/scenario.py [--database PATH]

Prints a JSON document with every checked fact.  Exit code 0 means all checks
passed.  A temporary database is used unless --database is supplied; a supplied
file is created fresh in its own directory so the run is repeatable.
"""
import argparse
from contextlib import closing
from fractions import Fraction
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from cyclemark.fitter.contracts import Domain
from cyclemark.fitter.service import fit, fit_joint, joint_bound
from cyclemark.ledger.service import Store
from cyclemark.transport.contracts import Point, RowKey
from cyclemark.workbench.observe import SAMPLE, call
from cyclemark.workbench.service import Workbench


DOMAIN = Domain(Fraction(2), Fraction(1))


def open_evidence(bench):
    call(bench, "open", run="nightly", policy={"domain": DOMAIN.to_wire()})
    return call(
        bench, "ingest",
        blocks=[
            {"run": "nightly", "producer": "retry", "source": "collector",
             "rows": SAMPLE[3:], "offset": 3},
            {"run": "nightly", "producer": "collector", "source": "collector",
             "rows": SAMPLE[:3] + [None], "mask": [True, True, True, False]},
            {"run": "nightly", "producer": "replica", "source": "collector",
             "rows": SAMPLE[:3], "offset": 0},
        ],
    )


def run(database):
    checks = {}
    with closing(Store(database)) as store:
        bench = Workbench(store)
        checks["upload"] = open_evidence(bench)
        report = call(bench, "fit", run="nightly")
        checks["report"] = {
            "axis_slope": report["fit"]["slope"],
            "axis_error": report["fit"]["training_error"],
            "joint_coefficients": report["joint"]["coefficients"],
            "joint_error": report["joint"]["training_error"],
            "reference_error": report["reference_error"],
            "snapshot": report["snapshot"],
        }
        axis = call(bench, "compile", run="nightly", plan="axis")["image"]
        joint = call(bench, "compile", run="nightly", plan="joint")["image"]
        checks["plans"] = {
            "axis": {"id": axis["id"], "cycles": axis["cycles"],
                     "reference_error": axis["reference_error"]},
            "joint": {"id": joint["id"], "cycles": joint["cycles"],
                      "reference_error": joint["reference_error"]},
            "same_snapshot": axis["snapshot"] == joint["snapshot"],
        }
        board = call(bench, "configure", board="edge-1", capability={"fast": 1, "review": 2})
        generation = board["generation"]

        call(bench, "install", board="edge-1", generation=generation, image=axis["id"])
        call(bench, "prepare", board="edge-1", ticket="axis-fast",
             request={"channel": "fast", "x": 1, "z": -1, "tolerance": 2})
        axis_delivery = call(bench, "complete", ticket="axis-fast")["decision"]

        call(bench, "install", board="edge-1", generation=generation, image=joint["id"])
        call(bench, "prepare", board="edge-1", ticket="joint-review",
             request={"channel": "review", "x": 1, "z": -1, "tolerance": 0})
        joint_delivery = call(bench, "complete", ticket="joint-review")["decision"]

        checks["deliveries"] = {
            "fast_axis": axis_delivery,
            "review_joint": joint_delivery,
        }

        call(bench, "prepare", board="edge-1", ticket="downgraded",
             request={"channel": "review", "x": 1, "z": -1, "tolerance": 0})
        call(bench, "configure", board="edge-1", capability={"fast": 1, "review": 1},
             previous=generation)

    # Reopen the process/database, then settle the downgraded ticket.
    with closing(Store(database)) as store:
        bench = Workbench(store)
        held = call(bench, "complete", ticket="downgraded")["decision"]
        earlier = call(bench, "read", ticket="axis-fast")["decision"]
        ledger = call(bench, "ledger", board="edge-1")["entries"]
        checks["restart"] = {
            "downgraded": held,
            "earlier_completed": earlier,
            "ledger": ledger,
            "still_reads_original": earlier["value"] == axis_delivery["value"],
        }

    with closing(Store(database)) as store:
        bench = Workbench(store)
        call(bench, "open", run="line", policy={"domain": DOMAIN.to_wire()})
        call(bench, "ingest", run="line", producer="c", source="c",
             rows=[{"x": value, "z": 0, "y": 2 * value} for value in (-2, -1, 1, 2)])
        degenerate = call(bench, "fit", run="line")
        joint_refused = None
        try:
            call(bench, "compile", run="line", plan="joint")
        except ValueError as error:
            joint_refused = str(error)
        archived = call(bench, "compile", run="line", plan="axis")["image"]
        checks["degenerate"] = {
            "joint_available": degenerate["joint"]["available"],
            "joint_reason": degenerate["joint"]["reason"],
            "axis_available": degenerate["fit"]["available"],
            "joint_compile_refused": joint_refused,
            "archived_reference_error": archived["reference_error"],
        }

    # Independent check of the certificate bound over every corner of the domain.
    points = [
        Point(RowKey("collector", index), Fraction(row["x"]), Fraction(row["z"]),
              Fraction(row["y"]), Fraction(row.get("weight", 1)))
        for index, row in enumerate(SAMPLE)
    ]
    model_axis, model_joint = fit(points, DOMAIN), fit_joint(points, DOMAIN)
    bound = joint_bound(model_axis, model_joint, DOMAIN)
    worst = max(
        abs(model_axis.slope * x - (model_joint.first * x + model_joint.second * z))
        for x in (-DOMAIN.axis, DOMAIN.axis) for z in (-DOMAIN.side, DOMAIN.side)
    )
    checks["certificate"] = {
        "bound": str(bound), "corner_worst": str(worst), "bound_is_guarantee": bound == worst,
        "sample_max_gap": str(max(
            (abs(model_axis.slope * row.x - (model_joint.first * row.x + model_joint.second * row.z))
             for row in points), default=Fraction(0))),
    }

    passed = (
        checks["report"]["axis_slope"] == "7/3"
        and checks["report"]["joint_coefficients"] == ["2", "1"]
        and checks["report"]["reference_error"] == {"axis": "5/3", "joint": "0"}
        and checks["deliveries"]["fast_axis"]["value"] == "7/3"
        and checks["deliveries"]["fast_axis"]["cycles"] == 1
        and checks["deliveries"]["review_joint"]["value"] == "1"
        and checks["deliveries"]["review_joint"]["cycles"] == 2
        and checks["restart"]["downgraded"]["cycles"] == 0
        and checks["restart"]["downgraded"]["code"] == "cycles"
        and checks["restart"]["still_reads_original"]
        and checks["degenerate"]["joint_reason"] == "degenerate-features"
        and checks["degenerate"]["joint_compile_refused"] is not None
        and checks["degenerate"]["archived_reference_error"] is None
        and checks["certificate"]["bound_is_guarantee"]
    )
    return {"passed": passed, "checks": checks}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", default=None)
    arguments = parser.parse_args()
    if arguments.database:
        path = Path(arguments.database)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.unlink()
        result = run(str(path))
    else:
        with TemporaryDirectory() as area:
            result = run(str(Path(area) / "scenario.db"))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
