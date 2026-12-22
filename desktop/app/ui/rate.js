/* Crate Boy · rate.js: the cards, the mic, tidying */
/* ======================================================= sort */
const isNew=c=>c.status==="new"&&!c.exported, rating=()=>view==="rate"&&checkKind==="cards"&&!!card();
/* how many cards need a look, in all sessions together (tracks you do not own yet wait silently) */
const openCards=()=>(S.sessions||[]).filter(s=>s.id!=="pending").reduce((a,s)=>a+s.n-s.done,0);
async function openSession(id){if(sess)await saveNow(sess);const got=await api("/api/session?id="+encodeURIComponent(id));sess=got;
  cur=Math.max(0,sess.cards.findIndex(isNew));checkKind="cards";view==="rate"?rateShow():show("rate")}
/* CARDS, or one of the lists of tracks to tidy */
function rateShow(){const c=checkKind==="cards";setSeg("seg-check",checkKind);$("rate-cards").style.display=c?"":"none";$("rate-check").style.display=c?"none":"";
  if(!c)return loadCheck();
  if(!sess||sess.id==="pile"&&!sess.cards.some(isNew)&&openCards())return openSession("pile");
  renderSort()}
/* cards that came in while you were looking at the pile */
function rateNews(){const n=openCards();$("t-rate").textContent=n||"";
  const more=sess&&sess.id==="pile"?n-sess.cards.filter(isNew).length:0;
  $("more-new").style.display=more>0&&!(sess._d&&sess._d.size)?"":"none";$("more-new").textContent=`${more} MORE ▶`;
  if(view==="rate"&&checkKind==="cards"&&sess&&!sess.cards.length&&more>0)openSession("pile")}
function renderSessPick(){const ses=S.sessions||[];
  $("sess-pick").innerHTML=`<option value="pile" ${sess&&sess.id==="pile"?"selected":""}>ALL OPEN CARDS (${openCards()})</option>`+ses.map(s=>`<option value="${s.id}" ${sess&&s.id===sess.id?"selected":""}>${esc(s.name)} (${s.done}/${s.n})</option>`).join("")}
$("sess-pick").onchange=e=>openSession(e.target.value);
function card(){return sess&&sess.cards[cur]}
function fmtTags(t){const p=[];const both=t.ejoin==="+"||t.ejoin==="&";
  if(t.energy.length)p.push((both?[...t.energy].sort((a,b)=>ENERGY.indexOf(a[0])-ENERGY.indexOf(b[0])):t.energy).map(([c,m])=>c+m).join(both?"&":"-"));
  for(const [g,o] of [["vibe",VIBE],["elem",ELEM],["role",ROLE]]){const d=t[g];const s=[...o].filter(c=>c in d).map(c=>c+d[c]);if(s.length)p.push(s.join("-"))}
  return p.join(" / ")}
function starSvg(on){const c=on?"var(--g0)":"none";return `<svg viewBox="0 0 9 9" shape-rendering="crispEdges"><path d="M4 0h1v2h1v1h3v1h-1v1h-1v2h1v2h-1v-1h-1v-1h-1v1h-1v1h-1v1h-1v-2h1v-2h-1v-1h-1v-1h3v-1h1z" fill="${c}" stroke="var(--g0)" stroke-width=".6"/></svg>`}
function renderSort(){
  const c=card(),one=sess&&sess.id!=="pile";renderSessPick();
  $("sess-acts").innerHTML=one?`<button class="btn sm" onclick="copyClaude()" title="Copies everything you said here plus your legend. Paste it into the Claude chat.">COPY FOR CLAUDE</button>
    <button class="btn sm" onclick="openModal('m-claude')">PASTE FROM CLAUDE</button><button class="btn sm" onclick="delSession(sess.id)">DELETE THIS LIST</button>`:`<span class="muted" style="font-size:16px">Pick one day or recording on the left: then you can hand it to Claude or delete it here.</span>`;
  $("sort-empty").style.display=c?"none":"";$("sort-main").style.display=c?"":"none";
  if(!c){$("card-pos").textContent="";$("sort-empty").innerHTML=`<b>Nothing needs you here.</b><br><span class="muted">Ratings and notes that are certain go to Rekordbox by themselves. Only the unclear ones stop here.</span>`;return}
  const auto=sess.cards.filter(x=>x.auto&&x.status==="keep"&&!x.exported).length;
  const open_=sess.cards.filter(x=>x.status==="new"&&!x.exported).length;
  $("draft-banner").textContent=auto?`${auto} card(s) found for sure and kept automatically. ${open_?open_+" need you (track not sure or no stars).":"Nothing left to check: they are on their way, see HOME."}`:"";
  $("card-pos").textContent=`CARD ${cur+1}/${sess.cards.length}${sess.total>sess.cards.length?" OF "+sess.total:""}${c.of?" · "+c.of.toUpperCase():""}${c.exported?" · BURNED":""}${c.auto&&c.status==="keep"?" · AUTO-KEPT":""}${c.source==="claude"?" · BY CLAUDE":c.source==="draft"?" · DRAFT":""}`;
  $("dots").innerHTML=sess.cards.map((x,i)=>`<div class="dot ${x.status} ${x.exported?"exp":""} ${i===cur?"cur":""}" title="${esc(x.title||x.text.slice(0,40))}" onclick="go(${i})"></div>`).join("");
  // sleeve
  const m=c.match; const r=c.rating??(m?m.rating:0);
  $("sleeve").className="sleeve"+(c.status==="keep"?" spin":"")+(r===5?" holo":"");
  $("cover").innerHTML=m?`<b>${esc(m.name)}</b><div style="font-size:17px">${esc(m.artist)}<br><span class="muted">${esc(m.album)}</span></div><div class="mono" style="font-size:7px">${esc(m.bpm?Math.round(m.bpm)+" BPM":"")} ${esc(m.key||"")}</div>`
    :`<b>${esc(c.title||"???")}</b><div style="font-size:17px">${esc(c.artist||"")}</div><div class="mono" style="font-size:7px">NOT IN CRATE?</div>`;
  let mb="";
  if(m){mb=`<div class="mono" style="font-size:7px;margin-bottom:4px">IN YOUR CRATE NOW</div>
    <div style="font-size:17px">★ ${m.rating||"–"} · ${esc(m.comment||"(no comment)")}<br><span class="muted">${esc(m.genre||"(no genre)")}</span></div>
    <button class="btn sm" style="margin-top:6px" onclick="unmatch()">WRONG TRACK?</button>`;}
  else{mb=`<input id="find" style="width:100%" value="${esc(c.title||"")}" placeholder="search your crate">
    <div class="list" id="cands" style="margin-top:6px;gap:4px">${(c.cands||[]).map((k,i)=>candHtml(k,i)).join("")||'<span class="muted" style="font-size:17px">No match yet. Search, or mark PENDING if you don\'t own it yet.</span>'}</div>`}
  $("matchbox").innerHTML=mb;
  if(!m){const f=$("find");let tt=null;f.oninput=()=>{c.title=f.value;clearTimeout(tt);tt=setTimeout(()=>search(f.value),250);dirty()};}
  $("flags").innerHTML=`<span class="flag ${(c.flags||[]).includes("grid")?"on":""}" onclick="toggleFlag('grid')" title="You mentioned fixing the beat grid: the track goes into a 'fix grid' playlist on import">GRID FIX</span>`;
  $("said").innerHTML=(c.note?`<div class="inv" style="padding:2px 6px;margin-bottom:4px;font-size:17px">${c.source==="claude"?"CLAUDE":"NOTE"}: ${esc(c.note)}</div>`:"")+((c.said&&c.said.length)?c.said.map(([t,x])=>`<span class="mono" style="font-size:7px">${esc(t)}</span> ${hilite(x,c)}`).join("<br>"):`<span class="mono" style="font-size:7px">${esc(c.t||"")}</span> ${hilite(c.text,c)}`);
  // stars
  let sh="";for(let i=1;i<=5;i++)sh+=`<button class="star" onclick="setStars(${i})">${starSvg((c.rating||0)>=i)}</button>`;
  sh+=`<span class="rar">${c.rating==null?"(unchanged)":RARITY[c.rating]}</span><button class="btn sm" style="margin-left:10px" onclick="setStars(null)">KEEP OLD</button>`;
  $("stars").innerHTML=sh;
  // energy
  $("energy-add").innerHTML=[...ENERGY].map(l=>chip(l,"","addE('"+l+"')")).join("");
  $("ej-arc").classList.toggle("on",(c.tags.ejoin||"-")==="-");$("ej-both").classList.toggle("on",c.tags.ejoin==="+"||c.tags.ejoin==="&");
  $("energy-seq").innerHTML=c.tags.energy.map(([l,mo],i)=>`<div class="chip on" onclick="cycE(${i})" title="${esc(LEG[l]||"")}">${esc(l+mo)}</div>`).join("")||'<span class="muted" style="font-size:17px">no energy yet</span>';
  for(const [g,o] of [["vibe",VIBE],["elem",ELEM],["role",ROLE]])
    $(g).innerHTML=[...o].map(l=>{const st=c.tags[g][l];return chip(l,st===undefined?"":st==="!"?"strong":"on",`cyc('${g}','${l}')`)}).join("");
  $("tagline").textContent=fmtTags(c.tags)||"(no tags = comment unchanged)";
  $("genre").value=c.genre_spec||"";
  genrePrev();
}
/* highlight the words that turn into letters / stars, and show whether the card has them */
let SYNRE=null,SYNKEY="";
function synRe(){const keys=Object.keys(SYN||{}).filter(k=>SYN[k]);const key=keys.length+"";if(key!==SYNKEY){SYNKEY=key;
  SYNRE=keys.length?new RegExp("\\b("+keys.sort((a,b)=>b.length-a.length).map(k=>k.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")).join("|")+")\\b","gi"):null}return SYNRE}
function hasLetter(c,L){if(ENERGY.includes(L))return c.tags.energy.some(e=>e[0]===L);const g=VIBE.includes(L)?"vibe":ELEM.includes(L)?"elem":"role";return L in c.tags[g]}
function hilite(text,c){
  const re=synRe(); let out="",last=0; const t=String(text||"");
  const marks=[];
  if(re){re.lastIndex=0;let m;while((m=re.exec(t))){const L=SYN[m[1].toLowerCase()];if(L)marks.push([m.index,m.index+m[0].length,L])}}
  const sr=/\b(zero|one|two|three|four|five|[0-5])[\s-]*stars?\b/gi;let m2;while((m2=sr.exec(t)))marks.push([m2.index,m2.index+m2[0].length,"★"]);
  marks.sort((a,b)=>a[0]-b[0]);
  for(const [a,b,L] of marks){if(a<last)continue;out+=esc(t.slice(last,a));
    const cls=L==="★"?"st":(hasLetter(c,L)?"":"miss");
    out+=`<mark class="hl ${cls}" ${L!=="★"?`onclick="hlToggle('${L}')"`:""} title="${L==="★"?"rating":esc(LEG[L]||"")}">${esc(t.slice(a,b))}<sup>${esc(L)}</sup></mark>`;last=b}
  return out+esc(t.slice(last))}
function hlToggle(L){const c=card();if(ENERGY.includes(L)){const i=c.tags.energy.findIndex(e=>e[0]===L);if(i<0)c.tags.energy.push([L,""]);else c.tags.energy.splice(i,1)}
  else{const g=VIBE.includes(L)?"vibe":ELEM.includes(L)?"elem":"role";if(L in c.tags[g])delete c.tags[g][L];else c.tags[g][L]=""}
  beep(SFX.tick);dirty();renderSort()}
function toggleFlag(f){const c=card();c.flags=c.flags||[];const i=c.flags.indexOf(f);if(i<0)c.flags.push(f);else c.flags.splice(i,1);beep(SFX.tick);dirty();renderSort()}
function chip(l,cls,on){return `<div class="chip ${cls}" onclick="${on}" title="${esc(LEG[l]||"")}">${esc(l)}<small>${esc(SHORT[l]||"")}</small></div>`}
function candHtml(k,i){return `<div class="cand" onclick="pick(${i})"><span class="sc">${Math.round(k.score*100)}</span><span class="nm" style="flex:1">${esc(k.artist)} – ${esc(k.name)}<br><span class="muted" style="font-size:15px">${esc(k.album)} · ★${k.rating||"–"}</span></span></div>`}
async function search(q){const c=card();c.cands=await api("/api/search?q="+encodeURIComponent(q));
  $("cands").innerHTML=c.cands.map((k,i)=>candHtml(k,i)).join("")||'<span class="muted" style="font-size:17px">Nothing found.</span>'}
function pick(i){const c=card();c.match=c.cands[i];beep(SFX.tick);dirty();renderSort()}
function unmatch(){const c=card();c.match=null;dirty();renderSort();search(c.title||"")}
function go(i){cur=i;beep(SFX.tick);renderSort()}
function move(d){if(!sess)return;cur=(cur+d+sess.cards.length)%sess.cards.length;beep(SFX.tick);renderSort()}
function setStars(n){const c=card();c.rating=(n!==null&&c.rating===n&&n===1)?0:n;beep(SFX.tick);dirty();renderSort()}
function addE(l){const c=card();if(c.tags.energy.some(x=>x[0]===l))return;c.tags.energy.push([l,""]);beep(SFX.tick);dirty();renderSort()}
function cycE(i){const c=card(),e=c.tags.energy[i];const n={"":"+","+":"?","?":null}[e[1]];
  if(n===null||n===undefined)c.tags.energy.splice(i,1);else e[1]=n;beep(SFX.tick);dirty();renderSort()}
function setJoin(j){card().tags.ejoin=j;beep(SFX.tick);dirty();renderSort()}
function cyc(g,l){const d=card().tags[g];if(!(l in d))d[l]="";else if(d[l]==="")d[l]="!";else delete d[l];beep(SFX.tick);dirty();renderSort()}
$("genre").oninput=()=>{card().genre_spec=$("genre").value;genrePrev();dirty()};
function applyGenre(cur,spec){spec=(spec||"").trim();if(!spec)return cur||"";if(!"+-".includes(spec[0]))return spec;
  let g=(cur||"").split(",").map(x=>x.trim()).filter(Boolean);const n=s=>s.toLowerCase().replace(/[^\w ]/g," ").replace(/\s+/g," ").trim();
  for(const op of spec.split(";").map(x=>x.trim()).filter(Boolean)){const nm=op.slice(1).trim();
    if(op[0]==="-")g=g.filter(x=>n(x)!==n(nm)&&!n(x).split(" ").includes(n(nm)));else if(!g.some(x=>n(x)===n(nm)))g.push(nm)}
  return g.join(", ")}
function genrePrev(){const c=card(),m=c.match;$("genre-prev").textContent=m?`now: ${m.genre||"–"}  →  ${applyGenre(m.genre,c.genre_spec)||"–"}`:(c.genre_spec?"applied when the track is matched":"")}
function setStatus(st){const c=card();if(!c)return;
  if(st==="keep"&&!c.match){toast("No track matched: search for it, or press PENDING.");beep(SFX.skip);return}
  c.status=st;beep(st==="keep"?SFX.keep:st==="skip"?SFX.skip:SFX.pend);dirty();
  const nx=sess.cards.findIndex((x,i)=>i>cur&&x.status==="new"&&!x.exported);
  if(nx>=0)cur=nx;else if(sess.id==="pile"&&!sess.cards.some(isNew)){toast("All looked at. The kept ones are on their way: see HOME.");saveNow(sess).then(poll).then(()=>openSession("pile"));return}
  else if(cur<sess.cards.length-1)cur++;else toast("End of the list. The kept ones are on their way: see HOME.");
  renderSort()}
function dirty(){const s=sess;(s._d=s._d||new Set()).add(card());clearTimeout(s._t);s._t=setTimeout(()=>saveNow(s).then(poll),400)}
/* saves what you changed; from the pile only those cards, each goes back into its own session */
async function saveNow(s){clearTimeout(s._t);const ch=[...(s._d||[])];if(!ch.length)return;s._d.clear();
  try{await api("/api/session/save",{session:{...s,_d:undefined,_t:undefined,cards:s.id==="pile"?ch:s.cards}})}catch(e){ch.forEach(c=>s._d.add(c))}}
async function copyClaude(){const j=await api("/api/prompt?id="+encodeURIComponent(sess.id));
  try{await navigator.clipboard.writeText(j.text);toast("Copied. Paste it into the Claude chat.")}
  catch(e){$("claude-in").value=j.text;openModal("m-claude");toast("Copy the text from the box manually.")}}
async function pasteClaude(){const r=await api("/api/session/claude",{id:sess.id,text:$("claude-in").value});
  sess=r.session;cur=0;closeModal("m-claude");$("claude-in").value="";toast(r.rebuilt?`${r.updated} tracks from Claude`:`${r.updated} cards updated by Claude`);beep(SFX.keep);renderSort()}
function openModal(id){$(id).classList.add("on")}function closeModal(id){$(id).classList.remove("on")}
/* ======================================================= check */
document.querySelectorAll("#seg-check button").forEach(b=>b.onclick=()=>{checkKind=b.dataset.v;beep(SFX.tick);rateShow()});
async function loadCheck(){checkData=await api("/api/check");renderCheck()}
function renderCheck(){
  if(!checkData||!checkData.stats){$("chk-list").innerHTML='<div class="box">Load your collection first.</div>';return}
  const items=checkData.issues.filter(i=>i.kind===checkKind);
  const help={format:"Tags with typos or letters out of legend order. QUEUE FIXES rewrites them in clean form (rating and genre untouched). They disappear from this list after you import and export your collection again.",
    incomplete:"Tagged, but missing energy or vibe letters. MAKE CARDS opens them as cards, so you can finish them by clicking.",
    junk:"Comments that aren't your tags (ripper emails, download sites, old stuff), grouped by text. Tick a group, QUEUE FIXES empties them all. Your own notes like \"delete\" are NOT in here (see YOUR NOTES).",
    note:"Your own notes (delete, deletable, delete?…). Crate Boy never clears these. MAKE CARDS opens them if you want to deal with them."}[checkKind];
  $("chk-help").textContent=help+` (${items.length})`;
  $("chk-fix").style.display=checkKind==="incomplete"||checkKind==="note"?"none":"";
  if(checkKind==="junk"){const G={};items.forEach(i=>{const k=(i.comment||"").trim();(G[k]=G[k]||[]).push(i)});
    const gs=Object.entries(G).sort((a,b)=>b[1].length-a[1].length);
    $("chk-list").innerHTML=gs.length?`<table><tr><th></th><th>COMMENT</th><th>TRACKS</th><th>FOR EXAMPLE</th></tr>${gs.map(([k,v],n)=>`<tr>
      <td><input type="checkbox" class="ck" data-g="${n}"></td><td>${esc(k)}</td><td><b>${v.length}</b></td><td class="muted">${v.slice(0,2).map(i=>esc(i.artist+" – "+i.name)).join("<br>")}</td></tr>`).join("")}</table>`:'<div class="box">Clean. Nothing here.</div>';
    $("chk-list")._groups=gs.map(g=>g[1]);$("chk-list")._items=items;return}
  $("chk-list")._groups=null;
  $("chk-list").innerHTML=items.length?`<table><tr><th></th><th>TRACK</th><th>NOW</th>${checkKind==="incomplete"?"":"<th>AFTER</th>"}</tr>${items.slice(0,1500).map((i,n)=>`<tr>
    <td><input type="checkbox" class="ck" data-i="${n}"></td><td>${esc(i.artist)} – ${esc(i.name)}</td><td>${esc(i.comment)}</td>
    ${checkKind==="incomplete"?"":`<td><b>${esc(i.fixed||"(empty)")}</b></td>`}</tr>`).join("")}</table>`:'<div class="box">Clean. Nothing here.</div>';
  $("chk-list")._items=items}
function checkAll(v){document.querySelectorAll(".ck").forEach(c=>c.checked=v)}
function picked(){const it=$("chk-list")._items||[],G=$("chk-list")._groups;
  if(G)return [...document.querySelectorAll(".ck:checked")].flatMap(c=>G[+c.dataset.g]);
  return [...document.querySelectorAll(".ck:checked")].map(c=>it[+c.dataset.i])}
async function checkFix(){const p=picked();if(!p.length)return toast("Tick some rows first.");
  await api("/api/fixes",{add:p.map(i=>({trackid:i.trackid,comment:i.fixed||""}))});
  toast(`${p.length} fixes queued. They go along with your next import (see HOME).`);beep(SFX.keep)}
async function checkToCards(){const p=picked();if(!p.length)return toast("Tick some rows first.");
  const s=await api("/api/session/from_tracks",{trackids:p.map(i=>i.trackid),name:"Crate "+checkKind+" "+new Date().toLocaleDateString()});beep(SFX.keep);openSession(s.id)}

/* ======================================================= desk */
let DK=null, dkSetupKey="", dkCapture=false;
async function pollDesk(){try{DK=await api("/api/desk")}catch(e){return}renderDesk()}
function renderDesk(){
  if(!DK)return;
  // setup box: only re-render when something structural changed (keeps the dropdown usable)
  const {gain_db,...cfgNoGain}=DK.cfg||{};
  const key=JSON.stringify([DK.available,DK.on,cfgNoGain,DK.install,DK.capture,DK.devices.length,DK.why]);
  if(key!==dkSetupKey&&!(document.activeElement&&["desk-dev","desk-gain"].includes(document.activeElement.id))){
    dkSetupKey=key;let h="";
    if(!DK.available){
      h=`<p style="margin:0 0 10px">The desk mic needs two small extra parts (audio input + key listener). One click, about a minute.</p>
      <button class="btn dark" ${DK.install==="installing"?"disabled":""} onclick="deskInstall()">${DK.install==="installing"?"INSTALLING…":"INSTALL MIC PARTS"}</button>
      ${DK.install&&DK.install!=="installing"?`<p>${esc(DK.install)}</p>`:""}`;
    }else{
      const devs=DK.devices||[];
      h=`<div class="mono" style="font-size:8px;margin-bottom:4px">INPUT</div>
      <select id="desk-dev" style="width:100%" ${DK.on?"disabled":""}>${devs.map(d=>`<option value="${d.index}" ${d.index==DK.cfg.device?"selected":""}>${esc(d.name)} · ${esc(d.api)}</option>`).join("")}</select>
      <div style="margin:10px 0">CHANNEL&nbsp; <span class="seg" id="desk-ch">${[1,2].map(c=>`<button data-v="${c}" class="${(DK.cfg.channel||1)==c?"on":""}" ${DK.on?"disabled":""} onclick="deskCh(${c})">${c}</button>`).join("")}</span></div>
      <div style="margin:10px 0">BOOST&nbsp; <input type="range" id="desk-gain" min="0" max="40" step="1" value="${DK.cfg.gain_db||0}" style="width:150px;vertical-align:middle;border:none;padding:0" oninput="deskGain(this.value)"> <b id="desk-gain-v">+${DK.cfg.gain_db||0} dB</b></div>
      <div style="margin:10px 0">TALK KEY&nbsp; <span class="pill" style="font-size:10px">${esc((DK.cfg.key||"ctrl_r").toUpperCase())}</span>
        <button class="btn sm" onclick="deskKey()" ${DK.on?"":"disabled"}>${DK.capture?"PRESS A KEY…":"CHANGE"}</button></div>
      ${DK.on?`<p class="muted" style="margin:4px 0">To pick another input: SWITCH OFF first.</p>`:""}
      <button class="btn ${DK.on?"":"dark"}" onclick="deskPower()">${DK.on?"SWITCH OFF":"SWITCH ON"}</button>
      <button class="btn sm" onclick="deskRestart()" title="Re-scan audio devices and reconnect (after sleep, USB re-plug, interface restart)">RESTART MIC</button>
      ${DK.err?`<p style="color:var(--berry)">${esc(DK.err)}</p>`:""}
      ${DK.why?`<p class="muted">${esc(DK.why)}</p>`:""}`;
    }
    $("desk-setup").innerHTML=h;
  }
  if($("desk-legend").dataset.n!==String(Object.keys(LEG).length)){
    $("desk-legend").dataset.n=String(Object.keys(LEG).length);
    $("desk-legend").innerHTML=Object.keys(LEG).length?`<div class="dl">${[["ENERGY",ENERGY],["VIBE",VIBE],["ELEMENTS",ELEM],["ROLE",ROLE]].map(([g,o])=>
      `<h4>${g}</h4>`+[...o].map(c=>`<div class="l"><b>${esc(c)}</b><span>${esc(LEG[c]||"")}</span></div>`).join("")).join("")}
      <p>- from … to … · &amp; both at once · + stronger · ! very (rare)</p></div>`:'<span class="muted">Your legend shows up here once the phone is connected (SETTINGS).</span>';}
    const key2=(DK.cfg.key||"ctrl_r").toUpperCase().replace("_R"," RIGHT").replace("_L"," LEFT");
  $("desk-lamp").textContent=!DK.on?"OFF":DK.rec?"● REC":"READY";
  $("desk-big").style.background=DK.rec?"var(--berry)":"";
  $("desk-hint").innerHTML=!DK.available?"Install the desk parts first.":!DK.on?"Switch the mic on.":DK.capture?"Press the key you want to use…":`HOLD <b>${esc(key2)}</b> AND TALK · let go when done`;
  const db=DK.level>0?20*Math.log10(DK.level):-90;$("desk-meter").style.width=Math.max(0,Math.min(100,(db+60)/60*100))+"%";
  $("desk-db").textContent=DK.on?`LEVEL ${DK.rms_db>-100?DK.rms_db:"–∞"} dB · PEAK ${DK.peak_db>-100?DK.peak_db:"–∞"} dB`:"";
  $("desk-warn").textContent=!DK.on?"":DK.peak>0.97?"CLIPPING: TURN BOOST OR GAIN DOWN":db<-58?"NO SIGNAL? PRESS RESTART MIC (MIC SETUP) · CHECK INPUT 1, 48V, GAIN":(DK.rec&&DK.peak_db<-30)?"QUIET: TURN UP BOOST (CLIPS GET LEVELLED BEFORE TRANSCRIBING ANYWAY)":"";
  $("desk-busy").textContent=DK.busy?`· writing down ${DK.busy} note${DK.busy>1?"s":""}…`:"";
  if(DK.inbox_n!==dkInboxN){dkInboxN=DK.inbox_n;loadInbox()}
  if(dkCapture&&!DK.capture){dkCapture=false;toast("Talk key set: "+key2);beep(SFX.keep)}
}
async function deskRestart(){beep(SFX.tick);toast("Reconnecting the mic…");
  try{DK=await api("/api/desk/start",{refresh:true});toast("Mic reconnected")}catch(e){toast("Mic: "+e.message,6000)}
  dkSetupKey="";renderDesk()}
async function deskInstall(){await api("/api/desk/install",{});toast("Installing… keep the window open.");pollDesk()}
async function deskPower(){beep(SFX.tick);
  if(DK.on){DK=await api("/api/desk/stop",{});}
  else{const dev=$("desk-dev")?+$("desk-dev").value:DK.cfg.device;
    DK=await api("/api/desk/start",{device:dev,channel:DK.cfg.channel||1,key:DK.cfg.key||"ctrl_r"});toast("Desk mic on. It keeps listening for the key even when this window is closed.",4000)}
  dkSetupKey="";renderDesk()}
document.addEventListener("change",e=>{if(e.target.id==="desk-dev"&&DK){DK.cfg.device=+e.target.value}});
function deskCh(c){DK.cfg.channel=c;dkSetupKey="";renderDesk()}
async function deskKey(){await api("/api/desk/key",{});dkCapture=true;pollDesk()}
let dkInboxN=-1, IB=[], ibSel=new Set(), ibLastLen=-1, gainT=null;
function deskGain(v){$("desk-gain-v").textContent="+"+v+" dB";DK.cfg.gain_db=+v;clearTimeout(gainT);gainT=setTimeout(()=>api("/api/desk/gain",{gain_db:+v}),150)}
async function loadInbox(){IB=await api("/api/inbox");renderInbox()}
function today(){const d=new Date();return d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0")}
function renderInbox(){
  if(!IB.length){$("inbox").innerHTML='<span class="muted" style="font-size:16px">No notes yet.</span>';return}
  let h="",day="";
  for(const i of IB.slice().reverse()){
    if(i.day!==day){day=i.day;h+=`<div class="day">${day===today()?"TODAY":day.split("-").reverse().join(".")}</div>`}
    const tag=i.src==="phone"?"📱":i.src==="tap"?"✎":"";
    const lb=i.label||(i.text||"").split(" ").slice(0,6).join(" ")+"…";
    h+=`<div class="item ${ibOpen.has(i.id)?"open":""}" style="${i.used?"opacity:.5":""}">
      <input type="checkbox" ${ibSel.has(i.id)?"checked":""} onchange="ibToggle('${i.id}',this.checked)" style="width:16px;height:16px;margin-top:1px">
      <span class="ni" onclick="ibUnfold('${i.id}')" title="Click to see what you said"><span class="lb">${tag} ${esc(lb)}</span>
        <span class="tx"><span class="mono" style="font-size:6px">${esc(i.t.slice(0,5))}${i.used?" · SORTED":""}</span> ${esc(i.text)}
        <br><a href="#" onclick="event.stopPropagation();inEdit('${i.id}');return false">edit</a>${i.wav?` · <a href="#" onclick="event.stopPropagation();inPlay('${esc(i.wav)}','${i.src||""}');return false">play</a>`:""}</span></span></div>`}
  $("inbox").innerHTML=h}
let ibOpen=new Set();
function ibUnfold(id){ibOpen.has(id)?ibOpen.delete(id):ibOpen.add(id);renderInbox()}
function ibToggle(id,on){on?ibSel.add(id):ibSel.delete(id)}
function inSel(m){ibSel=new Set(IB.filter(i=>m==="today"?i.day===today():m==="unused"?!i.used:false).map(i=>i.id));renderInbox();beep(SFX.tick)}
let ibAudio=null;function inPlay(w,src){if(ibAudio)ibAudio.pause();ibAudio=new Audio("/api/clip?name="+encodeURIComponent(w)+(src?"&src="+src:""));ibAudio.play().catch(()=>toast("Can't play this clip."))}
async function inEdit(id){const i=IB.find(x=>x.id===id);const t=prompt("Fix the text of this note:",i.text);if(t===null||t.trim()===i.text)return;
  await api("/api/inbox/edit",{id,text:t});loadInbox()}
async function inDelete(){if(!ibSel.size)return toast("Tick some notes first.");if(!confirm(`Delete ${ibSel.size} note(s) and their audio?`))return;
  await api("/api/inbox/delete",{ids:[...ibSel]});ibSel.clear();beep(SFX.skip);loadInbox()}
async function inSession(){if(!ibSel.size)return toast("Tick some notes first (TODAY selects today's).");
  const s=await api("/api/inbox/session",{ids:IB.filter(i=>ibSel.has(i.id)).map(i=>i.id)});ibSel.clear();beep(SFX.keep);
  toast("Session made. Only the cards that are not sure wait for you.",3500);loadInbox();openSession(s.id)}
setInterval(()=>{if(view==="rate"||(DK&&DK.rec))pollDesk()},300);
setInterval(()=>{if(view!=="rate")pollDesk()},5000);
/* ======================================================= LIVE RATING: the phone's couch page on RATE while a set plays */
let LR={hide:false};
function lrPlace(){if(view==="sets")LR.hide=false;const A=$("pl-audio"),on=!!(PLY.set&&A&&A.currentTime>0)&&view==="rate"&&!LR.hide;
  let box=$("lr");if(!box){box=document.createElement("div");box.id="lr";
    box.innerHTML=`<div class="lrh"><span>🎧 LIVE RATING · WHAT IS PLAYING NOW</span><button onclick="LR.hide=true;lrPlace()">HIDE</button></div><iframe title="live rating"></iframe>`}
  if(on){const v=$("v-"+view);if(box.parentNode!==v)v.prepend(box);const f=box.querySelector("iframe");if(!f.src)f.src="/couch/?in=1"}
  box.classList.toggle("on",on)}
setInterval(lrPlace,1000);
