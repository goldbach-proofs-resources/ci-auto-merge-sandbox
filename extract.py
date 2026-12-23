"""Rebuild the offline fixture from the frozen public export and a local Git clone."""

import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys

GATE = "Deterministic PR Auto-Gate"
GUARD = "Main Branch Guard"


def require(condition, context):
    if not condition:
        raise ValueError(f"Inconsistent source data for {context}")


def timestamp(value):
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def extract(source, repo):
    def git(*args):
        return subprocess.check_output(["git", "--no-lazy-fetch", "-C", repo, *args])

    def files(ref):
        # Compare modes and object IDs as well as paths. Never check out a PR.
        entries = git("ls-tree", "-rz", ref).split(b"\0")
        return {path.decode(): entry for entry, path in
                (item.split(b"\t", 1) for item in entries if item)}

    def read(path):
        return json.loads((source / path).read_text(encoding="utf8"))

    def pages(prefix):
        return {p["number"]: p for path in sorted(source.glob(prefix + "?.json"))
                for p in read(path.name)["data"]["repository"]["pullRequests"]["nodes"]}

    def table(name):
        with (source / name).open(encoding="utf8", newline="") as stream:
            return {int(r["pr"]): r for r in csv.DictReader(stream)}

    prs = {p["number"]: p for p in read("cohort.json")}
    reviews, commits = pages("review"), pages("commit")
    sync, delivery = table("sync.csv"), table("delivery.csv")
    runs = [r for line in (source / "runs.json").read_text(encoding="utf8").splitlines()
            for r in json.loads(line)]
    main = {int(n): (sha, int(t)) for sha, _, t, n in
            (line.split() for line in (source / "main.txt").read_text().splitlines())}
    previous = 757
    base, origin = main[previous]
    index = files(base)
    touched = set()
    for receipt in read("chain_receipts.json"):
        n = receipt["pr"]
        p, s, d = prs[n], sync[n], delivery[n]
        commit = commits[n]["commits"]["nodes"][-1]["commit"]
        prior, parent = [node["oid"] for node in commit["parents"]["nodes"]]
        head = p["headRefOid"]
        require(head == commit["oid"] and parent == base and int(s["prev"]) == previous, n)
        squash, when = main[n]
        parent, tree, stamp = git("show", "-s", "--format=%P %T %ct", squash).decode().split()
        require((parent, int(stamp)) == (base, when), n)

        # All 147 changed files in this particular chain were added or modified.
        # Overlay only the PR's declared paths. Reject overlaps and unexpected edits.
        paths = {f["path"] for f in p["files"]["nodes"]}
        current = files(tree)
        require(len(paths) == p["changedFiles"] and paths.isdisjoint(touched), n)
        for path in paths:
            require(current[path] != index.get(path), n)
            index[path] = current[path]
        require(index == current, n)
        touched.update(paths)

        final = [r for r in runs if r["head_sha"] == head]
        require(len(final) == 2 and all(r["conclusion"] == "success"
                and r["run_attempt"] == 1 for r in final), n)
        pair = {r["name"]: r for r in final}
        gate, guard = pair[GATE], pair[GUARD]
        require(gate["id"] == receipt["rid"] == int(s["final_id"]) == int(d["gate_id"]), n)
        require(not receipt["fail"] and receipt["verdict"] == (
            "ESCALATE_TO_HUMAN_OWNER" if receipt["lane"] == "RESEARCH_HANDOFF"
            else "READY_TO_CONFIRM_MERGE"), n)
        start = min(timestamp(r["created_at"]) for r in final)
        green = max(timestamp(r["updated_at"]) for r in final)
        require(green - start == float(d["wait_for_two"]), n)
        before = [r for r in runs if r["head_sha"] == prior and r["conclusion"] == "success"
                  and timestamp(p["createdAt"]) - 2 <= timestamp(r["created_at"])
                  and timestamp(r["updated_at"]) < start]
        require({r["name"] for r in before} == {GATE, GUARD}, n)
        ready = max(timestamp(r["updated_at"]) for r in before)
        require(timestamp(gate["created_at"]) - ready == float(s["prior_green_to_sync"]), n)
        events = reviews[n]["timelineItems"]["nodes"]
        release = max([ready, timestamp(p["createdAt"])] + [
            timestamp(e["createdAt"]) for e in events if e["__typename"] == "ReadyForReviewEvent"])
        review, = [e for e in events if e["__typename"] == "PullRequestReview"]
        require(review["state"] == p["reviewDecision"] == "APPROVED" and not p["isDraft"], n)
        approved = timestamp(review["submittedAt"])
        require(timestamp(d["merged"]) - approved == float(d["approval_to_merge"]), n)

        def elapsed(run):
            return timestamp(run["updated_at"]) - timestamp(run["run_started_at"])

        yield dict(pr=n, lane=receipt["lane"], release=release-origin, approved=approved-origin,
                   start=start-origin, green=green-origin, merged=when-origin,
                   gate_s=elapsed(gate), guard_s=elapsed(guard), gate_id=gate["id"],
                   guard_id=guard["id"], head=head, base=base, squash=squash, tree=tree)
        previous, base = n, squash
    require(previous == 800 and len(touched) == 147, "end of chain")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("toolkit_clone", type=Path)
    args = parser.parse_args()
    rows = list(extract(args.snapshot, args.toolkit_clone))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
