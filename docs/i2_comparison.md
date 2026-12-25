# FORENSIA vs i2-style analysis — demo case (synthetic, 13 documents)

**Baseline ("i2-style")**: what an analyst gets after importing the same transactions into IBM i2 Analyst's
Notebook and running its Social Network Analysis, as in Lima et al. (2022, JMLC 25(1), doi:10.1108/JMLC-12-2020-0139):
every transaction is a link, the chart is analysed unweighted and timeless, with degree, betweenness, closeness and
eigenvector centrality. This is a reproduction of those measures with NetworkX, **not** output from i2 itself.

## 1. Data preparation

| Step | i2-style | FORENSIA |
|---|---|---|
| Reading 8 PDF statements | Manual/VBA cleaning before import (Lima et al.) | Automatic, 49/50 rows verified by running balance |
| Same transfer in two statements | 2 links (48 links in total) | Merged: 35 flows, 15 corroborated by 2+ documents |
| Truncated names ("BETA KONSULTAN UTAMA" vs "… SDN BHD") | Separate entities unless merged by hand | Fuzzy-matched automatically |
| Police reports (2) | Not importable; manual entry | Parsed: complainant, account, amount, phone of person named in report |
| Data quality per link | None | μ per link (e.g. Delta → Orion μ = 0.56, from a statement with a misprinted balance) |

## 2. Key actors (top by betweenness)

| Entity | i2-style betweenness (rank) | FORENSIA fuzzy betweenness (rank) | Pass-through |
|---|---|---|---|
| Gamma Advisory | 0.354 (1) | 0.092 (3) | 92% |
| **Citra Lestari** | **0.348 (2)** | **0.000 (–)** | **0%** |
| Alpha Nusantara | 0.269 (3) | 0.184 (1) | 90% |
| Andika Pratama | 0.207 (4) | 0.040 (4) | 89% |
| Beta Konsultan | 0.104 (6) | 0.113 (2) | 98% |

**Main difference.** The i2-style measure ranks Citra Lestari as the second most important *broker*. That is an
artefact of ignoring direction: money only flows *into* her account (pass-through 0%). She is a **collection
endpoint**, not an intermediary. FORENSIA's directed betweenness puts her at 0 (the correction comes from direction, not from μ; see `tools/ablation.py`), and instead flags
her through patterns: *pooling account (7 sources)*, *account named in 2 police reports* and *report corroborated
by bank statement*. Alpha Nusantara, which receives the largest payment and distributes it, rises from 3rd to 1st.

## 3. Patterns

| Pattern | i2-style | FORENSIA (automatic) |
|---|---|---|
| Pass-through accounts | Visual inspection | 5 detected |
| Smurfing / split transfers | Visual inspection | 2 detected |
| Time-respecting circular flows | Not distinguished from time-violating loops | 5 detected |
| Layering paths (≥3 hops, time-respecting) | Manual path finding | 7 detected |
| Rapid cash-out | Manual | 2 detected |
| Mule account in multiple police reports | Not possible (reports not imported) | 1 detected |
| Same person named across reports (shared phone) | Not possible | 1 detected |
| Report corroborated by statement | Not possible | 1 detected (μ 0.6 → 0.92) |

## 4. Next step for a true comparison
Import `export/edges` (FORENSIA edge-list CSV, i2 import format) into a licensed i2 ANB installation, run its
SNA, and compare rankings and analyst time on the same case.
