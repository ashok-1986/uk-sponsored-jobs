// Fluid motion after Apple's "Designing Fluid Interfaces" (WWDC 2018): springs that start from the
// on-screen value, inherit the finger's velocity, project momentum, and can be grabbed mid-flight.
// The pure helpers are exported for tests/js/motion.test.mjs; the sheet wiring runs only in a browser.

// Advance a spring by dt seconds. Apple's two designer parameters instead of mass/stiffness/damping:
// damping ratio (1 = settles with no overshoot, < 1 = bounces) and response (seconds; not a duration).
// This is the exact solution of the damped spring, so the motion is identical at any frame rate.
export function springStep({ value, velocity }, target, { damping = 1, response = 0.4 }, dt) {
  const omega = (2 * Math.PI) / response;
  const zeta = Math.min(damping, 1); // overdamped springs feel sluggish, so they are not supported
  const x0 = value - target;
  const decay = Math.exp(-zeta * omega * dt);
  if (zeta === 1) {
    const b = velocity + omega * x0;
    return { value: target + decay * (x0 + b * dt), velocity: decay * (velocity - omega * b * dt) };
  }
  const a = zeta * omega;
  const wd = omega * Math.sqrt(1 - zeta * zeta);
  const s = (velocity + a * x0) / wd;
  const cos = Math.cos(wd * dt);
  const sin = Math.sin(wd * dt);
  return {
    value: target + decay * (x0 * cos + s * sin),
    velocity: decay * ((wd * s - a * x0) * cos - (a * s + wd * x0) * sin),
  };
}

// Where a flick would come to rest, like scroll deceleration (Apple's sample code). px/s in, px out.
export function project(velocity, decelerationRate = 0.998) {
  return ((velocity / 1000) * decelerationRate) / (1 - decelerationRate);
}

// Past a boundary, follow less and less; the result never exceeds `dimension`.
export function rubberband(overshoot, dimension, constant = 0.55) {
  return (overshoot * dimension * constant) / (dimension + constant * Math.abs(overshoot));
}

// Release velocity in px/s from recent {t, y} samples. A finger that paused before lifting has none.
export function releaseVelocity(samples, now) {
  const recent = samples.filter((s) => now - s.t <= 100);
  if (recent.length < 2) return 0;
  const first = recent[0];
  const last = recent[recent.length - 1];
  return last.t > first.t ? ((last.y - first.y) * 1000) / (last.t - first.t) : 0;
}

// An interruptible spring: `to` retargets from the live value and velocity, so there is never a jump
// or a velocity "brick wall"; `set` stops it and places the value directly (for 1:1 dragging).
export class Spring {
  constructor(value, onUpdate) {
    Object.assign(this, { value, velocity: 0, onUpdate, frame: 0 });
  }

  to(target, { velocity = this.velocity, onRest, ...params } = {}) {
    cancelAnimationFrame(this.frame);
    this.velocity = velocity;
    let last = performance.now();
    const tick = (now) => {
      Object.assign(this, springStep(this, target, params, Math.max(now - last, 0) / 1000));
      last = now;
      const done = Math.abs(this.value - target) < 0.5 && Math.abs(this.velocity) < 10;
      if (done) Object.assign(this, { value: target, velocity: 0 });
      this.onUpdate(this.value);
      if (done) onRest?.();
      else this.frame = requestAnimationFrame(tick);
    };
    this.frame = requestAnimationFrame(tick);
  }

  set(value) {
    cancelAnimationFrame(this.frame);
    Object.assign(this, { value, velocity: 0 });
    this.onUpdate(value);
  }
}

// Bottom sheet. Without JavaScript it is a native popover; this adds the motion.
const OVERSCROLL = 80; // px the sheet extends below the screen, matching --sheet-overscroll in the CSS
const TAP_SLOP = 10; // px a finger may wander before a tap becomes a drag

function setupSheet(sheet) {
  const button = document.querySelector(`[popovertarget="${sheet.id}"]`);
  const scrim = sheet.nextElementSibling;
  if (!button || !scrim?.classList.contains("sheet-scrim")) return;
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");

  sheet.popover = "manual"; // we dismiss it ourselves, after the exit animation
  sheet.dataset.motion = "";
  button.removeAttribute("popovertarget");
  button.setAttribute("aria-controls", sheet.id);
  button.setAttribute("aria-expanded", "false");

  let height = 1;
  let open = false;
  let drag = null;

  // One value (y: 0 = open, height = closed) drives the sheet and the scrim, so they never drift apart.
  // With reduced motion the same value cross-fades instead of sliding.
  const render = (y) => {
    const shown = Math.min(Math.max(1 - y / height, 0), 1);
    scrim.style.opacity = shown;
    sheet.style.transform = reduceMotion.matches ? "" : `translateY(${y}px)`;
    sheet.style.opacity = reduceMotion.matches ? shown : "";
  };
  const spring = new Spring(0, render);

  // Bounce only when a flick carried momentum; everything else settles without overshoot.
  const feel = (velocity = 0) =>
    !reduceMotion.matches && Math.abs(velocity) > 300 ? { damping: 0.8, response: 0.3 } : { damping: 1, response: 0.35 };

  function openSheet(velocity) {
    if (!sheet.matches(":popover-open")) {
      sheet.showPopover();
      scrim.hidden = false;
      height = sheet.offsetHeight - OVERSCROLL;
      spring.set(height);
      sheet.querySelector("a, button")?.focus({ preventScroll: true });
    }
    open = true;
    button.setAttribute("aria-expanded", "true");
    spring.to(0, { velocity, ...feel(velocity) });
  }

  function closeSheet(velocity) {
    open = false;
    button.setAttribute("aria-expanded", "false");
    if (sheet.contains(document.activeElement)) button.focus({ preventScroll: true });
    spring.to(height, {
      velocity,
      ...feel(velocity),
      onRest: () => {
        sheet.hidePopover();
        scrim.hidden = true;
      },
    });
  }

  button.addEventListener("click", () => (open ? closeSheet() : openSheet()));
  scrim.addEventListener("click", () => closeSheet());
  document.addEventListener("keydown", (e) => {
    if (open && e.key === "Escape") closeSheet();
  });

  sheet.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    drag = { id: e.pointerId, startY: e.clientY, origin: 0, active: false, samples: [] };
  });

  sheet.addEventListener("pointermove", (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    if (!drag.active) {
      if (Math.abs(e.clientY - drag.startY) < TAP_SLOP) return;
      // Commit to a drag: grab the sheet where it is on screen right now, even mid-animation.
      Object.assign(drag, { active: true, startY: e.clientY, origin: spring.value });
      sheet.setPointerCapture(e.pointerId);
    }
    drag.samples.push({ t: e.timeStamp, y: e.clientY });
    if (drag.samples.length > 12) drag.samples.shift();
    const y = drag.origin + e.clientY - drag.startY;
    spring.set(y < 0 ? rubberband(y, OVERSCROLL) : y); // 1:1 downwards, resisting upwards
  });

  const release = (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const { active, samples } = drag;
    drag = null;
    if (!active) return; // it was a tap: let the link or button work
    const velocity = releaseVelocity(samples, e.timeStamp);
    // Decide from where the flick is heading, not where the finger let go, then hand the velocity on.
    if (spring.value + project(velocity) > height / 2) closeSheet(velocity);
    else openSheet(velocity);
    // A drag is not a tap: swallow the click the browser may fire on the link under the finger.
    const swallow = (ev) => ev.preventDefault();
    sheet.addEventListener("click", swallow, { capture: true, once: true });
    setTimeout(() => sheet.removeEventListener("click", swallow, { capture: true }));
  };
  sheet.addEventListener("pointerup", release);
  sheet.addEventListener("pointercancel", release);
}

if (typeof document !== "undefined") document.querySelectorAll(".sheet[popover]").forEach(setupSheet);
