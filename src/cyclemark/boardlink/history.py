"""Replayable delivery and accounting summaries for the active board."""
from collections import Counter
from fractions import Fraction

from ..transport.contracts import wire_number


def receipts(records, limit):
    selected = records[:limit]
    payload = [record.to_wire() for record in selected]
    after = selected[-1].ticket if len(records) > limit else None
    return payload, after


def account(records):
    channels = Counter()
    plans = Counter()
    cycles = Counter()
    reasons = Counter()
    profiles = Counter()
    per_channel = {}
    for record in records:
        channel = record.inputs["channel"]
        channels[channel] += 1
        item = per_channel.get(channel)
        if item is None:
            item = per_channel[channel] = {"held": 0, "completed": 0, "pending": 0}
        decision = record.decision
        if decision is None:
            item["pending"] += 1
            continue
        state = decision["state"]
        item[state] += 1
        cycles[channel] += decision["cycles"]
        profiles[str(decision["profile"])] += 1
        plans[decision.get("mode") or "none"] += 1
        if state == "held":
            reasons[decision["code"]] += 1
    return {
        "requests": len(records),
        "channels": {
            name: {
                "requests": channels[name],
                "cycles": cycles[name],
                "average_cycles": wire_number(Fraction(cycles[name], channels[name])),
                **states,
            }
            for name, states in sorted(per_channel.items())
        },
        "plans": dict(sorted(plans.items())),
        "held_reasons": dict(sorted(reasons.items())),
        "final_profiles": dict(sorted(profiles.items())),
    }
