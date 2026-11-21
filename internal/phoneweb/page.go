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

const pageHTML = `<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><meta name=color-scheme content="dark"><title>xerm</title>
<style nonce=NONCE>
:root{--bg:#0f1216;--panel:#151a20;--line:#262e38;--text:#e7ecf2;--dim:#9aa7b6;--accent:#6ea8ff;--warn:#f0b54a;--ok:#4fc48f}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.45 system-ui,sans-serif;padding:14px 14px 40px;max-width:640px;margin:auto}
h1{font-size:20px;margin:6px 0 2px}p.sub{margin:0 0 14px;color:var(--dim);font-size:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px;margin:12px 0}
.card h2{font-size:17px;margin:0 0 4px;display:flex;justify-content:space-between;gap:8px}.tag{font-size:13px;font-weight:600}
.needs{color:var(--warn)}.working{color:var(--accent)}.done{color:var(--ok)}.idle{color:var(--dim)}
.now{color:var(--dim);font-size:14px;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:10px;font-size:13px;margin:8px 0}
textarea,input{width:100%;background:var(--bg);color:var(--text);border:1px solid var(--line);border-radius:10px;padding:12px;font:inherit}
button{min-height:46px;padding:0 18px;border-radius:10px;border:1px solid var(--line);background:var(--panel);color:var(--text);font:inherit;font-weight:600}
button.p{background:var(--accent);border-color:var(--accent);color:#08101a}button.w{background:var(--warn);border-color:var(--warn);color:#201400}
.row{display:flex;gap:10px;margin-top:10px}.row>*{flex:1}.msg{color:var(--dim);font-size:14px;min-height:20px;margin-top:8px}details{margin-top:8px;color:var(--dim)}
</style></head><body><h1>xerm</h1><p class=sub id=sub>Connecting…</p><div id=app></div>
<script nonce=NONCE>
const $=s=>document.querySelector(s),app=$('#app');let staged=null,timer=null;
const H={'Content-Type':'application/json','X-Xerm':'1'};
const api=(p,b)=>fetch(p,b===undefined?{}:{method:'POST',headers:H,body:JSON.stringify(b)}).then(async r=>{const j=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(new Error(j.error||r.status),{code:r.status});return j});
const E=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LAB={waiting:['Needs you','needs'],working:['Working','working'],done:['Done','done'],idle:['Idle','idle'],stale:['Quiet','idle']};
function pairForm(){clearInterval(timer);$('#sub').textContent='Pair this phone';app.innerHTML='<div class=card><p>On the computer run <b>xerm phone pair</b> and type the 8-digit code here.</p><input id=code inputmode=numeric autocomplete=off maxlength=8 placeholder="12345678"><div class=row><button class=p id=go>Pair</button></div><div class=msg id=m></div></div>';
$('#go').onclick=async()=>{try{await api('/api/pair',{code:$('#code').value,label:navigator.userAgent.includes('Android')?'Android phone':'phone'});start()}catch(e){$('#m').textContent=e.message}}}
function card(a){const [t,c]=LAB[a.status]||[a.status,'idle'];let h='<div class=card data-sid="'+E(a.sid)+'"><h2><span>'+E(a.project||a.agent)+'</span><span class="tag '+c+'">'+t+'</span></h2><div class=now>'+E(a.now||a.ask||'')+'</div>';
if(a.prompt){h+='<pre>'+E(a.prompt.tool)+'\n'+E(a.prompt.command)+'</pre>'+(a.prompt.destructive?'<div class=msg>This one can delete or overwrite things. Approve it at the computer.</div>':'<div class=row><button class=w data-a=approve data-c="'+E(a.prompt.command)+'">Approve</button></div>')}
if(a.text)h+='<details><summary>Last message</summary><pre>'+E(a.text)+'</pre></details>';
h+='<textarea rows=2 placeholder="Tell this agent…" data-t></textarea><div class=row><button class=p data-a=send>Review &amp; send</button></div><div class=msg data-m></div></div>';return h}
async function load(){try{const list=await api('/api/agents');if(staged)return;const act=list.filter(a=>a.status!=='done'||a.age<3600);const need=list.filter(a=>a.status==='waiting').length;
$('#sub').textContent=need?need+(need>1?' agents need you':' agent needs you'):(list.filter(a=>a.status==='working').length+' working');
app.innerHTML=list.length?list.map(card).join(''):'<div class=card>No agents are running.</div>'}catch(e){if(e.code===401)pairForm();else $('#sub').textContent='Cannot reach xerm: '+e.message}}
app.onclick=async ev=>{const b=ev.target.closest('button');if(!b)return;const c=b.closest('.card'),sid=c&&c.dataset.sid,m=c&&c.querySelector('[data-m]')||{};
try{if(b.dataset.a==='approve'){m.textContent='Approving…';await api('/api/approve',{sid,expect:b.dataset.c});m.textContent='Approved';setTimeout(load,800)}
else if(b.dataset.a==='send'){const t=c.querySelector('[data-t]').value.trim();if(!t){m.textContent='Write something first';return}const r=await api('/api/prompt',{sid,text:t});staged=r.id;
c.querySelector('[data-m]').innerHTML='Send this to <b>'+E(c.querySelector('h2 span').textContent)+'</b>?<pre>'+E(t)+'</pre><div class=row><button class=p data-a=yes>Send</button><button data-a=no>Cancel</button></div>'}
else if(b.dataset.a==='yes'){await api('/api/confirm',{id:staged});staged=null;m.textContent='Sent';setTimeout(load,1200)}
else if(b.dataset.a==='no'){staged=null;load()}}catch(e){staged=null;m.textContent=e.message}};
function start(){load();clearInterval(timer);timer=setInterval(()=>{if(!document.hidden)load()},3000)}start();
</script></body></html>`
