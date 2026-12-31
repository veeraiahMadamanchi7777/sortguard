import csv, json, os, random, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import tablegen as g
import sortguard as sg


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup); self.dir = Path(d.name)

    def files(self, pair):
        a, b = self.dir / "before.csv", self.dir / "after.csv"
        g.write_csv(a, pair.header, pair.before); g.write_csv(b, pair.header, pair.after)
        return a, b

    def run_pair(self, name, seed=1, theme=g.staff, n=120):
        p = g.make(name, seed, theme, n); a, b = self.files(p)
        return p, sg.compare(str(a), str(b), p.id)

    def text(self, before, after):
        a, b = self.dir / "a.csv", self.dir / "b.csv"
        a.write_text(before, encoding="utf-8"); b.write_text(after, encoding="utf-8")
        return str(a), str(b)

    def simple(self, col_before, col_after, ids=None):
        """Two-column table: id, x."""
        ids = ids or [f"k{i}" for i in range(len(col_before))]
        mk = lambda col: "id,x\n" + "".join(f"{i},{v}\n" for i, v in zip(ids, col))
        return sg.compare(*self.text(mk(col_before), mk(col_after)), "id")

    def cli(self, *args):
        return subprocess.run([sys.executable, str(HERE.parent / "sortguard.py"), *map(str, args)],
                              capture_output=True, text=True)

    @staticmethod
    def damaged(res): return {c["name"] for c in res["columns"] if c["verdict"] == "damaged"}
    @staticmethod
    def col(res, name): return next(c for c in res["columns"] if c["name"] == name)


class Detects(Base):
    def test_column_sorted_alone(self):
        for th in g.DEV_THEMES:
            p, r = self.run_pair("sort_one", theme=th)
            self.assertEqual(r["verdict"], "damaged"); self.assertEqual(self.damaged(r), p.damaged)
            self.assertEqual(self.col(r, next(iter(p.damaged)))["kind"], "sorted")

    def test_low_variety_column_sorted_in_place(self):
        p, r = self.run_pair("sort_low"); self.assertEqual(self.damaged(r), p.damaged)

    def test_descending_numbers(self):
        p, r = self.run_pair("sort_number_desc"); self.assertEqual(self.damaged(r), p.damaged)

    def test_shuffled_column(self):
        p, r = self.run_pair("shuffle_high"); self.assertEqual(self.damaged(r), p.damaged)
        self.assertEqual(self.col(r, next(iter(p.damaged)))["kind"], "shuffled")

    def test_block_sorted_together_includes_low_variety_member(self):
        p, r = self.run_pair("sort_block"); self.assertEqual(self.damaged(r), p.damaged)
        self.assertEqual(self.col(r, "team")["moved_with"] in {"name", "start_date"}, True)

    def test_accident_followed_by_a_proper_table_sort(self):
        p, r = self.run_pair("sort_then_resort_table"); self.assertEqual(self.damaged(r), p.damaged)

    def test_only_part_of_the_rows_sorted(self):
        p, r = self.run_pair("sort_part"); self.assertEqual(self.damaged(r), p.damaged)

    def test_with_edits_added_and_removed_rows(self):
        p, r = self.run_pair("sort_messy"); self.assertEqual(self.damaged(r), p.damaged)
        self.assertGreater(r["rows_added"], 0); self.assertGreater(r["rows_removed"], 0)

    def test_id_column_sorted_alone(self):
        p, r = self.run_pair("sort_id_only"); self.assertEqual(self.damaged(r), p.damaged)
        self.assertTrue(r["id_may_have_moved"])


class StaysQuiet(Base):
    def test_ordinary_updates_are_ok(self):
        for name in ["table_sorted", "rows_changed", "reprice", "date_shift", "status_progress"]:
            for th in g.DEV_THEMES:
                with self.subTest(name=name, theme=th.__name__):
                    self.assertEqual(self.run_pair(name, theme=th)[1]["verdict"], "ok")

    def test_ambiguous_updates_are_never_called_damaged(self):
        for name in ["bulk_reassign_low", "few_swaps", "rerank", "swap_low_then_sort_table"]:
            for th in g.DEV_THEMES:
                with self.subTest(name=name, theme=th.__name__):
                    self.assertNotEqual(self.run_pair(name, theme=th)[1]["verdict"], "damaged")

    def test_identical_files(self):
        r = self.simple(range(30), range(30)); self.assertEqual(r["verdict"], "ok"); self.assertEqual(r["repairs"], [])

    def test_rotation_between_groups_is_ok(self):
        old = [["A", "B", "C"][i * 7 % 3] for i in range(60)]
        self.assertEqual(self.simple(old, [{"A": "B", "B": "C", "C": "A"}[v] for v in old])["verdict"], "ok")

    def test_number_formatting_is_not_a_change(self):
        r = self.simple([str(1000 + i) for i in range(30)], [f"{1000+i}.0" for i in range(30)])
        self.assertEqual(self.col(r, "x")["moved_rows"], 0)

    def test_leading_zeros_are_text(self):
        r = self.simple([f"0{i}" for i in range(10, 40)], [str(i) for i in range(10, 40)])
        self.assertEqual(self.col(r, "x")["moved_rows"], 30)


class ReviewFindings(Base):
    def test_long_numeric_ids_stay_distinct(self):
        t = "id,x\n" + "".join(f"{12345678901234567000 + i},{i}\n" for i in range(20))
        self.assertEqual(sg.compare(*self.text(t, t), "id")["rows_matched"], 20)

    def test_long_numeric_values_that_differ_count_as_changes(self):
        r = self.simple([12345678901234567000 + i for i in range(20)], [12345678901234567500 + i for i in range(20)])
        self.assertEqual(self.col(r, "x")["moved_rows"], 20)

    def test_date_shift_with_some_blanks_is_ok(self):
        rng = random.Random(5); days = rng.sample(range(100), 100)
        iso = lambda d: str(g.date(2026, 1, 1) + g.timedelta(d))
        old, new = [iso(d) for d in days], [iso(d + 7) for d in days]
        for i in (3, 40): old[i] = ""
        self.assertEqual(self.simple(old, new)["verdict"], "ok")

    def test_blank_lines_are_skipped(self):
        t = "id,x\n" + "".join(f"k{i},{i}\n" for i in range(20)) + "\n"
        self.assertEqual(sg.compare(*self.text(t, t), "id")["rows_matched"], 20)

    def test_malformed_csv_raises_our_error(self):
        t = "id,x\n1," + "y" * 200000 + "\n"
        with self.assertRaises(sg.SortGuardError): sg.compare(*self.text(t, t), "id")

    def test_same_path_for_json_and_repair_is_refused_before_writing(self):
        p = g.make("sort_one", 1, g.staff, 120); a, b = self.files(p); new = self.dir / "same.csv"
        self.assertEqual(self.cli(a, b, "--json", new, "--repair", new).returncode, 2)
        self.assertFalse(new.exists())


class CannotTell(Base):
    def test_low_variety_shuffle(self):
        p, r = self.run_pair("shuffle_low"); self.assertEqual(r["verdict"], "cannot_tell")

    def test_rank_column(self):
        p, r = self.run_pair("rerank"); self.assertEqual(self.col(r, "review_rank")["verdict"], "cannot_tell")

    def test_tiny_table(self):
        r = self.simple(["d", "a", "c", "b", "e"], ["a", "b", "c", "d", "e"])
        self.assertEqual(r["verdict"], "cannot_tell"); self.assertTrue(r["warnings"])


class Repair(Base):
    def fixed(self, p, r):
        rows = {x[p.id]: dict(x) for x in p.after}
        for c in r["repairs"]: rows[c["id"]][c["column"]] = c["proposed"]
        return rows

    def test_clean_sort_is_fully_restored(self):
        rng = random.Random(3); old = [f"v{x}" for x in rng.sample(range(100, 999), 50)]
        r = self.simple(old, sorted(old)); fix = {c["id"]: c["proposed"] for c in r["repairs"]}
        self.assertEqual([fix.get(f"k{i}", sorted(old)[i]) for i in range(50)], old)
        self.assertEqual(r["needs_review"], [])

    def test_single_edit_is_placed_by_elimination(self):
        rng = random.Random(4); old = [f"v{x}" for x in rng.sample(range(100, 999), 50)]
        truth = list(old); truth[10] = "a-new-value"
        now = sorted(truth); r = self.simple(old, now); fix = {c["id"]: c["proposed"] for c in r["repairs"]}
        self.assertEqual([fix.get(f"k{i}", now[i]) for i in range(50)], truth)

    def test_messy_repair_never_silently_wrong(self):
        for seed in range(1, 9):
            p, r = self.run_pair("sort_messy", seed)
            rows = self.fixed(p, r); listed = {(n["column"], i) for n in r["needs_review"] for i in n["ids"]}
            for t in p.truth:
                for c in p.damaged:
                    if rows[t[p.id]][c] != t[c]:
                        self.assertIn((c, t[p.id]), listed, f"seed {seed}: wrong and not listed")

    def test_undamaged_columns_are_never_touched(self):
        p, r = self.run_pair("sort_messy"); self.assertLessEqual({c["column"] for c in r["repairs"]}, p.damaged)


class IdColumn(Base):
    def test_suggested(self):
        for th, want in [(g.staff, "employee_id"), (g.orders, "order_no")]:
            p = g.make("table_sorted", 1, th, 100); a, b = self.files(p); r = sg.compare(str(a), str(b))
            self.assertTrue(r["id_suggested"])
            if th is g.staff: self.assertEqual(r["id_column"], want)

    def test_word_id_inside_another_word_does_not_count(self):
        body = "paid,ref\n" + "".join(f"{i+500},r{i}\n" for i in range(20))
        other = "paid,ref\n" + "".join(f"{i+505},r{i}\n" for i in range(20))
        self.assertEqual(sg.compare(*self.text(body, other))["id_column"], "ref")

    def test_none_suitable_or_missing(self):
        t = "a,b\n" + "x,y\n" * 20
        with self.assertRaises(sg.SortGuardError): sg.compare(*self.text(t, t))
        with self.assertRaises(sg.SortGuardError): sg.compare(*self.text(t, t), "nope")

    def test_duplicate_ids_warn(self):
        t = "id,x\n" + "".join(f"k{i},{i}\n" for i in range(20)) + "k1,99\n"
        r = sg.compare(*self.text(t, t), "id"); self.assertEqual(r["rows_matched"], 19); self.assertTrue(r["warnings"])


class CommandLine(Base):
    def test_exit_codes_and_report(self):
        for name, code in [("sort_one", 1), ("table_sorted", 0), ("shuffle_low", 3)]:
            p = g.make(name, 1, g.staff, 120); a, b = self.files(p); out = self.cli(a, b, "--id", p.id)
            self.assertEqual(out.returncode, code, out.stderr); self.assertTrue(out.stdout.strip())
        self.assertEqual(self.cli("missing.csv", "nope.csv").returncode, 2)

    def test_json_stdout(self):
        p = g.make("sort_one", 1, g.staff, 120); a, b = self.files(p)
        self.assertEqual(json.loads(self.cli(a, b, "--json", "-").stdout)["verdict"], "damaged")

    def test_bad_csv_is_a_clean_error(self):
        for bad in ["", "id,id\n1,2\n", "id,x\n1,2,3\n", "id,x\n1\n"]:
            a, b = self.text(bad, "id,x\n1,2\n"); out = self.cli(a, b)
            self.assertEqual(out.returncode, 2, bad); self.assertNotIn("Traceback", out.stderr)

    def test_repair_writes_new_file_and_leaves_inputs(self):
        p = g.make("sort_part", 2, g.staff, 120); a, b = self.files(p); was = a.read_bytes(), b.read_bytes()
        new = self.dir / "fixed.csv"; out = self.cli(a, b, "--id", p.id, "--repair", new)
        self.assertEqual(out.returncode, 1, out.stderr); self.assertEqual((a.read_bytes(), b.read_bytes()), was)
        with open(new, newline="", encoding="utf-8") as f: got = list(csv.DictReader(f))
        self.assertEqual([r[p.id] for r in got], [r[p.id] for r in p.after])
        keep = [c for c in p.header if c not in p.damaged]
        self.assertEqual([[r[c] for c in keep] for r in got], [[r[c] for c in keep] for r in p.after])
        self.assertNotEqual(got, p.after)

    def test_repair_refuses_existing_paths(self):
        p = g.make("sort_one", 1, g.staff, 120); a, b = self.files(p); link = self.dir / "link.csv"; os.symlink(b, link)
        for target in (a, b, link):
            was = b.read_bytes(); out = self.cli(a, b, "--repair", target)
            self.assertEqual(out.returncode, 2); self.assertEqual(b.read_bytes(), was)

    def test_no_repair_file_when_ok(self):
        p = g.make("table_sorted", 1, g.staff, 120); a, b = self.files(p); new = self.dir / "x.csv"
        self.assertEqual(self.cli(a, b, "--repair", new).returncode, 0); self.assertFalse(new.exists())


if __name__ == "__main__":
    unittest.main()
