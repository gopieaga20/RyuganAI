import test from 'node:test';
import assert from 'node:assert/strict';
import { timeToLogical, logicalToTime, distanceTo, moved } from '../js/draw-utils.js';

const times = [0, 300, 600, 900, 90000];                       // a night between the last two bars

test('a time keeps its place between and beyond the bars', () => {
  assert.equal(timeToLogical(times, 600), 2);
  assert.equal(timeToLogical(times, 450), 1.5);
  assert.equal(timeToLogical(times, -300), -1);
  assert.equal(timeToLogical(times, 90600), 6);
  assert.equal(timeToLogical([], 5), null);
  for (const logical of [-2, 0, 1.5, 3, 4, 7]) assert.equal(timeToLogical(times, logicalToTime(times, logical)), logical);
});

test('how far a click is from each kind of drawing', () => {
  const a = { x: 0, y: 0 }, b = { x: 10, y: 10 };
  assert.equal(distanceTo('hline', { x: 500, y: 3 }, a), 3);
  assert.equal(distanceTo('vline', { x: 4, y: 500 }, a), 4);
  assert.equal(distanceTo('trend', { x: 5, y: 5 }, a, b), 0);
  assert.ok(distanceTo('trend', { x: 20, y: 20 }, a, b) > 14);              // past the end of a segment
  assert.equal(distanceTo('ray', { x: 20, y: 20 }, a, b), 0);               // a ray goes on
  assert.ok(distanceTo('ray', { x: -5, y: -5 }, a, b) > 7);                 // but not backwards
  assert.equal(distanceTo('rect', { x: 10, y: 5 }, a, b), 0);               // its edge
  assert.equal(distanceTo('rect', { x: 5, y: 5 }, a, b), 5);                // its middle is not a hit
  assert.equal(distanceTo('fib', { x: 5, y: 5 }, a, b), 0);                 // the 50% line
});

test('moving a drawing shifts both ends by bars and price', () => {
  const s = moved({ id: '1', type: 'trend', a: { time: 0, price: 10 }, b: { time: 300, price: 20 } }, times, 1, 5);
  assert.deepEqual([s.a, s.b], [{ time: 300, price: 15 }, { time: 600, price: 25 }]);
  assert.equal(moved({ type: 'hline', a: { time: 0, price: 10 } }, times, 0, -1).b, undefined);
});
