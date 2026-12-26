// Run from the Aiza repository root, under testlock, as an ordinary user with a temporary HOME.
// Usage: node ext/digest/tests/digest-actions.mjs [empty nonempty race has busy paged]
// Uses real Chromium, client/server scripts and disposable digest items. Local fixture proxies
// substitute the private held-gate decision and the AI session API / parent bridge.
// race delays an empty /rows behind new decisions and an archive /row behind an undo.
// has/busy simulate the auto-starter winning the claim. No actual mail or credentials.
import fs from 'node:fs';
import http from 'node:http';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {setTimeout as sleep} from 'node:timers/promises';

const {makeBox,startServer,PRIVATE}=await import(process.cwd()+'/email-digest/test/helpers.mjs');
const sid='abcdef123456';
const item=(id,add={})=>({id:'mail:'+id,source:'mail',title:'synthetic '+id,status:'未決',time:'2026-12-01T08:00',from:'fixture',summary:'',action:'',...add});
const fixture=()=>({items:[item('d1'),item('d2',{wait:{at:'2099-12-20',task:'test'}}),item('d3',{held:true}),item('d4',{session:{id:'aaaaaaaaaaaa'}})],runs:[]});
async function run(framed,variant){
 const items=fixture();
 if(variant==='paged')for(let i=5;i<=35;i++)items.items.push(item('d'+i,{status:'既決',time:'2026-12-02T08:00'}));
 if(variant==='nonempty')items.items.push(item('d5',{status:'既決'}));
 const box=makeBox({publicOnly:true,drop:PRIVATE,conf:{aizaOrigin:'https://aiza.example.org'},items});
 const srv=await startServer(box), calls=[];
 let go=false, pageDelay=true, afterArchive=false, lateRow=false;
 function result(op,body){
  calls.push(op);
  if(op==='start') {go=true; return {id:sid};}
  if(op==='sessions')return {sessions:go?[{id:sid,alive:true}]:[]};
  return {};
 }
 const proxy=http.createServer(async(req,res)=>{
  const url=req.url;
  const data=[];
  for await(const c of req)data.push(c);
  const body=JSON.parse(Buffer.concat(data).toString()||'{}');
  const reply=x=>{res.setHeader('content-type','application/json');res.end(JSON.stringify(x));};
  try{
   if(url==='/frame'){
    res.setHeader('content-type','text/html; charset=utf-8');
    return res.end('<script>onmessage=async e=>{if(e.source!==frames[0])return;const d=e.data;const result=await fetch("/op/"+d.op,{method:"POST",body:JSON.stringify(d.args)}).then(r=>r.json());e.source.postMessage({aizaInbox:1,id:d.id,result},location.origin)}</script><iframe src="/email/"></iframe>');
   }
   if(url.startsWith('/op/'))return reply(result(url.slice(4),body));
   if(url.startsWith('/agents/api/'))return reply(result(url.endsWith('/sessions')?(req.method==='POST'?'start':'sessions'):url.split('/').at(-1),body));
   if(url.startsWith('/agents/'))return reply(result('open'));
   if(url==='/favicon.ico'){res.writeHead(204);return res.end()}
   if(!url.startsWith('/email/')){res.writeHead(404);return res.end()}
   calls.push(url.split('?')[0].slice(7));
   if(url==='/email/held'&&body.act==='release'){
    const contents=box.items(), it=contents.items.find(x=>x.id===body.id);
    delete it.held;
    fs.writeFileSync(box.code+'/items.json',JSON.stringify(contents));
    return reply({});
   }
   if(url==='/email/claim'&&body.id==='mail:d3'&&['busy','has'].includes(variant)){
    const save=async()=>{go=true;await srv.post('/email/session',{id:body.id,session:{id:sid}})};
    if(variant==='busy'){
      setTimeout(save,500);
      res.statusCode=409;
      return reply({busy:true});
    }
    await save();
   }
   const x=req.method==='GET'?await srv.get(url):await srv.post(url,body);
   if (variant==='race'&&url.startsWith('/email/rows?') && pageDelay) {pageDelay=false; await sleep(900)}
   if (url==='/email/session-deleted') afterArchive=true;
   if(variant==='race'&&afterArchive && !lateRow && url.startsWith('/email/row?') && decodeURIComponent(url).includes('mail:d4')){
     lateRow=true;await sleep(900);
   }
   res.writeHead(x.status,{'content-type':url==='/email/'?'text/html; charset=utf-8':'text/plain; charset=utf-8'});
   res.end(x.text.replaceAll('https://aiza.example.org',origin));
  }catch(e){console.log('proxy',e.name);res.writeHead(500);res.end()}
 });
 proxy.listen(0,'127.0.0.1');await once(proxy,'listening');
 const origin='http://127.0.0.1:'+proxy.address().port;
 const chrome=spawn('/usr/bin/google-chrome',['--headless=new','--no-sandbox','--disable-background-networking','--disable-gpu','--disable-sync','--disable-extensions','--no-first-run','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--remote-debugging-port=0','--user-data-dir='+box.root+'/chrome','about:blank'],{stdio:'ignore'});
 let ws;
 try{
  const portFile=box.root+'/chrome/DevToolsActivePort';
  for(let n=0;n<200&&!fs.existsSync(portFile);n++)await sleep(50);
  const port=fs.readFileSync(portFile,'utf8').split('\n')[0];
  const pages=await fetch('http://127.0.0.1:'+port+'/json/list').then(r=>r.json());
  ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
  await new Promise(ok=>ws.addEventListener('open',ok));
  let ticket=0;
  const table=new Map();
  ws.onmessage=e=>{const x=JSON.parse(e.data);if(x.id)table.get(x.id)(x.result);if(x.method==='Runtime.exceptionThrown')console.log('exception',x.params.exceptionDetails.exception?.description?.slice(0,180))};
  const cmd=(method,params={})=>new Promise(ok=>{table.set(++ticket,ok);ws.send(JSON.stringify({id:ticket,method,params}))});
  await cmd('Runtime.enable');
  await cmd('Page.navigate',{url:origin+(framed?'/frame':'/email/')});
  const expr=async code=>{
   const r=await cmd('Runtime.evaluate',{returnByValue:true,awaitPromise:true,expression:'(()=>{const d='+(framed?'frames[0]?.document':'document')+';if(!d)return;const q=s=>d.querySelector(s);const row=n=>q(\'.it[data-id="mail:d\'+n+\'"]\');const act=(n,name,key)=>[...row(n).querySelectorAll("[data-on]")].find(e=>{const parts=JSON.parse(e.dataset.on);return parts[0]===name&&(!key||parts[2]===key)});return ('+code+')})()'});
   if(r.exceptionDetails)throw Error(r.exceptionDetails.exception.description);
   return r.result.value;
  };
  async function wait(code,tries=80){for(let i=0;i<tries;i++){if(await expr(code))return true;await sleep(25)}return false}
  if(!await wait('row(1)'))throw Error('unloaded');
  const summary={framed,variant};
  await expr("q('#g-既決').open=true");
  if(variant==='race'){for(let n=0;n<100&&pageDelay;n++)await sleep(20)}else summary.initialDone=await wait(['nonempty','paged'].includes(variant)?"row(5)?.closest('#donebox')":"q('#donebox .none')");
  await expr("act(1,'st','既決').click()");
  await expr("act(2,'unwait').click()");
  if(await wait("q('.pop-ok')"))await expr("q('.pop-ok').click()");
  summary.unwait=await wait("row(2)?.closest('details')?.dataset.s==='未決'");
  if(variant==='race')await sleep(1050);
  summary.intoDone=await wait("row(1)?.closest('#donebox')");
  if(variant==='race')summary.uniqueDone=await expr("d.querySelectorAll('#donebox .it').length===1&&q('#g-既決 .n').textContent==='1'");
  if(variant==='paged'){
   await expr("d.defaultView.scrollTo(0,d.documentElement.scrollHeight)");
   summary.contiguous=await wait("row(35)&&d.querySelectorAll('#donebox .it').length===32&&row(35).nextElementSibling!==null");
  }
  if(summary.intoDone){
   await expr("act(1,'st','未決').click()");
   summary.outOfDone=await wait("row(1)?.closest('details')?.dataset.s==='未決'");
  }
  await expr("act(4,'st','既決').click()");
  if(variant==='race'){
  for(let n=0;n<100&&!lateRow;n++)await sleep(20);
  summary.overlap=lateRow;
  await expr("act(4,'st','未決').click()");
  await sleep(1100);
  summary.latest=await expr("!!row(4)?.closest('#g-未決')&&!!row(4)?.querySelector('button.cl')&&!row(4)?.querySelector('a.cl')&&q('#g-既決 .n').textContent==='0'&&d.querySelectorAll('.it').length===4");
  }else summary.archive=await wait("row(4)?.closest('#donebox')&&row(4)?.querySelector('button.cl')&&!row(4)?.querySelector('a.cl')");
  await sleep(180);
  await expr("act(3,'heldAct','release').click()");
  if(await wait("q('.pop-danger')"))await expr("q('.pop-danger').click()");
  summary.released=await wait("row(3)&&!row(3).classList.contains('held')");
  summary.prepared=await wait("row(3)?.querySelector('a.cl')?.href.endsWith('#abcdef123456')",variant==='busy'?175:80);
  summary.saved=box.items().items.find(i=>i.id==='mail:d3')?.session?.id===sid;
  summary.noReload=calls.filter(op=>op==='').length===1;
  summary.noOpen=!calls.includes('open');
  if(summary.prepared){await expr("act(3,'claude').click()");for(let i=0;i<80&&!calls.includes('open');i++)await sleep(25)}
  summary.explicitOpen=calls.filter(v=>v==='open').length===1;
  summary.once=calls.filter(v=>v==='start').length===(['busy','has'].includes(variant)?0:1)&&calls.filter(v=>v==='claim').length===1;
  console.log(JSON.stringify(summary));
  if(!summary.prepared)console.log(calls);
  if(!Object.entries(summary).every(([k,v])=>k==='framed'||v))process.exitCode=1;
 }finally{
  if(ws)ws.close();
  if(chrome.exitCode==null){chrome.kill();await once(chrome,'exit')}
  proxy.close();await srv.stop();await sleep(100);box.cleanup();
 }
}
const cases=process.argv.length>2?process.argv.slice(2):['empty','nonempty','race','has','busy','paged'];
if(process.geteuid()===0)throw Error('Run as a non-root user under testlock.');
for(const variant of cases)for(const mode of [false,true])await run(mode,variant);
