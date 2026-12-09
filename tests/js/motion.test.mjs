// Run with: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { project, releaseVelocity, rubberband, springStep } from "../../static/js/motion.js";

function simulate(params, { from = 0, to = 100, velocity = 0, seconds = 2 } = {}) {
  let state = { value: from, velocity };
  let peak = from;
  for (let t = 0; t < seconds; t += 1 / 240) {
    state = springStep(state, to, params, 1 / 240);
    peak = Math.max(peak, state.value);
  }
  return { ...state, peak };
}

test("a critically damped spring settles on the target without overshoot", () => {
  const result = simulate({ damping: 1, response: 0.4 });
  assert.ok(Math.abs(result.value - 100) < 0.01);
  assert.ok(result.peak <= 100.01, `peaked at ${result.peak}`);
});

test("an under-damped spring overshoots, then settles", () => {
  const result = simulate({ damping: 0.8, response: 0.3 });
  assert.ok(result.peak > 101, `peaked at ${result.peak}`);
  assert.ok(Math.abs(result.value - 100) < 0.01);
});

test("the motion is the same at any frame rate", () => {
  const params = { damping: 0.8, response: 0.3 };
  const oneJump = springStep({ value: 0, velocity: 0 }, 100, params, 0.5);
  let stepped = { value: 0, velocity: 0 };
  for (let i = 0; i < 120; i++) stepped = springStep(stepped, 100, params, 0.5 / 120);
  assert.ok(Math.abs(oneJump.value - stepped.value) < 1e-6);
  assert.ok(Math.abs(oneJump.velocity - stepped.velocity) < 1e-6);
});

test("a smaller response gets closer to the target in the same time", () => {
  const snappy = simulate({ damping: 1, response: 0.2 }, { seconds: 0.2 });
  const slow = simulate({ damping: 1, response: 0.6 }, { seconds: 0.2 });
  assert.ok(snappy.value > slow.value);
});

test("the finger's velocity carries into the spring", () => {
  const thrown = springStep({ value: 0, velocity: 800 }, 0, { damping: 1, response: 0.4 }, 1 / 240);
  assert.ok(thrown.value > 0, "keeps moving the way it was thrown before the spring pulls it back");
});

test("momentum projection matches Apple's deceleration formula", () => {
  assert.equal(Math.round(project(1000)), 499);
  assert.equal(project(0), 0);
  assert.equal(project(-1000), -project(1000));
  assert.ok(project(1000, 0.99) < project(1000), "a lower rate stops sooner");
});

test("rubber-banding resists more the further you pull and never passes its limit", () => {
  const near = rubberband(50, 80);
  const far = rubberband(100, 80);
  assert.ok(near > 0 && near < 50);
  assert.ok(far > near && far - near < near);
  assert.ok(rubberband(1e6, 80) < 80);
  assert.equal(rubberband(-50, 80), -near);
});

test("release velocity uses only the last 100ms of movement", () => {
  const samples = [{ t: 0, y: 0 }, { t: 500, y: 0 }, { t: 550, y: 25 }, { t: 600, y: 50 }];
  assert.equal(releaseVelocity(samples, 600), 500);
  assert.equal(releaseVelocity([{ t: 0, y: 0 }, { t: 10, y: 50 }], 400), 0, "a pause before lifting is not a flick");
  assert.equal(releaseVelocity([], 0), 0);
});
