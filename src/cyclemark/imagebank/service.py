"""Compile, persist and select the one-image release for a board."""

from ..fitter.contracts import Domain
from ..fitter.service import report
from ..ledger.contracts import Conflict
from ..transport.contracts import LayoutError, exact, identity, integer
from .catalog import applicable, delta, listing
from .contracts import Manifest, fitted_image, joint_image


PLANS = {"axis": fitted_image, "joint": joint_image}


def selected_plan(value):
    if value is None:
        return "axis"
    if value not in PLANS:
        raise LayoutError("unknown correction plan")
    return value


class Cabinet:
    def __init__(self, store):
        self.store = store

    def show_fit(self, run, *, block_size):
        snapshot = self.store.snapshot(identity(run, "run"))
        domain = Domain.from_wire(snapshot.run.policy["domain"])
        return report(snapshot, domain, size=block_size)

    def compile(self, run, block_size=256, plan="axis"):
        plan = selected_plan(plan)
        report = self.show_fit(run, block_size=block_size)
        manifest = PLANS[plan](report)
        payload = manifest.payload()
        self.store.publish(payload["id"], manifest.run, manifest.epoch, payload)
        return {"image": payload, "fit": report["fit"], "joint": report["joint"]}

    def read(self, reference):
        manifest = self.store.image(identity(reference, "image"))
        return Manifest.read(manifest).payload()

    def install(self, board, generation, reference):
        board = identity(board, "board")
        generation = integer(generation, "board generation", minimum=1)
        payload = self.read(reference)
        current = self.store.board(board)
        if current.generation != generation:
            raise Conflict("install expected another board generation")
        new = self.store.install(board, payload["id"], generation)
        return {
            "board": new.board, "profile": new.generation, "active": new.active,
            "mode": payload["mode"], "cycles": payload["cycles"],
        }

    def view(self, board):
        record = self.store.board(identity(board, "board"))
        return {
            "board": record.board,
            "generation": record.generation,
            "capability": record.capability,
            "active": record.active,
        }

    def list(self, run, maximum=50):
        run = identity(run, "run")
        maximum = integer(maximum, "maximum images", minimum=1, maximum=100)
        state = self.store.run(run)
        return {
            "run": run,
            "current_epoch": state.epoch,
            "images": listing(self.store.images(run, maximum), highest_epoch=state.epoch),
        }

    def compare(self, first, second):
        return delta(self.read(first), self.read(second))

    def qualification(self, reference, cycles, tolerance):
        cycle_budget = integer(cycles, "cycle budget", maximum=2)
        tolerance = exact(tolerance, "tolerance")
        if tolerance < 0:
            raise LayoutError("tolerance must be nonnegative")
        return applicable(self.read(reference), cycle_budget, tolerance)


def check_request(manifest, axis, side):
    if not manifest.domain.contains(axis, side):
        raise LayoutError("request outside image feature domain")


def explain(payload):
    manifest = Manifest.read(payload)
    return {
        "sample_revision": manifest.epoch,
        "mode": manifest.mode,
        "instructions": manifest.cycles,
        "coefficients": payload["coefficients"],
        "reference_error": payload["reference_error"],
        "reference": payload["reference"],
    }
