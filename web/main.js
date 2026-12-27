import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const canvas = document.getElementById('game');
const scoreEl = document.getElementById('score');
const cargoEl = document.getElementById('cargo');
const timerEl = document.getElementById('timer');
const bannerEl = document.getElementById('banner');
const btnCam = document.getElementById('btn-cam');
const btnReset = document.getElementById('btn-reset');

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
  startTime: performance.now(),
  won: false,
};

const keys = new Set();
window.addEventListener('keydown', (e) => keys.add(e.code));
window.addEventListener('keyup', (e) => keys.delete(e.code));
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
  state.startTime = performance.now();
  state.crates.forEach((c) => {
    c.mesh.visible = true;
    c.mesh.position.copy(c.home);
    c.delivered = false;
  });
  updateHud('Steer with WASD / Arrow keys. Collect glowing crates and deliver to the pier!');
}
btnReset.addEventListener('click', resetGame);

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

  state.boat = boatGltf.scene;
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

  // Delivery zone ring at pier
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(2.0, 2.45, 36),
    new THREE.MeshBasicMaterial({ color: 0xffd48a, side: THREE.DoubleSide, transparent: true, opacity: 0.75 })
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.set(state.dock.x, 0.08, state.dock.z);
  scene.add(ring);

  updateHud('Harbor loaded! Collect glowing cargo crates and deliver them to the golden pier ring.');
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

    state.vel += (forward - backward) * 14 * dt;
    state.vel *= Math.pow(0.2, dt);
    state.vel = THREE.MathUtils.clamp(state.vel, -5, 11);

    const turnRate = 1.9 * (0.4 + Math.min(1, Math.abs(state.vel) / 4));
    state.heading += (left - right) * turnRate * dt;

    state.boat.position.x -= Math.sin(state.heading) * state.vel * dt;
    state.boat.position.z -= Math.cos(state.heading) * state.vel * dt;
    state.boat.position.y = Math.sin(t * 2.4) * 0.08;
    state.boat.rotation.y = state.heading;
    state.boat.rotation.z = (left - right) * 0.08;

    // Keep within harbor bounds
    const dist = Math.hypot(state.boat.position.x, state.boat.position.z);
    if (dist > 52) {
      state.boat.position.multiplyScalar(52 / dist);
      state.vel *= 0.4;
    }

    // Reef bump
    for (const r of state.reefs) {
      const dx = state.boat.position.x - r.pos.x;
      const dz = state.boat.position.z - r.pos.z;
      const d = Math.hypot(dx, dz);
      if (d < 3.0 && d > 0.001) {
        state.boat.position.x = r.pos.x + (dx / d) * 3.05;
        state.boat.position.z = r.pos.z + (dz / d) * 3.05;
        state.vel *= -0.4;
        updateHud('Watch the reef hazards!');
      }
    }

    // Pickup crate
    if (!state.carrying) {
      for (const c of state.crates) {
        if (!c.delivered && state.boat.position.distanceTo(c.mesh.position) < 3.2) {
          state.carrying = c;
          c.mesh.visible = false;
          updateHud('Cargo loaded! Deliver it to the golden ring at the pier.');
          break;
        }
      }
    } else if (state.boat.position.distanceTo(state.dock) < 4.0) {
      state.carrying.delivered = true;
      state.carrying = null;
      state.delivered += 1;
      if (state.delivered >= state.totalCrates) {
        state.won = true;
        updateHud('All cargo delivered! Press Reset to sail again.');
      } else {
        updateHud(`Delivered! ${state.totalCrates - state.delivered} crate(s) remaining.`);
      }
    }

    // Bobbing buoys & crates
    state.buoys.forEach((b, i) => { b.position.y = Math.sin(t * 2.0 + i) * 0.1; b.rotation.z = Math.sin(t * 1.4 + i) * 0.07; });
    state.crates.forEach((c, i) => { if (c.mesh.visible) { c.mesh.position.y = 0.25 + Math.sin(t * 2.6 + i) * 0.12; c.mesh.rotation.y += dt * 0.7; } });

    if (state.followCam) {
      const behind = new THREE.Vector3(Math.sin(state.heading) * 10, 6.5, Math.cos(state.heading) * 10);
      const targetPos = state.boat.position.clone().add(behind);
      camera.position.lerp(targetPos, 1 - Math.pow(0.05, dt));
      camera.lookAt(state.boat.position.x, state.boat.position.y + 1.2, state.boat.position.z);
    }
  }

  if (!state.won) {
    const secs = Math.floor((performance.now() - state.startTime) / 1000);
    timerEl.textContent = `${String(Math.floor(secs / 60)).padStart(2, '0')}:${String(secs % 60).padStart(2, '0')}`;
  }

  if (!state.followCam) orbit.update();
  renderer.render(scene, camera);
}

loadAssets().catch((err) => {
  console.error(err);
  bannerEl.textContent = 'Waiting for exported .glb assets in ../exports/. Serve repo root with npm run dev.';
});
tick();
