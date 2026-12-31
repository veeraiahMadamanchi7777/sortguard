# SortGuard

Sorting one spreadsheet column without the rest leaves every value sitting against the wrong row.
SortGuard compares an earlier and a later CSV of the same table, says which columns look like that
happened to them, and previews a repair. It is an early prototype.

**Status: it missed its false-alarm goal.** In a test on made-up tables it wrongly flagged 2 of 20 normal
updates (goal: at most 1 of 20). It caught 18 of 20 damaged tables (goal: at least 18).

[Watch the 56-second explainer](demo/sortguard-demo.mp4).

Python 3.9+ (tested on 3.15 only), standard library only, nothing to install. It runs locally.

## Use

    python3 sortguard.py before.csv after.csv --id employee_id
    python3 sortguard.py before.csv after.csv --id employee_id --repair fixed.csv
    python3 sortguard.py before.csv after.csv --json -

- Without `--id` it suggests an ID column and says which one it used.
- `--repair` writes a new file and refuses any path that already exists. Inputs are never changed.
- Exit codes: 0 ok, 1 looks damaged, 3 cannot tell, 2 input or usage error.

Rows are matched by ID, so sorting the whole table properly is not flagged. The signal is a column
with almost the same set of values as before, now attached to different IDs. [SPEC.md](SPEC.md) has the rules.

## Kill test

Run once on 2026-12-31, after the detector was committed, on synthetic tables of two types not used
in development. The 20 damage and 20 legitimate scenarios are the same kinds used in development.

| Measure | Result | Target | |
|---|---|---|---|
| Damaged pairs detected | 18/20 (90%) | at least 90% | met, with no margin |
| Legitimate updates flagged as damaged | 2/20 (10%) | at most 5% | **missed** |

- Both misses: a column with only a few different values was shuffled. SortGuard said "cannot tell".
- Both false alarms: every bin or seat was deliberately reassigned at once. That leaves the same data
  as an accidental shuffle, so this method cannot separate them.
- It also said "cannot tell" on 7 of the 20 legitimate updates, such as bulk reassignments and new rankings.
- In the 18 detected pairs the right columns were named every time. Of 5,887 wrong cells, 35 were still
  wrong after the repair, and all 35 were listed for review.

Repeat it with `python3 tests/killtest.py`. Tests: `python3 -m unittest discover tests`.

## Limits

- All results are synthetic. They do not show how often this accident happens in real files.
- 40 pairs is a small sample, and the authors chose the scenarios, so the rates depend on that mix.
- It needs an earlier copy of the table and a reliable ID column.
- Rows edited or added around the accident get a guessed value and are listed under "Review". With repeated
  values, a wrong guess can occasionally go unlisted (7 cells across 600 damaged development pairs), so check the result.
- Reformatting every value (for example, dates from `2026-01-05` to `1/5/2026`) hides the damage.
- UTF-8, comma-separated CSV only. No XLSX, Google Sheets or graphical page.

Built with Claude (spec, tests, review and fixes) and Cursor's agent (first implementation).
