"""Generate SYNTHETIC police reports (PDF in Malay, DOCX in English) and a transfer list (CSV) for testing.
All names, numbers and accounts are fictitious. Usage: python -I tools/make_synthetic_reports.py <output_dir>
"""
import csv
import sys
import zipfile
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

REPORT_MY = """LAPORAN POLIS (SINTETIK - DATA UJIAN SAHAJA)
No. Repot: SINTETIK/0001/26
Tarikh: 24/01/2026
Nama Pengadu: NURUL HUDA BINTI AHMAD
No. K/P: 900101-10-1234
No. Tel: 012-3456789

Kenyataan:
Pada 20/01/2026 saya telah dihubungi melalui WhatsApp oleh seorang lelaki yang dikenali sebagai DATO AZMAN menggunakan nombor 011-22334455 yang menawarkan pelaburan emas dengan pulangan 30 peratus sebulan.
Pada 22/01/2026 saya telah membuat pindahan wang sebanyak RM15,000.00 ke akaun BANK GARUDA 8812-7710-3302 atas nama CITRA LESTARI.
Selepas itu suspek tidak lagi dapat dihubungi. Saya membuat laporan ini untuk tindakan lanjut pihak polis."""

REPORT_EN = """POLICE REPORT (SYNTHETIC - TEST DATA ONLY)
Report No: SYNTHETIC/0002/26
Date: 25/01/2026
Name of complainant: LIM WEI JIE
NRIC: 880512-14-5678
Phone: 016-7788990

Statement:
On 21/01/2026 a man known as DATO AZMAN contacted me on Telegram from 011-22334455 offering a gold investment scheme.
On 23/01/2026 I transferred RM8,500.00 to BANK GARUDA account 8812-7710-3302 in the name of CITRA LESTARI.
On 24/01/2026 I was asked to pay a further RM4,000.00 to account 5140-9921-0101 in the name of ANDIKA PRATAMA but I refused.
I am making this report for further action."""

EDGES = [  # transfers obtained from a third party (no statements on file for these accounts)
    ("ORION HOLDING SDN BHD", "Company", "KAPPA TEKNOLOGI SERVIS SDN BHD", "Company", 1200000, "2026-01-22", "advisory fee"),
    ("KAPPA TEKNOLOGI SERVIS SDN BHD", "Company", "SARI WIBOWO", "Person", 300000, "2026-01-23", "consultancy"),
    ("KAPPA TEKNOLOGI SERVIS SDN BHD", "Company", "FAJAR NUGRAHA", "Person", 300000, "2026-01-23", "consultancy"),
    ("KAPPA TEKNOLOGI SERVIS SDN BHD", "Company", "NIA PERMATA", "Person", 300000, "2026-01-23", "consultancy"),
    ("SARI WIBOWO", "Person", "CASH WITHDRAWAL - SARI", "Cash", 280000, "2026-01-24", "cash"),
    ("ORION HOLDING SDN BHD", "Company", "ALPHA NUSANTARA SDN BHD", "Company", 450000, "2026-01-26", "loan repayment"),
]


RELATIONS = [  # company registry / KYC / OSINT style (Maltego export columns)
    ("ALPHA NUSANTARA SDN BHD", "Company", "director", "ANDIKA PRATAMA", "Person", "SSM-01", "Verified", "Company registry"),
    ("ALPHA NUSANTARA SDN BHD", "Company", "shareholder_55pct", "ANDIKA PRATAMA", "Person", "SSM-01", "Verified", "Company registry"),
    ("ALPHA NUSANTARA SDN BHD", "Company", "shareholder_15pct", "CITRA LESTARI", "Person", "SSM-01", "Verified", "Company registry"),
    ("BETA KONSULTAN UTAMA SDN BHD", "Company", "director", "BIMA SANTOSO", "Person", "SSM-02", "Verified", "Company registry"),
    ("BETA KONSULTAN UTAMA SDN BHD", "Company", "shareholder_70pct", "CITRA LESTARI", "Person", "SSM-02", "Verified", "Company registry"),
    ("BETA KONSULTAN UTAMA SDN BHD", "Company", "shareholder_30pct", "BIMA SANTOSO", "Person", "SSM-02", "Verified", "Company registry"),
    ("ALPHA NUSANTARA SDN BHD", "Company", "registered_at", "MENARA CAKRAWALA LEVEL 12, JALAN SULTAN ISMAIL, KUALA LUMPUR", "Location", "SSM-01", "Verified", "Registered office"),
    ("BETA KONSULTAN UTAMA SDN BHD", "Company", "registered_at", "MENARA CAKRAWALA LEVEL 12, JALAN SULTAN ISMAIL, KUALA LUMPUR", "Location", "SSM-02", "Verified", "Registered office"),
    ("GAMMA ADVISORY SDN BHD", "Company", "director", "RATNA DEWI", "Person", "SSM-03", "Verified", "Company registry"),
    ("GAMMA ADVISORY SDN BHD", "Company", "registered_at", "WISMA SENTRA LEVEL 8, JALAN TUN RAZAK, KUALA LUMPUR", "Location", "SSM-03", "Verified", "Registered office"),
    ("ORION HOLDING SDN BHD", "Company", "registered_at", "WISMA SENTRA LEVEL 8, JALAN TUN RAZAK, KUALA LUMPUR", "Location", "SSM-04", "Verified", "Registered office"),
    ("BETA KONSULTAN UTAMA SDN BHD", "Company", "uses_phone", "+60-3-5558810", "Phone Number", "OSINT-02", "Corroborated", "Invoice footer"),
    ("VENDOR X EQUIPMENT SDN BHD", "Company", "uses_phone", "+60-3-5558810", "Phone Number", "OSINT-03", "Corroborated", "Invoice footer"),
    ("ANDIKA PRATAMA", "Person", "spouse_of", "CITRA LESTARI", "Person", "KYC-01", "Verified", "KYC file"),
    ("CITRA LESTARI", "Person", "uses_phone", "+60-13-7778899", "Phone Number", "KYC-02", "Verified", "Bank KYC"),
    ("CITRA LESTARI", "Person", "lives_at", "NO 12 JALAN SS2/24, PETALING JAYA, SELANGOR", "Location", "KYC-02", "Verified", "Bank KYC"),
    ("ANDIKA PRATAMA", "Person", "lives_at", "NO 12 JALAN SS2/24, PETALING JAYA, SELANGOR", "Location", "KYC-01", "Verified", "Bank KYC"),
    ("BIMA SANTOSO", "Person", "lives_at", "JALAN MELAWATI 3, TAMAN MELAWATI, KUALA LUMPUR", "Location", "KYC-03", "Corroborated", "Utility bill"),
    ("DELTA RESOURCES SDN BHD", "Company", "registered_at", "JALAN SULTAN IDRIS SHAH, IPOH, PERAK", "Location", "SSM-05", "Verified", "Registered office"),
    ("KAPPA TEKNOLOGI SERVIS SDN BHD", "Company", "registered_at", "JALAN WONG AH FOOK, JOHOR BAHRU, JOHOR", "Location", "SSM-06", "Verified", "Registered office"),
    ("MEGA INFRASTRUKTUR BHD", "Company", "registered_at", "PRESINT 2, PUTRAJAYA", "Location", "SSM-07", "Verified", "Registered office"),
    ("VENDOR X EQUIPMENT SDN BHD", "Company", "registered_at", "JALAN KLANG LAMA, KUALA LUMPUR", "Location", "SSM-08", "Verified", "Registered office"),
    ("DIMAS ADITYA", "Person", "former_employee_of", "BETA KONSULTAN UTAMA SDN BHD", "Company", "OSINT-04", "Unverified", "Public profile"),
]
CDR = [  # phone call records (fictitious)
    ("011-22334455", "012-3456789", "2026-01-20 10:14:00", 420, "voice"),
    ("011-22334455", "016-7788990", "2026-01-21 15:02:00", 610, "voice"),
    ("011-22334455", "013-7778899", "2026-01-22 09:40:00", 95, "voice"),
    ("013-7778899", "011-22334455", "2026-01-22 16:05:00", 0, "sms"),
    ("011-22334455", "013-7778899", "2026-01-23 11:20:00", 130, "voice"),
    ("013-7778899", "011-22334455", "2026-01-23 18:45:00", 210, "voice"),
]


def pdf(path, text):
    c = canvas.Canvas(str(path), pagesize=A4)
    y = A4[1] - 60
    for para in text.split("\n"):
        for line in simpleSplit(para, "Helvetica", 10, A4[0] - 100) or [""]:
            c.setFont("Helvetica-Bold" if y > A4[1] - 75 else "Helvetica", 10)
            c.drawString(50, y, line)
            y -= 15
    c.save()


def docx(path, text):
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    body = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{esc(p)}</w:t></w:r></w:p>" for p in text.split("\n"))
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" '
                               'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                             f"<w:body>{body}</w:body></w:document>",
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    pdf(out / "REPORT_0001_NURUL_HUDA.pdf", REPORT_MY)
    docx(out / "REPORT_0002_LIM_WEI_JIE.docx", REPORT_EN)
    with open(out / "TRANSFER_LIST_third_party.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Source_Label", "Source_Type", "Target_Label", "Target_Type", "Amount", "Transaction_Date", "Narrative"])
        w.writerows(EDGES)
    with open(out / "RELATIONS_registry_osint.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Entity_1", "Entity_1_Type", "Relationship", "Entity_2", "Entity_2_Type", "Source", "Confidence", "Notes"])
        w.writerows(RELATIONS)
    with open(out / "CDR_phone_records.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["caller", "callee", "datetime", "duration_s", "type"])
        w.writerows(CDR)
    print("ok")


if __name__ == "__main__":
    main()
