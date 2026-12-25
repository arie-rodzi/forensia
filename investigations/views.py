import csv
import io
import json

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import analysis as A
from .ingest import ingest, merge_entities, resolve_case
from .models import AuditLog, Case, Document, Entity, Link, Transaction
from .parsers.entities import normalise
from .parsers.statement import ParseError

COLOURS = {"company": "#475569", "person": "#dc2626", "cash": "#d97706", "phone": "#0891b2", "email": "#0d9488",
           "address": "#16a34a", "vehicle": "#a16207", "device": "#4f46e5", "social": "#db2777", "other": "#7c3aed"}
SHAPES = {"company": "square", "person": "dot", "cash": "diamond", "phone": "triangle", "email": "star",
          "address": "hexagon", "vehicle": "triangleDown", "device": "box", "social": "star", "other": "dot"}
PALETTE = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#65a30d", "#ea580c", "#475569"]
MAX_UPLOAD = 20 * 1024 * 1024
MAX_NODES = 1500


def _case(request, pk):
    case = get_object_or_404(Case, pk=pk)
    if not case.can_access(request.user):
        raise PermissionDenied
    return case


def _analysis(request, case):
    """Analysis result, or a 'still running' page for large cases being analysed in the background."""
    res = A.analysis_or_none(case)
    if res is None:
        from django.shortcuts import render as _r
        return None, _r(request, "investigations/processing.html", {"case": case,
                        "n": Transaction.objects.filter(document__case=case).count()})
    return res, None


def _audit(request, case, action, detail=""):
    if settings.DEMO_READONLY:  # visitors of the public demonstration are not logged
        return
    AuditLog.objects.create(user=request.user, case=case, action=action, detail=detail[:300])


class CaseForm(forms.ModelForm):
    class Meta:
        model = Case
        fields = ["name", "reference", "description", "reporting_threshold", "passthrough_days"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


@login_required
def case_list(request):
    show_all = request.user.is_superuser and request.GET.get("all") == "1"
    qs = (Case.objects.all() if show_all else
          (Case.objects.filter(owner=request.user) | Case.objects.filter(members=request.user)).distinct()).select_related("owner")
    form = CaseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        case = form.save(commit=False)
        case.owner = request.user
        case.save()
        _audit(request, case, "create case")
        return redirect("case", pk=case.pk)
    return render(request, "investigations/case_list.html", {"cases": qs, "form": form, "show_all": show_all,
                                                             "others": Case.objects.exclude(owner=request.user).count() if request.user.is_superuser else 0})


@login_required
def case_detail(request, pk):
    case = _case(request, pk)
    if request.method == "POST" and request.FILES.getlist("file"):
        for f in request.FILES.getlist("file"):
            if f.size > MAX_UPLOAD:
                messages.error(request, f"{f.name}: larger than 20 MB.")
                continue
            try:
                doc = ingest(case, f, request.user, request.POST.get("kind", "auto"), request.POST.get("holder_name", ""))
                _audit(request, case, f"upload {doc.kind}", f.name)
                n = doc.transactions.count()
                if doc.kind == "statement":
                    messages.success(request, f"{f.name}: bank statement, {n} transactions ({doc.rows_verified} balance-verified, {doc.rows_failed} failed).")
                elif doc.kind == "report":
                    messages.success(request, f"{f.name}: police report, {n} transfer(s) and {doc.mentions.count()} named parties extracted.")
                else:
                    messages.success(request, f"{f.name}: transfer list, {n} transfers.")
            except ParseError as e:
                messages.error(request, f"{f.name}: {e}")
            except Exception as e:  # noqa: BLE001 — report a read failure without breaking the page
                messages.error(request, f"{f.name}: unexpected error while reading ({type(e).__name__}).")
        return redirect("case", pk=case.pk)
    if request.method == "POST" and "save_settings" in request.POST:
        form = CaseForm(request.POST, instance=case)
        if form.is_valid():
            form.save()
            case.touch()
            messages.success(request, "Case settings saved.")
        return redirect("case", pk=case.pk)
    res, wait = _analysis(request, case)
    if wait:
        return wait
    tx = Transaction.objects.filter(document__case=case, document__kind="statement")
    stats = {
        "documents": case.documents.count(), "statements": case.documents.filter(kind="statement").count(),
        "reports": case.documents.filter(kind="report").count(), "transactions": tx.count(),
        "entities": len(res["entities"]), "edges": len(res["edges"]),
        "corroborated": sum(e["support"] >= 2 for e in res["edges"]),
        "verified": tx.filter(data_score__gte=0.9).count(), "high": sum(f["level"] == "High" for f in res["findings"]),
        "review": case.entities.filter(needs_review=True).count(),
    }
    return render(request, "investigations/case.html", {"case": case, "res": res, "s": stats,
                                                        "form": CaseForm(instance=case), "documents": case.documents.all()})


@login_required
def document_detail(request, pk, did):
    case = _case(request, pk)
    doc = get_object_or_404(Document, pk=did, case=case)
    if request.method == "POST" and "delete" in request.POST:
        _audit(request, case, "delete document", doc.filename)
        doc.file.delete(save=False)
        doc.delete()
        resolve_case(case)
        case.touch()
        messages.success(request, "Document deleted.")
        return redirect("case", pk=case.pk)
    return render(request, "investigations/document.html", {
        "case": case, "doc": doc, "tx": doc.transactions.select_related("counterparty", "sender", "receiver"),
        "mentions": doc.mentions.select_related("entity"), "links": doc.links.select_related("source", "target")})


@login_required
def entity_list(request, pk):
    case = _case(request, pk)
    if request.method == "POST":
        ids = [int(i) for i in request.POST.getlist("sel")]
        if "merge" in request.POST and len(ids) >= 2:
            target = get_object_or_404(Entity, pk=int(request.POST.get("target") or ids[0]), case=case)
            merge_entities(case, target, ids)
            _audit(request, case, "merge entities", f"{target.name} <- {ids}")
            messages.success(request, f"{len(ids) - 1} entities merged into {target.name}.")
        elif request.POST.get("kind") and ids:
            case.entities.filter(id__in=ids).update(kind=request.POST["kind"])
            messages.success(request, "Entity type updated.")
        elif "confirm" in request.POST and ids:
            case.entities.filter(id__in=ids).update(needs_review=False)
        case.touch()
        return redirect("entities", pk=case.pk)
    res, wait = _analysis(request, case)
    if wait:
        return wait
    rows = sorted(((e, res["metrics"][e.id]) for e in res["entities"]), key=lambda x: -(x[1]["inflow"] + x[1]["outflow"]))
    return render(request, "investigations/entities.html", {"case": case, "rows": rows, "kinds": Entity.KINDS})


@login_required
def graph(request, pk):
    case = _case(request, pk)
    res, wait = _analysis(request, case)
    if wait:
        return wait
    return render(request, "investigations/graph.html", {"case": case, "findings": res["findings"]})


@login_required
def graph_json(request, pk):
    case = _case(request, pk)
    r = A.full_analysis(case)
    flags = {}
    for f in r["findings"]:
        for i in f["entities"]:
            flags.setdefault(i, set()).add(f["pattern"])
    m = r["metrics"]
    biggest = max([m[e.id]["inflow"] + m[e.id]["outflow"] for e in r["entities"]] + [1])
    linked = {l.source_id for l in r["links"]} | {l.target_id for l in r["links"]}
    comm = r["communities"]
    fresh = {e.id: e for e in case.entities.all()}  # notes/positions/locations change without re-analysis
    r = dict(r, entities=[fresh[e.id] for e in r["entities"] if e.id in fresh])
    nodes = [{"id": e.id, "label": e.name[:28], "name": e.name, "kind": e.kind, "kind_label": e.get_kind_display(),
              "has_statement": e.has_statement, "color": COLOURS.get(e.kind, "#7c3aed"), "shape": SHAPES.get(e.kind, "dot"),
              "community": comm.get(e.id, -1), "community_color": PALETTE[comm[e.id] % len(PALETTE)] if e.id in comm else "#cbd5e1",
              "value": 5 + 40 * (m[e.id]["inflow"] + m[e.id]["outflow"]) / biggest, "note": e.note, "manual": e.manual,
              "x": e.pos_x, "y": e.pos_y, "lat": e.lat, "lon": e.lon, "geo_label": e.geo_label, "geo_source": e.geo_source,
              "patterns": sorted(flags.get(e.id, [])), "identifiers": e.identifiers, "aliases": e.aliases,
              **{k: m[e.id][k] for k in ("inflow", "outflow", "fuzzy_betweenness", "betweenness", "pagerank", "passthrough")}}
             for e in r["entities"] if e.id in r["G"] or m[e.id]["inflow"] or m[e.id]["outflow"] or e.id in linked or e.manual]
    total_nodes = len(nodes)
    if total_nodes > MAX_NODES:  # very large cases: keep the most active and every flagged entity
        keep = sorted(nodes, key=lambda n: (not n["patterns"], -(n["inflow"] + n["outflow"])))[:MAX_NODES]
        nodes = keep
    shown = {n["id"] for n in nodes}
    edges = [{"id": e["id"], "from": e["u"], "to": e["v"], "amount": e["amount"], "date": e["date"].isoformat(),
              "mu": e["mu"], "support": e["support"], "channel": e["channel"], "desc": e["desc"],
              "kinds": sorted(e["kinds"]), "doc": e["doc"]} for e in r["edges"] if e["u"] in shown and e["v"] in shown]
    finds = [{k: f[k] for k in ("pattern", "entities", "edges", "evidence", "mu", "level")} for f in r["findings"]]
    rels = [{"id": f"l{l.id}", "lid": l.id, "from": l.source_id, "to": l.target_id, "kind": l.kind, "kind_label": l.get_kind_display(),
             "label": l.label or l.get_kind_display(), "mu": l.mu, "date": l.date.isoformat() if l.date else None,
             "count": l.count, "duration": l.duration_s, "events": l.events[:200], "note": l.note, "manual": l.manual,
             "auto": l.auto, "doc": l.document_id} for l in Link.objects.filter(case=case)
            if l.source_id in shown and l.target_id in shown]
    return JsonResponse({"nodes": nodes, "edges": edges, "rels": rels, "findings": finds, "kinds": Entity.KINDS,
                         "link_kinds": Link.KINDS, "truncated": {"shown": len(nodes), "total": total_nodes},
                         "threshold": float(case.reporting_threshold)})


def _json(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return None


@login_required
@require_POST
def graph_layout(request, pk):
    case = _case(request, pk)
    data = _json(request)
    if not isinstance(data, dict):
        return HttpResponseBadRequest("bad json")
    pos = data.get("positions", {})
    ents = {e.id: e for e in case.entities.filter(id__in=[int(k) for k in pos])}
    for k, v in pos.items():
        e = ents.get(int(k))
        if e:
            e.pos_x, e.pos_y = float(v["x"]), float(v["y"])
    Entity.objects.bulk_update(ents.values(), ["pos_x", "pos_y"])
    if data.get("reset"):
        case.entities.update(pos_x=None, pos_y=None)
    _audit(request, case, "save chart layout", f"{len(ents)} nodes")
    return JsonResponse({"ok": True, "saved": len(ents)})


@login_required
@require_POST
def graph_entity(request, pk, eid=None):
    case = _case(request, pk)
    data = _json(request) or {}
    kinds = dict(Entity.KINDS)
    if eid is None:  # create
        name = (data.get("name") or "").strip()
        if not name:
            return HttpResponseBadRequest("name required")
        e = Entity.objects.create(case=case, name=name.upper()[:200], norm_name=normalise(name), manual=True,
                                  kind=data.get("kind") if data.get("kind") in kinds else "other", note=data.get("note", "")[:2000])
        case.touch()
        _audit(request, case, "add entity (chart)", e.name)
        return JsonResponse({"ok": True, "id": e.id})
    e = get_object_or_404(Entity, pk=eid, case=case)
    if data.get("delete"):
        if not e.manual:
            return HttpResponseBadRequest("only manually added entities can be deleted")
        _audit(request, case, "delete entity (chart)", e.name)
        e.delete()
        case.touch()
        return JsonResponse({"ok": True})
    structural = False
    if "note" in data:
        e.note = str(data["note"])[:2000]
    if data.get("kind") in kinds and data["kind"] != e.kind:
        e.kind, structural = data["kind"], True
    new_name = (data.get("name") or "").strip().upper()[:200]
    if new_name and new_name != e.name:
        if e.name not in e.aliases:
            e.aliases = e.aliases + [e.name]
        e.name, e.norm_name, structural = new_name, normalise(new_name), True
    if "lat" in data:
        if data["lat"] is None:
            e.lat = e.lon = None
            e.geo_source = e.geo_label = ""
        else:
            e.lat, e.lon = float(data["lat"]), float(data["lon"])
            e.geo_source, e.geo_label = "analyst", str(data.get("label", "set by analyst"))[:120]
    e.save()
    if structural:
        case.touch()
    _audit(request, case, "edit entity (chart)", e.name)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def graph_link(request, pk, lid=None):
    case = _case(request, pk)
    data = _json(request) or {}
    if lid is not None:
        link = get_object_or_404(Link, pk=lid, case=case)
        if data.get("delete"):
            if not (link.manual or link.auto):
                return HttpResponseBadRequest("links imported from documents can only be removed with their document")
            _audit(request, case, "delete link (chart)", str(link))
            link.delete()
            case.touch()
            return JsonResponse({"ok": True})
        link.note = str(data.get("note", link.note))[:300]
        if link.manual:
            if data.get("kind") in dict(Link.KINDS):
                link.kind = data["kind"]
            if "label" in data:
                link.label = str(data["label"])[:80]
            if data.get("confidence"):
                link.mu = {"verified": 0.95, "corroborated": 0.8, "unverified": 0.5}.get(data["confidence"], link.mu)
        link.save()
        case.touch()
        _audit(request, case, "edit link (chart)", str(link))
        return JsonResponse({"ok": True})
    try:
        a = case.entities.get(pk=int(data["source"]))
        b = case.entities.get(pk=int(data["target"]))
    except (KeyError, ValueError, Entity.DoesNotExist):
        return HttpResponseBadRequest("source/target required")
    kind = data.get("kind") if data.get("kind") in dict(Link.KINDS) else "other"
    mu = {"verified": 0.95, "corroborated": 0.8, "unverified": 0.5}.get(data.get("confidence"), 0.8)
    link = Link.objects.create(case=case, source=a, target=b, kind=kind, label=str(data.get("label", ""))[:80], mu=mu,
                               note=str(data.get("note", ""))[:300], manual=True)
    case.touch()
    _audit(request, case, "add link (chart)", str(link))
    return JsonResponse({"ok": True, "id": link.id})


@login_required
def findings(request, pk):
    case = _case(request, pk)
    r, wait = _analysis(request, case)
    if wait:
        return wait
    names = {e.id: e.name for e in r["entities"]}
    edges = {e["id"]: dict(e, u_name=names.get(e["u"]), v_name=names.get(e["v"])) for e in r["edges"]}
    for f in r["findings"]:
        f["details"] = [edges[i] for i in f["edges"] if i in edges][:30]
    return render(request, "investigations/findings.html", {"case": case, "findings": r["findings"]})


@login_required
def export(request, pk, fmt):
    case = _case(request, pk)
    r = A.full_analysis(case)
    ent = {e.id: e for e in r["entities"]}
    _audit(request, case, f"export {fmt}")
    if fmt in ("docx", "pdf"):
        from . import report
        from .i18n import lang_of
        data = report.build(case, request.user.get_full_name() or request.user.username, lang_of(request),
                            request.GET.get("j", "MY") if request.GET.get("j") in ("MY", "ID") else "MY")
        if fmt == "docx":
            body, ctype = report.to_docx(data), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            body, ctype = report.to_pdf(data), "application/pdf"
        resp = HttpResponse(body, content_type=ctype)
        resp["Content-Disposition"] = f'attachment; filename="forensia_case{case.pk}_report.{fmt}"'
        return resp
    if fmt == "edges":  # i2 Analyst's Notebook / Gephi / Maltego import format
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Source_ID", "Source_Label", "Source_Type", "Target_ID", "Target_Label", "Target_Type", "Amount",
                    "Currency", "Transaction_Date", "Transaction_ID", "Channel", "Narrative", "Confidence_mu", "Evidence_count"])
        for e in r["edges"]:
            a, b = ent[e["u"]], ent[e["v"]]
            w.writerow([f"E{a.id}", a.name, a.get_kind_display(), f"E{b.id}", b.name, b.get_kind_display(),
                        f"{e['amount']:.2f}", "MYR", e["date"].isoformat(), e["id"], e["channel"], e["desc"], e["mu"], e["support"]])
        resp = HttpResponse(buf.getvalue().encode("utf-8-sig"), content_type="text/csv")
        resp["Content-Disposition"] = f'attachment; filename="forensia_case{case.pk}_edges.csv"'
        return resp
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Findings"
    ws.append(["Pattern", "Level", "Confidence μ", "Entities", "Evidence", "Edges"])
    for f in r["findings"]:
        ws.append([f["pattern"], f["level"], f["mu"], f["entity_names"], f["evidence"], ", ".join(f["edges"])])
    ws2 = wb.create_sheet("Entity metrics")
    ws2.append(["Entity", "Type", "Statement on file", "Inflow (RM)", "Outflow (RM)", "In-degree", "Out-degree",
                "Pass-through", "Fuzzy betweenness", "Betweenness", "PageRank (amount×μ)", "Identifiers"])
    for e in r["entities"]:
        x = r["metrics"][e.id]
        ws2.append([e.name, e.get_kind_display(), "Yes" if e.has_statement else "No", x["inflow"], x["outflow"],
                    x["in_degree"], x["out_degree"], x["passthrough"], x["fuzzy_betweenness"], x["betweenness"],
                    x["pagerank"], "; ".join(f"{k}: {', '.join(v)}" for k, v in e.identifiers.items() if v)])
    ws3 = wb.create_sheet("Transactions")
    ws3.append(["Document", "Type", "Holder / sender", "Bank", "Date", "Description", "Debit", "Credit", "Balance",
                "Channel", "Counterparty / receiver", "Data score", "Identity score", "μ", "Note"])
    for t in Transaction.objects.filter(document__case=case).select_related("document__holder", "counterparty", "sender"):
        d = t.document
        who = (t.sender or d.holder)
        ws3.append([d.filename, d.get_kind_display(), who.name if who else "", d.bank, t.date, t.description,
                    float(t.debit), float(t.credit), float(t.balance) if t.balance is not None else None, t.channel,
                    t.counterparty.name if t.counterparty else "", t.data_score, t.identity_score, t.mu, t.note])
    for w in (ws, ws2, ws3):
        for c in w[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F172A")
        w.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="forensia_case{case.pk}.xlsx"'
    return resp


@login_required
def audit(request, pk):
    case = _case(request, pk)
    return render(request, "investigations/audit.html", {"case": case, "log": AuditLog.objects.filter(case=case)[:300]})


# ======================= FORENSIA modules =======================
@login_required
def risk(request, pk):
    """FORENSIA Risk: fuzzy-TOPSIS investigative priority ranking with adjustable criterion importance."""
    from collections import Counter

    from . import decision as DS
    from .models import Mention
    case = _case(request, pk)
    res, wait = _analysis(request, case)
    if wait:
        return wait
    imp = {k: request.GET.get(k, d) for k, _, d, _ in DS.CRITERIA}
    rows = DS.indicators(res, DS.police_mentions(case))
    ranked = DS.fuzzy_topsis(rows, imp)
    ent = {e.id: e for e in res["entities"]}
    labels = {k: l for k, l, _, _ in DS.CRITERIA}
    table = []
    for i, cc, contrib in ranked[:60]:
        top = [k for k, v in contrib[:3] if v > 0]
        table.append({"e": ent[i], "cc": cc, "tier": DS.tier(cc), "ind": rows[i],
                      "drivers": [labels[k] for k in top], "actions": [DS.ACTIONS[k] for k in top[:2]]})
    return render(request, "investigations/risk.html", {
        "case": case, "table": table, "criteria": DS.CRITERIA, "imp": imp, "levels": DS.IMPORTANCE_LABELS,
        "findings": res["findings"], "n": len(rows)})


@login_required
def audit_module(request, pk):
    """FORENSIA Audit: forensic-accounting reconciliation of every statement + chain-of-custody log."""
    from decimal import Decimal
    from django.db.models import Count, Q, Sum
    case = _case(request, pk)
    recs = []
    for d in case.documents.filter(kind="statement").select_related("holder"):
        agg = d.transactions.aggregate(cr=Sum("credit"), dr=Sum("debit"), n=Count("id"),
                                       cash=Sum("debit", filter=Q(channel="Cash withdrawal")),
                                       fail=Count("id", filter=Q(data_score__lt=0.5)))
        cr, dr = agg["cr"] or Decimal(0), agg["dr"] or Decimal(0)
        computed = (d.opening_balance or Decimal(0)) + cr - dr
        recs.append({"d": d, "cr": cr, "dr": dr, "n": agg["n"], "computed": computed,
                     "diff": (d.closing_balance - computed) if d.closing_balance is not None else None,
                     "cash": agg["cash"] or Decimal(0), "cash_pct": float((agg["cash"] or 0) / cr * 100) if cr else 0,
                     "fails": d.transactions.filter(data_score__lt=0.9).order_by("seq")[:20]})
    return render(request, "investigations/audit_module.html", {
        "case": case, "recs": recs, "log": AuditLog.objects.filter(case=case)[:300]})


@login_required
def evidence(request, pk):
    """FORENSIA Evidence: exhibit register (full SHA-256, integrity re-check) and findings ↔ exhibits map."""
    import hashlib
    case = _case(request, pk)
    docs = list(case.documents.select_related("holder", "uploaded_by").order_by("uploaded"))
    exhibit = {d.id: f"P-{i:02d}" for i, d in enumerate(docs, 1)}
    checks = {}
    if request.method == "POST" and "verify" in request.POST:
        for d in docs:
            try:
                h = hashlib.sha256()
                with d.file.open("rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
                checks[d.id] = h.hexdigest() == d.sha256
            except (FileNotFoundError, ValueError, OSError):
                checks[d.id] = None
        _audit(request, case, "verify evidence integrity", f"{sum(1 for v in checks.values() if v)}/{len(docs)} intact")
    res, wait = _analysis(request, case)
    if wait:
        return wait
    tx_doc = dict(Transaction.objects.filter(document__case=case).values_list("id", "document_id"))
    edge_docs = {e["id"]: sorted({tx_doc.get(t) for t in e["tx"]} - {None}) for e in res["edges"]}
    fmap = []
    for f in res["findings"]:
        ds = sorted({d for eid in f["edges"] for d in edge_docs.get(eid, [])})
        fmap.append({"f": f, "exhibits": [exhibit[d] for d in ds if d in exhibit]})
    if request.GET.get("format") == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Exhibit", "Filename", "Type", "Holder/complainant", "SHA-256", "Uploaded", "Uploaded by"])
        for d in docs:
            w.writerow([exhibit[d.id], d.filename, d.get_kind_display(), d.holder.name if d.holder else "", d.sha256,
                        d.uploaded.isoformat(timespec="seconds"), d.uploaded_by.username])
        resp = HttpResponse(buf.getvalue().encode("utf-8-sig"), content_type="text/csv")
        resp["Content-Disposition"] = f'attachment; filename="forensia_case{case.pk}_exhibits.csv"'
        _audit(request, case, "export exhibit register")
        return resp
    return render(request, "investigations/evidence.html", {"case": case, "docs": [(exhibit[d.id], d, checks.get(d.id, "")) for d in docs],
                                                            "fmap": fmap, "checked": bool(checks)})


@login_required
def legal(request, pk):
    """FORENSIA Legal: possibly relevant offences per jurisdiction and which evidential elements are supported."""
    from . import legal as LG
    case = _case(request, pk)
    res, wait = _analysis(request, case)
    if wait:
        return wait
    j = request.GET.get("j", "MY")
    j = j if j in LG.LAWS else "MY"
    return render(request, "investigations/legal.html", {"case": case, "j": j, "laws": LG.assess(res["findings"], j)})
