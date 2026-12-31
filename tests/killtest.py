"""Kill test: 20 damaged and 20 legitimate pairs on table types not used in development.

Written after sortguard.py was committed. Each of the 10 damage and 10 legitimate scenarios in
tablegen.py runs once on each held-out table type. The scenarios themselves are the same ones
used in development; the tables, columns, sizes and seeds are not.
"""
import sys, tempfile
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import sortguard as sg
import tablegen as g

SEED = "holdout-2026-12-31"


def inventory(rng, n):
    kinds = ["Bolt", "Nut", "Valve", "Hose", "Clamp", "Gasket", "Filter", "Bearing", "Washer", "Pump"]
    cats = ["Raw", "Finished", "Spare"]
    codes, pri, bins = rng.sample(range(10**6), n), rng.sample(range(1, n + 1), n), rng.sample(range(n * 2), n)
    header = ["Category", "SKU", "Description", "Barcode", "Unit Cost", "Last Counted", "Pick Priority", "Bin"]
    rows = [dict(zip(header, [rng.choice(cats), f"P{codes[i]:06d}", f"{rng.choice(kinds)}, {rng.randrange(2, 60)}mm type {rng.randrange(9)}",
            str(rng.randrange(10**11, 10**12)), f"{rng.randrange(1, 400) * 0.25:.2f}",
            str(date(2025, 6, 1) + timedelta(rng.randrange(180))), str(pri[i]), f"{'ABCDEF'[bins[i] % 6]}{bins[i]:03d}"])) for i in range(n)]

    def fresh(r, c, k):
        return {"Category": r.choice(cats), "SKU": f"N{k:06d}", "Description": f"Kit {k}", "Barcode": str(10**12 + k),
                "Unit Cost": f"{200 + k}.10", "Last Counted": str(date(2026, 6, 1) + timedelta(k)),
                "Pick Priority": str(n + 1 + k), "Bin": f"Z{k}"}[c]
    return g.Theme(header, rows, "SKU", ["Barcode", "Description"], "Unit Cost", "Category", "Last Counted", "Pick Priority", "Bin", fresh)


def students(rng, n):
    houses = ["Élan", "Birch", "Cedar", "Dune", "Ember", "Fjord"]
    seats, places = rng.sample(range(1, n * 2), n), rng.sample(range(1, n + 1), n)
    header = ["Student ID", "Guardian Phone", "Essay Title", "Score", "House", "Enrolled", "Class Rank", "Seat"]
    rows = [dict(zip(header, [f"{i:05d}", f"555-{rng.randrange(10**7):07d}", f"On {rng.choice(g.LAST)} and {rng.choice(g.FIRST)}",
            str(rng.randrange(40, 101)), rng.choice(houses), str(date(2024, 8, 1) + timedelta(rng.randrange(400))),
            str(places[i]), f"S{seats[i]}"])) for i in range(n)]

    def fresh(r, c, k):
        return {"Student ID": f"9{k:05d}", "Guardian Phone": f"777-{k:07d}", "Essay Title": f"Untitled {k}", "Score": str(r.randrange(40, 101)),
                "House": r.choice(houses), "Enrolled": str(date(2026, 1, 1) + timedelta(k)),
                "Class Rank": str(n + 1 + k), "Seat": f"T{k}"}[c]
    return g.Theme(header, rows, "Student ID", ["Guardian Phone", "Essay Title"], "Score", "House", "Enrolled", "Class Rank", "Seat", fresh)


def main():
    tally = {"damage": [0, 0, 0], "legit": [0, 0, 0]}  # damaged, cannot_tell, ok
    exact = cells = wrong = unlisted = before_wrong = id_right = 0
    with tempfile.TemporaryDirectory() as tmp:
        a, b = str(Path(tmp, "a.csv")), str(Path(tmp, "b.csv"))
        for group, names in (("damage", g.DAMAGE), ("legit", g.LEGIT)):
            print(f"\n{group}: scenario / table / rows / verdict / flagged columns")
            for name in names:
                for theme in (inventory, students):
                    p = g.make(name, SEED, theme)
                    g.write_csv(a, p.header, p.before); g.write_csv(b, p.header, p.after)
                    r = sg.compare(a, b, p.id)
                    try: id_right += sg.compare(a, b)["id_column"] == p.id
                    except sg.SortGuardError: pass
                    got = {c["name"] for c in r["columns"] if c["verdict"] == "damaged"}
                    tally[group][["damaged", "cannot_tell", "ok"].index(r["verdict"])] += 1
                    print(f"  {name:25} {theme.__name__:10} {len(p.after):4} {r['verdict']:12} {', '.join(sorted(got)) or '-'}")
                    if group == "legit" or not got: continue
                    exact += got == p.damaged
                    rows = {x[p.id]: dict(x) for x in p.after}
                    for x in r["repairs"]: rows[x["id"]][x["column"]] = x["proposed"]
                    listed = {(n["column"], i) for n in r["needs_review"] for i in n["ids"]}
                    now = {x[p.id]: x for x in p.after}
                    for t in p.truth:
                        for c in p.damaged:
                            cells += 1; i = t[p.id]
                            before_wrong += now[i][c] != t[c]
                            if rows[i][c] != t[c]:
                                wrong += 1; unlisted += (c, i) not in listed
    d, l = tally["damage"], tally["legit"]
    print(f"\nDetected: {d[0]}/20 = {d[0]*5}% (target at least 90%); cannot tell {d[1]}, missed as ok {d[2]}")
    print(f"False alarms: {l[0]}/20 = {l[0]*5}% (target at most 5%); cannot tell {l[1]}, ok {l[2]}")
    print(f"Flagged columns exactly right: {exact}/{d[0]} detected pairs")
    print(f"Repair on detected pairs: {before_wrong} of {cells} cells in damaged columns were wrong; {wrong} still wrong after, {unlisted} of those not listed for review")
    print(f"ID column suggested correctly: {id_right}/40")


if __name__ == "__main__":
    main()
