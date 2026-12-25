"""External test on IBM AMLworld (Altman et al., NeurIPS 2023), HI-Small: data and labels made by others.

FORENSIA is a case tool, so the unit is a case built around one seed account. Protocol (fixed before any result was seen;
detector thresholds are the released defaults and were not tuned on these data):
  seeds     accounts with 5-100 transactions. LAUNDERING seeds: drawn uniformly from accounts with >= 1 transaction labelled
            as laundering. CONTROL seeds: accounts without any, matched one to one on the exact number of incoming and of
            outgoing transactions, because busy accounts trigger more rules whatever they do.
  case      all transactions of the seed, then of its counterparties, and so on (breadth first, at most 2 steps, accounts with
            more than 100 transactions are not expanded, at most 1,000 transactions). Labels play no part in this step.
  input     a transfer list passed through the normal ingestion; amounts in US dollars using the median rates implied by the
            purchases of each currency with dollars in the data; dates only (no time of day); the data have no account-holder types, so all
            accounts are read as persons.
  outcome 1 share of laundering and of control seeds that are the subject of an alert, per typology (matched pairs, exact
            McNemar test), for FORENSIA and for the same rules without dates.
  outcome 2 share of laundering-labelled transactions inside and outside alerts, pooled over the laundering-seed cases.
  outcome 3 within each laundering-seed case, AUC of the priority score (and of simple measures) for separating accounts
            with a labelled transaction from the others.
Added after the first run, as a check on bias: outcomes 2 and 3 are repeated without the seed account and its transactions,
because every laundering-seed case is centred on an account that is labelled by construction.
Usage: python manage.py shell -c "exec(open('tools/amlworld_test.py').read())", first with AML_CSV=HI-Small_Trans.csv (extracts the
cases), then without it (analyses them; AML_PART=0/4 ... 3/4 run in parallel, AML_OUT names the output).
The data are not redistributed here: https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml"""
import csv, io, json, os, pickle, random, time
from collections import Counter, defaultdict, deque

import networkx as nx
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from scipy.stats import rankdata

from investigations import analysis as A, decision as D, ingest as I
from investigations.models import Case

PAIRS = int(os.environ.get("AML_PAIRS", 1000))
PART, PARTS = map(int, os.environ.get("AML_PART", "0/1").split("/"))
LO, HI, STEPS, MAX_TX = 5, 100, 2, 1000
CODES = ("pooling", "smurfing", "passthrough", "circular", "layering")
A.MAX_PER_CODE = 10 ** 9
A.analysis_or_none = I.analysis_or_none = lambda case: None  # analyse once, below


def load(path):
    """Integer accounts, date, US-dollar amount and label for every transaction ."""
    import numpy as np
    import pandas as pd
    cat = {c: "category" for c in ("Timestamp", "From Bank", "Account", "To Bank", "Account.1", "Receiving Currency", "Payment Currency")}
    d = pd.concat(pd.read_csv(path, usecols=lambda c: c != "Payment Format", dtype={**cat, "Is Laundering": "int8"}, chunksize=500000))
    for c in cat:
        d[c] = d[c].astype(str) if c in ("Timestamp", "Receiving Currency", "Payment Currency") else d[c]
    ids, _ = pd.factorize(pd.concat([d["From Bank"].astype(str) + "-" + d["Account"].astype(str),
                                     d["To Bank"].astype(str) + "-" + d["Account.1"].astype(str)], ignore_index=True))
    u, v = ids[:len(d)], ids[len(d):]
    x = d[(d["Payment Currency"] == "US Dollar") & (d["Receiving Currency"] != "US Dollar") & (d["Amount Paid"] > 100)]
    rate = (x["Amount Paid"] / x["Amount Received"]).groupby(x["Receiving Currency"]).median().to_dict()  # bought with dollars
    rate["US Dollar"] = 1.0
    missing = set(d["Payment Currency"]) - set(rate)
    assert not missing, missing
    out = dict(u=u, v=v, date=pd.to_datetime(d["Timestamp"]).dt.strftime("%Y-%m-%d").to_numpy(dtype="U10"),
               usd=(d["Amount Paid"] * d["Payment Currency"].map(rate)).to_numpy(), y=d["Is Laundering"].to_numpy(dtype=np.int8), rate=rate)
    return out


def index(t):
    import numpy as np
    n = int(max(t["u"].max(), t["v"].max())) + 1
    out_n, in_n = np.bincount(t["u"], minlength=n), np.bincount(t["v"], minlength=n)
    dirty = np.zeros(n, bool)
    dirty[t["u"][t["y"] == 1]] = dirty[t["v"][t["y"] == 1]] = True
    m = len(t["u"])
    acc, tx = np.concatenate([t["u"], t["v"]]), np.concatenate([np.arange(m), np.arange(m)])
    o = np.argsort(acc, kind="stable")
    return out_n, in_n, dirty, tx[o], np.searchsorted(acc[o], np.arange(n + 1))


def pairs(out_n, in_n, dirty):
    import numpy as np
    rnd, tot = random.Random(2026), out_n + in_n
    ok = (tot >= LO) & (tot <= HI)
    pool = defaultdict(list)
    for a in np.flatnonzero(ok & ~dirty):
        pool[(out_n[a], in_n[a])].append(int(a))
    cand = [int(a) for a in np.flatnonzero(ok & dirty)]
    rnd.shuffle(cand)
    res = []
    for a in cand:
        p = pool[(out_n[a], in_n[a])]
        if p:
            res.append((a, p.pop(rnd.randrange(len(p)))))
        if len(res) == PAIRS:
            break
    return res, len(cand)


def build(seed, t, tot, tx, ptr):
    seen, q, rows = {seed}, deque([(seed, 0)]), {}
    while q:
        a, s = q.popleft()
        if s and tot[a] > HI:
            continue
        for k in tx[ptr[a]:ptr[a + 1]]:
            k = int(k)
            if k not in rows:
                if len(rows) >= MAX_TX:
                    return list(rows)
                rows[k] = 1
            for b in (int(t["u"][k]), int(t["v"][k])):
                if b not in seen and s < STEPS - 1:
                    seen.add(b); q.append((b, s + 1))
    return list(rows)


def subject(f):
    """Accounts an alert is about: the hub account, or every member of a cycle or chain."""
    return set(f["entities"]) if f["code"] in ("circular", "layering") else {f["entities"][0]}


def static(res):
    """The same rules without dates: {code: accounts}."""
    ent, G, out = {e.id for e in res["entities"]}, res["G"], defaultdict(set)
    out_of, into = defaultdict(list), defaultdict(list)
    for e in res["edges"]:
        if e["u"] != e["v"]:
            out_of[e["u"]].append(e); into[e["v"]].append(e)
    tot = lambda es: sum(e["amount"] for e in es)
    for i in ent:
        if len({e["u"] for e in into[i]}) >= 4:
            out["pooling"].add(i)
        if into[i] and tot(into[i]) >= 10000 and tot(out_of[i]) >= .8 * tot(into[i]):
            out["passthrough"].add(i)
        for a in out_of[i]:
            g = [b for b in out_of[i] if abs(b["amount"] - a["amount"]) <= .1 * a["amount"]]
            if len(g) >= 3 and len({b["v"] for b in g}) >= 2:
                out["smurfing"].add(i); break
    for k, c in enumerate(nx.simple_cycles(G, length_bound=6)):
        if k > 5000:
            break
        out["circular"] |= set(c)
    senders = sorted((i for i in ent if out_of[i]), key=lambda i: tot(into[i]) - tot(out_of[i]))
    for s in senders[:min(25, max(3, round(.05 * len(senders))))]:
        for d, path in nx.single_source_shortest_path(G, s, cutoff=6).items():
            if len(path) >= 4:
                out["layering"] |= set(path)
    return out


def auc(score, y):
    pos = sum(y)
    if not pos or pos == len(y):
        return None
    r = rankdata(score)
    return (sum(a for a, b in zip(r, y) if b) - pos * (pos + 1) / 2) / (pos * (len(y) - pos))


def one(seed, kind, pair, rows, user):
    """rows: (from, to, US dollars, date, label) of one case."""
    label = lambda a: f"ACCOUNT {a:07d}"
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["Source_Label", "Target_Label", "Amount", "Transaction_Date", "Narrative"])
    w.writerows([label(u), label(v), f"{usd:.2f}", day, "transfer"] for u, v, usd, day, _ in rows)
    case = Case.objects.create(name=f"AMLWORLD {seed}", owner=user)
    try:
        t0 = time.time()
        doc = I.ingest(case, SimpleUploadedFile("amlworld.csv", buf.getvalue().encode()), user)
        res = A._full_analysis(case)
        ent = {e.id: e.name for e in res["entities"]}
        accounts = {label(a) for r in rows for a in r[:2]}
        assert set(ent.values()) == accounts, "accounts were merged or lost in ingestion"
        lab = {}
        for tr in doc.transactions.select_related("sender", "receiver"):
            u, v, usd, day, y1 = rows[tr.seq - 1]
            assert (tr.sender.name, tr.receiver.name, tr.date.isoformat()) == (label(u), label(v), day)
            lab[tr.id] = y1
        assert len(lab) == len(rows)
        elab = {e["id"]: max(lab[x] for x in e["tx"]) for e in res["edges"]}
        me = next(i for i, n in ent.items() if n == label(seed))
        fs = [f for f in res["findings"] if f["code"] in CODES]
        flag = {c: any(me in subject(f) for f in fs if f["code"] == c) for c in CODES}
        base = static(res)
        hit = {c: {x for f in fs if f["code"] == c for x in f["edges"]} for c in CODES}
        hit["any"] = set().union(*hit.values())
        dirty = {i for e in res["edges"] if elab[e["id"]] for i in (e["u"], e["v"])}
        order = list(ent)
        y = [i in dirty for i in order]
        w_ = {k: d for k, _, d, _ in D.CRITERIA}
        cc = {i: c for i, c, _ in D.fuzzy_topsis(D.indicators(res, D.police_mentions(case)), w_)}
        m, U = res["metrics"], nx.betweenness_centrality(nx.Graph(res["G"]))
        S = {"priority": [cc.get(i, 0) for i in order], "fuzzy_betweenness": [m[i]["fuzzy_betweenness"] for i in order],
             "undirected_betweenness": [U.get(i, 0) for i in order], "volume": [m[i]["inflow"] + m[i]["outflow"] for i in order],
             "degree": [m[i]["in_degree"] + m[i]["out_degree"] for i in order]}
        far = {e["id"] for e in res["edges"] if me not in (e["u"], e["v"])}
        y2 = {i for e in res["edges"] if e["id"] in far and elab[e["id"]] for i in (e["u"], e["v"])}
        keep = [n for n, i in enumerate(order) if i != me]
        rest = dict(alerts={c: [len(h & far), sum(elab[x] for x in h & far)] for c, h in hit.items()}, edges=len(far),
                    laundering=sum(elab[x] for x in far),
                    auc={k: auc([v[n] for n in keep], [order[n] in y2 for n in keep]) for k, v in S.items()})
        return dict(rest=rest, pair=pair, kind=kind, tx=len(rows), accounts=len(ent), laundering=sum(elab.values()), edges=len(elab),
                    flag=flag, static={c: me in base[c] for c in CODES},
                    alerts={c: [len(h), sum(elab[x] for x in h)] for c, h in hit.items()},
                    n_alerts=Counter(f["code"] for f in fs), auc={k: auc(v, y) for k, v in S.items()}, sec=round(time.time() - t0, 2))
    finally:
        case.delete()


CASES = os.environ.get("AML_CASES", "tools/out/amlworld_cases.pkl")
if os.environ.get("AML_CSV"):  # step 1: draw the seeds and extract the cases
    t = load(os.environ["AML_CSV"])
    out_n, in_n, dirty, tx, ptr = index(t)
    P, n_cand = pairs(out_n, in_n, dirty)
    print(f"{len(t['u'])} transactions, {len(out_n)} accounts, {int(t['y'].sum())} labelled; {int(dirty.sum())} accounts with a "
          f"label, {n_cand} of them with {LO}-{HI} transactions; {len(P)} matched pairs; rates {t['rate']}")
    cases = []
    for n, (a, b) in enumerate(P):
        for s, kind in ((a, "laundering"), (b, "control")):
            ks = build(s, t, out_n + in_n, tx, ptr)
            cases.append((s, kind, n, [(int(t["u"][k]), int(t["v"][k]), float(t["usd"][k]), str(t["date"][k]), int(t["y"][k]))
                                       for k in ks if t["usd"][k] >= 0.01]))
    os.makedirs(os.path.dirname(CASES), exist_ok=True)
    pickle.dump(cases, open(CASES, "wb"))
else:  # step 2: analyse them (AML_PART=i/n runs part i of n)
    user, _ = User.objects.get_or_create(username="demo")
    with open(os.environ.get("AML_OUT", "tools/out/amlworld.jsonl"), "w") as fh:
        for s, kind, n, rows in pickle.load(open(CASES, "rb")):
            if n % PARTS == PART and n < PAIRS:
                fh.write(json.dumps(one(s, kind, n, rows, user)) + "\n"); fh.flush()
