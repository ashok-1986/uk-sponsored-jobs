// Pathway hero: many thin streams grow across a ground plane in perspective and merge
// into one trunk that runs to the horizon. The camera flies forward and stops, step tags
// rise on the streams, and light pulses keep drifting toward the vanishing point.
//
// Adapted from the "Data Confluence Hero" idea (21st.dev, @automateflows), rewritten as plain
// JavaScript for this Django site: light theme only, colours read from tokens.css, no inline
// styles or scripts (CSP), and the headline is never hidden while the scene plays.

const root = document.querySelector("[data-pathway-hero]");
const canvases = root ? [...root.querySelectorAll("canvas[data-layer]")] : [];

if (root && canvases.length === 4) {
  init(root, canvases);
}

function init(root, [farCv, midCv, nearCv, tagCv]) {
  // Scene constants, in a 1920 x 1080 reference frame.
  const FRAME_W = 1920;
  const FRAME_H = 1080;
  const FOCAL = 1100;
  const CAM_H = 220;
  const HORIZON = FRAME_H * 0.39;
  const NEAR_Z = 1000;
  const FAR_Z = 2600;
  const CLIP_Z = 140;
  const STEP = 18;
  const INTRO = 180;
  const POLE_H = 46;
  const CAMERA_TRAVEL = 950;
  const TRIBUTARIES = 11;
  const FLOW_SPEED = 1;
  const GLOW = 1;
  const DEPTH_BLUR = 11;
  const GROUND_POINTS = 28;

  const tags = [...root.querySelectorAll("[data-pathway-tags] li")].map((li) => ({
    id: li.dataset.id || "",
    label: li.textContent.trim(),
  }));

  const CONTOURS = [1500, 2100, 2800, 3700, 4900, 6500, 8600, 11500];

  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const outCubic = (t) => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
  const smooth = (a, b, v) => {
    const t = clamp((v - a) / (b - a), 0, 1);
    return t * t * (3 - 2 * t);
  };
  const mod = (a, n) => ((a % n) + n) % n;

  function rng(seed) {
    return () => {
      seed = (seed + 0x6d2b79f5) | 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function bezierEase(x1, y1, x2, y2) {
    const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
    const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
    const sx = (t) => ((ax * t + bx) * t + cx) * t;
    const dx = (t) => (3 * ax * t + 2 * bx) * t + cx;
    return (x) => {
      let t = x;
      for (let i = 0; i < 8; i++) {
        const d = dx(t);
        if (Math.abs(d) < 1e-6) break;
        t -= (sx(t) - x) / d;
      }
      t = clamp(t, 0, 1);
      return ((ay * t + by) * t + cy) * t;
    };
  }
  const cameraEase = bezierEase(0.3, 0.3, 0.55, 1);

  function catmull(points, per = 30) {
    const out = [];
    for (let i = 0; i < points.length - 1; i++) {
      const p0 = points[i - 1] ?? points[i];
      const p1 = points[i];
      const p2 = points[i + 1];
      const p3 = points[i + 2] ?? p2;
      for (let j = 0; j < per; j++) {
        const t = j / per, t2 = t * t, t3 = t2 * t;
        const f = (a, b, c, d) =>
          0.5 * (2 * b + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (-a + 3 * b - 3 * c + d) * t3);
        out.push({ x: f(p0.x, p1.x, p2.x, p3.x), z: f(p0.z, p1.z, p2.z, p3.z) });
      }
    }
    out.push(points[points.length - 1]);
    return out;
  }

  function bezier(p0, p1, p2, p3, n = 160) {
    const out = [];
    for (let i = 0; i <= n; i++) {
      const t = i / n, u = 1 - t;
      const a = u * u * u, b = 3 * u * u * t, c = 3 * u * t * t, d = t * t * t;
      out.push({ x: a * p0.x + b * p1.x + c * p2.x + d * p3.x, z: a * p0.z + b * p1.z + c * p2.z + d * p3.z });
    }
    return out;
  }

  // Equal arc-length samples, so every segment covers the same world distance.
  function resample(dense, step) {
    const pts = [dense[0]];
    let acc = 0;
    for (let i = 1; i < dense.length; i++) {
      let a = dense[i - 1];
      const b = dense[i];
      let seg = Math.hypot(b.x - a.x, b.z - a.z);
      while (acc + seg >= step) {
        const t = (step - acc) / seg;
        const p = { x: a.x + (b.x - a.x) * t, z: a.z + (b.z - a.z) * t };
        pts.push(p);
        a = p;
        seg = Math.hypot(b.x - a.x, b.z - a.z);
        acc = 0;
      }
      acc += seg;
    }
    const last = dense[dense.length - 1];
    if (Math.hypot(last.x - pts[pts.length - 1].x, last.z - pts[pts.length - 1].z) > step * 0.25) pts.push(last);
    const xs = new Float32Array(pts.length);
    const zs = new Float32Array(pts.length);
    const cum = new Float32Array(pts.length);
    pts.forEach((p, i) => {
      xs[i] = p.x;
      zs[i] = p.z;
      if (i > 0) cum[i] = cum[i - 1] + Math.hypot(p.x - pts[i - 1].x, p.z - pts[i - 1].z);
    });
    return { xs, zs, cum, len: cum[cum.length - 1] };
  }

  function indexAtZ(s, z) {
    let lo = 0, hi = s.zs.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (s.zs[mid] < z) lo = mid + 1;
      else hi = mid;
    }
    return clamp(lo, 1, s.zs.length - 2);
  }

  // The trunk, in world units (x across, z away from the camera).
  const TRUNK = [
    { x: -520, z: -200 }, { x: -420, z: 300 }, { x: -180, z: 1100 }, { x: 120, z: 2100 },
    { x: 420, z: 3300 }, { x: 760, z: 4600 }, { x: 1320, z: 5900 }, { x: 1180, z: 7300 },
    { x: 1500, z: 8600 }, { x: 1900, z: 9200 }, { x: 2350, z: 10800 }, { x: 2800, z: 12400 },
    { x: 3250, z: 14000 }, { x: 3700, z: 15600 },
  ];

  const DUST = (() => {
    const r = rng(77);
    return Array.from({ length: 90 }, () => [(r() - 0.4) * 9000, r() * 900 - 60, 500 + r() * 9000]);
  })();

  function buildContours(trunk) {
    const TILT = 0.06;
    const trunkAt = (z) => {
      const i = indexAtZ(trunk, z);
      const dx = trunk.xs[i + 1] - trunk.xs[i - 1];
      const dz = trunk.zs[i + 1] - trunk.zs[i - 1];
      const l = Math.hypot(dx, dz) || 1;
      return { x: trunk.xs[i], z: trunk.zs[i], dx: dx / l, dz: dz / l };
    };
    return CONTOURS.map((cz) => {
      let tx = trunkAt(cz).x;
      for (let k = 0; k < 3; k++) tx = trunkAt(cz + tx * TILT).x;
      const w = 100 + 0.12 * Math.max(cz - 950, 0);
      const rise = w * 1.1;
      const end = trunkAt(cz + tx * TILT + rise);
      const pieces = [];
      for (const side of [-1, 1]) {
        const pts = [];
        const x0 = tx + side * w;
        const outer = side < 0 ? -7000 : 9000;
        for (let x = outer; side < 0 ? x < x0 : x > x0; x -= side * 250) pts.push({ x, z: cz + x * TILT });
        const p0 = { x: x0, z: cz + x0 * TILT };
        const c1 = { x: x0 - side * w * 0.55, z: p0.z - side * w * 0.55 * TILT };
        const c2 = { x: end.x - end.dx * rise * 0.8, z: end.z - end.dz * rise * 0.8 };
        for (let k = 0; k <= 16; k++) {
          const t = k / 16;
          const u = 1 - t;
          const a = u * u * u, b = 3 * u * u * t, c = 3 * u * t * t, d = t * t * t;
          pts.push({ x: a * p0.x + b * c1.x + c * c2.x + d * end.x, z: a * p0.z + b * c1.z + c * c2.z + d * end.z });
        }
        pieces.push(pts);
      }
      return pieces;
    });
  }

  function buildStreams(count) {
    const r = rng(20261201);
    const trunk = {
      ...resample(catmull(TRUNK), STEP),
      width: 9, trunk: true, start: 0, dur: 36, spacing: 1100, phase: 0, speed: 34,
    };
    const streams = [trunk];
    let t0 = 5;
    for (let i = 0; i < count; i++) {
      const close = i === 0;
      const u = clamp((i - 0.5 + (r() - 0.5) * 0.6) / Math.max(1, count - 1), 0, 1);
      const joinZ = close ? 1700 : 1500 + 8200 * Math.pow(u, 1.25);
      const side = close ? 1 : (i % 2 === 0 ? 1 : -1) * (r() < 0.18 ? -1 : 1);
      const L = close ? 1900 : 1100 + r() * 1500 + joinZ * 0.18;
      const ji = indexAtZ(trunk, joinZ);
      const J = { x: trunk.xs[ji], z: trunk.zs[ji] };
      let tx = trunk.xs[ji + 1] - trunk.xs[ji - 1];
      let tz = trunk.zs[ji + 1] - trunk.zs[ji - 1];
      const tl = Math.hypot(tx, tz);
      tx /= tl;
      tz /= tl;
      const sz = joinZ - L * (0.7 + r() * 0.25);
      const si = indexAtZ(trunk, sz);
      const sx = trunk.xs[si] + side * (close ? 640 : L * (0.55 + r() * 0.6));
      const p0 = { x: sx, z: sz };
      const p1 = { x: sx + side * L * 0.1 * (r() - 0.3), z: sz + L * 0.38 };
      const p2 = { x: J.x - tx * L * 0.42, z: J.z - tz * L * 0.42 };
      t0 += 3 + r() * 3;
      const spacing = 520 + r() * 700;
      streams.push({
        ...resample(bezier(p0, p1, p2, J), STEP),
        width: close ? 3.2 : 2.4 + r(),
        trunk: false, start: t0, dur: 26 + r() * 8, spacing, phase: r() * spacing, speed: 22 + r() * 14,
      });
    }
    return streams;
  }

  function buildGroundPoints(streams, nodeCount) {
    const r = rng(4242);
    const clearOf = (x, z, gap) => {
      for (const st of streams) {
        for (let i = 0; i < st.xs.length; i += 3) {
          if (Math.abs(st.zs[i] - z) < gap && Math.abs(st.xs[i] - x) < gap) return false;
        }
      }
      return true;
    };
    const nodes = [];
    let guard = 0;
    while (nodes.length < nodeCount && guard++ < 2000) {
      const cz = CONTOURS[Math.floor(r() * (CONTOURS.length - 1))];
      const x = 110 + (r() * 2 - 1) * Math.max(cz - 950, 400) * 0.95;
      const z = cz + x * 0.06;
      if (!clearOf(x, z, 220)) continue;
      if (nodes.some((n) => Math.abs(n.z - z) < 200 && Math.abs(n.x - x) < Math.max(cz - 950, 400) * 0.22)) continue;
      nodes.push({ x, z, appear: 16 + nodes.length * 2.5 + r() * 6, phase: r() * Math.PI * 2, size: 0.8 + r() * 0.5 });
    }
    const specks = Array.from({ length: 320 }, () => {
      const z = 700 + Math.pow(r(), 0.8) * 11000;
      return { x: 110 + (r() * 2 - 1) * Math.max(z - 950, 300) * 1.1, z, a: 0.3 + r() * 0.7 };
    });
    return { nodes, specks };
  }

  const reachFrame = (s, at) => s.start + (1 - Math.cbrt(1 - clamp(at / s.len, 0, 1))) * s.dur;
  const hit = (a, b, m = 14) => a.x0 < b.x1 + m && b.x0 < a.x1 + m && a.y0 < b.y1 + m && b.y0 < a.y1 + m;

  // Where the headline and the buttons sit, so tags stay clear of them.
  const NO_GO = [
    { x0: 0, y0: 0, x1: 980, y1: HORIZON - 6 },
    { x0: 0, y0: FRAME_H - 380, x1: 820, y1: FRAME_H },
  ];

  // Each tag is lifted a little higher than the one before, so 1 to 6 climb the route like steps.
  const LIFT = 46;

  function tagBox(x, z, camX, camZ, lift) {
    const zp = z - camZ;
    if (zp < 420) return null;
    const sc = clamp(1500 / zp, 1, 1.7);
    const gx = FRAME_W / 2 + (FOCAL * (x - camX)) / zp;
    const gy = HORIZON + (FOCAL * CAM_H) / zp;
    const top = gy - (POLE_H * FOCAL) / zp - 26 * sc - 34 * sc - lift;
    return { x0: gx - 14 * sc, y0: top, x1: gx - 14 * sc + 250 * sc, y1: top + 36 * sc }; // the capsule only, not the pole
  }

  function placeTags(streams, list, camZ) {
    const appear = [44, 52, 61, 67, 79, 90, 96, 100];
    const targets = [1050, 1700, 2500, 3500, 4600, 5800, 7000, 8200];
    const camX = 110;
    const trunk = streams[0]; // tags sit on the one route, so 1 to 6 read as a path
    const chosen = [];
    for (let k = 0; k < Math.min(list.length, targets.length); k++) {
      const lift = k * LIFT;
      let best = null;
      let bestScore = Infinity;
      for (let i = 4; i < trunk.xs.length - 4; i += 4) {
        const box = tagBox(trunk.xs[i], trunk.zs[i], camX, camZ, lift);
        if (!box) continue;
        if (box.x0 < 60 || box.x1 > FRAME_W - 40) continue;
        if (NO_GO.some((b) => hit(b, box, 0))) continue;
        if (chosen.some((o) => hit(o.box, box))) continue;
        const score = Math.abs(trunk.zs[i] - camZ - targets[k]);
        if (score < bestScore) {
          bestScore = score;
          best = { i, box, lift, k };
        }
      }
      if (best && bestScore < 1200) chosen.push(best);
    }
    return chosen.map(({ i, lift, k }) => ({
      x: trunk.xs[i], z: trunk.zs[i], lift, appear: Math.max(appear[k], reachFrame(trunk, trunk.cum[i]) + 2), tag: list[k],
    }));
  }

  // Resolve any CSS colour to RGB through a 1px canvas.
  const probe = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  function toRgb(color) {
    probe.clearRect(0, 0, 1, 1);
    probe.fillStyle = "#000";
    probe.fillStyle = color;
    probe.fillRect(0, 0, 1, 1);
    const d = probe.getImageData(0, 0, 1, 1).data;
    return [d[0], d[1], d[2]];
  }
  const mix = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));
  const css = (c) => `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
  const clear = (c) => `rgba(${c[0]}, ${c[1]}, ${c[2]}, 0)`;

  // Brand colours come from tokens.css, so a palette change there reaches the hero.
  const tokens = getComputedStyle(document.documentElement);
  const token = (name, fallback) => tokens.getPropertyValue(name).trim() || fallback;
  const bg = toRgb(token("--color-canvas", "#e5e4e0"));
  const fg = toRgb(token("--color-ink", "#1d1d1d"));
  const accent = toRgb(token("--color-marker", "#facb0e"));
  const trunkRgb = mix(accent, fg, 0.1);
  const palette = {
    bg: css(bg),
    fg: css(fg),
    line: css(mix(fg, accent, 0.45)),
    trunk: css(trunkRgb),
    pulse: css(mix(accent, fg, 0.18)),
    glow: css(accent),
    clear: clear(trunkRgb),
  };

  const streams = buildStreams(TRIBUTARIES);
  const contours = buildContours(streams[0]);
  const ground = buildGroundPoints(streams, GROUND_POINTS);
  const anchors = placeTags(streams, tags, CAMERA_TRAVEL);

  const [far, mid, near, tagc] = [farCv, midCv, nearCv, tagCv].map((c) => c.getContext("2d"));
  const reducedQuery = matchMedia("(prefers-reduced-motion: reduce)");
  const maxN = Math.max(...streams.map((st) => st.xs.length)) + 2;
  const bufX = new Float32Array(maxN);
  const bufY = new Float32Array(maxN);
  const bufZ = new Float32Array(maxN);
  const bufS = new Float32Array(maxN);
  const bufW = new Float32Array(maxN);
  const bufNX = new Float32Array(maxN);
  const bufNY = new Float32Array(maxN);

  let W = 0, H = 0, dpr = 1, scale = 1, offX = 0, offY = 0, capsuleW = 0;
  const monoFont = 'ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace';
  const sansFont = getComputedStyle(root).fontFamily || "system-ui, sans-serif";

  function measure() {
    tagc.font = `600 19px ${monoFont}`;
    const idW = Math.max(...anchors.map((a) => tagc.measureText(a.tag.id).width), 0);
    tagc.font = `500 19px ${sansFont}`;
    const labelW = Math.max(...anchors.map((a) => tagc.measureText(a.tag.label).width), 0);
    capsuleW = 18 + 10 + 10 + idW + 12 + labelW + 16;
  }

  // On phones the scene gets its own band between the headline and the small text, so nothing
  // runs behind the copy. Elsewhere it fills the whole hero.
  const band = root.querySelector("[data-pathway-band]");
  const phone = matchMedia("(max-width: 40rem)");

  function resize() {
    const rect = root.getBoundingClientRect();
    const bandRect = band && phone.matches ? band.getBoundingClientRect() : null;
    W = bandRect ? bandRect.width : rect.width;
    H = bandRect ? bandRect.height : rect.height;
    for (const c of [farCv, midCv, nearCv, tagCv]) {
      c.style.inset = bandRect ? "auto" : "";
      c.style.left = bandRect ? "0px" : "";
      c.style.top = bandRect ? `${bandRect.top - rect.top}px` : "";
      c.style.width = bandRect ? `${W}px` : "";
      c.style.height = bandRect ? `${H}px` : "";
    }
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    scale = Math.max(W / FRAME_W, H / FRAME_H);
    // On narrow screens shift the crop right so the trunk and the vanishing point stay in view.
    const aspect = W / Math.max(1, H);
    const focusX = FRAME_W / 2 + 120 * clamp(1.5 - aspect, 0, 1);
    offX = W / 2 - focusX * scale;
    offY = H * 0.39 - HORIZON * scale;
    for (const c of [farCv, midCv, nearCv, tagCv]) {
      c.width = Math.round(W * dpr);
      c.height = Math.round(H * dpr);
    }
    farCv.style.filter = `blur(${1.2 * scale}px)`;
    nearCv.style.filter = `blur(${DEPTH_BLUR * scale}px)`;
  }

  function draw(f) {
    const camT = cameraEase(clamp(f / INTRO, 0, 1));
    const camZ = CAMERA_TRAVEL * camT;
    const camX = -140 + 250 * camT;
    const glowK = GLOW * 0.6;
    const flowF = Math.max(0, f) * FLOW_SPEED;
    const FCH = FOCAL * CAM_H;

    for (const ctx of [far, mid, near, tagc]) {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height);
      ctx.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * offX, dpr * offY);
      ctx.lineCap = "butt";
      ctx.globalCompositeOperation = "source-over";
    }

    // Horizon haze and the light at the vanishing point.
    const vpx = FRAME_W / 2 + FOCAL * (450 / 1600);
    const haze = far.createLinearGradient(0, HORIZON - 70, 0, HORIZON + 120);
    haze.addColorStop(0, palette.clear);
    haze.addColorStop(0.4, palette.trunk);
    haze.addColorStop(1, palette.clear);
    far.globalAlpha = 0.05;
    far.fillStyle = haze;
    far.fillRect(-FRAME_W, HORIZON - 70, FRAME_W * 3, 190);

    const sky = 0.55 + 0.45 * smooth(0, INTRO, f);
    far.save();
    far.translate(vpx, HORIZON);
    far.scale(2.1, 1);
    const halo = far.createRadialGradient(0, 0, 0, 0, 0, 420);
    halo.addColorStop(0, palette.trunk);
    halo.addColorStop(0.45, palette.trunk);
    halo.addColorStop(1, palette.clear);
    far.globalAlpha = 0.1 * sky * clamp(GLOW, 0, 2);
    far.fillStyle = halo;
    far.fillRect(-420, -420, 840, 420);
    far.restore();

    const hz = far.createLinearGradient(-200, 0, FRAME_W + 200, 0);
    hz.addColorStop(0, palette.clear);
    hz.addColorStop(clamp(vpx / FRAME_W, 0.2, 0.8), palette.trunk);
    hz.addColorStop(1, palette.clear);
    far.globalAlpha = 0.3 * sky;
    far.fillStyle = hz;
    far.fillRect(-200, HORIZON - 0.75, FRAME_W + 400, 1.5);

    // Contour dashes: gently tilted lines of constant depth, like a survey map.
    const contourA = smooth(4, 50, f);
    if (contourA > 0) {
      CONTOURS.forEach((cz, ci) => {
        const ctx = cz - camZ < FAR_Z ? mid : far;
        ctx.strokeStyle = palette.fg;
        ctx.beginPath();
        for (const piece of contours[ci]) {
          let started = false;
          for (const pt of piece) {
            const zp = pt.z - camZ;
            if (zp < CLIP_Z) {
              started = false;
              continue;
            }
            const sx = FRAME_W / 2 + (FOCAL * (pt.x - camX)) / zp;
            const sy = HORIZON + FCH / zp;
            if (started) ctx.lineTo(sx, sy);
            else ctx.moveTo(sx, sy);
            started = true;
          }
        }
        const zc = cz - camZ;
        ctx.globalAlpha = contourA * 0.14 * clamp(1 - (zc - 3000) / 9000, 0.25, 1);
        ctx.lineWidth = clamp(1.4 * (1500 / Math.max(zc, 300)), 0.5, 1.6);
        ctx.setLineDash([10, 9]);
        ctx.stroke();
        ctx.setLineDash([]);
      });
    }

    // Dust.
    far.fillStyle = palette.fg;
    for (const [dx, dy, dz] of DUST) {
      const zp = dz - camZ;
      if (zp < 300) continue;
      const sx = FRAME_W / 2 + (FOCAL * (dx - camX)) / zp;
      const sy = HORIZON + (FOCAL * (CAM_H - dy)) / zp;
      const twinkle = 0.6 + 0.4 * Math.sin(f / 22 + dx);
      far.globalAlpha = 0.25 * twinkle * clamp(2200 / zp, 0.2, 1);
      const r = clamp(1800 / zp, 0.8, 2.2);
      far.fillRect(sx - r / 2, sy - r / 2, r, r);
    }

    // Ground specks.
    const speckA = smooth(0, 40, f);
    for (const sp of ground.specks) {
      const zp = sp.z - camZ;
      if (zp < 260) continue;
      const ctx = zp < FAR_Z ? mid : far;
      const sx = FRAME_W / 2 + (FOCAL * (sp.x - camX)) / zp;
      const sy = HORIZON + FCH / zp;
      const r = clamp(1400 / zp, 0.7, 2);
      ctx.globalAlpha = speckA * sp.a * 0.3 * clamp(1 - (zp - 4000) / 9000, 0.3, 1);
      ctx.fillStyle = palette.fg;
      ctx.fillRect(sx - r / 2, sy - r / 2, r, r);
    }

    // Glowing nodes beside the streams.
    for (const nd of ground.nodes) {
      const zp = nd.z - camZ;
      if (zp < 300) continue;
      const on = smooth(nd.appear, nd.appear + 16, f);
      if (on <= 0) continue;
      const ctx = zp < NEAR_Z ? near : zp < FAR_Z ? mid : far;
      const sx = FRAME_W / 2 + (FOCAL * (nd.x - camX)) / zp;
      const sy = HORIZON + FCH / zp;
      const core = clamp((nd.size * 7000) / zp, 2.4, 8);
      const breathe = 0.75 + 0.25 * Math.sin(f / 26 + nd.phase);
      const haloR = core * 5;
      const g = ctx.createRadialGradient(sx, sy, 0, sx, sy, haloR);
      g.addColorStop(0, palette.glow);
      g.addColorStop(0.3, palette.glow);
      g.addColorStop(1, palette.clear);
      const depthA = clamp(1 - (zp - 5000) / 8000, 0.35, 1);
      ctx.globalAlpha = on * breathe * depthA * 0.55 * clamp(GLOW, 0.3, 2);
      ctx.fillStyle = g;
      ctx.fillRect(sx - haloR, sy - haloR, haloR * 2, haloR * 2);
      ctx.globalAlpha = on * depthA * 0.85;
      ctx.fillStyle = palette.trunk;
      ctx.beginPath();
      ctx.arc(sx, sy, core / 2, 0, Math.PI * 2);
      ctx.fill();
    }

    // Light at the vanishing point, brightening once the camera has settled.
    const vpA = smooth(104, 144, f) * clamp(GLOW, 0, 2);
    if (vpA > 0) {
      const breathe = 0.9 + 0.1 * Math.sin(f / 30);
      const g = far.createRadialGradient(vpx, HORIZON, 0, vpx, HORIZON, 340);
      g.addColorStop(0, palette.pulse);
      g.addColorStop(0.12, palette.trunk);
      g.addColorStop(1, palette.clear);
      far.globalAlpha = 0.5 * vpA * breathe * 0.55;
      far.fillStyle = g;
      far.fillRect(vpx - 340, HORIZON - 340, 680, 680);
      const flare = far.createLinearGradient(vpx - 520, 0, vpx + 520, 0);
      flare.addColorStop(0, palette.clear);
      flare.addColorStop(0.5, palette.pulse);
      flare.addColorStop(1, palette.clear);
      far.globalAlpha = 0.6 * vpA * breathe;
      far.fillStyle = flare;
      far.fillRect(vpx - 520, HORIZON - 1, 1040, 2);
    }

    for (const st of streams) {
      const g = outCubic((f - st.start) / st.dur);
      if (g <= 0) continue;
      const visLen = g * st.len;
      const pulseOn = clamp((f - st.start - st.dur) / 20, 0, 1);
      const head = flowF * st.speed + st.phase;
      const base = st.trunk ? 1 : 0.62;
      const color = st.trunk ? palette.trunk : palette.line;
      const n = st.xs.length;

      // Project the visible part once, then draw a ribbon of quads that share edges.
      let m = 0;
      for (let i = 0; i < n && st.cum[i] < visLen; i++) {
        bufS[m] = st.cum[i];
        bufZ[m] = st.zs[i] - camZ;
        bufX[m] = st.xs[i];
        m++;
      }
      if (m === 0) continue;
      if (visLen < st.len && m < n) {
        const i = m - 1;
        const t = (visLen - st.cum[i]) / (st.cum[i + 1] - st.cum[i]);
        bufS[m] = visLen;
        bufX[m] = st.xs[i] + (st.xs[i + 1] - st.xs[i]) * t;
        bufZ[m] = st.zs[i] + (st.zs[i + 1] - st.zs[i]) * t - camZ;
        m++;
      }
      for (let k = 0; k < m; k++) {
        const zp = bufZ[k];
        if (zp < CLIP_Z) continue;
        bufX[k] = FRAME_W / 2 + (FOCAL * (bufX[k] - camX)) / zp;
        bufY[k] = HORIZON + FCH / zp;
        bufW[k] = ((st.width * FOCAL) / zp / 2) * (1 + 0.3 * (1 - smooth(NEAR_Z - 160, NEAR_Z + 160, zp)));
      }
      for (let k = 0; k < m; k++) {
        if (bufZ[k] < CLIP_Z) continue;
        const pk = k > 0 && bufZ[k - 1] >= CLIP_Z ? k - 1 : k;
        const nk = k < m - 1 ? k + 1 : k;
        let dx = bufX[nk] - bufX[pk];
        let dy = bufY[nk] - bufY[pk];
        const dl = Math.hypot(dx, dy) || 1;
        dx /= dl;
        dy /= dl;
        bufNX[k] = -dy;
        bufNY[k] = dx;
      }
      const quad = (ctx, k, mulW, add) => {
        const ha = Math.max(bufW[k] * mulW + add, 0.35);
        const hb = Math.max(bufW[k + 1] * mulW + add, 0.35);
        ctx.beginPath();
        ctx.moveTo(bufX[k] + bufNX[k] * ha, bufY[k] + bufNY[k] * ha);
        ctx.lineTo(bufX[k + 1] + bufNX[k + 1] * hb, bufY[k + 1] + bufNY[k + 1] * hb);
        ctx.lineTo(bufX[k + 1] - bufNX[k + 1] * hb, bufY[k + 1] - bufNY[k + 1] * hb);
        ctx.lineTo(bufX[k] - bufNX[k] * ha, bufY[k] - bufNY[k] * ha);
        ctx.closePath();
        ctx.fill();
      };

      for (let k = 0; k < m - 1; k++) {
        const za = bufZ[k];
        const zb = bufZ[k + 1];
        if (za < CLIP_Z || zb < CLIP_Z) continue;
        const zm = (za + zb) / 2;
        const wNear = 1 - smooth(NEAR_Z - 160, NEAR_Z + 160, zm);
        const wFar = smooth(FAR_Z - 250, FAR_Z + 250, zm);
        const wMid = Math.max(0, 1 - wNear - wFar);
        const fade = clamp(1 - (zm - FAR_Z) / 7000, 0.06, 1);
        const a = base * fade;

        // Light pulses travel toward the confluence, in the mid and far range only.
        let pulse = 0;
        if (pulseOn > 0 && zm > 1300) {
          const dd = mod(head - bufS[k], st.spacing);
          const pw = st.trunk ? 240 : 170;
          if (dd < pw) pulse = (1 - dd / pw) ** 2 * pulseOn * smooth(1300, 2200, zm);
        }

        for (let li = 0; li < 3; li++) {
          const weight = li === 0 ? wNear : li === 1 ? wMid : wFar;
          if (weight < 0.01) continue;
          const ctx = li === 0 ? near : li === 1 ? mid : far;
          ctx.fillStyle = color;
          if (glowK > 0 && zm < 7000) {
            ctx.globalAlpha = a * weight * (st.trunk ? 0.2 : 0.12) * glowK;
            quad(ctx, k, st.trunk ? 3 : 3.4, 1);
          }
          ctx.globalAlpha = a * weight * 0.92;
          quad(ctx, k, 1, 0);
          if (pulse > 0.01) {
            ctx.globalAlpha = pulse * weight * 0.8;
            ctx.fillStyle = palette.pulse;
            quad(ctx, k, 1.2, 0.2);
          }
        }
      }
      const last = m - 1;

      // Bright growing tip.
      if (g < 1 && bufZ[last] >= CLIP_Z) {
        const tx = bufX[last], ty = bufY[last], tz = bufZ[last];
        const ctx = tz < NEAR_Z ? near : tz > FAR_Z ? far : mid;
        const rad = clamp((30 * FOCAL) / tz, 4, 70);
        const grad = ctx.createRadialGradient(tx, ty, 0, tx, ty, rad);
        grad.addColorStop(0, palette.pulse);
        grad.addColorStop(1, palette.clear);
        ctx.globalAlpha = 0.6;
        ctx.fillStyle = grad;
        ctx.fillRect(tx - rad, ty - rad, rad * 2, rad * 2);
      }
    }

    // Step tags, far first so near ones sit on top. Phones skip them: the text covers the scene there.
    if (W < 640) return;
    const visible = anchors
      .map((a) => ({ a, zp: a.z - camZ }))
      .filter(({ a, zp }) => zp > 420 && f >= a.appear)
      .sort((p, q) => q.zp - p.zp);
    for (const { a, zp } of visible) {
      const k = clamp((f - a.appear) / 14, 0, 1);
      const sc = clamp(1500 / zp, 1, 1.7);
      const gx = FRAME_W / 2 + (FOCAL * (a.x - camX)) / zp;
      const gy = HORIZON + FCH / zp;
      const pole = (POLE_H * outCubic(k) * FOCAL) / zp + 26 * sc * outCubic(k);
      const topY = gy - pole - a.lift;
      const fade = clamp(1 - (zp - 3800) / 3000, 0.4, 1);
      const pin = 9 * sc;
      const capX = gx - 14 * sc;
      if (capX * scale + offX < 8 || (capX + capsuleW * sc) * scale + offX > W - 8) continue;

      tagc.globalAlpha = fade;
      tagc.fillStyle = palette.pulse;
      tagc.fillRect(gx - pin / 2, gy - pin / 2, pin, pin);

      tagc.globalAlpha = 0.55 * fade;
      tagc.strokeStyle = palette.fg;
      tagc.lineWidth = 1.4 * sc;
      tagc.beginPath();
      tagc.moveTo(gx, gy - pin / 2);
      tagc.lineTo(gx, topY);
      tagc.stroke();

      const ca = smooth(0.35, 1, k) * fade;
      if (ca <= 0) continue;
      const h = 32 * sc;
      const w = capsuleW * sc;
      const x = gx - 14 * sc;
      const y = topY - h - 2 * sc + (1 - outCubic(k)) * 8 * sc;
      tagc.globalAlpha = ca * 0.97;
      tagc.fillStyle = palette.bg;
      tagc.beginPath();
      tagc.roundRect(x, y, w, h, h / 2);
      tagc.fill();
      tagc.globalAlpha = ca * 0.2;
      tagc.strokeStyle = palette.fg;
      tagc.lineWidth = 1 * sc;
      tagc.stroke();

      tagc.globalAlpha = ca;
      tagc.fillStyle = palette.pulse;
      tagc.beginPath();
      tagc.arc(x + 18 * sc, y + h / 2, 4.5 * sc, 0, Math.PI * 2);
      tagc.fill();

      tagc.textBaseline = "middle";
      tagc.font = `600 ${19 * sc}px ${monoFont}`;
      tagc.globalAlpha = ca * 0.6;
      tagc.fillStyle = palette.fg;
      const idX = x + 32 * sc;
      tagc.fillText(a.tag.id, idX, y + h / 2 + 0.5 * sc);
      const idW = tagc.measureText(a.tag.id).width;
      tagc.font = `500 ${19 * sc}px ${sansFont}`;
      tagc.globalAlpha = ca;
      tagc.fillText(a.tag.label, idX + idW + 12 * sc, y + h / 2 + 0.5 * sc);
    }
  }

  // Run loop. Reduced motion draws the finished scene once and stops.
  const END_FRAME = INTRO + 30;
  let frame = 0;
  let raf = 0;
  let last = 0;
  let onScreen = true;

  const tick = (now) => {
    const dt = last ? Math.min(now - last, 50) : 16;
    last = now;
    frame += (dt / 1000) * 30;
    draw(frame);
    raf = requestAnimationFrame(tick);
  };
  const start = () => {
    if (reducedQuery.matches || raf || !onScreen || document.hidden) return;
    last = 0;
    raf = requestAnimationFrame(tick);
  };
  const stop = () => {
    cancelAnimationFrame(raf);
    raf = 0;
  };

  const begin = () => {
    resize();
    measure();
    if (reducedQuery.matches) draw(END_FRAME);
    else start();
  };

  const ro = new ResizeObserver(() => {
    resize();
    if (reducedQuery.matches) draw(END_FRAME);
  });
  ro.observe(root);
  if (band) ro.observe(band);
  new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    if (onScreen) start();
    else stop();
  }).observe(root);
  document.addEventListener("visibilitychange", () => (document.hidden ? stop() : start()));
  reducedQuery.addEventListener("change", () => {
    stop();
    if (reducedQuery.matches) draw(END_FRAME);
    else start();
  });

  // Wait for the page fonts so the tag capsules are measured with the real face.
  (document.fonts?.ready ?? Promise.resolve()).then(begin);
}
