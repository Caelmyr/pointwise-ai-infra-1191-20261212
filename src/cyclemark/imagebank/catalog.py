"""Release history and comparison without mutating the board's active image."""
from ..transport.contracts import wire_number
from .contracts import Manifest


def listing(payloads, *, highest_epoch):
    items = []
    for payload in payloads:
        manifest = Manifest.read(payload)
        items.append({
            "id": payload["id"],
            "epoch": manifest.epoch,
            "snapshot": manifest.snapshot,
            "current_samples": highest_epoch == manifest.epoch,
            "cycles": manifest.cycles,
            "mode": manifest.mode,
            "terms": [wire_number(term) for term in manifest.terms],
            "reference_error": payload["reference_error"],
            "reference": payload["reference"],
        })
    return items


def delta(before, after):
    left = Manifest.read(before)
    right = Manifest.read(after)
    return {
        "before": before["id"],
        "after": after["id"],
        "same_run": left.run == right.run,
        "same_domain": left.domain == right.domain,
        "same_code": left.terms == right.terms and left.mode == right.mode,
        "cycles": [left.cycles, right.cycles],
        "bounds": [before["reference_error"], after["reference_error"]],
        "references": [before["reference"], after["reference"]],
        "training_epochs": [left.epoch, right.epoch],
        "same_snapshot": left.snapshot == right.snapshot,
    }


def applicable(payload, capability, tolerance):
    manifest = Manifest.read(payload)
    if not manifest.certified:
        return {
            "cycles_available": capability,
            "cycles_required": manifest.cycles,
            "cycle_shortage": max(manifest.cycles - capability, 0),
            "accuracy_adequate": False,
            "reference_error": None,
            "certified": False,
            "matches": False,
            "image": payload["id"],
        }
    enough_cycles = capability >= manifest.cycles
    adequate_accuracy = tolerance >= manifest.reference_error
    return {
        "cycles_available": capability,
        "cycles_required": manifest.cycles,
        "cycle_shortage": max(manifest.cycles - capability, 0),
        "accuracy_adequate": adequate_accuracy,
        "reference_error": payload["reference_error"],
        "certified": True,
        "matches": adequate_accuracy and enough_cycles,
        "image": payload["id"],
    }
