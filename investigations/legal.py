"""FORENSIA Legal — maps detected patterns to possibly relevant offences and evidential elements.

This is an investigator's reference, not legal advice. Statutes are summarised in plain words and were checked against
public sources in December 2026 (AMLA as amended by the (Amendment) Act 2025 in force 1 March 2026; Penal Code s.424A–424D in
force October 2024; Indonesia's new KUHP, UU 1/2023, in force 2 January 2026; UU ITE as amended by UU 1/2024).
Anything marked "verify" must be checked against the official text with the prosecutor or legal adviser before use.
"""

LAWS = {
    "MY": [
        {"id": "AMLA_s4", "law": "Anti-Money Laundering, Anti-Terrorism Financing and Proceeds of Unlawful Activities Act 2001 (Act 613)",
         "section": "s.4(1)", "title": "Money laundering offence",
         "summary": "Engaging in, acquiring, receiving, possessing, disguising, transferring or bringing in/out proceeds of an unlawful activity, knowing or having reason to believe they are such proceeds. Punishable by imprisonment of up to 15 years and a fine of not less than five times the value of the proceeds.",
         "elements": [("proceeds", "Funds are proceeds of an unlawful activity (predicate offence)"),
                      ("dealing", "The person concerned dealt with the funds (received, transferred, withdrew, disguised)"),
                      ("knowledge", "Knowledge or reason to believe the funds were illicit")],
         "patterns": ["passthrough", "layering", "circular", "smurfing", "cashout", "strawman", "multi_report", "corroborated", "related_party"]},
        {"id": "AMLA_s4A", "law": "AMLA 2001 (Act 613)", "section": "s.4A(2) with s.14(1)(a)", "title": "Structuring transactions to avoid the reporting threshold",
         "summary": "Structuring, directing or assisting a cash transaction (domestic or foreign currency) to circumvent the cash reporting threshold under s.14(1)(a) is an offence; since 1 March 2026 the Part VI freezing, seizure and forfeiture powers also apply to it.",
         "elements": [("cash", "Cash transactions near or above the reporting threshold"),
                      ("pattern", "Repeated splitting / structuring pattern"), ("intent", "Indication of intent to avoid reporting")],
         "patterns": ["structuring", "smurfing", "cashout"]},
        {"id": "AMLA_freeze", "law": "AMLA 2001 (Act 613)", "section": "Part VI: s.44 (freezing), s.45 (seizure), forfeiture provisions (verify)", "title": "Freezing, seizure and forfeiture",
         "summary": "An enforcement agency may issue a freezing order over property (s.44; variable or revocable under s.44A), seize movable property (s.45, applied for within 12 months of the freezing order), and seek forfeiture of property linked to money laundering, structuring or terrorism financing.",
         "elements": [("identified", "Account / property identified"), ("link", "Link between the property and the offence")],
         "patterns": ["multi_report", "strawman", "passthrough", "cashout"]},
        {"id": "PC_420", "law": "Penal Code (Act 574)", "section": "s.415 / s.420", "title": "Cheating and dishonestly inducing delivery of property",
         "summary": "Deceiving a person and dishonestly inducing them to deliver money or property — the typical predicate offence in online / investment scams.",
         "elements": [("deception", "Deception of the victim (police report narrative)"), ("delivery", "Victim delivered money (transfer evidence)"),
                      ("recipient", "Identification of the recipient account / person named in the report")],
         "patterns": ["multi_report", "corroborated", "repeat_suspect", "suspect_link"]},
        {"id": "PC_mule", "law": "Penal Code (Act 574)", "section": "s.424A–424D (in force October 2024)", "title": "Allowing or using a mule account",
         "summary": "s.424B: giving another person control of one's account or payment instrument (fine RM10,000–100,000 and/or 1–7 years' jail). s.424C: unlawful transactions through one's own or another's account (3–10 years' jail and/or fine up to RM100,000–150,000).",
         "elements": [("account", "Account receiving victims' money"), ("control", "Account holder allowed / knew of its use"), ("multi", "Use across multiple victims")],
         "patterns": ["multi_report", "strawman", "strawman_candidate", "suspect_link"]},
        {"id": "PC_409", "law": "Penal Code (Act 574)", "section": "s.405 / s.409", "title": "Criminal breach of trust",
         "summary": "Dishonest misappropriation of property entrusted to a person (including directors, agents or employees).",
         "elements": [("entrusted", "Property entrusted to the person concerned"), ("misappropriated", "Funds diverted to the person concerned or related parties")],
         "patterns": ["related_party", "self", "circular"]},
        {"id": "MACC_16_17", "law": "Malaysian Anti-Corruption Commission Act 2009 (Act 694)", "section": "s.16 / s.17 / s.17A", "title": "Corruption (gratification) and corporate liability",
         "summary": "Giving or receiving gratification as an inducement or reward; s.17A makes a commercial organisation liable for corruption by its associated persons.",
         "elements": [("gratification", "Payment / benefit without legitimate consideration"), ("relationship", "Relationship to the decision maker"),
                      ("inducement", "Link to an act or favour")],
         "patterns": ["related_party", "circular", "passthrough"]},
        {"id": "CA_2016", "law": "Companies Act 2016 (Act 777)", "section": "s.221 (disclosure of interest) / s.228 (transactions with directors, substantial shareholders or connected persons)", "title": "Undisclosed related-party dealings",
         "summary": "A director with a direct or indirect interest (including through family members) in a company contract must disclose it to the board (s.221); certain transactions with directors, substantial shareholders or connected persons require approval (s.228).",
         "elements": [("relationship", "Director / shareholder relationship"), ("payment", "Payment between related parties"), ("disclosure", "Lack of disclosure / approval")],
         "patterns": ["related_party", "self"]},
        {"id": "EA_90A", "law": "Evidence Act 1950 (Act 56)", "section": "s.90A", "title": "Admissibility of computer-generated documents",
         "summary": "Documents produced by a computer (bank statements, CDR, this report) are admissible with a certificate or evidence that the computer was operating properly.",
         "elements": [("certificate", "Certificate / testimony on the producing computer"), ("integrity", "Integrity of the source files (hash)")],
         "patterns": ["*"]},
    ],
    "ID": [
        {"id": "TPPU_3_4", "law": "UU No. 8 Tahun 2010 (TPPU)", "section": "Pasal 3 & 4", "title": "Tindak pidana pencucian uang (aktif)",
         "summary": "Menempatkan, mentransfer, mengalihkan, membelanjakan, membayarkan, menukarkan atau menyembunyikan/menyamarkan asal-usul harta kekayaan yang diketahui atau patut diduga hasil tindak pidana.",
         "elements": [("proceeds", "Harta kekayaan hasil tindak pidana asal"), ("dealing", "Perbuatan menempatkan/mentransfer/menyamarkan"),
                      ("knowledge", "Mengetahui atau patut menduga")],
         "patterns": ["passthrough", "layering", "circular", "smurfing", "cashout", "related_party"]},
        {"id": "TPPU_5", "law": "UU No. 8 Tahun 2010 (TPPU)", "section": "Pasal 5", "title": "Pencucian uang pasif (penerima)",
         "summary": "Menerima atau menguasai penempatan, pentransferan, pembayaran, hibah, penitipan atau penggunaan harta kekayaan yang diketahui atau patut diduga hasil tindak pidana.",
         "elements": [("received", "Menerima / menguasai dana"), ("knowledge", "Mengetahui atau patut menduga asal-usul dana")],
         "patterns": ["strawman", "strawman_candidate", "multi_report", "corroborated"]},
        {"id": "TPPU_23", "law": "UU No. 8 Tahun 2010 (TPPU)", "section": "Pasal 23", "title": "Kewajiban pelaporan (transaksi mencurigakan & tunai)",
         "summary": "Penyedia jasa keuangan wajib melaporkan transaksi keuangan mencurigakan dan transaksi tunai (paling sedikit Rp500 juta) kepada PPATK.",
         "elements": [("cash", "Transaksi tunai mendekati/di atas ambang"), ("pattern", "Pola pemecahan transaksi")],
         "patterns": ["structuring", "smurfing", "cashout"]},
        {"id": "TPPU_71", "law": "UU No. 8 Tahun 2010 (TPPU)", "section": "Pasal 71 (verify)", "title": "Pemblokiran harta kekayaan",
         "summary": "Penyidik, penuntut umum atau hakim berwenang memerintahkan pemblokiran harta kekayaan yang diketahui atau patut diduga hasil tindak pidana.",
         "elements": [("identified", "Rekening/harta teridentifikasi"), ("link", "Keterkaitan dengan tindak pidana")],
         "patterns": ["multi_report", "strawman", "passthrough"]},
        {"id": "KUHP_378", "law": "KUHP Nasional (UU No. 1 Tahun 2023, berlaku 2 Januari 2026)", "section": "Pasal 492 (penipuan; dahulu Pasal 378) / Pasal 486 (penggelapan; dahulu Pasal 372)", "title": "Penipuan / penggelapan",
         "summary": "Penipuan dengan tipu muslihat atau rangkaian kebohongan untuk menggerakkan orang menyerahkan barang/uang (pidana penjara paling lama 4 tahun atau denda kategori V); penggelapan barang yang dikuasai (paling lama 4 tahun atau denda kategori IV).",
         "elements": [("deception", "Tipu muslihat terhadap korban"), ("delivery", "Korban menyerahkan uang"), ("recipient", "Identifikasi rekening penerima")],
         "patterns": ["multi_report", "corroborated", "repeat_suspect", "suspect_link"]},
        {"id": "TIPIKOR", "law": "UU No. 31 Tahun 1999 jo. UU No. 20 Tahun 2001 (Tipikor)", "section": "Pasal 2, 3, 5", "title": "Tindak pidana korupsi",
         "summary": "Memperkaya diri/orang lain secara melawan hukum yang merugikan keuangan negara; penyalahgunaan kewenangan; suap.",
         "elements": [("benefit", "Keuntungan bagi diri/pihak terkait"), ("relationship", "Hubungan dengan pejabat/pengambil keputusan")],
         "patterns": ["related_party", "circular", "passthrough"]},
        {"id": "ITE_28", "law": "UU ITE (UU 11/2008 jo. UU 1/2024)", "section": "Pasal 28 ayat (1) jo. Pasal 45A ayat (1)", "title": "Berita bohong yang merugikan konsumen (penipuan daring)",
         "summary": "Dengan sengaja menyebarkan pemberitahuan bohong atau informasi menyesatkan yang mengakibatkan kerugian materiel bagi konsumen dalam transaksi elektronik (penjara paling lama 6 tahun dan/atau denda paling banyak Rp1 miliar).",
         "elements": [("online", "Komunikasi elektronik dengan korban"), ("loss", "Kerugian korban")],
         "patterns": ["repeat_suspect", "suspect_link", "multi_report"]},
    ],
}

PATTERN_EVIDENCE = {  # which legal elements a pattern helps to establish
    "multi_report": ["proceeds", "deception", "delivery", "recipient", "account", "multi", "received", "identified"],
    "corroborated": ["proceeds", "delivery", "dealing", "received", "link"],
    "repeat_suspect": ["deception", "online", "multi"],
    "suspect_link": ["knowledge", "control", "recipient", "relationship"],
    "passthrough": ["dealing", "identified", "link"],
    "layering": ["dealing", "knowledge"],
    "circular": ["dealing", "knowledge", "misappropriated", "gratification"],
    "smurfing": ["dealing", "pattern", "intent"],
    "structuring": ["cash", "pattern", "intent"],
    "cashout": ["dealing", "cash", "identified"],
    "strawman": ["dealing", "account", "received", "identified"],
    "strawman_candidate": ["account", "received"],
    "related_party": ["relationship", "payment", "misappropriated", "benefit", "knowledge"],
    "self": ["payment"],
    "shared_id": ["control", "relationship"],
    "pooling": ["received", "account"],
}


def assess(findings, jurisdiction="MY", has_hashes=True):
    """For each law: the findings that are relevant and which of its elements are supported by them."""
    out = []
    for law in LAWS.get(jurisdiction, []):
        rel = [f for f in findings if law["patterns"] == ["*"] or f["code"] in law["patterns"]]
        if not rel:
            continue
        supported = {}
        for f in rel:
            for el in PATTERN_EVIDENCE.get(f["code"], []):
                supported.setdefault(el, []).append(f)
        elements = []
        for key, label in law["elements"]:
            fs = supported.get(key, [])
            if key in ("integrity",) and has_hashes:
                status = "supported"
            elif key in ("certificate",):
                status = "to_obtain"
            else:
                status = "supported" if fs and max(x["mu"] for x in fs) >= 0.85 else ("partial" if fs else "to_obtain")
            elements.append({"key": key, "label": label, "status": status, "findings": fs[:5]})
        score = sum({"supported": 1, "partial": .5}.get(e["status"], 0) for e in elements) / max(1, len(elements))
        out.append({**law, "relevant": rel, "elements": elements, "score": round(score, 2)})
    out.sort(key=lambda x: -x["score"])
    return out
