// AgriSense Today header: a small low-poly farm island (three.js, MIT).
// Each tile is one of the most urgent plots, coloured by its alert (red, orange, yellow, green);
// plots not checked yet are plain crop green. A pin stands over every red plot.
// Decorative: the same facts are in the text beside it, so the canvas is aria-hidden.
import * as THREE from 'three';

const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches;
const ALERT = {red: 0xC0392B, orange: 0xE07A2E, yellow: 0xE3B53B, green: 0x58A55C, '': 0x7FB069};
const SOIL = 0x8A5A3B, SOIL_D = 0x6B442C, GRASS = 0x9BCB6B, PATH = 0xE9D9B4;

let S = null;

function mat(c, o = {}) { return new THREE.MeshStandardMaterial({color: c, roughness: .85, metalness: 0, flatShading: true, ...o}); }

function tree(x, z, s = 1) {
  const g = new THREE.Group();
  const trunk = new THREE.Mesh(new THREE.CylinderGeometry(.06 * s, .08 * s, .35 * s, 6), mat(0x7A5235));
  trunk.position.y = .17 * s; g.add(trunk);
  const crown = new THREE.Mesh(new THREE.IcosahedronGeometry(.28 * s, 0), mat(0x3F8F4A));
  crown.position.y = .5 * s; g.add(crown);
  const crown2 = new THREE.Mesh(new THREE.IcosahedronGeometry(.2 * s, 0), mat(0x55A85C));
  crown2.position.set(.12 * s, .66 * s, .05 * s); g.add(crown2);
  g.position.set(x, 0, z); g.traverse(m => { if (m.isMesh) { m.castShadow = true; } });
  return g;
}

function barn() {
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(.7, .45, .55), mat(0xB4382C));
  body.position.y = .225; g.add(body);
  const roofShape = new THREE.Shape(); roofShape.moveTo(-.4, 0); roofShape.lineTo(0, .32); roofShape.lineTo(.4, 0); roofShape.lineTo(-.4, 0);
  const roof = new THREE.Mesh(new THREE.ExtrudeGeometry(roofShape, {depth: .62, bevelEnabled: false}), mat(0xEDE6DA));
  roof.position.set(0, .45, -.31); g.add(roof);
  const door = new THREE.Mesh(new THREE.BoxGeometry(.22, .3, .02), mat(0xF4EEE3)); door.position.set(0, .15, .285); g.add(door);
  const silo = new THREE.Mesh(new THREE.CylinderGeometry(.16, .16, .8, 10), mat(0xD9D4C7)); silo.position.set(.52, .4, -.05); g.add(silo);
  const cap = new THREE.Mesh(new THREE.SphereGeometry(.16, 10, 6, 0, Math.PI * 2, 0, Math.PI / 2), mat(0x8E9A92)); cap.position.set(.52, .8, -.05); g.add(cap);
  g.traverse(m => { if (m.isMesh) { m.castShadow = true; m.receiveShadow = true; } });
  return g;
}

function rowsTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, 64, 64); g.fillStyle = 'rgba(0,0,0,.16)';
  for (let y = 4; y < 64; y += 8) g.fillRect(0, y, 64, 3);
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(2, 2); t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function build(canvas) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true, powerPreference: 'low-power'}); }
  catch (e) { return null; }
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const scene = new THREE.Scene();
  const cam = new THREE.PerspectiveCamera(30, 1, .1, 100);
  cam.position.set(6.2, 5.2, 6.2); cam.lookAt(0, .2, 0);

  scene.add(new THREE.HemisphereLight(0xF4FBEF, 0x2E5A3A, 1.5));
  const sun = new THREE.DirectionalLight(0xFFF1D6, 2.1);
  sun.position.set(4, 7, 3); sun.castShadow = true; sun.shadow.mapSize.set(512, 512);
  Object.assign(sun.shadow.camera, {left: -4, right: 4, top: 4, bottom: -4, near: 1, far: 20}); sun.shadow.bias = -.002;
  scene.add(sun);

  const island = new THREE.Group(); scene.add(island);
  // the island: grass top on a rounded block of soil
  const top = new THREE.Mesh(new THREE.CylinderGeometry(3, 3, .22, 8), mat(GRASS)); top.receiveShadow = true; island.add(top);
  const soil = new THREE.Mesh(new THREE.CylinderGeometry(3, 2.2, 1.1, 8), mat(SOIL)); soil.position.y = -.66; island.add(soil);
  const tip = new THREE.Mesh(new THREE.ConeGeometry(2.2, 1, 8), mat(SOIL_D)); tip.position.y = -1.7; tip.rotation.y = Math.PI / 8; island.add(tip);
  const path = new THREE.Mesh(new THREE.BoxGeometry(.32, .02, 4.6), mat(PATH)); path.position.set(.95, .12, 0); path.receiveShadow = true; island.add(path);

  const tiles = new THREE.Group(); tiles.position.y = .11; island.add(tiles);
  const farm = barn(); farm.position.set(1.85, .11, -1.1); farm.rotation.y = -Math.PI / 2.4; island.add(farm);
  [[2.1, .9, 1], [1.7, 1.7, .8], [-2.3, -.4, .9], [2.3, -.1, .7], [-1.3, 2.1, .8], [.2, -2.4, .9]].forEach(([x, z, s]) => {
    const t = tree(x, z, s); t.position.y = .11; island.add(t);
  });
  const tank = new THREE.Mesh(new THREE.CylinderGeometry(.42, .42, .06, 16), mat(0x6FB3D9, {roughness: .3}));
  tank.position.set(-1.9, .14, 1.35); island.add(tank);

  return {renderer, scene, cam, island, tiles, pins: [], rows: rowsTexture(), t0: performance.now(), on: true, raf: 0};
}

function setPlots(plots) {
  const {tiles, rows} = S;
  while (tiles.children.length) { const c = tiles.children.pop(); c.traverse(m => { m.geometry?.dispose(); m.material?.dispose?.(); }); }
  S.pins = [];
  const list = (plots || []).slice(0, 9);
  while (list.length < 9) list.push(null);
  list.forEach((p, i) => {
    const r = Math.floor(i / 3), c = i % 3, a = p?.last?.alert || '';
    const color = ALERT[a] ?? ALERT[''];
    const h = .08 + (a === 'red' ? .1 : a === 'orange' ? .07 : a === 'yellow' ? .05 : .03);
    const m = new THREE.Mesh(new THREE.BoxGeometry(1, h, .95), mat(color, {map: rows}));
    m.position.set(-1.35 + c * 1.08, h / 2, -1.1 + r * 1.05); m.receiveShadow = true; m.castShadow = true;
    if (!p) m.material.color.setHex(0xB9D88E);
    tiles.add(m);
    if (a === 'red') {
      const pin = new THREE.Group();
      const stick = new THREE.Mesh(new THREE.CylinderGeometry(.025, .025, .5, 6), mat(0xF4EEE3)); stick.position.y = .25; pin.add(stick);
      const head = new THREE.Mesh(new THREE.SphereGeometry(.13, 12, 8), mat(0xE5483A, {emissive: 0x5A0F08})); head.position.y = .55; pin.add(head);
      pin.position.set(m.position.x, h, m.position.z); pin.traverse(x => { if (x.isMesh) x.castShadow = true; });
      tiles.add(pin); S.pins.push(pin);
    }
  });
}

function resize() {
  const {renderer, cam} = S, el = renderer.domElement;
  const w = el.clientWidth, h = el.clientHeight; if (!w || !h) return;
  renderer.setSize(w, h, false); cam.aspect = w / h;
  cam.fov = w / h < 1.1 ? 38 : 30; cam.updateProjectionMatrix();
}

function frame(now) {
  S.raf = 0;
  const t = (now - S.t0) / 1000;
  S.island.rotation.y = -.5 + (REDUCED ? 0 : t * .12 + scrollY * .004);   // turns a little more as the page scrolls
  S.island.position.y = REDUCED ? 0 : Math.sin(t * 1.1) * .06;
  S.pins.forEach((p, i) => { p.position.y = (p.userData.y ??= p.position.y) + (REDUCED ? 0 : Math.abs(Math.sin(t * 2.2 + i)) * .12); });
  S.renderer.render(S.scene, S.cam);
  if (S.on && !REDUCED) S.raf = requestAnimationFrame(frame);
}
function play() { if (!S.raf) S.raf = requestAnimationFrame(frame); }

export function mountFarm(canvas, plots) {
  if (!S) {
    S = build(canvas);
    if (!S) { canvas.hidden = true; canvas.closest('.td-hero')?.classList.add('no3d'); return; }
    new ResizeObserver(() => { resize(); play(); }).observe(canvas);
    new IntersectionObserver(es => { S.on = es[0].isIntersecting && !document.hidden; if (S.on) play(); }).observe(canvas);
    document.addEventListener('visibilitychange', () => { S.on = !document.hidden; if (S.on) play(); });
    resize();
  }
  setPlots(plots); play();
}
