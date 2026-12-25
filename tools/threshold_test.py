"""How much do the fixed settings matter?  Uses the cases extracted by amlworld_test.py (run that first, step 1).

  rules  each detector threshold is changed one at a time; share of laundering and of matched control accounts that are
         the subject of an alert. The released defaults are NOT chosen from these results.
  tiers  share of accounts with a labelled transaction in each review priority, in the laundering cases without the seed
         account, by case size: the closeness coefficient is normalised within a case, so it may depend on its size.
Usage: AML_PART=0/4 AML_OUT=part0.jsonl python manage.py shell -c "exec(open('tools/threshold_test.py').read())"
then   python tools/threshold_test.py part*.jsonl"""
import csv, inspect, io, json, os, pickle, sys
from collections import defaultdict

VARIANTS = {  # code: (text in detect_patterns, {setting: replacement}); the default is listed too
    "passthrough": [("share", "ratio >= 0.8 and", {"60%": "ratio >= 0.6 and", "70%": "ratio >= 0.7 and", "80%*": "ratio >= 0.8 and", "90%": "ratio >= 0.9 and"}),
                    ("window", "W = timedelta(days=case.passthrough_days)", {f"{d}d" + "*" * (d == 3): f"W = timedelta(days={d})" for d in (1, 2, 3, 5, 7)})],
    "pooling": [("sources", "if len(sources) >= 4 and", {f"{n}" + "*" * (n == 4): f"if len(sources) >= {n} and" for n in (3, 4, 5, 6)})],
    "smurfing": [("tolerance", "<= 0.1 * a[\"amount\"]", {f"{t:.0%}" + "*" * (t == .1): f"<= {t} * a[\"amount\"]" for t in (.05, .1, .2)}),
                 ("transfers", "if len(grp) >= 3 and", {f"{n}" + "*" * (n == 3): f"if len(grp) >= {n} and" for n in (3, 4, 5)})],
    "layering": [("hops", "if len(p) >= 3 and d in ent", {f"{n}" + "*" * (n == 3): f"if len(p) >= {n} and d in ent" for n in (2, 3, 4)})]}


def main():
    from django.contrib.auth.models import User
    from django.core.files.uploadedfile import SimpleUploadedFile
    from investigations import analysis as A, decision as D, ingest as I
    from investigations.models import Case
    A.MAX_PER_CODE = 10 ** 9
    A.analysis_or_none = I.analysis_or_none = lambda case: None
    src = inspect.getsource(A.detect_patterns)
    i, j = src.index("    seen = set()\n    for n_cyc"), src.index("    # 7. Layering")
    src = src[:i] + src[j:]  # cycles have no threshold tested here and dominate the run time
    funcs = {}
    for code, group in VARIANTS.items():
        for name, old, options in group:
            assert src.count(old) == 1, old
            for label, new in options.items():
                ns = dict(vars(A)); exec(src.replace(old, new), ns)
                funcs[f"{code}|{name}|{label}"] = (code, ns["detect_patterns"])
    part, parts = map(int, os.environ.get("AML_PART", "0/1").split("/"))
    user, _ = User.objects.get_or_create(username="demo")
    label = lambda a: f"ACCOUNT {a:07d}"
    w_ = {k: d for k, _, d, _ in D.CRITERIA}
    with open(os.environ.get("AML_OUT", "tools/out/thresholds.jsonl"), "w") as fh:
        for seed, kind, n, rows in pickle.load(open(os.environ.get("AML_CASES", "tools/out/amlworld_cases.pkl"), "rb")):
            if n % parts != part or n >= int(os.environ.get("AML_PAIRS", 1000)):
                continue
            buf = io.StringIO(); cw = csv.writer(buf)
            cw.writerow(["Source_Label", "Target_Label", "Amount", "Transaction_Date", "Narrative"])
            cw.writerows([label(u), label(v), f"{usd:.2f}", day, "transfer"] for u, v, usd, day, _ in rows)
            case = Case.objects.create(name=f"THRESHOLDS {seed}", owner=user)
            try:
                I.ingest(case, SimpleUploadedFile("amlworld.csv", buf.getvalue().encode()), user)
                res = A._full_analysis(case)
                ent = {e.id: e.name for e in res["entities"]}
                me = next(i for i, x in ent.items() if x == label(seed))
                hit = {}
                for key, (code, f) in funcs.items():
                    hit[key] = any(me in (x["entities"] if code == "layering" else x["entities"][:1])
                                   for x in f(case, res["entities"], res["edges"], res["G"]) if x["code"] == code)
                dirty = {label(a) for u, v, _, _, y in rows if y and seed not in (u, v) for a in (u, v)}
                cc = [(c, ent[i] in dirty) for i, c, _ in D.fuzzy_topsis(D.indicators(res, D.police_mentions(case)), w_) if i != me]
                fh.write(json.dumps(dict(pair=n, kind=kind, hit=hit, entities=len(ent), cc=cc)) + "\n"); fh.flush()
            finally:
                case.delete()


def summary(files):
    R = [json.loads(l) for f in files for l in open(f)]
    L, C = ([r for r in R if r["kind"] == k] for k in ("laundering", "control"))
    print(f"{len(L)} + {len(C)} cases\n\nRules (* = released default): % of laundering / control accounts flagged, difference, ratio")
    for key in L[0]["hit"]:
        a, b = (100 * sum(r["hit"][key] for r in X) / len(X) for X in (L, C))
        print(f"  {key:32} {a:5.1f} / {b:5.1f}   {a - b:+5.1f}   {a / b if b else float('nan'):.2f}")
    print("\nReview priorities, laundering cases without the seed account: accounts, % with a labelled transaction")
    size = sorted(r["entities"] for r in L)
    cuts = [0, size[len(size) // 3], size[2 * len(size) // 3], 10 ** 9]
    for lo, hi in [(0, 10 ** 9)] + list(zip(cuts, cuts[1:])):
        S = [r for r in L if lo < r["entities"] <= hi]
        t = defaultdict(list)
        for r in S:
            for k, (c, y) in enumerate(r["cc"]):
                t[1 if c >= .45 else 2 if c >= .3 else 3].append(y)
        tot = sum(map(len, t.values()))
        print(f"  cases with {lo + 1}-{hi if hi < 10 ** 9 else size[-1]} entities (n={len(S)}): " + "; ".join(
            f"P{k} {len(t[k])} ({100 * len(t[k]) / tot:.1f}%) {100 * sum(t[k]) / max(len(t[k]), 1):.1f}%" for k in (1, 2, 3))
            + f"; all {100 * sum(map(sum, t.values())) / tot:.1f}%")


if len(sys.argv) > 1 and sys.argv[1].endswith(".jsonl"):
    summary(sys.argv[1:])
else:
    main()
