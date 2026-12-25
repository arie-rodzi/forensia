# Parameters of the analysis engine

This table lists the numerical settings of the analysis engine (version 2026.12.25d). “Judgement” means that the authors chose the value as a working default; it was not fitted to labelled cases and should not be read as a legal or regulatory standard. “Definition” means that the rule only restates what is being looked for.

## Evidence scores (μ = d × s)

| Setting | Value | Basis | Range tested |
|---|---|---|---|
| Data score d, statement row | 1.00 balance reconciles; 0.95 reconciles with the next row; 0.90 debit/credit direction corrected by the balance; 0.80 no printed balance; 0.70 printed balance wrong but amount confirmed by the next row; 0.50 direction uncertain; 0.30 balance does not reconcile | Judgement | No |
| Data score d, transfer list | 0.80 | Judgement | 0.6–1.0 (a) |
| Data score d, police-report claim | 0.60 | Judgement | 0.4–0.8 (a) |
| Name match accepted | score ≥ 0.85 (≥ 0.90 for an account holder); marked for manual review below 0.92 | Judgement | No |
| Identity factor, party known only from a transaction description | 0.80 | Judgement | 0.6–1.0 (a) |
| Merging of the same transfer seen in two documents | same parties and amount; dates at most 2 days apart, 3 if a police report is involved; each document supports a merged transfer once | Judgement | No |

## Typology rules

| Setting | Value | Basis | Range tested |
|---|---|---|---|
| 1. Pass-through | ≥ 80% of the money received is forwarded within 3 days (first in, first out); total received ≥ RM 10,000 | Judgement; the number of days is set per case | 60–90%; 1–7 days (b) |
| 2. Pooling (fan-in) | ≥ 4 distinct sources; level High only from 5 | Judgement | 3–6 sources (b) |
| 3. Smurfing (split transfers) | ≥ 3 transfers from one sender to ≥ 2 recipients within 2 days, amounts within ±10% | Judgement | 3–5 transfers; 5–20% (b) |
| 4. Cash structuring | ≥ 2 cash transactions of 80–100% of the reporting threshold within 7 days; threshold RM 25,000 by default | Judgement; the threshold is set per case | No |
| 5. Nominee or mule indicators | person with ≥ 2 sources who sends out ≥ 80% or withdraws ≥ 50% in cash of the money received; statement on file | Judgement | No |
| 6. Person receiving from multiple sources | person with ≥ 2 sources and no statement on file; level at most Medium | Judgement | No |
| 7. Circular flow | money returns to its origin in date order within 60 days; at most 6 parties (4 when the network has 20,000 links or more) | Judgement; the number of parties is a computing limit | No; the default was run on AMLworld |
| 8. Layering | date-ordered chain of 3–6 transfers from a main originator to a person or to cash; no limit on the duration or on differences in amount; only the chain with the fewest transfers is kept for each pair of originator and destination; level at most Medium | Judgement | 2–4 as the minimum (b) |
| 9. Rapid cash-out | ≥ 50% of a credit of ≥ RM 50,000 withdrawn in cash within 2 days | Judgement | No |
| 10. Own-account transfers | any transfer between accounts of one entity; level at most Medium | Definition | – |
| 11. Account in several police reports | recipient in ≥ 2 reports; μ is the lowest of the transfers received, or 0.60 if none was extracted | Definition | – |
| 12. Report corroborated by a statement | the same transfer in a police report and in another document | Definition | – |
| 13. Person named in several reports | ≥ 2 reports; μ fixed at 0.90 | Judgement | No |
| 14. Shared identifier | the same identity, phone or account number on ≥ 2 entities; μ fixed at 0.90 | Judgement | No |
| 15. Related-party payment | payer and payee joined by ≤ 3 non-financial links; μ is the lower of the weakest transfer and the product of the link scores | Judgement | No |
| 16. Named person linked to a recipient | joined by ≤ 4 non-financial links; μ is the product of the link scores | Judgement | No |

## Alert levels and review priorities

| Setting | Value | Basis | Range tested |
|---|---|---|---|
| Alert level | High: μ ≥ 0.85; Medium: μ ≥ 0.60; otherwise Low | Judgement | 0.75–0.95; 0.4–0.8 (a) |
| Weight of an alert in “pattern severity” | High 3, Medium 2, Low 1, each multiplied by μ; added for every party to the alert, payers included | Judgement | (1,1,1), (4,2,1), (5,3,1) (a) |
| Default importance of the criteria | Very high: pattern severity, police-report mentions. High: fuzzy betweenness, pass-through ratio. Medium: volume, distinct sources, cash-out ratio, non-financial links | Judgement; can be changed in the interface | all five levels of each criterion (c) |
| Fuzzy numbers of the importance levels | Very low (0, 0, 0.25); Low (0, 0.25, 0.5); Medium (0.25, 0.5, 0.75); High (0.5, 0.75, 1); Very high (0.75, 1, 1) | Evenly spaced five-level scale | No |
| Priority cut-offs | Priority 1: CC ≥ 0.45; Priority 2: CC ≥ 0.30; otherwise Priority 3 | Judgement | Compared with labelled data, not varied (b) |

## Computing and display limits

| Setting | Value | Basis | Range tested |
|---|---|---|---|
| Hop cost ε in fuzzy betweenness | 0.001 | Keeps every edge cost positive | No |
| Betweenness | exact up to 1,500 entities, then 120 sampled sources | Computing limit | No |
| Originators searched for layering | largest 5% of senders by net outflow, at least 3 and at most 25; at most 10 chains each | Computing limit | No |
| Circular flows | at most 50 reported and about 5,000 candidate cycles examined | Computing limit | No |
| Alerts listed per typology | 100, ordered by level, μ and amount | Readability | Validation counts use no display limit |

## Notes

(a) One-at-a-time test on the synthetic case FS-DEMO-01 (tools/score_sensitivity.py; 22 ranked entities, 23 alternative settings). The first-ranked entity and the set of the top five never changed, Kendall’s τ against the default ranking was at least 0.99, and at most one entity changed review priority. This is one small synthetic case, so it shows stability, not correctness.

(b) 1,000 matched pairs of accounts from IBM AMLworld HI-Small (tools/threshold_test.py; results in docs/threshold_results.txt).

(c) 40 scenarios on the synthetic case (tools/sensitivity.py).

Unless a row says otherwise, the μ of a pattern is the lowest μ of its transfers. Records carry a date but no time, so transfers on the same day are accepted in either order.

Settings marked “No” have not been tested. Users who change a setting should state the value with their results.
