"""Channel & counterparty extraction from transaction descriptions, and entity resolution (fuzzy name matching)."""
import re

from rapidfuzz import fuzz, process

CHANNELS = [  # (pattern, channel code)
    (r"\bDUIT\s?NOW\b", "DuitNow"), (r"\bIBG\b|INTERBANK\s*GIRO|\bGIRO\b", "IBG"), (r"\bRENTAS\b", "RENTAS"),
    (r"\bFPX\b", "FPX"), (r"\bJOM\s?PAY\b", "JomPAY"), (r"\bINSTANT\s*(TRANSFER|TRF)\b", "Instant"),
    (r"\bCDM\b|CASH\s*DEP(OSIT)?\b|DEPOSIT\s*TUNAI|SIMPANAN\s*TUNAI", "Cash deposit"),
    (r"\bATM\b|CASH\s*W(ITH)?D(RAWAL)?\b|PENGELUARAN\s*TUNAI|CASH\s*CHQ|TUNAI\s*KELUAR", "Cash withdrawal"),
    (r"\bCHQ\b|\bCHEQUE\b|\bCEK\b", "Cheque"), (r"\bPOS\b|DEBIT\s*CARD|\bCARD\b|\bVISA\b|MASTERCARD", "Card"),
    (r"\bTT\b|TELEGRAPHIC|REMITTANCE|\bSWIFT\b", "TT/Remitans"),
    (r"SERVICE\s*CHARGE|\bFEE\b|\bCAJ\b|STAMP\s*DUTY|DUTI\s*SETEM|\bSST\b|COMMISSION", "Bank charge"),
    (r"\bINTEREST\b|\bFAEDAH\b|\bPROFIT\b|\bHIBAH\b|\bDIVIDEN(D)?\b", "Interest/profit"),
    (r"\bTRANSFER\b|\bTRF\b|\bPINDAHAN\b|\bFUND\s*TRANSFER\b|\bTR\b", "Transfer"),
]
NOISE = r"""\b(IBG|DUIT\s?NOW|FPX|JOM\s?PAY|RENTAS|GIRO|INTERBANK|INSTANT|TRANSFER|TRF|TR|PINDAHAN|FUND|PAYMENT|PYMT|PMT|
BAYARAN|BAYAR|CREDIT|DEBIT|CR|DR|FR|FROM|TO|KE|DARI|REF|REFERENCE|RUJ|NO|INWARD|OUTWARD|ONLINE|IB|MB|MBK|CIMBCLICKS|M2U|
QR|ACC|AC|A/C|AKAUN|ACCOUNT|SA|CA|INTRABANK|INTERBANK|IBFT|RPP|PAYNET|CHQ|CHEQUE|TRANSACTION|TXN|TRX|DEPOSIT|
WITHDRAWAL|PENGELUARAN|SIMPANAN|RECEIVED|SENT|SETTLEMENT|CARD|KAD|CREDIT\s*CARD|THIRD\s*PARTY|3RD\s*PARTY|OWN|PRIVATE|CORPORATE)\b"""
RE_NOISE = re.compile(NOISE.replace("\n", ""), re.I)
SUFFIXES = [(r"\bSDN\.?\s*BHD\.?\b|\bS/B\b|\bSDN\s+BERHAD\b", "SDN BHD"), (r"\bBERHAD\b", "BHD"),
          (r"\bENTERPRISES?\b", "ENT"), (r"\bTRADING\b", "TRDG"), (r"\bPT\.?\b", "PT"), (r"\bTBK\.?\b", "TBK"),
          (r"\bPLT\b", "PLT"), (r"\bCO\.?\b", "CO"), (r"\bLTD\.?\b|\bLIMITED\b", "LTD"), (r"\bBIN\b|\bB\.\b", "BIN"),
          (r"\bBINTI\b|\bBT\.?\b", "BINTI")]
COMPANY_MARKERS = re.compile(r"\b(SDN BHD|BHD|ENT|PLT|PT|TBK|LTD|INC|LLC|CORP|HOLDINGS?|RESOURCES|TRDG|SERVICES?|"
                            r"KONSULTAN|CONSULT\w*|ADVISORY|TEKNOLOGI|TECHNOLOGY|GROUP|INDUSTRI\w*|VENTURES?|"
                            r"EQUIPMENT|COMPONENTS?|SUPPLIERS?|TRADERS?|INFRASTRUKTUR|NUSANTARA|KOPERASI|AGENCY|AGENSI)\b")


CASH_CHANNELS = ("Cash withdrawal", "Cash deposit")


def detect_channel(desc):
    u = desc.upper()
    for pattern, code in CHANNELS:
        if re.search(pattern, u):
            return code
    return ""


def extract_counterparty(desc, channel):
    """Return the counterparty name found in the description, or '' if none."""
    if channel in ("Bank charge", "Interest/profit", "Cash withdrawal", "Cash deposit"):
        return ""  # cash rows name a branch/ATM location, not a counterparty
    u = re.sub(r"[*#:;|]", " ", desc.upper())
    u = RE_NOISE.sub(" ", u)
    toks = [t for t in re.split(r"\s+", u) if t and not re.search(r"\d", t) and (len(t) > 1 or t.isalpha() or t == "&")]
    name = " ".join(toks).strip(" -./&")
    name = re.sub(r"\b(ATM|CDM|CASH|TUNAI|POS|CARD|KAD)\b", " ", name).strip()
    name = re.sub(r"\s{2,}", " ", name)
    return name if len(name) >= 3 else ""


def normalise(name):
    u = re.sub(r"[^\w&/ ]", " ", name.upper())
    for pattern, repl in SUFFIXES:
        u = re.sub(pattern, repl, u)
    return re.sub(r"\s+", " ", u).strip()


def guess_kind(norm_name):
    return "company" if COMPANY_MARKERS.search(norm_name) else "person"


GENERIC = {"SDN", "BHD", "BIN", "BINTI", "ENT", "PLT", "PT", "TBK", "LTD", "CO", "&", "AND", "DAN", "A/L", "A/P", "AL", "AP"}


def _tokens_compatible(a, b):
    """Every distinctive token of the shorter name must appear in the longer one (the last token may be truncated),
    and numbers must match exactly. Prevents merging different people such as AHMAD BIN ALI / AHMAD BIN ABU."""
    ta, tb = a.split(), b.split()
    if any(re.search(r"\d", t) for t in ta + tb):
        if sorted(t for t in ta if re.search(r"\d", t)) != sorted(t for t in tb if re.search(r"\d", t)):
            return False
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    for i, t in enumerate(short):
        if t in GENERIC:
            continue
        last = i == len(short) - 1
        if not any(t == u or (len(t) >= 4 and fuzz.ratio(t, u) >= (85 if len(t) >= 6 else 90)) or (last and len(t) >= 2 and u.startswith(t))
                   for u in long_):
            return False
    return True


def similarity(a, b):
    """0..1 similarity of two normalised names; tolerant of names truncated by bank systems."""
    if a == b:
        return 1.0
    if not _tokens_compatible(a, b):
        return round(min(0.6, fuzz.token_sort_ratio(a, b) / 100), 3)
    s = fuzz.token_sort_ratio(a, b) / 100
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 10 and long_.startswith(short[:-1]):  # truncated at the bank's field length
        s = max(s, 0.95)
    elif len(short) >= 10:
        s = max(s, fuzz.partial_ratio(a, b) / 100 * 0.93)
    return round(s, 3)


def best_match(norm_name, candidates, threshold=0.85):
    """candidates: [(id, norm_name, [alias_norm, ...])]. Returns (id, score) if score >= threshold else (None, score).
    Large candidate lists are pre-filtered with rapidfuzz (C implementation) before the full similarity test."""
    best, score = None, 0.0
    if len(candidates) > 200:
        names = [c[1] for c in candidates]
        top = {i for _, _, i in process.extract(norm_name, names, scorer=fuzz.token_sort_ratio, limit=8)}
        top |= {i for _, _, i in process.extract(norm_name, names, scorer=fuzz.partial_ratio, limit=4)}
        candidates = [candidates[i] for i in top] + [c for c in candidates if c[2]][:200]
    for cid, cnorm, aliases in candidates:
        s = max([similarity(norm_name, cnorm)] + [similarity(norm_name, a) for a in aliases])
        if s > score:
            best, score = cid, s
    return (best, score) if score >= threshold else (None, score)
