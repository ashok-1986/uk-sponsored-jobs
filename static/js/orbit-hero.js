// How it works opening: a head in a ring of curved glass cards that turns slowly.
// Ported from the "Orbit Hero" by @floodesign on 21st.dev, as plain JavaScript (this is a Django site).
// The design is a fixed 1440 x 981 stage; it is scaled to the width of the section. No inline styles or
// scripts in the markup (CSP): every style below is set through the CSSOM.

const root = document.querySelector("[data-orbit-hero]");
const spin = root ? root.querySelector("[data-orbit-spin]") : null;

// [angle, arc, y, height, kind, extra]. Kinds: card (icon, title, copy), tile (a neutral colour), drk, glass.
const PANELS = [
  [-18.1, 33.5, -34.3, 84.2, "card", ["ic-g", "Licence", "Holds one, or not.", true]],
  [-4.9, 29.2, 102, 74.5, "card", ["ic-p", "Routes", "Not all the same."]],
  [47.3, 38.9, 43.6, 74.1, "card", ["ic-o", "Rating", "A or B."]],
  [-41.5, 29.6, 86.4, 89.7, "tile", "tile-a"],
  [44.3, 29, 157.6, 75.6, "tile", "tile-b"],
  [-103.8, 24, -30, 92, "card", ["ic-b", "Town", "Holder's address."]],
  [112.6, 20.8, -22, 90, "drk"],
  [-105.2, 21, 90.9, 73, "tile", "tile-c"],
  [-127.3, 16, 72.5, 78, "glass"],
  [115.5, 25, 120, 70, "card", ["ic-k", "Names", "Matched to firms."]],
  [150, 22, -30, 92, "card", ["ic-t", "Dates", "Every run is dated."]],
  [178, 26, 70, 84, "tile", "tile-a"],
  [-150, 22, -25, 100, "glass"],
  [-175, 18, 150, 50, "glass"],
];

const CHAT =
  '<svg viewBox="0 0 12 12"><path d="M6 1.3C3.2 1.3 1.2 3.1 1.2 5.4c0 1.2.6 2.3 1.6 3l-.4 2 2.1-1.1c.5.1 1 .2 1.5.2 2.8 0 4.8-1.8 4.8-4.1S8.8 1.3 6 1.3z" fill="#fff"/></svg>';

function div(className) {
  const el = document.createElement("div");
  el.className = className;
  return el;
}

// The face of one strip of a panel: a card with an icon, a title and a line, or a plain shape.
function face(kind, extra, width, height) {
  const pn = div("pn " + (kind === "tile" ? "tile " + extra : kind === "card" ? "glass" + (extra[3] ? " haze" : "") : kind));
  pn.style.width = width + "px";
  pn.style.height = height + "px";
  if (kind === "card") {
    const ct = div("ct");
    const icon = document.createElement("i");
    icon.className = extra[0];
    icon.innerHTML = CHAT;
    const title = document.createElement("b");
    title.textContent = extra[1];
    title.style.top = height / 2 - 21 + "px";
    const copy = document.createElement("small");
    copy.textContent = extra[2];
    copy.style.top = height / 2 + 4 + "px";
    ct.append(icon, title, copy);
    pn.append(ct);
  }
  return pn;
}

function init(root, spin) {
  const stillQuery = matchMedia("(prefers-reduced-motion: reduce)");

  // Scale the 1440px stage to the section's width.
  const setScale = () => root.style.setProperty("--oh-s", String(root.clientWidth / 1440));
  setScale();
  new ResizeObserver(setScale).observe(root);

  if (navigator.webdriver || /[?&]still/.test(location.search) || stillQuery.matches) root.classList.add("still");

  // A ring of curved glass panels around the head. Each panel is cut into thin vertical strips placed on a
  // cylinder of radius R, so it bends. The ring is tilted (on .orb) and seen from below.
  const R = 339;
  const MAXSTEP = 3.4;
  const SPEED = 360 / 46;
  const rad = Math.PI / 180;
  const path = div("path");
  path.style.cssText = `width:${2 * (R + 3)}px;height:${2 * (R + 3)}px;left:${-(R + 3)}px;top:${-(R + 3)}px;transform:translateY(-52px) rotateX(90deg)`;
  spin.parentNode.insertBefore(path, spin);

  const panels = PANELS.map(([phi, arc, y, height, kind, extra]) => {
    const n = Math.ceil(arc / MAXSTEP);
    const d = arc / n;
    const width = R * arc * rad;
    const slice = width / n;
    const chord = 2 * R * Math.sin((d * rad) / 2) + 1.2;
    const el = div("pnl");
    for (let i = 0; i < n; i++) {
      const a = phi - arc / 2 + d * (i + 0.5);
      const st = div("st");
      st.style.width = chord.toFixed(2) + "px";
      st.style.height = height + "px";
      st.style.left = (-chord / 2).toFixed(2) + "px";
      st.style.top = y - height / 2 + "px";
      st.style.transform = `rotateY(${a.toFixed(3)}deg) translateZ(${(R * Math.cos((d * rad) / 2)).toFixed(2)}px)`;
      const inner = document.createElement("div");
      inner.style.position = "absolute";
      inner.style.top = "0";
      inner.style.left = (-(i * slice) - (chord - slice) / 2).toFixed(2) + "px";
      inner.append(face(kind, extra, width.toFixed(1), height));
      st.append(inner);
      el.append(st);
    }
    spin.append(el);
    return { el, phi, back: null };
  });

  const place = (angle) => {
    spin.style.transform = `rotateY(${angle.toFixed(2)}deg)`;
    for (const p of panels) {
      const back = Math.cos((p.phi + angle) * rad) < 0.02;
      if (back !== p.back) {
        p.back = back;
        p.el.classList.toggle("bk", back);
      }
    }
  };
  place(0);

  let raf = 0;
  let t0 = 0;
  let angle = 0;
  const frame = (now) => {
    angle = ((now - t0) / 1000) * SPEED;
    place(angle);
    raf = requestAnimationFrame(frame);
  };
  const start = () => {
    if (raf || root.classList.contains("still") || document.hidden) return;
    t0 = performance.now() - (angle / SPEED) * 1000;
    raf = requestAnimationFrame(frame);
  };
  const stop = () => {
    cancelAnimationFrame(raf);
    raf = 0;
  };
  // Only turn while the section is on screen and the tab is in front.
  new IntersectionObserver(([entry]) => (entry.isIntersecting ? start() : stop())).observe(root);
  document.addEventListener("visibilitychange", () => (document.hidden ? stop() : start()));
  stillQuery.addEventListener("change", () => {
    root.classList.toggle("still", stillQuery.matches);
    if (stillQuery.matches) stop();
    else start();
  });
}

if (root && spin) init(root, spin);
