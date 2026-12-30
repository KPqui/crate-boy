/* Crate Boy · gear.js: settings */
async function loadWishes(){try{const w=await api("/api/wishes");
  $("wishes").innerHTML=(w.length?w.slice().reverse().slice(0,6).map(x=>`<div style="margin-bottom:5px">${x.sent?"✓":"…"} <span class="muted">${esc(x.when.slice(5))}</span> ${esc(x.text)}</div>`).join(""):'<span class="muted">Say "note to Claude: …" or "Crate Boy should …" in any voice note.</span>')+
  '<div class="muted" style="font-size:14px;margin-top:4px">✓ = in your private repo (wishes.md). Ask Claude to "check my Crate Boy wishes".</div>'}catch(e){}}
setInterval(()=>{if(view==="gear")loadWishes()},10000);
/* ======================================================= dig */
function setSeg(id,val){document.querySelectorAll("#"+id+" button").forEach(b=>b.classList.toggle("on",b.dataset.v===val))}
document.querySelectorAll("#seg-model button").forEach(b=>b.onclick=()=>{setSeg("seg-model",b.dataset.v);api("/api/settings",{model:b.dataset.v}).then(()=>{});beep(SFX.tick)});
document.querySelectorAll("#seg-lang button").forEach(b=>b.onclick=()=>{setSeg("seg-lang",b.dataset.v);api("/api/settings",{language:b.dataset.v}).then(()=>{});beep(SFX.tick)});
function renderDig(){
  setSeg("seg-model",S.settings.model);setSeg("seg-lang",S.settings.language);
  const busy=S.job.state==="running"||S.job.state==="loading";
  const ic={audio:"♪",notes:"✎",crate:"▤",xml:"▤",other:"·"};
  $("files").innerHTML=(S.files.length?S.files:[{name:"(empty)",kind:"none"}]).map(f=>{
    let act="";
    if(f.kind==="audio")act=`<button class="btn sm dark" ${busy?"disabled":""} onclick="transcribe('${esc(f.name)}')">LISTEN</button>`;
    else if(f.kind==="notes")act=`<button class="btn sm" onclick="fromFile('${esc(f.name)}')">MAKE CARDS</button>`;
    else if(f.kind==="crate")act=`<span class="pill">LOADED</span>`;
    else if(f.kind==="xml")act=`<span class="pill">OLDER XML</span>`;
    return `<div class="item"><span class="ic">${ic[f.kind]||""}</span><span class="nm">${esc(f.name)}</span><span class="muted">${f.mb?f.mb+" MB":""}</span>${act}</div>`}).join("");
  const j=S.job; let jh="";
  if(j.state&&j.state!=="idle"){
    jh=`<div class="mono" style="margin-bottom:8px">${esc((j.file||"").toUpperCase())}</div>
    <div class="bar"><i style="width:${j.progress||0}%"></i></div><div style="margin-top:6px">${esc(j.msg||"")}</div>`;
    if(j.state==="done"&&j.session)jh+=`<div style="margin-top:8px"><button class="btn dark" onclick="openSession('${j.session}')">LOOK AT THEM ▶</button></div>`;
    if(j.state==="error")jh+=`<div style="margin-top:8px" class="muted">If it keeps failing, start CrateBoy_debug.bat and screenshot the window for Claude.</div>`;
    if(busy)jh+=`<div class="muted" style="margin-top:6px;font-size:17px">You can close the window: it keeps going and the cards show up in CARDS.</div>`;
  }
  $("job").innerHTML=jh;$("job").style.display=jh?"":"none";
}
async function transcribe(f){beep(SFX.keep);await api("/api/transcribe",{file:f});toast("Listening to "+f);poll()}
async function fromFile(f){const s=await api("/api/session/from_file",{file:f});beep(SFX.keep);openSession(s.id)}
async function delSession(id){if(!confirm(id==="pending"?"Clear all pending cards?":"Delete this session? Burned tracks stay in Rekordbox."))return;
  await api("/api/session/delete",{id});if(sess&&sess.id===id){clearTimeout(sess._t);sess=null}await poll();if(view==="rate")openSession("pile")}

/* phone link */
let LK=null, lkFilled=false;
async function pollLink(){try{LK=await api("/api/link")}catch(e){return}renderLink()}
function renderLink(){
  if(!lkFilled){$("lk-owner").value=LK.owner||"KPqui";$("lk-repo").value=LK.repo||"crate-boy-data";
    $("lk-token").placeholder=LK.has_token?"saved · paste a new one to replace":"token (github_pat_…)";lkFilled=true}
  const st={off:"Not connected yet.",ok:"Connected ✓",error:"⚠ "+LK.msg}[LK.state]||LK.state;
  const day=iso=>{const [d,t]=iso.split("T");return (d===today()?"today":d.split("-").reverse().slice(0,2).join("."))+" "+t.slice(0,5)};
  $("lk-status").innerHTML=`${esc(st)}${LK.last?` · last check ${esc(LK.last)}`:""}${LK.state==="error"&&LK.ok_at?` · last worked ${esc(day(LK.ok_at))}`:""}${LK.pulled?` · ${LK.pulled} arrived since start`:""}${LK.busy||LK.queue?` · writing down ${LK.busy+LK.queue}`:""}<br><span class="muted" style="font-size:16px">${LK.legend?"Legend loaded":"Legend not loaded yet"} · the phone's things only arrive while Crate Boy is open</span>`;
  $("lk-list").innerHTML=LK.problems.map(p=>`<div class="item"><span class="pill">STUCK</span><span class="nm" style="white-space:normal">${esc(p.name)}: ${esc(p.why)}. It stays safe in the inbox and is tried again every minute.</span></div>`).join("")+
    LK.arrived.map(x=>`<div class="item"><span class="pill">${x.state==="done"?"✓":x.state==="error"?"⚠":"…"}</span><span class="nm" style="white-space:normal">${esc(x.label)}${x.why?`<br>${esc(x.why)}. The recording is kept in OUT/phone and tried again at the next start.`:x.state==="waiting"?" · writing down":""}</span><span class="muted">${esc(day(x.got))}</span></div>`).join("")}
async function linkSave(){try{await api("/api/link/save",{owner:$("lk-owner").value,repo:$("lk-repo").value,token:$("lk-token").value});
  $("lk-token").value="";lkFilled=false;toast("Phone link connected ✓");beep(SFX.keep);setTimeout(pollLink,1500);setTimeout(poll,4000)}catch(e){beep(SFX.skip)}}
async function linkSync(){await api("/api/link/sync",{});toast("Checking the phone inbox…");setTimeout(pollLink,3000)}
setInterval(()=>{if(view==="gear")pollLink()},4000);

/* drag & drop anywhere */
let dragN=0;
addEventListener("dragenter",e=>{e.preventDefault();dragN++;document.body.classList.add("dragging")});
addEventListener("dragleave",e=>{dragN--;if(dragN<=0)document.body.classList.remove("dragging")});
addEventListener("dragover",e=>e.preventDefault());
addEventListener("drop",async e=>{e.preventDefault();dragN=0;document.body.classList.remove("dragging");
  for(const f of e.dataTransfer.files){toast("Copying "+f.name+" into IN…",60000);
    const r=await fetch("/api/upload?name="+encodeURIComponent(f.name),{method:"POST",body:f}).then(r=>r.json()).catch(()=>({error:"no answer"}));
    toast(r.error?`${f.name}: ${r.error}`:r.listening?`${f.name}: listening, the cards come by themselves ✓`:r.cards?`${f.name}: ${r.cards} cards ✓`:`${f.name} is in the IN folder ✓`,5000)}
  beep(SFX.keep);show("home");poll()});
