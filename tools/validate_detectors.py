"""Detector validation with planted ground truth.
A random background transfer network is generated and K known instances of five typologies are planted with
fresh entities. The case is analysed and, for each typology, we report recall (planted instances found) and the
number of alerts raised on background entities only (alerts per 100 background entities).
Usage: python manage.py shell -c "exec(open('tools/validate_detectors.py').read())"   (env: FS_K, FS_BG, FS_M, FS_SEED)"""
import csv, io, os, random
from datetime import date, timedelta
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from investigations import analysis as A
from investigations.ingest import ingest
from investigations.models import Case

K, BG, M, SEEDS = (int(os.environ.get(k, d)) for k, d in (("FS_K", 20), ("FS_BG", 1200), ("FS_M", 600), ("FS_SEEDS", 3)))
os.makedirs("tools/out", exist_ok=True)
out = open("tools/out/validation.csv", "w", newline="", encoding="utf-8")
cw = csv.writer(out); cw.writerow(["seed", "typology", "planted", "recalled", "background_alerts", "background_entities"])


def run(SEED):
  rnd = random.Random(SEED)
  d0 = date(2025, 1, 1)
  rows, truth = [], {c: [] for c in ("pooling", "smurfing", "passthrough", "circular", "layering")}
  person = lambda tag, k: f"PERSON {tag} {k:04d}"
  company = lambda tag, k: f"{tag} {k:04d} SDN BHD"
  bg = [company("BG", i) if i % 3 == 0 else person("BG", i) for i in range(M)]
  for _ in range(BG):  # background: random transfers over one year
      a, b = rnd.sample(bg, 2)
      rows.append((a, b, round(rnd.lognormvariate(8, 1.5), 2), d0 + timedelta(days=rnd.randrange(365))))
  for k in range(K):
      t = d0 + timedelta(days=rnd.randrange(330))
      p = company("POOL", k)                                     # fan-in: 5 sources within 10 days
      for s in range(5):
          rows.append((person(f"PSRC{s}", k), p, rnd.uniform(2e4, 5e4), t + timedelta(days=rnd.randrange(10))))
      truth["pooling"].append({p})
      s = company("SMURF", k); amt = rnd.uniform(8000, 9800)    # smurfing: 4 near-equal transfers within 1 day
      for r in range(4):
          rows.append((s, person(f"SREC{r}", k), round(amt * rnd.uniform(0.97, 1.03), 2), t + timedelta(days=rnd.randrange(2))))
      truth["smurfing"].append({s})
      x, m, y = company("PTSRC", k), person("PT", k), company("PTDST", k)  # pass-through: 95% forwarded in 2 days
      rows += [(x, m, 1e5, t), (m, y, 9.5e4, t + timedelta(days=2))]
      truth["passthrough"].append({m})
      c = [company(f"CYC{j}", k) for j in range(3)]               # time-respecting cycle A->B->C->A
      rows += [(c[0], c[1], 2e5, t), (c[1], c[2], 1.9e5, t + timedelta(days=5)), (c[2], c[0], 1.8e5, t + timedelta(days=12))]
      truth["circular"].append(set(c))
      ch = [company("LSRC", k), company("L1", k), company("L2", k), person("LEND", k)]  # 3-hop chain to a person
      amt = rnd.uniform(3e5, 9e5)
      for h in range(3):
          rows.append((ch[h], ch[h + 1], round(amt * (1 - 0.02 * h), 2), t + timedelta(days=3 * h)))
      truth["layering"].append({ch[0], ch[-1]})
  rnd.shuffle(rows)
  buf = io.StringIO(); w = csv.writer(buf)
  w.writerow(["Source_Label", "Target_Label", "Amount", "Transaction_Date", "Narrative"])
  for a, b, amt, d in rows:
      w.writerow([a, b, f"{amt:.2f}", d.isoformat(), "transfer"])
  u = User.objects.get(username="demo")
  case = Case.objects.create(name=f"DETECTOR VALIDATION seed {SEED}", owner=u)
  try:
      ingest(case, SimpleUploadedFile("validation.csv", buf.getvalue().encode()), u)
      res = A.full_analysis(case)
      names = {e.id: e.name for e in res["entities"]}
      bgset = set(bg)
      print(f"background {BG} transfers / {M} entities; planted {K} instances per typology; seed {SEED}")
      print(f"{'Typology':12} {'Recall':>8} {'Background alerts':>19} {'per 100 bg entities':>21}")
      for code, inst in truth.items():
          found = [{names[i] for i in f["entities"]} for f in res["findings"] if f["code"] == code]
          hit = sum(any(t <= f for f in found) for t in inst)
          fp = sum(1 for f in found if f <= bgset)
          print(f"{code:12} {hit:>3}/{len(inst):<4} {fp:>19} {100 * fp / M:>21.1f}")
          cw.writerow([SEED, code, len(inst), hit, fp, M])
  finally:
      case.delete()


for _seed in range(1, SEEDS + 1):
    run(_seed)
out.close()
