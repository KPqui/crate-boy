/* Crate Boy · sets.js: bring sets in, listen */
/* ======================================================= GO: every new recording in, Track-ID by itself */
let GOP={plan:null,pick:{},names:{},opt:{},t:null};
/* your choices for one recording: another list, a b2b partner, Shazam for their tracks */
function goOpt(t,o){GOP.opt[t]=Object.assign(GOP.opt[t]||{},o);if("list" in o||"list2" in o||o.b2b)GOP.pick[t]=true;goRender()}
function goRowOpts(n){if(n.kind==="listen"||n.kind==="fix")return"";const p=GOP.plan,o=GOP.opt[n.take]||{},t=esc(n.take),id=k=>n.lists[k]?n.lists[k].root+"|"+n.lists[k].id:"",cur="list" in o?o.list:n.auto?"auto":id(0),cur2="list2" in o?o.list2:id(1),
    opts=(c,auto)=>(auto?`<option value="auto" ${c==="auto"?"selected":""}>AUTO · listens which tracks were played, in all lists</option>`:"")+`<option value="">none</option>`+(p.hist||[]).flatMap(s=>s.lists.map(h=>{const v=s.root+"|"+h.id;return `<option value="${esc(v)}" ${v===c?"selected":""}>${esc(fzDrive(s.root))} ${esc(h.name)} · ${h.n} tracks · ${esc(h.first)}</option>`})).join("");
  return `<div class="fz" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:6px;font-size:17px">MY TRACKLIST <select data-t="${t}" onchange="goOpt(this.dataset.t,{list:this.value})" style="max-width:100%">${opts(cur,n.auto)}</select>${cur!=="auto"&&(p.hist||[]).length>1?` AND FROM THE OTHER STICK <select data-t="${t}" onchange="goOpt(this.dataset.t,{list2:this.value})" style="max-width:100%">${opts(cur2)}</select>`:""}
   <label style="display:inline-flex;gap:6px;align-items:center;white-space:nowrap"><input type="checkbox" data-t="${t}" ${o.b2b?"checked":""} onchange="goOpt(this.dataset.t,{b2b:this.checked})"> B2B</label>
   ${o.b2b?`<input data-t="${t}" list="go-partners" placeholder="with who?" value="${esc(o.with||"")}" oninput="(GOP.opt[this.dataset.t]=GOP.opt[this.dataset.t]||{}).with=this.value" style="width:170px"><label style="display:inline-flex;gap:6px;align-items:center;white-space:nowrap"><input type="checkbox" data-t="${t}" ${o.shazam?"checked":""} onchange="goOpt(this.dataset.t,{shazam:this.checked})"> find their tracks with Shazam</label><datalist id="go-partners">${(p.partners||[]).map(x=>`<option value="${esc(x)}">`).join("")}</datalist>
   <span class="muted" style="flex-basis:100%">Your own stick is enough. ${o.shazam?"Your tracks are found by their sound, the rest is asked at Shazam (sends short snippets, takes a while).":"Your tracks are found by their sound, the other one's stay gaps in the list. The audio stays whole."}</span>`:""}</div>`}
async function goLoad(){clearTimeout(GOP.t);let p;try{p=await api("/api/go")}catch(e){return}GOP.plan=p;
  const c=p.chips||{cards:[],sticks:[]};
  $("fz-gear").innerHTML=(c.cards.length?c.cards.map(r=>`<span>🎙 H6 CARD ${esc(fzDrive(r.root))} · ${r.n} RECORDINGS</span>`).join(""):`<span class="off">🎙 NO H6 CARD</span>`)+
    (c.sticks.length?c.sticks.map(s=>`<span>💾 STICK ${esc(fzDrive(s.root))}${s.label?" "+esc(s.label):""}${s.error?" · can't read":" · "+s.n+" HISTORIES"}</span>`).join(""):`<span class="off">💾 NO XDJ STICK</span>`)+
    (p.dest_ok?"":`<span class="off">TRACK-ID FOLDER NOT FOUND</span>`);
  for(const n of p.new)if(!(n.take in GOP.pick))GOP.pick[n.take]=n.on;
  const f=document.activeElement;if(!(f&&$("go").contains(f)&&/^(INPUT|SELECT)$/.test(f.tagName)&&f.type!=="checkbox"))goRender();      // not while you type or choose
  cdLoad();hlLoad();
  if(view==="sets")GOP.t=setTimeout(goLoad,p.go.running||(CD.p&&CD.p.job&&CD.p.job.busy)?2000:6000)}
function goStateTxt(it){const G=(LB.srv&&LB.srv.gear)||{};
  if(it.state==="bringing")return`${({LISTENING:"LISTENING",MASTERING:"MASTERING",COPYING:"COPYING",CHECKING:"CHECKING",JOINING:"JOINING","LISTENING CHECK":"LISTENING CHECK"})[G.step]||"BRINGING IN"} ${G.total?Math.round(100*G.done/G.total):0}%`;
  return({waiting:"WAITING",trackid:"TRACK-ID",ready:"✓ READY",error:"⚠ PROBLEM"})[it.state]||it.state.toUpperCase()}
const goLeft=p=>((p.left||[]).length?`<p class="fz muted" style="font-size:17px">Left out because shorter than 15 minutes: ${p.left.map(x=>`${esc(x.rec)} (${esc(x.length||"no length")}, ${x.gb} GB)`).join(" · ")}. BY HAND below takes them too.</p>`:"")+((p.other||[]).length?`<p class="fz" style="font-size:18px;color:#9b1e3c">On the card, but Crate Boy does not know these files: ${p.other.map(x=>`<b>${esc(x.file)}</b> (${x.gb} GB)`).join(" · ")}. Leave the card as it is.</p>`:"")+((p.have||[]).length?`<details class="fz" style="margin:8px 0" ontoggle="GOP.have=this.open" ${GOP.have?"open":""}><summary style="cursor:pointer">ON THE CARD AND ALREADY IN: ${p.have.length}. Is your new set missing? Look here</summary>${p.have.map(x=>`<div class="gorow"><div class="gn"><b>${esc(x.rec)} · ${esc(x.length||"no length")}</b><small>came in as ${esc(x.set)}</small></div><button class="btn sm" data-t="${esc(x.take)}" onclick="goNew(this.dataset.t)">NOT THE SAME, IT IS NEW</button></div>`).join("")}</details>`:"");
async function goNew(take){try{await api("/api/gear/new",{take});goLoad()}catch(e){}}
function goRender(){const p=GOP.plan,el=$("go");if(!p||!el)return;const g=p.go&&(p.go.running||p.go.finished!==GOP.dismissed)?p.go:{items:[]};
  if(g.running||g.items.length){
    const ok=g.items.filter(i=>i.state==="ready").length,bad=g.items.filter(i=>i.state==="error").length;
    el.innerHTML=(g.running?`<div class="godone">GO · RUNNING SINCE ${esc(g.started)}</div><p class="fz muted" style="margin:0">You can use the rest of Crate Boy meanwhile. The card and sticks are only read.</p>`:
      `<div class="godone">DONE ${esc(g.finished)} · ${ok} READY TO PLAY${bad?` · ${bad} WITH A PROBLEM`:""}</div>`)+
     `<div class="golist">${g.items.map(it=>`<div class="gorow ${it.state==="ready"?"ready":it.state==="error"?"error":""}" ${it.state==="ready"?`style="cursor:pointer" title="play it" onclick="goPlay(this.dataset.n)" data-n="${esc(it.name)}"`:""}><div class="gn"><b>${esc(it.name)}</b>
       <small>${it.listened&&it.listened.unsure?`⚠ heard only ${it.listened.found} of ${it.listened.of} stick tracks: list kept as it was (is it the right stick list for this recording?)<br>`:""}${it.listened&&!it.listened.unsure?`🎧 heard ${it.listened.found} of ${it.listened.of} stick tracks at their real minute${it.listened.dropped&&it.listened.dropped.length?` · ${it.listened.dropped.length} only loaded, left out`:""}<br>`:""}${it.listen?"listening check on a set brought in earlier<br>":""}${it.fix?`FIX · replaces ${esc((it.was||[]).join(" + ")||"the old one")} (kept as .old)<br>`:""}${it.kind==="set"?esc(it.rec)+" · "+(it.tracks?`${it.tracks} tracks from the stick${it.to_rate?`, ${it.to_rate} to rate`:""}`:"no stick list"):it.state==="ready"?"brought in earlier, now analysed":"brought in earlier, Track-ID still to run"}${it.msg&&it.state!=="ready"?" · "+esc(it.msg):""}${it.check&&it.check.ok===false?" · ⚠ "+esc(fzQc(it.check)):""}</small></div>
       <div class="gs">${goStateTxt(it)}${it.state==="ready"?"<br>▶ PLAY":""}</div></div>`).join("")}</div>`+
     (g.running?"":`<button class="gobtn" onclick="show('play')">RATE ▶<small>LISTEN + RATE</small></button>
       ${p.new.length||p.trackid.length?` <button class="btn" style="margin-left:12px" onclick="goClear()">MORE TO DO: SHOW GO AGAIN</button>`:""}`);
    return}
  const on=p.new.filter(n=>GOP.pick[n.take]),tid=p.trackid;
  if(!p.new.length&&!tid.length){el.innerHTML=`<div class="godone">NOTHING NEW</div><p class="fz" style="font-size:20px">${p.cards?"Every recording on the card is already in.":"Plug in the H6 SD card and your XDJ stick(s)."} Crate Boy looks every few seconds.</p>${goLeft(p)}`;return}
  el.innerHTML=`<button class="gobtn" onclick="goStart()" ${(!on.length&&!tid.length)||p.busy?"disabled":""}>GO ▶<small>${on.length?`${on.length} SET${on.length>1?"S":""}`:""}${on.length&&tid.length?" + ":""}${tid.length?`TRACK-ID ON ${tid.length}`:""}</small></button>
   ${p.busy?`<p class="fz">A set is being brought in by hand right now. GO waits for it.</p>`:""}
   ${p.new.length?`<div class="golist">${p.new.map(n=>`<div class="gorow ${GOP.pick[n.take]?"":"off"}"><input type="checkbox" ${GOP.pick[n.take]?"checked":""} onchange="GOP.pick['${esc(n.take)}']=this.checked;goRender()">
     <div class="gn"><input value="${esc(GOP.names[n.take]??n.name)}" oninput="GOP.names['${esc(n.take)}']=this.value" title="the set's name in Track-ID: click to change">
     <small>${n.kind==="listen"?`<b>LISTENING CHECK</b> · finds each of its ${n.tracks} stick tracks by sound and puts it at its real minute (old list kept as .csv.old)<br>`:""}${n.kind==="fix"?`<b>FIX</b> · replaces ${esc(n.was.join(" + "))} (the old files stay next to it as .old)<br>`:""}${esc(n.rec)} · ${esc(n.length)}${n.day_guess?" · <b>the recorder's clock looks reset, so the date is a guess: correct it in the name</b>":""}${n.when&&!n.pinned?" · "+esc(n.when):""}<br>${n.auto&&(GOP.opt[n.take]||{}).list===undefined||(GOP.opt[n.take]||{}).list==="auto"?"looks for every track on your sticks in the recording, by sound. The name gets tempo and style afterwards":n.lists.length?`${n.pinned?"📌 your confirmed":n.sure?"★★ sure":"★ likely, check it"} stick list · ${n.tracks} tracks${n.to_rate?`, ${n.to_rate} to rate`:""} · Track-ID without Shazam`:esc(n.note)}${GOP.pick[n.take]?"":"<br><b>NEW, but not ticked:</b> pick your tracklist or B2B below, or just tick it"}</small>${goRowOpts(n)}</div></div>`).join("")}</div>`:""}
   ${goLeft(p)}
   ${tid.length?`<p class="fz" style="font-size:19px">Track-ID also runs on ${tid.length===1?"a set":"sets"} brought in earlier: ${tid.map(t=>esc(t.name)+(t.again?" (again: its result is out of date)":"")).join(" · ")}</p>`:""}
   <p class="fz muted" style="font-size:17px">GO brings each ticked recording in (stick list, name, mastering, tidy start and end, check), then runs Track-ID on it, so it shows up ready to play below. The card and sticks are only read, never changed. Wrong list or name? Untick it and use BY HAND below.</p>`}
async function goStart(){const p=GOP.plan;if(!p)return;const takes=p.new.filter(n=>GOP.pick[n.take]).map(n=>n.take);
  const names={};for(const n of p.new)if(GOP.names[n.take]&&GOP.names[n.take]!==n.name)names[n.take]=GOP.names[n.take];
  try{const r=await api("/api/go",{takes,names,opts:GOP.opt});beep(SFX.keep);GOP.plan.go=r;GOP.names={};GOP.opt={};goRender();clearTimeout(LB.poll);lbPoll();goLoad()}catch(e){}}
function goPlay(n){player(n)}
function goClear(){GOP.dismissed=GOP.plan.go.finished;goRender()}

/* ======================================================= CHECK-UP: plain checks on every set brought in */
let HL={h:null,t:0,go:""};
async function hlLoad(force){const G=(GOP.plan&&GOP.plan.go)||{};if(G.running)return;
  if(!force&&HL.h&&Date.now()-HL.t<60000&&HL.go===G.finished)return;HL.t=Date.now();HL.go=G.finished;
  try{HL.h=await api("/api/health")}catch(e){return}hlRender()}
function hlRender(){const h=HL.h,el=$("health");if(!h||!el)return;const G=(GOP.plan&&GOP.plan.go)||{};if(G.running){el.innerHTML="";return}
  const bad=h.sets.filter(x=>!x.ok);if(!bad.length&&!h.so808_old){el.innerHTML="";return}
  el.innerHTML=`<div class="cd"><div class="godone">CHECK-UP · ${h.ok} RIGHT${h.warn?` · ${h.warn} TO LOOK AT`:""}${h.bad?` · ${h.bad} WRONG`:""}</div>
   ${h.so808_old?`<p class="fz" style="color:#9b1e3c">Pocket Track-ID is ${esc(h.so808)}: close it and open it again so it updates.</p>`:""}
   ${bad.length?`<div class="golist">${bad.map(x=>`<div class="gorow ${x.bad.length?"error":""}"><div class="gn"><b>${esc(x.name)}</b><small>${[...x.bad.map(b=>"✕ "+b),...x.warn.map(w=>"? "+w)].map(esc).join("<br>")}</small></div></div>`).join("")}</div>`:
     `<p class="fz muted" style="font-size:17px">Every set's list, date, heard minutes and Track-ID result check out.</p>`}</div>`}
/* ======================================================= CARD: clear the H6 card once GO has it all */
let CD={p:null,on:{},keep:{},sure:false,seen:""};
async function cdLoad(){try{CD.p=await api("/api/card")}catch(e){return}
  for(const r of CD.p.rows){if(!(r.take in CD.on))CD.on[r.take]=r.on;if(!(r.take in CD.keep))CD.keep[r.take]=r.keep}
  cdRender()}
function cdRender(){const p=CD.p,el=$("card");if(!p||!el)return;const j=p.job||{};const G=GOP.plan&&GOP.plan.go||{};
  if(j.busy){el.innerHTML=`<div class="cd"><div class="godone">${esc(j.step||"CLEARING CARD")} · ${j.done|0}/${j.total}</div><p class="fz muted">Leave the card in until this says done.</p></div>`;return}
  const res=j.result&&j.result.at!==CD.seen?j.result:null;
  const head=res?`<div class="godone">✓ CARD CLEARED ${esc(res.at)} · ${res.cleared.length} RECORDING${res.cleared.length===1?"":"S"}</div>
    ${res.kept.length?`<p class="fz">Raw WAV kept: ${res.kept.map(k=>esc(k.split(/[\\/]/).pop())).join(" · ")}</p>`:""}
    ${res.problems.length?`<p class="fz" style="color:#9b1e3c">Left on the card: ${res.problems.map(esc).join(" · ")}</p>`:""}
    <button class="btn" onclick="CD.seen=CD.p.job.result.at;cdRender()">OK</button>`:"";
  if(G.running||p.go_busy||!p.rows.length){el.innerHTML=head?`<div class="cd">${head}</div>`:"";return}
  const on=p.rows.filter(r=>CD.on[r.take]),gb=on.reduce((a,r)=>a+r.gb,0),kgb=on.filter(r=>CD.keep[r.take]).reduce((a,r)=>a+r.gb,0);
  const nb=p.rows.filter(r=>r.brought).length;
  el.innerHTML=`<div class="cd">${head}<div class="godone">H6 CARD · ${nb} RECORDING${nb===1?"":"S"} ALREADY IN</div>
   <p class="fz" style="font-size:19px">Clear them so your next set starts on an empty card. Your sets are safe as MP3s in my sets. Tick <b>KEEP RAW</b> to put the untouched WAV on this PC first (${esc(p.raw_dir)}${p.free_gb!=null?`, ${p.free_gb} GB free`:""}).</p>
   <div class="golist">${p.rows.map(r=>`<div class="gorow ${CD.on[r.take]?"":"off"}"><input type="checkbox" ${CD.on[r.take]?"checked":""} onchange="CD.on[this.dataset.t]=this.checked;CD.sure=false;cdRender()" data-t="${esc(r.take)}" title="clear it from the card">
     <div class="gn"><b>${esc(r.set||r.rec)}</b><small>${esc(r.rec)} · ${esc(r.length)} · ${r.gb} GB · ${esc(r.note)}</small></div>
     <label class="kr"><input type="checkbox" ${CD.keep[r.take]?"checked":""} onchange="CD.keep[this.dataset.t]=this.checked;CD.sure=false;cdRender()" data-t="${esc(r.take)}">KEEP RAW</label></div>`).join("")}</div>
   ${on.length?(CD.sure?`<button class="gobtn" onclick="cdClear()">SURE? CLEAR ${on.length}<small>DELETES ${gb.toFixed(1)} GB FROM THE CARD${kgb?` · ${kgb.toFixed(1)} GB KEPT FIRST`:""}</small></button> <button class="btn" style="margin-left:12px" onclick="CD.sure=false;cdRender()">CANCEL</button>`:
     `<button class="btn" onclick="CD.sure=true;cdRender()">CLEAR ${on.length} FROM THE CARD…</button>`):""}
   ${p.waiting?`<p class="fz muted" style="font-size:17px">${p.waiting} recording${p.waiting===1?" is":"s are"} still waiting for GO and stay${p.waiting===1?"s":""} on the card.</p>`:""}</div>`}
async function cdClear(){const p=CD.p;const clear=p.rows.filter(r=>CD.on[r.take]).map(r=>r.take),keep=clear.filter(t=>CD.keep[t]);
  CD.sure=false;try{await api("/api/card",{clear,keep});beep(SFX.keep);clearTimeout(LB.poll);lbPoll();cdLoad()}catch(e){cdLoad()}}
/* ======================================================= FUSE: bring a set in (card + sticks are only read) */
let FZ={cin:"",cout:"",replace:true,b2b:false,partner:"",master:true,trim:true,g:null,take:null,hist:"",hist2:"",tracks:[],bpm:"",word:"",name:"",edited:false,t:null};
function fzLen(s){if(!s)return"?";s=Math.round(s);const h=Math.floor(s/3600),m=Math.floor(s%3600/60);return h?`${h}h ${String(m).padStart(2,"0")}m`:`${m} min`}
function fzDrive(r){return String(r||"").replace(/[\\/]+$/,"")}
async function loadFuse(){clearTimeout(FZ.t);if(!$("fz-hand").open)return;
  try{FZ.g=await api("/api/gear")}catch(e){return}
  const g=FZ.g,takes=g.recorders.flatMap(r=>r.takes.map(t=>({...t,root:r.root})));
  if(!takes.length){$("fz-takes").innerHTML=`<p class="muted">Plug in the H6 SD card and your XDJ stick(s). Crate Boy looks every few seconds.</p>`;$("fz-pick").innerHTML="";}
  else{if(!FZ.take||!takes.find(t=>t.id===FZ.take))fzTake(takes[0].id,true);
    $("fz-takes").innerHTML=takes.slice(0,24).map(t=>`<button class="${t.id===FZ.take?"on":""}" onclick="fzTake(this.dataset.id)" data-id="${esc(t.id)}">${esc(t.name)} · ${fzLen(t.secs)}${t===takes[0]?" · NEWEST":""}<br><small>${t.when?"🕒 "+esc(t.when)+"<br>":""}${t.file&&!t.file.toUpperCase().startsWith(t.name.toUpperCase())?esc(t.file)+"<br>":""}${t.brought?"✓ brought in as "+esc(t.brought.name):"not brought in yet"}${fzSugTxt(t)}</small></button>`).join("");
    if(!$("fz-pick").innerHTML)fzRender()}
  if(view==="sets")FZ.t=setTimeout(()=>{if(!FZ.g||!(LB.srv&&LB.srv.gear&&LB.srv.gear.busy))loadFuse();else FZ.t=setTimeout(loadFuse,3000)},6000)}
function fzSecs(v){v=String(v||"").trim();if(!v)return "";const p=v.split(":").map(Number);if(p.some(isNaN))return null;return p.reduce((a,x)=>a*60+x,0)}
function fzMs(s){s=Math.round(s||0);return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")}
function fzPlan(p){if(!p||!p.trim)return p&&p.master?" Mastered.":"";
  return ` ${p.master?"Mastered, ":""}cut ${fzMs(p.cut_in)} at the start${p.cut_out<p.secs-1?`, ${fzMs(p.secs-p.cut_out)} at the end`:""}, fade in ${p.fade_in} s, fade out ${p.fade_out} s${p.abrupt_end?" (the recording stopped mid-track)":""}. Now ${fzLen(p.out_secs)}.`}
function fzDraw(env,p,label){if(!env||!env.avg||!env.avg.length)return"";
  const id="fzc"+Math.random().toString(36).slice(2);setTimeout(()=>{const c=$(id);if(!c)return;const W=c.width=c.clientWidth*2,H=c.height=140,x=c.getContext("2d"),cs=getComputedStyle(document.body),
    g0=cs.getPropertyValue("--g0")||"#0f380f",g1=cs.getPropertyValue("--g1")||"#306230",g2=cs.getPropertyValue("--g2")||"#8bac0f";
    const n=env.avg.length,bw=W/n,y=v=>H-(Math.max(0,v+60)/60)*H;
    for(let i=0;i<n;i++){x.fillStyle=g2;x.fillRect(i*bw,y(env.top[i]),Math.ceil(bw),H-y(env.top[i]));x.fillStyle=g0;x.fillRect(i*bw,y(env.avg[i]),Math.ceil(bw),H-y(env.avg[i]))}
    if(p){const X=t=>t/env.secs*W;x.fillStyle="rgba(155,30,60,.35)";
      if(p.cut_in>0)x.fillRect(0,0,X(p.cut_in),H);if(p.cut_out<env.secs)x.fillRect(X(p.cut_out),0,W-X(p.cut_out),H);
      x.strokeStyle="#9b1e3c";x.lineWidth=3;x.beginPath();x.moveTo(X(p.cut_in),H);x.lineTo(X(p.cut_in+p.fade_in),0);x.moveTo(X(p.cut_out-p.fade_out),0);x.lineTo(X(p.cut_out),H);x.stroke()}},0);
  return `<div class="fz" style="margin:4px 0 2px">${label}</div><canvas id="${id}" style="width:100%;height:70px;border:3px solid var(--g0);background:var(--g3)"></canvas>`}
async function fzWave(){const t=fzTakeObj(),el=$("fz-wave");if(!t||!el)return;
  try{const r=await api("/api/gear/preview?take="+encodeURIComponent(t.id));const b=r.before;
    el.innerHTML=b&&b.env?fzDraw(b.env,b,`BEFORE · red = cut, slopes = fades ·${fzPlan(Object.assign({trim:true,out_secs:b.cut_out-b.cut_in},b))}`)+(r.after?fzDraw(r.after,null,"AFTER (mastered)"):""):`<span class="muted fz">Press SHOW CUTS to see where it would cut and fade (takes a short listen, the card is only read).</span>`}catch(e){}}
async function fzPreview(){const t=fzTakeObj();if(!t)return;try{await api("/api/gear/preview",{take:t.id});clearTimeout(LB.poll);lbPoll();
  const w=async()=>{const j=await api("/api/gear");if(j.job&&j.job.busy){$("fz-wave").innerHTML=`<span class="muted fz">Listening … ${j.job.done}%</span>`;return setTimeout(w,1500)}fzWave()};setTimeout(w,800)}catch(e){}}
function fzSugTxt(t){const sg=t.suggest||[];if(!sg.length)return "<br>no stick history fits";
  return "<br>list: "+sg.map(x=>{const st=(FZ.g.sticks.find(s=>s.root===x.root)||{histories:[]}),h=st.histories.find(h=>h.id===x.id);return esc(fzDrive(x.root))+" "+esc(h?h.name.replace("HISTORY ",""):x.id)+(x.sure?" ★★":" ★")}).join(" + ")}
function fzQc(qc){if(!qc)return"";if(qc.ok)return"Checked: plays clean, no gaps or clicks.";if(qc.ok===null)return"(The check could not run.)";
  const h=qc.holes||[],rec=h.filter(x=>x.in_recording).length;
  return "⚠ "+(qc.problems||[]).slice(0,4).join("; ")+(h.length?(rec===h.length?" (already in the recording on the card)":rec?` (${rec} of them already in the recording)`:" (made by the conversion: bring it in again)"):"")}
function fzTakeObj(){const g=FZ.g;return g?g.recorders.flatMap(r=>r.takes).find(t=>t.id===FZ.take):null}
async function fzTake(id,auto){FZ.take=id;FZ.edited=false;FZ.cin="";FZ.cout="";const t=fzTakeObj();
  const sg=(t&&t.suggest||[]);FZ.hist=sg[0]?sg[0].root+"|"+sg[0].id:"";FZ.hist2=sg[1]?sg[1].root+"|"+sg[1].id:"";
  document.querySelectorAll("#fz-takes button").forEach(b=>b.classList.toggle("on",b.dataset.id===id));
  await fzHist(FZ.hist)}
async function fzHist(v,v2){FZ.hist=v;if(v2!==undefined)FZ.hist2=v2;if(!v)FZ.hist2="";FZ.tracks=[];FZ.bpm="";FZ.style="";FZ.arc="";
  if(v){const [root,id]=v.split("|"),[root2,id2]=(FZ.hist2||"|").split("|");try{const r=await api(`/api/gear/history?root=${encodeURIComponent(root)}&id=${id}&root2=${encodeURIComponent(root2||"")}&id2=${id2||""}`);FZ.tracks=r.tracks||[];FZ.bpm=r.bpm||"";FZ.style=r.style||"";FZ.arc=r.arc||""}catch(e){}}
  fzRender()}
function fzAuto(){const t=fzTakeObj()||{},d=new Date(),dd=t.day||(String(d.getDate()).padStart(2,"0")+"."+String(d.getMonth()+1).padStart(2,"0")+"."+d.getFullYear());
  const me=FZ.me||(FZ.g&&FZ.g.me)||"me",b2b=FZ.b2b&&FZ.partner.trim()?`${me} b2b ${FZ.partner.trim()}`:"";
  return [dd,b2b,FZ.word,FZ.bpm,FZ.style||(!FZ.word&&!FZ.bpm?"set":""),[t.length,FZ.arc].filter(Boolean).join(" ")].filter(Boolean).join(" - ")}
function fzRender(){const t=fzTakeObj();if(!t){$("fz-pick").innerHTML="";return}
  const g=FZ.g,sug=new Map((t.suggest||[]).map(s=>[s.root+"|"+s.id,s.sure]));
  const optsFor=(sel,skipRoot)=>g.sticks.filter(s=>s.root!==skipRoot).flatMap(s=>s.histories.slice().reverse().map(h=>{const v=s.root+"|"+h.id;
    return `<option value="${esc(v)}" ${v===sel?"selected":""}>${sug.has(v)?(sug.get(v)?"★★ ":"★ "):""}${esc(fzDrive(s.root))} ${esc(h.name)} · ${h.n} tracks · ${esc(h.first)}</option>`}));
  const opts=optsFor(FZ.hist,""),r1=(FZ.hist||"|").split("|")[0],opts2=FZ.hist&&g.sticks.length>1?optsFor(FZ.hist2,r1):[];
  if(!FZ.edited)FZ.name=fzAuto();
  const busy=LB.srv&&LB.srv.gear&&LB.srv.gear.busy;
  $("fz-pick").innerHTML=`<h3>${esc(t.name)} · ${fzLen(t.secs)}</h3>
   ${t.brought?`<p class="fz">✓ Already brought in as <b>${esc(t.brought.name)}</b> (${esc(t.brought.on)}).${fzPlan(t.brought.plan)} ${fzQc(t.brought.check)} To make it again, tick "replaces" further down.</p>`:""}
   <p class="fz" style="margin:6px 0">TRACKLIST FROM THE STICK<br><select onchange="fzHist(this.value)" style="width:100%"><option value="">none: Track-ID finds the tracks by listening</option>${opts.join("")}</select>
   ${opts2.length?`<br><span style="display:block;margin-top:6px">ALSO FROM THE OTHER STICK (optional)</span><select onchange="fzHist(FZ.hist,this.value)" style="width:100%"><option value="">nothing from the other stick</option>${opts2.join("")}</select>`:""}
   <br><small class="muted">★★ = sure match, ★ = likely, picked by lining up the card's recordings with each stick's histories in play order (plus your phone notes and set lists). Each stick only knows the tracks loaded from it; in a b2b the other DJ's tracks stay gaps.</small></p>
   ${FZ.tracks.length?`<div class="fzlist">${FZ.tracks.map(x=>`<div class="${x.stars?"":"u"}">${x.n}. ${esc(x.artist)} - ${esc(x.title)}${x.stars?" · "+"★".repeat(x.stars):" · to rate"}${x.placed?" · other stick, spot guessed by BPM":""}</div>`).join("")}</div>`:""}
   <p class="fz" style="margin:10px 0 4px">NAME IN TRACK-ID</p>
   <input id="fz-word" placeholder="optional: the night's name" value="${esc(FZ.word)}" oninput="FZ.word=this.value;if(!FZ.edited){FZ.name=fzAuto();$('fz-name').value=FZ.name}" style="width:100%;margin-bottom:6px">
   <label class="fz" style="display:block;margin:2px 0 6px"><input type="checkbox" ${FZ.b2b?"checked":""} onchange="FZ.b2b=this.checked;fzRender()"> B2B</label>
   ${FZ.b2b?`<input id="fz-b2b" list="fz-partners" placeholder="b2b with who?" value="${esc(FZ.partner)}" oninput="FZ.partner=this.value;if(!FZ.edited){FZ.name=fzAuto();$('fz-name').value=FZ.name}" style="width:100%;margin-bottom:6px">
   ${g.me?"":`<input placeholder="your DJ name (asked once)" value="${esc(FZ.me||"")}" oninput="FZ.me=this.value;if(!FZ.edited){FZ.name=fzAuto();$('fz-name').value=FZ.name}" style="width:100%;margin-bottom:6px">`}
   <datalist id="fz-partners">${(g.b2b_partners||[]).map(p=>`<option value="${esc(p)}">`).join("")}</datalist>`:""}
   <input id="fz-name" value="${esc(FZ.name)}" oninput="FZ.name=this.value;FZ.edited=true" style="width:100%">
   <p class="fz" style="margin:10px 0 4px">START + END <button class="btn sm" onclick="fzPreview()" ${busy?"disabled":""}>SHOW CUTS</button></p>
   <div id="fz-wave"></div>
   <p class="fz" style="margin:6px 0 0">BY HAND (optional, time in the recording): START <input id="fz-cin" placeholder="auto" value="${esc(FZ.cin)}" oninput="FZ.cin=this.value" style="width:110px"> END <input id="fz-cout" placeholder="auto" value="${esc(FZ.cout)}" oninput="FZ.cout=this.value" style="width:110px">
   <br><small class="muted">e.g. 1:09:18. A soft fade lands right there.</small></p>
   <p class="fz" style="margin:10px 0 0"><label><input type="checkbox" ${FZ.master?"checked":""} onchange="FZ.master=this.checked"> MASTER with your Ableton set chain</label><br>
   <label><input type="checkbox" ${FZ.trim?"checked":""} onchange="FZ.trim=this.checked"> TIDY START + END (cut the quiet bits, fade where it sounds better)</label></p>
   ${t.brought?`<div style="margin-top:12px;display:flex;gap:10px;align-items:center"><button class="btn dark" onclick="fzRetrack()" ${busy?"disabled":""}>CHANGE TRACKLIST ▶</button>
   <span class="muted fz">Puts the list picked above next to <b>${esc(t.brought.name)}</b> (old list kept as backup, no new MP3). Then run Pocket Track-ID on it again, with Shazam on, so it checks the list.</span></div>`:""}
   ${t.brought?`<p class="fz" style="margin:12px 0 0"><label><input type="checkbox" ${FZ.replace?"checked":""} onchange="FZ.replace=this.checked"> BRING IN AGAIN replaces <b>${esc(t.brought.name)}</b> (the old MP3 + list stay next to it as .old)</label></p>`:""}
   <div style="margin-top:12px;display:flex;gap:10px;align-items:center"><button class="btn ${t.brought?"":"dark"}" onclick="fzBring()" ${busy||!g.dest_ok?"disabled":""}>BRING IN ▶</button>
   <span class="muted fz" id="fz-msg">${busy?"Bringing in "+esc(LB.srv.gear.name)+" …":"Makes an MP3 320 in Track-ID's my sets with the tracklist next to it. The recording on the card and the stick are only read, never changed."}</span></div>`;fzWave()}
async function fzRetrack(){const t=fzTakeObj();if(!t)return;const [root,hid]=(FZ.hist||"|").split("|");
  const h=FZ.g.sticks.find(s=>s.root===root),hname=h?(h.histories.find(x=>String(x.id)===hid)||{}).name:"";
  try{const [root2,hid2]=(FZ.hist2||"|").split("|");const r=await api("/api/gear/retrack",{take:t.id,root:FZ.hist?root:"",hid:FZ.hist?hid:"",root2:FZ.hist?root2:"",hid2:FZ.hist?hid2:"",hname});beep(SFX.keep);
    toast(r.tracks?`✓ New tracklist (${r.tracks} tracks). Now run Pocket Track-ID on it again.`:"✓ Tracklist removed: Track-ID will find the tracks by listening.",7000);$("fz-pick").innerHTML="";loadFuse()}catch(e){}}
async function fzBring(){const t=fzTakeObj();if(!t)return;const ci=fzSecs(FZ.cin),co=fzSecs(FZ.cout);
  if(ci===null||co===null){toast("Write the times like 1:09:18");return}const [root,hid]=(FZ.hist||"|").split("|");
  const h=FZ.g.sticks.find(s=>s.root===root),hname=h?(h.histories.find(x=>String(x.id)===hid)||{}).name:"";
  try{const [root2,hid2]=(FZ.hist2||"|").split("|");const r=await api("/api/gear/bring",{take:t.id,root:FZ.hist?root:"",hid:FZ.hist?hid:"",root2:FZ.hist?root2:"",hid2:FZ.hist?hid2:"",hname,name:FZ.name,master:FZ.master,trim:FZ.trim,b2b:FZ.b2b?FZ.partner.trim():"",me:FZ.me||"",cut_in:ci,cut_out:co,replace:!!(t.brought&&FZ.replace)});
    beep(SFX.tick);toast("Bringing in "+r.name);clearTimeout(LB.poll);lbPoll();fzWait(r.name)}catch(e){}}
async function fzWait(name){try{const j=await api("/api/gear");const job=j.job||{};
  if(job.busy){$("fz-msg")&&($("fz-msg").textContent=`${({LISTENING:"Listening to",MASTERING:"Mastering",COPYING:"Copying",CHECKING:"Checking"})[job.step]||"Bringing in"} ${name} … ${job.total?Math.round(100*job.done/job.total):0}%`);return setTimeout(()=>fzWait(name),2000)}
  if(job.error){toast("Could not bring it in: "+job.error,6000);return}
  const qc=job.result&&job.result.check;
  toast(`✓ ${name} is in Track-ID's my sets${job.result&&job.result.tracks?" with "+job.result.tracks+" tracks":""}. ${fzQc(qc)}`,qc&&qc.ok===false?15000:7000);FZ.last=job.result;FZ.g=j;$("fz-pick").innerHTML="";loadFuse()}catch(e){}}

/* ======================================================= PLAY: a set opens in RATE, the phone page inside this window (/phone/) */
function player(set){if(view!=="play")return show("play"),set&&player(set);const f=$("rp"),go=()=>{f.contentWindow.focus();if(set)f.contentWindow.pcSet(set)};
  if(!f.src){f.onload=()=>{f._on=1;go()};f.src="/phone/?pc"}else if(f._on)go();else f.addEventListener("load",go,{once:true})}
document.addEventListener("play",()=>{const w=$("rp").contentWindow;if($("rp")._on)w.document.querySelectorAll("audio").forEach(a=>a.pause())},true);
async function plLoad(){try{const r=await api("/api/play/sets");
  $("pl-sets").innerHTML=r.sets.map(s=>`<div class="it" style="cursor:pointer;display:flex;gap:8px;align-items:center" data-n="${esc(s.name)}" onclick="player(this.dataset.n)"><span style="flex:1">▶ ${esc(s.name)}</span><span class="muted">${s.analysed?`${s.tracks.length} tracks${s.to_rate?" · "+s.to_rate+" to rate":" · all rated ✓"}`:"no tracklist yet: run it in Pocket Track-ID"}</span>${s.analysed?` <button class="btn sm" onclick="event.stopPropagation();plFull(this.parentNode.dataset.n)">FULL LIST</button>`:""}</div>`).join("")||'<p class="muted">No sets yet. GO above brings them in.</p>'}catch(e){return}
  try{COUCHS=await api("/api/play/couch")}catch(e){}plCouchDraw()}
let COUCHS={on:false,url:""};
/* the whole set with times and numbers; in a b2b, paste the other one's list and it fills their stretches */
let FULL={};
async function plFull(name,text){try{FULL=text===undefined?await api("/api/play/full?set="+encodeURIComponent(name)):await api("/api/play/partner",{set:name,text});FULL.set=name}catch(e){return}
  const hm=s=>Math.floor(s/3600)+":"+String(Math.floor(s%3600/60)).padStart(2,"0")+":"+String(Math.floor(s%60)).padStart(2,"0");
  FULL.text=FULL.rows.map(r=>`${r.est?"~":""}${hm(r.t)}  ${r.artist} - ${r.title}  [${r.who}]`).join("\n")+"\n\n"+FULL.stats.map(s=>s[0]+": "+s[1]).join("\n");
  $("pl-full").innerHTML=`<h3>${esc(name)}</h3><p class="fz" style="margin:0 0 4px">B2B? Paste their list, one “Artist - Title” per line:</p>
   <textarea id="pl-partner" rows="5" style="width:100%">${esc(FULL.partner)}</textarea>
   <div><button class="btn sm" onclick="plFull(FULL.set,$('pl-partner').value)">ADD THEIR LIST</button> <button class="btn sm" onclick="navigator.clipboard.writeText(FULL.text).then(()=>toast('Copied'))">COPY ALL</button> <button class="btn sm" onclick="$('pl-full').innerHTML=''">CLOSE</button></div>
   <p class="fz muted">~ = time estimated: their list has an order, no minutes.</p>
   <pre style="white-space:pre-wrap;user-select:text">${esc(FULL.text)}</pre>`;
  if(text!==undefined){toast("Saved with the set");plLoad()}else $("pl-full").scrollIntoView()}
async function plCouch(on,newKey){try{COUCHS=await api("/api/play/couch",{on,new_key:!!newKey})}catch(e){}plCouchDraw()}
function plCouchDraw(){const el=$("pl-couch");if(!el)return;el.classList.toggle("on",COUCHS.on);
  el.innerHTML=COUCHS.on?`<p class="fz" style="margin:0 0 6px">Open this on your phone (same Wi-Fi as the PC):</p>
   <div style="font-size:19px;word-break:break-all;background:var(--g0);color:var(--g3);padding:8px;user-select:all">${esc(COUCHS.url)}</div>
   <p class="fz muted" style="margin:6px 0">It's also in Crate Boy Pocket (RATE → MUSIC → SETS → COUCH) after the next sync. The phone sees the tracklist and sends stars, nothing else. If Windows asks about Crate Boy and networks: Allow on private networks.</p>
   <button class="btn sm" onclick="plCouch(false)">PHONE OFF</button> <button class="btn sm" onclick="plCouch(true,true)">NEW LINK</button>`:
   `<p class="fz" style="margin:0 0 8px">Follow the set on your phone: live tracklist, ⏯ ⏭ and a rate pop-up 45 s into every track that still needs stars.</p><button class="btn" onclick="plCouch(true)">PHONE ON</button>${COUCHS.error?`<p class="fz">Could not open: ${esc(COUCHS.error)}</p>`:""}`}
