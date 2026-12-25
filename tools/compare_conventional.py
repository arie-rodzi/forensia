"""Reproduce Table 5 of the SoftwareX paper: conventional SNA vs FORENSIA brokerage on the demo case.
Conventional = every transaction record is one link, undirected, unweighted and timeless (as in classic link charts).
FORENSIA     = merged flows, directed, edge cost eps - ln(mu), eps = 0.001 per hop.
Usage: python manage.py shell -c "exec(open('tools/compare_conventional.py').read())" """
import networkx as nx
from investigations import analysis as A
from investigations.models import Case

case = Case.objects.get(reference="FS-DEMO-01")
res = A.full_analysis(case)
names = {e.id: e.name for e in res["entities"]}
kinds = {e.id: e.kind for e in res["entities"]}
# conventional: one undirected link per transaction record, before cross-document merging
from investigations.models import Transaction
U = nx.MultiGraph()
for t in Transaction.objects.filter(document__case=case).select_related("document"):
    d = t.document
    u, v = ((d.holder_id, t.counterparty_id) if d.kind == "statement" else (t.sender_id, t.receiver_id))
    if u and v and u != v and float(t.debit or t.credit) > 0:
        U.add_edge(u, v)
conv = nx.betweenness_centrality(nx.Graph(U))
m = res["metrics"]
rank_c = {i: r for r, (i, _) in enumerate(sorted(conv.items(), key=lambda kv: -kv[1]), 1)}
fz = {i: v["fuzzy_betweenness"] for i, v in m.items() if v["fuzzy_betweenness"] > 0}
rank_f = {i: r for r, (i, _) in enumerate(sorted(fz.items(), key=lambda kv: -kv[1]), 1)}
print(f"records (links): {U.number_of_edges()}  merged flows: {len(res['edges'])}")
print(f"{'Entity':34} {'Conventional':>14} {'FORENSIA':>12} {'Pass-through':>13}")
for i, _ in sorted(conv.items(), key=lambda kv: -kv[1])[:8]:
    pt = m[i]["passthrough"]
    print(f"{names[i][:34]:34} {conv[i]:.3f} ({rank_c[i]:>2}) {m[i]['fuzzy_betweenness']:.3f} ({rank_f.get(i, '-'):>2}) "
          f"{'' if pt is None else f'{min(pt, 1):.0%}':>12}")
