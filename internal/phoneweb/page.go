package phoneweb

import (
	"net/http"
	"strings"
)

func (s *Server) page(w http.ResponseWriter, r *http.Request) {
	if r.URL.Path != "/" {
		http.NotFound(w, r)
		return
	}
	nonce := randHex(12)
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Content-Security-Policy", "default-src 'none'; style-src 'nonce-"+nonce+"'; script-src 'nonce-"+nonce+"'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
	w.Write([]byte(strings.ReplaceAll(pageHTML, "NONCE", nonce)))
}

const pageHTML = `<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name=color-scheme content="dark"><meta name=theme-color content="#4ee08a"><meta name=apple-mobile-web-app-capable content=yes><meta name=mobile-web-app-capable content=yes><title>xerm</title>
<style nonce=NONCE>
:root{--bg:#0a0e0c;--s1:#0f1612;--s2:#16201b;--line:#1f2c26;--fg:#c9d6cf;--dim:#7a8c82;--g:#4ee08a;--a:#f2b84b;--r:#ff6b6b;--b:#6ea8ff;--c:#8be9fd;--safe:env(safe-area-inset-bottom,0px);--mono:'JetBrains Mono','DejaVu Sans Mono',ui-monospace,Menlo,monospace}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}html,body{margin:0;background:var(--bg);color:var(--fg);font:14.5px/1.5 var(--mono)}
body{padding:0 0 calc(54px + var(--safe))}button{font:inherit;color:inherit;border-radius:0}
.top{position:sticky;top:0;z-index:5;background:var(--g);color:#04120a;padding:7px 12px;font-weight:700;display:flex;justify-content:space-between;gap:8px;font-size:13px}.top.off{background:var(--r)}.top span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.top .back{background:none;border:0;color:inherit;font-weight:700;padding:0 8px 0 0;font-size:15px}
main{padding:10px 12px 20px}.prompt{color:var(--g)}.dim{color:var(--dim)}.amber{color:var(--a)}.blue{color:var(--b)}.red{color:var(--r)}.grn{color:var(--g)}.cy{color:var(--c)}
.tags{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 12px}.tag{padding:3px 8px;font-weight:700;font-size:12.5px;border:0;text-align:left}.t-w{background:var(--a);color:#1a1000}.t-k{background:#16324f;color:var(--b)}.t-d{background:#12331f;color:var(--g)}.tag.on{outline:2px solid var(--fg)}
.pane{position:relative;border:1px solid var(--line);margin:16px 0 8px;padding:12px 10px 10px;background:var(--s1);display:block;width:100%;text-align:left}.pane>.t{position:absolute;top:-10px;left:10px;background:var(--bg);padding:0 6px;color:var(--c);font-size:12.5px}
.pane.need{border-color:var(--a)}.pane.need>.t{color:var(--a)}.pane.ok>.t{color:var(--g)}.pane:active{background:var(--s2)}
.name{font-weight:700;color:#fff;overflow-wrap:anywhere}.meta{color:var(--dim);font-size:12.5px}.now{color:var(--dim);margin-top:4px;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.st{font-weight:700;font-size:12px;padding:1px 6px;float:right;margin-left:8px}.st.needs{background:var(--a);color:#1a1000}.st.working{background:#16324f;color:var(--b)}.st.done{background:#12331f;color:var(--g)}.st.idle{background:var(--s2);color:var(--dim)}
.st i{font-style:normal;margin-right:4px}.st.working i{display:inline-block;width:7px;height:7px;border-radius:50%;background:currentColor;animation:pulse 1.6s ease-in-out infinite}@keyframes pulse{50%{opacity:.25}}
.vit{margin-top:8px;color:var(--dim);font-size:13px;word-spacing:-1px}.vit .bar{color:var(--g);letter-spacing:-1px}.spark{letter-spacing:-1px;color:var(--b)}
.cmd{background:#0b100d;border:1px solid var(--line);padding:8px 10px;margin:8px 0;color:#f6dc9b;white-space:pre-wrap;overflow-wrap:anywhere;max-height:160px;overflow:auto;font-size:13px}
.swipe{position:relative;height:50px;border:1px solid var(--a);margin-top:8px;color:var(--a);display:flex;align-items:center;justify-content:center;font-weight:700;overflow:hidden;touch-action:pan-y;user-select:none;-webkit-user-select:none;font-size:13.5px}
.swipe .hint{padding-left:50px;pointer-events:none}.swipe .fill{position:absolute;left:0;top:0;bottom:0;width:0;background:var(--a);opacity:.28}
.swipe .knob{position:absolute;left:3px;top:3px;bottom:3px;width:50px;background:var(--a);color:#1a1000;display:grid;place-items:center;font-size:18px;font-weight:700;touch-action:none;cursor:grab;letter-spacing:-2px}.swipe.go .knob{transition:transform .2s}
.btns{display:flex;gap:8px;margin-top:8px}.btns>*{flex:1}.btn{min-height:46px;border:1px solid var(--line);background:var(--s1);font-weight:700;padding:0 14px}.btn.p{background:var(--g);border-color:var(--g);color:#04120a}.btn.w{background:var(--a);border-color:var(--a);color:#1a1000}.btn:disabled{opacity:.5}
.empty{text-align:center;color:var(--dim);padding:36px 10px}.offline{background:#3a1717;color:#ffb4b4;text-align:center;padding:6px;font-size:13px}
.foot{position:fixed;bottom:0;left:0;right:0;z-index:6;background:var(--g);color:#04120a;display:flex;justify-content:space-between;padding:0 4px calc(0px + var(--safe));font-weight:700;font-size:13px}
.foot button{flex:1;background:none;border:0;padding:12px 2px;min-height:48px;color:#04120a;font-weight:700;font-size:12px;white-space:nowrap}.foot button.on{background:#04120a;color:var(--g)}.foot .n{background:#04120a;color:var(--g);padding:0 5px;margin-left:4px}.foot button.on .n{background:var(--g);color:#04120a}
.sheet{position:fixed;inset:0;background:var(--bg);z-index:10;overflow:auto;transform:translateY(100%);transition:transform .26s cubic-bezier(.2,.8,.2,1);display:flex;flex-direction:column}.sheet.open{transform:none}
.tabs{display:flex;border-bottom:1px solid var(--line);overflow:auto;position:sticky;top:34px;background:var(--bg);z-index:4}.tabs button{background:none;border:0;padding:9px 12px;color:var(--dim);white-space:nowrap;border-bottom:2px solid transparent}.tabs button.on{color:var(--g);border-bottom-color:var(--g)}
.body{padding:8px 12px 190px;flex:1}.log .u{color:var(--b)}.log .a{color:var(--fg)}.log p{margin:0 0 12px;white-space:pre-wrap;overflow-wrap:anywhere;font-size:13.5px}.chips{display:flex;gap:5px;flex-wrap:wrap;margin-top:4px}.chip{border:1px solid var(--line);padding:1px 7px;color:var(--dim);font-size:12px}
.step{padding:6px 0;border-bottom:1px dashed var(--line);overflow-wrap:anywhere}.file{padding:6px 0;border-bottom:1px dashed var(--line);overflow-wrap:anywhere;color:var(--dim);font-size:13px}
.composer{position:fixed;left:0;right:0;bottom:0;background:var(--bg);border-top:1px solid var(--line);padding:8px 12px calc(8px + var(--safe));z-index:11}
.composer .quick{display:flex;gap:6px;overflow:auto;margin-bottom:8px}.composer .quick button{background:none;border:1px solid var(--line);padding:5px 11px;color:var(--dim);white-space:nowrap}
.composer .in{display:flex;gap:8px;align-items:flex-start}.composer .in .p{padding-top:12px}.composer .in .btn{min-height:46px;display:grid;place-items:center;padding:0}.composer textarea{flex:1;min-height:46px;max-height:130px;background:var(--s1);color:var(--fg);border:1px solid var(--line);padding:11px;font:inherit;resize:none;border-radius:0}
.confirm{border:1px solid var(--g);padding:10px;background:var(--s1)}.confirm pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:6px 0 8px;font:13.5px/1.5 var(--mono);color:var(--fg)}
.toast{position:fixed;left:12px;right:12px;bottom:calc(64px + var(--safe));background:var(--s2);border:1px solid var(--g);padding:10px;z-index:20;text-align:center;font-size:13.5px}
.pair{max-width:420px;margin:12vh auto;padding:0 20px}.pair input{width:100%;font:inherit;font-size:28px;letter-spacing:.25em;text-align:center;background:var(--s1);color:var(--fg);border:1px solid var(--line);padding:14px;margin:14px 0;border-radius:0}
.kv{display:grid;grid-template-columns:1fr 1fr;gap:8px}.kv div{border:1px solid var(--line);background:var(--s1);padding:8px 10px}.kv b{display:block;font-size:18px;color:#fff}.kv span{color:var(--dim);font-size:12px}
select,.nt{background:var(--s1);color:var(--fg);border:1px solid var(--line);font:inherit;border-radius:0}.nt{width:100%;padding:10px}
@media (prefers-reduced-motion:reduce){.sheet{transition:none}.st.working i{animation:none}}
</style></head><body>
<div id=root></div><div id=sheet class=sheet aria-hidden=true></div><div id=toast class=toast hidden></div>
<script nonce=NONCE>
const $=s=>document.querySelector(s),root=$('#root'),sheet=$('#sheet'),HOST=location.hostname.replace(/\.ts\.net$/,'').slice(0,26);
const E=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const H={'Content-Type':'application/json','X-Xerm':'1'};
const api=(p,b)=>fetch(p,b===undefined?{}:{method:'POST',headers:H,body:JSON.stringify(b)}).then(async r=>{const j=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(new Error(j.error||r.status),{code:r.status});return j});
const ST={waiting:['NEEDS YOU','needs','!'],working:['RUNNING','working',''],done:['DONE','done','✓'],idle:['IDLE','idle','–'],stale:['QUIET','idle','–']};
const ago=s=>s<90?'now':s<3600?Math.round(s/60)+'m':s<86400?Math.round(s/3600)+'h':Math.round(s/86400)+'d';
let S={tasks:[],agents:[],filter:'all',view:'board',open:null,tab:'status',thread:[],staged:null,online:true,draft:'',loaded:false};
const buzz=()=>{try{navigator.vibrate&&navigator.vibrate(12)}catch(e){}};
const toast=(t,ms=2600)=>{const e=$('#toast');e.textContent=t;e.hidden=false;clearTimeout(toast.t);toast.t=setTimeout(()=>e.hidden=true,ms)};
const BL='▁▂▃▄▅▆▇█';
function spark(a){if(!a||!a.length)return'';const m=Math.max(1,...a);return '<span class=spark>'+a.slice(-12).map(v=>BL[Math.min(7,Math.round(v/m*7))]).join('')+'</span>'}
function meter(p,n){n=n||10;const f=Math.max(0,Math.min(n,Math.round(p*n)));return '<span class=bar>['+'█'.repeat(f)+'░'.repeat(n-f)+']</span>'}
function planOf(a){const t=a.tasks||[],d=t.filter(x=>x.status==='completed').length;return {t,d}}
function vitals(a){const {t,d}=planOf(a);return '<div class=vit>'+(t.length?meter(d/t.length)+' '+d+'/'+t.length+'  ':'')+spark(a.activity)+(a.context?'  ctx '+Math.round(a.context)+'%':'')+(a.cost?'  $'+a.cost.toFixed(2):'')+'</div>'}
function askBlock(a,full){if(!a.prompt)return'';return '<div class=cmd>'+E(a.prompt.tool)+'\n'+E(a.prompt.command)+'</div>'+(a.prompt.destructive?'<div class="dim amber">this one can delete or overwrite things: approve it at the computer</div>':'<div class=swipe data-swipe="'+E(a.sid)+'" data-cmd="'+E(a.prompt.command)+'" role=button tabindex=0 aria-label="Approve: slide right, or press Enter"><div class=fill></div><div class=hint>slide to approve</div><div class=knob>›››</div></div>')}
function card(a){const [t,c,g]=ST[a.status]||[a.status,'idle',''];const need=a.status==='waiting';
return '<div class="pane'+(need?' need':a.status==='done'?' ok':'')+'" data-open="'+E(a.sid)+'" role=button tabindex=0><span class=t>┤ '+(need?'needs you':a.status==='working'?'running':a.status==='done'?'done':'idle')+' ├</span><span class="st '+c+'"><i>'+g+'</i>'+t+'</span><div class=name>'+E(a.project||a.agent)+'</div><div class=meta>'+E([a.branch&&('⑂ '+a.branch),(a.model||'').replace('claude-',''),ago(a.age)].filter(Boolean).join(' · '))+'</div>'+(a.now||a.ask?'<div class=now>'+E(a.now||a.ask)+'</div>':'')+vitals(a)+(need?askBlock(a,false):'')+'</div>'}
function bar(left,right,back){return '<div class="top'+(S.online?'':' off')+'">'+(back?'<button class=back data-close>‹</button>':'')+'<span>'+left+'</span><span>'+right+'</span></div>'+(S.online?'':'<div class=offline>offline · showing the last update, retrying</div>')}
function board(){if(!S.loaded)return bar('xerm · '+E(HOST),'connecting…')+'<main><div class=empty>$ xerm board --watch…</div></main>';
const l=S.agents,n=x=>l.filter(a=>a.status===x).length,f=S.filter;
const vis=l.filter(a=>f==='all'||(f==='waiting'&&a.status==='waiting')||(f==='working'&&a.status==='working')||(f==='done'&&!['waiting','working'].includes(a.status)));
const o={waiting:0,working:1,done:2,idle:3,stale:4};vis.sort((a,b)=>(o[a.status]??9)-(o[b.status]??9)||a.age-b.age);
const tag=(k,cls,txt)=>'<button class="tag '+cls+(f===k?' on':'')+'" data-filter="'+k+'">'+txt+'</button>';
return bar('xerm · '+E(HOST),S.online?'● live':'● offline')+'<main><div class=dim>$ xerm board --watch</div><div class=tags>'+tag('waiting','t-w',n('waiting')+' NEEDS YOU')+tag('working','t-k',n('working')+' RUNNING')+tag('done','t-d',(l.length-n('waiting')-n('working'))+' DONE')+'</div>'+(vis.length?vis.map(card).join(''):'<div class=empty>'+(l.length?'nothing in this list':'no agents are running')+'</div>')+'</main>'}
function inbox(){const w=S.agents.filter(a=>a.status==='waiting');return bar('inbox',w.length+' waiting')+'<main><div class=dim>$ xerm inbox</div>'+(w.length?w.map(a=>'<div class="pane need"><span class=t>┤ '+E(a.project)+' ├</span><div class=now>'+E(a.now||a.ask)+'</div>'+(askBlock(a,false)||'')+'<div class=btns><button class=btn data-open="'+E(a.sid)+'">open</button></div></div>').join(''):'<div class=empty>all clear · nothing needs you</div>')+'</main>'}
function tasksView(){const g={};S.tasks.forEach(x=>(g[x.state]=g[x.state]||[]).push(x));const nm={running:'running',queued:'queued',approved:'approved',draft:'drafts',done:'done',failed:'failed',cancelled:'cancelled'};
const body=Object.keys(g).length?Object.keys(g).map(k=>'<div class=pane><span class=t>┤ '+E(nm[k]||k)+' · '+g[k].length+' ├</span>'+g[k].map(x=>'<div class=step><div class=name>'+E(x.title)+'</div><div class=meta>'+E([x.project,x.schedule].filter(Boolean).join(' · '))+'</div>'+(x.progress?'<div class=now>'+E(x.progress)+'</div>':'')+'</div>').join('')+'</div>').join(''):'<div class=empty>no tasks yet · add them in xerm on the computer</div>';
return bar('tasks','read-only')+'<main><div class=dim>$ xerm task list</div>'+body+'<div class=pane><span class=t>┤ note ├</span><textarea id=nt class=nt rows=3 placeholder="a decision, a warning, something to do later. agents can read it."></textarea><div class=btns><select id=nk style="flex:none;min-height:46px;padding:0 8px"><option value=fact>note</option><option value=decision>decision</option><option value=todo>to-do</option><option value=warning>warning</option></select><button class="btn p" data-note>save note</button></div></div></main>'}
function stats(){const l=S.agents,cost=l.reduce((s,a)=>s+(a.cost||0),0),calls=l.reduce((s,a)=>s+(a.calls||0),0);
const busy=l.slice().sort((a,b)=>(b.activity||[]).slice(-3).reduce((x,y)=>x+y,0)-(a.activity||[]).slice(-3).reduce((x,y)=>x+y,0)).slice(0,5);
return bar('stats','')+'<main><div class=dim>$ xerm stats</div><div class=kv style="margin-top:8px"><div><b>'+l.length+'</b><span>agents</span></div><div><b>'+l.filter(a=>a.live).length+'</b><span>running now</span></div><div><b>'+calls+'</b><span>tool calls</span></div><div><b>$'+cost.toFixed(2)+'</b><span>cost so far</span></div></div><div class=pane><span class=t>┤ busiest ├</span>'+busy.map(a=>'<div class=step data-open="'+E(a.sid)+'" role=button><span class=name>'+E(a.project)+'</span> '+spark(a.activity)+'</div>').join('')+'</div><p class=dim>every action you take here is written to an audit log on the computer.</p></main>'}
function foot(){const w=S.agents.filter(a=>a.status==='waiting').length;const t=(k,i,l,n)=>'<button data-view="'+k+'" class="'+(S.view===k?'on':'')+'">['+i+'] '+l+(n?'<span class=n>'+n+'</span>':'')+'</button>';
return '<div class=foot>'+t('board',0,'board')+t('inbox',1,'inbox',w||'')+t('tasks',2,'tasks')+t('stats',3,'stats')+'</div>'}
function render(){if(S.pair)return;const ta=document.activeElement;if(ta&&ta.tagName==='TEXTAREA')return;root.innerHTML=(S.view==='board'?board():S.view==='inbox'?inbox():S.view==='tasks'?tasksView():stats())+foot();if(S.open)renderSheet(true)}
function pairForm(){S.pair=true;root.innerHTML='<div class=pair><div class=prompt>$ xerm phone pair</div><p class=dim>on the computer run <b>xerm phone pair</b>, then type the 8-digit code here.</p><input id=code inputmode=numeric autocomplete=off maxlength=8 placeholder=00000000><button class="btn p" style="width:100%" id=go>pair</button><p class="dim" id=pm></p></div>';$('#go').onclick=async()=>{try{await api('/api/pair',{code:$('#code').value,label:/Android/.test(navigator.userAgent)?'Android phone':'phone'});S.pair=false;load()}catch(e){$('#pm').textContent=e.message}}}
let seen=null;
function notify(){const w=S.agents.filter(a=>a.status==='waiting').map(a=>a.sid),n=w.filter(x=>!(seen||[]).includes(x));document.title=(w.length?'('+w.length+') ':'')+'xerm';
if(seen&&n.length){try{navigator.vibrate&&navigator.vibrate([120,60,120])}catch(e){}const a=S.agents.find(x=>x.sid===n[0]);toast((a?a.project:'an agent')+' needs you');
try{if(window.Notification&&Notification.permission==='granted'&&document.hidden)new Notification((a?a.project:'An agent')+' needs you',{body:a&&(a.now||a.ask)||'',tag:'xerm-'+n[0]})}catch(e){}}seen=w}
function askPerm(){try{if(window.isSecureContext&&window.Notification&&Notification.permission==='default')Notification.requestPermission()}catch(e){}}
async function doApprove(sid,cmd,el){buzz();try{await api('/api/approve',{sid,expect:cmd});toast('approved');setTimeout(load,700)}catch(e){toast(e.message);if(el)resetSwipe(el)}}
function resetSwipe(el){el.classList.add('go');el.querySelector('.knob').style.transform='';el.querySelector('.fill').style.width='0';S.dragging=false}
let drag=null;
document.addEventListener('pointerdown',e=>{const k=e.target.closest('.knob');if(!k)return;const el=k.parentElement;drag={el,k,x:e.clientX,max:el.clientWidth-k.offsetWidth-8,d:0};S.dragging=true;el.classList.remove('go');k.setPointerCapture(e.pointerId);askPerm()});
document.addEventListener('pointermove',e=>{if(!drag)return;const d=Math.max(0,Math.min(drag.max,e.clientX-drag.x));drag.d=d;drag.k.style.transform='translateX('+d+'px)';drag.el.querySelector('.fill').style.width=(d+50)+'px'});
const endDrag=()=>{if(!drag)return;const {el,max,d}=drag;drag=null;if(d>=max*.8){el.classList.add('go');el.querySelector('.knob').style.transform='translateX('+max+'px)';el.querySelector('.hint').textContent='approving…';doApprove(el.dataset.swipe,el.dataset.cmd,el).finally(()=>{S.dragging=false})}else resetSwipe(el)};
document.addEventListener('pointerup',endDrag);document.addEventListener('pointercancel',endDrag);
document.addEventListener('keydown',e=>{const s=e.target.closest&&e.target.closest('.swipe');if(s&&e.key==='Enter'){e.preventDefault();doApprove(s.dataset.swipe,s.dataset.cmd,s)}if((e.key==='Enter'||e.key===' ')&&e.target.matches&&e.target.matches('[role=button]:not(.swipe)')){e.preventDefault();e.target.click()}});
async function load(){try{S.agents=await api('/api/agents');S.online=true;S.loaded=true;notify();if(!S.staged&&!S.dragging)render();if(S.open&&S.tab==='log'&&!S.staged)loadThread()}catch(e){if(e.code===401)return pairForm();S.online=false;if(!S.dragging)render()}}
async function loadTasks(){try{S.tasks=await api('/api/tasks');if(S.view==='tasks'&&!(document.activeElement&&document.activeElement.matches('textarea')))render()}catch(e){}}
function cur(){return S.agents.find(a=>a.sid===S.open)}
async function loadThread(){try{S.thread=await api('/api/thread?sid='+encodeURIComponent(S.open));if(S.tab==='log'&&!S.staged)renderSheet(true)}catch(e){S.thread=[]}}
function renderSheet(keep){const a=cur();if(!a){closeSheet();return}const [t,c,g]=ST[a.status]||[a.status,'idle',''];
const tabs=['status','log','plan','files','method'];let b='';
if(S.tab==='status'){const {t:pt,d}=planOf(a);b='<div class=pane><span class=t>┤ vitals ├</span><div>ctx  '+meter((a.context||0)/100)+' '+Math.round(a.context||0)+'%</div><div>cost $'+(a.cost||0).toFixed(2)+'   calls '+(a.calls||0)+'   '+E(a.mode||'')+'</div><div>act  '+spark(a.activity)+'</div><div class=dim>'+E((a.model||'').replace('claude-',''))+' · last move '+ago(a.age)+(a.account?' · '+E(a.account):'')+'</div></div>'+(a.prompt?'<div class="pane need"><span class=t>┤ asking ├</span>'+askBlock(a,true)+'</div>':'')+(a.now?'<div class=pane><span class=t>┤ doing now ├</span>'+E(a.now)+'</div>':'')+(pt.length?'<div class=pane><span class=t>┤ plan '+d+'/'+pt.length+' ├</span>'+pt.map(x=>'<div>'+(x.status==='completed'?'<span class=grn>[x]</span>':x.status==='in_progress'?'<span class=blue>[~]</span>':'[ ]')+' '+E(x.subject)+'</div>').join('')+'</div>':'')+(a.text?'<div class=pane><span class=t>┤ last message ├</span><div class=dim style="white-space:pre-wrap;overflow-wrap:anywhere">'+E(a.text)+'</div></div>':'')}
if(S.tab==='log'){b=S.thread.length?'<div class=log>'+S.thread.map(x=>'<p><span class="'+(x.role==='user'?'u':'a')+'">'+(x.role==='user'?'you':'claude')+' ›</span> '+E(x.text||'')+((x.tools||[]).length?'<span class=chips>'+x.tools.map(t=>'<span class=chip>▸ '+E(t)+'</span>').join('')+'</span>':'')+'</p>').join('')+'</div>':'<div class=empty>loading the conversation…</div>'}
if(S.tab==='plan'){const p=a.tasks||[];b=p.length?p.map(x=>'<div class=step>'+(x.status==='completed'?'<span class=grn>[x]</span>':x.status==='in_progress'?'<span class=blue>[~]</span>':'[ ]')+' '+E(x.subject)+'</div>').join(''):'<div class=empty>no plan right now</div>'}
if(S.tab==='files'){b=(a.files||[]).length?a.files.slice().reverse().map(f=>'<div class=file>'+E(f.replace(/^\/home\/[^/]+/,'~'))+'</div>').join(''):'<div class=empty>no files changed yet</div>'}
if(S.tab==='method'){const ch=o=>Object.keys(o||{}).length?Object.entries(o).map(([k,v])=>'<span class=chip>'+E(k)+' ×'+v+'</span>').join(''):'<span class=dim>none used</span>';b='<div class=pane><span class=t>┤ skills ├</span><div class=chips>'+ch(a.skills)+'</div></div><div class=pane><span class=t>┤ mcp ├</span><div class=chips>'+ch(a.mcp)+'</div></div><div class=pane><span class=t>┤ sub-agents ├</span><div class=chips>'+ch(a.sub_agents)+'</div></div>'}
const kt=sheet.querySelector('textarea');if(kt)S.draft=kt.value;
if(keep&&kt&&document.activeElement===kt&&!S.staged){const bd=sheet.querySelector('#body');if(bd){bd.innerHTML=b}return}  /* typing: only the content above changes, never the box you are typing in */
sheet.innerHTML='<div class=top><button class=back data-close aria-label=Back>‹</button><span style="flex:1">'+E(a.project||a.agent)+(a.branch?'  ⑂ '+E(a.branch):'')+'</span><span>'+t+'</span></div><div class=tabs>'+tabs.map(k=>'<button data-tab="'+k+'" class="'+(S.tab===k?'on':'')+'">'+k+'</button>').join('')+'</div><div class=body id=body>'+b+'</div>'+composer(a);
const ta=sheet.querySelector('textarea');if(ta){ta.value=S.draft;ta.oninput=()=>{S.draft=ta.value;ta.style.height='auto';ta.style.height=Math.min(130,ta.scrollHeight)+'px'}}
if(S.tab==='log'&&!keep){sheet.scrollTop=sheet.scrollHeight}}
function composer(a){if(S.staged)return '<div class=composer><div class=confirm>send to <b>'+E(a.project)+'</b>?<pre>&gt; '+E(S.staged.text)+'</pre><div class=btns><button class="btn p" data-yes>[ send ]</button><button class=btn data-no>[ cancel ]</button></div></div></div>';
const q=['continue','run the tests','summarize','stop and wait'];return '<div class=composer><div class=quick>'+q.map(x=>'<button data-quick="'+E(x)+'">'+E(x)+'</button>').join('')+'</div><div class=in><span class="prompt p">$</span><textarea rows=1 placeholder="tell '+E(a.project||'agent')+'…" aria-label="Prompt"></textarea><button class="btn p" data-send style="flex:none;width:72px">send</button></div></div>'}
function openSheet(sid){S.open=sid;S.tab='status';S.thread=[];S.staged=null;S.draft='';sheet.setAttribute('aria-hidden','false');renderSheet();requestAnimationFrame(()=>sheet.classList.add('open'));history.pushState({s:1},'')}
function closeSheet(){S.open=null;S.staged=null;sheet.classList.remove('open');sheet.setAttribute('aria-hidden','true')}
addEventListener('popstate',()=>{if(S.open)closeSheet()});
async function stage(text){const a=cur();if(!a||!text.trim())return toast('write something first');try{const r=await api('/api/prompt',{sid:a.sid,text:text.trim()});S.staged={id:r.id,text:text.trim()};renderSheet(true)}catch(e){toast(e.message)}}
document.addEventListener('click',async ev=>{const t=ev.target.closest('button,[data-open]');if(!t)return;const d=t.dataset;askPerm();
try{
if(d.filter!==undefined){S.filter=S.filter===d.filter?'all':d.filter;return render()}
if(d.view){S.view=d.view;if(d.view==='tasks')loadTasks();return render()}
if(d.note!==undefined){const ta=document.getElementById('nt');if(!ta||!ta.value.trim())return toast('write the note first');await api('/api/note',{text:ta.value,kind:document.getElementById('nk').value});ta.value='';toast('saved');return}
if(d.open&&!ev.target.closest('.swipe')){return openSheet(d.open)}
if(d.close!==undefined){history.back();return}
if(d.tab){S.tab=d.tab;renderSheet();if(d.tab==='log')loadThread();return}
if(d.quick){return stage(d.quick)}
if(d.send!==undefined){const ta=sheet.querySelector('textarea');return stage(ta?ta.value:'')}
if(d.yes!==undefined){buzz();const s=S.staged;S.staged=null;await api('/api/confirm',{id:s.id});S.draft='';toast('sent · logged on the laptop');renderSheet();setTimeout(()=>{load();if(S.tab==='log')loadThread()},1200);return}
if(d.no!==undefined){S.staged=null;renderSheet(true)}
}catch(e){S.staged=null;toast(e.message);if(S.open)renderSheet(true)}});
load();setInterval(()=>{if(!document.hidden){load();if(S.view==='tasks')loadTasks()}},3000);
</script></body></html>`
