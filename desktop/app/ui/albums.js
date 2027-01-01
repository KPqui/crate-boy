/* Crate Boy · albums.js: dig list and filing new albums */
let alTab="file";
function alShow(){setSeg("seg-al",alTab);$("al-file").style.display=alTab==="file"?"":"none";$("al-dig").style.display=alTab==="dig"?"":"none";alTab==="file"?loadIntake():loadWants()}
document.querySelectorAll("#seg-al button").forEach(b=>b.onclick=()=>{alTab=b.dataset.v;beep(SFX.tick);alShow()});
/* ======================================================= wants (digging list) */
let W=null,wF="dig",wLimit=150,wPoll=null;
async function loadWants(force){
  if(W&&!force){renderWants();return}
  const r=await fetch("/api/wants");W=await r.json().catch(()=>({albums:[],error:"Could not load the dig list"}));renderWants()}
function wHeard(a){return a.tracks.length}
// priority: independent DJs (a b2b night counts once) > one DJ playing it in several sets > several tracks of the release
// heard > heard in a club (pocket) > most recent night
// + artists you already rate 4-5 stars in your collection (right after independent DJs), sure IDs before shaky ones
// DEEP DIG: a release 5+ years old that still got played more than once (several DJs, or one DJ in several sets)
function wAge(a){const y=parseInt(a.year)||0;return y?new Date().getFullYear()-y:0}
function deep(a){const f=a.found||{};return wAge(a)>=5&&Math.max(f.indep||0,f.repeat||0)>=2}
function plays(a){const f=a.found||{},d=deep(a);return [f.indep||0,d?1:0,(a.love||0)>=2?1:0,f.repeat||0,f.n||0,d?wAge(a):0,a.love||0,f.sure||0,f.club||0,f.last||0]}
function byPlays(x,y){const a=plays(x),b=plays(y);for(let i=0;i<a.length;i++)if(b[i]!==a[i])return b[i]-a[i];return 0}
function playedTxt(f){if(!f||!(f.djs||[]).length)return"";const dj=f.djs.filter(d=>d!=="my sets");
  return " · <b>played by "+esc(dj.join(", ")||f.djs.join(", "))+"</b>"+(f.indep>1?` · ${f.indep} independent DJs`:"")+(f.repeat_dj?` · ${esc(f.repeat_dj)} ${f.repeat}×`:"")+((f.recs||[]).length>1?` · ${f.recs.length} sets`:"")+(f.n>1?` · ${f.n} tracks`:"")}
function wLinks(a){const q=encodeURIComponent(a.q);
  return `<a class="btn sm" target="_blank" href="https://bandcamp.com/search?q=${q}&item_type=a">BANDCAMP</a>`+
    `<a class="btn sm" target="_blank" href="https://www.discogs.com/search/?q=${q}&type=all">DISCOGS</a>`+
    (a.url?`<a class="btn sm" target="_blank" href="${esc(a.url)}">${a.src==="trackid"?"SHAZAM":a.src==="discogs"?"THIS RELEASE":"TIDAL"}</a>`:"")}
let wDJ=new Set();function wToggleDJ(d){d===""?wDJ.clear():wDJ.has(d)?wDJ.delete(d):wDJ.add(d);renderWants()}
function renderWants(){
  if(!W)return;
  const L=$("w-list");
  if(W.error&&!W.albums.length){L.innerHTML=`<div class="box">${esc(W.error)}<br><span class="muted">Export your TIDAL playlist with albums from Pocket Track-ID, or drop that file into the IN folder.</span></div>`;$("w-sum").textContent="";$("w-more").style.display="none";return}
  const A=W.albums,c={dig:0,part:0,got:0,have:0,maybe:0};A.forEach(a=>c[a.status]=(c[a.status]||0)+1);
  const LK=W.lookup||{};clearTimeout(wPoll);if((LK.busy||W.arrived_busy)&&view==="albums"&&alTab==="dig")wPoll=setTimeout(()=>loadWants(true),W.arrived_busy?3000:8000);
  $("w-sum").innerHTML=`${A.length} RELEASES · ${c.dig} TO DIG · ${c.part} PART OWNED · ${c.got} GOT (NOT IMPORTED) · ${c.have} IN CRATE · ${c.maybe} MAYBE<br><span class="muted">${esc(W.source)} ${esc(W.updated||"")} · checked against ${esc(W.collection||"no collection")}</span>`+
    (W.arrived_busy?`<br><b>📥 Checking your drop folder for wants you already got…</b>`:"")+(LK.busy?`<br><b>🔎 Finding the releases of your Track-ID tracks on Discogs: ${LK.done}/${LK.total}…</b>`:"")+
    (!W.has_discogs&&A.some(a=>a.src==="trackid")?`<br><span class="muted">Add your Discogs token under FILE NEW ALBUMS → FOLDERS so the Track-ID tracks get their release names.</span>`:"");
  const q=$("w-q").value.trim().toLowerCase();
  let rows=A.filter(a=>(({dig:["dig","part"],got:["got","have"]})[wF]||[wF]).includes(a.status)&&(!q||(a.album+" "+a.artist+" "+a.tracks.map(t=>t.artist+" "+t.title).join(" ")).toLowerCase().includes(q)));
  const dc={};rows.forEach(a=>((a.found||{}).djs||[]).forEach(d=>dc[d]=(dc[d]||0)+1));[...wDJ].forEach(d=>{if(!dc[d])wDJ.delete(d)});
  $("w-dj").innerHTML=Object.keys(dc).length?`<b>PLAYED BY</b><button class="${wDJ.size?"":"on"}" onclick="wToggleDJ('')">ANY</button>`+Object.entries(dc).sort((x,y)=>y[1]-x[1]||x[0].localeCompare(y[0])).map(([d,n])=>`<button class="${wDJ.has(d)?"on":""}" onclick='wToggleDJ(${JSON.stringify(d).replace(/'/g,"&#39;")})'>${esc(d)} ${n}</button>`).join(""):"";
  if(wDJ.size)rows=rows.filter(a=>((a.found||{}).djs||[]).some(d=>wDJ.has(d)));
  rows=rows.slice().sort((x,y)=>byPlays(x,y)||x.first-y.first);
  const lbl={dig:"TO DIG",part:"PART",got:"GOT",have:"IN CRATE",maybe:"MAYBE"};
  L.innerHTML=rows.slice(0,wLimit).map(a=>{const i=A.indexOf(a);
    return `<div class="wa ${a.status}">
      <div><div class="t"><b>${esc(a.album)}</b></div>
        <div class="m">${esc(a.artist)}${a.year?" · "+esc(a.year):""}${a.type?" · "+esc(a.type.toLowerCase()):""}${a.label?" · "+esc(a.label):""}${a.format?" · "+esc(a.format):""}${(a.weak_recs||[]).length?" · <b>Shazam caught it once in: "+esc(a.weak_recs.slice(0,3).join(", "))+"</b>":""}${a.ntracks?" · "+esc(a.ntracks)+" tracks":""} · heard ${wHeard(a)}${playedTxt(a.found)}${deep(a)?` · <b>⛏ DEEP DIG: ${wAge(a)} years old, still played</b>`:""}${a.love?` · <b>♥ ${a.love} of your 4-5★ by ${esc(a.love_artist)}</b>`:""}${a.owned?" · own "+a.owned:""}${a.in_coll?" · "+a.in_coll+" in crate":""}${a.arrived?` · <b>📥 ${esc(a.arrived.where)}: ${a.arrived.files}${a.ntracks?"/"+esc(a.ntracks):""} files${a.arrived.complete?" ✓":""}</b>`:a.got_on&&a.status==="got"?" · got "+esc(a.got_on):""}</div></div>
      <div class="acts"><span class="st ${a.status}">${lbl[a.status]}</span>${wLinks(a)}
        <button class="btn sm" onclick="wCopy(${i})">COPY</button>
        <button class="btn tick" title="Got it (bought / downloaded)" onclick="wTick(${i})" ${a.status==="have"?"disabled":""}>✓</button></div>
      <details ontoggle="if(this.open)wWhy(${i},this)"><summary>📥 already got it? where Crate Boy looked</summary><div class="why">checking…</div></details>
      <details><summary>tracks you heard</summary>${a.tracks.map(t=>`${t.own==="yes"?"■":t.own?"◩":"□"} ${esc(t.artist)} – ${esc(t.title)}${t.coll?` <span class="muted">(crate: ${esc(t.coll)}${t.stars?" "+"★".repeat(t.stars):""})</span>`:""}`).join("<br>")}</details>
    </div>`}).join("")||`<div class="box">Nothing here.</div>`;
  $("w-more").style.display=rows.length>wLimit?"":"none"}
async function wWhy(i,el){const a=W.albums[i],box=el.querySelector(".why");
  const r=await fetch("/api/wants/why?key="+encodeURIComponent(a.key)).then(x=>x.json()).catch(()=>({error:"no answer"}));
  if(r.error){box.textContent=r.error;return}
  const need=r.ntracks?`needs ${r.ntracks} different tracks`:"track count unknown, so never ticked by itself";
  box.innerHTML=(r.candidates.length?r.candidates.map(c=>`<div>• <b>${esc(c.folder||c.album)}</b> (${esc(c.where)}) · album tag "${esc(c.album)}" · ${c.different} different tracks${r.ntracks?" of "+esc(r.ntracks):""} · ${c.heard_found}/${r.heard} heard tracks found · name match ${Math.round(c.name_match*100)}%</div>`).join("")
    :`Nothing like it in ${esc(r.drop||"the drop folder")} or in what was filed from here.`)+
    `<div class="muted">Auto-GOT ${need}. If you know it's complete, press ✓.</div>`}
async function wTick(i){const a=W.albums[i];const got=a.status!=="got";
  await api("/api/wants/tick",{key:a.key,got});beep(got?SFX.keep:SFX.skip);
  a.status=got?"got":(a.owned||a.in_coll?"part":"dig");a.got_on=got?new Date().toLocaleDateString("sv"):"";renderWants();
  toast(got?"Scratched off: "+a.album:"Back on the list: "+a.album)}
async function wCopy(i){const a=W.albums[i];try{await navigator.clipboard.writeText(a.q);toast("Copied: "+a.q)}catch(e){toast(a.q,5000)}}
$("w-f").addEventListener("click",e=>{const b=e.target.closest("button");if(!b)return;wF=b.dataset.v;wLimit=150;[...$("w-f").children].forEach(x=>x.classList.toggle("on",x===b));renderWants()});

/* ======================================================= intake */
let IT=null,iFocus=-1,iTimer=null,iLimit=60,iF="todo";
function iSetF(v){iRemember();iF=v;document.querySelectorAll("#i-flt button").forEach(b=>b.classList.toggle("on",b.dataset.v===v));renderIntake()}
async function loadIntake(fresh){
  iRemember();const r=await fetch("/api/intake"+(fresh===true?"?fresh=1":""));const j=await r.json().catch(()=>null);if(!j||j.error)return toast("Could not read the new albums: "+(j?j.error:"no answer"),6000);IT=j;renderIntake()}
let iKeep=(()=>{try{return JSON.parse(localStorage.cbIKeep||"{}")}catch(e){return{}}})();   // ticks + genres survive filters, MORE and restarts
function iRemember(){(IT?._shown||[]).forEach((a,i)=>{const g=$("i-g"+i);if(g)iKeep[a.path]={g:g.value,f:$("i-f"+i).value,c:$("i-c"+i).checked}});
  if(IT?.albums){const live=new Set(IT.albums.map(a=>a.path));for(const k in iKeep)if(!live.has(k))delete iKeep[k]}
  try{localStorage.cbIKeep=JSON.stringify(iKeep)}catch(e){}}
let iDJ=new Set(),iOrd="prio";
function iSetOrd(v){iRemember();iOrd=v;document.querySelectorAll("#i-ord button").forEach(b=>b.classList.toggle("on",b.dataset.v===v));renderIntake()}
function iKind(a){const k=(a.found||{}).kinds||[];return k.includes("pocket")?"club":(a.pocket||k.includes("web"))?"web":a.new?"new":"old"}
function iPass(a,f){return f==="all"||(f==="later"?a.mark==="later":!a.mark)}
function iToggleDJ(d){iRemember();d===""?iDJ.clear():iDJ.has(d)?iDJ.delete(d):iDJ.add(d);renderIntake()}
function iGroupClick(g){const i=iFocus;if(i<0||!$("i-f"+i))return toast("Click an album row first");$("i-f"+i).value=g;beep(SFX.tick)}
function iSetFocus(i){iFocus=i;document.querySelectorAll(".ia").forEach((r,k)=>r.classList.toggle("focus",k===i));iPanel()}
function iPanel(){const a=IT._shown?.[iFocus];const cur=a&&$("i-g"+iFocus)?$("i-g"+iFocus).value.split(",").map(x=>x.trim().toLowerCase()):[];
  $("i-for").textContent=a?"FOR: "+a.album+" · "+a.artist:"click an album row, then genres";
  $("i-chips").innerHTML=(IT.groups||[]).map(g=>`<div class="ipg"><h4 onclick='iGroupClick(${JSON.stringify(g.folder).replace(/'/g,"&#39;")})' title="click: file the album in this folder"><span>${esc(g.folder)}</span><small>${g.love?"★"+g.love:""}</small></h4>
    <div class="w">${g.words.map(w=>`<button class="${cur.includes(w.toLowerCase())?"in":""}" onclick="iChip(this.textContent);iPanel()">${esc(w)}</button>`).join("")}</div></div>`).join("")||`<div class="ipg"><h4>YOUR GENRE WORDS</h4><div class="w">`+(IT.words||[]).map(w=>`<button class="${cur.includes(w.toLowerCase())?"in":""}" onclick="iChip(this.textContent);iPanel()">${esc(w)}</button>`).join("")+`</div></div>`}
function renderIntake(){
  const P=IT.paths||{};
  if(!$("i-drop").matches(":focus")){$("i-drop").value=P.drop||"";$("i-flac").value=P.flac||"";$("i-mp3").value=P.mp3||P.mp3_guess||""}
  const ready=P.drop&&P.flac&&P.mp3;$("i-setup").open=!ready;$("i-dt-s").textContent=IT.has_discogs?"saved ✓":"none yet";
  const opts=f=>`<option value="">genre folder…</option>`+(IT.folders||[]).map(x=>`<option ${x===f?"selected":""}>${esc(x)}</option>`).join("");
  const base=IT.albums.filter(a=>iPass(a,iF));
  // DJs who played tracks from the albums in this view
  const dc={};base.forEach(a=>((a.found||{}).djs||[]).forEach(d=>dc[d]=(dc[d]||0)+1));
  [...iDJ].forEach(d=>{if(!dc[d])iDJ.delete(d)});
  const djs=Object.entries(dc).sort((x,y)=>y[1]-x[1]||x[0].localeCompare(y[0]));
  $("i-dj").innerHTML=djs.length?`<b>PLAYED BY</b><button class="${iDJ.size?"":"on"}" onclick="iToggleDJ('')">ANY</button>`+djs.map(([d,n])=>`<button class="${iDJ.has(d)?"on":""}" onclick='iToggleDJ(${JSON.stringify(d).replace(/'/g,"&#39;")})'>${esc(d)} ${n}</button>`).join(""):"";
  let list=iDJ.size?base.filter(a=>((a.found||{}).djs||[]).some(d=>iDJ.has(d))):base;
  if(iOrd==="played")list=list.slice().sort((x,y)=>byPlays(x,y)||(x.prio??3)-(y.prio??3));
  const cnt=f=>IT.albums.filter(a=>iPass(a,f)).length;
  const L={todo:"TO DO",later:"LATER",all:"ALL"};
  $("i-flt").querySelectorAll("button").forEach(b=>b.textContent=`${L[b.dataset.v]} (${cnt(b.dataset.v)})`);
  if(localStorage.cbTidy==="0")$("i-tidy").checked=false;if(localStorage.cbWeb==="0")$("i-web").checked=false;
  const badges=a=>{const f=a.found||{},k=f.kinds||[];let h="";
    if(a.mark)h+=`<span class="mkb">${a.mark==="later"?"LATER":"DISCARD?"}</span>`;
    if(k.includes("pocket"))h+=`<span class="bdg club" title="${esc((f.recs||[]).join(" · "))}">CLUB</span>`;
    if(k.includes("web")||(a.pocket&&!k.includes("pocket")))h+=`<span class="bdg" title="${esc((f.recs||[]).join(" · ")||("heard: "+(a.pocket?.heard||[]).join(" · ")))}">WEB SET</span>`;
    if(k.includes("mine"))h+=`<span class="bdg old">MY SET</span>`;
    h+=a.new?`<span class="bdg new">NEW ${esc((a.added||"").slice(0,7))}</span>`:`<span class="bdg old" title="files from ${esc(a.filedate||"?")}">${esc((a.added||"").slice(0,4))}</span>`;
    return h};
  const dupHtml=a=>{const d=a.dup;if(!d)return"";const fold=w=>w.replace(/[\\/]+$/,"").split(/[\\/]/).slice(-2).join(" / ");
    const line=(x,place)=>x?`<div class="${x.strong?"dup":"why"}">${x.strong?"⚠ DOUBLE? ":""}${x.n} of ${x.of} track${x.of===1?"":"s"} already ${place}: <span title="${esc(x.where)}">${esc(fold(x.where))}</span>${x.better?" · the library has no lossless copy, this one is better":""}</div>`:"";
    return line(d.lib,"in the library")+line(d.new,"in NEW MUSIC")};
  IT._dup=dupHtml;
  const dc2=IT.dupcheck||{},nd=IT.albums.filter(a=>a.dup&&((a.dup.lib||{}).strong||(a.dup.new||{}).strong)).length;
  $("i-dup").textContent=!ready?"":dc2.busy?"Looking for doubles in your library…":dc2.error?"⚠ The check for doubles failed: "+dc2.error:nd?`⚠ ${nd} may be doubles`:"No doubles found";
  $("i-list").innerHTML=!ready?`<div class="box">Set your three folders above first.</div>`:
    (list.length?list.slice(0,iLimit).map((a,i)=>`<div class="ia ${a.queued?"q":""} ${iKind(a)==="club"&&!a.mark?"pk":""} ${a.mark?"mk-"+a.mark:""}" onclick="if(!event.target.closest('button,select'))iSetFocus(${i})">
      <input type="checkbox" id="i-c${i}" ${a.queued?"disabled":""}>
      <div><div style="font-size:22px">${badges(a)}${esc(a.album)}</div>
        <div class="why">${esc(a.artist)}${playedTxt(a.found)}</div>
        ${dupHtml(a)}
        <div class="why">${a.rel.includes("/")||a.rel.includes("\\")?"in "+esc(a.rel.replace(/[\\/][^\\/]*$/,""))+" · ":""}${a.files} ${esc(a.kinds.join("/"))} · ${a.size_mb} MB${a.queued?" · IN QUEUE":""}</div>
        <div style="margin-top:4px"><button class="btn sm" onclick="ipOpen(${i})" title="listen here: jump through spots of each track">▶ LISTEN</button>
        <button class="btn sm" onclick="iMark(${i},'later')" title="push back: leaves TO DO">${a.mark==="later"?"UN-LATER":"LATER"}</button>
        <button class="btn sm" onclick="iMark(${i},'discard')" title="only a mark: nothing is deleted or moved">${a.mark==="discard"?"KEEP":"DISCARD?"}</button></div></div>
      <div><input type="text" id="i-g${i}" value="${esc(a.sug.genre)}" placeholder="e.g. Dub, Soft Breaks" onfocus="iSetFocus(${i})" oninput="iAutoFolder(${i});$('i-c${i}').checked=!!this.value.trim();iPanel()">
        <div class="why">${a.sug.why?(a.sug.genre?"my guess: ":"")+esc(a.sug.why):"no guess: pick genres on the right or look it up"}</div>
        <div class="webt" id="i-w${i}">${iWebHtml(a,i)}</div></div>
      <select id="i-f${i}">${opts(a.sug.folder)}</select></div>`).join(""):`<div class="box">${iF!=="todo"||iDJ.size?"Nothing in this view.":"No new albums in "+esc(P.drop)+". Drop album folders there and press RESCAN."}</div>`);
  $("i-head").style.display=ready&&list.length?"":"none";
  IT._shown=list.slice(0,iLimit);
  IT._shown.forEach((a,i)=>{const k=iKeep[a.path];if(k&&!a.queued&&$("i-g"+i)){$("i-g"+i).value=k.g;$("i-f"+i).value=k.f;$("i-c"+i).checked=k.c}});
  $("i-more").style.display=list.length>iLimit?"":"none";
  $("i-count").textContent=ready?`${list.length} shown · ${IT.albums.filter(a=>!a.mark).length} to do`:"";
  if(iFocus>=IT._shown.length)iFocus=-1;iSetFocus(iFocus);if(ready)iWebAuto();
  const J=IT.job||{};
  $("i-job").style.display=J.busy||J.done?.length||J.errors?.length?"block":"none";
  $("i-job").innerHTML=(J.busy?`WORKING: ${esc((J.now||"").split(/[\\/]/).pop())} · ${esc(J.step)}${IT.queue?" · "+IT.queue+" waiting":""}<br>`:"")+
    (J.done?.length?`✓ filed: ${J.done.map(esc).join(", ")}<br>`:"")+(J.errors?.length?`✗ stopped, original untouched: ${J.errors.map(esc).join("<br>")}`:"");
  const todo=(IT.log||[]).map((e,k)=>[e,k]).filter(([e])=>!e.rb),done=(IT.log||[]).map((e,k)=>[e,k]).filter(([e])=>e.rb);
  const byF={};todo.forEach(([e])=>(byF[e.folder]=byF[e.folder]||[]).push(e.t));
  const X=IT.export||{},inx=e=>e.inxml===undefined?"":e.inxml>=e.files?`<span class="bdg new" title="found in ${esc(X.name||"")}">✓ ALL ${e.files} IN YOUR EXPORT</span>`:e.inxml?`<span class="mkb">ONLY ${e.inxml}/${e.files} IN EXPORT</span>`:`<span class="bdg old">NOT IN EXPORT</span>`;
  const sure=todo.filter(([e])=>e.inxml!==undefined&&e.inxml>=e.files).map(([e])=>e.t);
  $("i-log").innerHTML=(todo.length?`<div style="margin-bottom:6px"><b>${todo.length} still to bring into Rekordbox</b> <button class="btn sm" onclick="iInRb(null)" title="tick them all off: only this list changes">ALL IN REKORDBOX ✓</button>`+
      (X.date?` <span class="muted">checked against your collection export from ${esc(X.date)}</span>`+(sure.length?` <button class="btn sm" onclick='iInRbTs(${JSON.stringify(sure)})'>TICK OFF THE ${sure.length} FOUND IN THE EXPORT</button>`:""):"")+`</div>`+
      `<div class="box" style="margin-bottom:8px"><b>GENRE FOLDERS TO DRAG IN</b> <span class="muted">(drag the whole folder onto its playlist, skip duplicates)</span>`+
      Object.entries(byF).sort((x,y)=>x[0].localeCompare(y[0])).map(([f,ts])=>`<div style="margin-top:4px">📁 <b>${esc(f)}</b> · ${ts.length} new album(s) <button class="btn sm" onclick='iShowFolder(${JSON.stringify(f).replace(/'/g,"&#39;")})'>OPEN FOLDER</button> <button class="btn sm" onclick='iInRbTs(${JSON.stringify(ts).replace(/'/g,"&#39;")})'>FOLDER DONE ✓</button></div>`).join("")+`</div>`
    :`<div class="muted" style="margin-bottom:6px">Nothing waiting for Rekordbox.</div>`)+
    todo.map(([e,k])=>`<div id="i-l${k}">${inx(e)} ${esc(e.t)} · ${esc(e.src.split(/[\\/]/).pop())} → ${esc(e.folder)} · ${esc(e.genre)} · ${e.files} files <button class="btn sm" onclick="iShow(${k})" title="opens the MP3 album in Explorer: drag it onto Collection in Rekordbox">SHOW MP3</button> <button class="btn sm" onclick="iInRb(${k})" title="it's in Rekordbox now: scratch it off this list">IN REKORDBOX ✓</button> <button class="btn sm" onclick="iUndo(${k})">UNDO</button></div>`).join("")+
    (done.length?`<details style="margin-top:8px"><summary style="cursor:pointer" class="muted">${done.length} recently ticked off (in Rekordbox)</summary>`+
      done.map(([e,k])=>`<div class="muted">✓ ${esc(e.rb)} · ${esc(e.src.split(/[\\/]/).pop())} → ${esc(e.folder)} <button class="btn sm" onclick="iShow(${k})">SHOW MP3</button> <button class="btn sm" onclick="iInRb(${k},false)" title="put it back on the to-do list">NOT YET</button></div>`).join("")+`</details>`:"");
  clearTimeout(iTimer);const again=()=>{if(view!=="albums"||alTab!=="file")return;if(!J.busy&&document.activeElement.closest("#i-list"))iTimer=setTimeout(again,1500);else loadIntake()};   // never redraw under your typing
  if((J.busy||dc2.busy)&&view==="albums"&&alTab==="file")iTimer=setTimeout(again,1500)}
/* ---- listen: jump through spots of every track (like clicking around in Rekordbox / VLC) */
const SPOTS=[0.08,0.25,0.4,0.55,0.7,0.85];let IP={tracks:[],t:0,i:-1,tour:false,tt:null,spot:-1};
const ipA=()=>$("ip-audio");
async function ipOpen(i){const a=IT._shown[i];iSetFocus(i);
  const tr=await api("/api/intake/tracks?path="+encodeURIComponent(a.path));if(!tr.length)return toast("No tracks found");
  IP={...IP,tracks:tr,t:0,i,album:a.album};$("i-play").style.display="block";$("ip-alb").textContent=a.album;ipLoad(0,0);
  $("i-g"+i)?.scrollIntoView({block:"center",behavior:"smooth"})}
function ipLoad(t,spot){const tr=IP.tracks[t];if(!tr)return;IP.t=t;IP.spot=spot;
  if(/^aiff?$/.test(tr.kind)){$("ip-trk").textContent=`${t+1}/${IP.tracks.length} · ${tr.name} · AIFF can't play here`;return}
  const A=ipA();A.src="/api/intake/audio?path="+encodeURIComponent(tr.path);
  A.onloadedmetadata=()=>{if(spot>=0)A.currentTime=A.duration*SPOTS[spot];A.play().catch(()=>{})};
  $("ip-trk").textContent=`${t+1}/${IP.tracks.length} · ${tr.name}`;ipSpots()}
function ipSpots(){$("ip-spots").innerHTML=SPOTS.map((p,k)=>`<button class="${k===IP.spot?"on":""}" onclick="ipSpot(${k})">${k+1} · ${Math.round(p*100)}%</button>`).join("")}
function ipSpot(k){const A=ipA();if(!A.duration)return;IP.spot=k;A.currentTime=A.duration*SPOTS[k];A.play().catch(()=>{});ipSpots()}
function ipTrack(d){const t=Math.max(0,Math.min(IP.tracks.length-1,IP.t+d));ipLoad(t,1)}
function ipToggle(){const A=ipA();A.paused?A.play():A.pause()}
function ipClose(){ipA().pause();ipA().removeAttribute("src");IP.tour=false;clearTimeout(IP.tt);$("i-play").style.display="none";$("ip-tour").classList.remove("dark")}
function ipSeekBar(e){const A=ipA(),r=$("ip-bar").getBoundingClientRect();if(A.duration)A.currentTime=A.duration*(e.clientX-r.left)/r.width}
function ipTourToggle(){IP.tour=!IP.tour;$("ip-tour").classList.toggle("dark",IP.tour);clearTimeout(IP.tt);if(IP.tour)ipTourStep(true)}
function ipTourStep(first){if(!IP.tour)return;const order=[1,3,5];
  let k=order.indexOf(IP.spot);
  if(first&&k<0){ipSpot(1)}else if(k<order.length-1){ipSpot(order[k+1])}else if(IP.t<IP.tracks.length-1){ipLoad(IP.t+1,1)}else{IP.tour=false;$("ip-tour").classList.remove("dark");return}
  IP.tt=setTimeout(()=>ipTourStep(false),12000)}
setInterval(()=>{const A=$("ip-audio");if(!A||!A.duration)return;$("ip-pos").style.width=(100*A.currentTime/A.duration)+"%";$("ip-pp").textContent=A.paused?"▶":"❚❚"},300);
document.addEventListener("keydown",e=>{if(view!=="albums"||alTab!=="file"||$("i-play").style.display==="none")return;
  if(/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName||""))return;
  if(e.key>="1"&&e.key<="6"){ipSpot(+e.key-1);e.preventDefault()}else if(e.key==="n"||e.key==="N")ipTrack(1);else if(e.key==="p"||e.key==="P")ipTrack(-1);
  else if(e.key===" "){ipToggle();e.preventDefault()}});
$("ip-audio").addEventListener("ended",()=>{if(IP.t<IP.tracks.length-1)ipLoad(IP.t+1,-1)});
function iWebHtml(a,i){const w=a.web;
  if(!w)return `<button onclick="iWeb(${i})" title="Discogs / MusicBrainz lookup with artist + album name only">WEB?</button>`;
  if(!w.tags?.length)return `<span class="why">web: ${esc(w.note||w.error||"nothing found")}</span>`;
  const mine=new Set((w.mine||[]).map(x=>x.toLowerCase()));
  return `<span class="why">${esc(w.source)}:</span>`+w.tags.map(t=>`<button class="${mine.has(t.toLowerCase())?"mine":""}" onclick="iAdd(${i},this.textContent)">${esc(t)}</button>`).join("")+
    (w.url?` <a class="why" href="${esc(w.url)}" target="_blank">open</a>`:"")}
function iAdd(i,w){const own=(IT.words||[]).concat(IT.all_words||[]).find(x=>x.toLowerCase()===w.toLowerCase());
  iFocus=i;iChip(own||w.replace(/\b\w/g,c=>c.toUpperCase()))}
const iRow=p=>(IT._shown||[]).findIndex(a=>a.path===p);      // the list may have been redrawn while the web answered
async function iWeb(i){const p=IT._shown[i].path,q=IT._shown[i];$("i-w"+i).innerHTML='<span class="why">looking…</span>';
  let r=await api("/api/intake/web",{artist:q.artist,album:q.album}).catch(()=>({note:"no connection"}));if(!r.tags?.length&&/urlopen|timed out/i.test(r.note||""))r={note:"no connection"};
  const a=IT.albums.find(a=>a.path===p);if(a)a.web=r;const k=iRow(p);if(k<0)return r;$("i-w"+k).innerHTML=iWebHtml(IT._shown[k],k);
  const g=$("i-g"+k);if(g&&g!==document.activeElement&&!g.value.trim()&&r.mine?.length){g.value=r.mine.slice(0,3).join(", ");iAutoFolder(k)}
  return r}
/* the albums on screen, one after the other, each once per start; stops when there is no connection */
const iTried=new Set();let iWebOn=false;
async function iWebAuto(){if(iWebOn)return;iWebOn=true;
  try{while(view==="albums"&&alTab==="file"&&$("i-web").checked){const a=(IT._shown||[]).find(a=>!a.web&&!a.queued&&!iTried.has(a.path));if(!a)break;
    iTried.add(a.path);const r=await iWeb(iRow(a.path));if(r.note==="no connection"){iTried.delete(a.path);break}await new Promise(r=>setTimeout(r,1000))}}finally{iWebOn=false}}
function iChip(w){const i=iFocus>=0?iFocus:IT._shown.findIndex((a,k)=>!a.queued);if(i<0)return;const el=$("i-g"+i);
  const cur=el.value.split(",").map(x=>x.trim()).filter(Boolean);if(!cur.includes(w))cur.push(w);el.value=cur.join(", ");iAutoFolder(i);$("i-c"+i).checked=true;beep(SFX.tick)}
function iFolderFor(g){const first=(g.split(",")[0]||"").trim().toLowerCase();if(!first)return"";
  const F=IT.folders||[];return F.find(f=>f.toLowerCase().split(",").map(x=>x.trim()).includes(first))||F.find(f=>f.toLowerCase().includes(first))||""}
let iAF={};function iAutoFolder(i){clearTimeout(iAF[i]);iAF[i]=setTimeout(async()=>{const g=$("i-g"+i)?.value||"";if(!g.trim())return;
  const r=await fetch("/api/intake/folderfor?g="+encodeURIComponent(g)).then(x=>x.json()).catch(()=>({}));
  const f=r.folder||iFolderFor(g);if(f&&$("i-f"+i))$("i-f"+i).value=f},250)}
async function iShow(k){await api('/api/intake/show',{t:IT.log[k].t});
  const r=$("i-l"+k);if(r){r.classList.add("focus");r.querySelectorAll("button")[1]?.classList.add("dark")}
  toast("Imported into Rekordbox? Then click IN REKORDBOX ✓ to scratch it off",6000)}
async function iShowFolder(f){const r=await api("/api/intake/showfolder",{folder:f}).catch(()=>null);if(r)toast("Drag it onto its playlist in Rekordbox, then click FOLDER DONE ✓",6000)}
function iInRbTs(ts){return iInRb(null,true,ts)}
async function iInRb(k,on=true,only){const ts=only||(k===null?(IT.log||[]).filter(e=>!e.rb).map(e=>e.t):[IT.log[k].t]);iRemember();
  IT=await api("/api/intake/inrb",{ts,on});beep(SFX.tick);toast(on?`Scratched off: ${ts.length} album(s)`:"Back on the list");renderIntake()}
function iItems(){iRemember();const tidy=$("i-tidy").checked;   // every ticked album, also ones in other views / pages
  return IT.albums.filter(a=>!a.queued&&iKeep[a.path]?.c).map(a=>({path:a.path,genre:(iKeep[a.path].g||"").trim(),folder:iKeep[a.path].f||"",tidy,album:a.album}))}
async function iMark(i,m){const a=IT._shown[i];iRemember();
  IT=await api("/api/intake/mark",{paths:[a.path],mark:a.mark===m?"":m});beep(SFX.tick);
  toast(a.mark===m?"Back in TO DO":m==="later"?"Pushed back: now under LATER":"Marked DISCARD?: now only under ALL (nothing deleted)");renderIntake()}
async function iSaveDiscogs(){const r=await api("/api/intake/discogs",{token:$("i-dt").value});$("i-dt").value="";
  $("i-dt-s").textContent=r.has_token?"saved ✓":"removed";toast(r.has_token?"Discogs token saved (stays on this PC)":"Discogs token removed")}
async function iSavePaths(){iRemember();IT=await api("/api/intake/paths",{drop:$("i-drop").value,flac:$("i-flac").value,mp3:$("i-mp3").value});toast("Folders saved");renderIntake()}
async function iPreview(){const items=iItems();if(!items.length)return toast("Tick at least one album");
  const miss=items.filter(x=>!x.genre||!x.folder);
  if(miss.length)return toast(`${miss.length} ticked album(s) still need a genre and a folder: ${miss.slice(0,3).map(x=>x.album).join(", ")}`,6000);
  const pl=await api("/api/intake/plan",{items});
  $("i-prev").style.display="block";
  $("i-prev").innerHTML=`<h3 style="margin-top:0">CHECK, THEN GO · ${pl.length} ALBUM(S)</h3>`+pl.map(p=>`<div style="font-size:17px;margin-bottom:8px"><b>${esc(p.name)}</b> · genre <b>${esc(p.genre)}</b><br>FLAC → ${esc(p.flac_dst)}<br>MP3 → ${esc(p.mp3_dst)}${IT._dup(IT.albums.find(a=>a.path===p.src)||{})}`+
    (p.tidy?(p.renames.length?`<details><summary style="cursor:pointer">${p.renames.length} file name(s) tidied${p.changes.length?" · "+p.changes.length+" tag fix(es)":""}</summary>`+
      p.renames.map(r=>`<div class="why">${esc(r[0])}<br>&nbsp;→ <b>${esc(r[1])}</b></div>`).join("")+p.changes.map(c=>`<div class="why">${esc(c)}</div>`).join("")+`</details>`:
      `<div class="why">names already tidy</div>`):`<div class="why">keeping original names and tags</div>`)+`</div>`).join("")+
    `<button class="btn dark" onclick='iGo()'>GO</button> <button class="btn sm" onclick='$("i-prev").style.display="none"'>CANCEL</button>`}
async function iGo(){const items=iItems();await api("/api/intake/run",{items});$("i-prev").style.display="none";beep(SFX.burn);toast(`Filing ${items.length} album(s)…`);loadIntake()}
async function iUndo(k){const e=IT.log[k];iRemember();IT=await api("/api/intake/undo",{t:e.t,flac:e.flac});toast("Put back");renderIntake()}

async function iPick(k,lab){toast("A folder window opened (it may be behind this one)",4000);
  const r=await api("/api/pickfolder",{title:"Crate Boy: "+lab,start:$("i-"+k).value});
  if(r.path){$("i-"+k).value=r.path;await iSavePaths()}}
