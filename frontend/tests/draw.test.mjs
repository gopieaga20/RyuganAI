import test from 'node:test';
import assert from 'node:assert/strict';
import { timeToLogical, logicalToTime, distanceTo, moved, barOf, endsOf, coordinateAt, clicksFor, EXT_LEVELS } from '../js/draw-utils.js';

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

// chart times are India time, so Date.UTC reads as the clock on the axis
const at = (day, h, m = 0) => Date.UTC(2026, 11, day, h, m) / 1000;                 // 7 Dec 2026 is a Monday
const five = [at(7, 15, 20), at(7, 15, 25), at(8, 9, 15), at(8, 9, 20), at(8, 9, 25)];

test('a point sits on the candle that contains its time', () => {
  assert.equal(barOf(five, at(8, 9, 20)), 3);
  assert.equal(barOf(five, at(8, 9, 24)), 3);                       // a 1-minute point inside the 09:20 candle
  assert.equal(barOf(five, at(7, 15, 29)), 1);                      // the day's last candle, not the next morning's
  assert.equal(barOf(five, at(8, 0, 0)), 2);                        // a daily chart's stamp: that date's first candle
  const daily = [at(4, 9, 15), at(7, 9, 15), at(8, 9, 15)];
  assert.equal(barOf(daily, at(7, 14, 37)), 1);                     // Monday afternoon is Monday's candle
  assert.equal(barOf([], 5), null);
});

test('two ends in one candle keep their places inside it', () => {
  assert.deepEqual(endsOf(five, { time: at(8, 9, 16) }, { time: at(8, 9, 22) }), [2, 3]);
  const [a, b] = endsOf(five, { time: at(8, 9, 21) }, { time: at(8, 9, 24) });
  assert.ok(a > 3 && b > a && b < 4);
});

test('the library places whole bars only, so a fraction is worked out between two', () => {
  const whole = i => (Number.isInteger(i) ? 100 + i * 10 : 0);      // as lightweight-charts 4.2 answers
  assert.equal(coordinateAt(3, whole), 130);
  assert.equal(coordinateAt(3.4, whole), 134);
  assert.equal(coordinateAt(-1.5, whole), 85);
});

test('older than the loaded bars, nights and weekends are not counted', () => {
  assert.equal(timeToLogical(five, at(7, 15, 0)), -4);              // 20 minutes before the first candle
  assert.equal(timeToLogical(five, at(4, 15, 20)), -75);            // Friday, same time: one session of 75 candles, not a weekend of them
  assert.equal(logicalToTime(five, -75), at(4, 15, 20));
  assert.equal(timeToLogical(five, logicalToTime(five, 80)), 80);   // and past the last candle
});

test('the trend-based Fib extension: three clicks, levels laid off from the third point', () => {
  assert.deepEqual([clicksFor('hline'), clicksFor('fib'), clicksFor('fibext')], [1, 2, 3]);
  assert.ok(EXT_LEVELS.includes(0.618) && EXT_LEVELS.includes(1.618));
  const a = { x: 0, y: 100 }, b = { x: 50, y: 0 }, c = { x: 80, y: 60 };          // a rise of 100 px, then a pullback
  assert.equal(distanceTo('fibext', { x: 100, y: 60 - 100 * 1.618 }, a, b, c), 0);   // on the 1.618 line
  assert.ok(distanceTo('fibext', { x: 100, y: 25 }, a, b, c) > 7);                   // between two lines
  const s = moved({ type: 'fibext', a: { time: 0, price: 1 }, b: { time: 300, price: 2 }, c: { time: 600, price: 3 } }, times, 1, 1);
  assert.deepEqual(s.c, { time: 900, price: 4 });
});
