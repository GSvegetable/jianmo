import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

function decode(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
function s2l(c) { return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); }

function buildGeometry(part, q) {
  const n = part.vertexCount;
  const pq = new Uint16Array(decode(part.positions).buffer);
  const pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    pos[i * 3] = q.min[0] + pq[i * 3] / 65535 * q.span[0];
    pos[i * 3 + 1] = q.min[1] + pq[i * 3 + 1] / 65535 * q.span[1];
    pos[i * 3 + 2] = q.min[2] + pq[i * 3 + 2] / 65535 * q.span[2];
  }
  const nq = new Int8Array(decode(part.normals).buffer);
  const nrm = new Float32Array(n * 3);
  for (let i = 0; i < n * 3; i++) nrm[i] = nq[i] / 127;
  const cb = decode(part.colors);
  const col = new Float32Array(n * 3);
  for (let i = 0; i < n * 3; i++) col[i] = s2l(cb[i] / 255);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(nrm, 3));
  geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
  geo.setIndex(new THREE.BufferAttribute(new Uint16Array(decode(part.indices).buffer), 1));
  geo.computeBoundingSphere();
  return geo;
}

function main() {
  const M = window.__RYO_MODEL__;
  const canvas = document.getElementById('scene');
  const stage = document.getElementById('stage');
  const degEl = document.getElementById('deg');
  const zoomEl = document.getElementById('zoom');
  const btnAuto = document.getElementById('auto');
  const btnReset = document.getElementById('reset');
  const loading = document.getElementById('loading');

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.NoToneMapping;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 30);
  const HOME = new THREE.Vector3(0.0, 1.02, 3.55);
  const TARGET = new THREE.Vector3(0, 0.82, 0);
  camera.position.copy(HOME);

  const mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.82, metalness: 0.0 });
  function buildGroup(model) {
    const g = new THREE.Group();
    for (const part of model.parts) {
      const m = new THREE.Mesh(buildGeometry(part, model), mat);
      m.castShadow = true;
      m.receiveShadow = true;
      g.add(m);
    }
    scene.add(g);
    return g;
  }
  const body = buildGroup(M.main);
  const features = buildGroup(M.features);

  scene.add(new THREE.HemisphereLight(0xffffff, 0xd8d3cb, 0.85));
  const key = new THREE.DirectionalLight(0xffffff, 1.75);
  key.position.set(1.6, 3.2, 2.6);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.camera.near = 0.5;
  key.shadow.camera.far = 10;
  key.shadow.camera.left = -1.4;
  key.shadow.camera.right = 1.4;
  key.shadow.camera.top = 2.2;
  key.shadow.camera.bottom = -0.4;
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = 0.02;
  key.shadow.radius = 6;
  scene.add(key);
  const rim = new THREE.DirectionalLight(0xcfe0ff, 0.7);
  rim.position.set(-2.2, 2.2, -2.6);
  scene.add(rim);

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(8, 8), new THREE.ShadowMaterial({ opacity: 0.16 }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(floor);

  const controls = new OrbitControls(camera, canvas);
  controls.target.copy(TARGET);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.enablePan = true;
  controls.minDistance = 1.5;
  controls.maxDistance = 6.5;
  controls.maxPolarAngle = Math.PI / 2 - 0.03;
  controls.screenSpacePanning = true;
  controls.autoRotate = false;
  controls.autoRotateSpeed = 6.0;
  controls.update();
  const HOME_DIST = camera.position.distanceTo(TARGET);

  function resize() {
    const w = stage.clientWidth, h = stage.clientHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / Math.max(h, 1);
    camera.updateProjectionMatrix();
  }
  window.addEventListener('resize', resize);
  resize();

  let tween = null;
  function resetView() {
    controls.autoRotate = false;
    btnAuto.setAttribute('aria-pressed', 'false');
    tween = {
      t0: performance.now(), dur: 420,
      from: camera.position.clone(), to: HOME.clone(),
      fT: controls.target.clone(), toT: TARGET.clone()
    };
  }

  btnAuto.addEventListener('click', function () {
    const on = !controls.autoRotate;
    controls.autoRotate = on;
    btnAuto.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
  btnReset.addEventListener('click', resetView);
  canvas.addEventListener('dblclick', resetView);

  let lastDeg = -1, lastZoom = -1;
  function tick(now) {
    requestAnimationFrame(tick);
    if (tween) {
      const p = Math.min(1, (now - tween.t0) / tween.dur);
      const e = 1 - Math.pow(1 - p, 3);
      camera.position.lerpVectors(tween.from, tween.to, e);
      controls.target.lerpVectors(tween.fT, tween.toT, e);
      if (p >= 1) tween = null;
    }
    controls.update();
    renderer.render(scene, camera);
    const az = Math.round(THREE.MathUtils.radToDeg(controls.getAzimuthalAngle()));
    const dg = ((az % 360) + 360) % 360;
    if (dg !== lastDeg) { degEl.textContent = dg; lastDeg = dg; }
    const zm = Math.round(100 * HOME_DIST / camera.position.distanceTo(controls.target));
    if (zm !== lastZoom) { zoomEl.textContent = zm; lastZoom = zm; }
  }

  if (loading) loading.remove();
  requestAnimationFrame(tick);
  window.__RYO__ = { scene, camera, controls, body, features, renderer };
}

main();
