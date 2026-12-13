"""Generate SYNTHETIC bank statements (PDF) from the workshop simulation data to test FORENSIA.
Three layouts of fictitious banks: separate Debit/Credit columns, a single Amount column with DR/CR, and a Malay version.
Usage: python -I tools/make_synthetic_statements.py <i2_transactions.csv> <output_dir>
"""
import csv
import random
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

random.seed(7)
NAMES = {  # fictitious Malaysian-style names
    "CL-001": "MEGA INFRASTRUKTUR BHD", "BA-001": "ALPHA NUSANTARA SDN BHD", "BA-002": "BETA KONSULTAN UTAMA SDN BHD",
    "BA-005": "BETA KONSULTAN UTAMA SDN BHD", "BA-003": "GAMMA ADVISORY SDN BHD", "BA-004": "DELTA RESOURCES SDN BHD",
    "BA-006": "ORION HOLDING SDN BHD", "BA-007": "KAPPA TEKNOLOGI SERVIS SDN BHD", "VA-009": "VENDOR X EQUIPMENT SDN BHD",
    "SUP-001": "SUPPLIER Y COMPONENTS SDN BHD", "PA-101": "ANDIKA PRATAMA", "PA-102": "CITRA LESTARI",
    "PA-201": "SARI WIBOWO", "PA-202": "FAJAR NUGRAHA", "PA-203": "NIA PERMATA", "PA-204": "DEDI GUNAWAN",
}
ACCOUNTS = {  # accounts with a statement: (bank, layout, account no)
    "BA-001": ("BANK NUSANTARA BERHAD", "A", "5140-2231-8890"), "BA-002": ("BANK NUSANTARA BERHAD", "A", "5140-2207-7201"),
    "BA-005": ("BANK GARUDA BERHAD", "C", "8812-0045-1192"), "BA-003": ("BANK SENTRA BERHAD", "B", "21103351004"),
    "BA-004": ("BANK SENTRA BERHAD", "B", "21107732018"), "PA-101": ("BANK NUSANTARA BERHAD", "A", "5140-9921-0101"),
    "PA-102": ("BANK GARUDA BERHAD", "C", "8812-7710-3302"), "VA-009": ("BANK SENTRA BERHAD", "B", "21109009771"),
}


def rm(x):
    return f"{x:,.2f}"


def keterangan(arah, sal, nama, gaya):
    ref = random.randint(100000, 999999)
    if sal == "ATM":
        branch = random.choice(["KL SENTRAL", "SHAH ALAM", "PETALING JAYA", "BANGI"])
        return ["CASH WITHDRAWAL CHQ" if gaya != "C" else "PENGELUARAN TUNAI CEK", f"BRANCH {branch} {ref}"]
    if sal == "KAD":
        return ["CARD PAYMENT", "CREDIT CARD SETTLEMENT"]
    if gaya == "A":
        return [f"IBG {'CR' if arah == 'K' else 'DR'} {'FROM' if arah == 'K' else 'TO'}", nama, f"REF {ref}"]
    if gaya == "B":  # name truncated to 20 chars (mimics bank field limits)
        return [f"{'INTERBANK GIRO CR' if arah == 'K' else 'DUITNOW TRF'} {nama[:20]} {ref}"]
    return [f"PINDAHAN DUITNOW {'DARI' if arah == 'K' else 'KE'}", nama, f"RUJ {ref}"]


def baris_akaun(tx):
    per = defaultdict(list)
    for t in tx:
        amt = float(t["Amount"]) / 1000  # scale IDR -> RM
        tk = date.fromisoformat(t["Transaction_Date"])
        s, d = t["Source_ID"], t["Target_ID"]
        sal = "ATM" if d.startswith("CASH") else ("KAD" if d.startswith("CARD") else "TRF")
        if s in ACCOUNTS:
            per[s].append((tk, t["Transaction_ID"], "D", amt, sal, NAMES.get(d, d)))
        if d in ACCOUNTS:
            per[d].append((tk, t["Transaction_ID"], "K", amt, "TRF", NAMES.get(s, s)))
    per["PA-102"].append((date(2026, 1, 22), "V1", "K", 15000.0, "TRF", "NURUL HUDA BINTI AHMAD"))
    per["PA-102"].append((date(2026, 1, 23), "V2", "K", 8500.0, "TRF", "LIM WEI JIE"))
    for a in ACCOUNTS:  # monthly service charge
        per[a].append((date(2026, 1, 31), "SC", "D", 10.0, "CAJ", ""))
    return per


def lukis(path, akaun, rows, bank, gaya, no_akaun, rosak=False):
    c = canvas.Canvas(str(path), pagesize=A4)
    W, H = A4
    nama = NAMES[akaun]
    rows = sorted(rows, key=lambda r: (r[0], r[1]))
    keluar = sum(r[3] for r in rows if r[2] == "D")
    buka = round(max(50000.0, keluar - sum(r[3] for r in rows if r[2] == "K") + 50000), 2)
    if gaya == "A":
        cols = {"Date": 40, "Description": 115, "Debit": 390, "Credit": 470, "Balance": 555}
    elif gaya == "B":
        cols = {"Date": 40, "Transaction Description": 100, "Amount": 455, "Balance": 555}
    else:
        cols = {"Tarikh": 40, "Butiran Transaksi": 100, "Pengeluaran": 390, "Simpanan": 470, "Baki": 555}
    kanan = [k for k in cols if k not in ("Date", "Description", "Transaction Description", "Tarikh", "Butiran Transaksi")]
    halaman, y = [1], [0]

    def kepala(pertama):
        c.setFont("Helvetica-Bold", 14)
        c.drawString(40, H - 50, bank)
        c.setFont("Helvetica", 8)
        c.setFillGray(0.55)
        c.drawRightString(W - 40, H - 50, "SINTETIK — UNTUK UJIAN SAHAJA / SYNTHETIC TEST DATA")
        c.setFillGray(0)
        c.setFont("Helvetica", 9)
        yy = H - 75
        if pertama:
            if gaya == "C":
                info = ["PENYATA AKAUN SEMASA", f"Nama : {nama}", f"No. Akaun : {no_akaun}", "Tempoh : 01-01-2026 hingga 31-01-2026"]
            elif gaya == "B":
                info = ["STATEMENT OF ACCOUNT", f"Account Holder: {nama}", f"Account Number: {no_akaun}",
                        "Statement Period: 01 JAN 2026 - 31 JAN 2026"]
            else:
                info = ["CURRENT ACCOUNT STATEMENT", f"Name: {nama}", f"Account No: {no_akaun}", "Statement Date: 31/01/2026"]
            for t in info:
                c.drawString(40, yy, t)
                yy -= 13
            yy -= 8
        c.setFont("Helvetica-Bold", 9)
        for k, x in cols.items():
            (c.drawRightString if k in kanan else c.drawString)(x, yy, k)
        c.line(40, yy - 4, W - 40, yy - 4)
        y[0] = yy - 18
        c.setFont("Helvetica", 8.5)

    def kaki():
        c.setFont("Helvetica", 7.5)
        c.drawCentredString(W / 2, 30, f"Page {halaman[0]} of __")
        c.showPage()
        halaman[0] += 1

    def ruang(n):
        if y[0] - 11 * n < 60:
            kaki()
            kepala(False)

    kepala(True)
    bal = buka
    tag_buka = {"A": "BALANCE B/F", "B": "Beginning Balance", "C": "BAKI AWAL"}[gaya]
    c.drawString(cols[list(cols)[1]], y[0], tag_buka)
    c.drawRightString(555, y[0], rm(bal))
    y[0] -= 14
    for i, (tk, tid, arah, amt, sal, lawan) in enumerate(rows):
        bal = round(bal + (amt if arah == "K" else -amt), 2)
        ket = ["SERVICE CHARGE" if gaya != "C" else "CAJ PERKHIDMATAN"] if sal == "CAJ" else keterangan(arah, sal, lawan, gaya)
        ruang(len(ket))
        tks = {"A": tk.strftime("%d/%m/%Y"), "B": tk.strftime("%d %b").upper(), "C": tk.strftime("%d-%m-%y")}[gaya]
        c.drawString(40, y[0], tks)
        for j, line in enumerate(ket):
            c.drawString(cols[list(cols)[1]], y[0] - 11 * j, line)
        cetak_bal = bal + 1000 if (rosak and i == 3) else bal  # deliberate misprint (tests balance verification)
        if gaya == "B":
            c.drawRightString(455, y[0], rm(amt) + (" DR" if arah == "D" else " CR"))
        else:
            c.drawRightString(390 if arah == "D" else 470, y[0], rm(amt))
        c.drawRightString(555, y[0], rm(cetak_bal))
        y[0] -= 11 * len(ket) + 4
    ruang(2)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(cols[list(cols)[1]], y[0], {"A": "CLOSING BALANCE", "B": "Ending Balance", "C": "BAKI AKHIR"}[gaya])
    c.drawRightString(555, y[0], rm(bal))
    kaki()
    c.save()


def main():
    tx = list(csv.DictReader(open(sys.argv[1], encoding="utf-8-sig")))
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for akaun, rows in baris_akaun(tx).items():
        bank, gaya, no = ACCOUNTS[akaun]
        f = out / f"{akaun}_{NAMES[akaun].split()[0]}_{bank.split()[1]}.pdf"
        lukis(f, akaun, rows, bank, gaya, no, rosak=(akaun == "BA-004"))
        print(f.name, len(rows))


if __name__ == "__main__":
    main()
