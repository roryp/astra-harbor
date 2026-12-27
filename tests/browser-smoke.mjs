/**
 * Run npm run dev, then npm run test:browser.
 * Use BROWSER_CHANNEL=msedge (or chrome) with an installed desktop browser.
 * Default uses Playwright Chromium. All game state is obtained from the live
 * ES module, not a mocked renderer. Teleport only between scenario setups;
 * each contact is exercised through the real keyboard-driven update loop.
 */
import { chromium } from 'playwright';
import assert from 'node:assert/strict';
const browser = await chromium.launch({
  headless: true,
  ...(process.env.BROWSER_CHANNEL ? { channel: process.env.BROWSER_CHANNEL } : {}),
  args: ['--enable-unsafe-swiftshader', '--use-gl=angle', '--use-angle=swiftshader'],
});
const context = await browser.newContext({ viewport: { width: 1366, height: 900 } });
const page = await context.newPage();
const errors = [];
page.on('pageerror', error => errors.push(error.message));
page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
page.on('requestfailed', request => errors.push(request.url() + ': ' + request.failure()?.errorText));
page.on('response', response => { if(response.status()>=400)errors.push(response.status()+' '+response.url()); });
async function poll(predicate, timeout, label) { const until=Date.now()+timeout; while(Date.now()<until){if(await predicate())return; await page.waitForTimeout(100);} throw Error('Timeout: '+label); }
const base = process.env.HARBOR_URL || 'http://localhost:5173/web/';
const read = () => page.evaluate(async () => {
  const {state} = await import('/web/main.js');
  return { ready:state.ready, hullRadius:state.hullRadius, x:state.boat?.position.x, z:state.boat?.position.z,
    obstacles:state.obstacles, vel:state.vel, delivered:state.delivered, carrying:!!state.carrying,
    cargoVisible:state.cargoDisplay?.visible, won:state.won, bestTime:state.bestTime, finalTime:state.finalTime,
    wakeVisible:state.wake.some(w=>w.mesh.visible), lastHit:state.lastHit };
});
const setPosition = (x,z,heading) => page.evaluate(async ({x,z,heading})=>{
  const {state}=await import('/web/main.js');
  state.boat.position.set(x,0,z);state.heading=heading;state.vel=0;state.lastHit=null;state.lastImpact=-Infinity;
}, {x,z,heading});
try {
  await page.goto(base, {waitUntil:'domcontentloaded'});
  await page.waitForFunction(() => !document.getElementById('btn-reset').disabled, null, {timeout:90000});
  await page.locator('#game').focus();
  let s = await read(); assert.equal(s.obstacles.length,5);
  assert.ok(s.hullRadius>1.9 && s.hullRadius<2.8);
  console.log('Loaded actual GLBs, five collision shapes, radius',s.hullRadius.toFixed(2));
  // Commit to the island from open water with a held physical key.
  const cases=await page.evaluate(async()=>{
    const {state}=await import('/web/main.js'), {sweptHit}=await import('/web/physics.mjs');
    const targets=[{name:'Island',center:{x:-8,z:0},distance:27},{name:'Pier',center:{x:3,z:18},distance:12},
      ...state.obstacles.filter(o=>o.kind==='reef').map(o=>({...o,distance:7}))];
    return targets.map(o=>{
      for(let k=0;k<32;k++){
        const h=k*Math.PI/16, from={x:o.center.x+Math.sin(h)*o.distance,z:o.center.z+Math.cos(h)*o.distance};
        if (!sweptHit(from,from,state.hullRadius,state.obstacles) &&
            sweptHit(from,o.center,state.hullRadius,state.obstacles)?.name===o.name)
          return {name:o.name,...from,h};
      }
      throw Error('No safe approach for '+o.name);
    });
  });
  for(const c of cases){
    await setPosition(c.x,c.z,c.h);
    await page.keyboard.down('w');
    await poll(() => read().then(v => v.lastHit === c.name), 25000, c.name);
    await page.keyboard.up('w');
    const stopped=await read();
    const safe=await page.evaluate(async()=>{const {state}=await import('/web/main.js');const {sweptHit}=await import('/web/physics.mjs');return !sweptHit(state.boat.position,state.boat.position,state.hullRadius,state.obstacles);});
    assert.ok(safe,c.name+' overlapped');
    await page.keyboard.down('s');await page.waitForTimeout(1800);await page.keyboard.up('s');
    s=await read();assert.ok((s.x-stopped.x)*Math.sin(c.h)+(s.z-stopped.z)*Math.cos(c.h)>0.25,c.name+' could not reverse');
    console.log('Keyboard contact + retreat:',c.name);
  }
  await page.locator('#btn-reset').click();
  // Mute toggle persistence and gesture-triggered audio initialization.
  const mute=page.locator('#btn-mute');
  await mute.click();assert.equal(await mute.getAttribute('aria-pressed'),'true');
  assert.equal(await page.evaluate(() => localStorage.getItem('astra-harbor.muted.v1')), 'true');
  await poll(()=>page.evaluate(async()=>{const {audio}=await import('/web/main.js');return audio.context?.state==='running' && audio.master.gain.value<0.01;}),5000,'muted Web Audio graph');
  await mute.click();assert.equal(await mute.getAttribute('aria-pressed'),'false');
  await poll(()=>page.evaluate(async()=>{const {audio}=await import('/web/main.js');return audio.master.gain.value>0.4;}),5000,'unmuted Web Audio graph');
  // Position on open water near spawn, accelerate and verify actual wake mesh.
  await page.locator('#game').focus();
  await page.keyboard.down('s');await page.waitForTimeout(1600);await page.keyboard.up('s');
  assert.ok((await read()).wakeVisible,'wake not visible');
  // Script scenario setup positions; pickup/delivery/win are the actual game loop.
  for(let i=0;i<3;i++){
    const home=await page.evaluate(async i=>{
      const {state}=await import('/web/main.js'), {sweptHit}=await import('/web/physics.mjs');
      const h=state.crates[i].home;
      for(const r of [0,1.5,2.7]) for(let j=0;j<32;j++){
        const p={x:h.x+r*Math.sin(j*Math.PI/16),z:h.z+r*Math.cos(j*Math.PI/16)};
        if(!sweptHit(p,p,state.hullRadius,state.obstacles))return p;
      }
      throw Error('No free pickup approach');
    },i);
    await setPosition(home.x,home.z,0);
    await poll(() => read().then(v => v.carrying), 10000, 'pickup');
    assert.ok((await read()).cargoVisible);
    const dock=await page.evaluate(async()=>{const {state}=await import('/web/main.js');return {x:state.dock.x+1.5,z:state.dock.z};});
    await setPosition(dock.x,dock.z,0);
    await poll(() => read().then(v => v.delivered===i+1), 10000, 'delivery');
    assert.equal((await read()).cargoVisible,false);
    console.log('Crate',i+1,'picked up and delivered');
  }
  await page.locator('#win-panel').waitFor({state:'visible'});
  s=await read();assert.ok(s.won && s.finalTime>0 && s.bestTime===s.finalTime);
  const stored=await page.evaluate(()=>localStorage.getItem('astra-harbor.best-time-ms.v1'));
  assert.equal(Number(stored),s.finalTime);
  assert.match(await page.locator('#win-time').innerText(),/^\d+:[0-5]\d\.\d{2}$/);
  await page.screenshot({path:'harbor-win-test.png'});
  await page.locator('#btn-again').click();
  assert.equal(await page.locator('#win-panel').isVisible(),false);
  s=await read();assert.equal(s.delivered,0);assert.equal(s.won,false);
  await page.reload();await page.waitForFunction(() => !document.getElementById('btn-reset').disabled, null, {timeout:90000});
  assert.equal((await read()).bestTime,Number(stored));
  assert.deepEqual(errors,[],'Browser console/request errors');
  console.log('PASS: pickup/delivery, wake, mute, best time, Sail Again, reload; zero console or request errors.');
} catch(error){ console.error('BROWSER ERRORS', errors); try{ console.error('BANNER', await page.locator('#banner').innerText()); }catch{}; throw error; } finally { await browser.close(); }
