// Local public-asset acceptance harness. No CareLoop auth, clinical API, microphone, or AI calls.
import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const compile = (path) => ts.transpileModule(readFileSync(new URL(`../${path}`, import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
}).outputText;
const controller = compile('src/services/sketchfab-orb-controller.ts');
const loader = compile('src/services/sketchfab-viewer.web.ts').replace('./sketchfab-orb-controller', '/controller.js');
const html = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CareLoop Sketchfab visual acceptance</title>
<style>body{margin:0;background:#fff;color:#08162D;font:16px system-ui;text-align:center}main{max-width:720px;margin:auto;padding:24px}iframe{width:100%;height:400px;border:0;display:block;background:#fff;pointer-events:none}button{padding:12px;margin:4px;border:1px solid #08162D;background:#08162D;color:white;cursor:pointer}a{color:#66758B}pre{white-space:pre-wrap;text-align:left;font-size:13px;line-height:1.6}#controls{margin:16px 0}</style>
<main><h1>CareLoop — hosted orb acceptance</h1><p>Synthetic visual states only. No microphone or CareLoop data.</p>
<div id="mount"></div><div id="controls"><button id="start">Load viewer</button><button data-state="idle">Idle</button><button data-state="listening">Listening</button><button data-state="processing">Thinking</button><button data-state="speaking">Speaking</button><button data-state="error">Error</button><button id="motion">Reduce motion</button><button id="sample">Read animation time</button><button id="stop">End / unload</button></div>
<pre id="status">Not loaded</pre><a href="https://sketchfab.com/3d-models/wavy-lines-effect-d4f0692c13d748c78426be370c734df8" target="_blank" rel="noopener noreferrer">Wavy lines effect — tamminen — Sketchfab</a></main>
<script type="module">
import {SketchfabOrbController,SKETCHFAB_ORB_MODEL_ID,ORB_ANIMATION_SPEEDS} from '/controller.js';
import {loadSketchfabViewer,SKETCHFAB_ORB_OPTIONS} from '/loader.js';
let controller,api,frame,timer,generation=0,starts=0,state='idle',reduced=false;
const status=document.querySelector('#status');
const append=(value)=>{status.textContent+='\\n'+JSON.stringify(value);fetch('/diagnostics',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)}).catch(()=>{})};
const sleep=(ms)=>new Promise(resolve=>setTimeout(resolve,ms));
const time=()=>new Promise((resolve,reject)=>api.getCurrentTime((error,value)=>error?reject(new Error('animation_time_failed')):resolve(value)));
async function verifyStates(){
 try {
  const transition=async(next,delay)=>{controller.update(next);await sleep(150);const before=await time();await sleep(delay);const after=await time();return {state:next,before,after}};
  const idle=await transition('idle',500);
  const listening=await transition('listening',500);
  const thinking=await transition('processing',500);
  const speaking=await transition('speaking',500);
  const pause=async(reduced,visible)=>{controller.update('idle',reduced,visible);await sleep(150);const before=await time();await sleep(300);return {before,after:await time()}};
  const reduced=await pause(true,true),hidden=await pause(false,false);
  controller.update('idle');await sleep(7200);const loopTime=await time();
  const advances=(sample)=>sample.after>sample.before;
  const paused=(sample)=>Math.abs(sample.after-sample.before)<0.02;
  const passed=advances(idle)&&paused(listening)&&advances(thinking)&&advances(speaking)&&paused(reduced)&&paused(hidden)&&loopTime>=0&&loopTime<4.125&&starts===1&&getComputedStyle(frame).pointerEvents==='none';
  append({liveStates:passed?'PASS':'FAIL',idle,listening,thinking,speaking,reduced,hidden,loopTime,initializations:starts});
  document.body.dataset.scenario=passed?'passed':'failed';
 } catch {append({liveStates:'FAIL',reason:'api_or_animation_error'});document.body.dataset.scenario='failed'}
}
function stop(){generation++;clearTimeout(timer);controller?.dispose();controller=null;api=null;if(frame){frame.src='about:blank';frame.remove();frame=null}append({unloaded:true})}
document.querySelector('#start').onclick=async()=>{
stop(); const current=generation; state='idle';reduced=false;status.textContent='Loading official public model...';
frame=document.createElement('iframe');frame.title='Wavy lines effect — tamminen';frame.referrerPolicy='no-referrer';frame.tabIndex=-1;frame.allow="fullscreen; microphone 'none'; camera 'none'; autoplay 'none'";frame.sandbox='allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation';document.querySelector('#mount').appendChild(frame);
timer=setTimeout(()=>{if(current===generation){stop();append({failure:'load_timeout'})}},35000);
try{const Sketchfab=await loadSketchfabViewer();if(current!==generation)return;const client=new Sketchfab('1.12.1',frame);starts++;client.init(SKETCHFAB_ORB_MODEL_ID,{...SKETCHFAB_ORB_OPTIONS,success:(value)=>{if(current!==generation){value.stop();return}api=value;controller=new SketchfabOrbController(api,(notice)=>{clearTimeout(timer);document.body.dataset.viewerStatus=notice.status;append({...notice,initializations:starts});if(notice.status==='ready'){api.getMaterialList((error,materials)=>{if(current!==generation)return;append({materialError:Boolean(error),materials:materials?.map(m=>({name:m.name,opacity:{type:m.channels?.Opacity?.type,factor:m.channels?.Opacity?.factor,enable:m.channels?.Opacity?.enable},emission:m.channels?.EmitColor?.factor}))})});api.getCurrentTime((error,time)=>append({firstTime:time,error:Boolean(error)}));setTimeout(()=>{if(current===generation)api.getCurrentTime((error,time)=>append({laterTime:time,error:Boolean(error)}))},1500);if(new URLSearchParams(location.search).has('verify-states'))setTimeout(verifyStates,200)}});controller.start()},error:()=>{stop();document.body.dataset.viewerStatus='failed';append({failure:'viewer_init'})}})}catch{stop();document.body.dataset.viewerStatus='failed';append({failure:'sdk_load'})}
};
for(const button of document.querySelectorAll('[data-state]'))button.onclick=()=>{state=button.dataset.state;controller?.update(state,reduced);append({state,speed:ORB_ANIMATION_SPEEDS[state],initializations:starts})};
document.querySelector('#motion').onclick=()=>{reduced=!reduced;controller?.update(state,reduced);append({reducedMotion:reduced})};
document.querySelector('#sample').onclick=()=>api?.getCurrentTime((error,time)=>append({time,error:Boolean(error)}));
document.querySelector('#stop').onclick=stop;
document.addEventListener('visibilitychange',()=>controller?.update(state,reduced,!document.hidden));
window.addEventListener('pagehide',stop);
if(new URLSearchParams(location.search).has('autoload'))document.querySelector('#start').click();
</script></html>`;

const diagnostics = [];
createServer((req, res) => {
  const pathname = new URL(req.url, 'http://127.0.0.1:8891').pathname;
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('Referrer-Policy', 'no-referrer');
  if (pathname === '/diagnostics' && req.method === 'POST') {
    let body = '';
    req.on('data', (chunk) => { body += chunk; if (body.length > 4096) req.destroy(); });
    req.on('end', () => {
      try { diagnostics.push(JSON.parse(body)); if (diagnostics.length > 100) diagnostics.shift(); res.writeHead(204); res.end(); }
      catch { res.writeHead(400); res.end(); }
    });
    return;
  }
  if (pathname === '/diagnostics') { res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify(diagnostics)); return; }
  if (pathname === '/controller.js' || pathname === '/loader.js') {
    res.setHeader('Content-Type', 'text/javascript; charset=utf-8');
    res.end(pathname === '/controller.js' ? controller : loader);
  } else if (pathname === '/') {
    res.setHeader('Content-Type', 'text/html; charset=utf-8'); res.end(html);
  } else { res.writeHead(404); res.end(); }
}).listen(8891, '127.0.0.1', () => console.log('Public orb preview: http://127.0.0.1:8891 (no AI providers)'));
