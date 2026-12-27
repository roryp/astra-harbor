import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { drive, moveBoat, rectangle, sweptHit } from './physics.mjs';
import { HarborSound } from './sound.mjs';

const canvas = document.getElementById('game');
const scoreEl = document.getElementById('score');
const cargoEl = document.getElementById('cargo');
const timerEl = document.getElementById('timer');
const bannerEl = document.getElementById('banner');
const btnCam = document.getElementById('btn-cam');
const btnReset = document.getElementById('btn-reset');
const btnMute = document.getElementById('btn-mute');
const btnAgain = document.getElementById('btn-again');
const winPanel = document.getElementById('win-panel');
const winTime = document.getElementById('win-time');
const bestTime = document.getElementById('best-time');
const newBest = document.getElementById('new-best');
const BEST_KEY = 'astra-harbor.best-time-ms.v1';
const MUTE_KEY = 'astra-harbor.muted.v1';
function readSetting(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
function writeSetting(key, value) {
  try { localStorage.setItem(key, String(value)); } catch { /* private browsing */ }
}
const audio = new HarborSound(readSetting(MUTE_KEY) === 'true');
function syncMute() {
  btnMute.textContent = audio.muted ? 'Sound: Off' : 'Sound: On';
  btnMute.setAttribute('aria-pressed', String(audio.muted));
}
syncMute();
btnMute.addEventListener('click', () => {
  audio.setMuted(!audio.muted);
  writeSetting(MUTE_KEY, audio.muted);
  syncMute();
  if (!audio.muted) void audio.unlock();
});
function formatTime(ms, precise = false) {
  const seconds = Math.floor(Math.max(0, ms) / 1000);
  const base = String(Math.floor(seconds / 60)).padStart(2, '0') + ':' + String(seconds % 60).padStart(2, '0');
  return precise ? base + '.' + String(Math.floor((ms % 1000) / 10)).padStart(2, '0') : base;
}

const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.1;

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x16243a);
scene.fog = new THREE.FogExp2(0x1b2d47, 0.011);

const camera = new THREE.PerspectiveCamera(50, window.innerWidth / window.innerHeight, 0.1, 400);
camera.position.set(0, 14, 24);

const orbit = new OrbitControls(camera, renderer.domElement);
orbit.enableDamping = true;
orbit.enabled = false;

// Golden-hour maritime lighting
const hemi = new THREE.HemisphereLight(0xffd2a6, 0x16304c, 0.9);
scene.add(hemi);
const sun = new THREE.DirectionalLight(0xffb56b, 2.2);
sun.position.set(35, 28, 22);
scene.add(sun);
const beaconLight = new THREE.PointLight(0xffd97d, 6, 45, 1.5);
beaconLight.position.set(0, 16, 0);
scene.add(beaconLight);

const loader = new GLTFLoader();
const state = {
  boat: null,
  mixer: null,
  spawn: new THREE.Vector3(0, 0, 22),
  dock: new THREE.Vector3(0, 0, 14),
  crates: [],
  reefs: [],
  buoys: [],
  carrying: null,
  delivered: 0,
  totalCrates: 3,
  vel: 0,
  heading: 0,
  followCam: true,
  startTime: null,
  finalTime: null,
  bestTime: Math.max(0, Number(readSetting(BEST_KEY))) || null,
  won: false,
  ready: false,
  hullRadius: 2.2,
  obstacles: [],
  cargoDisplay: null,
  wake: [],
  wakeTimer: 0,
  lastImpact: -Infinity,
  lastHit: null,

};

const keys = new Set();
const controlKeys = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'ArrowUp', 'ArrowLeft', 'ArrowDown', 'ArrowRight']);
window.addEventListener('keydown', (e) => {
  if (!controlKeys.has(e.code)) return;
  e.preventDefault();
  if (state.ready && !state.won) {
    keys.add(e.code);
    void audio.unlock();
    if (state.startTime === null) state.startTime = performance.now();
  }
});
window.addEventListener('keyup', (e) => keys.delete(e.code));
function clearControls() { keys.clear(); audio.update(0, false); }
window.addEventListener('blur', clearControls);
document.addEventListener('visibilitychange', () => { if (document.hidden) clearControls(); });
window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

btnCam.addEventListener('click', () => {
  state.followCam = !state.followCam;
  orbit.enabled = !state.followCam;
  btnCam.textContent = state.followCam ? 'Camera: Follow' : 'Camera: Orbit';
});

function resetGame() {
  if (state.boat) {
    state.boat.position.copy(state.spawn);
    state.boat.position.y = 0;
    state.boat.rotation.set(0, 0, 0);
  }
  state.vel = 0;
  state.heading = 0;
  state.carrying = null;
  state.delivered = 0;
  state.won = false;
  state.startTime = null;
  state.finalTime = null;
  state.lastImpact = -Infinity;
  state.lastHit = null;
  state.wakeTimer = 0;
  clearControls();
  winPanel.hidden = true;
  timerEl.textContent = '00:00';
  state.wake.forEach(w => { w.age = 10; w.mesh.visible = false; });
  if (state.cargoDisplay) state.cargoDisplay.visible = false;
  if (state.boat && state.followCam) {
    camera.position.copy(state.spawn).add(new THREE.Vector3(0, 6.5, 10));
    camera.lookAt(state.spawn.x, 1.2, state.spawn.z);
  }

  state.crates.forEach((c) => {
    c.mesh.visible = true;
    c.mesh.position.copy(c.home);
    c.delivered = false;
  });
  updateHud('Steer with WASD / Arrow keys. Collect glowing crates and deliver to the pier!');
}
btnReset.addEventListener('click', () => { if (state.ready) resetGame(); });
btnAgain.addEventListener('click', () => { resetGame(); canvas.focus(); });

function winGame(now) {
  state.won = true;
  state.finalTime = Math.round(now - (state.startTime ?? now));
  state.vel = 0;
  clearControls();
  timerEl.textContent = formatTime(state.finalTime);
  const record = !state.bestTime || state.finalTime < state.bestTime;
  if (record) {
    state.bestTime = state.finalTime;
    writeSetting(BEST_KEY, state.bestTime);
  }
  winTime.textContent = formatTime(state.finalTime, true);
  bestTime.textContent = formatTime(state.bestTime, true);
  newBest.hidden = !record;
  winPanel.hidden = false;
  btnAgain.focus();
  updateHud('All three crates safely delivered. Harbor complete!');
}

function buildTerrainOutline(land) {
  // Use the exported mesh's broad submerged ring rather than an ellipse:
  // its concave cove and irregular headlands remain navigable.
  land.updateMatrixWorld(true);
  const vertices = [];
  land.traverse(obj => {
    const pos = obj.geometry?.getAttribute('position');
    if (!obj.isMesh || !pos) return;
    const v = new THREE.Vector3();
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(obj.matrixWorld);
      vertices.push({ x: v.x, y: v.y, z: v.z });
    }
  });
  let bottom = Infinity;
  for (const v of vertices) bottom = Math.min(bottom, v.y);
  const unique = new Map();
  for (const v of vertices) {
    if (Math.abs(v.y - bottom) < 0.015) unique.set(v.x.toFixed(4) + ',' + v.z.toFixed(4), { x: v.x, z: v.z });
  }
  const outline = [...unique.values()];
  if (outline.length < 8) throw new Error('Cannot find island collision outline');
  const center = outline.reduce((p, v) => ({ x: p.x + v.x / outline.length, z: p.z + v.z / outline.length }), { x: 0, z: 0 });
  outline.sort((a, b) => Math.atan2(a.z - center.z, a.x - center.x) - Math.atan2(b.z - center.z, b.x - center.x));
  return outline;
}

function createWake() {
  const geometry = new THREE.RingGeometry(0.72, 1, 32);
  for (let i = 0; i < 28; i++) {
    const material = new THREE.MeshBasicMaterial({ color: 0xc3f7ef, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.rotation.x = -Math.PI / 2;
    mesh.visible = false;
    scene.add(mesh);
    state.wake.push({ mesh, age: 10, heading: 0 });
  }
}
function updateWake(dt) {
  state.wakeTimer += dt;
  if (Math.abs(state.vel) > 1.1 && !state.won && state.wakeTimer >= 0.115) {
    state.wakeTimer = 0;
    const w = state.wake.find(v => v.age >= 1.5);
    if (w) {
      const dir = Math.sign(state.vel);
      w.mesh.position.set(state.boat.position.x + Math.sin(state.heading) * dir * 1.85, 0.135,
        state.boat.position.z + Math.cos(state.heading) * dir * 1.85);
      w.heading = state.heading; w.age = 0; w.mesh.visible = true;
    }
  }
  for (const w of state.wake) {
    if (!w.mesh.visible) continue;
    w.age += dt;
    if (w.age >= 1.5) { w.mesh.visible = false; continue; }
    const size = 0.55 + 1.30 * w.age;
    w.mesh.scale.set(size, size * 0.55, 1);
    w.mesh.material.opacity = 0.28 * (1 - w.age / 1.5);
  }
}


function updateHud(msg) {
  scoreEl.textContent = `${state.delivered} / ${state.totalCrates}`;
  cargoEl.textContent = state.carrying ? 'Loaded' : 'Empty';
  if (msg) bannerEl.textContent = msg;
}

async function loadAssets() {
  const [islandGltf, boatGltf, crateGltf, buoyGltf, reefGltf] = await Promise.all([
    loader.loadAsync('../exports/island_harbor.glb'),
    loader.loadAsync('../exports/courier_boat.glb'),
    loader.loadAsync('../exports/prop_crate.glb'),
    loader.loadAsync('../exports/prop_buoy.glb'),
    loader.loadAsync('../exports/prop_reef.glb'),
  ]);

  const island = islandGltf.scene;
  scene.add(island);
  island.updateMatrixWorld(true);

  const markers = {};
  island.traverse((obj) => {
    if (obj.name && /^(SPAWN_BOAT|DOCK_DELIVERY|BEACON_LIGHT|BUOY_SPOT_|REEF_HAZARD_|CRATE_SPAWN_)/.test(obj.name)) {
      const p = new THREE.Vector3();
      obj.getWorldPosition(p);
      markers[obj.name] = p;
    }
  });

  if (markers.SPAWN_BOAT) state.spawn.copy(markers.SPAWN_BOAT);
  if (markers.DOCK_DELIVERY) state.dock.copy(markers.DOCK_DELIVERY);
  if (markers.BEACON_LIGHT) beaconLight.position.copy(markers.BEACON_LIGHT);

  let land = null;
  island.traverse(obj => { if (!land && obj.name.replace(/[^a-z0-9]/gi, '').toLowerCase() === 'islandtidalterraces') land = obj; });
  const pier = island.getObjectByName('Pier_Root');
  if (!land || !pier) throw new Error('Missing island or pier collision mesh');
  state.obstacles.push({ name: 'Island', kind: 'land', polygon: buildTerrainOutline(land) });
  const pierBox = new THREE.Box3().setFromObject(pier);
  state.obstacles.push({ name: 'Pier', kind: 'pier', polygon: rectangle(pierBox.min.x, pierBox.max.x, pierBox.min.z, pierBox.max.z) });

  state.boat = boatGltf.scene;
  // Conservative rotating hull envelope, including animated stern/lantern and roll.
  const boatBox = new THREE.Box3().setFromObject(state.boat);
  state.hullRadius = Math.hypot(Math.max(Math.abs(boatBox.min.x), Math.abs(boatBox.max.x)),
    Math.max(Math.abs(boatBox.min.z), Math.abs(boatBox.max.z))) + 0.24;
  state.boat.position.copy(state.spawn);
  state.boat.position.y = 0;
  scene.add(state.boat);

  if (boatGltf.animations && boatGltf.animations.length > 0) {
    state.mixer = new THREE.AnimationMixer(state.boat);
    boatGltf.animations.forEach((clip) => state.mixer.clipAction(clip).play());
  }

  const buoySpots = Object.keys(markers).filter((k) => k.startsWith('BUOY_SPOT_')).sort();
  buoySpots.forEach((k) => {
    const m = buoyGltf.scene.clone(true);
    m.position.copy(markers[k]);
    m.position.y = 0;
    scene.add(m);
    state.buoys.push(m);
  });

  const reefSpots = Object.keys(markers).filter((k) => k.startsWith('REEF_HAZARD_')).sort();
  reefSpots.forEach((k) => {
    const m = reefGltf.scene.clone(true);
    m.position.copy(markers[k]);
    m.position.y = 0;
    scene.add(m);
    state.reefs.push({ mesh: m, pos: m.position.clone() });
    const reefRoot = m.getObjectByName('Prop_ReefHazard');
    // Asset metadata describes the hazard/warning radius, not only the visible rock.
    const radius = Number(reefRoot?.userData.hazard_radius) || 2.17;
    state.obstacles.push({ name: k, kind: 'reef', center: { x: m.position.x, z: m.position.z }, radius });
  });

  const crateSpots = Object.keys(markers).filter((k) => k.startsWith('CRATE_SPAWN_')).sort();
  state.totalCrates = crateSpots.length || 3;
  crateSpots.forEach((k) => {
    const m = crateGltf.scene.clone(true);
    const home = markers[k].clone();
    home.y = 0.25;
    m.position.copy(home);
    scene.add(m);
    state.crates.push({ mesh: m, home, delivered: false });
  });

  if (state.reefs.length !== 3 || state.crates.length !== 3) throw new Error('Expected three reef and crate markers');
  if (sweptHit(state.spawn, state.spawn, state.hullRadius, state.obstacles)) throw new Error('Spawn intersects harbor collision geometry');

  // A miniature cargo crate sits beside the smokestack on the stern deck.
  state.cargoDisplay = crateGltf.scene.clone(true);
  state.cargoDisplay.scale.setScalar(0.38);
  state.cargoDisplay.position.set(0.40, 0.65, 1.20);
  state.cargoDisplay.visible = false;
  state.boat.add(state.cargoDisplay);
  createWake();

  // Delivery zone ring at pier
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(2.0, 2.45, 36),
    new THREE.MeshBasicMaterial({ color: 0xffd48a, side: THREE.DoubleSide, transparent: true, opacity: 0.75 })
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.set(state.dock.x, 0.08, state.dock.z);
  scene.add(ring);

  state.ready = true;
  btnReset.disabled = false;
  resetGame();
  updateHud('Harbor ready! Steer with WASD / arrows. Collect glowing cargo and deliver it to the pier.');
}

const clock = new THREE.Clock();
function tick() {
  requestAnimationFrame(tick);
  const dt = Math.min(clock.getDelta(), 0.05);
  const t = performance.now() * 0.001;

  if (state.mixer) state.mixer.update(dt);

  if (state.boat && !state.won) {
    const forward = (keys.has('KeyW') || keys.has('ArrowUp')) ? 1 : 0;
    const backward = (keys.has('KeyS') || keys.has('ArrowDown')) ? 1 : 0;
    const left = (keys.has('KeyA') || keys.has('ArrowLeft')) ? 1 : 0;
    const right = (keys.has('KeyD') || keys.has('ArrowRight')) ? 1 : 0;

    const motion = drive(state.vel, state.heading, forward - backward, left - right, dt);
    state.vel = motion.velocity;
    state.heading = motion.heading;
    if (Math.abs(state.vel) < 0.015) state.vel = 0;
    const from = state.boat.position;
    const proposed = { x: from.x - Math.sin(state.heading) * state.vel * dt,
      z: from.z - Math.cos(state.heading) * state.vel * dt };
    const result = moveBoat(from, proposed, state.hullRadius, state.obstacles);
    state.boat.position.x = result.position.x;
    state.boat.position.z = result.position.z;
    state.boat.position.y = Math.sin(t * 2.4) * 0.08;
    state.boat.rotation.y = state.heading;
    state.boat.rotation.z = (left - right) * 0.08;
    if (result.hit) {
      const speed = Math.abs(state.vel);
      state.vel = 0; // stop at contact; reversing/turning remains possible
      if (t - state.lastImpact > 0.55 && (speed > 0.22 || result.hit.name !== state.lastHit)) {
        audio.impact();
        state.lastImpact = t;
        state.lastHit = result.hit.name;
        updateHud(result.hit.kind === 'reef' ? 'Reef ahead! Reverse and steer clear.' :
          result.hit.kind === 'pier' ? 'Mind the pier! Approach the golden ring from open water.' :
          result.hit.kind === 'land' ? 'Shallow water! Reverse away from the shoreline.' : 'You reached the harbor boundary.');
      }
    } else state.lastHit = null;

    // Pickup crate
    if (!state.carrying) {
      for (const c of state.crates) {
        if (!c.delivered && state.boat.position.distanceTo(c.mesh.position) < 3.2) {
          state.carrying = c;
          c.mesh.visible = false;
          state.cargoDisplay.visible = true;
          audio.pickup();
          updateHud('Cargo loaded! Deliver it to the golden ring at the pier.');
          break;
        }
      }
    } else if (state.boat.position.distanceTo(state.dock) < 4.0) {
      state.carrying.delivered = true;
      state.carrying = null;
      state.cargoDisplay.visible = false;
      state.delivered += 1;
      audio.deliver();
      if (state.delivered >= state.totalCrates) {
        winGame(performance.now());
      } else {
        updateHud(`Delivered! ${state.totalCrates - state.delivered} crate(s) remaining.`);
      }
    }

  }
  if (state.ready) {
    updateWake(dt);
    // Ambient water motion continues after victory.
    state.buoys.forEach((b, i) => { b.position.y = Math.sin(t * 2.0 + i) * 0.1; b.rotation.z = Math.sin(t * 1.4 + i) * 0.07; });
    state.crates.forEach((c, i) => { if (c.mesh.visible) { c.mesh.position.y = 0.25 + Math.sin(t * 2.6 + i) * 0.12; c.mesh.rotation.y += dt * 0.7; } });

    if (state.followCam) {
      const behind = new THREE.Vector3(Math.sin(state.heading) * 10, 6.5, Math.cos(state.heading) * 10);
      const targetPos = state.boat.position.clone().add(behind);
      camera.position.lerp(targetPos, 1 - Math.pow(0.05, dt));
      camera.lookAt(state.boat.position.x, state.boat.position.y + 1.2, state.boat.position.z);
    }
  }

  audio.update(state.vel, state.ready && state.startTime !== null && !state.won && !document.hidden);
  if (!state.won && state.startTime !== null) {
    timerEl.textContent = formatTime(performance.now() - state.startTime);
  }

  if (!state.followCam) orbit.update();
  renderer.render(scene, camera);
}

loadAssets().catch((err) => {
  console.error(err);
  bannerEl.textContent = 'Waiting for exported .glb assets in ../exports/. Serve repo root with npm run dev.';
});
tick();

// Exports let automated browser checks inspect the same state the live game uses.
export { state, resetGame, audio };
