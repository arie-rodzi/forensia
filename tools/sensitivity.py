"""One-at-a-time sensitivity of the fuzzy TOPSIS ranking on the demo case.
Each criterion's linguistic importance is set to every level (VL..VH) while the others keep their defaults.
Writes tools/out/sensitivity.csv (scenario, entity, rank, cc) and prints Kendall's tau of each scenario
against the default ranking.
Usage: python manage.py shell -c "exec(open('tools/sensitivity.py').read())" """
import csv, os
from scipy.stats import kendalltau
from investigations import analysis as A, decision as D
from investigations.models import Case

case = Case.objects.get(reference=os.environ.get("FS_CASE", "FS-DEMO-01"))
res = A.full_analysis(case)
rows = D.indicators(res, D.police_mentions(case))
names = {e.id: e.name for e in res["entities"]}
default = {k: d for k, _, d, _ in D.CRITERIA}
base = [eid for eid, _, _ in D.fuzzy_topsis(rows, default)]
os.makedirs("tools/out", exist_ok=True)
taus, top1 = [], 0
with open("tools/out/sensitivity.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["criterion", "level", "entity", "rank", "cc"])
    for k, label, _, _ in D.CRITERIA:
        for lv, _ in D.IMPORTANCE_LABELS:
            imp = dict(default, **{k: lv})
            ranked = D.fuzzy_topsis(rows, imp)
            order = [eid for eid, _, _ in ranked]
            for r, (eid, cc, _) in enumerate(ranked, 1):
                w.writerow([label, lv, names[eid], r, cc])
            tau = kendalltau([base.index(e) for e in order], range(len(order))).statistic
            taus.append(tau); top1 += order[0] == base[0]
print(f"{len(taus)} scenarios; Kendall tau min {min(taus):.3f}, mean {sum(taus)/len(taus):.3f}; "
      f"top entity unchanged in {top1}/{len(taus)}")
