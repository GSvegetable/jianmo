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
  const ao = new Float32Array(n);
  const ab = decode(part.ao);
  for (let i = 0; i < n; i++) ao[i] = ab[i] / 255;
  const ro = new Float32Array(n);
  const rb = decode(part.rough);
  for (let i = 0; i < n; i++) ro[i] = rb[i] / 255;
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(nrm, 3));
  geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
  geo.setAttribute('aAO', new THREE.BufferAttribute(ao, 1));
  geo.setAttribute('aRough', new THREE.BufferAttribute(ro, 1));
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
  const btnLine = document.getElementById('line');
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

  const mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.8, metalness: 0.0 });
  mat.onBeforeCompile = function (shader) {
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nattribute float aAO;\nattribute float aRough;\nvarying float vAO;\nvarying float vRough;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvAO = aAO;\nvRough = aRough;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying float vAO;\nvarying float vRough;')
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = vRough;')
      .replace('#include <aomap_fragment>', '#include <aomap_fragment>\nreflectedLight.indirectDiffuse *= vAO;\nreflectedLight.directDiffuse *= mix(1.0, vAO, 0.42);')
      .replace('#include <opaque_fragment>', 'float fres = pow(1.0 - saturate(dot(normalize(vViewPosition), normal)), 3.0);\noutgoingLight += fres * 0.11 * vec3(0.80, 0.88, 1.0);\n#include <opaque_fragment>');
  };

  const outlineMat = new THREE.ShaderMaterial({
    uniforms: { uT: { value: 0.004 } },
    vertexShader: 'uniform float uT;\nvoid main(){\n  vec3 p = position + normalize(normal) * uT;\n  gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);\n}',
    fragmentShader: 'void main(){\n  gl_FragColor = vec4(0.12, 0.14, 0.20, 1.0);\n  #include <colorspace_fragment>\n}',
    side: THREE.BackSide
  });

  const outlines = [];
  function buildGroup(model) {
    const g = new THREE.Group();
    for (const part of model.parts) {
      const geo = buildGeometry(part, model);
      const m = new THREE.Mesh(geo, mat);
      m.castShadow = true;
      m.receiveShadow = true;
      g.add(m);
      const o = new THREE.Mesh(geo, outlineMat);
      g.add(o);
      outlines.push(o);
    }
    scene.add(g);
    return g;
  }
  const body = buildGroup(M.main);
  const features = buildGroup(M.features);

  scene.add(new THREE.HemisphereLight(0xf2f5ff, 0xd9d2c6, 0.78));
  const key = new THREE.DirectionalLight(0xfff6ea, 1.9);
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
  const rim = new THREE.DirectionalLight(0xbcd2ff, 1.05);
  rim.position.set(-2.2, 2.2, -2.6);
  scene.add(rim);
  const fill = new THREE.DirectionalLight(0xffffff, 0.35);
  fill.position.set(-2.4, 1.2, 2.2);
  scene.add(fill);

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(8, 8), new THREE.ShadowMaterial({ opacity: 0.18 }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(floor);

  const controls = new OrbitControls(camera, canvas);
  controls.target.copy(TARGET);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.enablePan = true;
  controls.screenSpacePanning = true;
  controls.minDistance = 1.2;
  controls.maxDistance = 6.5;
  controls.maxPolarAngle = Math.PI / 2 - 0.03;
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
  if (btnLine) {
    btnLine.addEventListener('click', function () {
      const on = !outlineMat.visible;
      for (const o of outlines) o.visible = on;
      btnLine.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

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
    const dist = camera.position.distanceTo(controls.target);
    outlineMat.uniforms.uT.value = 0.0009 * dist;
    renderer.render(scene, camera);
    const az = Math.round(THREE.MathUtils.radToDeg(controls.getAzimuthalAngle()));
    const dg = ((az % 360) + 360) % 360;
    if (dg !== lastDeg) { degEl.textContent = dg; lastDeg = dg; }
    const zm = Math.round(100 * HOME_DIST / dist);
    if (zm !== lastZoom) { zoomEl.textContent = zm; lastZoom = zm; }
  }

  if (loading) loading.remove();
  requestAnimationFrame(tick);
  window.__RYO__ = { scene, camera, controls, body, features, renderer, outlineMat, outlines };
}

main();
