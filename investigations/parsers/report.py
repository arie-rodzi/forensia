"""Police report extractor (text PDF, DOCX, TXT; Malay or English) and transfer-list reader (CSV/XLSX).

Police reports are narrative text. Extraction is rule-based (no AI), so it is transparent and reproducible:
- IC numbers, phone numbers, account numbers, RM amounts and dates: fixed patterns (high precision).
- Recipient names: text following marker phrases ('atas nama', 'a/n', 'milik', 'bernama', 'in the name of'...).
Every claimed transfer becomes an edge complainant -> recipient with a low membership (an unverified claim)
until it is corroborated by a bank statement.
"""
import csv
import io
import re
import zipfile
from decimal import Decimal

from .statement import KNOWN_BANKS, ParseError, parse_amount, parse_date

RE_IC = re.compile(r"\b(\d{6})-?(\d{2})-?(\d{4})\b")
RE_PHONE = re.compile(r"(?<!\d)(?:\+?6)?(01\d)[- ]?(\d{3,4})[- ]?(\d{4})(?!\d)")
RE_RM = re.compile(r"RM\s?([\d,]+(?:\.\d{1,2})?)", re.I)
RE_ACCOUNT = re.compile(r"(?<![\d-])(\d[\d\- ]{8,20}\d)(?![\d-])")
RE_DATE = re.compile(r"\b(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}\s+(?:jan|feb|mac|mar|apr|mei|may|jun|jul|ogo|aug|sep|okt|oct|nov|dis|dec)[a-z]*\s+\d{4})\b", re.I)
NAME_MARKERS = (r"(?:atas\s+nama|a/n|nama\s+pemegang\s+akaun|pemegang\s+akaun|milik|bernama|dikenali\s+sebagai|"
                r"mengaku\s+sebagai|in\s+the\s+name\s+of|account\s+holder|belonging\s+to|named|known\s+as|claimed\s+to\s+be)")
RE_NAME = re.compile(NAME_MARKERS + r"\s*[:\-]?\s*([A-Z][A-Za-z@'.\-/ ]{2,70}?)(?=\s*(?:[,.;()\n]|\bdengan\b|\bdi\b|\bke\b|"
                     r"\byang\b|\bno\b|\bakaun\b|\baccount\b|\bbank\b|\bsebanyak\b|\bpada\b|\bmelalui\b|\buntuk\b|\bdan\b|"
                     r"\bon\b|\bvia\b|\bwith\b|\bat\b|\band\b|\bmenggunakan\b|\busing\b|\bfrom\b|\bdari\b|\btelah\b|\bwho\b|"
                     r"\bcontacted\b|\bmenghubungi\b|\bnombor\b|\bnumber\b|\bbut\b|\btetapi\b|\bnamun\b|\d|$))", re.I)
TRANSFER_WORDS = re.compile(r"pindah|transfer|bayar|paid|pay|masuk(?:kan)?|deposit|hantar|kredit|transaksi|sent|send", re.I)
NOT_PAID = re.compile(r"refus|declin|did\s+not|didn't|never\s+paid|cancel|enggan|tidak\s+(?:membuat|jadi|memindahkan|membayar)|batal|menolak", re.I)
SUSPECT_WORDS = re.compile(r"suspek|suspect|lelaki|wanita|man|woman|individu|panggilan|call|whatsapp|telegram", re.I)
STOP = {"SAYA", "BELIAU", "DIA", "MEREKA", "SUSPEK", "LELAKI", "WANITA", "SEORANG", "INDIVIDU", "A", "THE", "MR", "MS"}


def read_text(f, filename):
    n = filename.lower()
    data = f.read()
    if n.endswith(".pdf"):
        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    elif n.endswith(".docx"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
        xml = re.sub(r"</w:p>", "\n", xml).replace("<w:tab/>", "\t")
        text = re.sub(r"<[^>]+>", "", xml)
        for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'")):
            text = text.replace(a, b)
    else:
        text = data.decode("utf-8-sig", errors="replace")
    if len(text.strip()) < 40:
        raise ParseError("Report text is empty — probably a scanned document (OCR not supported in v1).")
    return text


def looks_like_report(text):
    return bool(re.search(r"laporan\s+polis|\brepot\b|\bpengadu\b|police\s+report|complainant|\bPDRM\b|\bbalai\b", text, re.I))


def _digits(s):
    return re.sub(r"\D", "", s)


def _clean_name(n):
    n = re.sub(r"\s+", " ", n).strip(" .,-:").upper()
    return " ".join(t for t in n.split() if t not in STOP)[:120]


def _field(text, label):
    m = re.search(rf"^\s*(?:{label})\s*[:\-]\s*(.+)$", text, re.I | re.M)
    return m.group(1).strip() if m else ""


def extract(text):
    log = []
    report_no = _field(text, r"(?:no\.?\s*(?:repot|report|laporan|rpt))|(?:report\s*no\.?)")
    date_field = _field(text, r"(?:tarikh|date)(?:\s*(?:laporan|repot|report))?")
    m = RE_DATE.search(date_field) or RE_DATE.search(text)
    report_date = parse_date(m.group(1)) if m else None
    name = _field(text, r"(?:nama(?:\s*pengadu)?|name(?:\s*of\s*complainant)?|complainant)")
    ic = RE_IC.search(_field(text, r"(?:no\.?\s*)?(?:k/?p|kad\s*pengenalan|ic|mykad|nric)") or "")
    ph = RE_PHONE.search(_field(text, r"(?:no\.?\s*)?(?:tel(?:efon)?|h/?p|phone|mobile)") or "")
    complainant = {"name": _clean_name(name) if name else "COMPLAINANT (NOT STATED)",
                   "ic": "".join(ic.groups()) if ic else "", "phone": "".join(ph.groups()) if ph else ""}

    m = re.search(r"(kenyataan|butir(?:-butir)?\s*(?:laporan|kejadian)?|keterangan|statement|details\s*of\s*(?:the\s*)?(?:incident|report))\s*:?", text, re.I)
    body = text[m.end():] if m else text
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n{2,}", body.replace("\r", "")) if s.strip()]

    transfers, suspects = [], []
    own = {complainant["ic"], complainant["phone"]} - {""}
    current_date = report_date
    for s in sentences:
        s1 = re.sub(r"\s+", " ", s)
        dm = RE_DATE.search(s1)
        if dm:
            current_date = parse_date(dm.group(1)) or current_date
        amounts = [Decimal(x.replace(",", "")) for x in RE_RM.findall(s1)]
        accounts = []
        for x in RE_ACCOUNT.findall(s1):
            d = _digits(x)
            if 9 <= len(d) <= 16 and not RE_IC.fullmatch(x.strip()) and not RE_PHONE.fullmatch(x.strip()) and d not in own:
                accounts.append(d)
        names = [n for n in (_clean_name(x) for x in RE_NAME.findall(s1)) if len(n) >= 3]
        bank = next((b for b in KNOWN_BANKS if re.search(rf"\b{re.escape(b)}\b", s1, re.I)), "")
        if not bank:
            mb = re.search(r"\bBANK\s+[A-Z][A-Za-z]+", s1)
            bank = mb.group(0).upper() if mb else ""
        phones = [p for p in ("".join(t) for t in RE_PHONE.findall(s1)) if p not in own]
        ics = [i for i in ("".join(t) for t in RE_IC.findall(s1)) if i not in own]
        if amounts and (accounts or names) and TRANSFER_WORDS.search(s1) and NOT_PAID.search(s1):
            log.append(f"Attempted (not completed) transfer ignored: '{s1[:90]}…'")
            for a in accounts:  # the account is still a lead: keep it as a named party
                suspects.append({"name": names[0] if names else "", "phones": phones, "ics": ics, "excerpt": s1[:300],
                                 "account": a})
        elif amounts and (accounts or names) and TRANSFER_WORDS.search(s1):
            for i, amt in enumerate(amounts):
                transfers.append({"date": current_date, "amount": amt,
                                  "account": accounts[min(i, len(accounts) - 1)] if accounts else "",
                                  "name": names[min(i, len(names) - 1)] if names else "", "bank": bank,
                                  "excerpt": s1[:300], "phones": phones, "ics": ics})
        elif (phones or ics) and (names or SUSPECT_WORDS.search(s1)):
            suspects.append({"name": names[0] if names else "", "phones": phones, "ics": ics, "excerpt": s1[:300]})
    if not transfers:
        log.append("No money transfer could be identified in the statement.")
    return {"report_no": report_no[:80], "date": report_date, "complainant": complainant, "transfers": transfers,
            "suspects": suspects, "total": sum((t["amount"] for t in transfers), Decimal(0)), "log": log}


# ---------------- transfer list (CSV/XLSX: Source -> Target) ----------------
EDGE_COLUMNS = {
    "src": ["source_label", "source", "from", "dari", "pengirim", "sender", "payer", "originator"],
    "src_id": ["source_id", "from_id", "from_account", "akaun_pengirim"],
    "src_type": ["source_type", "from_type"],
    "dst": ["target_label", "target", "to", "ke", "penerima", "receiver", "beneficiary", "payee"],
    "dst_id": ["target_id", "to_id", "to_account", "akaun_penerima"],
    "dst_type": ["target_type", "to_type"],
    "amount": ["amount", "amaun", "jumlah", "value", "nilai"],
    "date": ["transaction_date", "date", "tarikh", "tarikh_transaksi"],
    "desc": ["narrative", "description", "keterangan", "butiran", "case_tag"],
    "id": ["transaction_id", "txn_id", "id_transaksi", "ref"],
}


def _norm_header(c):
    return str(c).strip().lower().replace(" ", "_")


def is_edge_list(header_row):
    h = {_norm_header(c) for c in header_row}
    return any(k in h for k in EDGE_COLUMNS["src"] + EDGE_COLUMNS["src_id"]) and \
        any(k in h for k in EDGE_COLUMNS["dst"] + EDGE_COLUMNS["dst_id"])


def raw_table(f, filename):
    if filename.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        return [[("" if c is None else c) for c in r] for r in wb.active.iter_rows(values_only=True)]
    raw = f.read()
    text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, bytes) else raw
    return list(csv.reader(io.StringIO(text)))


def read_edge_list(table):
    hdr_i = next((i for i, r in enumerate(table[:20]) if is_edge_list(r)), None)
    if hdr_i is None:
        raise ParseError("Sender/receiver (Source/Target) columns not found.")
    hdr = [_norm_header(c) for c in table[hdr_i]]
    cmap = {}
    for k, names in EDGE_COLUMNS.items():
        for c in names:
            if c in hdr:
                cmap[k] = hdr.index(c)
                break
    if "amount" not in cmap:
        raise ParseError("Amount column not found.")
    rows, log = [], []
    for n, r in enumerate(table[hdr_i + 1:], hdr_i + 2):
        cell = lambda k: (str(r[cmap[k]]).strip() if k in cmap and cmap[k] < len(r) and r[cmap[k]] is not None else "")
        src, dst = cell("src") or cell("src_id"), cell("dst") or cell("dst_id")
        amt, _ = parse_amount(cell("amount").replace(" ", ""))
        d = r[cmap["date"]] if "date" in cmap and cmap["date"] < len(r) else ""
        d = d.date() if hasattr(d, "date") else parse_date(str(d).split(" ")[0].split("T")[0])
        if not (src and dst and amt and d):
            if any(str(c).strip() for c in r):
                log.append(f"Row {n} skipped (incomplete).")
            continue
        rows.append({"src": src, "src_id": cell("src_id"), "src_type": cell("src_type"), "dst": dst,
                     "dst_id": cell("dst_id"), "dst_type": cell("dst_type"), "amount": amt, "date": d,
                     "desc": " · ".join(x for x in (cell("id"), cell("desc")) if x)[:500]})
    if not rows:
        raise ParseError("No valid transfer rows.")
    return rows, log
