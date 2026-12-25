"""Temporal fuzzy transaction-network analysis engine.

Every transfer is a directed, time-stamped edge (u -> v, amount, date, mu). mu in (0, 1] is a fuzzy
membership degree = data confidence (running-balance check / source type) x identity confidence (entity match).
A transfer evidenced by two independent documents (e.g. debit in A's statement and credit in B's, or a police
report and a statement) is merged and its membership reinforced with the probabilistic sum
mu = 1 - (1 - mu1)(1 - mu2). One document can support a merged transfer only once, so equal transfers repeated
within a document stay separate. The confidence of a pattern built on transfers is the minimum membership of its
edges (Goedel t-norm; conservative); patterns built on identifiers or relationships are explained in docs/parameters.md.
"""
import math
from collections import defaultdict
from datetime import timedelta

import networkx as nx

from .models import Link, Mention, Transaction

RM = lambda x: f"RM {x:,.2f}"
HOP_COST = 1e-3  # small cost per hop: shortest-path counting needs strictly positive edge costs (mu = 1 gives -ln mu = 0)
MAX_PER_CODE = 100  # findings listed per typology (highest level, mu and amount first)
LAYERING_PER_SOURCE = 10  # chains reported per originator
LEVELS = {"High": 0, "Medium": 1, "Low": 2}


def build_edges(case):
    txs = (Transaction.objects.filter(document__case=case)
           .select_related("document", "document__holder"))
    edges = []
    for t in txs:
        doc = t.document
        if doc.kind == "statement":
            h, c = doc.holder_id, t.counterparty_id
            if h is None or c is None:
                continue
            u, v = (h, c) if t.debit else (c, h)
            source = ("s", h)
        else:
            u, v = t.sender_id, t.receiver_id
            if u is None or v is None:
                continue
            source = ("d", doc.id)
        amt = float(t.debit or t.credit)
        if amt <= 0:
            continue
        edges.append({"id": f"t{t.id}", "u": u, "v": v, "amount": amt, "date": t.date, "mu": t.mu, "tx": [t.id],
                      "support": 1, "channel": t.channel, "desc": t.description[:140], "source": source,
                      "kinds": {doc.kind}, "doc": doc.id})
    # merge the same transfer evidenced by different documents
    index = defaultdict(list)
    for e in edges:
        index[(e["u"], e["v"], round(e["amount"], 2))].append(e)
    out = []
    for group in index.values():
        used = set()
        for i, a in enumerate(group):
            if i in used:
                continue
            first, sources = a["date"], {a["source"]}
            # nearest date first, so that repeated equal transfers are paired with their own counterpart
            for j in sorted(range(i + 1, len(group)), key=lambda j: abs((first - group[j]["date"]).days)):
                b = group[j]
                if j in used or b["source"] in sources:
                    continue
                tol = 3 if "report" in a["kinds"] | b["kinds"] else 2
                if abs((first - b["date"]).days) <= tol:
                    sources.add(b["source"])
                    a = dict(a, mu=round(1 - (1 - a["mu"]) * (1 - b["mu"]), 3), tx=a["tx"] + b["tx"],
                             support=a["support"] + 1, date=min(a["date"], b["date"]), kinds=a["kinds"] | b["kinds"])
                    used.add(j)
            out.append(a)
    out.sort(key=lambda e: (e["date"], e["id"]))
    return out


def edge_cost(mu):
    """Cost -ln(mu) plus HOP_COST, in integer micro-units so that equally credible paths tie exactly."""
    return round(1e6 * (HOP_COST - math.log(max(mu, 1e-6))))


def simple_graph(edges):
    G = nx.DiGraph()
    for e in edges:
        if e["u"] == e["v"]:
            continue
        if G.has_edge(e["u"], e["v"]):
            d = G[e["u"]][e["v"]]
            d["amount"] += e["amount"]
            d["mu"] = max(d["mu"], e["mu"])
            d["n"] += 1
        else:
            G.add_edge(e["u"], e["v"], amount=e["amount"], mu=e["mu"], n=1)
    for _, _, d in G.edges(data=True):
        d["cost"] = edge_cost(d["mu"])  # most credible path (max product of mu); ties -> fewest hops
        d["w"] = d["amount"] * d["mu"]
    return G


def metrics(entities, edges, G):
    inflow, outflow = defaultdict(float), defaultdict(float)
    for e in edges:
        if e["u"] != e["v"]:
            outflow[e["u"]] += e["amount"]
            inflow[e["v"]] += e["amount"]
    n = G.number_of_nodes()
    k = min(n, 120) if n > 1500 else None  # sampled (Brandes-Pich) estimate on large graphs
    btw_fuzzy = nx.betweenness_centrality(G, weight="cost", k=k, seed=7) if n > 2 else {}
    btw = nx.betweenness_centrality(G, k=k, seed=7) if n > 2 else {}
    try:
        pr = nx.pagerank(G, weight="w") if n else {}
    except nx.PowerIterationFailedConvergence:
        pr = {}
    res = {}
    for ent in entities:
        i = ent.id
        res[i] = {"inflow": inflow[i], "outflow": outflow[i],
                  "in_degree": G.in_degree(i) if i in G else 0, "out_degree": G.out_degree(i) if i in G else 0,
                  "fuzzy_betweenness": round(btw_fuzzy.get(i, 0), 4), "betweenness": round(btw.get(i, 0), 4),
                  "pagerank": round(pr.get(i, 0), 4),
                  "passthrough": round(outflow[i] / inflow[i], 3) if inflow[i] else None}
    return res


def _level(mu, strong=True):
    if mu >= 0.85 and strong:
        return "High"
    return "Medium" if mu >= 0.6 else "Low"


def detect_patterns(case, entities, edges, G):
    ent = {e.id: e for e in entities}
    name = lambda i: ent[i].name if i in ent else str(i)
    is_cash = lambda i: i in ent and ent[i].kind == "cash"
    W = timedelta(days=case.passthrough_days)
    T = float(case.reporting_threshold)
    F = []

    def add(pattern, code, entity_ids, edge_ids, evidence, mu, strong=True):
        F.append({"pattern": pattern, "code": code, "entities": list(entity_ids), "edges": list(edge_ids),
                  "entity_names": ", ".join(name(i) for i in entity_ids), "evidence": evidence,
                  "mu": round(mu, 3), "level": _level(mu, strong)})

    out_of, into = defaultdict(list), defaultdict(list)
    for e in edges:
        if e["u"] != e["v"]:
            out_of[e["u"]].append(e)
            into[e["v"]].append(e)

    # 1. Pass-through: incoming funds forwarded within window W (FIFO matching)
    for i in ent:
        ins, outs = into[i], out_of[i]
        if not ins or not outs:
            continue
        total_in = sum(e["amount"] for e in ins)
        pool = [[e["date"], e["amount"], e] for e in sorted(ins, key=lambda e: e["date"])]
        matched, used = 0.0, set()
        for o in sorted(outs, key=lambda e: e["date"]):
            need = o["amount"]
            for p in pool:
                if need <= 0:
                    break
                if p[1] > 0 and p[0] <= o["date"] <= p[0] + W:
                    take = min(need, p[1])
                    p[1] -= take
                    need -= take
                    matched += take
                    used.update([p[2]["id"], o["id"]])
        ratio = matched / total_in if total_in else 0
        if ratio >= 0.8 and total_in >= 10000:
            sel = [e for e in ins + outs if e["id"] in used]
            add("Pass-through activity", "passthrough", [i], [e["id"] for e in sel],
                f"{ratio:.0%} of {RM(total_in)} received was forwarded within ≤{case.passthrough_days} days "
                f"to {len({e['v'] for e in outs})} parties", min(e["mu"] for e in sel))

    # 2. Pooling (fan-in): >= 4 distinct sources
    for i in ent:
        sources = {e["u"] for e in into[i]}
        if len(sources) >= 4 and not is_cash(i):
            add("Funds pooled from many sources (fan-in)", "pooling", [i] + sorted(sources), [e["id"] for e in into[i]],
                f"Received {RM(sum(e['amount'] for e in into[i]))} from {len(sources)} distinct sources",
                min(e["mu"] for e in into[i]), strong=len(sources) >= 5)

    # 3. Smurfing: >= 3 transfers from one source within 2 days, near-equal amounts (±10%), >= 2 recipients
    for u, es in out_of.items():
        es = sorted(es, key=lambda e: e["date"])
        taken = set()
        for ai, a in enumerate(es):
            if a["id"] in taken:
                continue
            grp = []
            for b in es[ai:]:  # forward window of 2 days only (keeps large hubs tractable)
                if (b["date"] - a["date"]).days > 2:
                    break
                if abs(b["amount"] - a["amount"]) <= 0.1 * a["amount"] and b["id"] not in taken:
                    grp.append(b)
            recips = {b["v"] for b in grp}
            if len(grp) >= 3 and len(recips) >= 2:
                taken.update(b["id"] for b in grp)
                add("Split transfers (smurfing indicator)", "smurfing", [u] + sorted(recips), [b["id"] for b in grp],
                    f"{len(grp)} transfers of ≈{RM(a['amount'])} to {len(recips)} recipients within ≤2 days "
                    f"(total {RM(sum(b['amount'] for b in grp))})", min(b["mu"] for b in grp))

    # 4. Cash structuring: >= 2 cash transactions in [0.8T, T) within 7 days
    per_acct = defaultdict(list)
    for e in edges:
        if (is_cash(e["u"]) or is_cash(e["v"])) and 0.8 * T <= e["amount"] < T:
            per_acct[e["source"]].append(e)
    for src, es in per_acct.items():
        es.sort(key=lambda e: e["date"])
        for k in range(len(es)):
            grp = [x for x in es[k:] if (x["date"] - es[k]["date"]).days <= 7]
            if len(grp) >= 2:
                who = grp[0]["u"] if not is_cash(grp[0]["u"]) else grp[0]["v"]
                add("Cash transactions just below the reporting threshold", "structuring", [who], [x["id"] for x in grp],
                    f"{len(grp)} cash transactions between {RM(0.8 * T)} and {RM(T)} within 7 days",
                    min(x["mu"] for x in grp))
                break

    # 5. Strawman / money mule: person with >= 2 sources who forwards >= 80% or cashes out >= 50%
    for i, e in ent.items():
        if e.kind != "person":
            continue
        ins = into[i]
        sources = {x["u"] for x in ins}
        if len(sources) < 2:
            continue
        tin = sum(x["amount"] for x in ins)
        tout = sum(x["amount"] for x in out_of[i])
        tcash = sum(x["amount"] for x in out_of[i] if is_cash(x["v"]))
        if e.has_statement and (tout >= 0.8 * tin or tcash >= 0.5 * tin):
            es = ins + out_of[i]
            add("Nominee / mule-account indicators", "strawman", [i] + sorted(sources), [x["id"] for x in es],
                f"Person received {RM(tin)} from {len(sources)} sources; sent out {RM(tout)} (cash {RM(tcash)})",
                min(x["mu"] for x in es))
        elif not e.has_statement:
            add("Person receiving from multiple sources", "strawman_candidate", [i] + sorted(sources),
                [x["id"] for x in ins], f"Person (no statement on file) received {RM(tin)} from {len(sources)} "
                f"sources — this account's statement should be obtained", min(x["mu"] for x in ins), strong=False)

    # 6. Time-respecting circular flows (return to origin within 60 days)
    pairs = defaultdict(list)
    for e in edges:
        pairs[(e["u"], e["v"])].append(e)
    for v in pairs.values():
        v.sort(key=lambda e: e["date"])
    seen = set()
    for n_cyc, cyc in enumerate(nx.simple_cycles(G, length_bound=6 if G.number_of_edges() < 20000 else 4)):
        if n_cyc > 5000 or sum(f["code"] == "circular" for f in F) >= 50:
            break
        if len(cyc) < 2 or frozenset(cyc) in seen:
            continue
        path = _temporal_cycle(cyc, pairs)
        if path:
            seen.add(frozenset(cyc))
            add("Circular flow", "circular", cyc, [e["id"] for e in path],
                " → ".join(name(x) for x in cyc + [cyc[0]]) +
                f"; min. {RM(min(e['amount'] for e in path))}, returned within {(path[-1]['date'] - path[0]['date']).days} days",
                min(e["mu"] for e in path))

    # 7. Layering: time-respecting paths of >= 3 hops from the main sources to persons / cash
    # start from the largest originators: at least 3, about 5% of all senders, at most 25
    net_out = lambda i: sum(e["amount"] for e in out_of[i]) - sum(e["amount"] for e in into[i])
    senders = sorted((i for i in ent if out_of[i]), key=lambda i: -net_out(i))  # originators of funds first
    main_sources = senders[:min(25, max(3, round(0.05 * len(senders))))]
    for src in main_sources:
        # each source keeps its own best paths (largest amount carried end to end), so one hub cannot use up the list
        paths = [(d, p) for d, p in _temporal_paths(src, out_of).items()
                 if len(p) >= 3 and d in ent and ent[d].kind in ("person", "cash")]
        paths.sort(key=lambda dp: (-min(e["amount"] for e in dp[1]), -min(e["mu"] for e in dp[1])))
        for dst, path in paths[:LAYERING_PER_SOURCE]:
            nodes = [src] + [e["v"] for e in path]
            add("Multi-layer transfer chain (layering indicator)", "layering", nodes, [e["id"] for e in path],
                f"{len(path)} layers: " + " → ".join(name(x) for x in nodes), min(e["mu"] for e in path), strong=False)

    # 8. Rapid cash-out after a large credit
    for i in ent:
        for s_in in into[i]:
            if s_in["amount"] < 50000 or is_cash(s_in["u"]):
                continue
            cash = [e for e in out_of[i] if is_cash(e["v"]) and 0 <= (e["date"] - s_in["date"]).days <= 2]
            tot = sum(e["amount"] for e in cash)
            if tot >= 0.5 * s_in["amount"]:
                add("Rapid cash withdrawal after credit", "cashout", [i], [s_in["id"]] + [e["id"] for e in cash],
                    f"{RM(tot)} withdrawn in cash within ≤2 days of receiving {RM(s_in['amount'])}",
                    min(e["mu"] for e in [s_in] + cash))
                break

    # 9. Transfers between own accounts
    for i in ent:
        es = [e for e in edges if e["u"] == i and e["v"] == i]
        if es:
            add("Transfers between own accounts", "self", [i], [e["id"] for e in es],
                f"{len(es)} transfers ({RM(sum(e['amount'] for e in es))}) between accounts of the same entity",
                min(e["mu"] for e in es), strong=False)

    # 10. Account named in multiple police reports (typical mule account)
    rec = defaultdict(set)
    for m in Mention.objects.filter(document__case=case, role="recipient"):
        rec[m.entity_id].add(m.document_id)
    for i, docs in rec.items():
        if len(docs) >= 2 and i in ent:
            es = [e for e in into[i] if e["doc"] in docs or "report" in e["kinds"]]
            add("Account named in multiple police reports", "multi_report", [i] + sorted({e["u"] for e in es}),
                [e["id"] for e in es], f"Named as recipient in {len(docs)} separate police reports "
                f"(total claimed {RM(sum(e['amount'] for e in es))})", min((e["mu"] for e in es), default=0.6))

    # 10b. Same suspect named in several police reports (linked by name, phone or account)
    sus = defaultdict(set)
    for m in Mention.objects.filter(document__case=case, role="suspect"):
        sus[m.entity_id].add(m.document_id)
    for i, docs in sus.items():
        if len(docs) >= 2 and i in ent:
            ids = ", ".join(f"{k}: {', '.join(v)}" for k, v in ent[i].identifiers.items() if v)
            add("Same person named in several police reports", "repeat_suspect", [i], [],
                f"Named in {len(docs)} separate police reports" + (f" ({ids})" if ids else ""), 0.9)

    # 11. Report claims corroborated by bank statements
    corr = [e for e in edges if "report" in e["kinds"] and len(e["kinds"]) > 1]
    if corr:
        add("Police report corroborated by bank statement", "corroborated", sorted({x for e in corr for x in (e["u"], e["v"])}),
            [e["id"] for e in corr], f"{len(corr)} transfer(s) claimed in police reports also appear in bank "
            f"statements ({RM(sum(e['amount'] for e in corr))})", min(e["mu"] for e in corr))

    # 12. Shared identifiers (same IC / phone / account on different entities)
    owners = defaultdict(set)
    for e in entities:
        if e.kind in ("phone", "email"):  # the identifier entity itself is not a second owner
            continue
        for kind, vals in (e.identifiers or {}).items():
            for v in vals:
                owners[(kind, v)].add(e.id)
    for (kind, v), ids in owners.items():
        if len(ids) >= 2:
            label = {"ic": "IC number", "phone": "phone number", "account": "account number"}.get(kind, kind)
            add("Shared identifier", "shared_id", sorted(ids), [],
                f"Same {label} {v} linked to {len(ids)} entities — may indicate an alias or a common controller (to be verified)", 0.9)

    # 13-14. Non-financial relationships behind money flows
    R = relationship_graph(case)
    if R.number_of_edges():
        pairs_done = set()
        flows = defaultdict(list)
        for e in edges:
            if e["u"] != e["v"] and not is_cash(e["u"]) and not is_cash(e["v"]):
                flows[frozenset((e["u"], e["v"]))].append(e)
        for pair, es in flows.items():
            u, v = tuple(pair)
            if u not in R or v not in R or pair in pairs_done:
                continue
            try:
                path = nx.shortest_path(R, u, v, weight="cost")
            except nx.NetworkXNoPath:
                continue
            if len(path) - 1 > 3:
                continue
            pairs_done.add(pair)
            mu_rel = math.prod(R[a][b]["mu"] for a, b in zip(path, path[1:]))
            add("Related-party transactions", "related_party", path, [e["id"] for e in es],
                f"{RM(sum(e['amount'] for e in es))} moved between {name(u)} and {name(v)}, who are connected by: "
                + _describe(path, R, name), min(mu_rel, min(e["mu"] for e in es)))
        sus = {m.entity_id for m in Mention.objects.filter(document__case=case, role="suspect")}
        recs = {m.entity_id for m in Mention.objects.filter(document__case=case, role="recipient")}
        for s_ in sus:
            for r_ in recs:
                if s_ == r_ or s_ not in R or r_ not in R:
                    continue
                try:
                    path = nx.shortest_path(R, s_, r_, weight="cost")
                except nx.NetworkXNoPath:
                    continue
                if len(path) - 1 <= 4:
                    add("Link between a person named in a report and a recipient account holder", "suspect_link", path, [],
                        f"{name(s_)}, named in a police report, is linked to {name(r_)}, holder of an account that received complainants' funds: "
                        + _describe(path, R, name), math.prod(R[a][b]["mu"] for a, b in zip(path, path[1:])))

    amt = {e["id"]: e["amount"] for e in edges}
    F.sort(key=lambda d: (LEVELS[d["level"]], -d["mu"], -sum(amt.get(x, 0) for x in d["edges"])))
    kept, per_code = [], defaultdict(int)  # keep reports readable on very large cases
    for f in F:
        per_code[f["code"]] += 1
        if per_code[f["code"]] <= MAX_PER_CODE:
            kept.append(f)
    return kept


def relationship_graph(case):
    """Undirected graph of non-financial links; parallel links keep the most credible one."""
    R = nx.Graph()
    for l in Link.objects.filter(case=case):
        a, b = l.source_id, l.target_id
        if R.has_edge(a, b) and R[a][b]["mu"] >= l.mu:
            continue
        R.add_edge(a, b, mu=l.mu, kind=l.get_kind_display(), label=l.label or l.get_kind_display(),
                   cost=-math.log(max(l.mu, 1e-6)))
    return R


def _describe(path, R, name):
    parts = [name(path[0])]
    for a, b in zip(path, path[1:]):
        parts.append(f"—[{R[a][b]['label']}]— {name(b)}")
    return " ".join(parts)


def communities(entities, edges, case):
    """Louvain communities on the combined money + relationship network (weights: amount share, link mu)."""
    H = nx.Graph()
    tot = sum(e["amount"] for e in edges) or 1
    for e in edges:
        if e["u"] != e["v"]:
            w = H[e["u"]][e["v"]]["weight"] if H.has_edge(e["u"], e["v"]) else 0
            H.add_edge(e["u"], e["v"], weight=w + 10 * e["amount"] / tot * e["mu"] + 0.2)
    for a, b, d in relationship_graph(case).edges(data=True):
        w = H[a][b]["weight"] if H.has_edge(a, b) else 0
        H.add_edge(a, b, weight=w + 0.5 * d["mu"])
    if H.number_of_edges() == 0:
        return {}
    comms = nx.community.louvain_communities(H, weight="weight", seed=7)
    return {n: i for i, c in enumerate(sorted(comms, key=len, reverse=True)) for n in c}


def _temporal_cycle(cyc, pairs, max_days=60):
    n = len(cyc)
    for r in range(n):
        nodes = cyc[r:] + cyc[:r]
        for first in pairs[(nodes[0], nodes[1])]:
            path, t = [first], first["date"]
            for k in range(1, n):
                nxt = next((e for e in pairs[(nodes[k], nodes[(k + 1) % n])] if e["date"] >= t), None)
                if nxt is None:
                    break
                path.append(nxt)
                t = nxt["date"]
            if len(path) == n and (t - first["date"]).days <= max_days:
                return path
    return None


def _temporal_paths(src, out_of, max_hops=6):
    """Layered BFS over time-respecting paths (non-decreasing dates); shortest hop path to each node."""
    best = {src: []}
    frontier = [(src, None, [])]
    for _ in range(max_hops):
        nxt = []
        for u, t, path in frontier:
            for e in out_of[u]:
                if (t is None or e["date"] >= t) and e["v"] not in best:
                    p = path + [e]
                    best[e["v"]] = p
                    nxt.append((e["v"], e["date"], p))
        frontier = nxt
    return {k: v for k, v in best.items() if k != src}


BACKGROUND_THRESHOLD = 15000  # transactions; larger cases are analysed in a background thread


ENGINE_VERSION = "2026.12.25d"  # bump when detection logic or wording changes (invalidates cached analyses)


def _key(case):
    return f"fs:analysis:{ENGINE_VERSION}:{case.pk}:{case.created.timestamp():.0f}:{case.version}"


def full_analysis(case):
    """Cached per case version (every ingest/edit bumps Case.version)."""
    from django.core.cache import cache
    res = cache.get(_key(case))
    if res is None:
        res = _full_analysis(case)
        cache.set(_key(case), res)
    return res


def analysis_or_none(case):
    """Return the cached analysis; for large cases start it in the background and return None while it runs."""
    import threading

    from django.core.cache import cache
    from django.db import close_old_connections
    res = cache.get(_key(case))
    if res is not None:
        return res
    if Transaction.objects.filter(document__case=case).count() < BACKGROUND_THRESHOLD:
        return full_analysis(case)
    if cache.add(_key(case) + ":running", 1, timeout=1800):
        def run():
            close_old_connections()
            try:
                full_analysis(case)
            finally:
                cache.delete(_key(case) + ":running")
                close_old_connections()
        threading.Thread(target=run, daemon=True).start()
    return None


def _full_analysis(case):
    entities = list(case.entities.all())
    edges = build_edges(case)
    G = simple_graph(edges)
    return {"entities": entities, "edges": edges, "G": G, "metrics": metrics(entities, edges, G),
            "findings": detect_patterns(case, entities, edges, G), "communities": communities(entities, edges, case),
            "links": list(Link.objects.filter(case=case).select_related("document"))}
