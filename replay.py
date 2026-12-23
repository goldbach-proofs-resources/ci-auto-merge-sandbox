"""Offline timing model for 32 ordered toolkit PRs. No GitHub access or merge actions."""

import argparse
import csv
from dataclasses import dataclass, fields
import json
from pathlib import Path

SAFE = {"SAFE_DOC_SHARD", "SAFE_MATH_SHARD"}
MANUAL = "RESEARCH_HANDOFF"
MODES = ("recorded", "shadow", "early")


@dataclass(frozen=True)
class Row:
    pr: int
    lane: str
    release: int
    approved: int
    start: int
    green: int
    merged: int
    gate_s: int
    guard_s: int
    gate_id: int
    guard_id: int
    head: str
    base: str
    squash: str
    tree: str


def load():
    with Path(__file__).with_name("chain.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = [Row(**{col.name: col.type(r[col.name]) for col in fields(Row)})
                for r in csv.DictReader(f)]
    if len({r.pr for r in rows}) != len(rows) or len(rows) != 32 or rows[-1].pr != 800:
        raise ValueError("Expected the complete 32-PR sample ending at #800")
    previous = 0
    for i, r in enumerate(rows):
        if (r.lane not in SAFE | {MANUAL} or (i and r.base != rows[i-1].squash)
                or not max(previous, r.release) <= r.start <= r.green <= r.approved <= r.merged
                or min(r.gate_s, r.guard_s) <= 0 or max(r.gate_s, r.guard_s) > r.green - r.start):
            raise ValueError(f"Invalid history at #{r.pr}")
        previous = r.merged
    return rows


@dataclass(frozen=True)
class Candidate:
    """Synthetic safety probes only. Historical reviews lack approved-head evidence."""
    row: Row
    approved_head: str
    dependencies: str
    catalog_keys: tuple[str, ...] = ()
    conflicts: bool = False
    gate: str = "unknown"
    guard: str = "unknown"


def reusable(checked, current):
    """A result for one exact ordered prefix cannot authorize a changed prefix."""
    if not current or len(current) != len(checked):
        return False
    reserved = set()
    for i, (old, live) in enumerate(zip(checked, current)):
        r = live.row
        if (old != live or r.lane not in SAFE or live.conflicts or not live.dependencies
                or not reserved.isdisjoint(live.catalog_keys)
                or live.gate != "success" or live.guard != "success"
                or not r.head or live.approved_head != r.head or not r.tree or not r.base
                or (i and current[i-1].row.squash != r.base)):
            return False
        reserved.update(live.catalog_keys)
    return True


def schedule(rows, mode, width):
    """Times are seconds relative to the squash of #757. A slot lasts through landing."""
    if width < 1 or mode not in MODES:
        raise ValueError("Unknown mode or invalid width")
    prepared = barrier = previous = 0
    landed = [0]
    trace = []
    for i, r in enumerate(rows):
        if r.lane not in SAFE | {MANUAL}:
            raise ValueError(f"Unknown lane at #{r.pr}")
        manual = r.lane == MANUAL
        # Manual work drains the window and blocks every successor through landing.
        slot = landed[-1] if manual else max(barrier, landed[max(0, i + 1 - width)])
        approval = r.release if mode == "early" and not manual else r.approved
        admit = approval if mode == "recorded" and not manual else r.release
        # Prepare cumulative prefixes in order. Their checks may overlap.
        prepared = max(prepared, slot, admit, r.release) + (r.start - previous)
        green = prepared + (r.green - r.start)
        merged = max(landed[-1], green, approval) + (r.merged - r.approved)
        landed.append(merged)
        if manual:
            barrier = merged
        trace.append(dict(pr=r.pr, start=prepared, green=green, approval=approval, merged=merged))
        previous = r.merged
    return trace


def report(rows):
    baseline = rows[-1].merged
    gate = sum(r.gate_s for r in rows)
    guard = sum(r.guard_s for r in rows)
    scenarios = []
    for mode in MODES:
        for width in (1, 2, 4, 8):
            trace = schedule(rows, mode, width)
            elapsed = trace[-1]["merged"]
            scenarios.append(dict(mode=mode, width=width, elapsed_s=elapsed,
                                  saved_s=baseline-elapsed, trace=trace))
    return dict(count=len(rows), observed_s=baseline, gate_s=gate, guard_s=guard,
                workflow_s_per_scenario=gate+guard, scenarios=scenarios)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="include per-PR simulated times")
    args = parser.parse_args()
    data = report(load())
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print("{count} PRs, observed {observed_s}s".format(**data))
        print("recorded = wait for approval, shadow = check ahead, early = hypothetical approval")
        print("All scenarios: {gate_s}s gate + {guard_s}s guard = {workflow_s_per_scenario}s "
              "workflow time (proxy, not billed runner time)".format(**data))
        print("mode       width  elapsed_s  saved_s")
        for case in data["scenarios"]:
            print("{mode:<10} {width:>5} {elapsed_s:>10} {saved_s:>8}".format(**case))
