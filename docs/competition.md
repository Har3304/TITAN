# Competitive reference points

Reviewed 22 December 2026. Everything below is **public vendor material**: product descriptions and marketing claims, not independent evaluations. No hands-on test of either product was done, so there are **no benchmark results against competitors** in this repository.

## 1. Public vendor evidence

| Vendor | URL | Access | What the page says |
|---|---|---|---|
| IBM Maximo Predict | https://www.ibm.com/docs/en/ma-pmis?topic=product-overview (cited in the brief) | **Could not be fetched** (client error). Claim-level detail from this exact page is **unverified**. | n/a |
| IBM, related official pages | https://www.ibm.com/docs/SSC5CS/com.ibm.pm.doc/overview/c_pmi_prod_over.html and https://www.ibm.com/docs/SSC5CS/com.ibm.pm.doc/config/c_predictive_model_templates.html | Search results only (snippets read, pages not opened in full) | Predictive Maintenance Insights is aimed at reliability engineers; it offers failure probability within a configurable window, predicted failure dates, contributing factors and anomaly detection, built from model templates using sensor, meter and failure-history data. |
| Augury | https://www.augury.com/lp/the-solution/ | Fetched (summarised by a reader tool; a part of the page may be missing) | Continuous sensing for rotating assets including hazardous areas and very low RPM; AI diagnostics reviewed by vibration analysts; prescriptive fault calls with advance warning; general statements about planning maintenance "on your terms". The page states vendor claims about false alarms, ROI and payback. It does not describe window scheduling, spare parts or OEE. |

Release or preview limits: none stated on the pages read. Absence of a feature on a page is **not** evidence that the product lacks it.

## 2. Observed overlap (honest)

- Anomaly detection on sensor data: **both vendors do this, far more maturely** (fleet history, failure-mode models, human analysts). TITAN's median/MAD baseline is a simple placeholder by comparison.
- Failure probability and predicted failure dates: IBM offers them. **TITAN deliberately does not** estimate remaining life.
- Work management: IBM's suite includes a full asset-management system. Whether it or Augury already checks a specific window against spare arrival, technician availability and commitments in one view is **unknown** from the material read. It may well exist.

## 3. Proposed differentiator (a hypothesis, not a result)

A narrow workflow: for one machine and shift, show which candidate inspection window survives a change such as a late spare, why each removed window failed, what each costs in planned units, and bind the human approval to the exact inputs so that it goes stale when they change. The measurable claim would be **time for a planner to reach a defensible window after an input changes**, and **number of approvals acted on after their inputs changed**.

## 4. Reproducible comparison test (not yet run)

1. Load the same dataset into each tool: one shift, a 15-minute sensor outage, a later vibration ramp, two candidate windows, one spare with arrival 12:00.
2. Ask each tool for a feasible inspection window. Record time and clicks.
3. Change the spare arrival to 15:00. Record how each tool shows the effect on both windows and whether a prior approval is flagged.
4. Compare under the same conditions and report all three outcomes: better, same, worse.

TITAN's side is automated in `tests/test_acceptance.py::test_titan01_oee_outage_anomaly_delay_export`. The competitor side needs product access, which was not available.

## 5. What is not claimed
No superiority, no customer demand, no testimonial, no usage statistic and no return on investment. The synthetic benchmark in `docs/BENCHMARK.md` compares TITAN's baseline with a fixed threshold only; it says nothing about either vendor.
