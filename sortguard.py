#!/usr/bin/env python3
"""SortGuard: find columns sorted or shuffled on their own, and preview a repair."""

import argparse, csv, json, math, os, re, sys
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal


class SortGuardError(Exception):
    """Bad input or usage."""


ID_WORDS = {"id", "key", "code", "sku", "email"}
CAMEL = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[0-9]+")
NUM = re.compile(r"^[+-]?(?:(?:0|[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?|0\.\d+|\.\d+)$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def cell_key(text):
    t = text.strip()
    if t and NUM.match(t):
        return Decimal(t.replace(",", ""))  # exact: long IDs must stay distinct
    return t


def is_num(k):
    return isinstance(k, Decimal)


def parse_number(text):
    k = cell_key(text)
    return k if is_num(k) else None


def parse_iso_date(text):
    t = text.strip()
    if not ISO_DATE.match(t):
        return None
    try:
        return date.fromisoformat(t)
    except ValueError:
        return None


def name_words(name):
    words = []
    for part in re.split(r"[^A-Za-z0-9]+", name):
        if part:
            words.extend(w.lower() for w in (CAMEL.findall(part) or [part]) if w.isalpha())
    return words


def read_table(path):
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
    except OSError:
        raise SortGuardError("Cannot read file: %s" % path)
    except UnicodeError:
        raise SortGuardError("Cannot read file as UTF-8: %s" % path)
    except csv.Error as e:
        raise SortGuardError("Cannot parse %s as CSV: %s" % (path, e))
    rows = [r for r in rows if r]
    if not rows or all(not h.strip() for h in rows[0]):
        raise SortGuardError("No header row in %s" % path)
    header = rows[0]
    if len(header) != len(set(header)):
        raise SortGuardError("Duplicate header names in %s" % path)
    body = []
    for i, row in enumerate(rows[1:], start=2):
        if len(row) != len(header):
            raise SortGuardError("Row %d in %s has %d cells, header has %d" % (i, path, len(row), len(header)))
        body.append(row)
    return header, body


def col_index(header, name, path):
    try:
        return header.index(name)
    except ValueError:
        raise SortGuardError("ID column %r missing in %s" % (name, path))


def id_stats(rows, col):
    keys = [cell_key(r[col]) for r in rows]
    counts = Counter(keys)
    usable, blank, dup = {}, 0, 0
    for i, k in enumerate(keys):
        if k == "":
            blank += 1
        elif counts[k] > 1:
            dup += 1
        else:
            usable[k] = i
    return usable, blank, dup


def unique_nonblank(rows, col):
    keys = [cell_key(r[col]) for r in rows]
    return keys and all(k != "" for k in keys) and len(keys) == len(set(keys))


def suggest_id(bh, br, ah, ar):
    n_small = min(len(br), len(ar)) or 1
    scored = []
    for name in bh:
        if name not in ah:
            continue
        bi, ai = bh.index(name), ah.index(name)
        if not unique_nonblank(br, bi) or not unique_nonblank(ar, ai):
            continue
        shared = len({cell_key(r[bi]) for r in br} & {cell_key(r[ai]) for r in ar})
        if shared < 0.5 * n_small:
            continue
        scored.append((any(w in ID_WORDS for w in name_words(name)), shared, -bi, name))
    if not scored:
        raise SortGuardError("No suitable ID column; pass --id COLUMN")
    scored.sort(reverse=True)
    return scored[0][3]


def poisson_eq(c):
    if c <= 0:
        return 1.0
    return math.exp(c * math.log(c) - c - math.lgamma(c + 1))


def chance_recycled(t_counts, t_size):
    if t_size <= 0:
        return 0.0
    return sum(c * (1.0 - poisson_eq(c)) for c in t_counts.values()) / t_size


def neighbour_order_ratio(before_ids, after_ids):
    if len(before_ids) < 2:
        return 1.0
    pos = {k: i for i, k in enumerate(after_ids)}
    kept = pairs = 0
    for a, b in zip(before_ids, before_ids[1:]):
        if a in pos and b in pos:
            pairs += 1
            kept += pos[a] < pos[b]
    return 1.0 if pairs == 0 else kept / pairs


def ordered_ratio(values, reverse=False):
    seq = [v for v in values if str(v).strip() != ""]
    if len(seq) < 2:
        return 1.0
    keys = [cell_key(v) if not is_num(v) else v for v in seq]
    numeric = all(is_num(k) for k in keys)
    ok = 0
    for a, b in zip(keys, keys[1:]):
        left = a if numeric else (a.casefold() if isinstance(a, str) else str(a).casefold())
        right = b if numeric else (b.casefold() if isinstance(b, str) else str(b).casefold())
        ok += left >= right if reverse else left <= right
    return ok / (len(keys) - 1)


def in_order(values):
    return ordered_ratio(values) >= 0.97 or ordered_ratio(values, True) >= 0.97


def constant_shift(old_texts, new_texts, moved):
    """True if at least 80% of moved rows changed by one same amount (numbers or ISO dates)."""
    for parse in (parse_number, parse_iso_date):
        pairs = [(parse(old_texts[i]), parse(new_texts[i])) for i in moved]
        diffs = Counter(n - o for o, n in pairs if o is not None and n is not None)
        if diffs and diffs.most_common(1)[0][1] / len(moved) >= 0.8:
            return True
    return False


def consistent_replacement(old_keys, new_keys, moved):
    distinct = len({old_keys[i] for i in moved})
    if distinct == 0 or len(moved) / distinct < 3:
        return False
    mapping = defaultdict(Counter)
    for i in moved:
        mapping[old_keys[i]][new_keys[i]] += 1
    followed = sum(new_keys[i] == mapping[old_keys[i]].most_common(1)[0][0] for i in moved)
    return followed / len(moved) >= 0.9


def is_counter(old_keys):
    vals = [k for k in old_keys if k != ""]
    if not vals or not all(is_num(k) and k == int(k) for k in vals) or len(vals) != len(set(vals)):
        return False
    span = int(max(vals) - min(vals)) + 1
    return span > 0 and len(vals) / span >= 0.9


def sorted_in_place(after_rows, col, matched_after, moved_after, old_by_after, id_order_same):
    if not id_order_same or not moved_after:
        return False
    moved_pos = sorted(i for i in matched_after if i in moved_after)
    lo, hi = moved_pos[0], moved_pos[-1]
    new_vals = [after_rows[i][col] for i in range(lo, hi + 1)]
    old_vals = [old_by_after[i][col] if i in old_by_after else "" for i in range(lo, hi + 1)]
    return in_order(new_vals) and not in_order(old_vals)


def classify_column(name, old_texts, new_texts, old_keys, new_keys, moved, n, t_keys, s_keys,
                    id_order_same, after_rows, col, matched_after, moved_after, old_by_after):
    m = len(moved)
    out = {"name": name, "verdict": "ok", "kind": None, "moved_rows": m,
           "recycled": 0.0, "reason": "", "moved_with": None}
    if m == 0:
        out["reason"] = "No matched rows changed in this column."
        return out
    if m < 6:
        out["reason"] = "Only a few cells changed."
        return out
    s_count, t_count = Counter(s_keys), Counter(t_keys)
    recycled = sum(min(s_count[k], t_count[k]) for k in s_count) / m
    out["recycled"] = recycled
    chance = chance_recycled(t_count, sum(t_count.values()))
    excess = 0.0 if chance >= 1.0 - 1e-15 else (recycled - chance) / (1.0 - chance)
    if recycled < 0.8:
        out["reason"] = "Mostly new values: looks like edits."
        return out
    if constant_shift(old_texts, new_texts, moved):
        out["reason"] = "Values look like they shifted by a constant amount."
        return out
    if consistent_replacement(old_keys, new_keys, moved):
        out["reason"] = "Each old value looks like it was renamed or rotated the same way."
        return out
    if is_counter(old_keys):
        out.update(verdict="cannot_tell",
                   reason="This looks like a rank or position counter; those recycle values by design.")
        return out
    if m < 10 or m / n < 0.1:
        out.update(verdict="cannot_tell",
                   reason="Too few rows changed to tell a sort or shuffle from ordinary edits.")
        return out
    if sorted_in_place(after_rows, col, matched_after, moved_after, old_by_after, id_order_same) and recycled >= 0.9:
        out.update(verdict="damaged", kind="sorted",
                   reason="This column looks like it was sorted on its own, so values sit against the wrong rows.")
        return out
    distinct_t = len(t_count)
    if distinct_t >= 8 and excess >= 0.6:
        out.update(verdict="damaged", kind="shuffled",
                   reason="This column looks like it was shuffled on its own; a deliberate reassignment looks the same.")
        return out
    if distinct_t < 8 or excess >= 0.3:
        out.update(verdict="cannot_tell",
                   reason="Values were reused in a way that might be a shuffle, but it is not clear.")
        return out
    out["reason"] = "Changes look like ordinary updates."
    return out


def mostly_unique(keys):
    if not keys:
        return False
    counts = Counter(keys)
    return sum(1 for k in keys if counts[k] == 1) / len(keys) >= 0.9


def mark_moved_together(columns, matched, before_rows, after_rows, ib, ia):
    by_name = {c["name"]: c for c in columns}
    for a in [c for c in columns if c["verdict"] == "damaged"]:
        old_a = [cell_key(before_rows[bi][ib[a["name"]]]) for _, bi, _ in matched]
        if not mostly_unique(old_a):
            continue
        counts = Counter(old_a)
        value_to_old = {cell_key(before_rows[bi][ib[a["name"]]]): bi
                        for _, bi, _ in matched
                        if counts[cell_key(before_rows[bi][ib[a["name"]]])] == 1}
        for x in columns:
            if x["name"] == a["name"]:
                continue
            known = []
            for _, bi, ai in matched:
                src = value_to_old.get(cell_key(after_rows[ai][ia[a["name"]]]))
                if src is not None:
                    known.append((bi, ai, src))
            if len(known) < 5:
                continue
            follow, differing = 0, []
            for bi, ai, src in known:
                x_new = cell_key(after_rows[ai][ia[x["name"]]])
                x_src = cell_key(before_rows[src][ib[x["name"]]])
                x_old = cell_key(before_rows[bi][ib[x["name"]]])
                follow += x_new == x_src
                if x_src != x_old:
                    differing.append(x_new == x_src)
            if follow / len(known) < 0.95 or len(differing) < 5 or sum(differing) / len(differing) < 0.9:
                continue
            target = by_name[x["name"]]
            if target["verdict"] != "damaged":
                target.update(verdict="damaged", kind="moved_together", moved_with=a["name"],
                              reason="This column looks like it moved together with %s, so values sit against the wrong rows." % a["name"])
            elif target["moved_with"] is None and target["kind"] in ("sorted", "shuffled"):
                target["moved_with"] = a["name"]


def spelling_map(rows, col):
    found = {}
    for r in rows:
        found.setdefault(cell_key(r[col]), r[col])
    return found


def propose_column(name, cb, ca, before_rows, after_rows, matched, added, id_col):
    earlier_set = {cell_key(r[cb]) for r in before_rows}
    n_count = Counter(cell_key(r[ca]) for r in after_rows)
    later_spell, earlier_spell = spelling_map(after_rows, ca), spelling_map(before_rows, cb)

    def spell(key):
        if key == "":
            return ""
        return later_spell.get(key, earlier_spell.get(key, key if isinstance(key, str) else str(key)))

    old_of, cur_of, id_of = {}, {}, {}
    for _, bi, ai in matched:
        old_of[ai] = cell_key(before_rows[bi][cb])
        cur_of[ai] = cell_key(after_rows[ai][ca])
        id_of[ai] = after_rows[ai][id_col]
    holders = defaultdict(list)
    for ai, v in old_of.items():
        holders[v].append(ai)

    proposed, holes, review_ids = {}, set(), []
    for v, rows in holders.items():
        k, a = len(rows), n_count.get(v, 0)
        if a >= k:
            for ai in rows:
                proposed[ai] = v
            continue
        shortfall = k - a
        keepers, others = [], []
        for ai in rows:
            if cur_of[ai] not in earlier_set and shortfall > 0:
                keepers.append(ai)
                shortfall -= 1
            else:
                others.append(ai)
        for ai in keepers:
            proposed[ai] = cur_of[ai]
        for ai in others:
            proposed[ai] = v
        uncertain = rows if shortfall > 0 else keepers
        holes.update(uncertain)
        review_ids.extend(id_of[ai] for ai in uncertain)

    for ai, row in enumerate(after_rows):
        if cell_key(row[id_col]) not in added:
            continue
        cur = cell_key(row[ca])
        id_of[ai] = row[id_col]
        proposed[ai] = "" if cur in earlier_set else cur
        holes.add(ai)
        review_ids.append(row[id_col])

    used = Counter()
    for ai, row in enumerate(after_rows):
        used[proposed[ai] if ai in proposed else cell_key(row[ca])] += 1
    unplaced = []
    for key, cnt in n_count.items():
        unplaced.extend([key] * max(0, cnt - used.get(key, 0)))

    hole_or_added = list(holes)
    if len(hole_or_added) == 1 and len(unplaced) == 1:
        ai = hole_or_added[0]
        proposed[ai] = unplaced[0]
        unplaced = []
        review_ids = [i for i in review_ids if i != id_of[ai]]
        holes.discard(ai)

    repairs = []
    for ai, row in enumerate(after_rows):
        if ai not in proposed:
            continue
        new_text = spell(proposed[ai])
        if new_text != row[ca]:
            repairs.append({"id": row[id_col], "column": name, "current": row[ca], "proposed": new_text})

    review_ids = list(dict.fromkeys(review_ids))
    review = []
    if review_ids or unplaced:
        review.append({
            "column": name, "ids": review_ids,
            "note": "These rows were edited or added, so their proposed value is a guess. Check them.",
            "unplaced_values": [spell(v) for v in unplaced],
        })
    return repairs, review


def compare(before_path, after_path, id_column=None):
    bh, br = read_table(before_path)
    ah, ar = read_table(after_path)
    suggested = id_column is None
    if suggested:
        id_column = suggest_id(bh, br, ah, ar)
    bi, ai = col_index(bh, id_column, before_path), col_index(ah, id_column, after_path)
    b_use, b_blank, b_dup = id_stats(br, bi)
    a_use, a_blank, a_dup = id_stats(ar, ai)
    warnings = []
    if b_blank or a_blank:
        warnings.append("Rows with a blank ID were left out of matching.")
    if b_dup or a_dup:
        warnings.append("Rows with an ID repeated within a file were left out of matching.")
    matched_ids = [k for k in b_use if k in a_use]
    if not matched_ids:
        raise SortGuardError("No shared IDs between the two files")
    matched = sorted(((k, b_use[k], a_use[k]) for k in matched_ids), key=lambda t: t[1])
    n = len(matched)
    added_ids, removed_ids = set(a_use) - set(b_use), set(b_use) - set(a_use)
    result = {
        "verdict": "ok", "id_column": id_column, "id_suggested": suggested,
        "rows_matched": n, "rows_added": len(added_ids), "rows_removed": len(removed_ids),
        "warnings": warnings, "id_may_have_moved": False, "columns": [], "repairs": [],
        "needs_review": [],
    }
    if n < 10:
        result["verdict"] = "cannot_tell"
        result["warnings"].append("Fewer than 10 matched rows; not enough to flag columns.")
        return result

    shared = [c for c in ah if c in bh and c != id_column]
    ib = {c: bh.index(c) for c in shared}
    ia = {c: ah.index(c) for c in shared}
    after_order = [k for k, _, _ in sorted(matched, key=lambda t: t[2])]
    id_order_same = neighbour_order_ratio([k for k, _, _ in matched], after_order) >= 0.95
    old_by_after = {aix: br[bix] for _, bix, aix in matched}
    matched_after = [aix for _, _, aix in matched]

    columns = []
    for name in shared:
        cb, ca = ib[name], ia[name]
        old_texts = [br[bix][cb] for _, bix, _ in matched]
        new_texts = [ar[aix][ca] for _, _, aix in matched]
        old_keys, new_keys = [cell_key(t) for t in old_texts], [cell_key(t) for t in new_texts]
        moved = [i for i in range(n) if old_keys[i] != new_keys[i]]
        t_keys = [old_keys[i] for i in moved] + [cell_key(br[b_use[r]][cb]) for r in removed_ids]
        s_keys = [new_keys[i] for i in moved]
        columns.append(classify_column(
            name, old_texts, new_texts, old_keys, new_keys, moved, n, t_keys, s_keys,
            id_order_same, ar, ca, matched_after, {matched[i][2] for i in moved}, old_by_after,
        ))
    mark_moved_together(columns, matched, br, ar, ib, ia)

    def constant(name):
        keys = {cell_key(br[bix][ib[name]]) for _, bix, _ in matched}
        keys |= {cell_key(ar[aix][ia[name]]) for _, _, aix in matched}
        return len(keys) <= 1

    variable = [c for c in columns if not constant(c["name"])]
    result["id_may_have_moved"] = len(variable) >= 2 and all(c["verdict"] == "damaged" for c in variable)
    if any(c["verdict"] == "damaged" for c in columns):
        result["verdict"] = "damaged"
    elif any(c["verdict"] == "cannot_tell" for c in columns):
        result["verdict"] = "cannot_tell"

    repairs, review = [], []
    for col in columns:
        if col["verdict"] != "damaged":
            continue
        r, v = propose_column(col["name"], ib[col["name"]], ia[col["name"]], br, ar, matched, added_ids, ai)
        repairs.extend(r)
        review.extend(v)
    result.update(columns=columns, repairs=repairs, needs_review=review)
    return result


def write_repair(result, after_path, out_path):
    header, rows = read_table(after_path)
    id_col = result["id_column"]
    if id_col not in header:
        raise SortGuardError("ID column %r missing in %s" % (id_col, after_path))
    ii = header.index(id_col)
    changes = defaultdict(dict)
    for item in result["repairs"]:
        changes[cell_key(item["id"])][item["column"]] = item["proposed"]
    try:
        with open(out_path, "x", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            for row in rows:
                out = list(row)
                for col, val in changes.get(cell_key(row[ii]), {}).items():
                    if col in header:
                        out[header.index(col)] = val
                w.writerow(out)
    except FileExistsError:
        raise SortGuardError("Refusing to write %s: path already exists" % out_path)


def format_report(result, repaired_path=None):
    v = result["verdict"]
    lines = [{
        "ok": "No column looks like it was sorted or shuffled on its own.",
        "cannot_tell": "It is not clear whether any column was sorted or shuffled on its own.",
        "damaged": "One or more columns look like they were sorted or shuffled on their own.",
    }[v]]
    lines.append(("Suggested ID column: %s." if result["id_suggested"] else "ID column: %s.") % result["id_column"])
    lines.append("Matched %d rows (%d added, %d removed)." % (
        result["rows_matched"], result["rows_added"], result["rows_removed"]))
    lines.extend("Warning: %s" % w for w in result["warnings"])
    if result["id_may_have_moved"]:
        lines.append("The ID column itself may be what moved.")
    for c in result["columns"]:
        if c["verdict"] != "ok":
            lines.append("%s: %s. %s" % (c["name"], c["verdict"], c["reason"]))
    lines.append("%d cells would change." % len(result["repairs"]))
    for item in result["repairs"][:5]:
        lines.append("  %s / %s: %r -> %r" % (item["id"], item["column"], item["current"], item["proposed"]))
    for item in result["needs_review"]:
        lines.append("Review %s (ids: %s): %s Unplaced: %s" % (
            item["column"], ", ".join(item["ids"]) or "-", item["note"],
            ", ".join(item["unplaced_values"]) or "-"))
    lines.append("A repaired copy was written to %s." % repaired_path if repaired_path else "Nothing was changed.")
    return "\n".join(lines) + "\n"


class QuietParser(argparse.ArgumentParser):
    def error(self, message):
        raise SortGuardError(message)


def main(argv=None):
    p = QuietParser(prog="sortguard.py")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--id", dest="id_column")
    p.add_argument("--json", dest="json_path")
    p.add_argument("--repair", dest="repair_path")
    try:
        args = p.parse_args(argv)
        jp, rp = args.json_path, args.repair_path
        if jp and jp != "-" and os.path.lexists(jp):
            raise SortGuardError("Refusing to write %s: path already exists" % jp)
        if jp and rp and os.path.abspath(jp) == os.path.abspath(rp):
            raise SortGuardError("--json and --repair need different paths")
        if rp and os.path.lexists(rp):
            raise SortGuardError("Refusing to write %s: path already exists" % rp)
        result = compare(args.before, args.after, args.id_column)
        repaired = None
        if rp and result["verdict"] == "damaged":
            write_repair(result, args.after, rp)
            repaired = rp
        if jp == "-":
            json.dump(result, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            sys.stdout.write(format_report(result, repaired))
            if rp and result["verdict"] != "damaged":
                sys.stdout.write("No repair file written because the verdict is not damaged.\n")
            if jp:
                with open(jp, "x", encoding="utf-8") as f:
                    json.dump(result, f, indent=2)
                    f.write("\n")
        return {"ok": 0, "damaged": 1, "cannot_tell": 3}[result["verdict"]]
    except SortGuardError as e:
        sys.stderr.write(str(e).splitlines()[0] + "\n")
        return 2
    except Exception as e:
        sys.stderr.write("Error: %s\n" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
