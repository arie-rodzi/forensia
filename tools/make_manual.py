"""Build the FORENSIA calculation manual (English, Bahasa Melayu, Bahasa Indonesia) as PDFs.
Usage: python -X utf8 manage.py shell -c "exec(open('tools/make_manual.py').read())"
"""
import io
from xml.sax.saxutils import escape as X

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (BaseDocTemplate, Frame, NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

from investigations.report import _fonts

_fonts()
NAVY, TEAL, GREY = colors.HexColor("#0b1324"), colors.HexColor("#0ea5a4"), colors.HexColor("#64748b")
body = ParagraphStyle("b", fontName="DejaVu", fontSize=9.8, leading=14.2, spaceAfter=6, alignment=TA_JUSTIFY)
formula = ParagraphStyle("f", fontName="Serif-Italic", fontSize=10.5, leading=15, leftIndent=24, spaceBefore=2, spaceAfter=8,
                         textColor=NAVY, backColor=colors.HexColor("#f1f5f9"), borderPadding=(5, 6, 5, 6))
note = ParagraphStyle("n", parent=body, fontSize=8.8, leading=12, textColor=colors.HexColor("#334155"),
                      backColor=colors.HexColor("#fffbeb"), borderPadding=(5, 6, 5, 6), spaceBefore=4, spaceAfter=10)
h1 = ParagraphStyle("H1", fontName="Serif-Bold", fontSize=15, leading=19, textColor=NAVY, spaceBefore=4, spaceAfter=10)
h2 = ParagraphStyle("H2", fontName="Serif-Bold", fontSize=11.5, leading=15, textColor=NAVY, spaceBefore=10, spaceAfter=5)
cell = ParagraphStyle("c", fontName="DejaVu", fontSize=8, leading=10.4)
bul = ParagraphStyle("bu", parent=body, leftIndent=14, bulletIndent=3)

REFS = [
    "Blondel, V. D., Guillaume, J.-L., Lambiotte, R., & Lefebvre, E. (2008). Fast unfolding of communities in large networks. Journal of Statistical Mechanics, P10008.",
    "Brandes, U. (2001). A faster algorithm for betweenness centrality. Journal of Mathematical Sociology, 25(2), 163–177.",
    "Chen, C.-T. (2000). Extensions of the TOPSIS for group decision-making under fuzzy environment. Fuzzy Sets and Systems, 114(1), 1–9.",
    "Hwang, C.-L., & Yoon, K. (1981). Multiple Attribute Decision Making: Methods and Applications. Springer.",
    "Lima, R. S., Serrano, A. L. M., Imoniana, J. O., & Cupertino, C. M. (2022). Identifying financial patterns of money laundering with social network analysis: a Brazilian case study. Journal of Money Laundering Control, 25(1), 118–134.",
    "Page, L., Brin, S., Motwani, R., & Winograd, T. (1999). The PageRank citation ranking: Bringing order to the web. Stanford InfoLab.",
    "Zadeh, L. A. (1965). Fuzzy sets. Information and Control, 8(3), 338–353."]
S = []  # reset per language in build()
P = lambda t: S.append(Paragraph(t, body))
F = lambda t: S.append(Paragraph(t, formula))
N = lambda t: S.append(Paragraph(t, note))
H = lambda t, lvl=1: S.append(Paragraph(X(t), h1 if lvl == 1 else h2))
B = lambda items: S.extend(Paragraph(i, bul, bulletText="•") for i in items)


def T(header, rows, widths):
    k = 17 / sum(widths)
    data = [[Paragraph(f"<b>{X(h)}</b>", cell) for h in header]] + [[Paragraph(str(v), cell) for v in r] for r in rows]
    tb = Table(data, colWidths=[w * k * cm for w in widths], repeatRows=1)
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")), ("GRID", (0, 0), (-1, -1), .3, colors.HexColor("#cbd5e1")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")])]))
    S.extend([tb, Spacer(1, 8)])



def content_ms():
    H("Kandungan")
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle("t1", fontName="DejaVu-Bold", fontSize=10, leading=16),
                       ParagraphStyle("t2", fontName="DejaVu", fontSize=9, leading=13, leftIndent=14, textColor=GREY)]
    S.extend([toc, PageBreak()])

    H("1. Pengenalan")
    P("Manual ini menerangkan <b>bagaimana FORENSIA mengira</b> setiap angka yang dipaparkan dalam sistem dan dalam laporan pakar: "
      "semakan baki, padanan nama, nilai keyakinan μ, pengesanan corak, ukuran rangkaian, keutamaan fuzzy TOPSIS dan status elemen "
      "undang-undang. Setiap langkah disertakan <b>formula</b> dan <b>contoh pengiraan sebenar</b> daripada kes demo (data sintetik).")
    P("Aliran kerja sistem mengikut enam modul: <b>Trace</b> (baca dokumen dan aliran wang) → <b>Network</b> (graf dan entiti) → "
      "<b>Risk</b> (corak dan keutamaan) → <b>Audit</b> (penyesuaian penyata) → <b>Evidence</b> (ekshibit dan integriti) → "
      "<b>Legal</b> (peruntukan yang mungkin berkaitan).")
    N("<b>Prinsip penting.</b> Semua pengiraan adalah berasaskan peraturan yang telus (bukan AI kotak hitam), jadi setiap keputusan boleh "
      "diulang dan dijelaskan di mahkamah. Sistem <b>tidak membuat tuduhan</b>; ia hanya menunjukkan corak yang <i>selaras dengan</i> "
      "tipologi tertentu dan bukti yang masih perlu diperoleh.")

    H("2. Langkah 1 — Membaca penyata dan semakan baki berjalan")
    P("Setiap baris penyata bank dibaca (tarikh, keterangan, debit, kredit, baki). Ketepatan bacaan disemak dengan <b>baki berjalan</b>:")
    F("Baki jangkaan<sub>i</sub> = Baki<sub>i−1</sub> + Kredit<sub>i</sub> − Debit<sub>i</sub>")
    P("Jika baki jangkaan sama dengan baki yang tercetak (beza ≤ RM0.01), baris itu <b>disahkan</b>. Setiap baris diberi <b>skor data</b>:")
    T(["Keadaan baris", "Skor data"], [
        ["Baki sepadan dengan jangkaan", "1.00"],
        ["Tiada baki pada baris, tetapi disahkan oleh baris seterusnya (kumulatif)", "0.95"],
        ["Arah debit/kredit dibetulkan oleh semakan baki", "0.90"],
        ["Tiada baki tercetak pada baris", "0.80"],
        ["Baki tercetak salah, tetapi amaun disahkan oleh baris seterusnya", "0.70"],
        ["Arah debit/kredit tidak dapat dipastikan", "0.50"],
        ["Baki tidak sepadan (gagal semakan)", "0.30"]], [12, 3])
    H("Contoh pengiraan (penyata DELTA RESOURCES, ekshibit BA-004)", 2)
    T(["#", "Transaksi", "Debit", "Kredit", "Baki jangkaan", "Baki tercetak", "Keputusan"], [
        ["–", "Baki awal", "", "", "", "50,000.00", ""],
        ["1", "IBG CR BETA KONSULTAN", "", "2,500,000.00", "50,000 + 2,500,000 = 2,550,000.00", "2,550,000.00", "✓ 1.00"],
        ["2", "DUITNOW KAPPA TEKNOLOGI", "1,000,000.00", "", "2,550,000 − 1,000,000 = 1,550,000.00", "1,550,000.00", "✓ 1.00"],
        ["3", "DUITNOW CITRA LESTARI", "500,000.00", "", "1,550,000 − 500,000 = 1,050,000.00", "1,050,000.00", "✓ 1.00"],
        ["4", "DUITNOW ORION HOLDING", "300,000.00", "", "1,050,000 − 300,000 = 750,000.00", "751,000.00", "✗ beza 1,000"],
        ["5", "DUITNOW ALPHA NUSANTARA", "600,000.00", "", "750,000 − 600,000 = 150,000.00", "150,000.00", "✓ 1.00"]], [.5, 3.6, 2, 2, 4.4, 2.4, 1.8])
    P("Baris 5 sepadan dengan baki <b>jangkaan</b> baris 4 (750,000), bukan dengan baki yang tercetak (751,000). Maka sistem membuat kesimpulan "
      "bahawa <b>baki tercetak di baris 4 salah</b>, manakala amaunnya betul. Baris 4 diberi skor data <b>0.70</b>, dan baris 5 kekal 1.00.")

    H("3. Langkah 2 — Padanan nama entiti (resolusi entiti)")
    P("Bank sering memotong atau menulis nama secara berbeza. Nama dinormalkan dahulu (huruf besar, buang tanda baca, seragamkan "
      "akhiran seperti <i>Sdn. Bhd. → SDN BHD</i>, <i>Berhad → BHD</i>, <i>Binti/Bt → BINTI</i>), kemudian dibandingkan:")
    B(["Setiap perkataan penting dalam nama yang lebih pendek mesti wujud dalam nama yang lebih panjang (perkataan generik seperti SDN, BHD, BIN diabaikan).",
       "Perkataan terakhir boleh terpotong (contoh <i>SDN BH</i> = <i>SDN BHD</i>).",
       "Nombor dalam nama mesti sama tepat.",
       "Ejaan yang hampir sama dibenarkan untuk perkataan panjang (contoh <i>MUHAMMAD</i> ≈ <i>MOHAMMAD</i>).",
       "Jika syarat di atas tidak dipenuhi, skor dihadkan kepada maksimum 0.60 (tidak dipadankan)."])
    F("Skor padanan = keserupaan susunan token (0–1); nama terpotong pada had aksara bank → 0.95")
    T(["Nama dalam keterangan", "Nama entiti", "Skor", "Keputusan"], [
        ["BETA KONSULTAN UTAMA", "BETA KONSULTAN UTAMA SDN BHD", "0.950", "Dipadankan (dipotong bank)"],
        ["ORION HOLDING SDN BH", "ORION HOLDING SDN BHD", "0.976", "Dipadankan"],
        ["AHMAD BIN ALI", "AHMAD BIN ABU", "0.600", "Tidak dipadankan (ALI ≠ ABU)"]], [5, 5.5, 1.5, 5])
    P("Ambang: skor ≥ 0.85 → dipadankan; jika 0.85–0.92 entiti ditanda <b>“semak padanan”</b> untuk pengesahan manual. "
      "<b>Skor identiti</b> = skor padanan × 1.0 jika entiti mempunyai penyata sendiri, atau × 0.8 jika ia hanya dikenali daripada keterangan transaksi.")

    H("4. Langkah 3 — Nilai keyakinan μ (keahlian kabur)")
    P("Setiap pindahan wang menjadi satu <b>sisi berarah</b> dalam graf (pengirim → penerima, tarikh, amaun). Keyakinan sisi itu dinyatakan "
      "sebagai darjah keahlian kabur μ antara 0 dan 1 (Zadeh, 1965):")
    F("μ = skor data × skor identiti")
    T(["Sumber pindahan", "Skor data", "Skor identiti", "μ"], [
        ["Penyata disahkan baki; pihak lawan juga ada penyata", "1.00", "1.00", "1.00"],
        ["Penyata disahkan baki; pihak lawan dikenali daripada keterangan sahaja", "1.00", "0.80", "0.80"],
        ["Senarai pindahan (tiada semakan baki)", "0.80", "1.00", "0.80"],
        ["Dakwaan dalam laporan polis (belum disahkan)", "0.60", "1.00", "0.60"],
        ["Baris dengan baki tercetak salah (contoh Bahagian 2)", "0.70", "0.80", "0.56"]], [9, 2, 2.5, 1.5])
    H("Pengukuhan apabila disokong dua dokumen", 2)
    P("Jika pindahan yang sama (pengirim, penerima dan amaun sama; tarikh berbeza ≤ 2 hari, atau ≤ 3 hari jika melibatkan laporan polis) "
      "muncul dalam dua dokumen bebas, keyakinannya digabungkan dengan <b>jumlah kebarangkalian</b>:")
    F("μ<sub>gabung</sub> = 1 − (1 − μ<sub>1</sub>)(1 − μ<sub>2</sub>)")
    P("<b>Contoh:</b> pengadu NURUL HUDA mendakwa memindahkan RM15,000 kepada CITRA LESTARI (laporan polis, μ<sub>1</sub> = 0.60). "
      "Pindahan yang sama muncul dalam penyata Citra (μ<sub>2</sub> = 0.80, kerana pengirim hanya dikenali daripada keterangan). "
      "Maka μ = 1 − (1 − 0.60)(1 − 0.80) = 1 − 0.40 × 0.20 = <b>0.92</b>.")

    H("5. Langkah 4 — Pengesanan corak")
    P("Corak dikesan dengan peraturan tetap berikut. <b>Keyakinan sesuatu corak</b> ialah μ paling rendah antara pindahan yang membentuknya "
      "(prinsip konservatif). <b>Tahap</b>: Tinggi jika μ ≥ 0.85, Sederhana jika μ ≥ 0.60, Rendah jika kurang.")
    T(["Corak", "Peraturan pengesanan"], [
        ["Aktiviti salur terus (pass-through)", "≥ 80% daripada dana masuk disalur keluar dalam tetingkap W hari (lalai 3), dipadankan FIFO; dana masuk ≥ RM10,000"],
        ["Dana dihimpunkan daripada banyak sumber", "≥ 4 pengirim berbeza (Tinggi jika ≥ 5)"],
        ["Pindahan dipecahkan (smurfing)", "≥ 3 pindahan dari sumber sama dalam ≤ 2 hari, amaun berbeza ≤ 10%, kepada ≥ 2 penerima"],
        ["Tunai di bawah ambang laporan", "≥ 2 transaksi tunai dalam 7 hari bernilai antara 80% dan 100% ambang T (lalai RM25,000)"],
        ["Petunjuk akaun penama / keldai", "Individu dengan ≥ 2 sumber, dan menyalurkan ≥ 80% dana atau mengeluarkan ≥ 50% secara tunai"],
        ["Aliran pusingan", "Kitaran ≤ 6 lompatan yang tarikhnya tidak menurun, kembali ke asal dalam ≤ 60 hari"],
        ["Rantaian berlapis (pelapisan)", "Laluan ≥ 3 lompatan mengikut urutan masa dari 3 sumber terbesar ke individu atau tunai"],
        ["Pengeluaran tunai pantas", "Kredit ≥ RM50,000 diikuti pengeluaran tunai ≥ 50% daripadanya dalam ≤ 2 hari"],
        ["Akaun disebut dalam beberapa laporan polis", "Akaun yang sama dinamakan penerima dalam ≥ 2 laporan berasingan"],
        ["Laporan disokong penyata", "Pindahan dalam laporan polis yang juga muncul dalam penyata (μ dikuatkan)"],
        ["Transaksi pihak berkaitan", "Dua pihak yang berurus niaga dihubungkan oleh ≤ 3 pautan bukan kewangan (pemilikan, keluarga, alamat, telefon)"],
        ["Kaitan orang dalam laporan dengan pemegang akaun penerima", "Dihubungkan oleh ≤ 4 pautan (contoh: telefon → panggilan → telefon → pemilik)"],
        ["Pengenal dikongsi", "No. KP, telefon atau akaun yang sama pada ≥ 2 entiti berbeza"]], [5, 12])
    H("Contoh: aktiviti salur terus (BETA KONSULTAN UTAMA)", 2)
    P("Beta menerima RM7,200,000 pada 16/01/2026. Dalam tempoh ≤ 3 hari, Beta menghantar keluar kepada 4 pihak; dengan padanan FIFO, "
      "RM7,100,000 dipadankan dengan dana masuk itu. Nisbah = 7,100,000 / 7,200,000 = <b>98%</b> ≥ 80%, jadi corak dikesan. Semua pindahan "
      "terlibat mempunyai μ = 1.0, maka keyakinan corak μ = min(1.0, …) = <b>1.0</b> dan tahapnya <b>Tinggi</b>.")

    H("6. Langkah 5 — Ukuran rangkaian")
    H("Nisbah salur terus", 2)
    F("Nisbah salur terus = jumlah keluar / jumlah masuk")
    H("Kepusatan antara kabur", 2)
    P("Kepusatan antara atau <i>betweenness centrality</i> (Brandes, 2001) mengukur berapa kerap sesuatu entiti berada di laluan terpendek antara pasangan entiti lain, "
      "iaitu peranannya sebagai <b>perantara</b>. FORENSIA memberi kos kepada setiap sisi berdasarkan keyakinannya:")
    F("kos(sisi) = 0.001 − ln μ        (μ = 1 → kos 0.001;  μ = 0.5 → kos 0.694)")
    P("Oleh itu laluan yang paling boleh dipercayai (hasil darab μ paling tinggi) menjadi laluan terpendek. Graf adalah <b>berarah</b>: wang "
      "mesti benar-benar mengalir masuk dan keluar melalui entiti itu. <b>Contoh:</b> CITRA LESTARI menerima wang daripada 7 pihak tetapi "
      "tidak menghantar keluar; kepusatan antara kaburnya ialah <b>0</b> (bukan perantara). Analisis SNA klasik tanpa arah memberinya 0.348 dan "
      "tersalah menganggapnya perantara kedua terpenting. ALPHA NUSANTARA mendapat nilai tertinggi, <b>0.184</b>.")
    N("Untuk graf yang sangat besar (> 1,500 entiti), kepusatan antara dianggar dengan sampel 120 nod sumber (kaedah Brandes–Pich) supaya pengiraan siap dalam masa munasabah.")
    H("PageRank dan komuniti", 2)
    P("PageRank (Page et al., 1999) mengukur kepentingan keseluruhan entiti dengan pemberat <b>amaun × μ</b>. Komuniti dikesan dengan "
      "kaedah Louvain (Blondel et al., 2008) pada gabungan rangkaian wang dan hubungan.")

    H("7. Langkah 6 — Keutamaan semakan (fuzzy TOPSIS)")
    P("Modul <b>Risk</b> menyusun entiti mengikut keutamaan untuk disemak menggunakan fuzzy TOPSIS (Chen, 2000). Lapan kriteria digunakan, "
      "dan semuanya jenis <i>manfaat</i> (nilai lebih tinggi = lebih perlu disemak):")
    T(["Kriteria", "Cara kiraan", "Kepentingan lalai"], [
        ["Keterukan corak", "Σ (wajaran tahap × μ) bagi semua corak yang melibatkan entiti; Tinggi = 3, Sederhana = 2, Rendah = 1", "Sangat tinggi"],
        ["Kepusatan antara kabur", "Seperti Bahagian 6", "Tinggi"],
        ["Nisbah salur terus", "Keluar / masuk, maksimum 1", "Tinggi"],
        ["Volum wang", "log₁₀(1 + masuk + keluar)", "Sederhana"],
        ["Sumber berbeza", "Bilangan pengirim berbeza", "Sederhana"],
        ["Disebut dalam laporan polis", "Bilangan kali dinamakan dalam laporan polis (sebagai penerima atau orang yang dinamakan)", "Sangat tinggi"],
        ["Nisbah pengeluaran tunai", "Tunai keluar / masuk, maksimum 1", "Sederhana"],
        ["Hubungan tersembunyi", "Bilangan pautan bukan kewangan", "Sederhana"]], [4, 9, 3])
    P("Kepentingan linguistik ditukar kepada nombor kabur segi tiga (l, m, u):")
    T(["Linguistik", "Sangat rendah", "Rendah", "Sederhana", "Tinggi", "Sangat tinggi"],
      [["(l, m, u)", "(0, 0, 0.25)", "(0, 0.25, 0.5)", "(0.25, 0.5, 0.75)", "(0.5, 0.75, 1)", "(0.75, 1, 1)"]], [2.5, 2.5, 2.5, 2.5, 2.5, 2.5])
    H("Langkah pengiraan", 2)
    F("(1)  r<sub>ij</sub> = x<sub>ij</sub> / √(Σ<sub>i</sub> x<sub>ij</sub>²)        (penormalan vektor)")
    F("(2)  ṽ<sub>ij</sub> = r<sub>ij</sub> × (l<sub>j</sub>, m<sub>j</sub>, u<sub>j</sub>)        (matriks berwajaran kabur)")
    F("(3)  A⁺<sub>j</sub> = max<sub>i</sub> u(ṽ<sub>ij</sub>),   A⁻<sub>j</sub> = min<sub>i</sub> l(ṽ<sub>ij</sub>)        (penyelesaian unggul positif dan negatif)")
    F("(4)  d(ṽ, a) = √{ [(l − a)² + (m − a)² + (u − a)²] / 3 }        (jarak bucu)")
    F("(5)  d⁺<sub>i</sub> = Σ<sub>j</sub> d(ṽ<sub>ij</sub>, A⁺<sub>j</sub>),   d⁻<sub>i</sub> = Σ<sub>j</sub> d(ṽ<sub>ij</sub>, A⁻<sub>j</sub>),   CC<sub>i</sub> = d⁻<sub>i</sub> / (d⁺<sub>i</sub> + d⁻<sub>i</sub>)")
    H("Contoh separa: ALPHA NUSANTARA (22 entiti dinilai)", 2)
    T(["Kriteria", "x (Alpha)", "√Σx²", "r", "Wajaran", "ṽ = r × (l, m, u)"], [
        ["Keterukan corak", "34.04", "72.665", "0.468", "Sangat tinggi", "(0.351, 0.468, 0.468)"],
        ["Kepusatan antara kabur", "0.184", "0.242", "0.761", "Tinggi", "(0.380, 0.571, 0.761)"],
        ["Nisbah salur terus", "0.904", "2.515", "0.359", "Tinggi", "(0.180, 0.270, 0.359)"],
        ["Disebut laporan polis", "0", "3.000", "0.000", "Sangat tinggi", "(0, 0, 0)"]], [3.6, 1.8, 1.8, 1.5, 2.4, 4.2])
    P("Pengiraan yang sama dibuat bagi kesemua 8 kriteria dan 22 entiti. Hasilnya, ALPHA NUSANTARA mendapat <b>CC = 0.451</b> (Keutamaan 1), "
      "ANDIKA PRATAMA 0.401 dan CITRA LESTARI 0.386 (Keutamaan 2). Tahap: <b>Keutamaan 1</b> jika CC ≥ 0.45, <b>Keutamaan 2</b> jika 0.30–0.45, "
      "<b>Keutamaan 3</b> jika kurang. Penganalisis boleh menukar kepentingan mana-mana kriteria dan menekan <i>Recalculate</i> untuk melihat "
      "sejauh mana susunan berubah (analisis sensitiviti).")
    N("Skor keutamaan hanya menunjukkan entiti mana yang rekodnya wajar disemak dahulu. Ia <b>bukan</b> dapatan terhadap entiti tersebut.")

    H("8. Langkah 7 — Status elemen undang-undang")
    P("Bagi setiap peruntukan undang-undang yang mungkin berkaitan, sistem menyenaraikan elemen yang perlu dibuktikan dan corak yang menyokong "
      "setiap elemen (contoh: elemen <i>“dana ialah hasil aktiviti haram”</i> disokong oleh corak <i>akaun disebut dalam beberapa laporan polis</i> "
      "dan <i>laporan disokong penyata</i>).")
    T(["Status", "Syarat"], [["Ditunjukkan oleh rekod", "Sekurang-kurangnya satu corak sokongan dengan μ ≥ 0.85"],
                             ["Ditunjukkan sebahagian", "Ada corak sokongan, tetapi semuanya μ < 0.85"],
                             ["Belum dibuktikan", "Tiada corak sokongan dalam rekod"]], [5, 12])
    F("Peratus elemen ditunjukkan = (bilangan ‘ditunjukkan’ + 0.5 × bilangan ‘sebahagian’) / jumlah elemen")

    H("9. Audit, bukti dan cap jari laporan")
    B(["<b>Penyesuaian penyata (Audit):</b> baki akhir dikira = baki awal + jumlah kredit − jumlah debit, dibandingkan dengan baki akhir yang tercetak; perbezaan dipaparkan.",
       "<b>Integriti ekshibit (Evidence):</b> setiap fail dicap dengan SHA-256 semasa dimuat naik. Butang <i>Verify integrity</i> mengira semula cap itu; jika sama, fail tidak berubah.",
       "<b>Cap jari laporan:</b> SHA-256 bagi senarai dapatan (kod corak, μ, fakta) dan cap semua ekshibit. Jika data atau dapatan berubah, cap jari laporan turut berubah."])

    H("10. Had dan tafsiran")
    B(["Analisis terhad kepada dokumen yang dimuat naik; akaun tanpa penyata hanya diketahui melalui rekod pihak lawan.",
       "Padanan nama bersifat kabur; padanan yang ditanda “semak” perlu disahkan dengan rekod KYC.",
       "Laporan polis ialah keterangan pengadu dan bermula dengan keyakinan lebih rendah (μ = 0.60) sehingga disokong rekod kewangan.",
       "Corak menggambarkan tingkah laku transaksi; penjelasan yang sah mungkin wujud. Sistem tidak membuat kesimpulan tentang kesalahan, pengetahuan atau niat mana-mana orang."])

    H("Rujukan")
    for i, r in enumerate(REFS, 1):
        S.append(Paragraph(f"[{i}] {X(r)}", ParagraphStyle("r", parent=body, fontSize=8.8, leading=12, leftIndent=18, firstLineIndent=-18)))


def content_en():
    H("Contents")
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle("t1", fontName="DejaVu-Bold", fontSize=10, leading=16),
                       ParagraphStyle("t2", fontName="DejaVu", fontSize=9, leading=13, leftIndent=14, textColor=GREY)]
    S.extend([toc, PageBreak()])

    H("1. Introduction")
    P("This manual explains <b>how FORENSIA calculates</b> every figure shown in the system and in the expert report: balance "
      "verification, name matching, the confidence value μ, pattern detection, network measures, fuzzy TOPSIS priorities and the "
      "status of legal elements. Each step is given with its <b>formula</b> and a <b>worked example</b> from the demo case (synthetic data).")
    P("The workflow follows six modules: <b>Trace</b> (read documents and money flows) → <b>Network</b> (graph and entities) → "
      "<b>Risk</b> (patterns and priorities) → <b>Audit</b> (statement reconciliation) → <b>Evidence</b> (exhibits and integrity) → "
      "<b>Legal</b> (potentially relevant provisions).")
    N("<b>Key principle.</b> All calculations are transparent rules (not black-box AI), so every result can be reproduced and explained in "
      "court. The system <b>makes no accusation</b>; it only shows patterns that are <i>consistent with</i> known typologies and the evidence "
      "that remains to be obtained.")

    H("2. Step 1 — Reading statements and running-balance verification")
    P("Every bank statement row is read (date, description, debit, credit, balance). The reading is verified with the <b>running balance</b>:")
    F("Expected balance<sub>i</sub> = Balance<sub>i−1</sub> + Credit<sub>i</sub> − Debit<sub>i</sub>")
    P("If the expected balance equals the printed balance (difference ≤ RM0.01) the row is <b>verified</b>. Each row receives a <b>data score</b>:")
    T(["Row condition", "Data score"], [
        ["Balance matches the expected balance", "1.00"],
        ["No balance printed, but confirmed by a later row (cumulatively)", "0.95"],
        ["Debit/credit direction corrected by the balance check", "0.90"],
        ["No balance printed on the row", "0.80"],
        ["Printed balance wrong, but the amount is confirmed by the next row", "0.70"],
        ["Debit/credit direction cannot be determined", "0.50"],
        ["Balance does not match (check failed)", "0.30"]], [12, 3])
    H("Worked example (DELTA RESOURCES statement, exhibit BA-004)", 2)
    T(["#", "Transaction", "Debit", "Credit", "Expected balance", "Printed balance", "Result"], [
        ["–", "Opening balance", "", "", "", "50,000.00", ""],
        ["1", "IBG CR BETA KONSULTAN", "", "2,500,000.00", "50,000 + 2,500,000 = 2,550,000.00", "2,550,000.00", "✓ 1.00"],
        ["2", "DUITNOW KAPPA TEKNOLOGI", "1,000,000.00", "", "2,550,000 − 1,000,000 = 1,550,000.00", "1,550,000.00", "✓ 1.00"],
        ["3", "DUITNOW CITRA LESTARI", "500,000.00", "", "1,550,000 − 500,000 = 1,050,000.00", "1,050,000.00", "✓ 1.00"],
        ["4", "DUITNOW ORION HOLDING", "300,000.00", "", "1,050,000 − 300,000 = 750,000.00", "751,000.00", "✗ diff. 1,000"],
        ["5", "DUITNOW ALPHA NUSANTARA", "600,000.00", "", "750,000 − 600,000 = 150,000.00", "150,000.00", "✓ 1.00"]], [.5, 3.6, 2, 2, 4.4, 2.4, 1.8])
    P("Row 5 agrees with the <b>expected</b> balance of row 4 (750,000), not with its printed balance (751,000). The system therefore concludes "
      "that the <b>printed balance of row 4 is wrong</b> while its amount is correct. Row 4 receives a data score of <b>0.70</b>; row 5 stays at 1.00.")

    H("3. Step 2 — Entity name matching (entity resolution)")
    P("Banks often truncate or vary names. Names are first normalised (upper case, punctuation removed, suffixes standardised such as "
      "<i>Sdn. Bhd. → SDN BHD</i>, <i>Berhad → BHD</i>, <i>Binti/Bt → BINTI</i>) and then compared:")
    B(["Every distinctive word of the shorter name must appear in the longer name (generic words such as SDN, BHD, BIN are ignored).",
       "The last word may be truncated (e.g. <i>SDN BH</i> = <i>SDN BHD</i>).",
       "Numbers in names must match exactly.",
       "Close spellings are accepted for long words (e.g. <i>MUHAMMAD</i> ≈ <i>MOHAMMAD</i>).",
       "If these conditions fail, the score is capped at 0.60 (no match)."])
    F("Match score = token-sort similarity (0–1); name truncated at the bank's field length → 0.95")
    T(["Name in description", "Entity name", "Score", "Result"], [
        ["BETA KONSULTAN UTAMA", "BETA KONSULTAN UTAMA SDN BHD", "0.950", "Matched (truncated by bank)"],
        ["ORION HOLDING SDN BH", "ORION HOLDING SDN BHD", "0.976", "Matched"],
        ["AHMAD BIN ALI", "AHMAD BIN ABU", "0.600", "Not matched (ALI ≠ ABU)"]], [5, 5.5, 1.5, 5])
    P("Thresholds: score ≥ 0.85 → matched; between 0.85 and 0.92 the entity is flagged <b>“review match”</b> for manual confirmation. "
      "<b>Identity score</b> = match score × 1.0 if the entity has its own statement, or × 0.8 if it is known only from transaction descriptions.")

    H("4. Step 3 — The confidence value μ (fuzzy membership)")
    P("Each money transfer becomes a <b>directed edge</b> in the graph (sender → receiver, date, amount). Its credibility is expressed as a "
      "fuzzy membership degree μ between 0 and 1 (Zadeh, 1965):")
    F("μ = data score × identity score")
    T(["Source of the transfer", "Data score", "Identity score", "μ"], [
        ["Balance-verified statement; counterparty also has a statement", "1.00", "1.00", "1.00"],
        ["Balance-verified statement; counterparty known only from the description", "1.00", "0.80", "0.80"],
        ["Transfer list (no balance check)", "0.80", "1.00", "0.80"],
        ["Claim in a police report (not yet verified)", "0.60", "1.00", "0.60"],
        ["Row with a wrongly printed balance (example in Section 2)", "0.70", "0.80", "0.56"]], [9, 2, 2.5, 1.5])
    H("Reinforcement when two documents agree", 2)
    P("If the same transfer (same sender, receiver and amount; dates within 2 days, or 3 days when a police report is involved) appears in "
      "two independent documents, the confidences are combined with the <b>probabilistic sum</b>:")
    F("μ<sub>combined</sub> = 1 − (1 − μ<sub>1</sub>)(1 − μ<sub>2</sub>)")
    P("<b>Example:</b> complainant NURUL HUDA states she transferred RM15,000 to CITRA LESTARI (police report, μ<sub>1</sub> = 0.60). "
      "The same transfer appears in Citra's statement (μ<sub>2</sub> = 0.80, because the sender is known only from the description). "
      "Hence μ = 1 − (1 − 0.60)(1 − 0.80) = 1 − 0.40 × 0.20 = <b>0.92</b>.")

    H("5. Step 4 — Pattern detection")
    P("Patterns are detected with the fixed rules below. The <b>confidence of a pattern</b> is the lowest μ among the transfers that form it "
      "(conservative principle). <b>Level</b>: High if μ ≥ 0.85, Medium if μ ≥ 0.60, Low otherwise.")
    T(["Pattern", "Detection rule"], [
        ["Pass-through activity", "≥ 80% of incoming funds forwarded within a window of W days (default 3), FIFO-matched; incoming ≥ RM10,000"],
        ["Funds pooled from many sources", "≥ 4 distinct senders (High if ≥ 5)"],
        ["Split transfers (smurfing indicator)", "≥ 3 transfers from one source within ≤ 2 days, amounts within 10%, to ≥ 2 recipients"],
        ["Cash just below the reporting threshold", "≥ 2 cash transactions within 7 days valued between 80% and 100% of threshold T (default RM25,000)"],
        ["Nominee / mule-account indicators", "A person with ≥ 2 sources who forwards ≥ 80% of the funds or withdraws ≥ 50% in cash"],
        ["Circular flow", "A cycle of ≤ 6 hops with non-decreasing dates, returning to the origin within ≤ 60 days"],
        ["Multi-layer transfer chain (layering indicator)", "A time-respecting path of ≥ 3 hops from the 3 largest sources to a person or cash"],
        ["Rapid cash withdrawal after credit", "A credit ≥ RM50,000 followed by cash withdrawals of ≥ 50% of it within ≤ 2 days"],
        ["Account named in several police reports", "The same account named as recipient in ≥ 2 separate reports"],
        ["Police report corroborated by statement", "A transfer in a police report that also appears in a statement (μ reinforced)"],
        ["Related-party transactions", "Two transacting parties connected by ≤ 3 non-financial links (ownership, family, address, phone)"],
        ["Link between a person named in a report and a recipient account holder", "Connected by ≤ 4 links (e.g. phone → calls → phone → owner)"],
        ["Shared identifier", "The same IC, phone or account number on ≥ 2 different entities"]], [5, 12])
    H("Example: pass-through activity (BETA KONSULTAN UTAMA)", 2)
    P("Beta received RM7,200,000 on 16/01/2026. Within ≤ 3 days Beta sent funds to 4 parties; with FIFO matching, RM7,100,000 is matched to "
      "that credit. Ratio = 7,100,000 / 7,200,000 = <b>98%</b> ≥ 80%, so the pattern is detected. All transfers involved have μ = 1.0, so the "
      "pattern confidence is μ = min(1.0, …) = <b>1.0</b> and its level is <b>High</b>.")

    H("6. Step 5 — Network measures")
    H("Pass-through ratio", 2)
    F("Pass-through ratio = total outflow / total inflow")
    H("Fuzzy betweenness", 2)
    P("Betweenness centrality (Brandes, 2001) measures how often an entity lies on the shortest paths between other pairs of entities, i.e. its "
      "role as an <b>intermediary</b>. FORENSIA gives each edge a cost based on its confidence:")
    F("cost(edge) = 0.001 − ln μ        (μ = 1 → cost 0.001;  μ = 0.5 → cost 0.694)")
    P("The most credible paths (highest product of μ) therefore become the shortest paths. The graph is <b>directed</b>: money must actually "
      "flow in and out through the entity. <b>Example:</b> CITRA LESTARI receives money from 7 parties but sends none out; her fuzzy betweenness "
      "is <b>0</b> (not an intermediary). Classical undirected SNA gives her 0.348 and wrongly ranks her as the second most important broker. "
      "ALPHA NUSANTARA has the highest value, <b>0.184</b>.")
    N("For very large graphs (> 1,500 entities) betweenness is estimated from a sample of 120 source nodes (Brandes–Pich method) so that the computation finishes in reasonable time.")
    H("PageRank and communities", 2)
    P("PageRank (Page et al., 1999) measures the overall importance of an entity with weights <b>amount × μ</b>. Communities are detected with "
      "the Louvain method (Blondel et al., 2008) on the combined money and relationship network.")

    H("7. Step 6 — Review priorities (fuzzy TOPSIS)")
    P("The <b>Risk</b> module ranks entities for review using fuzzy TOPSIS (Chen, 2000). Eight criteria are used, all of the <i>benefit</i> type "
      "(a higher value means the records warrant earlier review):")
    T(["Criterion", "How it is computed", "Default importance"], [
        ["Pattern severity", "Σ (level weight × μ) over all patterns involving the entity; High = 3, Medium = 2, Low = 1", "Very high"],
        ["Fuzzy betweenness", "As in Section 6", "High"],
        ["Pass-through ratio", "Outflow / inflow, capped at 1", "High"],
        ["Money volume", "log₁₀(1 + inflow + outflow)", "Medium"],
        ["Distinct sources", "Number of distinct senders", "Medium"],
        ["Police-report mentions", "Number of times named in police reports (as recipient or other named person)", "Very high"],
        ["Cash-out ratio", "Cash out / inflow, capped at 1", "Medium"],
        ["Hidden relationships", "Number of non-financial links", "Medium"]], [4, 9, 3])
    P("Linguistic importance is converted into triangular fuzzy numbers (l, m, u):")
    T(["Linguistic", "Very low", "Low", "Medium", "High", "Very high"],
      [["(l, m, u)", "(0, 0, 0.25)", "(0, 0.25, 0.5)", "(0.25, 0.5, 0.75)", "(0.5, 0.75, 1)", "(0.75, 1, 1)"]], [2.5, 2.5, 2.5, 2.5, 2.5, 2.5])
    H("Computation steps", 2)
    F("(1)  r<sub>ij</sub> = x<sub>ij</sub> / √(Σ<sub>i</sub> x<sub>ij</sub>²)        (vector normalisation)")
    F("(2)  ṽ<sub>ij</sub> = r<sub>ij</sub> × (l<sub>j</sub>, m<sub>j</sub>, u<sub>j</sub>)        (weighted fuzzy matrix)")
    F("(3)  A⁺<sub>j</sub> = max<sub>i</sub> u(ṽ<sub>ij</sub>),   A⁻<sub>j</sub> = min<sub>i</sub> l(ṽ<sub>ij</sub>)        (positive and negative ideal solutions)")
    F("(4)  d(ṽ, a) = √{ [(l − a)² + (m − a)² + (u − a)²] / 3 }        (vertex distance)")
    F("(5)  d⁺<sub>i</sub> = Σ<sub>j</sub> d(ṽ<sub>ij</sub>, A⁺<sub>j</sub>),   d⁻<sub>i</sub> = Σ<sub>j</sub> d(ṽ<sub>ij</sub>, A⁻<sub>j</sub>),   CC<sub>i</sub> = d⁻<sub>i</sub> / (d⁺<sub>i</sub> + d⁻<sub>i</sub>)")
    H("Partial example: ALPHA NUSANTARA (22 entities assessed)", 2)
    T(["Criterion", "x (Alpha)", "√Σx²", "r", "Weight", "ṽ = r × (l, m, u)"], [
        ["Pattern severity", "34.04", "72.665", "0.468", "Very high", "(0.351, 0.468, 0.468)"],
        ["Fuzzy betweenness", "0.184", "0.242", "0.761", "High", "(0.380, 0.571, 0.761)"],
        ["Pass-through ratio", "0.904", "2.515", "0.359", "High", "(0.180, 0.270, 0.359)"],
        ["Police-report mentions", "0", "3.000", "0.000", "Very high", "(0, 0, 0)"]], [3.6, 1.8, 1.8, 1.5, 2.4, 4.2])
    P("The same computation is carried out for all 8 criteria and 22 entities. ALPHA NUSANTARA obtains <b>CC = 0.451</b> (Priority 1); "
      "ANDIKA PRATAMA 0.401 and CITRA LESTARI 0.386 (Priority 2). Tiers: <b>Priority 1</b> if CC ≥ 0.45, <b>Priority 2</b> if 0.30–0.45, "
      "<b>Priority 3</b> otherwise. The analyst can change the importance of any criterion and press <i>Recalculate</i> to see how much the "
      "ranking changes (sensitivity analysis).")
    N("The priority score only indicates whose records warrant earlier review. It is <b>not</b> a finding against the entity.")

    H("8. Step 7 — Status of legal elements")
    P("For each potentially relevant provision the system lists the elements to be proved and the patterns that support each element "
      "(e.g. the element <i>“funds are proceeds of an unlawful activity”</i> is supported by the patterns <i>account named in several police "
      "reports</i> and <i>police report corroborated by statement</i>).")
    T(["Status", "Condition"], [["Indicated by the records", "At least one supporting pattern with μ ≥ 0.85"],
                                ["Partly indicated", "Supporting patterns exist, but all have μ < 0.85"],
                                ["Not yet established", "No supporting pattern in the records"]], [5, 12])
    F("Share of elements indicated = (number ‘indicated’ + 0.5 × number ‘partly’) / total number of elements")

    H("9. Audit, evidence and report fingerprint")
    B(["<b>Statement reconciliation (Audit):</b> computed closing balance = opening balance + total credits − total debits, compared with the printed closing balance; any difference is shown.",
       "<b>Exhibit integrity (Evidence):</b> each file is fingerprinted with SHA-256 on upload. <i>Verify integrity</i> recomputes the fingerprint; if it is identical, the file has not changed.",
       "<b>Report fingerprint:</b> SHA-256 of the list of findings (pattern code, μ, fact) and of all exhibit fingerprints. If the data or the findings change, the report fingerprint changes too."])

    H("10. Limitations and interpretation")
    B(["The analysis is limited to the uploaded documents; accounts without a statement are known only from the counterpart's records.",
       "Name matching is fuzzy; matches flagged “review” must be confirmed with KYC records.",
       "A police report is a complainant's account and starts with a lower confidence (μ = 0.60) until corroborated by financial records.",
       "Patterns describe transaction behaviour; legitimate explanations may exist. The system draws no conclusion as to the guilt, knowledge or intention of any person."])

    H("References")
    for i, r in enumerate(REFS, 1):
        S.append(Paragraph(f"[{i}] {X(r)}", ParagraphStyle("r", parent=body, fontSize=8.8, leading=12, leftIndent=18, firstLineIndent=-18)))


def content_id():
    H("Daftar Isi")
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle("t1", fontName="DejaVu-Bold", fontSize=10, leading=16),
                       ParagraphStyle("t2", fontName="DejaVu", fontSize=9, leading=13, leftIndent=14, textColor=GREY)]
    S.extend([toc, PageBreak()])

    H("1. Pendahuluan")
    P("Manual ini menjelaskan <b>bagaimana FORENSIA menghitung</b> setiap angka yang ditampilkan dalam sistem dan dalam laporan ahli: "
      "verifikasi saldo, pencocokan nama, nilai keyakinan μ, deteksi pola, ukuran jaringan, prioritas fuzzy TOPSIS, dan status unsur "
      "hukum. Setiap langkah disertai <b>rumus</b> dan <b>contoh perhitungan nyata</b> dari kasus demo (data sintetis).")
    P("Alur kerja sistem mengikuti enam modul: <b>Trace</b> (membaca dokumen dan aliran dana) → <b>Network</b> (grafik dan entitas) → "
      "<b>Risk</b> (pola dan prioritas) → <b>Audit</b> (rekonsiliasi rekening koran) → <b>Evidence</b> (barang bukti dan integritas) → "
      "<b>Legal</b> (ketentuan yang mungkin relevan).")
    N("<b>Prinsip utama.</b> Seluruh perhitungan berbasis aturan yang transparan (bukan AI kotak hitam), sehingga setiap hasil dapat diulang "
      "dan dijelaskan di pengadilan. Sistem <b>tidak menuduh</b>; sistem hanya menunjukkan pola yang <i>konsisten dengan</i> tipologi tertentu "
      "dan bukti yang masih perlu diperoleh.")

    H("2. Langkah 1 — Membaca rekening koran dan verifikasi saldo berjalan")
    P("Setiap baris rekening koran dibaca (tanggal, keterangan, debit, kredit, saldo). Ketepatan pembacaan diverifikasi dengan <b>saldo berjalan</b>:")
    F("Saldo harapan<sub>i</sub> = Saldo<sub>i−1</sub> + Kredit<sub>i</sub> − Debit<sub>i</sub>")
    P("Jika saldo harapan sama dengan saldo tercetak (selisih ≤ RM0,01), baris tersebut <b>terverifikasi</b>. Setiap baris diberi <b>skor data</b>:")
    T(["Kondisi baris", "Skor data"], [
        ["Saldo cocok dengan saldo harapan", "1,00"],
        ["Tidak ada saldo tercetak, tetapi dikonfirmasi oleh baris berikutnya (kumulatif)", "0,95"],
        ["Arah debit/kredit dikoreksi oleh verifikasi saldo", "0,90"],
        ["Tidak ada saldo tercetak pada baris", "0,80"],
        ["Saldo tercetak salah, tetapi jumlahnya dikonfirmasi oleh baris berikutnya", "0,70"],
        ["Arah debit/kredit tidak dapat dipastikan", "0,50"],
        ["Saldo tidak cocok (verifikasi gagal)", "0,30"]], [12, 3])
    H("Contoh perhitungan (rekening koran DELTA RESOURCES, barang bukti BA-004)", 2)
    T(["#", "Transaksi", "Debit", "Kredit", "Saldo harapan", "Saldo tercetak", "Hasil"], [
        ["–", "Saldo awal", "", "", "", "50.000,00", ""],
        ["1", "IBG CR BETA KONSULTAN", "", "2.500.000,00", "50.000 + 2.500.000 = 2.550.000,00", "2.550.000,00", "✓ 1,00"],
        ["2", "DUITNOW KAPPA TEKNOLOGI", "1.000.000,00", "", "2.550.000 − 1.000.000 = 1.550.000,00", "1.550.000,00", "✓ 1,00"],
        ["3", "DUITNOW CITRA LESTARI", "500.000,00", "", "1.550.000 − 500.000 = 1.050.000,00", "1.050.000,00", "✓ 1,00"],
        ["4", "DUITNOW ORION HOLDING", "300.000,00", "", "1.050.000 − 300.000 = 750.000,00", "751.000,00", "✗ selisih 1.000"],
        ["5", "DUITNOW ALPHA NUSANTARA", "600.000,00", "", "750.000 − 600.000 = 150.000,00", "150.000,00", "✓ 1,00"]], [.5, 3.6, 2, 2, 4.4, 2.4, 1.8])
    P("Baris 5 cocok dengan saldo <b>harapan</b> baris 4 (750.000), bukan dengan saldo tercetaknya (751.000). Maka sistem menyimpulkan "
      "bahwa <b>saldo tercetak pada baris 4 salah</b>, sedangkan jumlahnya benar. Baris 4 diberi skor data <b>0,70</b>, dan baris 5 tetap 1,00.")

    H("3. Langkah 2 — Pencocokan nama entitas (resolusi entitas)")
    P("Bank sering memotong atau menulis nama secara berbeda. Nama dinormalisasi terlebih dahulu (huruf kapital, tanda baca dihapus, akhiran "
      "diseragamkan seperti <i>Sdn. Bhd. → SDN BHD</i>, <i>Berhad → BHD</i>, <i>Binti/Bt → BINTI</i>), lalu dibandingkan:")
    B(["Setiap kata penting pada nama yang lebih pendek harus ada pada nama yang lebih panjang (kata umum seperti SDN, BHD, BIN diabaikan).",
       "Kata terakhir boleh terpotong (mis. <i>SDN BH</i> = <i>SDN BHD</i>).",
       "Angka dalam nama harus sama persis.",
       "Ejaan yang mirip diterima untuk kata panjang (mis. <i>MUHAMMAD</i> ≈ <i>MOHAMMAD</i>).",
       "Jika syarat di atas tidak terpenuhi, skor dibatasi paling tinggi 0,60 (tidak dicocokkan)."])
    F("Skor kecocokan = kemiripan urutan token (0–1); nama terpotong pada batas karakter bank → 0,95")
    T(["Nama pada keterangan", "Nama entitas", "Skor", "Hasil"], [
        ["BETA KONSULTAN UTAMA", "BETA KONSULTAN UTAMA SDN BHD", "0,950", "Cocok (dipotong bank)"],
        ["ORION HOLDING SDN BH", "ORION HOLDING SDN BHD", "0,976", "Cocok"],
        ["AHMAD BIN ALI", "AHMAD BIN ABU", "0,600", "Tidak cocok (ALI ≠ ABU)"]], [5, 5.5, 1.5, 5])
    P("Ambang: skor ≥ 0,85 → cocok; antara 0,85 dan 0,92 entitas ditandai <b>“tinjau kecocokan”</b> untuk konfirmasi manual. "
      "<b>Skor identitas</b> = skor kecocokan × 1,0 jika entitas memiliki rekening koran sendiri, atau × 0,8 jika hanya dikenal dari keterangan transaksi.")

    H("4. Langkah 3 — Nilai keyakinan μ (keanggotaan fuzzy)")
    P("Setiap transfer dana menjadi satu <b>sisi berarah</b> dalam grafik (pengirim → penerima, tanggal, jumlah). Keyakinannya dinyatakan "
      "sebagai derajat keanggotaan fuzzy μ antara 0 dan 1 (Zadeh, 1965):")
    F("μ = skor data × skor identitas")
    T(["Sumber transfer", "Skor data", "Skor identitas", "μ"], [
        ["Rekening koran terverifikasi; pihak lawan juga memiliki rekening koran", "1,00", "1,00", "1,00"],
        ["Rekening koran terverifikasi; pihak lawan hanya dikenal dari keterangan", "1,00", "0,80", "0,80"],
        ["Daftar transfer (tanpa verifikasi saldo)", "0,80", "1,00", "0,80"],
        ["Klaim dalam laporan polisi (belum diverifikasi)", "0,60", "1,00", "0,60"],
        ["Baris dengan saldo tercetak salah (contoh Bagian 2)", "0,70", "0,80", "0,56"]], [9, 2, 2.5, 1.5])
    H("Penguatan bila didukung dua dokumen", 2)
    P("Jika transfer yang sama (pengirim, penerima, dan jumlah sama; tanggal berselisih ≤ 2 hari, atau ≤ 3 hari bila melibatkan laporan polisi) "
      "muncul dalam dua dokumen independen, keyakinannya digabungkan dengan <b>jumlah probabilistik</b>:")
    F("μ<sub>gabungan</sub> = 1 − (1 − μ<sub>1</sub>)(1 − μ<sub>2</sub>)")
    P("<b>Contoh:</b> pelapor NURUL HUDA menyatakan telah mentransfer RM15.000 kepada CITRA LESTARI (laporan polisi, μ<sub>1</sub> = 0,60). "
      "Transfer yang sama muncul di rekening koran Citra (μ<sub>2</sub> = 0,80, karena pengirim hanya dikenal dari keterangan). "
      "Maka μ = 1 − (1 − 0,60)(1 − 0,80) = 1 − 0,40 × 0,20 = <b>0,92</b>.")

    H("5. Langkah 4 — Deteksi pola")
    P("Pola dideteksi dengan aturan tetap berikut. <b>Keyakinan suatu pola</b> adalah μ terendah di antara transfer yang membentuknya "
      "(prinsip konservatif). <b>Tingkat</b>: Tinggi jika μ ≥ 0,85, Sedang jika μ ≥ 0,60, Rendah jika kurang.")
    T(["Pola", "Aturan deteksi"], [
        ["Aktivitas pass-through", "≥ 80% dana masuk diteruskan dalam jendela W hari (bawaan 3), dicocokkan FIFO; dana masuk ≥ RM10.000"],
        ["Dana terhimpun dari banyak sumber", "≥ 4 pengirim berbeda (Tinggi jika ≥ 5)"],
        ["Transfer terpecah (indikator smurfing)", "≥ 3 transfer dari sumber yang sama dalam ≤ 2 hari, selisih jumlah ≤ 10%, ke ≥ 2 penerima"],
        ["Tunai di bawah ambang pelaporan", "≥ 2 transaksi tunai dalam 7 hari bernilai antara 80% dan 100% ambang T (bawaan RM25.000)"],
        ["Indikator rekening nominee / mule", "Perorangan dengan ≥ 2 sumber yang meneruskan ≥ 80% dana atau menarik ≥ 50% secara tunai"],
        ["Aliran melingkar", "Siklus ≤ 6 lompatan dengan tanggal tidak menurun, kembali ke asal dalam ≤ 60 hari"],
        ["Rantai transfer berlapis (indikator layering)", "Lintasan ≥ 3 lompatan sesuai urutan waktu dari 3 sumber terbesar ke perorangan atau tunai"],
        ["Penarikan tunai cepat setelah kredit", "Kredit ≥ RM50.000 diikuti penarikan tunai ≥ 50% darinya dalam ≤ 2 hari"],
        ["Rekening disebut di beberapa laporan polisi", "Rekening yang sama disebut sebagai penerima di ≥ 2 laporan terpisah"],
        ["Laporan polisi dikuatkan rekening koran", "Transfer dalam laporan polisi yang juga muncul di rekening koran (μ diperkuat)"],
        ["Transaksi pihak berelasi", "Dua pihak yang bertransaksi terhubung oleh ≤ 3 tautan non-keuangan (kepemilikan, keluarga, alamat, telepon)"],
        ["Keterkaitan orang dalam laporan dengan pemilik rekening penerima", "Terhubung oleh ≤ 4 tautan (mis. telepon → panggilan → telepon → pemilik)"],
        ["Pengenal bersama", "NIK/KP, telepon, atau nomor rekening yang sama pada ≥ 2 entitas berbeda"]], [5, 12])
    H("Contoh: aktivitas pass-through (BETA KONSULTAN UTAMA)", 2)
    P("Beta menerima RM7.200.000 pada 16/01/2026. Dalam ≤ 3 hari, Beta mengirim dana ke 4 pihak; dengan pencocokan FIFO, RM7.100.000 dicocokkan "
      "dengan dana masuk tersebut. Rasio = 7.100.000 / 7.200.000 = <b>98%</b> ≥ 80%, sehingga pola terdeteksi. Semua transfer terkait memiliki "
      "μ = 1,0, maka keyakinan pola μ = min(1,0; …) = <b>1,0</b> dan tingkatnya <b>Tinggi</b>.")

    H("6. Langkah 5 — Ukuran jaringan")
    H("Rasio pass-through", 2)
    F("Rasio pass-through = total dana keluar / total dana masuk")
    H("Betweenness fuzzy", 2)
    P("Betweenness centrality (Brandes, 2001) mengukur seberapa sering suatu entitas berada pada lintasan terpendek antara pasangan entitas lain, "
      "yaitu perannya sebagai <b>perantara</b>. FORENSIA memberi biaya pada setiap sisi berdasarkan keyakinannya:")
    F("biaya(sisi) = 0,001 − ln μ        (μ = 1 → biaya 0,001;  μ = 0,5 → biaya 0,694)")
    P("Dengan demikian lintasan paling kredibel (hasil kali μ tertinggi) menjadi lintasan terpendek. Grafik bersifat <b>berarah</b>: dana harus "
      "benar-benar masuk dan keluar melalui entitas tersebut. <b>Contoh:</b> CITRA LESTARI menerima dana dari 7 pihak tetapi tidak mengirim keluar; "
      "betweenness fuzzy-nya <b>0</b> (bukan perantara). SNA klasik tanpa arah memberinya 0,348 dan keliru menempatkannya sebagai perantara terpenting "
      "kedua. ALPHA NUSANTARA memperoleh nilai tertinggi, <b>0,184</b>.")
    N("Untuk grafik yang sangat besar (> 1.500 entitas), betweenness diestimasi dengan sampel 120 node sumber (metode Brandes–Pich) agar perhitungan selesai dalam waktu wajar.")
    H("PageRank dan komunitas", 2)
    P("PageRank (Page et al., 1999) mengukur kepentingan keseluruhan entitas dengan bobot <b>jumlah × μ</b>. Komunitas dideteksi dengan metode "
      "Louvain (Blondel et al., 2008) pada gabungan jaringan dana dan hubungan.")

    H("7. Langkah 6 — Prioritas peninjauan (fuzzy TOPSIS)")
    P("Modul <b>Risk</b> mengurutkan entitas untuk ditinjau menggunakan fuzzy TOPSIS (Chen, 2000). Delapan kriteria digunakan, semuanya bertipe "
      "<i>manfaat</i> (nilai lebih tinggi = catatan perlu ditinjau lebih dahulu):")
    T(["Kriteria", "Cara perhitungan", "Kepentingan bawaan"], [
        ["Tingkat keparahan pola", "Σ (bobot tingkat × μ) untuk semua pola yang melibatkan entitas; Tinggi = 3, Sedang = 2, Rendah = 1", "Sangat tinggi"],
        ["Betweenness fuzzy", "Seperti Bagian 6", "Tinggi"],
        ["Rasio pass-through", "Keluar / masuk, maksimum 1", "Tinggi"],
        ["Volume dana", "log₁₀(1 + masuk + keluar)", "Sedang"],
        ["Sumber berbeda", "Jumlah pengirim berbeda", "Sedang"],
        ["Disebut di laporan polisi", "Berapa kali disebut dalam laporan polisi (sebagai penerima atau orang yang disebut)", "Sangat tinggi"],
        ["Rasio penarikan tunai", "Tunai keluar / masuk, maksimum 1", "Sedang"],
        ["Hubungan tersembunyi", "Jumlah tautan non-keuangan", "Sedang"]], [4, 9, 3])
    P("Kepentingan linguistik dikonversi menjadi bilangan fuzzy segitiga (l, m, u):")
    T(["Linguistik", "Sangat rendah", "Rendah", "Sedang", "Tinggi", "Sangat tinggi"],
      [["(l, m, u)", "(0; 0; 0,25)", "(0; 0,25; 0,5)", "(0,25; 0,5; 0,75)", "(0,5; 0,75; 1)", "(0,75; 1; 1)"]], [2.5, 2.5, 2.5, 2.5, 2.5, 2.5])
    H("Langkah perhitungan", 2)
    F("(1)  r<sub>ij</sub> = x<sub>ij</sub> / √(Σ<sub>i</sub> x<sub>ij</sub>²)        (normalisasi vektor)")
    F("(2)  ṽ<sub>ij</sub> = r<sub>ij</sub> × (l<sub>j</sub>, m<sub>j</sub>, u<sub>j</sub>)        (matriks fuzzy terbobot)")
    F("(3)  A⁺<sub>j</sub> = max<sub>i</sub> u(ṽ<sub>ij</sub>),   A⁻<sub>j</sub> = min<sub>i</sub> l(ṽ<sub>ij</sub>)        (solusi ideal positif dan negatif)")
    F("(4)  d(ṽ, a) = √{ [(l − a)² + (m − a)² + (u − a)²] / 3 }        (jarak verteks)")
    F("(5)  d⁺<sub>i</sub> = Σ<sub>j</sub> d(ṽ<sub>ij</sub>, A⁺<sub>j</sub>),   d⁻<sub>i</sub> = Σ<sub>j</sub> d(ṽ<sub>ij</sub>, A⁻<sub>j</sub>),   CC<sub>i</sub> = d⁻<sub>i</sub> / (d⁺<sub>i</sub> + d⁻<sub>i</sub>)")
    H("Contoh parsial: ALPHA NUSANTARA (22 entitas dinilai)", 2)
    T(["Kriteria", "x (Alpha)", "√Σx²", "r", "Bobot", "ṽ = r × (l, m, u)"], [
        ["Tingkat keparahan pola", "34,04", "72,665", "0,468", "Sangat tinggi", "(0,351; 0,468; 0,468)"],
        ["Betweenness fuzzy", "0,184", "0,242", "0,761", "Tinggi", "(0,380; 0,571; 0,761)"],
        ["Rasio pass-through", "0,904", "2,515", "0,359", "Tinggi", "(0,180; 0,270; 0,359)"],
        ["Disebut di laporan polisi", "0", "3,000", "0,000", "Sangat tinggi", "(0; 0; 0)"]], [3.6, 1.8, 1.8, 1.5, 2.4, 4.2])
    P("Perhitungan yang sama dilakukan untuk ke-8 kriteria dan 22 entitas. ALPHA NUSANTARA memperoleh <b>CC = 0,451</b> (Prioritas 1); "
      "ANDIKA PRATAMA 0,401 dan CITRA LESTARI 0,386 (Prioritas 2). Tingkatan: <b>Prioritas 1</b> jika CC ≥ 0,45, <b>Prioritas 2</b> jika 0,30–0,45, "
      "<b>Prioritas 3</b> jika kurang. Analis dapat mengubah kepentingan kriteria mana pun dan menekan <i>Recalculate</i> untuk melihat seberapa "
      "jauh urutan berubah (analisis sensitivitas).")
    N("Skor prioritas hanya menunjukkan catatan entitas mana yang perlu ditinjau lebih dahulu. Skor ini <b>bukan</b> temuan terhadap entitas tersebut.")

    H("8. Langkah 7 — Status unsur hukum")
    P("Untuk setiap ketentuan yang mungkin relevan, sistem mencantumkan unsur yang harus dibuktikan dan pola yang mendukung setiap unsur "
      "(mis. unsur <i>“dana merupakan hasil tindak pidana”</i> didukung oleh pola <i>rekening disebut di beberapa laporan polisi</i> dan "
      "<i>laporan polisi dikuatkan rekening koran</i>).")
    T(["Status", "Syarat"], [["Ditunjukkan oleh catatan", "Sekurang-kurangnya satu pola pendukung dengan μ ≥ 0,85"],
                             ["Ditunjukkan sebagian", "Ada pola pendukung, tetapi semuanya μ < 0,85"],
                             ["Belum terbukti", "Tidak ada pola pendukung dalam catatan"]], [5, 12])
    F("Persentase unsur ditunjukkan = (jumlah ‘ditunjukkan’ + 0,5 × jumlah ‘sebagian’) / total unsur")

    H("9. Audit, bukti, dan sidik laporan")
    B(["<b>Rekonsiliasi rekening koran (Audit):</b> saldo akhir hitungan = saldo awal + total kredit − total debit, dibandingkan dengan saldo akhir tercetak; selisihnya ditampilkan.",
       "<b>Integritas barang bukti (Evidence):</b> setiap berkas diberi sidik SHA-256 saat diunggah. Tombol <i>Verify integrity</i> menghitung ulang sidik tersebut; jika sama, berkas tidak berubah.",
       "<b>Sidik laporan:</b> SHA-256 atas daftar temuan (kode pola, μ, fakta) dan sidik seluruh barang bukti. Jika data atau temuan berubah, sidik laporan ikut berubah."])

    H("10. Keterbatasan dan penafsiran")
    B(["Analisis terbatas pada dokumen yang diunggah; rekening tanpa rekening koran hanya diketahui melalui catatan pihak lawan.",
       "Pencocokan nama bersifat fuzzy; kecocokan yang ditandai “tinjau” harus dikonfirmasi dengan data KYC.",
       "Laporan polisi adalah keterangan pelapor dan dimulai dengan keyakinan lebih rendah (μ = 0,60) hingga dikuatkan catatan keuangan.",
       "Pola menggambarkan perilaku transaksi; penjelasan yang sah mungkin ada. Sistem tidak menarik kesimpulan mengenai kesalahan, pengetahuan, atau niat siapa pun."])

    H("Referensi")
    for i, r in enumerate(REFS, 1):
        S.append(Paragraph(f"[{i}] {X(r)}", ParagraphStyle("r", parent=body, fontSize=8.8, leading=12, leftIndent=18, firstLineIndent=-18)))


LANG = {
    "ms": dict(fn=content_ms, file="FORENSIA_Manual_Pengiraan_BM.pdf", toc="Kandungan", title="MANUAL PENGIRAAN",
               sub="Kaedah, formula dan contoh pengiraan langkah demi langkah",
               aud="Untuk penyiasat, akauntan forensik, penilai pakar dan mahkamah", ver="Versi 1.0 · Disember 2026",
               sys="Sistem Forensik Kewangan dan Perisikan Siasatan Bersepadu", tag="Jejak. Hubung. Siasat.  ·  Powered by FORENSIA",
               foot="FORENSIA · Manual Pengiraan", page="Halaman"),
    "en": dict(fn=content_en, file="FORENSIA_Calculation_Manual_EN.pdf", toc="Contents", title="CALCULATION MANUAL",
               sub="Methods, formulas and step-by-step worked examples",
               aud="For investigators, forensic accountants, expert reviewers and the court", ver="Version 1.0 · December 2026",
               sys="Integrated Financial Forensics and Investigative Intelligence System", tag="Trace. Connect. Investigate.  ·  Powered by FORENSIA",
               foot="FORENSIA · Calculation Manual", page="Page"),
    "id": dict(fn=content_id, file="FORENSIA_Manual_Perhitungan_ID.pdf", toc="Daftar Isi", title="MANUAL PERHITUNGAN",
               sub="Metode, rumus, dan contoh perhitungan langkah demi langkah",
               aud="Untuk penyidik, akuntan forensik, penilai ahli, dan pengadilan", ver="Versi 1.0 · Desember 2026",
               sys="Sistem Terpadu Forensik Keuangan dan Intelijen Investigasi", tag="Telusuri. Hubungkan. Investigasi.  ·  Powered by FORENSIA",
               foot="FORENSIA · Manual Perhitungan", page="Halaman"),
}


def build(lang):
    cfg = LANG[lang]
    S.clear()
    cfg["fn"]()

    class Doc(BaseDocTemplate):
        def afterFlowable(self, fl):
            if isinstance(fl, Paragraph) and fl.style.name in ("H1", "H2") and fl.getPlainText() != cfg["toc"]:
                import hashlib
                key = "m" + hashlib.md5(fl.getPlainText().encode()).hexdigest()[:10]
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(fl.getPlainText(), key, level=0 if fl.style.name == "H1" else 1)
                self.notify("TOCEntry", (0 if fl.style.name == "H1" else 1, fl.getPlainText(), self.page, key))

    def cover(cv, doc):
        W, H_ = A4
        cv.setStrokeColor(NAVY); cv.setLineWidth(1.4); cv.rect(1.3 * cm, 1.3 * cm, W - 2.6 * cm, H_ - 2.6 * cm)
        cv.setStrokeColor(TEAL); cv.setLineWidth(.5); cv.rect(1.55 * cm, 1.55 * cm, W - 3.1 * cm, H_ - 3.1 * cm)
        cx = W / 2
        cv.setFont("DejaVu-Bold", 26)
        w1, w2 = cv.stringWidth("FOREN", "DejaVu-Bold", 26), cv.stringWidth("SIA", "DejaVu-Bold", 26)
        cv.setFillColor(NAVY); cv.drawString(cx - (w1 + w2) / 2, H_ - 5 * cm, "FOREN")
        cv.setFillColor(TEAL); cv.drawString(cx - (w1 + w2) / 2 + w1, H_ - 5 * cm, "SIA")
        cv.setFillColor(GREY); cv.setFont("DejaVu", 8.5); cv.drawCentredString(cx, H_ - 5.7 * cm, cfg["sys"])
        cv.setFillColor(NAVY); cv.setFont("Serif-Bold", 26); cv.drawCentredString(cx, H_ - 10 * cm, cfg["title"])
        cv.setFont("Serif-Italic", 13); cv.setFillColor(colors.HexColor("#334155")); cv.drawCentredString(cx, H_ - 11 * cm, cfg["sub"])
        cv.setFont("DejaVu", 9.5); cv.setFillColor(GREY)
        cv.drawCentredString(cx, H_ - 13 * cm, cfg["aud"]); cv.drawCentredString(cx, 4 * cm, cfg["ver"])
        cv.setFillColor(TEAL); cv.setFont("Serif-Italic", 9); cv.drawCentredString(cx, 2.3 * cm, cfg["tag"])

    def page(cv, doc):
        cv.setFont("DejaVu", 7.5); cv.setFillColor(GREY)
        cv.drawString(2 * cm, 1.15 * cm, cfg["foot"])
        cv.drawRightString(A4[0] - 2 * cm, 1.15 * cm, f"{cfg['page']} {doc.page}")

    out = "investigations/static/investigations/" + cfg["file"]
    doc = Doc(out, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm,
              title=f"FORENSIA — {cfg['title'].title()}", author="FORENSIA")
    fr = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)
    doc.addPageTemplates([PageTemplate("cover", frames=[fr], onPage=cover), PageTemplate("body", frames=[fr], onPage=page)])
    doc.multiBuild([Spacer(1, 1), NextPageTemplate("body"), PageBreak()] + list(S))
    print("written", out)


for _l in ("ms", "en", "id"):
    build(_l)
