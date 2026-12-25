// ForeTwin twin web console: read-only client of the /api endpoints.
// Plain ES modules; three.js is served locally from /static/vendor.
import * as THREE from "three";
import { OrbitControls } from "/static/vendor/OrbitControls.js";

const DEC = { 0: "#9db9d3", 1: "#e3692b", 2: "#f2c14e" };
const DEC_NAME = { 0: "RETAIN", 1: "UPDATE", 2: "DEFER" };
const SVGNS = "http://www.w3.org/2000/svg";
const url = new URL(location.href);
const S = {
  version: null, block: Number(url.searchParams.get("b") ?? 1217),
  layer: url.searchParams.get("layer") ?? "decision",
  view: url.searchParams.get("view") ?? "evidence",
  status: null, versions: [], written: null, grids: {},
};

const api = (p) => fetch(p).then((r) => { if (!r.ok) throw new Error(p); return r.json(); });
const fmtDate = (iso) => iso.slice(0, 10);
const grey = (v) => { const g = Math.round(245 - 175 * Math.min(Math.max(v, 0), 1)); return `rgb(${g},${g},${g})`; };
const el = (tag, attrs = {}, parent = null, ns = SVGNS) => {
  const e = document.createElementNS(ns, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
};

async function grid(version, field) {
  const key = `${version}:${field}`;
  if (!S.grids[key]) S.grids[key] = (await api(`/api/grid/${version}?field=${field}`)).values;
  return S.grids[key];
}

// ------------------------------------------------------------------ header
function header() {
  const st = S.status, v = S.versions[S.version - 1];
  document.getElementById("meta").innerHTML =
    `repository <b>${st.root}</b> &nbsp;│&nbsp; strategy <b>${st.strategy}</b> &nbsp;│&nbsp; ` +
    `config <b>${st.config_hash}</b> &nbsp;│&nbsp; ${st.n_versions} versions, ` +
    `${st.ledger_rows.toLocaleString("en-US")} ledger rows, ${(st.storage_bytes / 1e6).toFixed(1)} MB ` +
    `&nbsp;│&nbsp; open: <b>version ${S.version}</b> (${v ? fmtDate(v.time) : "base"})`;
  const a = document.getElementById("export");
  a.href = `/api/ledger/${S.version}.csv`;
}

// ------------------------------------------------------------------ 2D block map
const M = { pad: 34, size: 400 };
async function drawMap() {
  const cv = document.getElementById("map"), dpr = window.devicePixelRatio || 1;
  cv.width = 440 * dpr; cv.height = 440 * dpr;
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, 440, 440);
  const n = S.status.n_side, cs = M.size / n, x0 = M.pad, y0 = 4;
  if (S.layer === "twin") {
    const img = new Image();
    img.src = `/api/twin/${S.version}.png?step=3`;
    await img.decode();
    g.imageSmoothingEnabled = true;
    g.drawImage(img, x0, y0, M.size, M.size);
  } else {
    const vals = await grid(S.version, S.layer);
    for (let i = 0; i < n * n; i++) {
      const v = vals[i];
      let c = "#dddddd";
      if (v !== null) {
        if (S.layer === "decision") c = DEC[v] ?? c;
        else if (S.layer === "p_change") c = grey(v);
        else c = grey(1 - Math.min(v, 10) / 10);
      }
      g.fillStyle = c;
      g.fillRect(x0 + (i % n) * cs, y0 + Math.floor(i / n) * cs, Math.ceil(cs), Math.ceil(cs));
    }
  }
  g.strokeStyle = "rgba(0,0,0,0.12)"; g.lineWidth = 1;
  for (let k = 0; k <= n; k += 10) {
    g.beginPath(); g.moveTo(x0 + k * cs + 0.5, y0); g.lineTo(x0 + k * cs + 0.5, y0 + M.size); g.stroke();
    g.beginPath(); g.moveTo(x0, y0 + k * cs + 0.5); g.lineTo(x0 + M.size, y0 + k * cs + 0.5); g.stroke();
  }
  g.strokeStyle = "#333"; g.strokeRect(x0 + 0.5, y0 + 0.5, M.size, M.size);
  // axes in km
  g.fillStyle = "#1a1a1a"; g.font = "11px Segoe UI, Arial"; g.textAlign = "center";
  for (let km = 0; km <= 12; km += 3) {
    const px = x0 + (km / 12) * M.size;
    g.beginPath(); g.moveTo(px + 0.5, y0 + M.size); g.lineTo(px + 0.5, y0 + M.size + 4); g.stroke();
    g.fillText(`${km}`, px, y0 + M.size + 15);
    const py = y0 + M.size - (km / 12) * M.size;
    g.beginPath(); g.moveTo(x0 - 4, py + 0.5); g.lineTo(x0, py + 0.5); g.stroke();
    g.textAlign = "right"; g.fillText(`${km}`, x0 - 6, py + 4); g.textAlign = "center";
  }
  g.fillText("easting (km)", x0 + M.size / 2, y0 + M.size + 29);
  g.save(); g.translate(9, y0 + M.size / 2); g.rotate(-Math.PI / 2); g.fillText("northing (km)", 0, 0); g.restore();
  // selected block
  const r = Math.floor(S.block / n), c = S.block % n;
  g.lineWidth = 2; g.strokeStyle = "#000";
  g.strokeRect(x0 + c * cs - 1, y0 + r * cs - 1, cs + 2, cs + 2);
  g.lineWidth = 1; g.strokeStyle = "#fff";
  g.strokeRect(x0 + c * cs - 2.5, y0 + r * cs - 2.5, cs + 5, cs + 5);

  const lg = document.getElementById("map-legend");
  if (S.layer === "decision") {
    lg.innerHTML = [1, 0, 2].map((k) => `<span><i class="sw" style="background:${DEC[k]}"></i>${DEC_NAME[k]}</span>`).join("");
  } else if (S.layer === "p_change" || S.layer === "age") {
    const [lo, hi] = S.layer === "p_change" ? ["p<sub>k</sub> = 0", "1"] : ["&ge; 10 versions ago", "this version"];
    lg.innerHTML = `<span>${lo}<i class="ramp" style="background:linear-gradient(90deg, ${grey(0)}, ${grey(1)})"></i>${hi}</span>`;
  } else {
    lg.innerHTML = "<span>twin as of this version, B4/B3/B2, fixed percentile stretch</span>";
  }
  document.getElementById("map-sub").textContent = `version ${S.version}, ${n} × ${n} blocks of ${S.status.block_m} m`;
}

function mapClick(ev) {
  const rect = ev.target.getBoundingClientRect(), n = S.status.n_side;
  const x = ev.clientX - rect.left - M.pad, y = ev.clientY - rect.top - 4;
  if (x < 0 || y < 0 || x >= M.size || y >= M.size) return;
  selectBlock(Math.floor(y / (M.size / n)) * n + Math.floor(x / (M.size / n)));
}

// ------------------------------------------------------------------ block history
async function drawBlock() {
  const b = await api(`/api/block/${S.block}`);
  const km = S.status.block_m / 1000, n = S.status.n_side;
  const upto = b.history.filter((h) => h.decision === 1 && h.version <= S.version);
  const last = upto.length ? `version ${upto[upto.length - 1].version}` : "base state";
  const cur = b.history.find((h) => h.version === S.version);
  document.getElementById("block-info").innerHTML =
    `<tr><td>block</td><td><b>${b.block}</b> &nbsp; (row ${b.row}, column ${b.col})</td></tr>` +
    `<tr><td>extent</td><td>${(b.col * km).toFixed(2)} to ${((b.col + 1) * km).toFixed(2)} km E, ` +
    `${(12 - (b.row + 1) * km).toFixed(2)} to ${(12 - b.row * km).toFixed(2)} km N</td></tr>` +
    `<tr><td>this version</td><td>${cur ? `${cur.decision_label}, ${cur.reason_label}` : "base state"}</td></tr>` +
    `<tr><td>last written</td><td>${last}</td></tr>`;

  const tb = document.getElementById("hist");
  tb.innerHTML = "<thead><tr><th>v</th><th>date</th><th>decision</th><th>reason</th><th>p<sub>k</sub></th><th>c<sub>k</sub></th><th>L<sub>k</sub></th></tr></thead>";
  const body = document.createElement("tbody");
  for (const h of b.history) {
    const tr = document.createElement("tr");
    if (h.version === S.version) tr.className = "cur";
    else if (h.version > S.version) tr.className = "fut";
    tr.innerHTML = `<td>${h.version}</td><td>${fmtDate(h.time)}</td>` +
      `<td><i class="chip" style="background:${DEC[h.decision]}"></i>${h.decision_label}</td>` +
      `<td>${h.reason_label}</td><td>${h.p_change.toFixed(3)}</td><td>${h.confidence.toFixed(3)}</td>` +
      `<td>${h.evidence >= 0 ? "+" : "&minus;"}${Math.abs(h.evidence).toFixed(2)}</td>`;
    body.appendChild(tr);
  }
  tb.appendChild(body);
  const curRow = body.querySelector("tr.cur");
  if (curRow) curRow.scrollIntoView({ block: "center" });
  spark(b.history);
}

function spark(hist) {
  const svg = document.getElementById("spark"); svg.innerHTML = "";
  const W = 446, H = 150, L = 34, R = 8, T = 18, B = 24;
  const t0 = Date.parse(S.status.base_time), t1 = Date.parse(S.versions[S.versions.length - 1].time);
  const X = (t) => L + ((Date.parse(t) - t0) / (t1 - t0)) * (W - L - R);
  const Y = (p) => T + (1 - p) * (H - T - B);
  const gg = el("g", { class: "grid" }, svg);
  for (const p of [0, 0.25, 0.5, 0.75, 1]) {
    el("line", { x1: L, x2: W - R, y1: Y(p), y2: Y(p) }, gg);
    el("text", { x: L - 5, y: Y(p) + 4, "text-anchor": "end" }, svg).textContent = p.toFixed(2);
  }
  monthTicks(svg, t0, t1, (t) => L + ((t - t0) / (t1 - t0)) * (W - L - R), H - B, 4);
  el("text", { x: 4, y: 11 }, svg).textContent = "change probability pₖ, marker color = decision";
  const vx = X(S.versions[S.version - 1]?.time ?? S.status.base_time);
  el("line", { x1: vx, x2: vx, y1: T, y2: H - B, stroke: "#000", "stroke-dasharray": "3 2" }, svg);
  el("polyline", { points: hist.map((h) => `${X(h.time)},${Y(h.p_change)}`).join(" "), fill: "none", stroke: "#444", "stroke-width": 1 }, svg);
  for (const h of hist) {
    el("rect", { x: X(h.time) - 3, y: Y(h.p_change) - 3, width: 6, height: 6, fill: DEC[h.decision], stroke: "#333", "stroke-width": 0.8 }, svg);
  }
  el("line", { x1: L, x2: L, y1: T, y2: H - B, stroke: "#444" }, svg);
  el("line", { x1: L, x2: W - R, y1: H - B, y2: H - B, stroke: "#444" }, svg);
}

function monthTicks(svg, t0, t1, X, y, len) {
  const d = new Date(t0); d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + 1); d.setUTCHours(0, 0, 0, 0);
  const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  for (; d.getTime() <= t1; d.setUTCMonth(d.getUTCMonth() + 1)) {
    const x = X(d.getTime());
    el("line", { x1: x, x2: x, y1: y, y2: y + len, stroke: "#444" }, svg);
    el("text", { x, y: y + len + 11, "text-anchor": "middle" }, svg).textContent =
      names[d.getUTCMonth()] + (d.getUTCMonth() === 0 ? ` ${d.getUTCFullYear()}` : "");
  }
}

// ------------------------------------------------------------------ timeline
function drawTimeline() {
  const svg = document.getElementById("timeline"); svg.innerHTML = "";
  const W = svg.clientWidth, H = svg.clientHeight, L = 46, R = 58, T = 24, B = 26;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const t0 = Date.parse(S.status.base_time), t1 = Date.parse(S.versions[S.versions.length - 1].time);
  const span = t1 - t0, X = (t) => L + ((t - t0) / span) * (W - L - R - 10) + 5;
  const Y = (f) => T + (1 - f) * (H - T - B);
  const gg = el("g", { class: "grid" }, svg);
  for (const f of [0, 0.25, 0.5, 0.75, 1]) {
    el("line", { x1: L, x2: W - R, y1: Y(f), y2: Y(f) }, gg);
    el("text", { x: L - 5, y: Y(f) + 4, "text-anchor": "end" }, svg).textContent = `${Math.round(f * 100)}%`;
  }
  const maxMB = S.versions[S.versions.length - 1].cumulative_delta_bytes / 1e6;
  const step = maxMB > 60 ? 20 : 10;
  for (let mb = 0; mb <= maxMB + 1e-9; mb += step) {
    el("text", { x: W - R + 6, y: T + (1 - mb / maxMB) * (H - T - B) + 4 }, svg).textContent = `${mb} MB`;
  }
  const bw = 7;
  for (const v of S.versions) {
    const x = X(Date.parse(v.time)) - bw / 2;
    let y = Y(0);
    for (const [k, f] of [[1, v.update_frac], [2, v.defer_frac], [0, v.retain_frac]]) {
      const h = Y(0) - Y(f);
      el("rect", { x, y: y - h, width: bw, height: h, fill: DEC[k], stroke: "#555", "stroke-width": 0.4 }, svg);
      y -= h;
    }
    const hit = el("rect", { x: x - 2, y: T, width: bw + 4, height: H - T - B, fill: "transparent", style: "cursor:pointer" }, svg);
    hit.addEventListener("click", () => selectVersion(v.version));
    if (v.version === S.version) {
      el("rect", { x: x - 2, y: T - 2, width: bw + 4, height: H - T - B + 4, fill: "none", stroke: "#000", "stroke-width": 1.5 }, svg);
    }
  }
  el("polyline", {
    points: [[t0, 0], ...S.versions.map((v) => [Date.parse(v.time), v.cumulative_delta_bytes / 1e6])]
      .map(([t, mb]) => `${X(t)},${T + (1 - mb / maxMB) * (H - T - B)}`).join(" "),
    fill: "none", stroke: "#111", "stroke-width": 1.3,
  }, svg);
  el("line", { x1: L, x2: W - R, y1: Y(0), y2: Y(0), stroke: "#444" }, svg);
  el("line", { x1: L, x2: L, y1: T, y2: Y(0), stroke: "#444" }, svg);
  el("line", { x1: W - R, x2: W - R, y1: T, y2: Y(0), stroke: "#444" }, svg);
  monthTicks(svg, t0, t1, X, Y(0), 4);
  const lg = el("g", {}, svg);
  let lx = L;
  for (const [k, name] of [[1, "UPDATE"], [2, "DEFER"], [0, "RETAIN"]]) {
    el("rect", { x: lx, y: 3, width: 10, height: 10, fill: DEC[k], stroke: "#555", "stroke-width": 0.6 }, lg);
    el("text", { x: lx + 14, y: 12 }, lg).textContent = name; lx += 78;
  }
  el("line", { x1: lx, x2: lx + 18, y1: 8, y2: 8, stroke: "#111", "stroke-width": 1.3 }, lg);
  el("text", { x: lx + 23, y: 12 }, lg).textContent = "cumulative block-delta storage";
}

// ------------------------------------------------------------------ 3D view
const V3 = {};
function init3d() {
  const host = document.getElementById("view3d");
  const r = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  r.setPixelRatio(window.devicePixelRatio || 1);
  r.setClearColor(0xffffff, 1);
  host.appendChild(r.domElement);
  const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, -200, 200);
  cam.position.set(6 + 13, 18, 6 + 17);
  const ctl = new OrbitControls(cam, r.domElement);
  ctl.target.set(6, 0, 6); ctl.enableDamping = false; ctl.enablePan = false;
  ctl.addEventListener("change", () => { fit3d(); r.render(V3.scene, cam); });
  Object.assign(V3, { host, r, cam, ctl });
  new ResizeObserver(resize3d).observe(host);
}

function resize3d() {
  const { host, r, cam } = V3, w = host.clientWidth, h = host.clientHeight;
  if (!w || !h) return;
  r.setSize(w, h);
  fit3d();
  if (V3.scene) r.render(V3.scene, cam);
}

// Fit the orthographic frustum to the scene's labelled bounding points, so the whole box and
// its axis labels stay in view for any panel size and orbit angle (zoom is applied on top).
function fit3d() {
  const { host, cam } = V3, w = host.clientWidth, h = host.clientHeight;
  if (!w || !h || !V3.bounds) return;
  cam.updateMatrixWorld();
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const p of V3.bounds) {
    const v = p.clone().applyMatrix4(cam.matrixWorldInverse);
    x0 = Math.min(x0, v.x); x1 = Math.max(x1, v.x); y0 = Math.min(y0, v.y); y1 = Math.max(y1, v.y);
  }
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, a = w / h;
  let hw = ((x1 - x0) / 2) * 1.04, hh = ((y1 - y0) / 2) * 1.06;
  if (hw / hh > a) hh = hw / a; else hw = hh * a;
  Object.assign(cam, { left: cx - hw, right: cx + hw, top: cy + hh, bottom: cy - hh });
  cam.updateProjectionMatrix();
}

function label(text, pos, size = 0.42, color = "#1a1a1a", align = "center") {
  const c = document.createElement("canvas"), g = c.getContext("2d"), px = 64;
  g.font = `${px}px Segoe UI, Arial`;
  const w = Math.ceil(g.measureText(text).width) + 8;
  c.width = w; c.height = px + 16;
  g.font = `${px}px Segoe UI, Arial`; g.fillStyle = color; g.textBaseline = "middle";
  g.fillText(text, 4, c.height / 2);
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false }));
  const h = size * 1.35, wv = (h * c.width) / c.height;
  s.scale.set(wv, h, 1);
  s.center.set(align === "left" ? 0 : align === "right" ? 1 : 0.5, 0.5);
  s.position.copy(pos);
  return s;
}

function lineSet(pairs, color = 0x333333, opacity = 1, dashed = false) {
  const geo = new THREE.BufferGeometry().setFromPoints(pairs.flat());
  const mat = dashed
    ? new THREE.LineDashedMaterial({ color, dashSize: 0.18, gapSize: 0.12, transparent: opacity < 1, opacity })
    : new THREE.LineBasicMaterial({ color, transparent: opacity < 1, opacity });
  const l = new THREE.LineSegments(geo, mat);
  if (dashed) l.computeLineDistances();
  return l;
}

function groundAxes(scene, zTop, vlabel, vticks) {
  const P = (x, y, z) => new THREE.Vector3(x, y, z);
  // footprint frame and the box edges (back edges dashed)
  scene.add(lineSet([[P(0, 0, 0), P(12, 0, 0)], [P(12, 0, 0), P(12, 0, 12)], [P(12, 0, 12), P(0, 0, 12)], [P(0, 0, 12), P(0, 0, 0)]], 0x333333));
  scene.add(lineSet([[P(0, zTop, 12), P(12, zTop, 12)], [P(12, zTop, 12), P(12, zTop, 0)], [P(0, zTop, 12), P(0, zTop, 0)], [P(0, zTop, 0), P(12, zTop, 0)],
    [P(12, 0, 12), P(12, zTop, 12)], [P(0, 0, 12), P(0, zTop, 12)], [P(12, 0, 0), P(12, zTop, 0)]], 0x777777, 0.9));
  scene.add(lineSet([[P(0, 0, 0), P(0, zTop, 0)]], 0x999999, 1, true));
  // km ticks along the south (z = 12) and east (x = 12) edges
  const tk = [];
  for (let km = 0; km <= 12; km += 3) {
    tk.push([P(km, 0, 12), P(km, 0, 12.35)], [P(12, 0, 12 - km), P(12.35, 0, 12 - km)]);
    scene.add(label(`${km}`, P(km, 0, 12.85), 0.42));
    scene.add(label(`${km}`, P(12.75, 0, 12 - km), 0.42, "#1a1a1a", "left"));
  }
  scene.add(lineSet(tk, 0x333333));
  scene.add(label("easting (km)", P(6, 0, 13.9), 0.46));
  scene.add(label("northing (km)", P(13.9, 0, 6), 0.46, "#1a1a1a", "left"));
  // vertical axis on the south-east edge
  const vt = [[P(0, 0, 12), P(0, zTop, 12)]];
  for (const [y, txt] of vticks) { vt.push([P(0, y, 12), P(-0.3, y, 12.3)]); scene.add(label(txt, P(-0.5, y, 12.5), 0.4, "#1a1a1a", "right")); }
  scene.add(lineSet(vt, 0x333333));
  scene.add(label(vlabel, P(0, zTop + 0.55, 12), 0.46, "#1a1a1a", "center"));
  return [P(-2.4, 0, 13), P(-2.4, zTop + 1.0, 12), P(0, zTop, -0.3), P(12.3, zTop, 0), P(6, 0, 14.4),
    P(18.3, 0, 6), P(13.6, 0, 13.2), P(13.8, 0, 0), P(-0.3, 0, -0.3)];
}

async function groundPlane(scene, version, y = 0, opacity = 1) {
  const tex = await new THREE.TextureLoader().loadAsync(`/api/twin/${version}.png?step=2`);
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(12, 12),
    new THREE.MeshBasicMaterial({ map: tex, transparent: opacity < 1, opacity }));
  m.rotation.x = -Math.PI / 2; m.position.set(6, y, 6);
  scene.add(m);
}

async function draw3d() {
  const scene = new THREE.Scene();
  scene.add(new THREE.AmbientLight(0xffffff, 1.05));
  const sun = new THREE.DirectionalLight(0xffffff, 2.1); sun.position.set(-6, 20, 10); scene.add(sun);
  const n = S.status.n_side, cs = 12 / n;
  const note = document.getElementById("view-note"), lg = document.getElementById("legend3d");
  if (S.view === "evidence") {
    const HZ = 2.6;
    await groundPlane(scene, S.version - 1);
    const [p, d] = await Promise.all([grid(S.version, "p_change"), grid(S.version, "decision")]);
    const box = new THREE.BoxGeometry(cs * 0.62, 1, cs * 0.62); box.translate(0, 0.5, 0);
    const mesh = new THREE.InstancedMesh(box, new THREE.MeshLambertMaterial(), n * n);
    const m4 = new THREE.Matrix4(), col = new THREE.Color(), tops = [];
    for (let i = 0; i < n * n; i++) {
      const h = Math.max((p[i] ?? 0) * HZ, 0.01), x = ((i % n) + 0.5) * cs, z = (Math.floor(i / n) + 0.5) * cs;
      m4.makeScale(1, h, 1).setPosition(x, 0, z); mesh.setMatrixAt(i, m4);
      mesh.setColorAt(i, col.set(DEC[d[i]] ?? "#cccccc"));
      if (h > 0.05) {
        const a = cs * 0.31;
        const q = [[x - a, z - a], [x + a, z - a], [x + a, z + a], [x - a, z + a]].map(([u, w]) => new THREE.Vector3(u, h, w));
        tops.push([q[0], q[1]], [q[1], q[2]], [q[2], q[3]], [q[3], q[0]]);
      }
    }
    scene.add(mesh);
    scene.add(lineSet(tops, 0x2a2a2a, 0.55));
    const r = Math.floor(S.block / n), c = S.block % n, hb = Math.max((p[S.block] ?? 0) * HZ, 0.02);
    const sel = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(cs * 1.1, hb + 0.1, cs * 1.1)), new THREE.LineBasicMaterial({ color: 0x000000 }));
    sel.position.set((c + 0.5) * cs, (hb + 0.1) / 2, (r + 0.5) * cs); scene.add(sel);
    V3.bounds = groundAxes(scene, HZ, "pₖ", [[HZ / 2, "0.5"], [HZ, "1.0"]]);
    note.textContent = `version ${S.version}: prism height = change probability pₖ, color = decision Dₖ, ground = prior twin T(t−1)`;
    lg.innerHTML = [1, 0, 2].map((k) => `<span><i class="sw" style="background:${DEC[k]}"></i>${DEC_NAME[k]}</span>`).join("") +
      "<span>orthographic projection; drag to rotate, wheel to zoom</span>";
  } else {
    const HZ = 8.0, t0 = Date.parse(S.status.base_time), t1 = Date.parse(S.versions[S.versions.length - 1].time);
    const Yt = (t) => ((Date.parse(t) - t0) / (t1 - t0)) * HZ;
    await groundPlane(scene, 0);
    const past = [], future = [];
    for (const w of S.written.versions) for (const b of w.blocks) (w.version <= S.version ? past : future).push([b, Yt(w.time)]);
    const tile = new THREE.BoxGeometry(cs * 0.8, 0.03, cs * 0.8);
    const mk = (arr, mat) => {
      const im = new THREE.InstancedMesh(tile, mat, Math.max(arr.length, 1)), m4 = new THREE.Matrix4();
      arr.forEach(([b, y], i) => { m4.makeTranslation(((b % n) + 0.5) * cs, y, (Math.floor(b / n) + 0.5) * cs); im.setMatrixAt(i, m4); });
      im.count = arr.length; return im;
    };
    scene.add(mk(past, new THREE.MeshLambertMaterial({ color: DEC[1] })));
    scene.add(mk(future, new THREE.MeshBasicMaterial({ color: 0xbdbdbd, transparent: true, opacity: 0.12, depthWrite: false })));
    const yq = Yt(S.versions[S.version - 1].time);
    const plane = new THREE.Mesh(new THREE.PlaneGeometry(12, 12), new THREE.MeshBasicMaterial({ color: 0x777777, transparent: true, opacity: 0.18, side: THREE.DoubleSide, depthWrite: false }));
    plane.rotation.x = -Math.PI / 2; plane.position.set(6, yq + 0.02, 6); scene.add(plane);
    const P = (x, z) => new THREE.Vector3(x, yq + 0.02, z);
    scene.add(lineSet([[P(0, 0), P(12, 0)], [P(12, 0), P(12, 12)], [P(12, 12), P(0, 12)], [P(0, 12), P(0, 0)]], 0x000000));
    scene.add(label(`as-of plane, v${S.version}`, new THREE.Vector3(12.4, yq, 0), 0.44, "#000", "left"));
    const ticks = [];
    const d = new Date(t0); d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + 1); d.setUTCHours(0, 0, 0, 0);
    const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    for (; d.getTime() <= t1; d.setUTCMonth(d.getUTCMonth() + 1)) ticks.push([((d.getTime() - t0) / (t1 - t0)) * HZ, names[d.getUTCMonth()]]);
    V3.bounds = [...groundAxes(scene, HZ, "time", ticks), new THREE.Vector3(17.8, yq, 0)];
    note.textContent = `${past.length.toLocaleString("en-US")} block writes up to version ${S.version}; base state T(0) on the ground`;
    lg.innerHTML = `<span><i class="sw" style="background:${DEC[1]}"></i>block written by a version (delta)</span>` +
      `<span><i class="sw" style="background:#eeeeee"></i>written after the queried version</span>` +
      `<span><i class="sw" style="background:#c8c8c8"></i>as-of plane: T(t*) = T(0) ⊕ Δ<sub>1</sub> ⊕ … ⊕ Δ<sub>v</sub></span>`;
  }
  V3.scene = scene;
  document.getElementById("view-sub").textContent = S.view === "evidence" ? "block evidence of one version" : "versions stacked by observation time";
  resize3d();
  V3.r.render(scene, V3.cam);
  document.body.dataset.ready = "1";
}

// ------------------------------------------------------------------ state changes
async function selectVersion(v) {
  S.version = Math.min(Math.max(v, 1), S.status.n_versions);
  history.replaceState(null, "", `?v=${S.version}&b=${S.block}&layer=${S.layer}&view=${S.view}`);
  header(); drawTimeline();
  await Promise.all([drawMap(), drawBlock(), draw3d()]);
}
async function selectBlock(b) {
  S.block = b;
  history.replaceState(null, "", `?v=${S.version}&b=${S.block}&layer=${S.layer}&view=${S.view}`);
  await Promise.all([drawMap(), drawBlock(), S.view === "evidence" ? draw3d() : null]);
}

async function main() {
  [S.status, S.versions, S.written] = await Promise.all([api("/api/status"), api("/api/versions"), api("/api/written")]);
  init3d();
  for (const b of document.querySelectorAll("#layers button")) {
    b.classList.toggle("on", b.dataset.layer === S.layer);
    b.onclick = () => { S.layer = b.dataset.layer; document.querySelectorAll("#layers button").forEach((x) => x.classList.toggle("on", x === b)); drawMap(); };
  }
  for (const b of document.querySelectorAll("#views button")) {
    b.classList.toggle("on", b.dataset.view === S.view);
    b.onclick = () => { S.view = b.dataset.view; document.querySelectorAll("#views button").forEach((x) => x.classList.toggle("on", x === b)); draw3d(); };
  }
  document.getElementById("map").addEventListener("click", mapClick);
  window.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight" || e.key === ".") selectVersion(S.version + 1);
    if (e.key === "ArrowLeft" || e.key === ",") selectVersion(S.version - 1);
  });
  window.addEventListener("resize", drawTimeline);
  await selectVersion(Number(url.searchParams.get("v") ?? S.status.n_versions));
}
main();
