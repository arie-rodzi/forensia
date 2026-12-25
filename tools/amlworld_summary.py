"""Summarise the output of amlworld_test.py.  Usage: python tools/amlworld_summary.py part0.jsonl part1.jsonl ..."""
import json
import random
import statistics as st
import sys

from scipy.stats import binomtest

R = [json.loads(l) for f in sys.argv[1:] for l in open(f)]
L, C = ({r["pair"]: r for r in R if r["kind"] == k} for k in ("laundering", "control"))
P = sorted(set(L) & set(C))
rnd = random.Random(1)
B = [[rnd.choice(P) for _ in P] for _ in range(1000)]
q = lambda v: (sorted(v)[int(.025 * len(v))], sorted(v)[int(.975 * len(v)) - 1])
print(f"{len(P)} matched pairs; transactions per case: median {st.median(r['tx'] for r in R):g}, max {max(r['tx'] for r in R)}; "
      f"analysis median {st.median(r['sec'] for r in R)} s, max {max(r['sec'] for r in R)} s")
print("\n1. Seeds that are the subject of an alert (%): laundering / control, difference (95% CI), exact McNemar p")
for m, name in (("flag", "FORENSIA"), ("static", "no dates")):
    for c in list(L[P[0]]["flag"]) + ["any"]:
        g = lambda r: any(r[m].values()) if c == "any" else r[m][c]
        a, b = {p: g(L[p]) for p in P}, {p: g(C[p]) for p in P}
        n10, n01 = sum(a[p] and not b[p] for p in P), sum(b[p] and not a[p] for p in P)
        lo, hi = q([100 * sum(a[p] - b[p] for p in s) / len(s) for s in B])
        pv = binomtest(n10, n10 + n01).pvalue if n10 + n01 else 1
        print(f"  {name:9} {c:12} {100 * sum(a.values()) / len(P):5.1f} / {100 * sum(b.values()) / len(P):5.1f}   "
              f"{100 * (n10 - n01) / len(P):+5.1f} ({lo:+.1f}, {hi:+.1f})   p={pv:.2g}")


def outcomes_2_3(L):
    print("\n2. Labelled share of transactions in alerts vs outside them, laundering-seed cases")
    tot = lambda s, f: sum(f(L[p]) for p in s)
    print(f"  all transactions: {tot(P, lambda r: r['laundering'])}/{tot(P, lambda r: r['edges'])} = "
          f"{100 * tot(P, lambda r: r['laundering']) / tot(P, lambda r: r['edges']):.2f}%")
    for c in L[P[0]]["alerts"]:
        def ratio(s):
            n, y = tot(s, lambda r: r["alerts"][c][0]), tot(s, lambda r: r["alerts"][c][1])
            N, Y = tot(s, lambda r: r["edges"]) - n, tot(s, lambda r: r["laundering"]) - y
            return n, y, N, Y, (y / n) / (Y / N) if n and Y else float("nan")
        n, y, N, Y, r = ratio(P)
        lo, hi = q([ratio(s)[4] for s in B])
        print(f"  {c:12} inside {y}/{n} = {100 * y / max(n, 1):5.2f}%  outside {100 * Y / N:5.2f}%  ratio {r:.2f} ({lo:.2f}, {hi:.2f})  "
              f"covers {100 * y / (y + Y):.0f}% of labelled")
    print("\n3. Within-case AUC for accounts with a labelled transaction, laundering-seed cases")
    for k in L[P[0]]["auc"]:
        v = [L[p]["auc"][k] for p in P if L[p]["auc"][k] is not None]
        b = q([st.mean(rnd.choices(v, k=len(v))) for _ in range(1000)])
        print(f"  {k:24} {st.mean(v):.3f} ({b[0]:.3f}, {b[1]:.3f})  n={len(v)}")
    d = [L[p]["auc"]["priority"] - L[p]["auc"]["undirected_betweenness"] for p in P if L[p]["auc"]["priority"] is not None]
    b = q([st.mean(rnd.choices(d, k=len(d))) for _ in range(1000)])
    print(f"  priority minus undirected betweenness: {st.mean(d):+.3f} ({b[0]:+.3f}, {b[1]:+.3f})")


outcomes_2_3(L)
print("\n=== Without the seed account and its transactions (added check)")
outcomes_2_3({p: L[p]["rest"] for p in P})
