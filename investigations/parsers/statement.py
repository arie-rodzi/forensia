"""Generic bank statement reader (digital PDF, CSV, XLSX); English and Malay layouts.

PDF strategy: extract words with coordinates (pdfplumber), group them into lines, detect the column
header line (Date / Description / Debit / Credit / Amount / Balance) and assign every number to the
nearest column. Lines without a date are appended to the previous transaction's description.
Finally every row is checked against the running balance: previous balance + credit - debit = balance.
"""
import csv
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation

MONTHS = {"JAN": 1, "FEB": 2, "MAR": 3, "MAC": 3, "APR": 4, "MAY": 5, "MEI": 5, "JUN": 6, "JUL": 7,
          "AUG": 8, "OGO": 8, "OGOS": 8, "SEP": 9, "OCT": 10, "OKT": 10, "NOV": 11, "DEC": 12, "DIS": 12}
KNOWN_BANKS = ["MAYBANK", "MALAYAN BANKING", "CIMB", "PUBLIC BANK", "RHB", "HONG LEONG", "AMBANK", "BANK ISLAM",
               "BANK RAKYAT", "BANK SIMPANAN NASIONAL", "BSN", "AFFIN", "ALLIANCE", "OCBC", "UOB", "HSBC",
               "STANDARD CHARTERED", "AGROBANK", "MUAMALAT", "AL RAJHI", "MBSB", "KUWAIT FINANCE"]
COLUMNS = {  # header keyword -> column (English + Malay)
    "balance": ["balance", "baki"],
    "debit": ["debit", "withdrawal", "withdrawals", "pengeluaran", "keluar"],
    "credit": ["credit", "kredit", "deposit", "deposits", "simpanan", "masuk"],
    "amount": ["amount", "amaun", "jumlah"],
    "date": ["date", "tarikh", "tkh"],
    "description": ["description", "keterangan", "butiran", "particulars", "details", "perihal", "narrative"],
}
NUMERIC = ("debit", "credit", "amount", "balance")
RE_AMOUNT = re.compile(r"^\(?[+-]?(?:RM)?\d{1,3}(?:,\d{3})*(?:\.\d{2})\)?(?:[+-]|DR|CR)?$|^\(?[+-]?\d+\.\d{2}\)?(?:[+-]|DR|CR)?$", re.I)
RE_OPENING = re.compile(r"(opening|beginning|balance\s*b/?f|brought\s*forward|baki\s*(awal|pembukaan|dibawa)|previous\s*statement|baki\s*b/?f)", re.I)
RE_CLOSING = re.compile(r"(closing|ending)\s*balance|balance\s*c/?f|baki\s*(akhir|penutup)|carried\s*forward|baki\s*c/?f", re.I)
RE_SKIP = re.compile(r"^(total|jumlah|page|halaman|muka\s*surat)\b|\bpage\s*\d+\s*(of|/)\s*\d+|\b\d+\s*/\s*\d+\s*$", re.I)
RE_ACCOUNT = re.compile(r"(?:account|akaun)\s*(?:no\.?|number|nombor|#)?\s*[:\-]?\s*([0-9][0-9\- ]{6,22}[0-9])", re.I)
RE_NAME = re.compile(r"(?:account\s*(?:holder|name)|nama(?:\s*pemegang)?(?:\s*akaun)?|name)\s*[:\-]\s*(.+)", re.I)


class ParseError(Exception):
    pass


# ---------------- helpers ----------------
def parse_amount(text):
    """'1,234.56DR' -> (Decimal('1234.56'), 'DR'); hint is DR/CR/None."""
    t = text.strip().upper().replace("RM", "").replace(" ", "")
    if not t:
        return None, None
    hint = None
    if t.endswith("DR") or t.endswith("-") or t.startswith("-") or (t.startswith("(") and t.endswith(")")):
        hint = "DR"
    elif t.endswith("CR") or t.endswith("+") or t.startswith("+"):
        hint = "CR"
    t = re.sub(r"DR$|CR$|[()+\-,]", "", t)
    try:
        return Decimal(t), hint
    except InvalidOperation:
        return None, None


def parse_date(text, year=None):
    t = text.strip().upper().replace(",", " ")
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", t)
    if m:
        y, mo, d = map(int, m.groups())
        return _date(y, mo, d)
    m = re.match(r"^(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{2,4}))?$", t)
    if m:
        d, mo, y = m.groups()
        return _date(_year(y, year), int(mo), int(d))
    m = re.match(r"^(\d{1,2})[\s\-/]*([A-Z]{3,4})[A-Z]*[\s\-/]*(\d{2,4})?$", t)
    if m and (m.group(2)[:4] in MONTHS or m.group(2)[:3] in MONTHS):
        d, b, y = m.groups()
        mo = MONTHS.get(b[:4]) or MONTHS.get(b[:3])
        return _date(_year(y, year), mo, int(d))
    return None


def _year(y, fallback):
    if y is None:
        return fallback
    y = int(y)
    return y + 2000 if y < 100 else y


def _date(y, mo, d):
    try:
        return date(y, mo, d) if y else None
    except ValueError:
        return None


def detect_bank(text):
    u = text.upper()
    for b in KNOWN_BANKS:
        if re.search(rf"\b{re.escape(b)}\b", u):
            return b.title() if len(b) > 4 else b
    for line in u.splitlines()[:8]:
        if "BANK" in line and len(line) < 60:
            return line.strip().title()
    return "Unidentified"


def metadata(text):
    meta = {"bank": detect_bank(text)}
    m = RE_ACCOUNT.search(text)
    meta["account_no"] = re.sub(r"\s", "", m.group(1)) if m else ""
    m = RE_NAME.search(text)
    if m:
        meta["name"] = re.split(r"\s{2,}|\b(?:account|akaun|no\.|statement|tarikh|date|period|tempoh)\b",
                                m.group(1).strip(), flags=re.I)[0].strip(" :-")
    years = re.findall(r"\b(20\d{2})\b", text)
    meta["year"] = int(years[0]) if years else None
    return meta


def _column_of(word):
    w = word.lower().strip(":()")
    for k, words in COLUMNS.items():
        if w in words:
            return k
    return None


# ---------------- PDF ----------------
def read_pdf(f):
    import pdfplumber
    log, data_lines, cols, meta_text = [], [], None, []
    with pdfplumber.open(f) as pdf:
        if not pdf.pages:
            raise ParseError("PDF has no pages.")
        for page_no, page in enumerate(pdf.pages, 1):
            lines = _group_lines(page.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False))
            start = 0
            for i, ln in enumerate(lines):
                h = _detect_header(ln)
                if h:
                    cols, start = h, i + 1
                    break
                if page_no == 1:
                    meta_text.append(" ".join(w["text"] for w in ln))
            if cols is None:
                continue
            for ln in lines[start:]:
                data_lines.append((page_no, ln, cols))
    if cols is None:
        if len("\n".join(meta_text).strip()) < 20:
            raise ParseError("No text layer in PDF — probably a scanned statement (OCR not supported in v1).")
        raise ParseError("Column header (Date/Description/Balance) not found.")
    meta = metadata("\n".join(meta_text))
    rows, opening, closing = _interpret(data_lines, meta.get("year"), log)
    return _finalise(meta, rows, opening, closing, log)


def _group_lines(words, tol=2.5):
    lines = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= tol:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(ln, key=lambda w: w["x0"]) for ln in lines]


def _detect_header(ln):
    found = {}
    for w in ln:
        k = _column_of(w["text"])
        if k and k not in found:
            found[k] = {"x0": w["x0"], "x1": w["x1"], "xc": (w["x0"] + w["x1"]) / 2}
    if "date" in found and "balance" in found and ({"debit", "credit"} <= found.keys() or "amount" in found):
        if "description" not in found:
            x = found["date"]["x1"]
            found["description"] = {"x0": x + 5, "x1": x + 6, "xc": x + 6}
        return found
    return None


def _numeric_column(w, cols):
    xc = (w["x0"] + w["x1"]) / 2
    cand = [k for k in NUMERIC if k in cols]
    return min(cand, key=lambda k: min(abs(w["x1"] - cols[k]["x1"]), abs(xc - cols[k]["xc"])))


def _interpret(data_lines, year, log):
    rows, opening, closing, current, done = [], None, None, None, False
    for page_no, ln, cols in data_lines:
        if done:
            break
        text = " ".join(w["text"] for w in ln)
        if _detect_header(ln) or RE_SKIP.search(text):
            continue
        min_num_x = min(cols[k]["x0"] for k in NUMERIC if k in cols) - 45
        merged = []  # re-attach detached 'DR'/'CR'/'-'/'+' suffixes to their numbers
        for w in ln:
            if merged and w["text"].upper() in ("DR", "CR", "-", "+") and RE_AMOUNT.match(merged[-1]["text"]):
                merged[-1] = dict(merged[-1], text=merged[-1]["text"] + w["text"].upper(), x1=w["x1"])
            else:
                merged.append(w)
        ln = merged
        numbers = [w for w in ln if w["x0"] >= min_num_x and RE_AMOUNT.match(w["text"])]
        others = [w for w in ln if w not in numbers]
        d, used = None, 0
        if others and others[0]["x0"] < cols["description"]["x0"] - 1:
            for n in (3, 2, 1):
                d = parse_date(" ".join(w["text"] for w in others[:n]), year)
                if d:
                    used = n
                    break
        rest = others[used:] if d else others
        if d and rest and rest[0]["x0"] < cols["description"]["x0"] - 1 and parse_date(rest[0]["text"], year):
            rest = rest[1:]  # drop a second (value) date column
        desc = " ".join(w["text"] for w in rest).strip()
        values = {}
        for w in numbers:
            amt, hint = parse_amount(w["text"])
            if amt is not None:
                values[_numeric_column(w, cols)] = (amt, hint)

        if RE_OPENING.search(text) and "balance" in values and not rows:
            b, h = values["balance"]
            opening = -b if h == "DR" else b
            continue
        if RE_CLOSING.search(text):
            if "balance" in values:
                b, h = values["balance"]
                closing = -b if h == "DR" else b
            done = True
            continue
        if d and values:
            current = {"date": d, "description": desc, "page": page_no, "values": values}
            rows.append(current)
        elif current and not values and desc and not d:
            if ln[0]["x0"] >= cols["description"]["x0"] - 8 and len(desc) < 120:
                current["description"] = (current["description"] + " " + desc).strip()
        elif d and not values:
            log.append(f"p.{page_no}: dated line without amounts ignored: '{text[:60]}'")
    return rows, opening, closing


# ---------------- CSV / XLSX statements ----------------
def read_table(rows_raw):
    log, hdr_i, cmap = [], None, {}
    for i, r in enumerate(rows_raw[:30]):
        p = {}
        for j, c in enumerate(r):
            for w in re.split(r"[\s_/]+", str(c).lower()):
                k = _column_of(w)
                if k and k not in p:
                    p[k] = j
        if "date" in p and ("balance" in p or "amount" in p or {"debit", "credit"} <= p.keys()):
            hdr_i, cmap = i, p
            break
    if hdr_i is None:
        raise ParseError("Column header not found in table.")
    meta = metadata("\n".join(" ".join(str(c) for c in r) for r in rows_raw[:hdr_i]))
    rows, opening = [], None
    for r in rows_raw[hdr_i + 1:]:
        cell = lambda k: str(r[cmap[k]]).strip() if k in cmap and cmap[k] < len(r) else ""
        raw_d = r[cmap["date"]] if cmap["date"] < len(r) else ""
        d = raw_d.date() if hasattr(raw_d, "date") else parse_date(str(raw_d).split(" ")[0], meta.get("year"))
        values = {}
        for k in NUMERIC:
            amt, h = parse_amount(cell(k).replace(" ", "")) if cell(k) else (None, None)
            if amt is not None and (amt != 0 or k == "balance"):
                values[k] = (amt, h)
        if RE_OPENING.search(" ".join(map(str, r))) and "balance" in values and not rows:
            opening = values["balance"][0]
        elif d and values:
            rows.append({"date": d, "description": cell("description"), "page": 1, "values": values})
    return _finalise(meta, rows, opening, None, log)


# ---------------- running-balance verification ----------------
def _finalise(meta, rows, opening, closing, log):
    if not rows:
        raise ParseError("No transactions detected.")
    out, prev, pending, alt = [], opening, [], None
    for i, r in enumerate(rows, 1):
        v = r["values"]
        dr = v.get("debit", (Decimal(0), None))[0]
        cr = v.get("credit", (Decimal(0), None))[0]
        bal = None
        if "balance" in v:
            bal = -v["balance"][0] if v["balance"][1] == "DR" else v["balance"][0]
        note, score, alt_next = "", 1.0, None
        if "amount" in v and not (dr or cr):
            amt, h = v["amount"]
            if h == "DR":
                dr = amt
            elif h == "CR":
                cr = amt
            elif prev is not None and bal is not None:
                dr, cr = (amt, Decimal(0)) if bal < prev else (Decimal(0), amt)
                note = "direction inferred from balance"
            else:
                dr = amt
                note, score = "direction uncertain", 0.5
        if prev is None and bal is not None:
            prev = opening = bal - cr + dr
            log.append("Opening balance not stated — inferred from the first row.")
        expected = prev + cr - dr if prev is not None else None
        if bal is None:
            score = min(score, 0.8)
            note = note or "no balance printed on row"
            pending.append(len(out))
            bal_used = expected
        elif expected is not None and abs(expected - bal) <= Decimal("0.01"):
            for j in pending:  # rows without a printed balance are now verified cumulatively
                out[j]["data_score"], out[j]["note"] = 0.95, "verified cumulatively"
            pending, bal_used = [], bal
        elif expected is not None and abs((prev - cr + dr) - bal) <= Decimal("0.01") and (dr or cr):
            dr, cr = cr, dr
            score, note, bal_used = 0.9, "debit/credit direction corrected by balance check", bal
        elif alt is not None and abs(alt + cr - dr - bal) <= Decimal("0.01"):
            # this row agrees with the EXPECTED balance of the previous row -> previous printed balance was wrong
            out[-1]["data_score"] = 0.7
            out[-1]["note"] = "printed balance wrong; amount confirmed by next row"
            bal_used = bal
        else:
            score, bal_used = 0.3, bal
            note = f"balance mismatch (expected {expected:,.2f})" if expected is not None else "no reference balance"
            pending, alt_next = [], expected
        out.append({"seq": i, "date": r["date"], "description": r["description"][:500], "debit": dr, "credit": cr,
                    "balance": bal, "page": r["page"], "data_score": score, "note": note})
        prev, alt = bal_used, alt_next
    if closing is not None and prev is not None and abs(closing - prev) > Decimal("0.01"):
        log.append(f"Statement closing balance {closing:,.2f} ≠ computed {prev:,.2f}.")
    meta.update(opening_balance=opening, closing_balance=closing if closing is not None else prev, rows=out, log=log,
                date_from=out[0]["date"], date_to=out[-1]["date"])
    return meta
