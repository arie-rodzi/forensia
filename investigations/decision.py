"""FORENSIA Risk — investigative decision support.

Entities are ranked for investigative priority with fuzzy TOPSIS (Chen, 2000). Each criterion is a crisp,
explainable indicator computed from the case; criterion importance is given linguistically (Very low … Very high)
and modelled as triangular fuzzy numbers (TFN). The closeness coefficient CC ∈ [0, 1] orders the entities; the
analyst can change the importance of any criterion and the ranking is recomputed (sensitivity analysis).
"""
import math

IMPORTANCE = {  # linguistic weight -> TFN
    "VL": (0.0, 0.0, 0.25), "L": (0.0, 0.25, 0.5), "M": (0.25, 0.5, 0.75), "H": (0.5, 0.75, 1.0), "VH": (0.75, 1.0, 1.0)}
IMPORTANCE_LABELS = [("VL", "Very low"), ("L", "Low"), ("M", "Medium"), ("H", "High"), ("VH", "Very high")]

CRITERIA = [  # key, label, default importance, explanation
    ("patterns", "Pattern severity", "VH", "Sum of detected patterns involving the entity, weighted by level (High 3, Medium 2, Low 1) × μ"),
    ("broker", "Fuzzy betweenness", "H", "How often the entity lies on the most credible money paths (brokerage)"),
    ("passthrough", "Pass-through ratio", "H", "Share of incoming money forwarded out (0–1, capped at 1)"),
    ("volume", "Money volume", "M", "log10 of inflow + outflow (RM)"),
    ("sources", "Distinct sources", "M", "Number of distinct parties sending money to the entity"),
    ("reports", "Police-report mentions", "VH", "Times named in police reports (as recipient or other named person)"),
    ("cash", "Cash-out ratio", "M", "Share of incoming money withdrawn in cash"),
    ("links", "Non-financial links", "M", "Number of links other than money (ownership, family, phone, address, calls)"),
]
LEVEL_W = {"High": 3, "Medium": 2, "Low": 1}


def police_mentions(case):
    """{entity_id: number of police-report mentions as recipient or other named person}."""
    from collections import Counter
    from .models import Mention
    return Counter(m.entity_id for m in Mention.objects.filter(document__case=case, role__in=("recipient", "suspect")))


def indicators(res, mentions):
    """Crisp decision matrix: {entity_id: {criterion: value}} for people, companies and others (not cash/identifiers)."""
    ent = {e.id: e for e in res["entities"] if e.kind in ("person", "company", "other")}
    m = res["metrics"]
    pat = {i: 0.0 for i in ent}
    for f in res["findings"]:
        for i in set(f["entities"]):
            if i in pat:
                pat[i] += LEVEL_W[f["level"]] * f["mu"]
    cash_out, srcs = {i: 0.0 for i in ent}, {i: set() for i in ent}
    kinds = {e.id: e.kind for e in res["entities"]}
    for e in res["edges"]:
        if e["u"] in cash_out and kinds.get(e["v"]) == "cash":
            cash_out[e["u"]] += e["amount"]
        if e["v"] in srcs and e["u"] != e["v"]:
            srcs[e["v"]].add(e["u"])
    links = {i: 0 for i in ent}
    for l in res.get("links", []):
        for i in (l.source_id, l.target_id):
            if i in links:
                links[i] += 1
    rows = {}
    for i, e in ent.items():
        x = m[i]
        if x["inflow"] + x["outflow"] == 0 and not links[i] and not mentions.get(i):
            continue
        rows[i] = {"patterns": pat[i], "broker": x["fuzzy_betweenness"], "passthrough": min(1.0, x["passthrough"] or 0.0),
                   "volume": math.log10(1 + x["inflow"] + x["outflow"]), "sources": len(srcs[i]),
                   "reports": mentions.get(i, 0), "cash": min(1.0, cash_out[i] / x["inflow"]) if x["inflow"] else 0.0,
                   "links": links[i]}
    return rows


def fuzzy_topsis(rows, importance):
    """All criteria are benefit criteria (higher = more suspicious). Returns [(entity_id, CC, contributions)]."""
    if not rows:
        return []
    keys = [c[0] for c in CRITERIA]
    norm = {k: math.sqrt(sum(r[k] ** 2 for r in rows.values())) or 1.0 for k in keys}
    w = {k: IMPORTANCE.get(importance.get(k, "M"), IMPORTANCE["M"]) for k in keys}
    # weighted normalised fuzzy matrix (crisp ratings × fuzzy weights)
    V = {i: {k: tuple(r[k] / norm[k] * wk for wk in w[k]) for k in keys} for i, r in rows.items()}
    fpis = {k: max(V[i][k][2] for i in V) for k in keys}  # fuzzy positive ideal (crisp max of upper bounds)
    fnis = {k: min(V[i][k][0] for i in V) for k in keys}
    dist = lambda a, b: math.sqrt(sum((x - b) ** 2 for x in a) / 3)  # vertex distance to a crisp point
    out = []
    for i in V:
        dp = sum(dist(V[i][k], fpis[k]) for k in keys)
        dn = sum(dist(V[i][k], fnis[k]) for k in keys)
        cc = dn / (dp + dn) if dp + dn else 0.0
        contrib = sorted(((k, sum(V[i][k]) / 3) for k in keys), key=lambda kv: -kv[1])
        out.append((i, round(cc, 4), contrib))
    out.sort(key=lambda t: -t[1])
    return out


ACTIONS = {
    "patterns": "Prioritise review of the detected patterns and their supporting transactions.",
    "broker": "Map this entity's role as intermediary; obtain statements of upstream and downstream parties.",
    "passthrough": "Request KYC/business-purpose records; consider asking the bank about the account's activity.",
    "volume": "Reconcile the large flows against contracts, invoices and declared income.",
    "sources": "Identify each sender and the reason for payment (possible victims or collection scheme).",
    "reports": "Consider whether a freezing / blocking application is warranted and link the related police reports.",
    "cash": "Request cash withdrawal slips, ATM/branch locations and CCTV.",
    "links": "Verify ownership, family and communication links (registry, KYC, telco records).",
}


def tier(cc):
    if cc >= 0.45:
        return "Priority 1"
    if cc >= 0.30:
        return "Priority 2"
    return "Priority 3"
