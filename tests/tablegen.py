"""Seeded test tables. Each scenario returns a Pair with the ground truth."""
import copy, csv, random
from dataclasses import dataclass, field
from datetime import date, timedelta

FIRST = "Ana Ben Chi Dev Eva Finn Gita Hugo Ines Jon Kira Liam Mei Noor Omar Pia Quinn Ravi Sara Tom Uma Vic Wen Yara Zed".split()
LAST = "Adler Brown Costa Diaz Evans Fox Gupta Hill Ito Jones Khan Lopez Moss Nair Okafor Patel Reyes Singh Tran Usman Vega Wong Young".split()


@dataclass
class Theme:
    header: list
    rows: list
    id: str
    high: list   # mostly distinct values
    number: str  # numeric, some repeats
    low: str     # a handful of values
    date: str
    rank: str    # 1..n
    slot: str    # unique assignable thing
    fresh: object = None  # fresh(rng, column, serial) -> new value


@dataclass
class Pair:
    name: str
    before: list        # list of dicts
    after: list
    truth: list         # what after should have been
    header: list
    id: str
    damaged: set = field(default_factory=set)


def staff(rng, n):
    header = ["employee_id", "name", "email", "team", "salary", "start_date", "review_rank", "desk"]
    names = rng.sample([f"{a} {b}" for a in FIRST for b in LAST], n)
    ranks = rng.sample(range(1, n + 1), n)
    desks = rng.sample(range(100, 100 + n * 2), n)
    rows = [dict(zip(header, [
        f"E{1000+i}", nm, nm.lower().replace(" ", ".") + "@example.com",
        rng.choice(["Sales", "Support", "Finance", "Ops"]), str(rng.randrange(400, 1200) * 100),
        str(date(2019, 1, 1) + timedelta(rng.randrange(2000))), str(ranks[i]), f"D-{desks[i]}"]))
        for i, nm in enumerate(names)]

    def fresh(r, col, k):
        return {"name": f"New Person{k}", "email": f"new{k}@example.com", "team": r.choice(["Sales", "Support", "Finance", "Ops"]),
                "salary": str(r.randrange(400, 1200) * 100 + 50), "start_date": str(date(2025, 1, 1) + timedelta(k)),
                "review_rank": str(n + 1 + k), "desk": f"D-{9000+k}", "employee_id": f"E{9000+k}"}[col]
    return Theme(header, rows, "employee_id", ["name", "email"], "salary", "team", "start_date", "review_rank", "desk", fresh)


def orders(rng, n):
    header = ["order_no", "customer", "amount", "status", "due", "tracking", "queue_pos", "bay"]
    pos = rng.sample(range(1, n + 1), n)
    bays = rng.sample(range(n * 3), n)
    rows = [dict(zip(header, [
        str(70000 + i), f"{rng.choice(LAST)} {rng.choice(['Ltd','Inc','Co','LLC'])}", f"{rng.randrange(500, 90000)/100:.2f}",
        rng.choice(["new", "packed", "shipped", "held", "done"]), str(date(2026, 1, 1) + timedelta(rng.randrange(90))),
        f"TRK{rng.randrange(10**8):08d}", str(pos[i]), f"bay-{bays[i]}"])) for i in range(n)]

    def fresh(r, col, k):
        return {"customer": f"Newco {k}", "amount": f"{1000+k}.07", "status": r.choice(["new", "packed", "shipped", "held", "done"]),
                "due": str(date(2027, 1, 1) + timedelta(k)), "tracking": f"TRKN{k}", "queue_pos": str(n + 1 + k),
                "bay": f"bay-x{k}", "order_no": str(99000 + k)}[col]
    return Theme(header, rows, "order_no", ["tracking", "amount"], "amount", "status", "due", "queue_pos", "bay", fresh)


DEV_THEMES = [staff, orders]


def sort_key(v):
    try:
        return (0, float(v), "")
    except ValueError:
        return (1, 0.0, v.casefold())


def edits(rng, t, rows, frac=0.02, cols=None):
    """A few real edits. Low-variety columns get another existing value."""
    for k in range(max(1, int(len(rows) * frac))):
        r = rng.choice(rows)
        c = rng.choice(cols or [c for c in t.header if c not in (t.id, t.rank)])
        r[c] = t.fresh(rng, c, rng.randrange(900))


def drop_and_add(rng, t, rows, frac=0.02):
    k = max(1, int(len(rows) * frac))
    for _ in range(k):
        rows.pop(rng.randrange(len(rows)))
    for i in range(k):
        rows.insert(rng.randrange(len(rows) + 1), {c: t.fresh(rng, c, 950 + i) for c in t.header})


def set_col(rows, cols, tuples):
    for r, tup in zip(rows, tuples):
        for c, v in zip(cols, tup):
            r[c] = v


def move(rng, rows, cols, by=None, reverse=False, lo=0, hi=None):
    """Sort (by a column) or shuffle the given columns alone within rows[lo:hi]."""
    part = rows[lo:hi]
    tuples = [tuple(r[c] for c in cols) for r in part]
    if by is None:
        rng.shuffle(tuples)
    else:
        i = cols.index(by)
        tuples.sort(key=lambda x: sort_key(x[i]), reverse=reverse)
    set_col(part, cols, tuples)


# ---- damage: rows arrive with real edits already made; returns damaged columns ----
def d_sort_one(rng, t, rows):
    c = rng.choice(t.high); move(rng, rows, [c], c); return {c}, rows

def d_sort_number_desc(rng, t, rows):
    move(rng, rows, [t.number], t.number, True); return {t.number}, rows

def d_sort_block(rng, t, rows):
    cols = [t.high[0], t.low, t.date]; move(rng, rows, cols, rng.choice([t.high[0], t.date])); return set(cols), rows

def d_sort_low(rng, t, rows):
    move(rng, rows, [t.low], t.low); return {t.low}, rows

def d_shuffle_low(rng, t, rows):
    move(rng, rows, [t.low]); return {t.low}, rows

def d_shuffle_high(rng, t, rows):
    c = rng.choice(t.high); move(rng, rows, [c]); return {c}, rows

def d_sort_then_resort_table(rng, t, rows):
    c = t.high[0]; move(rng, rows, [c], c)
    rows.sort(key=lambda r: sort_key(r[t.date])); return {c}, rows

def d_sort_part(rng, t, rows):
    n = len(rows); lo = rng.randrange(n // 4); c = rng.choice(t.high)
    move(rng, rows, [c], c, lo=lo, hi=lo + n // 2); return {c}, rows

def d_sort_id_only(rng, t, rows):
    rng.shuffle(rows)  # the table was in some other order when its IDs were sorted
    return set(t.header) - {t.id}, rows

def d_sort_messy(rng, t, rows):
    c = rng.choice(t.high); move(rng, rows, [c], c); return {c}, rows


DAMAGE = {f.__name__[2:]: f for f in [d_sort_one, d_sort_number_desc, d_sort_block, d_sort_low, d_shuffle_low,
          d_shuffle_high, d_sort_then_resort_table, d_sort_part, d_sort_id_only, d_sort_messy]}


# ---- legitimate updates ----
def l_table_sorted(rng, t, rows):
    c = rng.choice([t.high[0], t.date, t.low]); rows.sort(key=lambda r: sort_key(r[c]))

def l_rows_changed(rng, t, rows):
    drop_and_add(rng, t, rows, 0.08); edits(rng, t, rows, 0.08)

def l_bulk_reassign_low(rng, t, rows):
    vals = sorted({r[t.low] for r in rows})
    for r in rows:
        if rng.random() < 0.6: r[t.low] = rng.choice(vals)

def l_status_progress(rng, t, rows):
    vals = sorted({r[t.low] for r in rows})
    for r in rows:
        i = vals.index(r[t.low])
        if rng.random() < 0.5: r[t.low] = vals[min(i + 1, len(vals) - 1)]

def l_reprice(rng, t, rows):
    for r in rows: r[t.number] = str(round(float(r[t.number]) * 1.05, 2))

def l_date_shift(rng, t, rows):
    d = rng.choice([1, 7, 14])
    for r in rows: r[t.date] = str(date.fromisoformat(r[t.date]) + timedelta(d))

def l_few_swaps(rng, t, rows):
    pick = rng.sample(rows, 6)
    for a, b in zip(pick[::2], pick[1::2]): a[t.slot], b[t.slot] = b[t.slot], a[t.slot]

def l_rerank(rng, t, rows):
    order = sorted(rows, key=lambda r: int(r[t.rank]) + rng.uniform(0, len(rows) / 3))
    for i, r in enumerate(order, 1): r[t.rank] = str(i)

def l_swap_low_then_sort_table(rng, t, rows):
    move(rng, rows, [t.low]); rows.sort(key=lambda r: r[t.low])

def l_reallocate_slots(rng, t, rows):
    """Deliberate full reshuffle of desks or bays: same data as an accidental shuffle."""
    move(rng, rows, [t.slot])


LEGIT = {f.__name__[2:]: f for f in [l_table_sorted, l_rows_changed, l_bulk_reassign_low, l_status_progress, l_reprice,
         l_date_shift, l_few_swaps, l_rerank, l_swap_low_then_sort_table, l_reallocate_slots]}


def make(name, seed, theme=staff, n=None):
    rng = random.Random(f"{name}-{seed}-{theme.__name__}")
    n = n or rng.randrange(40, 400)
    t = theme(rng, n)
    before, after = copy.deepcopy(t.rows), copy.deepcopy(t.rows)
    if name in LEGIT:
        edits(rng, t, after)
        LEGIT[name](rng, t, after)
        return Pair(name, before, after, copy.deepcopy(after), t.header, t.id)
    if name == "sort_messy":
        edits(rng, t, after, 0.06); drop_and_add(rng, t, after, 0.04)
    elif rng.random() < 0.5:
        edits(rng, t, after)
    if name == "sort_id_only":
        # Correct table, any row order; then the ID column alone is sorted.
        cols, after = DAMAGE[name](rng, t, after)
        before = [dict(next(r for r in before if r[t.id] == a[t.id])) for a in after]
        truth = copy.deepcopy(after)
        move(rng, after, [t.id], t.id)
        return Pair(name, before, after, truth, t.header, t.id, cols)
    truth = copy.deepcopy(after)
    cols, after = DAMAGE[name](rng, t, after)
    return Pair(name, before, after, truth, t.header, t.id, cols)


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, header); w.writeheader(); w.writerows(rows)
