"""Document ingestion (bank statements, transfer lists, police reports) and case-level entity resolution."""
import hashlib
import io
import re

from django.db import transaction
from django.db.models import Q

from .models import Document, Entity, Link, Mention, Transaction
from .parsers import entities as E
from .geo import locate_entities
from .parsers.relations import canonical_phone, is_cdr, is_relations, read_cdr, read_relations
from .parsers.report import extract, is_edge_list, looks_like_report, raw_table, read_edge_list, read_text
from .parsers.statement import ParseError, read_pdf, read_table

REPORT_DATA_SCORE = 0.6    # a complainant's claim, not yet verified
EDGELIST_DATA_SCORE = 0.8  # secondary data without balance verification
DESC_IDENTITY_FACTOR = 0.8  # counterparty known only from a description (no own statement)


def _digits(s):
    return re.sub(r"\D", "", s or "")


NAMED_KINDS = ("company", "person", "other")


def _candidates(case):
    """In-memory candidate list cached on the case object for the duration of one ingest/resolve."""
    if getattr(case, "_cands", None) is None:
        case._cands = [(e.id, e.norm_name, [E.normalise(a) for a in e.aliases])
                       for e in case.entities.filter(kind__in=NAMED_KINDS)]
        case._memo = {}
    return case._cands


def _forget(case):
    case._cands = None
    case._memo = {}
    case._acct = None


def entity_for(case, name, holder=False, account_no="", kind=None):
    """Find (fuzzy) or create the entity for a name. Returns (entity, similarity)."""
    norm = E.normalise(name)
    cands = _candidates(case)
    memo_key = (norm, holder)
    if not holder and memo_key in case._memo:
        eid, s = case._memo[memo_key]
        e = Entity.objects.filter(id=eid).first()
        if e:
            return e, s
    eid, s = E.best_match(norm, cands, threshold=0.9 if holder else 0.85)
    if eid:
        e = Entity.objects.get(id=eid)
        changed = False
        if holder and not e.has_statement:
            e.has_statement, e.account_no, changed = True, account_no or e.account_no, True
            if name.upper() != e.name.upper() and name not in e.aliases:
                e.aliases = e.aliases + [e.name]
                e.name, e.norm_name = name.upper(), norm
        if s < 0.92 and not e.needs_review:
            e.needs_review, changed = True, True
        if changed:
            e.save()
            if holder:
                _forget(case)
        case._memo[memo_key] = (e.id, s)
        return e, s
    e = Entity.objects.create(case=case, name=name.upper()[:200], norm_name=norm, kind=kind or E.guess_kind(norm),
                              has_statement=holder, account_no=account_no)
    cands.append((e.id, norm, []))
    case._memo[memo_key] = (e.id, 1.0)
    return e, 1.0


def entity_by_account(case, account):
    d = _digits(account)
    if len(d) < 8:
        return None
    idx = getattr(case, "_acct", None)
    if idx is None:
        idx = case._acct = {}
        for e in case.entities.exclude(kind="cash"):
            for a in [e.account_no] + list(e.identifiers.get("account", [])):
                if _digits(a):
                    idx.setdefault(_digits(a), e.id)
    eid = idx.get(d)
    return Entity.objects.filter(id=eid).first() if eid else None


def remember_account(case, entity, account):
    if getattr(case, "_acct", None) is not None and _digits(account):
        case._acct.setdefault(_digits(account), entity.id)


def _pseudo_entity(case, key, name, kind):
    e, _ = Entity.objects.get_or_create(case=case, kind=kind, name=name[:200], defaults={"norm_name": E.normalise(key)})
    return e


def _new_document(case, f, data, user, kind, **kw):
    sha = hashlib.sha256(data).hexdigest()
    if case.documents.filter(sha256=sha).exists():
        raise ParseError("This exact file has already been uploaded to this case.")
    doc = Document(case=case, kind=kind, filename=f.name[:255], sha256=sha, uploaded_by=user, **kw)
    f.seek(0)
    doc.file.save(f"{sha[:16]}_{f.name[-60:]}", f, save=False)
    return doc


def ingest(case, f, user, kind="auto", holder_name=""):
    _forget(case)
    with transaction.atomic():
        doc = _ingest(case, f, user, kind, holder_name)
    locate_entities(case)
    case.touch()
    from .analysis import analysis_or_none
    if doc.transactions.count() >= 2000:  # pre-compute so the next page opens instantly
        analysis_or_none(case)
    return doc


def _ingest(case, f, user, kind="auto", holder_name=""):
    data = f.read()
    name = f.name.lower()
    if kind == "auto":
        if name.endswith((".docx", ".txt")):
            kind = "report"
        elif name.endswith((".csv", ".xlsx", ".xlsm")):
            head = raw_table(io.BytesIO(data), name)[:20]
            if any(is_relations(r) for r in head):
                kind = "relations"
            elif any(is_cdr(r) for r in head):
                kind = "cdr"
            elif any(is_edge_list(r) for r in head):
                kind = "edgelist"
            else:
                kind = "statement"
        elif name.endswith(".pdf"):
            try:
                read_pdf(io.BytesIO(data))
                kind = "statement"
            except ParseError:
                kind = "report" if looks_like_report(read_text(io.BytesIO(data), name)) else "statement"
        else:
            raise ParseError("Unsupported format (PDF, CSV, XLSX, DOCX, TXT).")
    if kind == "statement":
        doc = _ingest_statement(case, f, data, user, holder_name)
        sync_identifier_links(case)
        return doc
    if kind == "edgelist":
        return _ingest_edgelist(case, f, data, user)
    if kind == "report":
        doc = _ingest_report(case, f, data, user)
    elif kind == "relations":
        doc = _ingest_relations(case, f, data, user)
    elif kind == "cdr":
        doc = _ingest_cdr(case, f, data, user)
    else:
        raise ParseError("Unknown document type.")
    sync_identifier_links(case)
    return doc


def _ingest_statement(case, f, data, user, holder_name):
    buf = io.BytesIO(data)
    res = read_pdf(buf) if f.name.lower().endswith(".pdf") else read_table(raw_table(buf, f.name.lower()))
    name = (holder_name or res.get("name") or "").strip() or f"HOLDER {res.get('account_no') or f.name}"
    holder, _ = entity_for(case, name, holder=True, account_no=res.get("account_no", ""))
    if res.get("account_no") and holder.add_identifier("account", _digits(res["account_no"])):
        holder.save()
        remember_account(case, holder, res["account_no"])
    rows = res["rows"]
    doc = _new_document(case, f, data, user, "statement", bank=res["bank"], holder=holder,
                        account_no=res.get("account_no", ""), date_from=res["date_from"], date_to=res["date_to"],
                        opening_balance=res["opening_balance"], closing_balance=res["closing_balance"], log=res["log"])
    doc.rows_verified = sum(r["data_score"] >= 0.9 for r in rows)
    doc.rows_failed = sum(r["data_score"] < 0.5 for r in rows)
    doc.status = "ok" if doc.rows_verified == len(rows) else ("failed" if doc.rows_failed > len(rows) * 0.2 else "partial")
    doc.save()
    objs = []
    for r in rows:
        ch = E.detect_channel(r["description"])
        objs.append(Transaction(document=doc, seq=r["seq"], date=r["date"], description=r["description"],
                                debit=r["debit"], credit=r["credit"], balance=r["balance"], channel=ch,
                                raw_counterparty=E.extract_counterparty(r["description"], ch)[:200], page=r["page"],
                                data_score=r["data_score"], note=r["note"][:200]))
    Transaction.objects.bulk_create(objs)
    resolve_case(case)
    return doc


def _kind_from_type(t):
    t = (t or "").lower()
    if "cash" in t or "tunai" in t:
        return "cash"
    if "person" in t or "individu" in t:
        return "person"
    if "company" in t or "syarikat" in t or "organi" in t:
        return "company"
    return None


def _ingest_edgelist(case, f, data, user):
    rows, log = read_edge_list(raw_table(io.BytesIO(data), f.name.lower()))
    doc = _new_document(case, f, data, user, "edgelist", status="na", log=log,
                        date_from=min(r["date"] for r in rows), date_to=max(r["date"] for r in rows))
    doc.save()
    objs, cash_cache = [], {}
    for i, r in enumerate(rows, 1):
        ents = []
        for side in ("src", "dst"):
            kind = _kind_from_type(r[f"{side}_type"])
            if kind == "cash" or re.search(r"\bcash\b|\btunai\b", r[side], re.I):
                if r[side] not in cash_cache:
                    cash_cache[r[side]] = _pseudo_entity(case, r[side], r[side].upper(), "cash")
                e, s = cash_cache[r[side]], 1.0
            else:
                e = entity_by_account(case, r[f"{side}_id"]) if r[f"{side}_id"] else None
                s = 1.0
                if e is None:
                    e, s = entity_for(case, r[side], kind=kind)
                if r[f"{side}_id"] and e.add_identifier("account", r[f"{side}_id"]):
                    e.save()
                    remember_account(case, e, r[f"{side}_id"])
            ents.append((e, s))
        (a, sa), (b, sb) = ents
        objs.append(Transaction(document=doc, seq=i, date=r["date"], description=r["desc"] or "transfer",
                                debit=r["amount"], channel="Transfer list", sender=a, receiver=b, counterparty=b,
                                data_score=EDGELIST_DATA_SCORE, identity_score=round(min(sa, sb), 3)))
    Transaction.objects.bulk_create(objs, batch_size=2000)
    return doc


def _ingest_report(case, f, data, user):
    text = read_text(io.BytesIO(data), f.name)
    x = extract(text)
    c = x["complainant"]
    comp, _ = entity_for(case, c["name"], kind="person")
    changed = comp.add_identifier("ic", c["ic"]) | comp.add_identifier("phone", c["phone"])
    if changed:
        comp.save()
    doc = _new_document(case, f, data, user, "report", holder=comp, report_no=x["report_no"], text=text[:200000],
                        status="na", log=x["log"], date_from=x["date"], date_to=x["date"])
    doc.save()
    Mention.objects.create(document=doc, entity=comp, role="complainant", excerpt=f"IC {c['ic']} · tel {c['phone']}"[:300])
    objs = []
    for i, t in enumerate(x["transfers"], 1):
        rec, s = (entity_by_account(case, t["account"]), 1.0) if t["account"] else (None, 0)
        if rec is None and t["name"]:
            rec, s = entity_for(case, t["name"])
        if rec is None:
            rec, s = entity_for(case, f"ACCOUNT {t['bank']} {t['account']}".replace("  ", " ")), 0.7
        changed = rec.add_identifier("account", t["account"])
        for p in t["phones"]:
            changed |= rec.add_identifier("phone", p)
        for ic in t["ics"]:
            changed |= rec.add_identifier("ic", ic)
        if changed:
            rec.save()
        Mention.objects.create(document=doc, entity=rec, role="recipient", excerpt=t["excerpt"])
        objs.append(Transaction(document=doc, seq=i, date=t["date"] or x["date"], description=t["excerpt"],
                                debit=t["amount"], channel="Police report", sender=comp, receiver=rec, counterparty=rec,
                                data_score=REPORT_DATA_SCORE, identity_score=round(s, 3),
                                note=f"{t['bank']} {t['account']}".strip()[:200]))
    Transaction.objects.bulk_create(objs)
    for sp in x["suspects"]:
        e = entity_by_account(case, sp["account"]) if sp.get("account") else None
        for p in ([] if e else sp["phones"]):
            e = next((en for en in case.entities.all() if p in en.identifiers.get("phone", [])), None)
            if e:
                break
        if e is None:
            label = sp["name"] or (f"SUSPECT (TEL {sp['phones'][0]})" if sp["phones"] else "SUSPECT (UNNAMED)")
            e, _ = entity_for(case, label, kind="person")
        changed = e.add_identifier("account", sp.get("account", ""))
        for p in sp["phones"]:
            changed |= e.add_identifier("phone", p)
        for ic in sp["ics"]:
            changed |= e.add_identifier("ic", ic)
        if changed:
            e.save()
        role = "recipient" if sp.get("account") else "suspect"  # payee of an attempted transfer
        Mention.objects.create(document=doc, entity=e, role=role,
                               excerpt=("[attempted transfer] " if sp.get("account") else "") + sp["excerpt"][:270])
    return doc


@transaction.atomic
def resolve_case(case):
    """Re-match counterparties of every statement transaction (run after each upload/merge)."""
    _forget(case)
    pseudo = {}
    qs = Transaction.objects.filter(document__case=case, document__kind="statement").select_related("document__holder")
    changed_txns = []
    for t in qs:
        h = t.document.holder
        if h is None:
            continue
        if t.channel in E.CASH_CHANNELS and not t.raw_counterparty:
            direction = "OUT" if t.debit else "IN"
            key = (h.id, direction)
            if key not in pseudo:
                pseudo[key] = _pseudo_entity(case, f"CASH {direction} {h.name}", f"CASH {direction} — {h.name}", "cash")
            t.counterparty, t.identity_score = pseudo[key], 1.0
        elif t.channel == "Card" and not t.raw_counterparty:
            key = (h.id, "CARD")
            if key not in pseudo:
                pseudo[key] = _pseudo_entity(case, f"CARD {h.name}", f"CARD PAYMENTS — {h.name}", "other")
            t.counterparty, t.identity_score = pseudo[key], 1.0
        elif t.raw_counterparty:
            e, s = entity_for(case, t.raw_counterparty)
            t.counterparty = e
            t.identity_score = round(s * (1.0 if e.has_statement else DESC_IDENTITY_FACTOR), 3)
        else:
            t.counterparty, t.identity_score = None, 0.0
        changed_txns.append(t)
    Transaction.objects.bulk_update(changed_txns, ["counterparty", "identity_score"], batch_size=2000)
    # drop orphan entities (no statement, no transactions, no mentions, no manual aliases)
    (case.entities.filter(has_statement=False, aliases=[], manual=False)
     .exclude(Q(counter_txns__isnull=False) | Q(sent_txns__isnull=False) | Q(received_txns__isnull=False) |
              Q(mentions__isnull=False) | Q(documents__isnull=False) | Q(links_out__isnull=False) |
              Q(links_in__isnull=False)).delete())


@transaction.atomic
def merge_entities(case, target, source_ids):
    for e in case.entities.filter(id__in=source_ids).exclude(id=target.id):
        target.aliases = list(dict.fromkeys(target.aliases + [e.name] + e.aliases))
        target.has_statement |= e.has_statement
        for k, vals in e.identifiers.items():
            for v in vals:
                target.add_identifier(k, v)
        Transaction.objects.filter(counterparty=e).update(counterparty=target)
        Transaction.objects.filter(sender=e).update(sender=target)
        Transaction.objects.filter(receiver=e).update(receiver=target)
        Document.objects.filter(holder=e).update(holder=target)
        Mention.objects.filter(entity=e).update(entity=target)
        Link.objects.filter(source=e).update(source=target)
        Link.objects.filter(target=e).update(target=target)
        if e.note:
            target.note = (target.note + "\n" + e.note).strip()
        e.delete()
    Link.objects.filter(case=case, source=target, target=target).delete()
    target.needs_review = False
    target.save()
    resolve_case(case)
    case.touch()


# ---------------- non-financial data ----------------
def special_entity(case, kind, value):
    """Phone / email / address / vehicle / device / social entities keyed by their canonical value."""
    if kind == "phone":
        d = canonical_phone(value)
        name = f"TEL {d}" if d else value.upper()
    elif kind == "email":
        name = value.strip().lower()
    else:
        name = value.strip().upper()
    e = case.entities.filter(kind=kind, name=name[:200]).first()
    if e is None:
        e = Entity.objects.create(case=case, kind=kind, name=name[:200], norm_name=E.normalise(name))
        if kind == "phone" and canonical_phone(value):
            e.add_identifier("phone", canonical_phone(value))
            e.save()
    return e


def resolve_any(case, value, kind=None):
    if kind in ("phone", "email", "address", "vehicle", "device", "social"):
        return special_entity(case, kind, value), 1.0
    return entity_for(case, value, kind=kind if kind in ("person", "company") else None)


def _ingest_relations(case, f, data, user):
    rows, log = read_relations(raw_table(io.BytesIO(data), f.name.lower()))
    doc = _new_document(case, f, data, user, "relations", status="na", log=log)
    doc.save()
    for r in rows:
        a, sa = resolve_any(case, r["a"], r["a_kind"])
        if r["b_kind"] == "account":  # account numbers are identifiers of their owner
            acct = _digits(r["b"]) or r["b"]
            holder = entity_by_account(case, acct)
            if a.add_identifier("account", acct):
                a.save()
            if holder and holder.id != a.id:
                Link.objects.create(case=case, source=a, target=holder, kind="owner", label="owns account " + r["b"],
                                    mu=r["mu"] * sa, document=doc, note=r["note"])
            continue
        b, sb = resolve_any(case, r["b"], r["b_kind"])
        if a.id == b.id:
            continue
        Link.objects.create(case=case, source=a, target=b, kind=r["kind"], label=r["label"], date=r["date"],
                            mu=round(r["mu"] * min(sa, sb), 3), document=doc, note=r["note"])
    return doc


def _ingest_cdr(case, f, data, user):
    rows, log = read_cdr(raw_table(io.BytesIO(data), f.name.lower()))
    firsts = [r["first"] for r in rows if r["first"]]
    doc = _new_document(case, f, data, user, "cdr", status="na", log=log,
                        date_from=min(firsts).date() if firsts else None, date_to=max(r["last"] for r in rows if r["last"]).date() if firsts else None)
    doc.save()
    for r in rows:
        a, b = special_entity(case, "phone", r["a"]), special_entity(case, "phone", r["b"])
        Link.objects.create(case=case, source=a, target=b, kind=r["kind"], count=r["count"], duration_s=r["duration"],
                            events=r["events"],
                            date=r["first"].date() if r["first"] else None, mu=0.95, document=doc,
                            label=f"{r['count']} {r['kind']}{'s' if r['count'] > 1 else ''}"
                                  + (f", {r['duration'] // 60} min" if r["duration"] else ""),
                            note=(f"{r['first']:%d/%m/%Y %H:%M} – {r['last']:%d/%m/%Y %H:%M}" if r["first"] else ""))
    return doc


@transaction.atomic
def sync_identifier_links(case):
    """Turn phone identifiers held by people/companies into 'uses phone' links to phone entities,
    so call records and police reports connect to the financial network."""
    phones = {}
    for e in case.entities.filter(kind="phone"):
        for p in e.identifiers.get("phone", []) or [canonical_phone(e.name)]:
            if p:
                phones[p] = e
    for e in case.entities.exclude(kind__in=("phone", "cash")):
        for p in e.identifiers.get("phone", []):
            p = canonical_phone(p) or p
            ph = phones.get(p)
            if ph is None:
                ph = phones[p] = special_entity(case, "phone", p)
            if not Link.objects.filter(case=case, source=e, target=ph, kind="uses_phone").exists():
                Link.objects.create(case=case, source=e, target=ph, kind="uses_phone", mu=0.9, auto=True,
                                    label="uses phone", note="from document identifiers")
