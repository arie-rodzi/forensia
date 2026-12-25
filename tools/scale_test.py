"""Scale test: synthetic transfer list with N transactions among M entities; times ingest, analysis and graph payload.
Usage: python -X utf8 manage.py shell -c "exec(open('tools/scale_test.py').read())"   (env: FS_N, FS_M)"""
import csv, io, os, random, time
from datetime import date, timedelta
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from investigations import analysis as A
from investigations.ingest import ingest
from investigations.models import Case

A.analysis_or_none = lambda case: None  # measure ingestion and analysis separately (ingest normally pre-warms the cache)

N, M = int(os.environ.get("FS_N", 100000)), int(os.environ.get("FS_M", 5000))
random.seed(1)
names = [f"{random.choice(['AHMAD','SITI','LIM','TAN','RAJ','NUR','WONG','ALI'])} {i:05d}" if i % 3 else f"SYARIKAT {i:05d} SDN BHD" for i in range(M)]
hubs = random.sample(range(M), 50)
buf = io.StringIO(); w = csv.writer(buf)
w.writerow(["Source_Label", "Target_Label", "Amount", "Transaction_Date", "Narrative"])
d0 = date(2025, 1, 1)
for k in range(N):
    a = random.choice(hubs) if random.random() < .3 else random.randrange(M)
    b = random.choice(hubs) if random.random() < .3 else random.randrange(M)
    if a == b:
        b = (b + 1) % M
    w.writerow([names[a], names[b], f"{random.lognormvariate(8, 1.5):.2f}", (d0 + timedelta(days=random.randrange(365))).isoformat(), f"txn {k}"])
data = buf.getvalue().encode()
u = User.objects.get(username="demo")
case = Case.objects.create(name=f"SCALE TEST {N}", owner=u)
t = time.time(); ingest(case, SimpleUploadedFile("scale.csv", data), u); t_ing = time.time() - t
t = time.time(); r = A.full_analysis(case); t_an = time.time() - t
t = time.time(); A.full_analysis(case); t_cache = time.time() - t
c = Client(HTTP_HOST="localhost"); c.force_login(u)
t = time.time(); resp = c.get(f"/case/{case.pk}/graph.json"); t_js = time.time() - t
print(f"N={N} M={M}: ingest {t_ing:.1f}s | analysis {t_an:.1f}s | cached {t_cache:.2f}s | graph.json {t_js:.1f}s "
      f"({len(resp.content)/1e6:.1f} MB) | entities {len(r['entities'])} edges {len(r['edges'])} findings {len(r['findings'])}")
try:
    import psutil  # optional: pip install psutil
    _m = psutil.Process().memory_info()
    print(f"peak memory {getattr(_m, 'peak_wset', _m.rss) / 1e6:.0f} MB")
except ImportError:
    pass
case.delete()
