from dataclasses import replace
import unittest

from replay import Candidate, MANUAL, load, report, reusable, schedule


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.rows = load()

    def test_history_and_work(self):
        rows = self.rows
        self.assertEqual(len({r.pr for r in rows}), 32)
        self.assertEqual([r.pr for r in rows if r.lane == MANUAL], [734, 753, 783])
        self.assertTrue(all(r.release < 0 and r.green < r.approved for r in rows))
        trace = schedule(rows, "shadow", 1)
        for r, step in zip(rows, trace):
            self.assertEqual((step["start"], step["green"], step["merged"]),
                             (r.start, r.green, r.merged))
        data = report(rows)
        self.assertEqual((data["observed_s"], data["gate_s"], data["guard_s"]),
                         (13484, 9478, 455))

    def test_order_window_and_manual_barriers(self):
        for scenario in report(self.rows)["scenarios"]:
            trace = scenario["trace"]
            width = scenario["width"]
            for i, (r, step) in enumerate(zip(self.rows, trace)):
                self.assertGreaterEqual(step["start"], r.release)
                self.assertGreaterEqual(step["merged"], max(step["approval"], step["green"]))
                if i:
                    self.assertGreater(step["merged"], trace[i-1]["merged"])
                if i >= width:
                    self.assertGreaterEqual(step["start"], trace[i-width]["merged"])
                if r.lane == MANUAL:
                    self.assertEqual(step["approval"], r.approved)
                    if i:
                        self.assertGreaterEqual(step["start"], trace[i-1]["merged"])
                    self.assertGreaterEqual(trace[i+1]["start"], step["merged"])
                elif scenario["mode"] == "recorded":
                    self.assertGreaterEqual(step["start"], r.approved)
            if scenario["mode"] != "early":
                self.assertLessEqual(scenario["saved_s"], 0)

    def test_late_release_holds_following_prefixes(self):
        rows = self.rows.copy()
        rows[3] = replace(rows[3], release=5000)
        trace = schedule(rows, "early", 8)
        self.assertLess(trace[2]["start"], 5000)
        self.assertTrue(all(step["start"] >= 5000 for step in trace[3:]))

    def test_early_sensitivity(self):
        self.assertEqual([schedule(self.rows, "early", n)[-1]["merged"] for n in (1, 2, 4, 8)],
                         [11863, 9511, 8404, 7818])


class PrefixTests(unittest.TestCase):
    def setUp(self):
        self.rows = load()
        self.a, self.b = [Candidate(r, r.head, "deps1", (str(r.pr),),
                                    gate="success", guard="success") for r in self.rows[2:4]]
        self.prefix = [self.a, self.b]

    def test_only_identical_ordered_prefix(self):
        self.assertTrue(reusable(self.prefix, self.prefix))
        self.assertFalse(reusable(self.prefix, self.prefix[::-1]))
        self.assertFalse(reusable([], []))

    def test_failure_then_dequeue_invalidates_descendants(self):
        for change in (dict(gate="failure"), dict(guard="cancelled"), dict(gate="unknown")):
            failed = [replace(self.a, **change), self.b]
            self.assertFalse(reusable(failed, failed))
            self.assertFalse(reusable(failed, [self.b]))
        self.assertFalse(reusable(self.prefix, [self.b]))

    def test_dependency_base_or_tree_change(self):
        self.assertFalse(reusable(self.prefix, [replace(self.a, dependencies="deps2"), self.b]))
        for field in ("base", "tree", "head", "squash"):
            changed = replace(self.a, row=replace(self.a.row, **{field: "changed"}))
            self.assertFalse(reusable(self.prefix, [changed, self.b]))

    def test_conflict_stale_approval_or_manual_work(self):
        for changed in (replace(self.b, conflicts=True), replace(self.b, approved_head="stale"),
                        replace(self.b, catalog_keys=self.a.catalog_keys),
                        replace(self.b, row=replace(self.b.row, lane=MANUAL)),
                        replace(self.b, row=replace(self.b.row, lane="unknown")),
                        replace(self.b, row=replace(self.b.row, base="wrong"))):
            prefix = [self.a, changed]
            self.assertFalse(reusable(prefix, prefix))


if __name__ == "__main__":
    unittest.main()
