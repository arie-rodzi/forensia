"""Court-style expert report (PDF and Word) in English, Bahasa Melayu or Bahasa Indonesia.

Each finding is written as Fact -> Analysis -> Inference -> Limitation -> Further evidence, the structure used
in forensic accounting workshops, so the report can be lifted into an investigation paper.
"""
import io
import re
from collections import Counter
from django.utils import timezone

from . import analysis as A
from .i18n import T
from .models import Transaction

RM = lambda x: f"RM {x:,.2f}"

GUIDE = {  # code -> (analysis, inference, further evidence) — descriptive, never accusatory
    'passthrough': ('Funds entering the account leave again within days, with little retained balance.',
        'The pattern is consistent with a transit (layering) account; a legitimate business explanation should be sought.',
        'Obtain KYC and business-activity records; compare the stated purpose with the actual flows.'),
    'pooling': ('The account collects funds from many distinct sources.',
        'Consistent with a collection (pooling) arrangement; the purpose of each payment should be established.',
        'Identify each source and the reason for payment; request invoices or contracts.'),
    'smurfing': ('Several near-equal transfers were split from one source to several recipients over a short period.',
        'Consistent with the splitting of transfers, which can be used to avoid scrutiny thresholds; this requires further inquiry.',
        "Obtain the recipients' statements to trace onward movement and any return of funds."),
    'structuring': ('Repeated cash transactions just below the reporting threshold.',
        'Consistent with structuring; whether it was intended to avoid reporting cannot be determined from the records alone.',
        'Request cash transaction reports, branch CCTV and teller records.'),
    'strawman': ('A person receives from several sources and forwards or withdraws most of it.',
        "The activity is consistent with indicators of a nominee or mule account; the account holder's knowledge and role are not established by these records.",
        'Obtain account-opening and KYC records; interview the account holder about the source and use of the funds.'),
    'strawman_candidate': ('A person without a statement on file receives from several sources.',
        "The account's own activity is not visible; no inference can be drawn until its statement is obtained.",
        "Obtain this person's bank statement (production order)."),
    'circular': ('Funds return to their origin through intermediaries in time order.',
        'Consistent with round-tripping; the commercial basis of each leg should be verified.',
        'Check the underlying contracts/invoices of each leg; confirm whether the parties are under common control.'),
    'layering': ('Money passes through three or more successive layers before reaching a person or cash.',
        'Consistent with layering; the purpose of each intermediate step should be verified.',
        "Trace each intermediate account's purpose and beneficial ownership."),
    'cashout': ('A large credit is followed quickly by cash withdrawal.',
        'Rapid conversion to cash limits further tracing; the reason for the withdrawals should be established.',
        'Request withdrawal slips, ATM/branch locations and CCTV.'),
    'self': ('Transfers between accounts held by the same entity.',
        'May reflect legitimate treasury movements or internal layering; requires explanation.',
        'Confirm the business reason for maintaining multiple accounts.'),
    'multi_report': ('The same account is named as recipient in several independent police reports.',
        "Independent complaints naming the same account strengthen the need to examine it; this does not by itself establish the account holder's knowledge.",
        'Consider whether a freezing / blocking application is warranted; obtain account-opening documents and IP/device logs.'),
    'repeat_suspect': ('The same person (by name, phone or account) is named in several police reports.',
        'May indicate a common actor behind several complaints; identity must be confirmed independently.',
        'Request telco subscriber records and compare the reports.'),
    'corroborated': ('Transfers described by complainants also appear in bank statements.',
        "The complainants' statements are consistent with the financial records.",
        'Use the matching statement rows as documentary evidence.'),
    'related_party': ('Money moved between parties that are linked by ownership, family, address or phone.',
        "The transactions may not be at arm's length; disclosure and approval should be checked.",
        'Obtain company registry extracts, KYC files and board resolutions approving the payments.'),
    'suspect_link': ("A person named in police reports is connected (calls, shared phone, family or ownership) to the holder of an account that received complainants' funds.",
        'The link warrants inquiry into the relationship between the two persons; it does not by itself establish involvement in any offence.',
        'Request full call records, subscriber details and device/IP logs for both parties; consider interviewing both parties.'),
    'shared_id': ('Different entities share the same identifier (IC, phone or account).',
        'May indicate an alias, nominee or common controller; to be verified.',
        'Verify identity documents and subscriber records for the shared identifier.'),
}


def _limitation(f, edges, lang="en"):
    es = [edges[i] for i in f["edges"] if i in edges]
    if not es:
        return T("Based on identifiers extracted from documents; not a money-flow measurement.", lang)
    single = sum(e["support"] < 2 for e in es)
    claims = sum("report" in e["kinds"] and e["support"] < 2 for e in es)
    parts = [f"Confidence μ = {f['mu']} (weakest supporting transfer)."]
    if single:
        parts.append(f"{single} of {len(es)} transfers are evidenced by a single document.")
    if claims:
        parts.append(f"{claims} rely only on a complainant's claim.")
    if f["mu"] < 0.85:
        parts.append("Some counterparties were identified from transaction descriptions only.")
    return " ".join(T(x, lang) for x in parts)


KIND_COLOUR = {"company": "#475569", "person": "#dc2626", "cash": "#d97706", "phone": "#0891b2", "email": "#0d9488",
               "address": "#16a34a", "vehicle": "#a16207", "device": "#4f46e5", "social": "#db2777", "other": "#7c3aed"}


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = "DejaVu Sans"
    return plt


def _wrap_label(name, n=20):
    import textwrap
    lines = textwrap.wrap(name, n)
    if len(lines) > 3:
        lines = lines[:3]
        lines[2] = lines[2][: n - 1] + "…"
    return "\n".join(lines)


def _short(a):
    return f"RM {a / 1e6:.2f}m" if a >= 1e6 else (f"RM {a / 1e3:.0f}k" if a >= 1e3 else f"RM {a:.0f}")


KIND_FILL = {"company": "#1e3a8a", "person": "#9d174d", "cash": "#b45309", "phone": "#0e7490", "email": "#6d28d9",
             "address": "#047857", "vehicle": "#854d0e", "device": "#4338ca", "social": "#be185d", "other": "#475569"}
MONEY_HI, MONEY_LO, REL_COL = "#f97316", "#94a3b8", "#10b981"


def _legend(ax, kinds, rel=True):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    names = {"company": "Company", "person": "Person", "cash": "Cash", "phone": "Phone", "email": "Email", "address": "Address",
             "vehicle": "Vehicle", "device": "Device", "social": "Social media", "other": "Other"}
    h = [Patch(facecolor=KIND_FILL[k], edgecolor="none", label=_LT(names[k])) for k in sorted(kinds)]
    h += [Line2D([0], [0], color=MONEY_HI, lw=4, label=_LT("Money (μ ≥ 0.9)")), Line2D([0], [0], color=MONEY_LO, lw=4, label=_LT("Money (μ < 0.9)"))]
    if rel:
        h.append(Line2D([0], [0], color=REL_COL, lw=2, ls="--", label=_LT("Relationship")))
    ax.legend(handles=h, loc="lower center", bbox_to_anchor=(0.5, -0.02), ncol=min(len(h), 6), frameon=False, fontsize=10)


_LT = lambda x: x  # replaced per report language in build()


_REL_LT = lambda x: x


def _set_lt(t, lang="en"):
    global _LT, _REL_LT
    from .i18n import rel_label
    _LT = t
    _REL_LT = lambda x: rel_label(x, lang)


def _separate(pos, min_dx=0.17, min_dy=0.09, iters=200):
    """Push overlapping label boxes apart (simple iterative overlap removal)."""
    import numpy as np
    keys = list(pos)
    P = np.array([pos[k] for k in keys], dtype=float)
    for _ in range(iters):
        moved = False
        for i in range(len(P)):
            for j in range(i + 1, len(P)):
                dx, dy = P[j] - P[i]
                if abs(dx) < min_dx and abs(dy) < min_dy:
                    push = np.array([np.sign(dx) or 1.0, np.sign(dy) or 1.0]) * np.array([min_dx - abs(dx), min_dy - abs(dy)]) / 2
                    if (min_dx - abs(dx)) / min_dx < (min_dy - abs(dy)) / min_dy:
                        push[1] = 0
                    else:
                        push[0] = 0
                    P[i] -= push
                    P[j] += push
                    moved = True
        if not moved:
            break
    return {k: tuple(P[n]) for n, k in enumerate(keys)}


def _callouts(ax, items, cards, size, paths=()):
    """Amount labels placed in free space near their arrow, joined to it by a thin leader line.
    Largest amounts are placed first so they get the closest spots."""
    import math
    r_ = ax.figure.canvas.get_renderer()
    inv = ax.transData.inverted()
    x_lo, x_hi = ax.get_xlim()
    y_lo, y_hi = ax.get_ylim()
    taken = [(x0 - .006, y0 - .01, x1 + .006, y1 + .01) for x0, y0, x1, y1 in cards.values()]
    hit = lambda b: any(b[0] < c[2] and b[2] > c[0] and b[1] < c[3] and b[3] > c[1] for c in taken) or \
        any(b[0] < px < b[2] and b[1] < py < b[3] for px, py in paths)
    for (axx, ayy), txt, col in items:
        hi = col == MONEY_HI
        t = ax.text(axx, ayy, txt, fontsize=size, ha="center", va="center", fontweight="bold", zorder=8,
                    color="#7c2d12" if hi else ("#065f46" if col == REL_COL else "#334155"),
                    bbox=dict(boxstyle="round,pad=0.3,rounding_size=0.5", fc="#fff7ed" if hi else ("#ecfdf5" if col == REL_COL else "white"),
                              ec=col, lw=1.1))
        (bx0, by0), (bx1, by1) = inv.transform(t.get_window_extent(r_).expanded(1.12, 1.3))
        w, h = bx1 - bx0, by1 - by0
        best = None
        for rad in (.045, .07, .095, .12, .15, .18, .22, .26, .31, .37):
            for k in range(24):
                ang = 2 * math.pi * k / 24
                cx, cy = axx + rad * math.cos(ang), ayy + rad * 0.75 * math.sin(ang)
                b = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
                if b[0] < x_lo or b[2] > x_hi or b[1] < y_lo or b[3] > y_hi or hit(b):
                    continue
                best = (cx, cy, b)
                break
            if best:
                break
        if best is None:
            best = (axx, ayy, (axx - w / 2, ayy - h / 2, axx + w / 2, ayy + h / 2))
        cx, cy, b = best
        taken.append(b)
        t.set_position((cx, cy))
        if (cx, cy) != (axx, ayy):
            ax.plot([axx, cx], [ayy, cy], color=col, lw=.9, ls=(0, (2, 1.5)), zorder=7, solid_capstyle="round")
            ax.plot([axx], [ayy], "o", ms=4.5, color=col, mec="white", mew=.8, zorder=7)


def _cards(ax, H, pos, ent, label_size=10, centre=None, edge_labels=None, label_at=0.5, wrap=20):
    """Entities drawn as labelled cards; arrows run between card borders so nothing is hidden."""
    import matplotlib.patheffects as pe
    amax = max([d.get("amount", 0) for *_, d in H.edges(data=True)] + [1])
    boxes, todo, paths = {}, [], []
    for n in H:
        e = ent[n]
        x, y = pos[n]
        boxes[n] = ax.text(x, y, _wrap_label(e.name, wrap), ha="center", va="center", fontsize=label_size + (1.5 if n == centre else 0),
                           fontweight="bold", color="white", zorder=5,
                           bbox=dict(boxstyle="round,pad=%s,rounding_size=0.6" % (2.2 if n == centre else 0.55), fc=KIND_FILL.get(e.kind, "#475569"),
                                     ec="#fbbf24" if n == centre else "white", lw=4 if n == centre else 1.5), clip_on=False)
        boxes[n].get_bbox_patch().set_path_effects([pe.withSimplePatchShadow(offset=(2.5, -2.5), shadow_rgbFace="#cbd5e1", alpha=1)])
    xs, ys = [p[0] for p in pos.values()], [p[1] for p in pos.values()]
    ax.set_xlim(min(xs) - .14, max(xs) + .14)
    ax.set_ylim(min(ys) - .16, max(ys) + .10)
    ax.figure.set_dpi(180)  # same dpi as _save, so card borders are measured at output scale
    ax.figure.canvas.draw()  # card sizes must be known so arrows stop exactly at the card border
    inv = ax.transData.inverted()
    ext = {}
    for n, b in boxes.items():
        (x0, y0), (x1, y1) = inv.transform(b.get_bbox_patch().get_window_extent())
        ext[n] = (x0, y0, x1, y1)

    def border(n, tx, ty, gap=.006):
        """Point where the line from card n's centre towards (tx, ty) leaves the card."""
        x0, y0, x1, y1 = ext[n]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        dx, dy = tx - cx, ty - cy
        hw, hh = (x1 - x0) / 2 + gap, (y1 - y0) / 2 + gap * 1.6
        k = min(hw / abs(dx) if dx else 1e9, hh / abs(dy) if dy else 1e9)
        return cx + dx * k, cy + dy * k
    for u, v, d in H.edges(data=True):
        money = bool(d.get("amount"))
        col = (MONEY_HI if d.get("mu", 1) >= .9 else MONEY_LO) if money else REL_COL
        rad = 0.45 if abs(pos[u][0] - pos[v][0]) < .05 and abs(pos[u][1] - pos[v][1]) > .3 else 0.06
        (p1x, p1y), (p2x, p2y) = border(u, *pos[v]), border(v, *pos[u])
        for k in range(26):  # sample the arrow so labels can keep off it
            tt = k / 25
            b2 = 2 * tt * (1 - tt) * rad
            paths.append((p1x + (p2x - p1x) * tt + b2 * (p2y - p1y), p1y + (p2y - p1y) * tt - b2 * (p2x - p1x)))
        ax.annotate("", xy=border(v, *pos[u]), xytext=border(u, *pos[v]), zorder=4,
                    arrowprops=dict(arrowstyle="-|>,head_length=0.8,head_width=0.42" if money else "-", color=col, lw=(2.0 + 5 * d["amount"] / amax) if money else 1.8,
                                    ls="-" if money else "--", shrinkA=0, shrinkB=0, mutation_scale=20, connectionstyle=f"arc3,rad={rad}"))
        if edge_labels and edge_labels.get((u, v)):
            (x1, y1), (x2, y2) = border(u, *pos[v]), border(v, *pos[u])
            bend = 0.5 * rad  # midpoint of the curved arrow
            todo.append(((x1 + (x2 - x1) / 2 + bend * (y2 - y1), y1 + (y2 - y1) / 2 - bend * (x2 - x1)), edge_labels[(u, v)], col))
    _callouts(ax, todo, ext, label_size - 1.5, paths)
    xs, ys = [p[0] for p in pos.values()], [p[1] for p in pos.values()]
    ax.set_xlim(min(xs) - .14, max(xs) + .14)
    ax.set_ylim(min(ys) - .16, max(ys) + .10)
    ax.set_axis_off()


class Fig(bytes):
    """PNG bytes (300 dpi, for Word) carrying a vector SVG copy (for PDF, stays sharp at any zoom)."""
    svg = None


def _save(fig):
    buf, vec = io.BytesIO(), io.BytesIO()
    fig.savefig(buf, format="png", dpi=300, facecolor="white", bbox_inches="tight", pad_inches=0.15)
    fig.savefig(vec, format="svg", facecolor="white", bbox_inches="tight", pad_inches=0.15)
    _plt().close(fig)
    out = Fig(buf.getvalue())
    out.svg = vec.getvalue()
    return out


def _norm(pos):
    xs, ys = [p[0] for p in pos.values()], [p[1] for p in pos.values()]
    sx, sy = (max(xs) - min(xs)) or 1, (max(ys) - min(ys)) or 1
    return {k: ((x - min(xs)) / sx, (y - min(ys)) / sy) for k, (x, y) in pos.items()}


def overview_png(r, top=16):
    """The most active entities with their money flows and non-financial relationships."""
    import networkx as nx
    plt = _plt()
    m, ent, G = r["metrics"], {e.id: e for e in r["entities"]}, r["G"]
    if G.number_of_nodes() == 0:
        return None
    keep = set(sorted((n for n in G if ent[n].kind != "cash"), key=lambda i: -(m[i]["inflow"] + m[i]["outflow"]))[:top])
    H = nx.DiGraph()
    for u, v, d in G.edges(data=True):
        if u in keep and v in keep:
            H.add_edge(u, v, amount=d["amount"], mu=d["mu"])
    for l in r.get("links", []):
        if l.source_id in keep and l.target_id in keep and ent[l.source_id].kind not in ("phone", "address") \
                and not H.has_edge(l.source_id, l.target_id) and not H.has_edge(l.target_id, l.source_id):
            H.add_edge(l.source_id, l.target_id)
    pos = _separate(_norm(nx.kamada_kawai_layout(H.to_undirected())), 0.29, 0.16, iters=600)
    labels = {(u, v): _short(d["amount"]) for u, v, d in H.edges(data=True) if d.get("amount")}
    fig, ax = plt.subplots(figsize=(15, 9.4))
    _cards(ax, H, pos, ent, label_size=11, edge_labels=labels)
    _legend(ax, {ent[n].kind for n in H})
    return _save(fig)


def flow_png(r, top=14):
    """Flow of funds left to right: sources in the first column, each hop one column further."""
    import networkx as nx
    plt = _plt()
    m, ent, G = r["metrics"], {e.id: e for e in r["entities"]}, r["G"]
    if G.number_of_nodes() == 0:
        return None
    real = [(u, v, d) for u, v, d in G.edges(data=True) if ent[u].kind not in ("cash", "other") and ent[v].kind not in ("cash", "other")]
    if not real:
        return None
    big = max(d["amount"] for *_, d in real)
    H = nx.DiGraph((u, v, d) for u, v, d in real if d["amount"] >= 0.05 * big)  # main flows only
    level, frontier = {}, [n for n in H if H.in_degree(n) == 0] or [max(H, key=lambda n: m[n]["outflow"])]
    for n in frontier:
        level[n] = 0
    while frontier:
        nxt = []
        for u in frontier:
            for v in H.successors(u):
                if v not in level:
                    level[v] = level[u] + 1
                    nxt.append(v)
        frontier = nxt
    mx = max(level.values(), default=0)
    for n in H:
        level.setdefault(n, mx + 1)
    level = {n: min(lv, 4) for n, lv in level.items()}  # at most 5 columns so cards never collide
    cols = {}
    for n in H:
        cols.setdefault(level[n], []).append(n)
    order = {n: i for lv in sorted(cols) for i, n in enumerate(sorted(cols[lv], key=lambda n: -(m[n]["inflow"] + m[n]["outflow"])))}
    for _ in range(4):  # barycentre ordering reduces crossings
        for lv in sorted(cols)[1:]:
            cols[lv].sort(key=lambda n: sum(order[p] for p in H.predecessors(n)) / max(1, H.in_degree(n)) if H.in_degree(n) else 99)
            for i, n in enumerate(cols[lv]):
                order[n] = i
    ncol = max(cols) + 1
    pos = {}
    for lv, ns in cols.items():
        for i, n in enumerate(ns):
            pos[n] = (lv / max(1, ncol - 1), 1 - (i + 0.5) / max(len(c) for c in cols.values()))
    labels = {(u, v): _short(d["amount"]) for u, v, d in H.edges(data=True)}
    fig, ax = plt.subplots(figsize=(15, 9.4))
    _cards(ax, H, pos, ent, label_size=9.5, edge_labels=labels, label_at=0.5, wrap=13)
    _legend(ax, {ent[n].kind for n in H}, rel=False)
    return _save(fig)


def ego_png(r, eid):
    """One entity in the centre: senders on the left, receivers on the right, relationships below."""
    import networkx as nx
    plt = _plt()
    m, ent = r["metrics"], {e.id: e for e in r["entities"]}
    H = nx.DiGraph()
    H.add_node(eid)
    agg = {}
    for e in r["edges"]:
        if eid in (e["u"], e["v"]) and e["u"] != e["v"]:
            a = agg.setdefault((e["u"], e["v"]), {"amount": 0, "mu": 0, "n": 0, "first": e["date"]})
            a["amount"] += e["amount"]; a["mu"] = max(a["mu"], e["mu"]); a["n"] += 1; a["first"] = min(a["first"], e["date"])
    for (u, v), a in agg.items():
        H.add_edge(u, v, amount=a["amount"], mu=a["mu"])
    rels = [l for l in r.get("links", []) if eid in (l.source_id, l.target_id)]
    for l in rels:
        o = l.target_id if l.source_id == eid else l.source_id
        if o != eid and not H.has_edge(eid, o) and not H.has_edge(o, eid):
            H.add_edge(eid, o)
    ins = sorted([n for n in H if n != eid and H.has_edge(n, eid) and H[n][eid].get("amount")], key=lambda n: -H[n][eid]["amount"])
    outs = sorted([n for n in H if n != eid and n not in ins and H.has_edge(eid, n) and H[eid][n].get("amount")], key=lambda n: -H[eid][n]["amount"])
    others = [n for n in H if n not in ins and n not in outs and n != eid]
    pos = {eid: (0.5, 0.55)}
    for grp, x in ((ins, 0.0), (outs, 1.0)):
        for j, n in enumerate(grp):
            pos[n] = (x, 1 - j / max(1, len(grp) - 1)) if len(grp) > 1 else (x, 0.55)
    per_row = 5
    for j, n in enumerate(others):  # relationships spread over the full width, two rows if many
        row, col = divmod(j, per_row)
        k = min(per_row, len(others) - row * per_row)
        pos[n] = ((col + 0.5) / k if k > 1 else 0.5, -0.12 - 0.2 * row)
    labels = {(u, v): f"{_short(a['amount'])} · {a['n']}× · {a['first']:%d/%m/%Y}" for (u, v), a in agg.items()}
    for l in rels:
        o = l.target_id if l.source_id == eid else l.source_id
        k = (eid, o) if H.has_edge(eid, o) else (o, eid)
        labels.setdefault(k, _LT(l.get_kind_display()) if not l.label else _REL_LT(l.label))
    fig, ax = plt.subplots(figsize=(15, 9.4))
    _cards(ax, H, pos, ent, label_size=11, centre=eid, edge_labels=labels)
    _legend(ax, {ent[n].kind for n in H})
    return _save(fig)


def graph_png(r, top=40):  # kept for compatibility
    return overview_png(r)


REFERENCES = [
    ("Brandes2001", "Brandes, U. (2001). A faster algorithm for betweenness centrality. Journal of Mathematical Sociology, 25(2), 163–177."),
    ("Zadeh1965", "Zadeh, L. A. (1965). Fuzzy sets. Information and Control, 8(3), 338–353."),
    ("Chen2000", "Chen, C.-T. (2000). Extensions of the TOPSIS for group decision-making under fuzzy environment. Fuzzy Sets and Systems, 114(1), 1–9."),
    ("Hwang1981", "Hwang, C.-L., & Yoon, K. (1981). Multiple Attribute Decision Making: Methods and Applications. Springer."),
    ("Holme2012", "Holme, P., & Saramäki, J. (2012). Temporal networks. Physics Reports, 519(3), 97–125."),
    ("Johnson1975", "Johnson, D. B. (1975). Finding all the elementary circuits of a directed graph. SIAM Journal on Computing, 4(1), 77–84."),
    ("Blondel2008", "Blondel, V. D., Guillaume, J.-L., Lambiotte, R., & Lefebvre, E. (2008). Fast unfolding of communities in large networks. Journal of Statistical Mechanics, P10008."),
    ("Page1999", "Page, L., Brin, S., Motwani, R., & Winograd, T. (1999). The PageRank citation ranking: Bringing order to the web. Stanford InfoLab."),
    ("Lima2022", "Lima, R. S., Serrano, A. L. M., Imoniana, J. O., & Cupertino, C. M. (2022). Identifying financial patterns of money laundering with social network analysis: a Brazilian case study. Journal of Money Laundering Control, 25(1), 118–134. https://doi.org/10.1108/JMLC-12-2020-0139"),
    ("FATF", "Financial Action Task Force (2012, as updated). International Standards on Combating Money Laundering and the Financing of Terrorism & Proliferation — The FATF Recommendations. Paris: FATF."),
    ("AMLA", "Anti-Money Laundering, Anti-Terrorism Financing and Proceeds of Unlawful Activities Act 2001 (Act 613), Malaysia, as amended."),
    ("PC", "Penal Code (Act 574), Malaysia, as amended (incl. ss. 424A–424D)."),
    ("EA", "Evidence Act 1950 (Act 56), Malaysia — s. 90A."),
    ("TPPU", "Undang-Undang Republik Indonesia Nomor 8 Tahun 2010 tentang Pencegahan dan Pemberantasan Tindak Pidana Pencucian Uang."),
    ("KUHP", "Undang-Undang Republik Indonesia Nomor 1 Tahun 2023 tentang Kitab Undang-Undang Hukum Pidana."),
]
REF_NO = {k: i for i, (k, _) in enumerate(REFERENCES, 1)}


def cite(*keys):
    return "[" + ", ".join(str(REF_NO[k]) for k in keys) + "]"


def build(case, user=None, lang="en", jurisdiction="MY"):
    import copy
    import hashlib
    import json
    from collections import Counter as C

    from . import decision as DS
    from . import legal as LG
    from .models import Mention

    t = lambda x: T(x, lang)
    r = copy.copy(A.full_analysis(case))
    r["findings"] = [dict(f) for f in r["findings"]]  # never mutate the cached analysis
    edges = {e["id"]: e for e in r["edges"]}
    docs = list(case.documents.select_related("holder", "uploaded_by").order_by("uploaded"))
    exhibit = {d.id: f"P-{i:02d}" for i, d in enumerate(docs, 1)}
    tx_doc = dict(Transaction.objects.filter(document__case=case).values_list("id", "document_id"))
    names = {e.id: e.name for e in r["entities"]}
    for f in r["findings"]:
        a, i, fe = GUIDE.get(f["code"], ("", "", ""))
        ex = sorted({exhibit[tx_doc[tid]] for eid in f["edges"] if eid in edges for tid in edges[eid]["tx"]
                     if tx_doc.get(tid) in exhibit})
        f.update(analysis=t(a), inference=t(i), further=t(fe), limitation=_limitation(f, edges, lang),
                 pattern_t=t(f["pattern"]), evidence_t=t(f["evidence"]), level_label=t(f["level"]), exhibits=ex,
                 transfers=[edges[eid] for eid in f["edges"] if eid in edges][:12])
    tx = Transaction.objects.filter(document__case=case, document__kind="statement")
    m = r["metrics"]
    key = sorted(r["entities"], key=lambda e: -m[e.id]["fuzzy_betweenness"])[:10]
    mentions = C(x.entity_id for x in Mention.objects.filter(document__case=case, role__in=("recipient", "suspect")))
    rows = DS.indicators(r, mentions)
    ent = {e.id: e for e in r["entities"]}
    risk = [{"e": ent[i], "cc": cc, "tier": DS.tier(cc), "drivers": [dict((k, l) for k, l, _, _ in DS.CRITERIA)[k] for k, v in contrib[:3] if v > 0]}
            for i, cc, contrib in DS.fuzzy_topsis(rows, {k: d for k, _, d, _ in DS.CRITERIA})[:15]]
    laws = LG.assess(r["findings"], jurisdiction)
    fingerprint = hashlib.sha256(json.dumps([[f["code"], f["mu"], f["evidence"]] for f in r["findings"]] +
                                            [d.sha256 for d in docs], sort_keys=True).encode()).hexdigest()
    return {
        "case": case, "res": r, "names": names, "lang": lang, "t": t, "generated": timezone.localtime(), "user": user,
        "documents": docs, "exhibit": exhibit, "levels": C(f["level"] for f in r["findings"]),
        "stats": {"statements": case.documents.filter(kind="statement").count(),
                  "reports": case.documents.filter(kind="report").count(),
                  "edgelists": case.documents.filter(kind="edgelist").count(),
                  "rows": tx.count(), "verified": tx.filter(data_score__gte=0.9).count(),
                  "entities": len(r["entities"]), "flows": len(r["edges"]),
                  "volume": sum(e["amount"] for e in r["edges"]),
                  "corroborated": sum(e["support"] >= 2 for e in r["edges"])},
        "key": [(e, m[e.id]) for e in key], "risk": risk, "laws": laws, "jurisdiction": jurisdiction,
        "fingerprint": fingerprint, "png": None,
        "figures": _set_lt(t, lang) or [(t("FIG_OVERVIEW"), overview_png(r)), (t("FIG_FLOW"), flow_png(r))] +
                   [(t("FIG_EGO").format(name=x["e"].name), ego_png(r, x["e"].id)) for x in risk[:4]],
    }


def summary_text(d):
    s, lv = d["stats"], d["levels"]
    return T("SUMMARY", d["lang"]).format(st=s["statements"], rp=s["reports"], el=s["edgelists"], v=s["verified"], rows=s["rows"],
                                          ent=s["entities"], fl=s["flows"], vol=RM(s["volume"]), co=s["corroborated"],
                                          n=len(d["res"]["findings"]), hi=lv.get("High", 0), me=lv.get("Medium", 0), lo=lv.get("Low", 0))


def sections(d):
    """Language-aware report content shared by the PDF and Word renderers: list of (level, heading, blocks).
    A block is ('p', text) | ('bullets', [text]) | ('table', header, rows, widths) | ('finding', f) | ('figure', caption)
    | ('law', law) | ('sign', lines)."""
    t, c, s = d["t"], d["case"], d["stats"]
    L = d["lang"]
    out = []
    top = d["res"]["findings"][:5]
    out.append((1, t("1. Executive summary"), [
        ("p", summary_text(d)),
        ("p", t("The most significant findings are:")),
        ("bullets", [f"{f['pattern_t']} ({f['level_label']}, μ = {f['mu']}) — {f['evidence_t']}" for f in top]),
        ("p", t("EXEC_NOTE")),
        ("p", t("NO_GUILT")),
    ]))
    out.append((1, t("2. Scope and instructions"), [
        ("p", t("SCOPE").format(case=c.name, ref=c.reference or "—")),
        ("bullets", [t("Trace the movement of funds between the parties named in the documents."),
                     t("Identify transaction patterns associated with money laundering and fraud typologies.") + " " + cite("FATF"),
                     t("Assess the strength of the evidence and the legal elements it may support."),
                     t("Prioritise entities and recommend further evidence to obtain.")]),
    ]))
    ex_rows = [[d["exhibit"][x.id], x.filename, t(x.get_kind_display()), x.holder.name if x.holder else "—",
                t(x.get_status_display()) + (f" ({x.rows_verified}/{x.transactions.count()})" if x.kind == "statement" else ""),
                x.sha256] for x in d["documents"]]
    out.append((1, t("3. Sources of evidence (exhibits)"), [
        ("p", t("EXHIBITS_INTRO")),
        ("table", [t("Exhibit"), t("Document"), t("Type"), t("Holder / complainant"), t("Verification"), "SHA-256"], ex_rows,
         [1.3, 4.2, 2.2, 3.4, 2.6, 3.3]),
    ]))
    out.append((1, t("4. Methodology"), [
        ("p", t("METHOD_1") + " " + cite("Zadeh1965")),
        ("p", t("METHOD_2") + " " + cite("Brandes2001", "Holme2012", "Johnson1975")),
        ("p", t("METHOD_3") + " " + cite("Blondel2008", "Page1999")),
        ("p", t("METHOD_4") + " " + cite("Chen2000", "Hwang1981")),
        ("p", t("METHOD_5") + " " + cite("Lima2022")),
    ]))
    num = lambda key, n: re.sub(r"^\d+\.", f"{n}.", t(key))
    figs = [(f"{t('Figure')} {i}. {cap}", png) for i, (cap, png) in enumerate(d["figures"], 1) if png]
    net, ego = figs[:2], figs[2:]
    if net:
        out.append((1, t("5. Network overview"), [("p", t("FIG_INTRO"))] + [("figure_land", c_, p_) for c_, p_ in net] + [("portrait",)]))
    fblocks = [("p", t("FINDINGS_INTRO"))] + [("finding", f) for f in d["res"]["findings"]]
    out.append((1, num("5. Findings", 6), fblocks))
    risk_rows = [[str(i), x["e"].name, t(x["e"].get_kind_display()), f"{x['cc']:.3f}", t(x["tier"]), ", ".join(t(v) for v in x["drivers"])]
                 for i, x in enumerate(d["risk"], 1)]
    key_rows = [[e.name, t(e.get_kind_display()), RM(x["inflow"]), RM(x["outflow"]),
                 f"{x['passthrough']:.0%}" if x["passthrough"] is not None else "–", f"{x['fuzzy_betweenness']:.3f}"] for e, x in d["key"]]
    out.append((1, num("6. Risk prioritisation", 7), [
        ("p", t("RISK_INTRO") + " " + cite("Chen2000")),
        ("table", ["#", t("Entity"), t("Type"), t("Priority score (CC)"), t("Tier"), t("Main drivers")], risk_rows, [0.7, 5, 2, 2.2, 2, 5.1]),
        ("p", t("Key intermediaries by fuzzy betweenness:")),
        ("table", [t("Entity"), t("Type"), t("Inflow"), t("Outflow"), t("Pass-through"), t("Fuzzy btw.")], key_rows, [5, 2, 3, 3, 2, 2]),
    ] + ([("p", t("FIG_EGO_INTRO"))] + [("figure_land", c_, p_) for c_, p_ in ego] + [("portrait",)] if ego else [])))
    jur = {"MY": "Malaysia", "ID": "Indonesia"}.get(d["jurisdiction"], d["jurisdiction"])
    out.append((1, num("7. Potentially relevant provisions", 8) + f" — {t(jur)}", [("p", t("LEGAL_INTRO") + " " + cite("AMLA", "PC", "TPPU", "KUHP"))] +
                [("law", law) for law in d["laws"]]))
    out.append((1, num("8. Limitations", 9), [("bullets", [t("LIMIT_1"), t("LIMIT_2"), t("LIMIT_3"), t("LIMIT_4")])]))
    out.append((1, num("9. Declaration of the analyst", 10), [("p", t("DECLARATION")),
                                                        ("sign", [t("Name"), t("Designation"), t("Signature"), t("Date")])]))
    out.append((1, t("Appendix A — Certificate under section 90A of the Evidence Act 1950 (template)"), [
        ("p", t("CERT_90A") + " " + cite("EA")), ("sign", [t("Name"), t("Designation"), t("Signature"), t("Date")])]))
    out.append((1, t("References"), [("refs", None)]))
    return out


# ---------------- PDF ----------------
def _fonts():
    import os

    import matplotlib
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "DejaVu" in pdfmetrics.getRegisteredFontNames():
        return
    base = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
    for name, f in (("DejaVu", "DejaVuSans.ttf"), ("DejaVu-Bold", "DejaVuSans-Bold.ttf"),
                    ("DejaVu-Oblique", "DejaVuSans-Oblique.ttf"), ("DejaVu-BoldOblique", "DejaVuSans-BoldOblique.ttf"),
                    ("DejaVuMono", "DejaVuSansMono.ttf"), ("Serif", "DejaVuSerif.ttf"), ("Serif-Bold", "DejaVuSerif-Bold.ttf"),
                    ("Serif-Italic", "DejaVuSerif-Italic.ttf"), ("Serif-BoldItalic", "DejaVuSerif-BoldItalic.ttf")):
        pdfmetrics.registerFont(TTFont(name, os.path.join(base, f)))
    addMapping("DejaVu", 0, 0, "DejaVu")
    addMapping("DejaVu", 1, 0, "DejaVu-Bold")
    addMapping("DejaVu", 0, 1, "DejaVu-Oblique")
    addMapping("DejaVu", 1, 1, "DejaVu-BoldOblique")
    addMapping("Serif", 0, 0, "Serif")
    addMapping("Serif", 1, 0, "Serif-Bold")
    addMapping("Serif", 0, 1, "Serif-Italic")
    addMapping("Serif", 1, 1, "Serif-BoldItalic")


def to_pdf(d):
    from xml.sax.saxutils import escape as X

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, NextPageTemplate, PageBreak, PageTemplate,
                                    Paragraph, Spacer, Table, TableStyle)
    from reportlab.platypus.tableofcontents import TableOfContents

    _fonts()
    t, c = d["t"], d["case"]
    NAVY, TEAL, GREY = colors.HexColor("#0b1324"), colors.HexColor("#0ea5a4"), colors.HexColor("#64748b")
    F = "DejaVu"
    body = ParagraphStyle("body", fontName=F, fontSize=9.6, leading=14, spaceAfter=6, alignment=TA_JUSTIFY)
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=10.5, textColor=GREY, spaceAfter=2)
    cell = ParagraphStyle("cell", parent=body, fontSize=7.6, leading=9.6, spaceAfter=0)
    mono = ParagraphStyle("mono", parent=cell, fontName="DejaVuMono", fontSize=6.4, leading=8)
    h1 = ParagraphStyle("H1", fontName="Serif-Bold", fontSize=15, leading=19, textColor=NAVY, spaceBefore=6, spaceAfter=10)
    h2 = ParagraphStyle("H2", fontName="Serif-Bold", fontSize=11, leading=14, textColor=NAVY, spaceBefore=10, spaceAfter=4)
    bullet = ParagraphStyle("bullet", parent=body, leftIndent=14, bulletIndent=3)
    P = lambda x, st=body: Paragraph(X(str(x)), st)

    class Doc(BaseDocTemplate):
        def afterFlowable(self, fl):
            if isinstance(fl, Paragraph) and fl.style.name in ("H1", "H2"):
                import hashlib as _h
                key = "h" + _h.md5(fl.getPlainText().encode()).hexdigest()[:12]
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(fl.getPlainText(), key, level=0 if fl.style.name == "H1" else 1, closed=True)
                self.notify("TOCEntry", (0 if fl.style.name == "H1" else 1, fl.getPlainText(), self.page, key))

    class Numbered(rl_canvas.Canvas):  # "page x of y"
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._pages)
            for st in self._pages:
                self.__dict__.update(st)
                if self._pageNumber > 1:
                    W, H = self._pagesize
                    self.setFont(F, 7.5)
                    self.setFillColor(GREY)
                    self.drawString(2 * cm, 1.15 * cm, f"FORENSIA · {c.name[:55]} · {t('CONFIDENTIAL')}")
                    self.drawRightString(W - 2 * cm, 1.15 * cm, f"{t('Page')} {self._pageNumber} / {n}")
                    self.setStrokeColor(colors.HexColor("#e2e8f0"))
                    self.line(2 * cm, H - 1.5 * cm, W - 2 * cm, H - 1.5 * cm)
                    self.drawString(2 * cm, H - 1.3 * cm, t("Expert report — financial network analysis"))
                    self.drawRightString(W - 2 * cm, H - 1.3 * cm, c.reference or "")
                super().showPage()
            super().save()

    def cover(cv, doc):
        W, H = A4
        RED = colors.HexColor("#7f1d1d")
        # double frame
        cv.setStrokeColor(NAVY)
        cv.setLineWidth(1.4)
        cv.rect(1.3 * cm, 1.3 * cm, W - 2.6 * cm, H - 2.6 * cm)
        cv.setStrokeColor(TEAL)
        cv.setLineWidth(0.5)
        cv.rect(1.55 * cm, 1.55 * cm, W - 3.1 * cm, H - 3.1 * cm)
        cx = W / 2
        cv.setFillColor(RED)
        cv.setFont("DejaVu-Bold", 8.5)
        cv.drawCentredString(cx, H - 2.6 * cm, "  ".join(t("CONFIDENTIAL")))
        # wordmark
        cv.setFont("DejaVu-Bold", 26)
        w1, w2 = cv.stringWidth("FOREN", "DejaVu-Bold", 26), cv.stringWidth("SIA", "DejaVu-Bold", 26)
        x0 = cx - (w1 + w2) / 2
        cv.setFillColor(NAVY)
        cv.drawString(x0, H - 5.0 * cm, "FOREN")
        cv.setFillColor(TEAL)
        cv.drawString(x0 + w1, H - 5.0 * cm, "SIA")
        cv.setFillColor(GREY)
        cv.setFont(F, 8.5)
        cv.drawCentredString(cx, H - 5.7 * cm, t("Integrated Financial Forensics and Investigative Intelligence System"))
        cv.setStrokeColor(colors.HexColor("#cbd5e1"))
        cv.setLineWidth(0.6)
        cv.line(cx - 5 * cm, H - 6.5 * cm, cx + 5 * cm, H - 6.5 * cm)
        # title
        cv.setFillColor(NAVY)
        cv.setFont("Serif-Bold", 28)
        cv.drawCentredString(cx, H - 9.2 * cm, t("EXPERT REPORT"))
        cv.setFont("Serif-Italic", 13)
        cv.setFillColor(colors.HexColor("#334155"))
        cv.drawCentredString(cx, H - 10.2 * cm, t("Financial network analysis and evidential assessment"))
        cv.setFont("Serif", 11)
        cv.setFillColor(GREY)
        cv.drawCentredString(cx, H - 11.8 * cm, t("In the matter of"))
        cv.setFont("Serif-Bold", 14)
        cv.setFillColor(NAVY)
        for i, line in enumerate(_wrap(c.name, 52)[:2]):
            cv.drawCentredString(cx, H - 12.7 * cm - i * 0.65 * cm, line)
        # particulars box
        rows = [(t("Reference no."), c.reference or "—"), (t("Prepared by"), d["user"] or "—"),
                (t("Date of report"), f"{d['generated']:%d/%m/%Y}"), (t("Exhibits examined"), str(len(d["documents"]))),
                (t("Report fingerprint (SHA-256)"), d["fingerprint"][:24] + "…")]
        bx, bw, rh = cx - 7 * cm, 14 * cm, 0.82 * cm
        by = H - 15.2 * cm
        cv.setFillColor(colors.HexColor("#f8fafc"))
        cv.setStrokeColor(colors.HexColor("#cbd5e1"))
        cv.rect(bx, by - rh * len(rows), bw, rh * len(rows), fill=1, stroke=1)
        for i, (k, v) in enumerate(rows):
            y = by - rh * (i + 1)
            if i:
                cv.line(bx, y + rh, bx + bw, y + rh)
            cv.setFont(F, 8.5)
            cv.setFillColor(GREY)
            cv.drawString(bx + 0.4 * cm, y + 0.28 * cm, k)
            cv.setFont("DejaVu-Bold", 9.5)
            cv.setFillColor(NAVY)
            cv.drawString(bx + 5.6 * cm, y + 0.28 * cm, str(v)[:48])
        # bottom
        cv.setFillColor(RED)
        cv.setFont("DejaVu-Bold", 9)
        cv.drawCentredString(cx, 5.4 * cm, t("PREPARED FOR LEGAL PROCEEDINGS"))
        cv.setFillColor(GREY)
        cv.setFont(F, 7.2)
        for i, line in enumerate(_wrap(t("COVER_NOTE"), 110)):
            cv.drawCentredString(cx, 4.6 * cm - i * 0.36 * cm, line)
        cv.setFillColor(TEAL)
        cv.setFont("Serif-Italic", 9)
        cv.drawCentredString(cx, 2.3 * cm, t("Trace. Connect. Investigate.") + "  ·  Powered by FORENSIA")

    def tbl(header, rows, widths_cm, monocol=None):
        tw = 17.0
        k = tw / sum(widths_cm)
        data = [[Paragraph(f"<b>{X(h)}</b>", cell) for h in header]]
        for r_ in rows:
            data.append([Paragraph(X(str(v)), mono if (monocol is not None and j == monocol) else cell) for j, v in enumerate(r_)])
        tb = Table(data, colWidths=[w * k * cm for w in widths_cm], repeatRows=1)
        tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return tb

    story = [NextPageTemplate("body"), PageBreak()]
    # document control + TOC
    story += [Paragraph(X(t("Document control")), h1),
              tbl([t("Item"), t("Detail")], [[t("Report type"), t("Expert report — financial network analysis")],
                                             [t("Version"), "1.0"], [t("Generated by"), "FORENSIA"],
                                             [t("Language"), {"en": "English", "ms": "Bahasa Melayu", "id": "Bahasa Indonesia"}[d["lang"]]],
                                             [t("Report fingerprint (SHA-256)"), d["fingerprint"]]], [4, 13]),
              Spacer(1, 14), Paragraph(X(t("Table of contents")), ParagraphStyle("tocH", parent=h1))]
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle("T1", fontName="DejaVu-Bold", fontSize=10, leading=15, leftIndent=0),
                       ParagraphStyle("T2", fontName=F, fontSize=9, leading=13, leftIndent=14, textColor=GREY)]
    story += [toc, PageBreak()]
    level_col = {"High": "#991b1b", "Medium": "#92400e", "Low": "#075985"}
    for lvl, head, blocks in sections(d):
        story.append(Paragraph(X(head), h1 if lvl == 1 else h2))
        for b in blocks:
            kind = b[0]
            if kind == "p":
                story.append(P(b[1]))
            elif kind == "bullets":
                story += [Paragraph(X(x), bullet, bulletText="•") for x in b[1]]
            elif kind == "table":
                story += [tbl(b[1], b[2], b[3], monocol=5 if b[1][-1] == "SHA-256" else None), Spacer(1, 8)]
            elif kind == "figure_land":
                from reportlab.lib.utils import ImageReader
                LW, LH = landscape(A4)
                mw, mh = LW - 3.8 * cm, LH - 6.0 * cm
                pic = None
                if getattr(b[2], "svg", None):
                    try:
                        from svglib.svglib import svg2rlg
                        dr = svg2rlg(io.BytesIO(b[2].svg))
                        sc = min(mw / dr.width, mh / dr.height)
                        dr.scale(sc, sc)
                        dr.width, dr.height = dr.width * sc, dr.height * sc
                        dr.hAlign = "CENTER"
                        pic = dr
                    except Exception:
                        pic = None
                if pic is None:
                    iw, ih = ImageReader(io.BytesIO(b[2])).getSize()
                    sc = min(mw / iw, mh / ih)
                    pic = Image(io.BytesIO(b[2]), width=iw * sc, height=ih * sc)
                story += [NextPageTemplate("land"), PageBreak(), Paragraph(X(b[1]), h2), pic,
                          Paragraph(X(t("FIG_LEGEND")), small)]
            elif kind == "portrait":
                story += [NextPageTemplate("body"), PageBreak()]
            elif kind == "finding":
                f = b[1]
                n = d["res"]["findings"].index(f) + 1
                blk = [Paragraph(f'6.{n} {X(f["pattern_t"])} — <font color="{level_col[f["level"]]}">{X(f["level_label"])}</font> (μ = {f["mu"]})', h2)]
                for label, text in (("Fact", f["evidence_t"]), ("Analysis", f["analysis"]), ("Inference", f["inference"]),
                                    ("Limitation", f["limitation"]), ("Further evidence", f["further"])):
                    if text:
                        blk.append(Paragraph(f"<b>{X(t(label))}:</b> {X(text)}", body))
                blk.append(Paragraph(f"<b>{X(t('Exhibits'))}:</b> {X(', '.join(f['exhibits']) or '—')} · <b>{X(t('Entities'))}:</b> {X(f['entity_names'])}", small))
                if f["transfers"]:
                    rows = [[e["date"].strftime("%d/%m/%Y"), d["names"].get(e["u"], ""), d["names"].get(e["v"], ""), RM(e["amount"]), f"{e['mu']}"]
                            for e in f["transfers"]]
                    blk.append(tbl([t("Date"), t("From"), t("To"), t("Amount"), "μ"], rows, [2.2, 5, 5, 3, 1.2]))
                story += [KeepTogether(blk[:3]), *blk[3:], Spacer(1, 6)]
            elif kind == "law":
                law = b[1]
                story.append(Paragraph(f"<b>{X(t(law['title']))}</b> — {X(t(law['law']))}, {X(t(law['section']))}", h2))
                story.append(P(t(law["summary"])))
                st = {"supported": t("Indicated by the records"), "partial": t("Partly indicated (μ < 0.85)"), "to_obtain": t("Not yet established")}
                rows = [[t(el["label"]), st[el["status"]], "; ".join(f"{t(f['pattern'])} (μ {f['mu']})" for f in el["findings"][:3]) or "—"]
                        for el in law["elements"]]
                story += [tbl([t("Element"), t("Status"), t("Indicated by")], rows, [6, 2.6, 8.4]), Spacer(1, 6)]
            elif kind == "sign":
                rows = [[x, " " * 60] for x in b[1]]
                tb = Table([[Paragraph(X(a), body), ""] for a, _ in rows], colWidths=[4 * cm, 13 * cm], rowHeights=[0.95 * cm] * len(rows))
                tb.setStyle(TableStyle([("LINEBELOW", (1, 0), (1, -1), 0.6, colors.HexColor("#94a3b8")), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
                story += [Spacer(1, 6), tb, Spacer(1, 10)]
            elif kind == "refs":
                story += [Paragraph(f"[{i}] {X(txt)}", ParagraphStyle("ref", parent=body, fontSize=8.6, leading=11.5, leftIndent=18, firstLineIndent=-18))
                          for i, (_, txt) in enumerate(REFERENCES, 1)]
    buf = io.BytesIO()
    doc = Doc(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm,
              title=f"FORENSIA — {c.name}", author=str(d["user"] or "FORENSIA"))
    fr = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    LW, LH = landscape(A4)
    frl = Frame(1.8 * cm, 1.6 * cm, LW - 3.6 * cm, LH - 3.4 * cm, id="fl")
    doc.addPageTemplates([PageTemplate("cover", frames=[fr], onPage=cover), PageTemplate("body", frames=[fr]),
                          PageTemplate("land", frames=[frl], pagesize=landscape(A4))])
    doc.multiBuild([Spacer(1, 1)] + story, canvasmaker=Numbered)
    return buf.getvalue()


def _wrap(text, n):
    import textwrap
    return textwrap.wrap(text, n)


# ---------------- Word ----------------
def to_docx(d):
    from docx import Document as Docx
    from docx.enum.section import WD_SECTION
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    t, c = d["t"], d["case"]
    NAVY, TEAL, GREY = RGBColor(0x0B, 0x13, 0x24), RGBColor(0x0E, 0xA5, 0xA4), RGBColor(0x64, 0x74, 0x8B)
    doc = Docx()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)
    st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    st.paragraph_format.space_after = Pt(6)
    for name, size in (("Heading 1", 15), ("Heading 2", 11.5)):
        doc.styles[name].font.color.rgb = NAVY
        doc.styles[name].font.size = Pt(size)
        doc.styles[name].font.name = "Cambria"
        doc.styles[name].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for sec in doc.sections:
        sec.left_margin = sec.right_margin = Cm(2.2)
        sec.different_first_page_header_footer = True

    def field(par, instr):
        r = par.add_run()
        for tag, txt in (("begin", None), (None, instr), ("separate", None), (None, None), ("end", None)):
            if tag:
                el = OxmlElement("w:fldChar")
                el.set(qn("w:fldCharType"), tag)
                r._r.append(el)
            elif txt:
                it = OxmlElement("w:instrText")
                it.set(qn("xml:space"), "preserve")
                it.text = txt
                r._r.append(it)

    # cover (centred, formal)
    def centred(text, size=11, bold=False, italic=False, colour=None, before=0, font=None):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(before)
        r = p.add_run(text)
        r.font.size, r.bold, r.italic = Pt(size), bold, italic
        if colour:
            r.font.color.rgb = colour
        if font:
            r.font.name = font
        return p
    centred("  ".join(t("CONFIDENTIAL")), 8.5, True, colour=RGBColor(0x7F, 0x1D, 0x1D))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(40)
    for txt, col in (("FOREN", NAVY), ("SIA", TEAL)):
        r = p.add_run(txt)
        r.font.size, r.bold, r.font.color.rgb = Pt(30), True, col
    centred(t("Integrated Financial Forensics and Investigative Intelligence System"), 9, colour=GREY)
    centred(t("EXPERT REPORT"), 28, True, colour=NAVY, before=60, font="Cambria")
    centred(t("Financial network analysis and evidential assessment"), 13, italic=True, font="Cambria")
    centred(t("In the matter of"), 11, colour=GREY, before=30, font="Cambria")
    centred(c.name, 14, True, colour=NAVY, font="Cambria")
    tb = doc.add_table(rows=0, cols=2)
    tb.style = "Table Grid"
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    for k, v in ((t("Reference no."), c.reference or "—"), (t("Prepared by"), d["user"] or "—"),
                 (t("Date of report"), f"{d['generated']:%d/%m/%Y}"), (t("Exhibits examined"), str(len(d["documents"]))),
                 (t("Report fingerprint (SHA-256)"), d["fingerprint"])):
        row = tb.add_row().cells
        row[0].text, row[1].text = k, v
        row[0].paragraphs[0].runs[0].font.color.rgb = GREY
        row[0].paragraphs[0].runs[0].font.size = Pt(9)
        row[1].paragraphs[0].runs[0].bold = True
        row[1].paragraphs[0].runs[0].font.size = Pt(9)
        row[0].paragraphs[0].alignment = row[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT
    centred(t("PREPARED FOR LEGAL PROCEEDINGS"), 9, True, colour=RGBColor(0x7F, 0x1D, 0x1D), before=40)
    centred(t("COVER_NOTE"), 7.5, colour=GREY)
    centred(t("Trace. Connect. Investigate.") + "  ·  Powered by FORENSIA", 9, italic=True, colour=TEAL, before=10)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    # control + TOC
    doc.add_heading(t("Document control"), 1)
    tb = doc.add_table(rows=0, cols=2)
    tb.style = "Light Grid Accent 1"
    for k, v in ((t("Report type"), t("Expert report — financial network analysis")), (t("Version"), "1.0"),
                 (t("Generated by"), "FORENSIA"),
                 (t("Language"), {"en": "English", "ms": "Bahasa Melayu", "id": "Bahasa Indonesia"}[d["lang"]]),
                 (t("Report fingerprint (SHA-256)"), d["fingerprint"])):
        row = tb.add_row().cells
        row[0].text, row[1].text = k, v
    doc.add_heading(t("Table of contents"), 1)
    field(doc.add_paragraph(), 'TOC \\o "1-2" \\h \\z \\u')
    p = doc.add_paragraph(t("(Right-click the table of contents and choose “Update field” if page numbers are not shown.)"))
    p.runs[0].font.size, p.runs[0].font.color.rgb = Pt(8), GREY
    upd = OxmlElement("w:updateFields")
    upd.set(qn("w:val"), "true")
    doc.settings.element.append(upd)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    # footer with page numbers
    ft = doc.sections[0].footer.paragraphs[0]
    ft.text = f"FORENSIA · {c.name[:55]} · {t('CONFIDENTIAL')} · {t('Page')} "
    field(ft, "PAGE")
    ft.runs[0].font.size = Pt(8)

    def table(header, rows, mono_last=False):
        tb = doc.add_table(rows=1, cols=len(header))
        tb.style = "Light Grid Accent 1"
        tb.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(header):
            tb.rows[0].cells[i].text = h
        for r_ in rows:
            cells = tb.add_row().cells
            for i, v in enumerate(r_):
                cells[i].text = str(v)
                for run in cells[i].paragraphs[0].runs:
                    run.font.size = Pt(7.5 if (mono_last and i == len(r_) - 1) else 8.5)
        doc.add_paragraph()

    for lvl, head, blocks in sections(d):
        doc.add_heading(head, lvl)
        for b in blocks:
            kind = b[0]
            if kind == "p":
                doc.add_paragraph(b[1])
            elif kind == "bullets":
                for x in b[1]:
                    doc.add_paragraph(x, style="List Bullet")
            elif kind == "table":
                table(b[1], b[2], mono_last=b[1][-1] == "SHA-256")
            elif kind == "figure_land":
                from docx.enum.section import WD_ORIENT
                sec = doc.add_section(WD_SECTION.NEW_PAGE)
                sec.orientation = WD_ORIENT.LANDSCAPE
                sec.page_width, sec.page_height = Cm(29.7), Cm(21.0)
                sec.left_margin = sec.right_margin = Cm(1.8)
                sec.top_margin = sec.bottom_margin = Cm(1.5)
                doc.add_heading(b[1], 2)
                from PIL import Image as _PI
                iw, ih = _PI.open(io.BytesIO(b[2])).size
                doc.add_picture(io.BytesIO(b[2]), width=Cm(min(26.0, 14.5 * iw / ih)))
                cap = doc.add_paragraph(t("FIG_LEGEND"))
                cap.runs[0].font.size, cap.runs[0].font.color.rgb = Pt(8), GREY
            elif kind == "portrait":
                from docx.enum.section import WD_ORIENT
                sec = doc.add_section(WD_SECTION.NEW_PAGE)
                sec.orientation = WD_ORIENT.PORTRAIT
                sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
                sec.left_margin = sec.right_margin = Cm(2.2)
                sec.top_margin = sec.bottom_margin = Cm(2.5)
            elif kind == "finding":
                f = b[1]
                n = d["res"]["findings"].index(f) + 1
                doc.add_heading(f"6.{n} {f['pattern_t']} — {f['level_label']} (μ = {f['mu']})", 2)
                for label, text in (("Fact", f["evidence_t"]), ("Analysis", f["analysis"]), ("Inference", f["inference"]),
                                    ("Limitation", f["limitation"]), ("Further evidence", f["further"])):
                    if text:
                        p = doc.add_paragraph()
                        p.add_run(f"{t(label)}: ").bold = True
                        p.add_run(text)
                p = doc.add_paragraph()
                p.add_run(f"{t('Exhibits')}: ").bold = True
                p.add_run(", ".join(f["exhibits"]) or "—")
                p.add_run(f"   {t('Entities')}: ").bold = True
                p.add_run(f["entity_names"])
                if f["transfers"]:
                    table([t("Date"), t("From"), t("To"), t("Amount"), "μ"],
                          [[e["date"].strftime("%d/%m/%Y"), d["names"].get(e["u"], ""), d["names"].get(e["v"], ""), RM(e["amount"]), e["mu"]]
                           for e in f["transfers"]])
            elif kind == "law":
                law = b[1]
                doc.add_heading(f"{t(law['title'])} — {t(law['law'])}, {t(law['section'])}", 2)
                doc.add_paragraph(t(law["summary"]))
                st_ = {"supported": t("Indicated by the records"), "partial": t("Partly indicated (μ < 0.85)"), "to_obtain": t("Not yet established")}
                table([t("Element"), t("Status"), t("Indicated by")],
                      [[t(el["label"]), st_[el["status"]], "; ".join(f"{t(f['pattern'])} (μ {f['mu']})" for f in el["findings"][:3]) or "—"]
                       for el in law["elements"]])
            elif kind == "sign":
                for x in b[1]:
                    doc.add_paragraph(f"{x}: " + "_" * 55)
            elif kind == "refs":
                for i, (_, txt) in enumerate(REFERENCES, 1):
                    p = doc.add_paragraph(f"[{i}] {txt}")
                    p.paragraph_format.left_indent = Cm(0.8)
                    p.paragraph_format.first_line_indent = Cm(-0.8)
                    p.runs[0].font.size = Pt(9)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
