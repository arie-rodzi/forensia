"""Sensitivity of the demo-case ranking to the judgement-set evidence scores and alert-level cut-offs.
One value is changed at a time; the default fuzzy TOPSIS weights are kept. Nothing is saved to the database.
Prints, for each setting, Kendall's tau against the default ranking, whether the first-ranked entity is unchanged,
how many of the default top five stay in the top five, and how many entities change review priority.
Usage: python manage.py shell -c "exec(open('tools/score_sensitivity.py').read())" """
import os
from unittest import mock
from django.db import transaction
from scipy.stats import kendalltau
from investigations import analysis as A, decision as D, ingest as I
from investigations.models import Case, Transaction

case = Case.objects.get(reference=os.environ.get("FS_CASE", "FS-DEMO-01"))


def ranking(kind=None, score=None, desc=None, high=0.85, medium=0.6, weights=None):
    """Full analysis with changed values, inside a transaction that is always rolled back."""
    level = lambda mu, strong=True: "High" if mu >= high and strong else ("Medium" if mu >= medium else "Low")
    with transaction.atomic():
        if kind:
            Transaction.objects.filter(document__case=case, document__kind=kind).update(data_score=score)
        if desc is not None:
            with mock.patch.object(I, "DESC_IDENTITY_FACTOR", desc):
                I.resolve_case(case)
        with mock.patch.object(A, "_level", level), mock.patch.object(D, "LEVEL_W", weights or D.LEVEL_W):
            ents = list(case.entities.all())
            edges = A.build_edges(case)
            G = A.simple_graph(edges)
            res = {"entities": ents, "edges": edges, "metrics": A.metrics(ents, edges, G),
                   "findings": A.detect_patterns(case, ents, edges, G), "links": list(case.links.all())}
            rows = D.indicators(res, D.police_mentions(case))
            out = D.fuzzy_topsis(rows, {k: d for k, _, d, _ in D.CRITERIA})
        name = {e.id: e.name for e in ents}
        transaction.set_rollback(True)
    return [(name[i], cc) for i, cc, _ in out]


base = ranking()
order0, tier0 = [n for n, _ in base], {n: D.tier(cc) for n, cc in base}
scen = ([(f"police-report score {s}", dict(kind="report", score=s)) for s in (0.4, 0.5, 0.6, 0.7, 0.8)]
        + [(f"transfer-list score {s}", dict(kind="edgelist", score=s)) for s in (0.6, 0.7, 0.8, 0.9, 1.0)]
        + [(f"description-only factor {s}", dict(desc=s)) for s in (0.6, 0.7, 0.8, 0.9, 1.0)]
        + [(f"High level from mu {s}", dict(high=s)) for s in (0.75, 0.8, 0.85, 0.9, 0.95)]
        + [(f"Medium level from mu {s}", dict(medium=s)) for s in (0.4, 0.5, 0.6, 0.7, 0.8)]
        + [(f"level weights {w}", dict(weights=dict(zip(("High", "Medium", "Low"), w))))
           for w in ((1, 1, 1), (3, 2, 1), (4, 2, 1), (5, 3, 1))])
print(f"{len(base)} entities; default order: " + ", ".join(f"{n} {cc:.3f}" for n, cc in base[:5]))
taus = []
for label, kw in scen:
    r = ranking(**kw)
    order = [n for n, _ in r]
    assert set(order) == set(order0), label
    is_default = r == base
    tau = kendalltau([order0.index(n) for n in order], range(len(order))).statistic
    moved = sum(D.tier(cc) != tier0[n] for n, cc in r)
    if not is_default:
        taus.append((tau, order[0] == order0[0]))
    print(f"  {label:34s} tau {tau:.3f}  first {'same' if order[0] == order0[0] else order[0]:26s} "
          f"top five kept {len(set(order[:5]) & set(order0[:5]))}/5  priority changed {moved}{'  (= default)' if is_default else ''}")
print(f"{len(scen) - 6} alternative settings, {len(taus)} of which change a score: tau min {min(t for t, _ in taus):.3f}, mean {sum(t for t, _ in taus) / len(taus):.3f}; "
      f"first entity unchanged in {sum(s for _, s in taus)}")
