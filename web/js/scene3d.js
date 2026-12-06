/* Doodlio's 3D backdrop: one fixed WebGL scene behind the home page (Three.js).
   Craft-table objects (pencils, crayons, ABC blocks, paper planes, clay shapes, doodle squiggles) and a
   3D Doodlio puppet, drawn like the rest of the site: flat cel shading, dark-pewter ink outlines, and only
   the five palette colours. The page sections slide over it. The camera rides down with the scroll, so
   near objects move with the page and far ones drift slowly (depth parallax); the puppet dances as you
   scroll and plays backwards when you scroll up.
   Skipped entirely with reduced motion or without WebGL; the page is complete without it. */
import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

const C = { marigold: 0xe3a63b, berry: 0x8e3b46, sand: 0xdac2b2, pearl: 0xf7f2e0, olive: 0x707b6d, pewter: 0x3a3d3a };
const HEX = { berry: '#8E3B46', sand: '#DAC2B2', pearl: '#F7F2E0', olive: '#707B6D', pewter: '#3A3D3A' };

function webglOK() {
  try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch { return false; }
}
if (!matchMedia('(prefers-reduced-motion: reduce)').matches && webglOK()) start();

async function start() {
  // the letter blocks use the site's display font: wait for it (but never for long)
  try { await Promise.race([document.fonts.load('800 160px "Baloo 2"'), new Promise((r) => setTimeout(r, 1500))]); } catch { /* fine */ }

  /* ---------- renderer, camera, light ---------- */
  const canvas = document.createElement('canvas');
  canvas.id = 'scene3d'; canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'low-power' });
  renderer.setClearColor(0x000000, 0);
  const scene = new THREE.Scene();
  const FOV = 35, CAM_Z = 20;
  const camera = new THREE.PerspectiveCamera(FOV, 1, 0.1, 80);
  camera.position.z = CAM_Z;
  scene.fog = new THREE.Fog(C.pearl, 21, 44); // far objects melt into the page colour, like paper
  scene.add(new THREE.HemisphereLight(0xffffff, C.sand, 2.0));
  const sun = new THREE.DirectionalLight(0xffffff, 2.4); sun.position.set(6, 9, 12); scene.add(sun);

  /* ---------- the drawn look: 3-step cel shading + an ink outline (inverted hull) ---------- */
  const grad = new THREE.DataTexture(new Uint8Array([120, 196, 255]), 3, 1, THREE.RedFormat);
  grad.minFilter = grad.magFilter = THREE.NearestFilter; grad.needsUpdate = true;
  const mats = {};
  const paint = (name) => (mats[name] ||= new THREE.MeshToonMaterial({ color: C[name], gradientMap: grad }));
  const inkMat = (w) => {
    const m = new THREE.MeshBasicMaterial({ color: C.pewter, side: THREE.BackSide });
    m.onBeforeCompile = (s) => { s.vertexShader = s.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>\ntransformed += normal * ${w.toFixed(3)};`); };
    return m;
  };
  const INK = inkMat(0.045), INK_THIN = inkMat(0.03);
  function inked(geo, mat, ink = INK) {
    const g = new THREE.Group();
    g.add(new THREE.Mesh(geo, mat), new THREE.Mesh(geo, ink));
    return g;
  }
  const at = (obj, x, y, z = 0) => { obj.position.set(x, y, z); return obj; };

  /* ---------- the objects ---------- */
  function pencil() {
    const g = new THREE.Group();
    g.add(inked(new THREE.CylinderGeometry(0.18, 0.18, 2.2, 6), paint('sand')));
    g.add(at(inked(new THREE.ConeGeometry(0.18, 0.45, 6), paint('pearl')), 0, 1.325));
    g.add(at(inked(new THREE.ConeGeometry(0.068, 0.17, 6), paint('pewter'), INK_THIN), 0, 1.465));
    g.add(at(inked(new THREE.CylinderGeometry(0.19, 0.19, 0.2, 16), paint('olive')), 0, -1.2));
    g.add(at(inked(new THREE.CylinderGeometry(0.18, 0.18, 0.3, 16), paint('berry')), 0, -1.45));
    return g;
  }
  function crayon(col) {
    const g = new THREE.Group();
    g.add(inked(new THREE.CylinderGeometry(0.22, 0.22, 1.6, 20), paint(col)));
    g.add(at(inked(new THREE.CylinderGeometry(0.08, 0.22, 0.36, 20), paint(col)), 0, 0.98));
    g.add(new THREE.Mesh(new THREE.CylinderGeometry(0.226, 0.226, 0.9, 20), paint('pearl')));
    [-0.36, 0.36].forEach((y) => g.add(at(new THREE.Mesh(new THREE.CylinderGeometry(0.229, 0.229, 0.07, 20), paint('pewter')), 0, y)));
    return g;
  }
  function letterTexture(ch, bg) {
    const cv = document.createElement('canvas'); cv.width = cv.height = 256;
    const x = cv.getContext('2d');
    x.fillStyle = HEX[bg]; x.fillRect(0, 0, 256, 256);
    x.strokeStyle = HEX.pearl; x.lineWidth = 10; x.beginPath(); x.roundRect(26, 26, 204, 204, 28); x.stroke();
    x.fillStyle = bg === 'berry' ? HEX.pearl : HEX.pewter; x.font = '800 168px "Baloo 2", "Trebuchet MS", sans-serif';
    x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(ch, 128, 142);
    const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
    return t;
  }
  function block(letters, bg) {
    const geo = new RoundedBoxGeometry(1.2, 1.2, 1.2, 4, 0.14);
    const faces = [...letters].map((ch) => new THREE.MeshToonMaterial({ map: letterTexture(ch, bg), gradientMap: grad }));
    return inked(geo, faces);
  }
  function plane() {
    const v = [0, 0, 1.3, -1, 0.05, -0.7, 0, 0, -0.7, 1, 0.05, -0.7, 0, -0.32, -0.7];
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(v, 3));
    geo.setIndex([0, 2, 1, 0, 3, 2, 0, 4, 2, 0, 2, 4]);
    geo.computeVertexNormals();
    const g = new THREE.Group();
    g.add(new THREE.Mesh(geo, new THREE.MeshToonMaterial({ color: C.pearl, gradientMap: grad, side: THREE.DoubleSide })));
    g.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: C.pewter })));
    return g;
  }
  const blob = (col) => { const b = inked(new THREE.IcosahedronGeometry(0.62, 4), paint(col)); b.scale.set(1, 0.86, 0.94); return b; };
  const ring = (col) => inked(new THREE.TorusGeometry(0.52, 0.2, 18, 48), paint(col));
  function squiggle(col) {
    const pts = []; for (let i = 0; i <= 8; i++) pts.push(new THREE.Vector3(i * 0.32 - 1.28, Math.sin(i * 1.4) * 0.38, Math.cos(i * 0.9) * 0.2));
    return inked(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 90, 0.1, 10), paint(col), INK_THIN);
  }

  /* ---------- the Doodlio puppet: the 16-joint idea in 3D, joints as pearl beads ---------- */
  function puppet() {
    const root = new THREE.Group(), body = new THREE.Group(); root.add(body);
    const joint = (r = 0.17) => inked(new THREE.SphereGeometry(r, 20, 16), paint('marigold'), INK_THIN); // joints in the accent colour
    const bone = (len, r, col) => { const geo = new THREE.CapsuleGeometry(r, len, 6, 16); geo.translate(0, -len / 2, 0); return inked(geo, paint(col)); };
    const up = (len, r, col) => { const b = bone(len, r, col); b.rotation.z = Math.PI; return b; };
    const torso = up(1.25, 0.2, 'berry'); body.add(torso, joint(0.2));
    const chest = at(new THREE.Group(), 0, 1.25); body.add(chest); chest.add(joint(0.19));
    const head = at(inked(new THREE.SphereGeometry(0.46, 28, 22), paint('sand')), 0, 0.78); chest.add(head);
    [-0.15, 0.15].forEach((x) => head.add(at(new THREE.Mesh(new THREE.SphereGeometry(0.055, 12, 10), paint('pewter')), x, 0.05, 0.42)));
    const smile = new THREE.Mesh(new THREE.TorusGeometry(0.12, 0.025, 8, 20, Math.PI), paint('pewter'));
    smile.rotation.z = Math.PI; head.add(at(smile, 0, -0.1, 0.43));
    const limb = (parent, x, y, col, l1, l2) => {
      const p = at(new THREE.Group(), x, y); parent.add(p); p.add(joint(), bone(l1, 0.12, col));
      const k = at(new THREE.Group(), 0, -l1); p.add(k); k.add(joint(0.15), bone(l2, 0.11, col), at(joint(0.15), 0, -l2));
      return { p, k };
    };
    const arm = [limb(chest, -0.5, -0.05, 'olive', 0.78, 0.72), limb(chest, 0.5, -0.05, 'olive', 0.78, 0.72)];
    const leg = [limb(body, -0.24, 0, 'sand', 0.92, 0.9), limb(body, 0.24, 0, 'sand', 0.92, 0.9)];
    return {
      root,
      pose(t, idle) { // t follows the scroll: forward when you scroll down, backward when you scroll up
        const w = 0.5 + 0.5 * Math.sin(t), w2 = 0.5 + 0.5 * Math.sin(t + Math.PI);
        arm[0].p.rotation.z = -(0.35 + 1.5 * w); arm[0].k.rotation.z = -0.9 * w;
        arm[1].p.rotation.z = 0.35 + 1.5 * w2; arm[1].k.rotation.z = 0.9 * w2;
        leg[0].p.rotation.x = 0.5 * Math.sin(t); leg[1].p.rotation.x = -0.5 * Math.sin(t);
        leg[0].k.rotation.x = -0.55 * Math.max(0, Math.sin(t)); leg[1].k.rotation.x = -0.55 * Math.max(0, -Math.sin(t));
        leg[0].p.rotation.z = -0.08; leg[1].p.rotation.z = 0.08;
        chest.rotation.z = 0.1 * Math.sin(t); head.rotation.z = -0.12 * Math.sin(t + 0.6);
        body.position.y = 0.12 * Math.abs(Math.sin(t)) + 0.03 * Math.sin(idle * 2);
        body.rotation.y = 0.45 * Math.sin(t * 0.5);
      },
    };
  }

  /* ---------- lay the objects out down the page (deterministic, so it looks the same every visit) ---------- */
  let seed = 7; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const narrow = innerWidth < 760;
  const makers = [
    pencil, () => block('ABCDEF', 'sand'), () => crayon('berry'), plane, () => blob('olive'), () => ring('sand'),
    () => squiggle('berry'), () => crayon('olive'), () => block('123456', 'berry'), () => blob('berry'), pencil,
    () => ring('olive'), plane, () => block('XYZDOO', 'olive'), () => squiggle('olive'), () => crayon('sand'),
  ];
  const N = narrow ? 12 : 24;
  const items = [];
  for (let i = 0; i < N; i++) {
    const obj = makers[i % makers.length]();
    const deep = i % 5 === 3 || i < 2; // a few far back, faint behind the text (the first two behind the hero)
    items.push({
      obj, deep,
      f: (i + 0.25 + rnd() * 0.5) / N, // where on the page (fraction of its height)
      side: i % 2 ? 1 : -1, xr: 0.9 + rnd() * 0.12, xd: rnd() * 2 - 1, // near ones sit at the very edges and peek in
      z: deep ? -12 - rnd() * 6 : -2 + rnd() * 4,
      s: (deep ? 1.5 : 0.95) * (0.8 + rnd() * 0.4),
      rx: rnd() * 6.28, ry: rnd() * 6.28, rz: rnd() * 6.28,
      vx: (rnd() - 0.5) * 1.4, vy: (rnd() - 0.5) * 1.6, vz: (rnd() - 0.5) * 1.0, ph: rnd() * 6.28,
    });
    scene.add(obj);
  }
  // the two behind the hero go in the gap between its words and its picture, low down, away from the heading
  if (!narrow) { Object.assign(items[0], { xd: 0.02, f: 0.075 }); Object.assign(items[1], { xd: 0.16, f: 0.02 }); }
  const doll = puppet(); scene.add(doll.root);
  const anchor = document.querySelector('.safe .box') || document.querySelector('.safe');

  /* ---------- sizes: 1 CSS pixel at depth 0 = k world units, so depth-0 things scroll exactly with the page ---------- */
  let k = 0.014, halfH = 6, aspect = 1, pageH = 3000, dollOn = false;
  const halfW = (z) => (CAM_Z - z) * Math.tan(THREE.MathUtils.degToRad(FOV / 2)) * aspect;
  function layout() {
    const w = innerWidth, h = innerHeight;
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.6));
    renderer.setSize(w, h, false);
    aspect = w / h; camera.aspect = aspect; camera.updateProjectionMatrix();
    halfH = CAM_Z * Math.tan(THREE.MathUtils.degToRad(FOV / 2)); k = (2 * halfH) / h;
    pageH = document.documentElement.scrollHeight;
    // near objects start below the hero (its text runs right to the page edge); far ones fill the whole page
    const hero = document.querySelector('.hero'), h0 = hero ? (hero.offsetTop + hero.offsetHeight * 0.92) / pageH : 0;
    items.forEach((it) => {
      it.y = (it.deep ? it.f : h0 + it.f * (1 - h0)) * pageH * k;
      const x = it.deep ? it.xd * halfW(it.z) * 0.8 : it.side * halfW(it.z) * it.xr;
      it.obj.position.set(x, -it.y, it.z); it.obj.scale.setScalar(it.s);
    });
    // the puppet stands in the margin beside the safety box, if there is room for it
    if (anchor) {
      const r = anchor.getBoundingClientRect(), margin = (w - r.width) / 2;
      dollOn = margin > 210;
      const px = r.width / 2 + margin * 0.5, py = r.top + scrollY + r.height * 0.62;
      doll.root.position.set(px * k, -py * k, 0.5);
      doll.base = Math.min(1, margin / 330) * 0.95;
    }
    doll.root.visible = dollOn;
  }
  layout();
  addEventListener('resize', layout);
  addEventListener('load', layout);
  new ResizeObserver(() => { if (Math.abs(document.documentElement.scrollHeight - pageH) > 4) layout(); }).observe(document.body);

  /* ---------- a little camera drift toward the mouse ---------- */
  let mx = 0, my = 0, cx = 0, cy = 0;
  addEventListener('pointermove', (e) => { mx = e.clientX / innerWidth - 0.5; my = e.clientY / innerHeight - 0.5; }, { passive: true });

  /* ---------- the loop: everything is a function of the scroll position (plus a slow idle float) ---------- */
  const fog = new THREE.Color(), clock = new THREE.Clock();
  let frame = 0;
  canvas.classList.add('on');
  renderer.setAnimationLoop(() => {
    const t = clock.getElapsedTime(), y = scrollY, h = innerHeight;
    const prog = y / Math.max(1, pageH - h);
    cx += (mx - cx) * 0.04; cy += (my - cy) * 0.04;
    camera.position.set(cx * 0.9, -(y + h / 2) * k - cy * 0.5, CAM_Z);
    camera.rotation.set(cy * 0.02, cx * 0.035, Math.sin(prog * Math.PI * 2) * 0.025);

    items.forEach((it) => {
      const sc = y * 0.0016;
      it.obj.rotation.set(it.rx + it.vx * (sc + t * 0.12), it.ry + it.vy * (sc + t * 0.12), it.rz + it.vz * sc);
      it.obj.position.y = -it.y + Math.sin(t * 0.7 + it.ph) * 0.12;
    });

    if (dollOn) {
      // it pops up as its section arrives, then dances with the scroll
      const r = anchor.getBoundingClientRect();
      const p = THREE.MathUtils.clamp((h - r.top) / (h * 0.55), 0, 1), e = 1 - Math.pow(1 - p, 3);
      doll.root.scale.setScalar(Math.max(0.001, e * doll.base));
      doll.root.rotation.y = (1 - e) * -1.4 - cx * 0.4;
      doll.pose(y * 0.0045, t);
    }

    if (frame++ % 6 === 0) { // fog follows the page colour that motion.js eases between sections
      fog.setStyle(getComputedStyle(document.body).backgroundColor); scene.fog.color.copy(fog);
    }
    renderer.render(scene, camera);
  });
}
