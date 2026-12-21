// AgriSense 3D field view (three.js, MIT). Each plot is a column standing on a patchwork of fields:
// the taller the column, the more urgent the plot; its top is the alert shape used everywhere else
// (triangle red, diamond orange, square yellow, sphere green, ring = not checked). Hotspot villages get
// a pulsing red ring, and a planned scouting route is drawn as a line with numbered stops.
// Uses the page's globals: CH (map data, route), statesAt(), showPlot(), esc(), shape(), ALERT_W.
import * as THREE from 'three';
import {OrbitControls} from '/static/three/OrbitControls.js';

const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches;
const H = {red: 16, orange: 11.5, yellow: 7.5, green: 3.5, '': 2};        // column height by alert level
const PAL = {
  light: {red: 0xB42318, orange: 0xD9683B, yellow: 0xC9A227, green: 0x2F7D4A, none: 0x9AA59C, col: 0xF4F6F1, hot: 0xB42318, route: 0x14261B,
          fields: ['#B9D39A', '#A7C987', '#CFDDB0', '#C8B98E', '#9FC27D', '#DCE5C4', '#B3A57C'], gap: '#E9EEE2', sky: 0xEEF3EA, hemiG: 0x8A9A6A, sun: 1.6, amb: 1.1},
  dark:  {red: 0xF27C70, orange: 0xF0A35E, yellow: 0xE8C35A, green: 0x5DBB7A, none: 0x6F7F74, col: 0x6A7A6F, hot: 0xF27C70, route: 0xE4ECE5,
          fields: ['#26391F', '#2D4224', '#223219', '#3A3424', '#2A3F22', '#1E2C19', '#352F21'], gap: '#151E17', sky: 0x101812, hemiG: 0x1A2416, sun: 1.1, amb: .7},
};
const theme = () => document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';

let S = null;   // scene state, built once on first open

function fieldTexture(p) {
  // a patchwork of rectangular fields, drawn once per theme
  const c = document.createElement('canvas'); c.width = c.height = 1024; const g = c.getContext('2d');
  g.fillStyle = p.gap; g.fillRect(0, 0, 1024, 1024);
  let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const split = (x, y, w, h, d) => {
    if (d > 4 || (d > 2 && rnd() < .3) || w < 60 || h < 60) {
      g.fillStyle = p.fields[Math.floor(rnd() * p.fields.length)]; g.fillRect(x + 3, y + 3, w - 6, h - 6);
      g.globalAlpha = .12; g.strokeStyle = '#000'; g.lineWidth = 1;          // crop rows
      const horiz = rnd() < .5;
      for (let k = 8; k < (horiz ? h : w) - 6; k += 7) { g.beginPath(); horiz ? (g.moveTo(x + 4, y + k), g.lineTo(x + w - 4, y + k)) : (g.moveTo(x + k, y + 4), g.lineTo(x + k, y + h - 4)); g.stroke(); }
      g.globalAlpha = 1; return;
    }
    if (w > h ? rnd() < .8 : rnd() < .2) { const k = w * (.3 + rnd() * .4); split(x, y, k, h, d + 1); split(x + k, y, w - k, h, d + 1); }
    else { const k = h * (.3 + rnd() * .4); split(x, y, w, k, d + 1); split(x, y + k, w, h - k, d + 1); }
  };
  split(0, 0, 1024, 1024, 0);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(3, 3); return t;
}

function capGeometry(alert) {
  switch (alert) {
    case 'red': return new THREE.ConeGeometry(2.3, 3.6, 3);
    case 'orange': return new THREE.OctahedronGeometry(2.1);
    case 'yellow': return new THREE.BoxGeometry(3, 3, 3);
    case 'green': return new THREE.SphereGeometry(1.7, 24, 16);
    default: return new THREE.TorusGeometry(1.5, .45, 12, 32);
  }
}

function build(box) {
  const canvas = box.querySelector('canvas');
  let renderer;
  try { renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true}); }
  catch (e) { const m = box.querySelector('.f3-msg'); m.hidden = false; m.textContent = 'This browser cannot show 3D (WebGL is off). The map and the scouting list still work.'; return null; }
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, .5, 2000);
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = !REDUCED; controls.dampingFactor = .08;
  controls.maxPolarAngle = Math.PI * .46; controls.minDistance = 25; controls.maxDistance = 420;
  controls.autoRotate = !REDUCED; controls.autoRotateSpeed = .5;
  controls.listenToKeyEvents(box);                                       // arrow keys pan when the view has focus
  controls.addEventListener('start', () => { controls.autoRotate = false; });
  controls.addEventListener('change', () => kick());

  const hemi = new THREE.HemisphereLight(0xffffff, 0x888888, 1); scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xffffff, 1.5); sun.position.set(-80, 140, 60); sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048); Object.assign(sun.shadow.camera, {left: -160, right: 160, top: 160, bottom: -160, near: 10, far: 400});
  sun.shadow.bias = -.0005; scene.add(sun);

  const ground = new THREE.Mesh(new THREE.PlaneGeometry(1, 1, 1, 1), new THREE.MeshStandardMaterial({roughness: .95}));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
  const plots = new THREE.Group(), rings = new THREE.Group(), route = new THREE.Group(); scene.add(plots, rings, route);

  const s = {box, renderer, scene, camera, controls, hemi, sun, ground, plots, rings, route, labels: box.querySelector('.f3-labels'),
             tip: box.querySelector('.f3-tip'), pick: [], tags: [], running: false, hover: null, proj: null, span: 100, themeName: null};
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2();
  const hit = e => {
    const r = canvas.getBoundingClientRect(); ptr.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
    ray.setFromCamera(ptr, camera); const h = ray.intersectObjects(s.pick, false)[0]; return h ? h.object.userData.plot : null;
  };
  canvas.addEventListener('pointermove', e => {
    const p = hit(e); s.hover = p; canvas.style.cursor = p ? 'pointer' : '';
    if (!p) { s.tip.hidden = true; return; }
    const r = canvas.getBoundingClientRect();
    s.tip.style.left = (e.clientX - r.left) + 'px'; s.tip.style.top = (e.clientY - r.top) + 'px';
    const a = p.cur?.alert || '';
    s.tip.innerHTML = `<b>${shape(a, 14)}${esc(p.name)}</b>${esc(p.village || '')}<br>${p.cur ? esc(p.cur.label) + ', ' + (ALERT_W[a] || '') + ' alert' : 'Not checked yet'}<br><span style="color:var(--muted)">Scouting priority ${p.priority ?? '–'}</span>`;
    s.tip.hidden = false;
  });
  canvas.addEventListener('pointerleave', () => { s.tip.hidden = true; });
  let down = null;
  canvas.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener('pointerup', e => {                          // a click, not the end of a drag
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
    const p = hit(e); if (p) { showPlot(p.id); document.getElementById('chPlotCard')?.scrollIntoView({behavior: REDUCED ? 'auto' : 'smooth', block: 'nearest'}); }
  });
  box.querySelector('.f3-reset').onclick = () => frame(true);
  new ResizeObserver(() => resize()).observe(box);
  window.addEventListener('themechange', () => { if (S) { paintTheme(); render(); } });
  document.addEventListener('visibilitychange', () => { if (!document.hidden && S?.open) loop(); });
  return s;
}

function resize() {
  if (!S) return; const w = S.box.clientWidth, h = S.box.clientHeight; if (!w || !h) return;
  S.renderer.setSize(w, h, false); S.camera.aspect = w / h; S.camera.updateProjectionMatrix(); render();
}

function paintTheme() {
  const name = theme(), p = PAL[name]; S.pal = p;
  if (S.themeName !== name) {
    S.themeName = name;
    S.ground.material.map?.dispose(); S.ground.material.map = fieldTexture(p); S.ground.material.needsUpdate = true;
  }
  S.hemi.color.set(0xffffff); S.hemi.groundColor.set(p.hemiG); S.hemi.intensity = p.amb; S.sun.intensity = p.sun;
  S.scene.fog = new THREE.Fog(p.sky, S.span * 2.2, S.span * 5);
  S.plots.children.forEach(g => { const a = g.userData.alert; g.userData.cap.material.color.set(p[a] ?? p.none); g.userData.col.material.color.set(p.col); });
  S.rings.children.forEach(r => r.material.color.set(p.hot));
  S.route.children.forEach(o => o.material?.color?.set(p.route));
}

function project(list) {
  // lat/lon -> local metres -> scene units, so the whole area fits about 120 units across
  const lat0 = list.reduce((a, p) => a + p.lat, 0) / list.length, lon0 = list.reduce((a, p) => a + p.lon, 0) / list.length;
  const k = Math.cos(lat0 * Math.PI / 180) * 111.32;
  let ext = 1; list.forEach(p => { ext = Math.max(ext, Math.abs((p.lon - lon0) * k), Math.abs((p.lat - lat0) * 110.57)); });
  const scale = 60 / ext;                                                   // scene units per km
  return {scale, xy: (lat, lon) => [(lon - lon0) * k * scale, -(lat - lat0) * 110.57 * scale]};
}

function current(off) {
  const m = CH.mapData; if (!m) return [];
  const st = off ? statesAt(off) : null;
  return m.plots.filter(p => p.lat != null).map(p => { const s = st ? st[p.id] : p.last; return {...p, cur: s ? {label: s.label, alert: s.alert, confidence: s.confidence} : null}; });
}

function rebuild(off) {
  const list = current(off);
  [S.plots, S.rings, S.route].forEach(g => { g.children.forEach(o => o.traverse(x => { x.geometry?.dispose(); x.material?.dispose?.(); })); g.clear(); });
  S.pick = []; S.tags = []; S.labels.innerHTML = '';
  if (!list.length) { const m = S.box.querySelector('.f3-msg'); m.hidden = false; m.textContent = 'No plots with a location yet. Add a plot or load the demo villages.'; render(); return; }
  S.box.querySelector('.f3-msg').hidden = true;
  const keepView = S.proj && S.projKey === list.map(p => p.id).join(',');
  if (!keepView) { S.proj = project(list); S.projKey = list.map(p => p.id).join(','); }
  const {xy, scale} = S.proj;
  S.span = 160; S.ground.scale.set(S.span * 1.6, S.span * 1.6, 1);
  const p = PAL[theme()];
  // spread plots that share a spot so every column stays clickable
  const seen = {};
  list.forEach(pl => {
    let [x, z] = xy(pl.lat, pl.lon); const key = Math.round(x / 3) + ':' + Math.round(z / 3);
    const n = seen[key] = (seen[key] || 0) + 1; if (n > 1) { x += Math.cos(n * 2.4) * 3.2; z += Math.sin(n * 2.4) * 3.2; }
    const a = pl.cur?.alert || '', h = H[a] * (pl.sensor ? 1.15 : 1);
    const g = new THREE.Group(); g.position.set(x, 0, z);
    const col = new THREE.Mesh(new THREE.CylinderGeometry(.9, 1.15, 1, 24), new THREE.MeshStandardMaterial({color: p.col, roughness: .6}));
    col.position.y = .5; col.castShadow = true;
    const base = new THREE.Mesh(new THREE.CircleGeometry(3, 32), new THREE.MeshBasicMaterial({color: p[a] ?? p.none, transparent: true, opacity: .28, depthWrite: false}));
    base.rotation.x = -Math.PI / 2; base.position.y = .05;
    const cap = new THREE.Mesh(capGeometry(a), new THREE.MeshStandardMaterial({color: p[a] ?? p.none, roughness: .45, metalness: .05, emissive: p[a] ?? p.none, emissiveIntensity: .12}));
    if (a === 'yellow') cap.rotation.y = Math.PI / 4; if (!a) cap.rotation.x = Math.PI / 2;
    cap.castShadow = true;
    g.add(col, base, cap);
    g.userData = {alert: a, plot: pl, h, cur: REDUCED || keepView ? h : .01, col, cap};
    [col, cap].forEach(o => { o.userData.plot = pl; S.pick.push(o); });
    S.plots.add(g);
  });
  // villages and hotspots (same rule as the map: 2+ plots in trouble and at least 30%)
  const vill = {};
  S.plots.children.forEach(g => { const pl = g.userData.plot, v = vill[pl.village || '-'] ||= {n: 0, bad: 0, x: 0, z: 0};
    v.n++; v.x += g.position.x; v.z += g.position.z; if (pl.cur && ['red', 'orange'].includes(pl.cur.alert) && pl.cur.label !== 'Healthy') v.bad++; });
  Object.entries(vill).forEach(([name, v]) => {
    v.x /= v.n; v.z /= v.n; const hot = v.bad >= 2 && v.bad / v.n >= .3;
    if (hot) {
      const r = 2.5 * scale;                                                 // 2.5 km, as on the map
      const ring = new THREE.Mesh(new THREE.RingGeometry(r * .94, r, 96), new THREE.MeshBasicMaterial({color: p.hot, transparent: true, opacity: .55, side: THREE.DoubleSide, depthWrite: false}));
      ring.rotation.x = -Math.PI / 2; ring.position.set(v.x, .08, v.z); S.rings.add(ring);
      const fill = new THREE.Mesh(new THREE.CircleGeometry(r * .94, 96), new THREE.MeshBasicMaterial({color: p.hot, transparent: true, opacity: .07, depthWrite: false}));
      fill.rotation.x = -Math.PI / 2; fill.position.set(v.x, .06, v.z); S.rings.add(fill);
    }
    if (name !== '-') tag(`${hot ? 'Hotspot: ' : ''}${name}`, new THREE.Vector3(v.x, 24, v.z), hot ? 'hot' : '');
  });
  // scouting route, when one is planned
  if (CH.route) {
    const pts = [CH.route.start, ...CH.route.route.map(q => [q.lat, q.lon])].map(([la, lo]) => { const [x, z] = xy(la, lo); return new THREE.Vector3(x, .6, z); });
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({color: p.route, dashSize: 2, gapSize: 1.4}));
    line.computeLineDistances(); S.route.add(line);
    CH.route.route.forEach((q, i) => { const [x, z] = xy(q.lat, q.lon); tag(String(i + 1), new THREE.Vector3(x, 1.5, z), 'rt'); });
  }
  paintTheme();
  if (!keepView) frame(false);
  render(); loop();
}

function tag(text, pos, cls) {
  const el = document.createElement('span'); el.textContent = text; if (cls) el.className = cls;
  S.labels.appendChild(el); S.tags.push({el, pos});
}

function frame(animate) {
  const b = new THREE.Box3(); S.plots.children.forEach(g => b.expandByPoint(g.position));
  const c = b.getCenter(new THREE.Vector3()), asp = S.camera.aspect || 1.4;
  const size = Math.max(40, b.getSize(new THREE.Vector3()).length()) * (asp < 1.2 ? 1.2 / Math.max(.55, asp) : 1);
  S.controls.target.copy(c);
  S.camera.position.set(c.x + size * .42, size * .5, c.z + size * .6);
  S.controls.autoRotate = !REDUCED && !animate; S.controls.update(); render();
}

function render() {
  if (!S) return;
  S.renderer.render(S.scene, S.camera);
  const w = S.box.clientWidth, h = S.box.clientHeight, v = new THREE.Vector3();
  S.tags.forEach(t => { v.copy(t.pos).project(S.camera); const off = v.z > 1;
    t.el.style.display = off ? 'none' : ''; t.el.style.left = ((v.x + 1) / 2 * w) + 'px'; t.el.style.top = ((1 - v.y) / 2 * h) + 'px'; });
}

function loop() {
  if (!S || S.running) return; S.running = true;
  const t0 = performance.now();
  const step = now => {
    if (!S.open || document.hidden) { S.running = false; return; }
    let busy = S.controls.update() || S.controls.autoRotate;
    S.plots.children.forEach(g => {                                         // columns grow to their height
      const d = g.userData; if (Math.abs(d.cur - d.h) > .01) { d.cur += (d.h - d.cur) * .12; busy = true; } else d.cur = d.h;
      d.col.scale.y = d.cur; d.col.position.y = d.cur / 2; d.cap.position.y = d.cur + 2;
      if (!REDUCED && d.alert !== 'green') { d.cap.rotation.y += .01; busy = true; }
    });
    if (!REDUCED) S.rings.children.forEach((r, i) => { if (i % 2 === 0) { r.material.opacity = .35 + .25 * Math.sin((now - t0) / 500); busy = true; } });
    render();
    if (busy) requestAnimationFrame(step); else S.running = false;
  };
  requestAnimationFrame(step);
}
function kick() { if (S && !S.running && S.open) loop(); }

window.Field3D = {
  open(box, off) {
    if (!S) { S = build(box); if (!S) return; }
    S.open = true; resize(); rebuild(off);
  },
  update(off) { if (S?.open) rebuild(off); },
  close() { if (S) { S.open = false; S.tip.hidden = true; } },
  // screen positions of the column tops (used by the automated UI test)
  points() { if (!S) return []; const w = S.box.clientWidth, h = S.box.clientHeight;
    return S.plots.children.map(g => { const v = g.position.clone(); v.y = g.userData.cur * .6; v.project(S.camera);
      return {id: g.userData.plot.id, x: (v.x + 1) / 2 * w, y: (1 - v.y) / 2 * h}; }); },
};
