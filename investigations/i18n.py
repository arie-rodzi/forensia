"""Server-side translation for generated documents (reports). Shares investigations/static/investigations/i18n.json
with the browser so the interface and the PDF/Word reports use the same wording."""
import json
import re
from functools import lru_cache
from pathlib import Path

LANGS = ("en", "ms", "id")
_FILE = Path(__file__).resolve().parent / "static" / "investigations" / "i18n.json"


@lru_cache(maxsize=1)
def _data():
    j = json.loads(_FILE.read_text(encoding="utf-8"))
    rules = {lang: [(re.compile(a), re.sub(r"\$(\d)", r"\\\1", b)) for a, b in j.get("rules", {}).get(lang, [])]
             for lang in LANGS}
    return j, rules


_REL = {"ms": {"director": "pengarah", "former employee of": "bekas pekerja", "lives at": "tinggal di", "registered at": "berdaftar di",
               "spouse of": "pasangan", "uses phone": "menggunakan telefon", "shareholder": "pemegang saham", "call": "panggilan",
               "calls": "panggilan", "message": "mesej", "messages": "mesej"},
        "id": {"director": "direktur", "former employee of": "mantan karyawan", "lives at": "tinggal di", "registered at": "terdaftar di",
               "spouse of": "pasangan", "uses phone": "menggunakan telepon", "shareholder": "pemegang saham", "call": "panggilan",
               "calls": "panggilan", "message": "pesan", "messages": "pesan"}}
_REL_RX = re.compile(r"\b(former employee of|registered at|spouse of|uses phone|lives at|shareholder|director|messages?|calls?)\b")


def rel_label(label, lang):
    """Relationship labels from imported data (e.g. 'shareholder 15pct', '2 calls, 3 min') in the report language."""
    out = re.sub(r"(\d+)\s*pct\b", r"\1%", label or "")
    if lang in _REL:
        out = _REL_RX.sub(lambda m: _REL[lang].get(m.group(1), m.group(1)), out)
    return out


def T(text, lang):
    out = _T(text, lang)
    if isinstance(out, str) and "—[" in out:
        out = re.sub(r"—\[([^\]]+)\]—", lambda m: "—[" + rel_label(m.group(1), lang) + "]—", out)
    return out


def _T(text, lang):
    if not text:
        return text
    j, rules = _data()
    if lang == "en":
        return j.get("en", {}).get(text, text)
    d = j.get(lang, {})
    if text in d and d[text]:
        return d[text]
    for rx, rep in rules.get(lang, []):
        if rx.search(text):
            return rx.sub(rep, text)
    return j.get("en", {}).get(text, text)


def lang_of(request):
    lang = request.GET.get("lang") or request.COOKIES.get("fs_lang", "en")
    return lang if lang in LANGS else "en"
