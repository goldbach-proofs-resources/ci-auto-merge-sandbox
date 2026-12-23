# Did concurrent verification help this batch?

**Recorded approvals leave no time saving.** All 32 approvals were submitted after both final checks passed. Starting checks earlier cannot move the last approval. Waiting to start until approval would add 349 seconds in this model.

Run the offline model with Python 3.10+ and the bundled [chain.csv](chain.csv).

```sh
python replay.py
python replay.py --json
python -B -m unittest -v
```

## Results in seconds

The observed span from [#757](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/pull/757) through [#800](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/pull/800) was **13,484 s** on 2026-12-16. Width limits the number of prepared or in-flight prefixes awaiting ordered landing. Each prefix still gets both checks.

| Admission rule | Width 1 | Width 2 | Width 4 | Width 8 |
|---|---:|---:|---:|---:|
| Wait for recorded approval before queue preparation (`recorded`) | 13,833 | 13,833 | 13,833 | 13,833 |
| Allow checks before recorded approval (`shadow`) | 13,484 | 13,484 | 13,484 | 13,484 |
| Hypothetical approval at release (`early`) | 11,863 | 9,511 | 8,404 | 7,818 |

Width 1 in `shadow` reproduces every historical start, green and squash timestamp. The optimistic `early` case assumes fresh, applicable approvals at release for 28 math and one documentation PR. Early review alone would save 1,621 s. Width 4 would save another 3,459 s under that assumption. Actual reviewer availability and the validity of approval after a base change are unknown. The export lacks the approved commit SHA and code-owner evidence. No scenario establishes permission to merge.

Each case consumes the same **9,933 workflow seconds** (9,478 gate + 455 guard, 64 final runs, one attempt each). This proxy sums each run from start through update. It includes startup overhead and lacks per-job billing data. It cannot establish runner-minute savings. A failed predecessor would waste speculative work. The timing estimates assume no failures, contention or extra rechecks.

## Timing and invalidation

- Times are integer seconds from [the squash of #757](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/commit/3102dd9e720df3451beafc33468fcb4fd5e30535) at 04:25:27 UTC. Release is the later of pre-sync success on both checks and the last ready event (creation if absent). All releases precede the batch.
- Prepare each cumulative prefix in order, after release, admission and slot availability. Charge the observed interval from the previous squash to first workflow creation. Checks overlap across prefixes. Keep the observed time to both successes, then wait for approval and the previous landing before charging the observed approval-to-squash tail.
- Research handoffs #734, #753 and #783 stay outside the queue. They drain the window, run alone in historical order, retain recorded approval times and block successors through landing.
- Synthetic tests for `reusable` require an identical ordered prefix and current head approval. They reject failed or withdrawn predecessors, changed dependencies or trees, path or catalog conflicts, missing checks, stale approvals and manual lanes. This separate safety test cannot validate historical reviews. Timings never grant or reuse real check results.

## Data provenance

The frozen public [toolkit history](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/compare/3102dd9e720df3451beafc33468fcb4fd5e30535...add81a1a14b0f86889ff407c1317cc32a45016d1) supplies the ordered squash, base and tree IDs. The `pr` column identifies the corresponding pull request. The `gate_id` and `guard_id` columns identify Actions runs such as [the final gate](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/actions/runs/49749592289) and [guard](https://github.com/goldbach-proofs-resources/goldbach-grh-circle-toolkit/actions/runs/49749593855). Author fields, titles and review text are omitted.

To rebuild the CSV with the original 2026-12-23 UTC export and a full local clone, run the optional command below. It reads local files and Git objects only.

```sh
python extract.py ../resources-e2e-20261224 ../resources-toolkit > rebuilt.csv
```

The extractor joins `chain_receipts.json`, `sync.csv`, `delivery.csv`, `cohort.json`, `runs.json`, `review*.json`, `commit*.json` and `main.txt`. For each PR it checks the sync parents and final workflow head, then overlays only the PR's declared paths from its historical squash onto the preceding file map. All 147 changed paths are disjoint. The entire path, mode and object-ID map matches each of the 32 recorded main trees. This retrospective check uses landed changes. It cannot establish that a newly generated merge group or an unavailable historical PR branch would produce the same tree.
