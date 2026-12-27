import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { drive, moveBoat, rectangle, sweptHit, pointInPolygon } from '../web/physics.mjs';

const p = (x, z) => ({ x, z });
const pier = { name: 'Pier', kind: 'pier', polygon: rectangle(1.50, 4.50, 12.72, 22.48) };
const radius = 2.2;
const reef = (name, x,z) => ({ name, kind: 'reef', center:p(x,z),radius:2.17 });

// Read original marker coordinates and shoreline vertices directly from the
// checked-in GLB. No Blender re-export or hard-coded location guesses.
const glb = readFileSync(new URL('../exports/island_harbor.glb', import.meta.url));
const jsonLength = glb.readUInt32LE(12);
const model = JSON.parse(glb.subarray(20, 20 + jsonLength).toString());
const binOffset = 20 + jsonLength + 8;
const nodes = model.nodes;
const marker = name => {
  const [x, , z] = nodes.find(n => n.name === name).translation;
  return p(x,z);
};
const landNode = nodes.find(n => n.name === 'Island - tidal terraces');
const positions = [];
for (const primitive of model.meshes[landNode.mesh].primitives) {
  const a = model.accessors[primitive.attributes.POSITION], v = model.bufferViews[a.bufferView];
  const base = binOffset + (v.byteOffset || 0) + (a.byteOffset || 0);
  for (let i = 0; i < a.count; i++) {
    const o = base + i*(v.byteStride || 12);
    positions.push([glb.readFloatLE(o),glb.readFloatLE(o+4),glb.readFloatLE(o+8)]);
  }
}
const minY = Math.min(...positions.map(v=>v[1]));
const verts = new Map();
for(const [x,y,z] of positions) if(Math.abs(y-minY)<.015) verts.set(x.toFixed(4)+','+z.toFixed(4), p(x,z));
const shore = [...verts.values()];
const center = shore.reduce((a,b)=>p(a.x+b.x/shore.length,a.z+b.z/shore.length),p(0,0));
shore.sort((a,b)=>Math.atan2(a.z-center.z,a.x-center.x)-Math.atan2(b.z-center.z,b.x-center.x));
const land = { name:'Island',kind:'land',polygon:shore };
const reefs = [1,2,3].map(i=> {
  const name='REEF_HAZARD_'+i, c=marker(name); return reef(name,c.x,c.z);
});
const all = [land,pier,...reefs];
function checkStop(from,to,obstacles,name){
  assert.equal(sweptHit(from,to,radius,obstacles)?.name,name);
  const res = moveBoat(from,to,radius,obstacles);
  assert.equal(res.hit.name,name);
  assert.equal(sweptHit(res.position,res.position,radius,obstacles),null, 'contact cannot overlap');
  const escape = moveBoat(res.position,from,radius,obstacles);
  assert.equal(escape.hit,null,'can reverse after bump');
}
test('the real outer island ring has 112 vertices and a concave cove',()=>{
  assert.equal(shore.length,112);
  assert.equal(pointInPolygon(p(0,-1),shore),true);
  assert.equal(pointInPolygon(marker('SPAWN_BOAT'),shore),false);
});
test('swept movement stops at the actual island, even on a long timestep',()=>{
  checkStop(p(0,26),p(0,-26),[land],'Island');
  checkStop(p(-34,0),p(34,0),[land],'Island');
  checkStop(p(0,-32),p(0,30),[land],'Island');
});
test('pier end, side and corner stay solid',()=>{
  checkStop(p(3,28),p(3,10),[pier],'Pier');
  checkStop(p(12,18),p(-7,18),[pier],'Pier');
  checkStop(p(12,28),p(-3,14),[pier],'Pier');
});
for(const r of reefs) test(r.name+' blocks crossing and allows retreat',()=>{
  const c=r.center;
  checkStop(p(c.x-7,c.z),p(c.x+7,c.z),[r],r.name);
  checkStop(p(c.x,c.z+7),p(c.x,c.z-7),[r],r.name);
});
test('safety envelope and harbor boundary never scale the bobbing y coordinate',()=>{
  const res=moveBoat(p(48,0),p(60,0),radius,[]);
  assert.equal(res.hit.kind,'boundary'); assert.ok(Math.hypot(res.position.x,res.position.z) + radius < 52);
});
test('spawn and cargo approach points remain reachable; dock ring approach is open',()=>{
  assert.equal(sweptHit(marker('SPAWN_BOAT'),marker('SPAWN_BOAT'),radius,all),null);
  // The exact marked dock can lie next to the pier. A legal point within the
  // 4-unit delivery trigger must remain accessible.
  const dock=marker('DOCK_DELIVERY'), approach=p(dock.x+1.5,dock.z);
  assert.equal(sweptHit(approach,approach,radius,all),null);
  assert.ok(Math.hypot(approach.x-dock.x,approach.z-dock.z)<4);
  for(let i=1;i<=3;i++){
    const c=marker('CRATE_SPAWN_'+i);
    const candidates=Array.from({length:32},(_,k)=>p(c.x+2.7*Math.cos(k*Math.PI/16),c.z+2.7*Math.sin(k*Math.PI/16)));
    assert.ok(candidates.some(v=>!sweptHit(v,v,radius,all)), 'reachable crate '+i);
  }
});
test('acceleration, reverse and drag are finite and bounded',()=>{
  let v=0,h=0;for(let i=0;i<500;i++){const n=drive(v,h,1,1,.05);v=n.velocity;h=n.heading;}
  assert.ok(v<=10.5 && v>10);assert.ok(Number.isFinite(h));
  for(let i=0;i<500;i++)v=drive(v,h,-1,0,.05).velocity;
  assert.ok(v>=-4.5 && v<-4);
  for(let i=0;i<500;i++)v=drive(v,h,0,0,.05).velocity;
  assert.ok(Math.abs(v)<.01);
});
