import test from 'node:test';
import assert from 'node:assert/strict';
import { PAGES, parseRoute, hashFor, titleFor } from '../js/route.js';

test('every page round-trips through its address', () => {
  for (const p of PAGES) assert.equal(parseRoute(hashFor(p)), p);
});

test('addresses are forgiving', () => {
  assert.equal(parseRoute('#/paper'), 'paper');
  assert.equal(parseRoute('#paper'), 'paper');
  assert.equal(parseRoute('#/Live'), 'live');
  assert.equal(parseRoute('#/paper/results'), 'paper');
  assert.equal(parseRoute('#/backtest'), 'backtest');             // back as the CPR sweep backtest
  assert.equal(parseRoute('#/signals'), 'dash');                  // removed pages fall back to the dashboard
  assert.equal(parseRoute('#/paper?x=1'), 'paper');
});

test('unknown, empty or odd addresses open the dashboard and never throw', () => {
  for (const h of ['', '#', '#/', '#/nonsense', '#/__proto__', null, undefined, 42, '#//paper']) assert.equal(parseRoute(h), 'dash');
});

test('every page has a title', () => {
  for (const p of PAGES) assert.match(titleFor(p), /· R-Yugan Pro$/);
});

test('the profile page has an address and a title', () => {
  assert.equal(parseRoute('#/profile'), 'profile');
  assert.equal(titleFor('profile'), 'Profile · R-Yugan Pro');
});
