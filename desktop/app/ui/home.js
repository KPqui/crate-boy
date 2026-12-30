/* Crate Boy · home.js: what needs you, the way to Rekordbox, music for the phone */
function renderCrate(){
  const L=S.library, st=L.stats||{};
  let h="";
  if(!L.loaded){
    h=`<h2>NO CRATE LOADED</h2>${L.error?`<p>${esc(L.error)}</p>`:""}
    <p>Rekordbox → File → <b>Export Collection in xml format</b> → save it into the <b>IN</b> folder (or drop it on this window).</p>
    <p class="muted">It stays on this PC. Crate Boy only reads it to find your tracks and builds a separate import file.</p>`;
  }else{
    const mx=Math.max(...st.stars,1);
    h=`<h2>${esc(L.name)}</h2><div class="mono" style="margin-bottom:12px">${st.total.toLocaleString()} TRACKS IN THE CRATE</div>
    <div class="kv">
      <span>RATED</span><div class="bar"><i style="width:${pct(st.rated,st.total)}%"></i></div><b>${pct(st.rated,st.total)}%</b>
      <span>TAGGED</span><div class="bar"><i style="width:${pct(st.tagged,st.total)}%"></i></div><b>${pct(st.tagged,st.total)}%</b>
      <span>COMPLETE</span><div class="bar"><i style="width:${pct(st.complete,st.total)}%"></i></div><b>${pct(st.complete,st.total)}%</b>
    </div>
    <div class="hist" style="margin:26px 4px 30px">${st.stars.map((n,i)=>`<div style="height:${Math.max(3,70*n/mx)}px"><em>${n}</em><span>${i?i+"★":"–"}</span></div>`).join("")}</div>
    <div class="kv">
      <span>TAG TYPOS</span><span></span><b>${st.fix}</b>
      <span>JUNK COMMENTS</span><span></span><b>${st.junk?`<button class="btn sm" onclick="quest('check:junk')">SEE</button> `:""}${st.junk}</b>
      <span>NO COMMENT</span><span></span><b>${st.empty}</b>
    </div>
    <p class="muted" style="font-size:17px;margin:10px 0 0">COMPLETE = has energy and vibe letters. ${S.link&&BK.s&&BK.s.live.state==="ok"?"Updates by itself from Rekordbox.":"Reload by exporting again into IN."}</p>`;
  }
  $("crate-box").innerHTML=h;
  const q=[],n=openCards(),H=HL.h||{};
  if(!L.loaded)q.push(["CRATE","Export your collection from Rekordbox into the IN folder","gear"]);
  if(!S.legend_loaded)q.push(["PHONE","Connect the phone, so your letters load","gear"]);
  if(S.link.state==="error")q.push(["PHONE","⚠ "+S.link.msg,"gear"]);
  if(S.link.failed)q.push(["PHONE",`⚠ ${S.link.failed} from the phone had a problem: see why`,"gear"]);
  if(n)q.push(["CARDS",`${n} card${n===1?" needs":"s need"} a look`,"sort:pile"]);
  if(S.link.unsorted)q.push(["NOTES",`${S.link.unsorted} older note${S.link.unsorted===1?"":"s"} from the phone, not made into cards`,"notes"]);
  if(L.loaded&&st.fix&&!(BK.s&&BK.s.fixes>=st.fix))q.push(["TIDY",`${st.fix} tag typo${st.fix===1?"":"s"}: look and tidy`,"check:format"]);
  if(H.bad)q.push(["SETS",`${H.bad} set${H.bad===1?" has":"s have"} a problem`,"sets"]);
  $("quests-h").textContent=q.length?`${q.length} THING${q.length===1?" NEEDS":"S NEED"} YOU`:"NOTHING NEEDS YOU";
  if(!q.length)$("quests").innerHTML=`<div class="box muted">Rate on the phone, talk to the mic, or drop a recording on this window. What is certain goes to Rekordbox by itself.</div>`;
  else
  $("quests").innerHTML=q.map(([k,t,go])=>`<div class="item" style="cursor:pointer" onclick="quest('${go}')"><span class="pill">${k}</span><span class="nm" style="white-space:normal">${esc(t)}</span><span>▶</span></div>`).join("");
}
function renderRate(){const R=S.rate,st=S.library.stats;
  $("torate").innerHTML=!st?'<span class="muted">Load your collection first.</span>':
   `<p style="margin:0 0 8px;font-size:19px;line-height:1.1"><b>${st.stars[0].toLocaleString()}</b> tracks have no stars. Copy the newest MP3s of them into a folder (originals stay untouched), then drag that folder onto the phone by USB. On the phone: Crate Boy → RATE → MUSIC → MORE → SINGLE FILES.</p>
   ${[25,50,100,200].map(n=>`<button class="btn sm dark" ${R.busy?"disabled":""} onclick="rateFolder(${n})">${n} TRACKS</button>`).join(" ")}
   ${R.busy?`<p style="margin:8px 0 0">Copying ${R.done}/${R.total||"…"}</p>`:R.msg?`<p style="margin:8px 0 0">${esc(R.msg)}${R.path?`<br><code style="overflow-wrap:anywhere">${esc(R.path)}</code>`:""}</p>`:""}`}
/* the "2 rate" folder: pick playlists, see how big, let it follow Rekordbox */
let PO=null;
async function poolLoad(){const open=PO&&PO.open;try{PO=await api("/api/pool")}catch(e){return}PO.open=open;poolRender()}
function poolRender(){const P=PO,el=$("pool");if(!P||el.contains(document.activeElement)&&document.activeElement.tagName==="SELECT")return;
  if(!P.live){el.innerHTML=`<p style="margin:0;font-size:19px;line-height:1.1">A folder that always holds the unrated tracks of your playlists. For this, switch on <b>READ DIRECTLY</b> above: only then can Crate Boy see your playlists.</p>${P.on?`<p style="margin:8px 0 0">Paused: Rekordbox is not being read right now. The folder stays as it is.</p>`:""}`;return}
  const rate=p=>/rate/i.test(p.name)||P.lists.includes(p.id),row=p=>`<label class="item" style="cursor:pointer"><input type="checkbox" class="pl-c" value="${esc(p.id)}" ${P.lists.includes(p.id)?"checked":""} ${p.error?"disabled":""} onchange="poolSet()" style="width:20px;height:20px">
    <span class="nm" style="white-space:normal">${esc(p.name)}${p.folder?` <span class="muted">in ${esc(p.folder)}</span>`:""}${p.error?`<br><span class="muted">can't be read: ${esc(p.error)}</span>`:""}</span><span class="muted" title="all tracks in this playlist: should be the number Rekordbox shows">${p.all} in the list</span><b>${p.n} · ${p.gb} GB</b></label>`;
  const a=P.playlists.filter(rate),o=P.playlists.filter(p=>!rate(p)),T=P.total||{n:0,gb:0},F=P.fits||T;
  el.innerHTML=`<p style="margin:0 0 8px;font-size:19px;line-height:1.1">A folder that follows your playlists: new tracks come in, rated ones go. Right: MP3s still without stars.</p>
   <div class="list">${a.map(row).join("")||'<span class="muted">No playlist with "rate" in its name. Pick from the others.</span>'}</div>
   ${o.length?`<details ${PO.open?"open":""} ontoggle="PO.open=this.open" style="margin-top:6px"><summary class="muted" style="cursor:pointer">${o.length} other playlists</summary><div class="list" style="max-height:220px;overflow:auto">${o.map(row).join("")}</div></details>`:""}
   <p style="margin:10px 0"><b>TOGETHER: ${T.n} tracks · ${T.gb} GB</b> <span class="muted">(each track once)</span><br>At most <select id="pool-gb" onchange="poolSet()">${[[0,250],[0,500],[0,1000],[5,0],[10,0],[20,0],[30,0],[50,0],[100,0],[0,0]].map(([g,m])=>`<option value="${g},${m}" ${g===P.gb&&m===P.max?"selected":""}>${m?m+" tracks":g?g+" GB":"everything"}</option>`).join("")}</select><span class="muted"> · at most 3 versions of one song</span>${F.n<T.n?` → ${F.n} tracks · ${F.gb} GB`:""}${T.n?`<br><span class="muted">In NEW MUSIC's order: ${(P.prio||[]).map((n,i)=>`${n} ${["heard in clubs","from sets online","new this year","others"][i]}`).join(" · ")}</span>`:""}</p>
   <p style="margin:10px 0">Plus <select id="pool-sets" onchange="poolSet()">${[0,3,5,10].map(n=>`<option value="${n}" ${n===P.sets?"selected":""}>${n||"no"}</option>`).join("")}</select> of your own sets, those with the most unrated tracks${(P.mysets||[]).length?`: ${P.mysets.reduce((a,x)=>a+x.gb,0).toFixed(1)} GB<br><span class="muted">${P.mysets.map(x=>`${esc(x.name)} (${x.open} of ${x.of} open)`).join(" · ")}</span>`:""}</p>
   <button class="btn ${P.on?"":"dark"}" ${!P.on&&!P.lists.length?"disabled":""} onclick="poolSet(${!P.on})">${P.on?"STOP UPDATING":"KEEP THIS FOLDER UP TO DATE"}</button> <button class="btn sm" onclick="api('/api/open',{what:'pool'})" ${P.at||P.have?"":"disabled"}>OPEN FOLDER</button>
   ${P.on||P.have?`<p style="margin:8px 0 0">${esc(P.msg||(P.on?"starting…":P.have+" tracks in the folder, not updated"))}<br><code style="overflow-wrap:anywhere">${esc(P.dir)}</code></p>`:""}`}
async function poolSet(on){const open=PO.open,body={lists:[...document.querySelectorAll(".pl-c:checked")].map(c=>c.value),gb:+$("pool-gb").value.split(",")[0],max:+$("pool-gb").value.split(",")[1],sets:+$("pool-sets").value};if(on!==undefined)body.on=on;
  document.activeElement.blur();try{PO=await api("/api/pool",body);PO.open=open}catch(e){}poolRender()}
async function rateFolder(n){beep(SFX.keep);await api("/api/ratefolder",{n});poll()}
function quest(go){beep(SFX.tick);if(go.startsWith("sort:"))openSession(go.slice(5));
  else if(go.startsWith("check:")){checkKind=go.slice(6);show("rate")}
  else if(go==="notes"){checkKind="cards";show("rate");$("notes").open=true;$("notes").scrollIntoView()}
  else show(go)}
/* ======================================================= BACK: ratings into Rekordbox, sticks refreshed */
let BK={s:null,burning:false};
async function bkLoad(){BK.at=Date.now();try{BK.s=await api("/api/back")}catch(e){return}
  if(BK.s.fresh&&BK.s.can_burn)return bkBurn();bkRender()}
async function bkBurn(anyway){if(BK.burning)return;BK.burning=true;
  try{await api("/api/back/burn",{anyway:!!anyway});beep(SFX.keep)}catch(e){}
  try{BK.s=await api("/api/back")}catch(e){}BK.burning=false;bkRender()}
/* the three ways, in one look: phone, Rekordbox to here, here to Rekordbox */
function syncRender(){const b=BK.s,l=S.link||{},line=(ok,name,txt,btn="")=>`<div class="item"><span class="pill">${ok?"✓":"!"}</span><span class="nm" style="white-space:normal"><b>${name}</b><br>${txt}</span>${btn}</div>`;
  const e=b.export,age=e.age_min==null?"":e.age_min<60?e.age_min+" min":e.age_min<2880?Math.round(e.age_min/60)+" h":Math.round(e.age_min/1440)+" days",old=!e.name||b.rb_changed;
  $("sync").innerHTML=`<div class="list">`+
    line(l.state==="ok"&&!l.failed,"PHONE ⇄ CRATE BOY",l.state==="ok"?`up to date, looked at ${esc(l.last)}${l.failed?` · ${l.failed} with a problem`:""}`:l.state==="off"?"not connected":esc(l.msg),`<button class="btn sm" onclick="show('gear')">SEE</button>`)+
    line(b.live.state==="ok"||!old&&b.live.state!=="error","REKORDBOX → CRATE BOY",b.live.state==="ok"?`read directly: ${b.live.n.toLocaleString()} tracks, looked at ${esc(b.live.at.slice(11,16))}`:
      b.live.state==="installing"?"setting up the reader, once…":b.live.state==="starting"?"reading…":(b.live.state==="error"?`could not read directly: ${esc(b.live.msg)}. Using your export instead: `:"")+(!e.name?"no collection yet: export it from Rekordbox":`your collection from ${age} ago${b.rb_changed?" · Rekordbox changed since: export again when you like":""}`),b.live.state==="off"?`<button class="btn sm dark" onclick="rbDirect(true)">READ DIRECTLY</button>`:b.live.state==="error"?`<button class="btn sm" onclick="rbDirect(true,true)">TRY AGAIN</button><button class="btn sm" onclick="rbDirect(false)">OFF</button>`:b.live.state==="ok"?`<button class="btn sm" onclick="rbDirect(false)" title="go back to reading your exports">OFF</button>`:"")+
    line(!b.todo&&(!b.burned.at||b.done),"CRATE BOY → REKORDBOX",b.burned.at&&!b.done?(b.imported?"imported, the last check is open (below)":`${b.ready_n+b.fixes} change${b.ready_n+b.fixes===1?"":"s"} in the file, waiting for your import (below)`):b.todo?`${b.todo} waiting for a fresh export (below)`:"nothing waiting")+`</div>`;
  const n=b.ready_n+b.fixes+b.pending;$("rdy").style.display=n?"":"none";
  $("rdy-h").textContent=`ON THE WAY TO REKORDBOX (${b.ready_n+b.fixes})${b.pending?` · ${b.pending} NOT IN YOUR COLLECTION YET`:""}`;
  $("rdy-l").innerHTML=(b.pending?`<div class="item"><span class="nm" style="white-space:normal">${b.pending} rated, but the track is not in your collection yet. They go along by themselves once it is.</span><button class="btn sm" onclick="openSession('pending')">OPEN</button></div>`:"")+
    (b.fixes?`<div class="item"><span class="nm">${b.fixes} tidied comment${b.fixes===1?"":"s"} </span><button class="btn sm" onclick="fixDrop()">DROP</button></div>`:"")+
    b.ready.map(r=>`<div class="item"><span class="nm" style="white-space:normal">${esc(r.title)} · ${esc(r.artist)}<br><span class="muted">${r.rating!=null?r.rating+"★ ":""}${esc([r.tags,r.genre].filter(Boolean).join(" · "))}${r.auto?" · matched by itself":""}</span></span><button class="btn sm" data-c="${esc(r.id)}" onclick="rdyChange(this.dataset.c)" title="takes it off this list and opens it in CARDS">CHANGE</button></div>`).join("")+
    (b.ready_n>b.ready.length?`<span class="muted">and ${b.ready_n-b.ready.length} more</span>`:"")}
async function rbDirect(on,quiet){if(on&&!quiet&&!confirm("Crate Boy will read your collection from Rekordbox by itself, so you no longer export it just to keep Crate Boy current.\n\nIt only reads a copy. Rekordbox is never changed. The first time it installs a small free reader (pyrekordbox, not made by the Rekordbox company).\n\nYou still export when ratings go back, because only an export has your cues."))return;
  try{await api("/api/back/direct",{on})}catch(e){}bkLoad()}
async function rdyChange(id){try{const r=await api("/api/back/change",{id});await openSession(r.sid);const i=sess.cards.findIndex(c=>c.id===id);if(i>=0)go(i)}catch(e){bkLoad()}}
async function fixDrop(){if(!confirm("Drop the tidied comments? Nothing changes in Rekordbox. CARDS finds them again under TYPOS."))return;await api("/api/fixes",{clear:true});bkLoad()}
function bkRender(){const b=BK.s,el=$("back");if(!b||!el||!S.link)return;syncRender();
  const active=b.todo||(b.burned.at&&!b.done);
  if(!active){el.innerHTML=b.burned.at&&b.done&&b.burned_age_h<36?`<div class="bk"><div class="godone">✓ ALL BACK · ${b.burned.n} TRACKS IN REKORDBOX${b.synced_any?" · STICKS READY TO EJECT":" · SYNC YOUR STICKS NEXT"}</div></div>`:"";return}
  const st=[],cur=!!b.burned.at&&!b.done;
  const s2=cur, s1=s2||b.fresh, s3=cur&&b.imported, s4=s3&&b.synced_any, s5=false;
  const step=(ok,wait,n,html)=>`<div class="bkstep ${ok?"ok":wait?"wait":""}"><div class="n">${ok?"✓":n}</div><div class="b">${html}</div></div>`;
  st.push(step(s1,false,1,s1?`${b.newer>0?`<b>${b.newer} of your ratings belong to tracks that are newer than this export: export once more so they go along.</b><br>`:""}Fresh collection export in Crate Boy: ${esc(b.export.name)}${b.export.age_min!=null?` (${b.export.age_min<60?b.export.age_min+" min":Math.round(b.export.age_min/60)+" h"} old)`:""}.`:
    `In Rekordbox: <b>File → Export Collection in xml format</b>, and save it into<br><code>${esc(b.in_dir)}</code><small>Replace the old one. Crate Boy sees it by itself. It has to be fresh, because the import copies whole tracks, cues included.</small>${b.can_burn&&b.export.name?`<div style="margin-top:6px"><button class="btn sm" onclick="if(confirm('Only if you changed no cues, grids or tags in Rekordbox since that export: the import would undo them. Use the export you have?'))bkBurn(true)">NOTHING CHANGED: USE THE ONE FROM ${b.export.age_min<2880?Math.round(b.export.age_min/60)+" H":Math.round(b.export.age_min/1440)+" DAYS"} AGO</button></div>`:""}`));
  st.push(step(s2,!s1,2,s2?`Import file made: ${b.burned.n} tracks with your new stars and tags (${esc(b.burned.at)}).`:
    `Crate Boy makes the import file by itself as soon as the export is in${b.todo?` (${b.todo} tracks waiting)`:""}.`));
  st.push(step(s3,!s2,3,s3?"Imported into your Rekordbox collection.":
    `First a backup: <b>File → Library → Backup Library</b>. Then in Rekordbox: left side <b>rekordbox xml</b> (click its ⟳ refresh) → <b>Playlists → ${esc(b.burned.playlist||"Crate Boy …")}</b> → click a track, <b>Ctrl+A</b> → right-click → <b>Import To Collection</b>.
     ${b.set_up?"":`<small>Only the first time: Rekordbox → Preferences → Advanced → Database → rekordbox xml → Imported Library = <code>${esc(b.fixed)}</code> (always the same file from now on). Try 2 or 3 tracks first and check that cues, grid and key stayed.</small>`}
     ${s2?`<div style="margin-top:8px"><button class="btn dark" onclick="bkMark({imported:true,ts:BK.s.ts})">DONE IN REKORDBOX ▶</button></div>`:""}`));
  st.push(step(s4,!s3,4,s4?`Stick${(b.sticks||[]).filter(x=>x.synced).length>1?"s":""} updated: ${(b.sticks||[]).filter(x=>x.synced).map(x=>esc(fzDrive(x.root))).join(", ")||"yes"}.`:
    `Plug in the rate stick (and your main sticks) and click each one under <b>Devices</b> in Rekordbox. Its synced playlists update by themselves: rated tracks drop out of the to-rate lists.
     <small>Only the first time: in the stick's <b>Sync Manager</b>, tick "Synchronize playlists with a device" and the playlists it should carry. Crate Boy ticks this step off when it sees the stick change.</small>`));
  st.push(step(s5,!s4,5,s5?`Checked: all ${b.verified.of} new ratings are in Rekordbox. Sticks are ready to eject.`:
    b.live.state==="ok"?(b.verified?`Only ${b.verified.ok} of ${b.verified.of} ratings are in Rekordbox so far. Did Import To Collection run on all tracks? If not, do step 3 again. Crate Boy keeps looking.`:"Nothing to do: Crate Boy looks into Rekordbox and checks that every new star landed."):
    b.verified?`New export found, but only ${b.verified.ok} of ${b.verified.of} ratings are in it. Did Import To Collection run on all tracks? Do step 3 again, then export once more.`:
    `Last one: <b>File → Export Collection in xml format</b> into Crate Boy's IN again. Crate Boy checks every new star landed, and this export is already the fresh one for next time.`));
  el.innerHTML=`<div class="bk"><div class="godone">NEXT IN REKORDBOX</div>${b.rb_changed&&!s2?`<p class="fz">Rekordbox changed after that export. If you edited cues or grids since, export again first.</p>`:""}${st[[s1,s2,s3,s4,s5].indexOf(false)]||""}
    <details ${BK.all?"open":""} ontoggle="BK.all=this.open"><summary class="fz" style="cursor:pointer;font-size:17px">all 5 steps</summary>${st.join("")}</details>
    ${b.burned.at?`<p class="fz muted" style="font-size:16px"><a href="#" onclick="bkMark({reset:true});return false">start over</a> · <a href="#" onclick="api('/api/open',{what:'out'});return false">open the folder with the import files</a></p>`:""}</div>`}
async function bkMark(o){try{BK.s=await api("/api/back/mark",o);beep(SFX.tick)}catch(e){}bkLoad()}
