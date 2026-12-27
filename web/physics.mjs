// X/Z plane. Separate simulation from scene graph so collisions are testable.
export const HARBOR_RADIUS = 52;
const EPS = 1e-8;

const dist2 = (a, b) => (a.x - b.x) ** 2 + (a.z - b.z) ** 2;
const cross = (a, b, c) => (b.x - a.x) * (c.z - a.z) - (b.z - a.z) * (c.x - a.x);
const lerp = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, z: a.z + (b.z - a.z) * t });

export function pointSegmentDistanceSquared(p, a, b) {
  const dx = b.x - a.x, dz = b.z - a.z;
  const length2 = dx * dx + dz * dz;
  const t = length2 ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.z - a.z) * dz) / length2)) : 0;
  return dist2(p, lerp(a, b, t));
}

function segmentsIntersect(a, b, c, d) {
  const abC = cross(a, b, c), abD = cross(a, b, d);
  const cdA = cross(c, d, a), cdB = cross(c, d, b);
  if ((abC > EPS && abD < -EPS || abC < -EPS && abD > EPS) &&
      (cdA > EPS && cdB < -EPS || cdA < -EPS && cdB > EPS)) return true;
  return (Math.abs(abC) <= EPS && pointSegmentDistanceSquared(c, a, b) <= EPS) ||
    (Math.abs(abD) <= EPS && pointSegmentDistanceSquared(d, a, b) <= EPS) ||
    (Math.abs(cdA) <= EPS && pointSegmentDistanceSquared(a, c, d) <= EPS) ||
    (Math.abs(cdB) <= EPS && pointSegmentDistanceSquared(b, c, d) <= EPS);
}

function segmentDistanceSquared(a, b, c, d) {
  if (segmentsIntersect(a, b, c, d)) return 0;
  return Math.min(pointSegmentDistanceSquared(a, c, d), pointSegmentDistanceSquared(b, c, d),
    pointSegmentDistanceSquared(c, a, b), pointSegmentDistanceSquared(d, a, b));
}

export function pointInPolygon(p, polygon) {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const a = polygon[i], b = polygon[j];
    if ((a.z > p.z) !== (b.z > p.z) && p.x < (b.x - a.x) * (p.z - a.z) / (b.z - a.z) + a.x) inside = !inside;
  }
  return inside;
}

export function rectangle(minX, maxX, minZ, maxZ) {
  return [{ x: minX, z: minZ }, { x: maxX, z: minZ },
    { x: maxX, z: maxZ }, { x: minX, z: maxZ }];
}

// The complete swept centre segment is checked against the inflated obstacle.
// This catches thin corners and high-speed tunnelling even if the endpoint is clear.
export function sweptHit(from, to, radius, obstacles, bound = HARBOR_RADIUS) {
  if (Math.hypot(to.x, to.z) + radius > bound) return { name: 'Harbor boundary', kind: 'boundary' };
  for (const o of obstacles) {
    if (o.kind === 'reef') {
      if (pointSegmentDistanceSquared(o.center, from, to) <= (radius + o.radius) ** 2) return o;
    } else {
      if (pointInPolygon(from, o.polygon) || pointInPolygon(to, o.polygon)) return o;
      for (let i = 0; i < o.polygon.length; i++) {
        if (segmentDistanceSquared(from, to, o.polygon[i], o.polygon[(i + 1) % o.polygon.length]) <= radius ** 2) return o;
      }
    }
  }
  return null;
}

export function moveBoat(from, to, radius, obstacles, bound = HARBOR_RADIUS) {
  const hit = sweptHit(from, to, radius, obstacles, bound);
  if (!hit) return { position: to, hit: null };
  // Find the first free contact point without ever stepping into the obstacle.
  // A tiny retreat leaves enough room to reverse and turn without sticking.
  let lo = 0, hi = 1;
  for (let i = 0; i < 18; i++) {
    const mid = (lo + hi) / 2;
    if (sweptHit(from, lerp(from, to, mid), radius, obstacles, bound)) hi = mid;
    else lo = mid;
  }
  const length = Math.sqrt(dist2(from, to));
  const fraction = Math.max(0, lo - 0.03 / Math.max(length, 0.03));
  return { position: lerp(from, to, fraction), hit };
}

export function drive(velocity, heading, throttle, steer, dt) {
  // Smooth acceleration, water drag, and stronger steering at cruising speed.
  const target = throttle > 0 ? 10.5 : throttle < 0 ? -4.5 : 0;
  const rate = throttle ? 2.7 : 1.8;
  const nextVel = velocity + (target - velocity) * (1 - Math.exp(-rate * dt));
  const turnRate = 1.55 * (0.42 + Math.min(1, Math.abs(nextVel) / 5) * 0.58);
  const nextHeading = heading + steer * turnRate * dt;
  return { velocity: nextVel, heading: nextHeading };
}
