# ADR-0017: Simulated per-area prices for four demo cities

- Status: Proposed
- Date: 2026-12-06
- Deciders: project team
- Related: docs/PLAN.md §7 · ADR-0003, ADR-0012, ADR-0015

## Context

Investors asked for an approximate price per sq ft (residential and commercial) on each area, a budget question in onboarding, and areas recommended within that budget. ADR-0015 forbids showing prices without a source, and official circle rates are not available as a licensed, downloadable dataset. PLAN §7 also says prices are never micro-location.

## Decision

- **Show invented sample prices, always labelled "Simulated", for Pune, Bengaluru, Lucknow and Ahmedabad only.** `config/prices_sample.yaml` holds a base rate per city and two small parameters; `ml/pipeline/invest/sample_prices.py` scales the base by the area's balanced score and a deterministic per-cell jitter, and writes `web/fixtures/prices-sample/<city>.json` with `simulated: true`, `confidence: 0`, `source: simulated-sample` (invariant 1).
- Static files, not an API field: no contract change. The page treats a missing file as "no prices" and ignores any file not marked simulated.
- The budget (INR per sq ft) and property type live in the visitor's browser prefs only; they filter the best-areas list. Nothing is ranked or scored by price (invariant 4).
- Price rises with score by construction, so the sample says nothing about value for money; the disclaimer says so.

## Consequences

- The feature can be demoed end to end now; no number is real. Replacing the generator with a licensed source (state circle rates, with a check of terms per ADR-0012) needs a new ADR that supersedes this one and removes the "Simulated" label only for that source.

## Revisit when

A licensed price source for any of the four cities is found, or the team decides prices are out of scope.
