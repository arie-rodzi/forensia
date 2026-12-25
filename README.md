# FORENSIA — Integrated Financial Forensics and Investigative Intelligence System

*Trace. Connect. Investigate.*

[![tests](https://github.com/arie-rodzi/forensia/actions/workflows/tests.yml/badge.svg)](https://github.com/arie-rodzi/forensia/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE.txt)

FORENSIA is an open-source web application for financial investigators. It turns raw case documents —
bank statements, transfer lists, police reports, call-detail records and company/OSINT relationship lists — into an
evidence-weighted money-flow network, flags patterns of concern as **leads for review**, ranks entities for
review with an explainable fuzzy multi-criteria model, and produces a court-style expert report (PDF/Word) in
English, Bahasa Melayu or Bahasa Indonesia.

> FORENSIA supports professional judgement. Detected patterns are indicators, not findings of guilt; the legal
> module is a reference aid, not legal advice.

## Key features

| Module | What it does |
|---|---|
| **Trace** (ingestion) | Parses text-based PDF bank statements with running-balance verification, CSV/XLSX statements, Source→Target transfer lists (i2/Gephi format), police reports (PDF/DOCX/TXT, EN/BM), CDR and relationship lists. Fuzzy entity resolution with strict token rules. |
| **Evidence weighting** | Every transfer carries a confidence μ = data score × identity score; the same transfer seen in two documents is merged and reinforced, μ = 1 − (1 − μ₁)(1 − μ₂). |
| **Network** | Directed, μ-weighted graph; fuzzy betweenness (edge cost 0.001 − ln μ), PageRank, Louvain communities; 2D/3D, timeline, charts and map views; chart editing and i2/Gephi export. |
| **Patterns** | 16 detectors (typologies and cross-checks between documents): pass-through, fan-in pooling, split transfers (smurfing), structuring, nominee/mule indicators, time-respecting circular flows and layering chains, rapid cash-out, own-account transfers, account in multiple police reports, report corroborated by statement, same person named in several reports, shared identifiers, related-party links, link between a person named in a report and a recipient account holder. |
| **Risk** | Fuzzy TOPSIS over 8 explainable indicators with linguistic importance (triangular fuzzy numbers) and interactive sensitivity analysis. |
| **Audit** | Statement reconciliation and a complete action log. |
| **Evidence** | Exhibit register with SHA-256 fingerprints taken at upload and one-click re-verification (chain of custody). |
| **Legal** | Maps detected patterns to offence elements (Malaysia: AMLA, Penal Code, MACC Act, Evidence Act s.90A; Indonesia: UU 8/2010, KUHP 2023, Tipikor) with element status *indicated / not yet established*. |
| **Report** | Court-style expert report (cover, document control, methodology, vector network figures, findings, risk ranking, legal elements, limitations, declaration, s.90A certificate) in PDF and Word, EN/BM/ID. |

## Quick start (Docker, about 3 minutes)

```bash
git clone https://github.com/arie-rodzi/forensia.git
cd forensia
docker compose up --build
```

Open <http://localhost:8000> and sign in as **demo / demo**. The synthetic demo case *FS-DEMO-01* (13 documents)
is loaded automatically.

## Quick start (Python 3.11+)

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py init_demo          # creates user demo/demo and loads the demo case
python manage.py runserver
```

Run the tests:

```bash
python manage.py test investigations
```

Scale test (synthetic transfer list, timings printed):

```bash
FS_N=100000 FS_M=5000 python manage.py shell -c "exec(open('tools/scale_test.py').read())"
```

The `NAME=value python ...` form is for Linux, macOS and Git Bash. In Windows PowerShell set the values first:

```powershell
$env:FS_N=100000; $env:FS_M=5000
python manage.py shell -c "exec(open('tools/scale_test.py').read())"
```

The full validation uses ten seeds at two densities (about 20 s per seed), for example
`FS_BG=2400 FS_SEEDS=1-10 python manage.py shell -c "exec(open('tools/validate_detectors.py').read())"`.
`amlworld_test.py` and `amlworld_summary.py` repeat the test on IBM AMLworld (HI-Small, not redistributed here;
`pip install pandas` first). Results and the checksum of the input: [`docs/amlworld_results.txt`](docs/amlworld_results.txt).
`threshold_test.py` then varies the rule thresholds and checks the review priorities on the same cases
([`docs/threshold_results.txt`](docs/threshold_results.txt)).
`scale_test.py` also reports peak memory when the optional package `psutil` is installed.

Validation scripts used in the software paper (results are written to `tools/out/`):

```bash
python manage.py shell -c "exec(open('tools/validate_detectors.py').read())"    # planted instances, decoys and a time-ignoring baseline
python manage.py shell -c "exec(open('tools/sensitivity.py').read())"           # fuzzy TOPSIS one-at-a-time sensitivity
python manage.py shell -c "exec(open('tools/score_sensitivity.py').read())"     # evidence scores, alert levels and level weights
python manage.py shell -c "exec(open('tools/compare_conventional.py').read())"  # conventional vs evidence-weighted betweenness
python manage.py shell -c "exec(open('tools/ablation.py').read())"              # effect of direction and of mu on betweenness
```

## Demo data

All files in `samples/` are **synthetic**: names, accounts, phone numbers and reports are fictitious and were generated
by `tools/make_synthetic_statements.py` and `tools/make_synthetic_reports.py`.

## Documentation

* Calculation manuals (μ, fuzzy betweenness, fuzzy TOPSIS, worked examples):
  `investigations/static/investigations/FORENSIA_Calculation_Manual_EN.pdf` (also BM and ID).
* Comparison with i2-style social network analysis: `docs/i2_comparison.md`.
* Every threshold, score and limit of the engine, with its basis and the range tested: [`docs/parameters.md`](docs/parameters.md).

## Production deployment

Set `DJANGO_DEBUG=0`, a strong `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS`, serve behind HTTPS, and keep
`MEDIA_ROOT` (original exhibits) outside the web root. Do not use `init_demo` in production.

## Public read-only demonstration

With `DEMO_READONLY=1` every visitor sees the case of the user *demo* without signing in, and the server refuses every
upload, change and deletion (`investigations/demo.py`; covered by the tests). Use it only on a separate installation whose
database holds nothing but the synthetic case (`python manage.py init_demo --force`).

## Data protection

* Install FORENSIA where the case data may lawfully be kept. Case data are not sent to other services; the map view
  requests background tiles from OpenStreetMap, which reveals the area viewed.
* A case is open to its owner, its named members and superusers only.
* Uploaded files are stored unencrypted until a user deletes them. Use disk encryption, protected backups and a
  retention period that fits your rules.
* Reports show names and account numbers in full. Handle them as case material.
* Use synthetic or anonymised data for teaching, demonstrations and bug reports.

## Citation

See [`CITATION.cff`](CITATION.cff).

## Licence

MIT — see [`LICENSE.txt`](LICENSE.txt). Bundled JavaScript libraries: see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
