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

const pageHTML = `<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name=color-scheme content="dark"><meta name=theme-color content="#0d1014"><meta name=apple-mobile-web-app-capable content=yes><meta name=mobile-web-app-capable content=yes><title>xerm</title>
<style nonce=NONCE>
:root{--bg:#0d1014;--s1:#141920;--s2:#1b212a;--line:#263040;--text:#e8edf3;--dim:#93a1b3;--faint:#66758a;--accent:#6ea8ff;--warn:#f2b84b;--ok:#4fc48f;--bad:#f06b6b;--r:16px;--safe:env(safe-area-inset-bottom,0px)}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}html,body{margin:0;background:var(--bg);color:var(--text);font:16px/1.45 system-ui,"Segoe UI",Roboto,sans-serif}
body{padding-bottom:calc(76px + var(--safe))}button{font:inherit;color:inherit}
header{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bg) 92%,transparent);backdrop-filter:blur(10px);padding:14px 16px 10px;border-bottom:1px solid var(--line)}
header h1{margin:0;font-size:22px;letter-spacing:-.01em;display:flex;align-items:center;gap:10px}header .dot{width:9px;height:9px;border-radius:50%;background:var(--ok)}header .dot.off{background:var(--bad)}
.tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:12px}
.tile{background:var(--s1);border:1px solid var(--line);border-radius:14px;padding:10px 12px;text-align:left}.tile b{display:block;font-size:24px;line-height:1.1}.tile span{font-size:12.5px;color:var(--dim)}
.tile.on{border-color:var(--accent);background:var(--s2)}.tile.need b{color:var(--warn)}.tile.work b{color:var(--accent)}.tile.done b{color:var(--ok)}
main{padding:12px 16px}.sec{font-size:13px;font-weight:600;color:var(--dim);margin:18px 2px 8px}
.card{background:var(--s1);border:1px solid var(--line);border-radius:var(--r);padding:14px;margin:0 0 10px;display:block;width:100%;text-align:left}
.card:active{background:var(--s2)}.top{display:flex;justify-content:space-between;gap:10px;align-items:flex-start}.name{font-weight:650;font-size:17px;overflow-wrap:anywhere}
.badge i{font-style:normal;margin-right:5px}.badge.working i{display:inline-block;width:7px;height:7px;border-radius:50%;background:currentColor;animation:pulse 1.6s ease-in-out infinite;vertical-align:1px}@keyframes pulse{50%{opacity:.25}}.offline{background:#3a1717;color:#ffb4b4;text-align:center;padding:8px;font-size:13.5px}.card.needs-card{border-color:#5a4718;background:linear-gradient(#1b1a14,var(--s1))}.badge{font-size:13px;font-weight:650;padding:3px 9px;border-radius:99px;background:var(--s2);white-space:nowrap}.badge.needs{background:#3a2e12;color:var(--warn)}.badge.working{background:#142842;color:var(--accent)}.badge.done{background:#123226;color:var(--ok)}
.meta{color:var(--faint);font-size:13px;margin-top:2px}.now{color:var(--dim);font-size:14.5px;margin-top:8px;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.bar{height:6px;border-radius:9px;background:var(--s2);margin-top:10px;overflow:hidden}.bar i{display:block;height:100%;background:var(--accent);border-radius:9px}.row2{display:flex;gap:14px;margin-top:9px;font-size:12.5px;color:var(--faint);align-items:center;flex-wrap:wrap}
svg.spark{height:22px;width:84px}.spark path{stroke:var(--accent);fill:none;stroke-width:2;stroke-linecap:round}.spark .a{fill:color-mix(in srgb,var(--accent) 20%,transparent);stroke:none}
.ask{background:#2a2310;border:1px solid #4a3d16;border-radius:12px;padding:10px;margin-top:10px}.ask pre{margin:6px 0 10px;white-space:pre-wrap;overflow-wrap:anywhere;font:12.5px/1.5 ui-monospace,monospace;color:#f3dba0;max-height:150px;overflow:auto}
.btns{display:flex;gap:10px}.btns>*{flex:1}.btn{min-height:48px;border-radius:12px;border:1px solid var(--line);background:var(--s2);font-weight:650;padding:0 14px}.btn.p{background:var(--accent);border-color:var(--accent);color:#07101c}.btn.w{background:var(--warn);border-color:var(--warn);color:#1f1500}.btn:disabled{opacity:.5}
.swipe{position:relative;height:54px;border-radius:14px;background:#3a2e12;border:1px solid #5a4718;overflow:hidden;touch-action:pan-y;user-select:none;-webkit-user-select:none}
.swipe .hint{position:absolute;inset:0;display:grid;place-items:center;color:#f3dba0;font-weight:650;font-size:15px;padding-left:44px;pointer-events:none}
.swipe .fill{position:absolute;left:0;top:0;bottom:0;width:0;background:var(--warn);opacity:.35}
.swipe .knob{position:absolute;left:4px;top:4px;width:46px;height:44px;border-radius:11px;background:var(--warn);color:#1f1500;display:grid;place-items:center;font-size:26px;font-weight:700;touch-action:none;cursor:grab}
.swipe.done .hint{color:#fff}.swipe.go .knob{transition:transform .2s}
.note{color:var(--dim);font-size:13.5px}.empty{text-align:center;color:var(--dim);padding:40px 10px}
nav{position:fixed;bottom:0;left:0;right:0;display:flex;background:color-mix(in srgb,var(--bg) 94%,transparent);backdrop-filter:blur(10px);border-top:1px solid var(--line);padding:6px 8px calc(6px + var(--safe));z-index:6}
nav button{flex:1;background:none;border:0;border-radius:12px;padding:8px 4px;color:var(--faint);font-size:12px;display:flex;flex-direction:column;gap:3px;align-items:center;min-height:52px}nav button.on{color:var(--text);background:var(--s2)}nav svg{width:22px;height:22px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.sheet{position:fixed;inset:0;background:var(--bg);z-index:10;overflow:auto;transform:translateY(100%);transition:transform .28s cubic-bezier(.2,.8,.2,1);display:flex;flex-direction:column}.sheet.open{transform:none}
.sheet header{display:flex;align-items:center;gap:10px}.back{background:var(--s2);border:1px solid var(--line);border-radius:12px;width:44px;height:44px;font-size:20px}
.tabs{display:flex;gap:6px;padding:10px 16px 0;overflow:auto}.tabs button{background:var(--s1);border:1px solid var(--line);border-radius:99px;padding:8px 16px;color:var(--dim);white-space:nowrap}.tabs button.on{background:var(--accent);border-color:var(--accent);color:#07101c;font-weight:650}
.body{padding:12px 16px 160px;flex:1}.kv{display:grid;grid-template-columns:1fr 1fr;gap:8px}.kv div{background:var(--s1);border:1px solid var(--line);border-radius:12px;padding:10px 12px}.kv b{display:block;font-size:17px}.kv span{font-size:12.5px;color:var(--dim)}
.msg{margin:0 0 12px;max-width:92%;overflow-wrap:anywhere;white-space:pre-wrap;font-size:15px}.msg.user{margin-left:auto;background:#17314f;border-radius:14px 14px 4px 14px;padding:10px 12px}.msg.assistant{background:var(--s1);border:1px solid var(--line);border-radius:14px 14px 14px 4px;padding:10px 12px}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}.chip{font-size:12px;padding:3px 9px;border-radius:99px;background:var(--s2);color:var(--dim)}.chip.t{background:transparent;border:1px solid var(--line)}
.step{display:flex;gap:10px;align-items:flex-start;padding:9px 0;border-bottom:1px solid var(--line)}.step i{width:18px;height:18px;border-radius:50%;border:2px solid var(--faint);flex:none;margin-top:2px}.step.completed i{background:var(--ok);border-color:var(--ok)}.step.in_progress i{border-color:var(--accent);background:radial-gradient(var(--accent) 40%,transparent 42%)}
.file{font:13px ui-monospace,monospace;padding:8px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere;color:var(--dim)}
.composer{position:fixed;left:0;right:0;bottom:0;background:var(--bg);border-top:1px solid var(--line);padding:10px 12px calc(10px + var(--safe));z-index:11}
.composer .quick{display:flex;gap:6px;overflow:auto;margin-bottom:8px}.composer .quick button{background:var(--s1);border:1px solid var(--line);border-radius:99px;padding:7px 13px;color:var(--dim);white-space:nowrap}
.composer .in{display:flex;gap:8px}.composer textarea{flex:1;min-height:48px;max-height:130px;background:var(--s1);color:var(--text);border:1px solid var(--line);border-radius:14px;padding:12px;font:inherit;resize:none}
.confirm{background:var(--s1);border:1px solid var(--accent);border-radius:14px;padding:12px}.confirm pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:6px 0 10px;font:13.5px/1.5 system-ui}
.toast{position:fixed;left:16px;right:16px;bottom:calc(92px + var(--safe));background:var(--s2);border:1px solid var(--line);border-radius:12px;padding:12px;z-index:20;text-align:center}
.pair{max-width:420px;margin:12vh auto;padding:0 20px}.pair input{width:100%;font-size:28px;letter-spacing:.25em;text-align:center;background:var(--s1);color:var(--text);border:1px solid var(--line);border-radius:14px;padding:14px;margin:14px 0}
@media (prefers-reduced-motion:reduce){.sheet{transition:none}.badge.working i{animation:none}}
</style></head><body>
<div id=root></div><div id=sheet class=sheet aria-hidden=true></div><div id=toast class=toast hidden></div>
<script nonce=NONCE>
const $=s=>document.querySelector(s),root=$('#root'),sheet=$('#sheet');
const E=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const H={'Content-Type':'application/json','X-Xerm':'1'};
const api=(p,b)=>fetch(p,b===undefined?{}:{method:'POST',headers:H,body:JSON.stringify(b)}).then(async r=>{const j=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(new Error(j.error||r.status),{code:r.status});return j});
const ST={waiting:['Needs you','needs'],working:['Working','working'],done:['Done','done'],idle:['Idle',''],stale:['Quiet','']};const GL={waiting:'!',working:'',done:'✓',idle:'–',stale:'–'};const buzz=()=>{try{navigator.vibrate&&navigator.vibrate(12)}catch(e){}};
const ago=s=>s<90?'now':s<3600?Math.round(s/60)+' min':s<86400?Math.round(s/3600)+' h':Math.round(s/86400)+' d';
let S={tasks:[],agents:[],filter:'all',view:'board',open:null,tab:'overview',thread:[],staged:null,online:true,draft:''};
const toast=(t,ms=2600)=>{const e=$('#toast');e.textContent=t;e.hidden=false;clearTimeout(toast.t);toast.t=setTimeout(()=>e.hidden=true,ms)};
function spark(a){if(!a||!a.length)return'';const w=84,h=22,m=Math.max(1,...a),p=a.map((v,i)=>[i*w/(a.length-1||1),h-2-(v/m)*(h-5)]);const d='M'+p.map(x=>x[0].toFixed(1)+','+x[1].toFixed(1)).join('L');return '<svg class=spark viewBox="0 0 '+w+' '+h+'" aria-hidden=true><path class=a d="'+d+'L'+w+','+h+'L0,'+h+'Z"/><path d="'+d+'"/></svg>'}
function plan(a){const t=a.tasks||[];if(!t.length)return'';const d=t.filter(x=>x.status==='completed').length;return '<div class=bar role=progressbar aria-valuenow='+d+' aria-valuemax='+t.length+'><i style="width:'+(100*d/t.length)+'%"></i></div>'}
function askBlock(a,full){if(!a.prompt)return'';return '<div class=ask><div class=note>'+E(a.prompt.tool)+'</div><pre>'+E(a.prompt.command)+'</pre>'+(a.prompt.destructive?'<div class=note>This one can delete or overwrite things. Approve it at the computer.</div>':'<div class=swipe data-swipe="'+E(a.sid)+'" data-cmd="'+E(a.prompt.command)+'" role=button tabindex=0 aria-label="Approve: slide right, or press Enter"><div class=fill></div><div class=hint>Slide to approve</div><div class=knob>›</div></div>'+(full?'':'<div class=btns style="margin-top:8px"><button class=btn data-open="'+E(a.sid)+'">Details</button></div>'))+'</div>'}
function card(a){const [t,c]=ST[a.status]||[a.status,''];const p=(a.tasks||[]),d=p.filter(x=>x.status==='completed').length;
return '<div class="card'+(a.status==='waiting'?' needs-card':'')+'" data-open="'+E(a.sid)+'" role=button tabindex=0><div class=top><div><div class=name>'+E(a.project||a.agent)+'</div><div class=meta>'+E([a.branch&&('⑂ '+a.branch),a.model,ago(a.age)].filter(Boolean).join(' · '))+'</div></div><span class="badge '+c+'"><i>'+(GL[a.status]||'')+'</i>'+t+'</span></div>'+(a.now||a.ask?'<div class=now>'+E(a.now||a.ask)+'</div>':'')+plan(a)+'<div class=row2>'+spark(a.activity)+(p.length?'<span>'+d+'/'+p.length+' steps</span>':'')+(a.context?'<span>context '+Math.round(a.context)+'%</span>':'')+(a.cost?'<span>$'+a.cost.toFixed(2)+'</span>':'')+'</div>'+askBlock(a,false)+'</div>'}
function board(){if(!S.loaded)return '<header><h1><span class=dot></span>xerm</h1></header><main><div class=empty>Loading agents…</div></main>';const l=S.agents,n=x=>l.filter(a=>a.status===x).length,f=S.filter;
const vis=l.filter(a=>f==='all'||(f==='waiting'&&a.status==='waiting')||(f==='working'&&a.status==='working')||(f==='done'&&(a.status==='done'||a.status==='idle'||a.status==='stale')));
const order={waiting:0,working:1,done:2,idle:3,stale:4};vis.sort((a,b)=>(order[a.status]??9)-(order[b.status]??9)||a.age-b.age);
const tile=(k,cls,num,lab)=>'<button class="tile '+cls+(f===k?' on':'')+'" data-filter="'+k+'"><b>'+num+'</b><span>'+lab+'</span></button>';
return (S.online?'':'<div class=offline>Offline. Showing the last update; trying again.</div>')+'<header><h1><span class="dot'+(S.online?'':' off')+'"></span>xerm</h1><div class=tiles>'+tile('waiting','need',n('waiting'),'need you')+tile('working','work',n('working'),'working')+tile('done','done',l.length-n('waiting')-n('working'),'idle or done')+'</div></header><main>'+(vis.length?vis.map(card).join(''):'<div class=empty>'+(l.length?'Nothing in this list.':'No agents are running.')+'</div>')+'</main>'}
function inbox(){const w=S.agents.filter(a=>a.status==='waiting');return '<header><h1>Needs you</h1><div class=note>'+(w.length?w.length+' waiting':'All clear')+'</div></header><main>'+(w.length?w.map(a=>'<div class=card><div class=top><div class=name>'+E(a.project)+'</div><span class="badge needs">Needs you</span></div><div class=now>'+E(a.now||a.ask)+'</div>'+(askBlock(a,false)||'<div class=btns style="margin-top:10px"><button class=btn data-open="'+E(a.sid)+'">Open</button></div>')+'</div>').join(''):'<div class=empty>Nothing needs you right now.</div>')+'</main>'}
function stats(){const l=S.agents,cost=l.reduce((s,a)=>s+(a.cost||0),0),calls=l.reduce((s,a)=>s+(a.calls||0),0);
return '<header><h1>Overview</h1></header><main><div class=kv><div><b>'+l.length+'</b><span>agents</span></div><div><b>'+l.filter(a=>a.live).length+'</b><span>running now</span></div><div><b>'+calls+'</b><span>tool calls</span></div><div><b>$'+cost.toFixed(2)+'</b><span>cost so far</span></div></div><div class=sec>Busiest right now</div>'+l.slice().sort((a,b)=>(b.activity||[]).slice(-3).reduce((x,y)=>x+y,0)-(a.activity||[]).slice(-3).reduce((x,y)=>x+y,0)).slice(0,5).map(a=>'<div class=card data-open="'+E(a.sid)+'" role=button><div class=top><div class=name>'+E(a.project)+'</div>'+spark(a.activity)+'</div></div>').join('')+'<p class=note>Every action you take here is written to an audit log on the computer.</p></main>'}
function tasksView(){const g={};S.tasks.forEach(x=>(g[x.state]=g[x.state]||[]).push(x));const names={running:'Running',queued:'Queued',approved:'Approved',draft:'Drafts',done:'Done',failed:'Failed',cancelled:'Cancelled'};
const body=Object.keys(g).length?Object.keys(g).map(k=>'<div class=sec>'+E(names[k]||k)+' · '+g[k].length+'</div>'+g[k].map(x=>'<div class=card style="cursor:default"><div class=name>'+E(x.title)+'</div><div class=meta>'+E([x.project,x.schedule].filter(Boolean).join(' · '))+'</div>'+(x.progress?'<div class=now>'+E(x.progress)+'</div>':'')+'</div>').join('')).join(''):'<div class=empty>No tasks yet. Add them in xerm on the computer.</div>';
return '<header><h1>Tasks</h1><div class=note>Starting a task is decided at the computer.</div></header><main>'+body+'<div class=sec>Write a note</div><div class=card style="cursor:default"><textarea id=nt rows=3 placeholder="A decision, a warning, something to do later. Agents can read it." style="width:100%;background:var(--bg);color:var(--text);border:1px solid var(--line);border-radius:12px;padding:12px;font:inherit"></textarea><div class=btns style="margin-top:8px"><select id=nk style="flex:none;min-height:48px;background:var(--s2);color:var(--text);border:1px solid var(--line);border-radius:12px;padding:0 10px"><option value=fact>Note</option><option value=decision>Decision</option><option value=todo>To-do</option><option value=warning>Warning</option></select><button class="btn p" data-note>Save note</button></div></div></main>'}
function nav(){const t=(k,l,ic)=>'<button data-view="'+k+'" class="'+(S.view===k?'on':'')+'"><svg viewBox="0 0 24 24">'+ic+'</svg>'+l+'</button>';const w=S.agents.filter(a=>a.status==='waiting').length;
return '<nav>'+t('board','Board','<rect x=3 y=3 width=7 height=7 rx=2 /><rect x=14 y=3 width=7 height=7 rx=2 /><rect x=3 y=14 width=7 height=7 rx=2 /><rect x=14 y=14 width=7 height=7 rx=2 />')+t('inbox','Needs you'+(w?' ('+w+')':''),'<path d="M4 13l2-8h12l2 8v6H4z"/><path d="M4 13h5l1 2h4l1-2h5"/>')+t('tasks','Tasks','<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/>')+t('stats','Overview','<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>')+'</nav>'}
function render(){if(S.pair)return;root.innerHTML=(S.view==='board'?board():S.view==='inbox'?inbox():S.view==='tasks'?tasksView():stats())+nav();if(S.open)renderSheet()}
function pairForm(){S.pair=true;root.innerHTML='<div class=pair><h1>Pair this phone</h1><p class=note>On the computer run <b>xerm phone pair</b> and type the 8-digit code.</p><input id=code inputmode=numeric autocomplete=off maxlength=8 placeholder=00000000><button class="btn p" style="width:100%" id=go>Pair</button><p class=note id=pm></p></div>';$('#go').onclick=async()=>{try{await api('/api/pair',{code:$('#code').value,label:/Android/.test(navigator.userAgent)?'Android phone':'phone'});S.pair=false;load()}catch(e){$('#pm').textContent=e.message}}}
async function load(){try{S.agents=await api('/api/agents');S.online=true;S.loaded=true;notify();if(!S.staged&&!S.dragging)render();if(S.open&&S.tab==='chat'&&!S.staged)loadThread()}catch(e){if(e.code===401)return pairForm();S.online=false;render()}}
let seen=null;
function notify(){const w=S.agents.filter(a=>a.status==='waiting').map(a=>a.sid),n=w.filter(x=>!(seen||[]).includes(x));
document.title=(w.length?'('+w.length+') ':'')+'xerm';
if(seen&&n.length){try{navigator.vibrate&&navigator.vibrate([120,60,120])}catch(e){}
const a=S.agents.find(x=>x.sid===n[0]);toast((a?a.project:'An agent')+' needs you');
try{if(window.Notification&&Notification.permission==='granted'&&document.hidden)new Notification((a?a.project:'An agent')+' needs you',{body:a&&(a.now||a.ask)||'',tag:'xerm-'+n[0]})}catch(e){}}
seen=w}
function askPerm(){try{if(window.isSecureContext&&window.Notification&&Notification.permission==='default')Notification.requestPermission()}catch(e){}}
async function doApprove(sid,cmd,el){buzz();try{await api('/api/approve',{sid,expect:cmd});toast('Approved');setTimeout(load,700)}catch(e){toast(e.message);if(el)resetSwipe(el)}}
function resetSwipe(el){el.classList.add('go');el.querySelector('.knob').style.transform='';el.querySelector('.fill').style.width='0';el.classList.remove('done');S.dragging=false}
let drag=null;
document.addEventListener('pointerdown',e=>{const k=e.target.closest('.knob');if(!k)return;const el=k.parentElement;drag={el,k,x:e.clientX,max:el.clientWidth-k.offsetWidth-8};S.dragging=true;el.classList.remove('go');k.setPointerCapture(e.pointerId);askPerm()});
document.addEventListener('pointermove',e=>{if(!drag)return;const d=Math.max(0,Math.min(drag.max,e.clientX-drag.x));drag.d=d;drag.k.style.transform='translateX('+d+'px)';drag.el.querySelector('.fill').style.width=(d+46)+'px'});
const endDrag=e=>{if(!drag)return;const {el,max,d}=drag;drag=null;if(d>=max*.8){el.classList.add('done','go');el.querySelector('.knob').style.transform='translateX('+max+'px)';el.querySelector('.hint').textContent='Approving…';doApprove(el.dataset.swipe,el.dataset.cmd,el).finally(()=>{S.dragging=false})}else resetSwipe(el)};
document.addEventListener('pointerup',endDrag);document.addEventListener('pointercancel',endDrag);
document.addEventListener('keydown',e=>{const s=e.target.closest&&e.target.closest('.swipe');if(s&&e.key==='Enter'){e.preventDefault();doApprove(s.dataset.swipe,s.dataset.cmd,s)}});
async function loadTasks(){try{S.tasks=await api('/api/tasks');if(S.view==='tasks'&&!document.activeElement.matches('textarea'))render()}catch(e){}}
function cur(){return S.agents.find(a=>a.sid===S.open)}
async function loadThread(){try{S.thread=await api('/api/thread?sid='+encodeURIComponent(S.open));if(S.tab==='chat'&&!S.staged)renderSheet(true)}catch(e){S.thread=[]}}
function renderSheet(keep){const a=cur();if(!a){closeSheet();return}const [t,c]=ST[a.status]||[a.status,''];
const tabs=['overview','chat','plan','files','method'],lab={overview:'Overview',chat:'Chat',plan:'Plan',files:'Files',method:'Method'};
let b='';
if(S.tab==='overview'){b=askBlock(a,true)+'<div class=kv style="margin-top:10px"><div><b>'+ago(a.age)+'</b><span>last move</span></div><div><b>'+(a.calls||0)+'</b><span>tool calls</span></div><div><b>'+(a.context?Math.round(a.context)+'%':'-')+'</b><span>context used</span></div><div><b>'+(a.cost?'$'+a.cost.toFixed(2):'-')+'</b><span>cost</span></div><div><b>'+E(a.mode||'-')+'</b><span>mode</span></div><div><b>'+E((a.model||'-').replace('claude-',''))+'</b><span>model</span></div></div>'+(a.now?'<div class=sec>Doing now</div><div class=card style="cursor:default">'+E(a.now)+'</div>':'')+(a.text?'<div class=sec>Last message</div><div class=card style="white-space:pre-wrap;overflow-wrap:anywhere">'+E(a.text)+'</div>':'')+'<div class=sec>Activity, last 12 hours</div><div class=card>'+spark(a.activity).replace('width:84','')+'</div>'}
if(S.tab==='chat'){b=S.thread.length?S.thread.map(x=>'<div class="msg '+E(x.role)+'">'+E(x.text||'')+((x.tools||[]).length?'<div class=chips>'+x.tools.map(t=>'<span class="chip t">'+E(t)+'</span>').join('')+'</div>':'')+'</div>').join(''):'<div class=empty>Loading the conversation…</div>'}
if(S.tab==='plan'){const p=a.tasks||[];b=p.length?p.map(x=>'<div class="step '+E(x.status)+'"><i></i><div>'+E(x.subject)+'</div></div>').join(''):'<div class=empty>This agent has no plan right now.</div>'}
if(S.tab==='files'){b=(a.files||[]).length?a.files.slice().reverse().map(f=>'<div class=file>'+E(f.replace(/^\/home\/[^/]+/,'~'))+'</div>').join(''):'<div class=empty>No files changed yet.</div>'}
if(S.tab==='method'){const ch=(o,p)=>Object.keys(o||{}).length?Object.entries(o).map(([k,v])=>'<span class=chip>'+E(k)+' ×'+v+'</span>').join(''):'<span class=note>none used</span>';b='<div class=sec>Skills</div><div class=chips>'+ch(a.skills)+'</div><div class=sec>MCP servers</div><div class=chips>'+ch(a.mcp)+'</div><div class=sec>Sub-agents</div><div class=chips>'+ch(a.sub_agents)+'</div>'+(a.account?'<div class=sec>Account</div><div class=chips><span class=chip>'+E(a.account)+'</span></div>':'')}
const keepTa=sheet.querySelector('textarea');if(keepTa)S.draft=keepTa.value;
sheet.innerHTML='<header><button class=back data-close aria-label=Back>‹</button><div style="min-width:0"><div class=name>'+E(a.project||a.agent)+'</div><div class=meta>'+E([a.branch&&('⑂ '+a.branch),a.agent].filter(Boolean).join(' · '))+'</div></div><span class="badge '+c+'" style="margin-left:auto">'+t+'</span></header><div class=tabs>'+tabs.map(k=>'<button data-tab="'+k+'" class="'+(S.tab===k?'on':'')+'">'+lab[k]+'</button>').join('')+'</div><div class=body id=body>'+b+'</div>'+composer(a);
const ta=sheet.querySelector('textarea');if(ta){ta.value=S.draft;ta.oninput=()=>{S.draft=ta.value;ta.style.height='auto';ta.style.height=Math.min(130,ta.scrollHeight)+'px'}}
if(S.tab==='chat'&&!keep){const bd=$('#body');bd.scrollTop=bd.scrollHeight;sheet.scrollTop=sheet.scrollHeight}}
function composer(a){if(S.staged)return '<div class=composer><div class=confirm>Send this to <b>'+E(a.project)+'</b>?<pre>'+E(S.staged.text)+'</pre><div class=btns><button class="btn p" data-yes>Send</button><button class=btn data-no>Cancel</button></div></div></div>';
const q=['Continue','Run the tests','Summarize what you did','Stop and wait for me'];return '<div class=composer><div class=quick>'+q.map(x=>'<button data-quick="'+E(x)+'">'+E(x)+'</button>').join('')+'</div><div class=in><textarea rows=1 placeholder="Tell this agent…" aria-label="Prompt"></textarea><button class="btn p" data-send style="flex:none;width:76px">Send</button></div></div>'}
function openSheet(sid){S.open=sid;S.tab='overview';S.thread=[];S.staged=null;S.draft='';sheet.setAttribute('aria-hidden','false');renderSheet();requestAnimationFrame(()=>sheet.classList.add('open'));history.pushState({s:1},'')}
function closeSheet(){S.open=null;S.staged=null;sheet.classList.remove('open');sheet.setAttribute('aria-hidden','true')}
addEventListener('popstate',()=>{if(S.open)closeSheet()});
async function stage(text){const a=cur();if(!a||!text.trim())return toast('Write something first');try{const r=await api('/api/prompt',{sid:a.sid,text:text.trim()});S.staged={id:r.id,text:text.trim()};renderSheet(true)}catch(e){toast(e.message)}}
document.addEventListener('click',async ev=>{const t=ev.target.closest('button,[data-open]');if(!t)return;const d=t.dataset;
try{
if(d.filter!==undefined){S.filter=S.filter===d.filter?'all':d.filter;return render()}
if(d.view){S.view=d.view;if(d.view==='tasks')loadTasks();return render()}
if(d.note!==undefined){const ta=document.getElementById('nt');if(!ta||!ta.value.trim())return toast('Write the note first');await api('/api/note',{text:ta.value,kind:document.getElementById('nk').value});ta.value='';toast('Saved');return}
if(d.open&&!ev.target.closest('[data-approve]')){return openSheet(d.open)}
askPerm();
if(d.close!==undefined){history.back();return}
if(d.tab){S.tab=d.tab;renderSheet();if(d.tab==='chat')loadThread();return}
if(d.quick){return stage(d.quick)}
if(d.send!==undefined){const ta=sheet.querySelector('textarea');return stage(ta?ta.value:'')}
if(d.yes!==undefined){buzz();const s=S.staged;S.staged=null;await api('/api/confirm',{id:s.id});S.draft='';toast('Sent');renderSheet();setTimeout(()=>{load();if(S.tab==='chat')loadThread()},1200);return}
if(d.no!==undefined){S.staged=null;renderSheet(true)}
}catch(e){S.staged=null;toast(e.message);if(S.open)renderSheet(true)}});
document.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.matches('[role=button]')){e.preventDefault();e.target.click()}});
load();setInterval(()=>{if(!document.hidden){load();if(S.view==='tasks')loadTasks()}},3000);
</script></body></html>`
