import assert from 'node:assert/strict';
import test from 'node:test';
import { cleanBudget, formatInr, loadPrices, priceOf, withinBudget } from './prices.js';
import { loadPrefs, savePrefs } from './prefs.js';

const prices = { simulated: true, cells: { a: [5000, 8000], b: [9000, 12000], c: [3000, 4000] } };
const f = (id, rank, elig = true) => ({ properties: { id, rank, elig } });

test('cleanBudget accepts sane whole numbers and rejects the rest', () => {
  assert.equal(cleanBudget(7000), 7000);
  assert.equal(cleanBudget('7000'), 7000);
  for (const bad of [null, '', 'abc', 12.5, 100, 1e9, -5, NaN, {}]) assert.equal(cleanBudget(bad), null);
});

test('priceOf picks residential or commercial and is null when unknown', () => {
  assert.equal(priceOf(prices, 'a', 'res'), 5000);
  assert.equal(priceOf(prices, 'a', 'com'), 8000);
  assert.equal(priceOf(prices, 'zzz', 'res'), null);
  assert.equal(priceOf(null, 'a', 'res'), null);
});

test('withinBudget drops pricier, unranked and unpriced areas and keeps rank order', () => {
  const feats = [f('b', 1), f('a', 3), f('c', 2), f('d', 4), f('a2', 5, false)];
  assert.deepEqual(withinBudget(feats, prices, 'res', 6000).map((x) => x.properties.id), ['c', 'a']);
  assert.deepEqual(withinBudget(feats, prices, 'com', 5000).map((x) => x.properties.id), ['c']);
});

test('loadPrices returns null on 404, bad JSON, or a file not marked simulated', async () => {
  const resp = (ok, body) => async () => ({ ok, json: async () => body });
  assert.equal(await loadPrices('x', resp(false, {})), null);
  assert.equal(await loadPrices('x', async () => { throw new Error('net'); }), null);
  assert.equal(await loadPrices('x', resp(true, { cells: {} })), null);
  assert.equal((await loadPrices('x', resp(true, prices))).simulated, true);
});

test('formatInr groups in the Indian style', () => assert.equal(formatInr(12500), '₹12,500'));

test('prefs keep a valid budget and kind, and drop a bad one', () => {
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  savePrefs({ target: { type: 'city', id: 'pune' }, budget: 8000, kind: 'com' }, storage);
  assert.deepEqual([loadPrefs(storage).budget, loadPrefs(storage).kind], [8000, 'com']);
  savePrefs({ target: { type: 'city', id: 'pune' }, budget: 'lots', kind: 'villa' }, storage);
  assert.deepEqual([loadPrefs(storage).budget, loadPrefs(storage).kind], [null, 'res']);
});
