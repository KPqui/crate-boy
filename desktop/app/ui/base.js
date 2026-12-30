/* Crate Boy · base.js: size, sound, talking to the server, screens, pad and keys */
/* screens are redrawn from polls every few seconds: an unchanged redraw is skipped, so nothing jumps, flickers or loses focus */
(()=>{const D=Object.getOwnPropertyDescriptor(Element.prototype,"innerHTML");
  Object.defineProperty(Element.prototype,"innerHTML",{configurable:true,get(){return D.get.call(this)},
    set(v){v=String(v);if(this._cbH===v&&this._cbN===this.childNodes.length&&this.isConnected)return;D.set.call(this,v);this._cbH=v;this._cbN=this.childNodes.length}})})();
/* ======================================================= data */
const ENERGY="ALMHP", VIBE="WDIFUSCGQ@TY", ELEM="$XV§", ROLE="OBRE";
let SHORT={}, SYN={};   // from your private legend.json
const RARITY=["UNRATED","BIN IT","B-SIDE","CLUB SAFE","WEAPON","HOLY GRAIL"];
let S={}, LEG={}, sess=null, cur=0, view="home", checkKind="cards", checkData=null, lastLevel=null, sound=true;

const $=id=>document.getElementById(id);
/* ---- size modes, remembered; the window size is remembered too */
function setSize(z){if(z==="fs"){document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen().catch(()=>{});return}
  document.body.classList.remove("sz-s","sz-m","sz-l","sz-fit","sz-full");document.body.classList.add("sz-"+z);localStorage.cbSize=z;
  document.querySelectorAll("#sizes button").forEach(b=>b.classList.toggle("on",b.dataset.s===z))}
document.querySelectorAll("#sizes button").forEach(b=>b.onclick=()=>setSize(b.dataset.s));
setSize(localStorage.cbSize||"m");
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&document.body.classList.contains("sz-full")&&!document.fullscreenElement)setSize("m")});
let winT=null;window.addEventListener("resize",()=>{clearTimeout(winT);winT=setTimeout(()=>{if(document.fullscreenElement)return;
  fetch("/api/winsize",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({w:window.outerWidth,h:window.outerHeight})}).catch(()=>{})},1200)});
/* ---- Game Boy loading bar: page requests + background work (filing, Discogs, drop folder check) */
const LB={n:0,srv:null,tick:0,poll:null};
const _fetch=window.fetch.bind(window);
// background polls stay quiet: only things you asked for show LOADING (otherwise the bar twitches every few seconds)
const QUIET=["/api/state","/api/desk","/api/link","/api/wishes","/api/inbox","/api/card","/api/busy","/api/go","/api/back","/api/gear","/api/play/couch","/api/pool"];
window.fetch=async(u,o)=>{const quiet=typeof u==="string"&&(u.includes("/audio")||(QUIET.some(q=>u===q||u.startsWith(q+"?"))&&!(o&&o.method==="POST")));
  if(!quiet){if(!LB.n++)LB.since=Date.now()}
  try{return await _fetch(u,o)}finally{if(!quiet){LB.n--;lbDraw()}}};
function lbState(){const S=LB.srv||{},I=S.intake||{},K=S.lookup||{},G=S.gear||{};
  if(G.busy)return{t:`${G.step||"BRINGING IN"} ${G.total?Math.round(100*G.done/G.total):0}%`,f:G.total?G.done/G.total:null};
  if(S.card&&S.card.busy)return{t:`${S.card.step||"CLEARING CARD"}`,f:S.card.total?S.card.done/S.card.total:null};
  if(S.go&&S.go.running)return{t:`GO · TRACK-ID · ${S.go.left} LEFT`,f:null};
  if(I.busy||I.queue){const tot=I.done+I.queue+1;return{t:`FILING ${I.done+1}/${tot} · ${I.now||""}`,f:(I.done+.5)/tot}}
  if(K.busy)return{t:`DISCOGS ${K.done}/${K.total}`,f:K.total?K.done/K.total:0};
  if(S.arrived)return{t:"CHECKING DROP FOLDER",f:null};
  if(LB.n>0&&Date.now()-LB.since>400)return{t:"LOADING",f:null};   // quick answers never flash the bar
  return null}
function lbDraw(){const st=lbState(),el=$("lb");if(!el)return;
  $("lb-idle").style.display=st?"none":"";el.style.display=st?"flex":"none";if(!st)return;
  const N=20;let on;
  if(st.f===null){const p=LB.tick%(N+3);on=k=>k>=p-3&&k<p}else{const m=Math.round(st.f*N);on=k=>k<m||(k===m&&LB.tick%2)}
  $("lb-t").textContent=st.t;$("lb-cells").innerHTML=Array.from({length:N},(_,k)=>`<i class="${on(k)?"on":""}"></i>`).join("")}
setInterval(()=>{LB.tick++;if(lbState()||LB.n||$("lb").style.display!=="none")lbDraw()},160);
async function lbPoll(){try{LB.srv=await _fetch("/api/busy").then(r=>r.json())}catch(e){}
  lbDraw();const S=LB.srv||{};const active=(S.go||{}).running||(S.intake||{}).busy||(S.intake||{}).queue||(S.lookup||{}).busy||S.arrived||(S.gear||{}).busy||(S.card||{}).busy;
  LB.poll=setTimeout(lbPoll,active?1500:6000)}
lbPoll();
async function api(url,body){
  const o=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
  const r=await fetch(url,o); const j=await r.json().catch(()=>({}));
  if(!r.ok||j.error){toast(j.error||("Error "+r.status));throw new Error(j.error)}
  return j;
}
function toast(t,ms=2600){const e=$("toast");e.textContent=t;e.style.display="block";clearTimeout(e._t);e._t=setTimeout(()=>e.style.display="none",ms)}
function esc(s){return String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
/* tabs too wide for the window: the mouse wheel (and shift + wheel) scrolls them sideways; the open tab stays in view */
$("tabs").addEventListener("wheel",e=>{const t=$("tabs");if(t.scrollWidth<=t.clientWidth)return;e.preventDefault();t.scrollLeft+=Math.abs(e.deltaX)>Math.abs(e.deltaY)?e.deltaX:e.deltaY},{passive:false});
document.querySelectorAll(".tab").forEach(b=>b.addEventListener("click",()=>b.scrollIntoView({block:"nearest",inline:"nearest"})));
/* ======================================================= sound */
let ac=null;
function beep(seq){ if(!sound)return; try{ac=ac||new AudioContext();let t=ac.currentTime;
  for(const [f,d,type] of seq){const o=ac.createOscillator(),g=ac.createGain();o.type=type||"square";o.frequency.value=f;
   g.gain.setValueAtTime(.06,t);g.gain.exponentialRampToValueAtTime(.001,t+d);o.connect(g);g.connect(ac.destination);o.start(t);o.stop(t+d);t+=d*.9}}catch(e){}}
const SFX={keep:[[660,.07],[990,.1]],skip:[[330,.07],[220,.1]],tick:[[1200,.03]],pend:[[520,.07],[520,.07]],
  lvl:[[523,.1],[659,.1],[784,.1],[1047,.25]],burn:[[392,.08],[523,.08],[659,.08],[784,.2]]};
function toggleSound(){sound=!sound;$("snd-l").textContent=sound?"SOUND ON":"SOUND OFF";api("/api/settings",{sound}).catch(()=>{});beep(SFX.tick)}

/* ======================================================= tabs / views */
function show(v){view=v;document.querySelectorAll(".tab").forEach(b=>b.classList.toggle("on",b.dataset.v===v));
  document.querySelectorAll(".view").forEach(e=>e.classList.toggle("on",e.id==="v-"+v));
  if(v==="home"){bkLoad();poolLoad();hlLoad()}
  $("ab-a").textContent=v==="play"?"SEND":"KEEP";$("ab-b").textContent=v==="play"?"NEXT":"SKIP";
  if(v==="play")player();
  if(v==="rate"){dkSetupKey="";pollDesk();loadInbox();rateShow()}
  if(v==="sets"){goLoad();loadFuse();plLoad()}
  if(v==="albums")alShow();
  if(v==="gear"){pollLink();loadWishes()}}
$("tabs").addEventListener("click",e=>{const b=e.target.closest(".tab");if(b){beep(SFX.tick);show(b.dataset.v)}});
const ORDER=["home","play","rate","sets","albums"];

/* ======================================================= polling */
async function poll(){
  try{S=await api("/api/state");}catch(e){$("led").classList.remove("on");return}
  const bad=[...S.damaged.map(f=>`${f} is damaged. Crate Boy stopped using it and keeps it as it is`),...(S.stopped&&!S.damaged.length?[S.stopped]:[]),...(S.backup.error?["Backup: "+S.backup.error]:[])];
  $("trouble").style.display=bad.length?"":"none";
  $("trouble").innerHTML=bad.map(x=>`<div>⚠ ${esc(x)}.</div>`).join("")+(S.damaged.length?`<div>${S.backup.last?`Last good copy: crateboy-${esc(S.backup.last)}.zip in ${esc(S.backup.dir)}. To repair it: close Crate Boy, open that zip and copy the same file over the damaged one in ${esc(S.backup.data)}`:"There is no backup yet"}.</div>`:"");
  if(S.stopped){$("led").classList.remove("on");$("ver").textContent="v"+S.version;return}
  $("bkline").textContent=S.backup.last?`Backup: ${S.backup.last} · ${S.backup.n} day${S.backup.n===1?"":"s"} kept`:"No backup yet";
  $("led").classList.add("on"); LEG=S.legend||{}; SHORT=S.short||{}; SYN=S.syn||{};
  $("ver").textContent="v"+(S.version||"?");
  if(lastLevel===null){lastLevel=S.xp.level;sound=S.settings.sound!==false;$("snd-l").textContent=sound?"SOUND ON":"SOUND OFF"}
  if(S.xp.level>lastLevel){lastLevel=S.xp.level;levelUp()}
  LK=S.link;renderHud();renderCrate();renderRate();renderDig();renderLink();rateNews();if(view==="home"&&Date.now()-(BK.at||0)>5000){bkLoad();poolLoad()}
}
function renderHud(){const x=S.xp;$("hud").innerHTML=`LV ${x.level} · ${x.title}<br>XP ${x.xp} · TODAY ${x.today}`;
  $("p-title").textContent=x.title;$("p-lvl").textContent="LV "+x.level+"  ·  "+x.into+"/"+x.need+" TO NEXT";
  $("p-bar").style.width=(100*x.into/x.need)+"%";$("p-xp").textContent=x.xp;$("p-today").textContent=x.today;$("p-streak").textContent=x.streak+(x.streak===1?" DAY":" DAYS")}
function pct(a,b){return b?Math.round(100*a/b):0}
/* ======================================================= level up */
function levelUp(){$("lvl-name").textContent="LV "+S.xp.level+" · "+S.xp.title;$("lvlup").classList.add("on");beep(SFX.lvl)}
$("lvlup").onclick=()=>$("lvlup").classList.remove("on");

/* ======================================================= pad + keys */
function pad(k){
  if($("lvlup").classList.contains("on")){$("lvlup").classList.remove("on");return}
  if(k==="select"){show(ORDER[(ORDER.indexOf(view)+1)%ORDER.length]);beep(SFX.tick);return}
  if(k==="start"){show("home");beep(SFX.tick);return}
  if(view==="play"&&(k==="a"||k==="b")&&$("rp")._on){const w=$("rp").contentWindow;return k==="a"?w.tpSend():w.pcNext()}
  if(rating()){if(k==="left")move(-1);if(k==="right")move(1);if(k==="a")setStatus("keep");if(k==="b")setStatus("skip");
    if(k==="up")setStars(Math.min(5,(card().rating||0)+1));if(k==="down")setStars(Math.max(0,(card().rating||0)-1));return}
  const v=document.querySelector(".view.on");if(k==="up")v.scrollBy(0,-120);if(k==="down")v.scrollBy(0,120);
  if(k==="left")show(ORDER[(ORDER.indexOf(view)+ORDER.length-1)%ORDER.length]);if(k==="right")show(ORDER[(ORDER.indexOf(view)+1)%ORDER.length]);
}
addEventListener("keydown",e=>{
  if(e.target.matches("input,textarea,select"))return;
  if($("lvlup").classList.contains("on")){$("lvlup").classList.remove("on");return}
  if(!rating())return;
  const k=e.key,c=card();
  if(k==="ArrowLeft")return move(-1);if(k==="ArrowRight")return move(1);
  if(k==="Enter")return setStatus("keep");if(k==="Delete")return setStatus("skip");
  if(/^[0-5]$/.test(k)&&!e.shiftKey){c.rating=+k;beep(SFX.tick);dirty();return renderSort()}
  const L=k.length===1?k.toUpperCase():"";
  if(!L)return;
  if(ENERGY.includes(L)){const i=c.tags.energy.findIndex(x=>x[0]===L);
    if(i<0)c.tags.energy.push([L,e.shiftKey&&L==="P"?"+":""]);else c.tags.energy.splice(i,1);}
  else{const g=VIBE.includes(L)?"vibe":ELEM.includes(L)?"elem":ROLE.includes(L)?"role":null;if(!g)return;
    const d=c.tags[g];const strong=e.shiftKey&&L!=="@"&&L!=="$";
    if(strong)d[L]=d[L]==="!"?"":"!";else if(L in d)delete d[L];else d[L]=""}
  e.preventDefault();beep(SFX.tick);dirty();renderSort()});
