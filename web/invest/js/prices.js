// SIMULATED prices (ADR-0017, Proposed): invented demo values per area for a few cities, never market
// data. Every caller must label what it shows as simulated. A city with no file simply has no prices.

export const PRICE_KINDS = ['res', 'com'];
export const DEFAULT_KIND = 'res';
export const BUDGET_MIN = 500;      // INR per sq ft: below this is a typo, not a budget
export const BUDGET_MAX = 200000;   // team judgment, 2026-12-06: far above any area in the sample

// A saved or typed budget, or null. Fails closed: anything that is not a sane whole number is no budget.
export function cleanBudget(v) {
  const n = typeof v === 'string' && v.trim() !== '' ? Number(v) : v;
  return Number.isInteger(n) && n >= BUDGET_MIN && n <= BUDGET_MAX ? n : null;
}

// The price file for a city, or null (no file, bad JSON, or not marked simulated). Never throws.
export async function loadPrices(cityId, fetchImpl = fetch) {
  try {
    const r = await fetchImpl(`../fixtures/prices-sample/${encodeURIComponent(cityId)}.json`);
    if (!r.ok) return null;
    const d = await r.json();
    return d?.simulated === true && d.cells && typeof d.cells === 'object' ? d : null;
  } catch {
    return null;
  }
}

// INR per sq ft for one area and kind, or null.
export function priceOf(prices, id, kind) {
  const v = prices?.cells?.[id]?.[kind === 'com' ? 1 : 0];
  return Number.isFinite(v) ? v : null;
}

// Rankable areas whose price for `kind` is within `budget`, best score first (the order given by `rank`).
export function withinBudget(features, prices, kind, budget) {
  return features
    .filter((f) => f.properties.elig && (priceOf(prices, f.properties.id, kind) ?? Infinity) <= budget)
    .sort((a, b) => a.properties.rank - b.properties.rank);
}

export const formatInr = (n) => `₹${Math.round(n).toLocaleString('en-IN')}`;
