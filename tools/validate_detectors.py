"""Detector validation with planted instances, near-miss decoys and a time-ignoring baseline.

A random background transfer network is generated and K instances of five typologies are planted with fresh entities.
Three planted sets are used, each in its own case:
  typical  parameters well inside the detection rules
  varied   parameters drawn from ranges that extend beyond the rules (some instances should be missed)
  decoy    the same shapes with the timing (or number of sources) that makes them innocuous; ideally none is flagged
The baseline applies the same rules to the same data but ignores dates, as a static link chart does.
Alerts are counted without the per-typology display limit (analysis.MAX_PER_CODE).
Usage: python manage.py shell -c "exec(open('tools/validate_detectors.py').read())"
       (env: FS_K, FS_BG background transfers, FS_M background entities, FS_SEEDS e.g. "1-10", FS_OUT)"""
import csv, io, os, random
from collections import defaultdict
from datetime import date, timedelta
import networkx as nx
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from investigations import analysis as A
from investigations import ingest as I
from investigations.models import Case

K, BG, M = (int(os.environ.get(k, d)) for k, d in (("FS_K", 20), ("FS_BG", 1200), ("FS_M", 600)))
_lo, _, _hi = os.environ.get("FS_SEEDS", "1-10").partition("-")
CODES = ("pooling", "smurfing", "passthrough", "circular", "layering")
A.MAX_PER_CODE = 10 ** 9
A.analysis_or_none = I.analysis_or_none = lambda case: None  # analyse once, below
D0 = date(2025, 1, 1)
person = lambda tag, k: f"PERSON {tag} {k:04d}"
company = lambda tag, k: f"{tag} {k:04d} SDN BHD"


def plant(rnd, k, mode):
    """Rows and key entities of the k-th instance of each typology."""
    day = lambda n: t + timedelta(days=int(n))
    t = D0 + timedelta(days=rnd.randrange(200))
    U, R = rnd.uniform, rnd.randint
    varied, decoy = mode == "varied", mode == "decoy"
    rows, key = [], {}
    n = R(2, 8) if varied else 3 if decoy else 5                                      # rule: >= 4 sources
    p = company("POOL", k)
    rows += [(person(f"PSRC{s}", k), p, U(2e4, 5e4), day(R(0, 9))) for s in range(n)]
    key["pooling"] = {p}
    s, amt = company("SMURF", k), U(8000, 9800)                                       # rule: >= 3 within 2 days, +-10%
    n, spread, gap = (R(2, 6), U(.02, .15), R(0, 2)) if varied else (4, .03, 15 if decoy else 0)
    rows += [(s, person(f"SREC{r}", k), amt * U(1 - spread, 1 + spread), day(r * gap + (0 if decoy or varied else R(0, 1))))
             for r in range(n)]
    key["smurfing"] = {s}
    x, m, y = company("PTSRC", k), person("PT", k), company("PTDST", k)               # rule: >= 80% within 3 days
    share, delay = (U(.6, 1), R(0, 6)) if varied else (.95, R(20, 60) if decoy else 2)
    rows += [(x, m, 1e5, t), (m, y, 1e5 * share, day(delay))]
    key["passthrough"] = {m}
    n = R(3, 7) if varied else 3                                                      # rule: <= 6 parties, <= 60 days
    c = [company(f"CYC{j}", k) for j in range(n)]
    step = R(2, 25) if varied else 6
    rows += [(c[j], c[(j + 1) % n], 2e5 * .95 ** j, day((n - 1 - j if decoy else j) * step)) for j in range(n)]
    key["circular"] = set(c)
    n = R(2, 7) if varied else 3                                                      # rule: 3-6 hops, large originator
    ch = [company("LSRC", k)] + [company(f"LAY{j}", k) for j in range(1, n)] + [person("LEND", k)]
    amt = U(5e4, 9e5) if varied else U(3e5, 9e5)
    rows += [(ch[h], ch[h + 1], amt * .98 ** h, day((n - 1 - h if decoy else h) * 3)) for h in range(n)]
    key["layering"] = {ch[0], ch[-1]}
    return rows, key


def static_baseline(case, res):
    """The same five rules without dates: {code: [entity ids]}."""
    ent, G, out = {e.id: e for e in res["entities"]}, res["G"], defaultdict(list)
    out_of, into = defaultdict(list), defaultdict(list)
    for e in res["edges"]:
        if e["u"] != e["v"]:
            out_of[e["u"]].append(e); into[e["v"]].append(e)
    tot = lambda es: sum(e["amount"] for e in es)
    for i in ent:
        src = {e["u"] for e in into[i]}
        if len(src) >= 4:
            out["pooling"].append({i} | src)
        if tot(into[i]) >= 10000 and tot(out_of[i]) >= .8 * tot(into[i]):
            out["passthrough"].append({i})
        es = sorted(out_of[i], key=lambda e: e["amount"])
        for a in es:
            g = [b for b in es if abs(b["amount"] - a["amount"]) <= .1 * a["amount"]]
            if len(g) >= 3 and len({b["v"] for b in g}) >= 2:
                out["smurfing"].append({i} | {b["v"] for b in g}); break
    seen = set()
    for c in nx.simple_cycles(G, length_bound=6):
        if frozenset(c) not in seen:
            seen.add(frozenset(c)); out["circular"].append(set(c))
    senders = sorted((i for i in ent if out_of[i]), key=lambda i: tot(into[i]) - tot(out_of[i]))
    for s in senders[:min(25, max(3, round(.05 * len(senders))))]:
        for d, path in nx.single_source_shortest_path(G, s, cutoff=6).items():
            if len(path) >= 4 and ent[d].kind in ("person", "cash"):
                out["layering"].append(set(path))
    return out


def run(seed, mode):
    rnd = random.Random(seed)
    bg = [company("BG", i) if i % 3 == 0 else person("BG", i) for i in range(M)]
    rows = [(*rnd.sample(bg, 2), rnd.lognormvariate(8, 1.5), D0 + timedelta(days=rnd.randrange(365))) for _ in range(BG)]
    truth = defaultdict(list)
    for k in range(K):
        r, key = plant(rnd, k, mode)
        rows += r
        for c in CODES:
            truth[c].append(key[c])
    rnd.shuffle(rows)
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["Source_Label", "Target_Label", "Amount", "Transaction_Date", "Narrative"])
    w.writerows([a, b, f"{amt:.2f}", d.isoformat(), "transfer"] for a, b, amt, d in rows)
    user, _ = User.objects.get_or_create(username="demo")
    case = Case.objects.create(name=f"DETECTOR VALIDATION {mode} {seed}", owner=user)
    try:
        I.ingest(case, SimpleUploadedFile("validation.csv", buf.getvalue().encode()), user)
        res = A._full_analysis(case)
        names, bgset = {e.id: e.name for e in res["entities"]}, set(bg)
        found = {"FORENSIA": defaultdict(list), "static": static_baseline(case, res)}
        for f in res["findings"]:
            found["FORENSIA"][f["code"]].append(set(f["entities"]))
        for method, by_code in found.items():
            for c in CODES:
                fs = [{names[i] for i in f} for f in by_code[c]]
                yield [BG, M, seed, mode, method, c, K, sum(any(t <= f for f in fs) for t in truth[c]),
                       sum(f <= bgset for f in fs)]
    finally:
        case.delete()


os.makedirs("tools/out", exist_ok=True)
with open(os.environ.get("FS_OUT", "tools/out/validation.csv"), "w", newline="", encoding="utf-8") as fh:
    cw = csv.writer(fh)
    cw.writerow(["bg_transfers", "bg_entities", "seed", "set", "method", "typology", "planted", "flagged", "background_alerts"])
    agg = defaultdict(list)
    for seed in range(int(_lo), int(_hi or _lo) + 1):
        for mode in ("typical", "varied", "decoy"):
            for row in run(seed, mode):
                cw.writerow(row); agg[tuple(row[3:6])].append(row[7:])
    for (mode, method, c), v in agg.items():
        print(f"{mode:8} {method:9} {c:12} flagged {sum(x[0] for x in v) / len(v) / K:5.0%}   background alerts per 100 "
              f"entities {100 * sum(x[1] for x in v) / len(v) / M:6.1f}")
