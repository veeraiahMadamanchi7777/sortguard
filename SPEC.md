# SortGuard version one: specification

Given an earlier and a later CSV of the same table, find columns that were sorted or
shuffled on their own, so values sit against the wrong rows, and preview a repair.
One file, `sortguard.py`, Python 3.9+ standard library only. No network, no AI.

## Command

    python3 sortguard.py BEFORE.csv AFTER.csv [--id COLUMN] [--json PATH|-] [--repair NEW.csv]

- Prints a plain-language report. `--json PATH` also writes the JSON result to a new file;
  `--json -` prints only JSON to stdout.
- `--repair` writes a repaired copy of AFTER. It refuses (exit 2) if the path exists at all,
  including either input. If the verdict is not `damaged` it writes nothing and says so.
  `--json PATH` also refuses an existing path. Check both paths before writing anything.
- Exit codes: 0 `ok`, 1 `damaged`, 3 `cannot_tell`, 2 usage or input error (one clear line on
  stderr, never a traceback).

## Library

`compare(before_path, after_path, id_column=None) -> dict` (JSON-serialisable). Bad input raises
`SortGuardError`. Keys:

- `verdict`: `damaged` | `cannot_tell` | `ok`: damaged if any column is damaged, else
  cannot_tell if any column is, else ok.
- `id_column`, `id_suggested` (bool), `rows_matched`, `rows_added`, `rows_removed`,
  `warnings` (list of str)
- `id_may_have_moved` (bool)
- `columns`: list of `{name, verdict, kind, moved_rows, recycled, reason, moved_with}`.
  `kind` is `sorted` | `shuffled` | `moved_together` | null. `moved_with` is a column name or null.
  `reason` is one plain sentence.
- `repairs`: list of `{id, column, current, proposed}` (cells that would change)
- `needs_review`: list of `{column, ids, note, unplaced_values}`

`write_repair(result, after_path, out_path)` applies `repairs` to a copy of AFTER, keeping row and
column order and every other cell exactly. Must fail if out_path exists (open with mode "x").

## Reading

`utf-8-sig`, `csv` module, comma. Blank lines are skipped. Errors: unreadable file, no header, duplicate header names, a row
with a different number of cells from the header, ID column missing in either file, no shared IDs.
Rows with a blank ID, or an ID repeated within a file, are left out of matching with a warning.
Fewer than 10 matched rows: overall verdict `cannot_tell` with a warning, no columns flagged.

Cells compare by key: trimmed text; plain numbers compare numerically (`1,200` = `1200.0`), but
text with leading zeros (`007`) stays text.

ID suggestion: columns in both files, non-blank and unique in both, sharing at least half of the
smaller file's values. Prefer a name with the word id, key, code, sku or email (split on
non-letters and camelCase), then more shared values, then leftmost. None: raise, asking for `--id`.

## Detection, per shared non-ID column

n = matched IDs. Moved rows = matched rows whose key changed; m = their number.
S = new keys on moved rows. T = old keys on moved rows plus old keys of removed rows.

- `recycled` = |S ∩ T| / m as multisets.
- `chance` = expected recycled if values were redrawn at random: over the counts c of T,
  sum c(1 - c^c e^-c / c!) / |T| (use logs/lgamma).
- `excess` = (recycled - chance) / (1 - chance).
- `sorted_in_place`: the later file's order of matched IDs is the same as earlier (at least 95% of
  neighbouring pairs keep relative order), AND within the span from first to last moved row the
  new values are in order (ascending or descending; at least 97% of neighbouring pairs; compare as
  numbers if all are numbers, or as case-folded text; blanks ignored), AND the old values in that
  span were not.

Decide in this order:

1. m = 0: ok. m < 6: ok ("only a few cells changed").
2. recycled < 0.8: ok ("mostly new values: looks like edits").
3. Constant shift: values are numbers or ISO dates and at least 80% of moved rows changed by the
   same amount: ok.
4. Consistent replacement: m / distinct old values on moved rows >= 3, and at least 90% of moved
   rows follow their old value's most common new value: ok (rename or rotation).
5. Counter: old column's non-blank values are all distinct whole numbers filling at least 90% of
   their min..max range: cannot_tell (ranks and positions recycle values by design).
6. m < 10, or m / n < 0.1: cannot_tell.
7. sorted_in_place and recycled >= 0.9: damaged, `sorted`.
8. At least 8 distinct values in T and excess >= 0.6: damaged, `shuffled`.
9. Fewer than 8 distinct values, or excess >= 0.3: cannot_tell. Otherwise ok.

Then, moved together: take each damaged column A whose old keys are mostly unique, and work out from
A's unique old values which old row each later row's value came from. For any other column X
that is not damaged, over the matched rows with a known source: if at least 95% of X's new values
equal X's old value at that source row, AND among those rows where the source row's X differs from
the row's own old X (need at least 5) at least 90% follow the source, X is damaged, kind
`moved_together`, `moved_with` = A. Blocks of damaged columns may also set `moved_with`.

`id_may_have_moved`: every column that is not constant is damaged and there are at least 2 of
them. The report then says the ID column itself may be what moved.

## Repair proposal, per damaged column

Each matched row should get its earlier value back when that value is still in the later column.
Let N be the multiset of the later column's keys (all rows). For each earlier value v, held by k
matched rows, with a = count in N:

- a >= k: all k rows get v.
- a < k: a "hole": some of those rows were really edited. A candidate whose current value never
  occurs in the earlier column keeps it (an in-place edit), as long as shortfall remains.
  Any others get v. List the keepers in `needs_review`, and if shortfall remains all k rows:
  a kept value is a guess, since a sorted-in edit can land on another edited row.
- After placement, unused later values are `unplaced_values`. If exactly one row in the whole
  column is a hole or an added row, and exactly one value is unplaced, put it there.
- Added rows: keep the current value if it never occurs in the earlier column; otherwise propose blank.
  Always list them in `needs_review`.

Proposed text uses the later file's own spelling of the value where it exists, else the earlier's.

The report must say how many cells would change, show up to 5 examples, list the review items,
and say that nothing was changed unless `--repair` wrote a file. It must say "looks like" rather
than claim certainty, and for `shuffled` mention that a deliberate reassignment looks the same.

## Out of scope

XLSX, graphical page, Google Sheets, AI, more than two versions, tables without an ID.
