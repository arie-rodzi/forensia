"""Offline location resolution (no external geocoding service: case data never leaves the server).

A small Malaysian gazetteer maps place names found in addresses and ATM/branch descriptions to approximate
coordinates (town/district level). Analysts can override any location on the map; that always wins.
"""
import re
from collections import Counter

PLACES = [  # (name as written, lat, lon) — approximate town / district centroids
    ("KL SENTRAL", 3.1340, 101.6863), ("KLCC", 3.1579, 101.7123), ("JALAN SULTAN ISMAIL", 3.1530, 101.7060),
    ("JALAN TUN RAZAK", 3.1610, 101.7200), ("BUKIT BINTANG", 3.1466, 101.7101), ("BANGSAR", 3.1290, 101.6790),
    ("MONT KIARA", 3.1700, 101.6520), ("SRI PETALING", 3.0690, 101.6880), ("CHERAS", 3.0767, 101.7461),
    ("AMPANG", 3.1488, 101.7621), ("SETAPAK", 3.1906, 101.7187), ("WANGSA MAJU", 3.2050, 101.7370),
    ("KEPONG", 3.2131, 101.6359), ("MELAWATI", 3.2100, 101.7500), ("SEGAMBUT", 3.1870, 101.6650),
    ("KOTA DAMANSARA", 3.1700, 101.5880), ("DAMANSARA", 3.1510, 101.6230), ("PETALING JAYA", 3.1073, 101.6067),
    ("SS2", 3.1180, 101.6220), ("SUBANG JAYA", 3.0567, 101.5851), ("USJ", 3.0450, 101.5800),
    ("SHAH ALAM", 3.0733, 101.5185), ("KLANG", 3.0449, 101.4456), ("PORT KLANG", 3.0000, 101.4000),
    ("PUCHONG", 3.0255, 101.6168), ("SERI KEMBANGAN", 3.0213, 101.7055), ("CYBERJAYA", 2.9213, 101.6559),
    ("PUTRAJAYA", 2.9264, 101.6964), ("KAJANG", 2.9935, 101.7871), ("BANGI", 2.9255, 101.7779),
    ("SEMENYIH", 2.9520, 101.8430), ("SEPANG", 2.6900, 101.7500), ("SUNGAI BULOH", 3.2060, 101.5800),
    ("RAWANG", 3.3210, 101.5767), ("SELAYANG", 3.2479, 101.6573), ("GOMBAK", 3.2600, 101.6630),
    ("SEREMBAN", 2.7259, 101.9424), ("NILAI", 2.8143, 101.7976), ("PORT DICKSON", 2.5225, 101.7963),
    ("MELAKA", 2.1896, 102.2501), ("MALACCA", 2.1896, 102.2501), ("JOHOR BAHRU", 1.4927, 103.7414),
    ("ISKANDAR PUTERI", 1.4270, 103.6450), ("SKUDAI", 1.5333, 103.6667), ("SENAI", 1.6000, 103.6500),
    ("PASIR GUDANG", 1.4700, 103.9000), ("BATU PAHAT", 1.8548, 102.9325), ("MUAR", 2.0442, 102.5689),
    ("KLUANG", 2.0251, 103.3328), ("IPOH", 4.5975, 101.0901), ("TAIPING", 4.8500, 100.7333),
    ("TELUK INTAN", 4.0259, 101.0213), ("GEORGE TOWN", 5.4141, 100.3288), ("BUTTERWORTH", 5.3991, 100.3638),
    ("BUKIT MERTAJAM", 5.3631, 100.4667), ("BAYAN LEPAS", 5.2945, 100.2593), ("ALOR SETAR", 6.1248, 100.3678),
    ("SUNGAI PETANI", 5.6497, 100.4877), ("KULIM", 5.3650, 100.5617), ("LANGKAWI", 6.3500, 99.8000),
    ("KANGAR", 6.4414, 100.1986), ("KOTA BHARU", 6.1254, 102.2381), ("KUALA TERENGGANU", 5.3296, 103.1370),
    ("KUANTAN", 3.8077, 103.3260), ("TEMERLOH", 3.4486, 102.4174), ("BENTONG", 3.5225, 101.9086),
    ("KOTA KINABALU", 5.9804, 116.0735), ("SANDAKAN", 5.8402, 118.1179), ("TAWAU", 4.2448, 117.8912),
    ("KUCHING", 1.5535, 110.3593), ("MIRI", 4.3995, 113.9914), ("SIBU", 2.2873, 111.8305),
    ("BINTULU", 3.1717, 113.0419), ("LABUAN", 5.2831, 115.2308),
    ("KUALA LUMPUR", 3.1390, 101.6869), ("SELANGOR", 3.0738, 101.5183), ("JOHOR", 1.4854, 103.7618),
    ("PULAU PINANG", 5.4164, 100.3327), ("PENANG", 5.4164, 100.3327), ("PERAK", 4.5921, 101.0901),
    ("KEDAH", 6.1184, 100.3685), ("KELANTAN", 6.1254, 102.2381), ("TERENGGANU", 5.3117, 103.1324),
    ("PAHANG", 3.8126, 103.3256), ("NEGERI SEMBILAN", 2.7258, 101.9424), ("SABAH", 5.9788, 116.0753),
    ("SARAWAK", 1.5533, 110.3592), ("PERLIS", 6.4414, 100.1986),
]
STATES = {"SELANGOR", "JOHOR", "PULAU PINANG", "PENANG", "PERAK", "KEDAH", "KELANTAN", "TERENGGANU", "PAHANG",
          "NEGERI SEMBILAN", "SABAH", "SARAWAK", "PERLIS"}
CITIES = {"KUALA LUMPUR", "JOHOR BAHRU", "IPOH", "GEORGE TOWN", "MELAKA", "MALACCA", "KUCHING", "KOTA KINABALU",
          "SHAH ALAM", "PETALING JAYA", "SEREMBAN", "KUANTAN", "ALOR SETAR", "KOTA BHARU", "KUALA TERENGGANU", "PUTRAJAYA"}
_RE = [(re.compile(rf"\b{re.escape(n)}\b"), n, la, lo, 3 if n in STATES else (2 if n in CITIES else 1))
       for n, la, lo in PLACES]


def find_place(text):
    """Most specific place named in the text (street/area before city before state)."""
    u = (text or "").upper()
    hits = [(tier, -len(name), name, la, lo) for rx, name, la, lo, tier in _RE if rx.search(u)]
    if not hits:
        return None
    _, _, name, la, lo = min(hits)
    return name.title(), la, lo


def locate_entities(case):
    """Fill lat/lon for entities from (1) their own text (addresses), (2) linked address entities,
    (3) the places named in their cash transactions (ATM/branch). Analyst-set locations are never overwritten."""
    from .models import Entity, Link, Transaction

    changed = []
    ents = {e.id: e for e in case.entities.all()}
    for e in ents.values():
        if e.geo_source == "analyst":
            continue
        if e.kind == "address":
            hit = find_place(e.name)
            if hit and (e.lat, e.lon) != hit[1:]:
                e.geo_label, e.lat, e.lon, e.geo_source = hit[0], hit[1], hit[2], "gazetteer"
                changed.append(e)
    for l in Link.objects.filter(case=case, kind="address"):
        a, b = ents.get(l.source_id), ents.get(l.target_id)
        for who, addr in ((a, b), (b, a)):
            if who and addr and addr.kind == "address" and addr.lat is not None and who.kind != "address" \
                    and who.geo_source not in ("analyst",) and who.lat is None:
                who.lat, who.lon, who.geo_label, who.geo_source = addr.lat, addr.lon, addr.geo_label, "inherited"
                changed.append(who)
    places = {}
    for t in Transaction.objects.filter(document__case=case, counterparty__kind="cash").only("description", "counterparty_id"):
        hit = find_place(t.description)
        if hit:
            places.setdefault(t.counterparty_id, Counter())[hit] += 1
    for eid, cnt in places.items():
        e = ents.get(eid)
        if e and e.geo_source != "analyst":
            (label, la, lo), _ = cnt.most_common(1)[0]
            if (e.lat, e.lon) != (la, lo):
                e.lat, e.lon, e.geo_label, e.geo_source = la, lo, f"{label} (ATM/branch)", "gazetteer"
                changed.append(e)
    if changed:
        Entity.objects.bulk_update(list({e.id: e for e in changed}.values()), ["lat", "lon", "geo_label", "geo_source"])
