"""Ablation of the brokerage measure: what do direction and the confidence mu each contribute?

(1) Demo case: betweenness under four settings that add one ingredient at a time.
(2) Controlled experiment: a known directed network is observed with a share of spurious links (as produced by
    wrong name matches). Each measure is compared with the betweenness of the true network. Three regimes for mu:
    informative (true and spurious links have separate mu ranges), overlapping, and uninformative (same range).
Usage: python manage.py shell -c "exec(open('tools/ablation.py').read())"   (env: FS_REPS)"""
import csv, math, os, random
import networkx as nx
import numpy as np
from scipy.stats import kendalltau
from investigations import analysis as A
from investigations.models import Case, Transaction

os.makedirs("tools/out", exist_ok=True)
case = Case.objects.get(reference="FS-DEMO-01")
E = A.build_edges(case); G = A.simple_graph(E); nm = {e.id: e.name for e in case.entities.all()}
raw = nx.Graph()
for t in Transaction.objects.filter(document__case=case).select_related("document"):
    d = t.document
    u, v = (d.holder_id, t.counterparty_id) if d.kind == "statement" else (t.sender_id, t.receiver_id)
    if u and v and u != v and float(t.debit or t.credit) > 0:
        raw.add_edge(u, v)
cols = {"undirected": nx.betweenness_centrality(raw), "directed": nx.betweenness_centrality(G),
        "directed+mu": nx.betweenness_centrality(G, weight="cost")}
print("demo case\n" + f"{'':32}" + "".join(f"{c:>14}" for c in cols))
for i in sorted(G, key=lambda i: -cols["undirected"][i])[:8]:
    cells = []
    for c in cols.values():
        rank = 1 + sum(x > c[i] + 1e-12 for x in c.values())
        cells.append(f"{c[i]:.3f} ({rank if c[i] > 0 else '-'})")
    print(f"{nm[i][:32]:32}" + "".join(f"{x:>14}" for x in cells))

REGIMES = {"informative": ((.7, 1), (.3, .7)), "overlapping": ((.5, 1), (.3, .8)), "uninformative": ((.3, 1), (.3, 1))}
N, REPS = 60, int(os.environ.get("FS_REPS", 200))


def trial(rng, share, regime):
    T = nx.DiGraph(nx.scale_free_graph(N, seed=rng.randrange(10**9)))
    T.remove_edges_from(list(nx.selfloop_edges(T)))
    truth = nx.betweenness_centrality(T)
    (a, b), (c, d) = REGIMES[regime]
    O = nx.DiGraph(); O.add_nodes_from(T)
    for u, v in T.edges:
        O.add_edge(u, v, mu=rng.uniform(a, b))
    k = round(share * T.number_of_edges() / (1 - share))
    while k:
        u, v = rng.sample(range(N), 2)
        if not O.has_edge(u, v):
            O.add_edge(u, v, mu=rng.uniform(c, d)); k -= 1
    for *_, x in O.edges(data=True):
        x["cost"] = A.edge_cost(x["mu"])
    F = nx.DiGraph(); F.add_nodes_from(O); F.add_edges_from((u, v) for u, v, x in O.edges(data=True) if x["mu"] >= .6)
    est = {"undirected": nx.betweenness_centrality(nx.Graph(O)), "directed": nx.betweenness_centrality(O),
           "directed, mu>=0.6 only": nx.betweenness_centrality(F), "directed+mu": nx.betweenness_centrality(O, weight="cost")}
    top = lambda s: set(sorted(s, key=lambda i: (-s[i], i))[:5])
    return {m: (kendalltau([truth[i] for i in range(N)], [s[i] for i in range(N)]).statistic,
                len(top(truth) & top(s)) / 5) for m, s in est.items()}


with open("tools/out/ablation.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["regime", "spurious_share", "measure", "tau_mean", "tau_se", "top5_mean", "top5_se"])
    for regime in REGIMES:
        for share in (0, .1, .2, .3, .4):
            rng = random.Random(1000 + int(share * 100))
            R = [trial(rng, share, regime) for _ in range(REPS)]
            line = []
            for m in R[0]:
                x = np.array([r[m] for r in R]); se = x.std(0, ddof=1) / math.sqrt(REPS)
                w.writerow([regime, share, m, *np.round([x[:, 0].mean(), se[0], x[:, 1].mean(), se[1]], 4)])
                line.append(f"{m}: {x[:, 0].mean():.2f}/{x[:, 1].mean():.2f}")
            print(f"{regime:14}{share:4.0%}  tau/top5  " + "  ".join(line))
