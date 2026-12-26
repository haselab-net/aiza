// Run with node; synthetic DOM, no browser/network/profile.
const fs = require('fs'), vm = require('vm'), assert = require('assert');
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.value = ''; this.style = {}; }
  appendChild(x) { this.children.push(x); return x; }
  replaceChildren() { this.children = []; }
  setAttribute() {}
}
const all = (el) => [el, ...el.children.flatMap(all)];
(async () => {
  const posts = [], toast = [];
  const ctx = {
    document: { createElement: t => new Element(t) },
    treeNote() {}, treeInput: box => box.appendChild(new Element("input")),
    treeAct(box, label, fn) {const b=box.appendChild(new Element("button")); b.textContent=label; b.click=fn;},
    ui:{toast(){}}, treeOp: async body => { posts.push(body); return true; },
    showUndoToast(...args) { toast.push(args); }, t: x => x
  };
  vm.createContext(ctx);
  const js = fs.readFileSync('static/tree.js','utf8');
  vm.runInContext(js.slice(js.indexOf('function treeDoneNotice(')),ctx);
  const root = new Element('div'), node = {id:'n1',owner:'alice'};
  ctx.treeDocLinks(root,node,'alice');
  const find = tag => all(root).find(x=>x.tag===tag);
  find('select').value='labdoc';
  find('input').value='a%23b';
  await find('button').click(); assert.equal(posts.length,0);
  find('input').value='demo#how';
  await find('button').click(); assert.equal(posts.length,1);
  assert.equal(find('a').href,'/agents/docs#labdoc=demo%23how');
  ctx.treeDocLinks(root,{...node,doc_refs:posts[0].doc_refs},'bob');
  assert.ok(find('a')); assert.ok(!find('button'));
  ctx.treeDocLinks(root,{...node,doc_refs:[{provider:'https:',id:'x#a'}]},'bob');
  assert.ok(!find('a'));
  vm.runInContext(js.slice(js.indexOf('async function treeSetState('),js.indexOf('function TreeMenu(')),ctx);
  Object.assign(ctx,{treeData:{nodes:[node]},lastSessions:[],treeOp:async()=>false});
  await ctx.treeSetState(node,'done','alice'); assert.equal(toast.length,0);
  ctx.treeOp=async()=>true;
  await ctx.treeSetState(node,'done','alice'); assert.equal(toast.length,1);
  assert.equal(typeof toast[0][2],'function');
  // the documents' page is the site extension's: not in the public repository
  if (!fs.existsSync('ext/site')) return;
  const html=fs.readFileSync('ext/site/host/opt/aiza/static/docs.html','utf8');
  const fragment=html.slice(html.indexOf('  // A branch may'),html.indexOf('  const searchbarEl'));
  for (const [hash,count] of [['#labdoc=demo%23how',1],['#labdoc=demo%2523how',0],['#tooldoc=-a%23b',0]]) {
    const requests=[];
    vm.runInNewContext('(function(){'+fragment+'})()', {document:{getElementById:()=>({style:{}})},
      statusEl:{},outEl:{style:{}},URLSearchParams,location:{hash},fetch:async u=>{requests.push(u);return {ok:false}}});
    assert.equal(requests.length,count);
  }
})().catch(e=>{console.error(e);process.exitCode=1});
