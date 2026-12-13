"""Non-financial data readers: relationship lists (Maltego / registry / OSINT style) and call detail records (CDR)."""
import re
from datetime import datetime

from .statement import ParseError, parse_date

REL_COLUMNS = {
    "a": ["entity_1", "entity1", "from", "source", "dari", "person", "nama_1"],
    "a_type": ["entity_1_type", "entity1_type", "from_type", "source_type"],
    "rel": ["relationship", "relation", "hubungan", "relationship_type"],
    "b": ["entity_2", "entity2", "to", "target", "ke", "nama_2"],
    "b_type": ["entity_2_type", "entity2_type", "to_type", "target_type"],
    "conf": ["confidence", "keyakinan", "status"],
    "src": ["source_ref", "source", "sumber", "evidence"],
    "note": ["notes", "note", "catatan", "remarks"],
    "date": ["date", "tarikh"],
}
CDR_COLUMNS = {
    "a": ["caller", "a_number", "a_party", "calling_number", "from_number", "pemanggil", "msisdn_a"],
    "b": ["callee", "b_number", "b_party", "called_number", "to_number", "penerima", "msisdn_b"],
    "when": ["datetime", "date_time", "start_time", "call_time", "date", "tarikh", "masa"],
    "dur": ["duration", "duration_s", "duration_sec", "tempoh", "seconds"],
    "kind": ["type", "call_type", "event", "jenis"],
}
CONFIDENCE = {"verified": 0.95, "disahkan": 0.95, "corroborated": 0.8, "disokong": 0.8, "unverified": 0.5,
              "belum disahkan": 0.5, "high": 0.9, "medium": 0.7, "low": 0.5}
RE_PHONE = re.compile(r"^\+?[\d\s\-()]{8,16}$")


def _h(c):
    return str(c).strip().lower().replace(" ", "_")


def _map(header, spec):
    h = [_h(c) for c in header]
    out = {}
    for k, names in spec.items():
        for n in names:
            if n in h and h.index(n) not in out.values():
                out[k] = h.index(n)
                break
    return out


def is_relations(header):
    m = _map(header, REL_COLUMNS)
    return {"a", "b", "rel"} <= m.keys() and not any(_h(c) in ("amount", "amaun", "jumlah") for c in header)


def is_cdr(header):
    m = _map(header, CDR_COLUMNS)
    return {"a", "b"} <= m.keys() and ("dur" in m or "when" in m) and "rel" not in _map(header, REL_COLUMNS)


def canonical_phone(s):
    d = re.sub(r"\D", "", str(s))
    if d.startswith("60"):
        d = d[1:]  # +60 12... -> 012...
    return d if 9 <= len(d) <= 12 else ""


def rel_kind(text):
    t = text.lower()
    table = [("director", "director"), ("pengarah", "director"), ("sharehold", "shareholder"), ("saham", "shareholder"),
             ("owner", "owner"), ("pemilik", "owner"), ("employee", "employee"), ("pekerja", "employee"),
             ("spouse", "spouse"), ("isteri", "spouse"), ("suami", "spouse"), ("wife", "spouse"), ("husband", "spouse"),
             ("family", "family"), ("keluarga", "family"), ("sibling", "family"), ("anak", "family"),
             ("phone", "uses_phone"), ("telefon", "uses_phone"), ("email", "uses_email"), ("e-mel", "uses_email"),
             ("domain", "uses_email"), ("address", "address"), ("alamat", "address"), ("registered_at", "address"),
             ("lives", "address"), ("resid", "address"), ("tinggal", "address"), ("located", "address"),
             ("call", "call"), ("panggil", "call"), ("sms", "message"), ("message", "message"), ("whatsapp", "message"),
             ("vehicle", "owns_vehicle"), ("kenderaan", "owns_vehicle"), ("device", "uses_device"),
             ("social", "social"), ("facebook", "social"), ("instagram", "social"), ("telegram", "social"),
             ("associate", "associate"), ("rakan", "associate"), ("account", "owner")]
    for k, v in table:
        if k in t:
            return v
    return "other"


def entity_kind(type_text, value):
    t = (type_text or "").lower()
    for k, v in (("person", "person"), ("individu", "person"), ("company", "company"), ("syarikat", "company"),
                 ("organi", "company"), ("phone", "phone"), ("telefon", "phone"), ("email", "email"),
                 ("domain", "email"), ("location", "address"), ("address", "address"), ("alamat", "address"),
                 ("vehicle", "vehicle"), ("device", "device"), ("social", "social"), ("cash", "cash"),
                 ("bank account", "account"), ("account", "account")):
        if k in t:
            return v
    v = str(value)
    if "@" in v:
        return "email"
    if RE_PHONE.match(v) and canonical_phone(v):
        return "phone"
    return None


def read_relations(table):
    hdr_i = next((i for i, r in enumerate(table[:20]) if is_relations(r)), None)
    if hdr_i is None:
        raise ParseError("Relationship columns (Entity_1 / Relationship / Entity_2) not found.")
    m = _map(table[hdr_i], REL_COLUMNS)
    rows, log = [], []
    for n, r in enumerate(table[hdr_i + 1:], hdr_i + 2):
        cell = lambda k: (str(r[m[k]]).strip() if k in m and m[k] < len(r) and r[m[k]] is not None else "")
        a, b, rel = cell("a"), cell("b"), cell("rel")
        if not (a and b):
            if any(str(c).strip() for c in r):
                log.append(f"Row {n} skipped (incomplete).")
            continue
        conf = cell("conf").lower()
        rows.append({"a": a, "a_kind": entity_kind(cell("a_type"), a), "b": b, "b_kind": entity_kind(cell("b_type"), b),
                     "kind": rel_kind(rel), "label": rel.replace("_", " ")[:80], "mu": CONFIDENCE.get(conf, 0.8),
                     "note": " · ".join(x for x in (cell("src"), cell("note")) if x)[:300],
                     "date": parse_date(cell("date")) if cell("date") else None})
    if not rows:
        raise ParseError("No valid relationship rows.")
    return rows, log


def _when(v):
    if hasattr(v, "date"):
        return v
    s = str(v).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    d = parse_date(s.split(" ")[0])
    return datetime(d.year, d.month, d.day) if d else None


def read_cdr(table):
    hdr_i = next((i for i, r in enumerate(table[:20]) if is_cdr(r)), None)
    if hdr_i is None:
        raise ParseError("Call record columns (caller / callee) not found.")
    m = _map(table[hdr_i], CDR_COLUMNS)
    agg, log = {}, []
    for n, r in enumerate(table[hdr_i + 1:], hdr_i + 2):
        cell = lambda k: (r[m[k]] if k in m and m[k] < len(r) else "")
        a, b = canonical_phone(cell("a")), canonical_phone(cell("b"))
        if not (a and b):
            if any(str(c).strip() for c in r):
                log.append(f"Row {n} skipped (invalid numbers).")
            continue
        when = _when(cell("when")) if "when" in m else None
        try:
            dur = int(float(str(cell("dur")) or 0))
        except ValueError:
            dur = 0
        kind = "message" if re.search(r"sms|msg|message|whatsapp", str(cell("kind")), re.I) else "call"
        key = (a, b, kind)
        x = agg.setdefault(key, {"a": a, "b": b, "kind": kind, "count": 0, "duration": 0, "first": when, "last": when,
                                 "events": []})
        x["count"] += 1
        if when and len(x["events"]) < 500:
            x["events"].append(when.isoformat(timespec="minutes"))
        x["duration"] += dur
        if when and (x["first"] is None or when < x["first"]):
            x["first"] = when
        if when and (x["last"] is None or when > x["last"]):
            x["last"] = when
    if not agg:
        raise ParseError("No valid call records.")
    return list(agg.values()), log
