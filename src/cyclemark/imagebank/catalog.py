"""Release history and comparison without mutating the board's active image."""
from .contracts import Manifest


def listing(payloads, *, highest_epoch):
    items = []
    for payload in payloads:
        manifest = Manifest.read(payload)
        items.append({
            "id": payload["id"],
            "epoch": manifest.epoch,
            "current_samples": highest_epoch == manifest.epoch,
            "cycles": manifest.cycles,
            "mode": manifest.mode,
            "error": payload["error"],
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
        "bounds": [before["error"], after["error"]],
        "training_epochs": [left.epoch, right.epoch],
    }


def applicable(payload, capability, tolerance):
    manifest = Manifest.read(payload)
    enough_cycles = capability >= manifest.cycles
    adequate_accuracy = tolerance >= manifest.error
    return {
        "cycles_available": capability,
        "cycles_required": manifest.cycles,
        "cycle_shortage": max(manifest.cycles - capability, 0),
        "accuracy_adequate": adequate_accuracy,
        "matches": adequate_accuracy and enough_cycles,
        "image": payload["id"],
    }
