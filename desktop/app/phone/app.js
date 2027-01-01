/* Crate Boy Pocket - phone recorder for the owner's library notes and DJ sets.
   Audio is kept in the phone's own storage (IndexedDB) until it has reached the private inbox on GitHub.
   No legend or word lists live in this public code: they're loaded from the private repo after connecting. */
"use strict";
const APP_VERSION = "3.4";
const CFG_KEY = "cb-cfg", LEG_KEY = "cb-legend";
const PART_MS = +(localStorage.getItem("cb-part-ms") || 5 * 60 * 1000), SLICE_MS = 5000, MIN_NOTE_MS = 600;
const $ = s => document.querySelector(s);
const S = { cfg: load(CFG_KEY), legend: load(LEG_KEY), view: "tap", stream: null, sending: false };

function load(k){ try { return JSON.parse(localStorage.getItem(k) || "null"); } catch(e){ return null; } }
function save(k, v){ try { v ? localStorage.setItem(k, JSON.stringify(v)) : localStorage.removeItem(k); } catch(e){} }
function toast(t, ms = 2600){ const e = $("#toast"); e.textContent = t; e.style.display = "block"; clearTimeout(e._t); e._t = setTimeout(() => e.style.display = "none", ms); }
function esc(s){ return String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }
function uid(){          // second, millisecond (2 letters), chance (2): a correction sorts after its first try, also within one second
  const d = new Date(); return d.toISOString().replace(/[-:T.Z]/g, "").slice(0, 14) + d.getMilliseconds().toString(36).padStart(2, "0") + Math.random().toString(36).slice(2, 4).padEnd(2, "0"); }
function hms(ms){ const s = Math.floor(ms / 1000); return Math.floor(s / 3600) + ":" + String(Math.floor(s % 3600 / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); }
/* the same page inside Crate Boy on the PC (/phone/?pc): tracks and sets come from its disk, ratings go straight to it */
const PC = location.search === "?pc" && /^(127\.0\.0\.1|localhost)$/.test(location.hostname);
async function pcApi(path, d){
  const r = await fetch("/api/" + path, d && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) });
  if (!r.ok) throw Object.assign(new Error("PC " + r.status), { status: r.status }); return r.json(); }
function buzz(p){ try { navigator.vibrate && navigator.vibrate(p); } catch(e){} }

/* ------------------------------------------------------------ storage (IndexedDB) */
let dbp = null;
function db(){
  return dbp || (dbp = new Promise((ok, no) => {
    const r = indexedDB.open("crateboy", 1);
    r.onupgradeneeded = () => { r.result.createObjectStore("items", { keyPath: "id" }); r.result.createObjectStore("chunks", { keyPath: "k" }); };
    r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
  }));
}
async function tx(store, mode, fn){
  const d = await db();
  return new Promise((ok, no) => { const t = d.transaction(store, mode); const st = t.objectStore(store); const res = fn(st); t.oncomplete = () => ok(res && res.result !== undefined ? res.result : res); t.onerror = () => no(t.error); });
}
const putItem = it => tx("items", "readwrite", s => s.put(it));
const getItem = id => tx("items", "readonly", s => s.get(id));
const allItems = () => tx("items", "readonly", s => s.getAll());
const delItem = id => tx("items", "readwrite", s => s.delete(id));
const putChunk = (k, blob) => tx("chunks", "readwrite", s => s.put({ k, blob }));
async function chunksOf(prefix){
  const d = await db();
  return new Promise((ok, no) => {
    const out = []; const t = d.transaction("chunks", "readonly");
    const r = t.objectStore("chunks").openCursor(IDBKeyRange.bound(prefix, prefix + "￿"));
    r.onsuccess = () => { const c = r.result; if (c){ out.push(c.value); c.continue(); } };
    t.oncomplete = () => ok(out.sort((a, b) => a.k.localeCompare(b.k, undefined, { numeric: true })).map(x => x.blob));
    t.onerror = () => no(t.error);
  });
}
async function delChunks(prefix){
  const d = await db();
  return new Promise(ok => { const t = d.transaction("chunks", "readwrite");
    const r = t.objectStore("chunks").openCursor(IDBKeyRange.bound(prefix, prefix + "￿"));
    r.onsuccess = () => { const c = r.result; if (c){ c.delete(); c.continue(); } }; t.oncomplete = ok; });
}

/* ------------------------------------------------------------ microphone */
const MIME = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find(m => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || "";
const EXT = MIME.includes("mp4") ? "m4a" : "webm";
async function mic(){
  if (S.stream && S.stream.getAudioTracks().some(t => t.readyState === "live")) return S.stream;
  S.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: true } });
  meter(S.stream);
  return S.stream;
}
let analyser = null;
function meter(stream){
  try {
    const ac = new (window.AudioContext || window.webkitAudioContext)();
    analyser = ac.createAnalyser(); analyser.fftSize = 1024;
    ac.createMediaStreamSource(stream).connect(analyser);
    const buf = new Float32Array(analyser.fftSize);
    (function tick(){ if (!stream.active){ ac.close(); return; } analyser.getFloatTimeDomainData(buf); let s = 0; for (const v of buf) s += v * v;
      const db = 20 * Math.log10(Math.sqrt(s / buf.length) + 1e-9); $("#lvl").style.width = Math.max(0, Math.min(100, (db + 60) / 60 * 100)) + "%";
      requestAnimationFrame(tick); })();
  } catch(e){}
}

/* ------------------------------------------------------------ the red button: hold to record a note, on every tab */
let note = null, held = false;
const nowPlaying = () => fpOn() ? FP.tracks[LS.active.i] : (SETS.on && !PL.gap && PL.set && PL.set.tracks[PL.cur]) || null;
async function holdStart(e){
  e.preventDefault();
  if (note || rec) return;
  held = true; const t = nowPlaying();                          // a hint for the PC, taken when the press starts
  const quiet = [fpA, $("#pl-audio")].filter(a => !a.paused); quiet.forEach(a => { a.volume = .08; if (a.volume > .5) a.pause(); });      // on an iPad the page cannot set the volume
  const loud = () => quiet.forEach(a => { a.volume = 1; if (a.paused && !a.ended) a.play().catch(() => {}); });
  try { await mic(); } catch(err){ loud(); toast("Microphone blocked. Allow it in the browser settings."); return; }
  if (!held){ loud(); micOff(); return; }      // let go before the microphone was ready
  const chunks = []; const mr = new MediaRecorder(S.stream, MIME ? { mimeType: MIME, audioBitsPerSecond: 48000 } : undefined);
  note = { mr, chunks, loud, t, t0: Date.now(), at: new Date().toISOString() };
  mr.ondataavailable = ev => ev.data.size && chunks.push(ev.data);
  mr.start(1000);
  $("#hold").classList.add("rec"); $("#recbar").classList.add("on"); $("#toast").style.display = "none"; buzz(30);
  const clock = () => $("#hold-t").textContent = "● RECORDING " + ((Date.now() - note.t0) / 1000).toFixed(1) + (t ? " · " + t.title : ""); clock();
  note.timer = setInterval(clock, 100);
}
function micOff(){ if (S.stream && !rec){ S.stream.getTracks().forEach(x => x.stop()); S.stream = null; } }      // else headphones stay in call sound
async function holdEnd(e){
  e && e.preventDefault(); held = false;
  if (!note) return;
  const n = note; note = null;
  clearInterval(n.timer); $("#hold").classList.remove("rec"); $("#recbar").classList.remove("on");
  await new Promise(ok => { n.mr.onstop = ok; n.mr.stop(); });
  micOff(); n.loud();
  const dur = Date.now() - n.t0;
  if (dur < MIN_NOTE_MS){ toast("Too short, nothing saved. Hold the button while you talk."); buzz([20, 40, 20]); return; }
  buzz(60);
  const id = uid();
  await putChunk(id + ":0:0", new Blob(n.chunks, { type: MIME || "audio/webm" }));
  await putItem({ id, kind: "note", recordedAt: n.at, dur, mime: MIME, ext: EXT, status: "new", ...(n.t ? { playingTitle: n.t.title, playingArtist: n.t.artist || "" } : {}) });
  toast("Voice note saved · " + (dur / 1000).toFixed(1) + " s");
  render(); sendAll();
}

/* ------------------------------------------------------------ SET: long recording in parts */
let rec = null, wake = null;
async function keepAwake(){ try { if ("wakeLock" in navigator) wake = await navigator.wakeLock.request("screen"); } catch(e){} }
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && rec) keepAwake(); });

async function setStart(resumeId){
  if (rec || note) return;
  try { await mic(); } catch(err){ toast("Microphone blocked. Allow it in the browser settings."); return; }
  let it = resumeId ? await getItem(resumeId) : null;
  if (!it){
    it = { id: uid(), kind: "set", name: $("#set-name").value.trim(), setStarted: new Date().toISOString(), parts: [], state: "recording", ext: EXT, mime: MIME };
  }
  it.state = "recording"; await putItem(it);
  rec = { id: it.id, paused: false };
  S.stream.getAudioTracks().forEach(t => t.onended = () => interrupted("The microphone stopped"));
  await keepAwake();
  await nextPart();
  $("#booth").classList.add("on"); boothTick();
  render();
}
async function nextPart(){
  const it = await getItem(rec.id);
  const no = it.parts.length + 1;
  it.parts.push({ no, started: new Date().toISOString(), ended: null, sent: false, final: false });
  await putItem(it);
  const mr = new MediaRecorder(S.stream, MIME ? { mimeType: MIME, audioBitsPerSecond: 48000 } : undefined);
  let seq = 0;
  mr.ondataavailable = async ev => { if (ev.data.size){ await putChunk(`${rec ? rec.id : it.id}:${String(no).padStart(4, "0")}:${String(seq++).padStart(5, "0")}`, ev.data); $("#b-save").textContent = "saved " + new Date().toLocaleTimeString().slice(0, 5); } };
  mr.onerror = () => interrupted("The recorder failed");
  mr.start(SLICE_MS);
  rec.mr = mr; rec.no = no; rec.partT0 = Date.now();
  clearTimeout(rec.rot); rec.rot = setTimeout(rotate, PART_MS);
}
async function endPart(final){
  if (!rec || !rec.mr) return;
  clearTimeout(rec.rot);
  const mr = rec.mr; rec.mr = null;
  if (mr.state !== "inactive") await new Promise(ok => { mr.onstop = ok; mr.stop(); });
  const it = await getItem(rec.id);
  const p = it.parts.find(x => x.no === rec.no);
  if (p){ p.ended = new Date().toISOString(); p.final = !!final; }
  await putItem(it);
}
async function rotate(){ if (!rec || rec.paused) return; await endPart(false); await nextPart(); sendAll(); }
async function setPause(){
  if (!rec) return;
  if (!rec.paused){ rec.paused = true; await endPart(false); $("#b-pause").textContent = "RESUME"; $("#b-rec").textContent = "❚❚ PAUSED"; sendAll(); }
  else { rec.paused = false; await nextPart(); $("#b-pause").textContent = "PAUSE"; $("#b-rec").textContent = "● REC"; }
}
async function setStop(){
  if (!rec) return;
  if (!confirm("Stop the set?")) return;
  if (!rec.paused) await endPart(true);
  else { const it = await getItem(rec.id); const last = it.parts[it.parts.length - 1]; if (last) last.final = true; await putItem(it); }
  const it = await getItem(rec.id); it.state = "done"; await putItem(it);
  rec = null; try { wake && wake.release(); } catch(e){}
  $("#booth").classList.remove("on"); buzz([60, 60, 60]); toast("Set saved. Sending it to the PC…");
  render(); sendAll();
}
async function interrupted(why){
  if (!rec) return;
  const id = rec.id; try { await endPart(false); } catch(e){}
  const it = await getItem(id); it.state = "interrupted"; await putItem(it);
  rec = null; $("#booth").classList.remove("on"); buzz([200, 100, 200]);
  toast(why + ". Tap RESUME to continue the same set.", 5000); render(); sendAll();
}
function boothTick(){
  if (!rec) return;
  getItem(rec.id).then(it => {
    $("#b-clock").textContent = hms(Date.now() - new Date(it.setStarted).getTime());
    $("#b-part").textContent = "part " + (rec ? rec.no : "") + (it.name ? " · " + it.name : "");
  });
  setTimeout(boothTick, 1000);
}
/* a set that was still "recording" when the app died */
async function checkInterrupted(){
  const items = await allItems();
  for (const it of items) if (it.kind === "set" && it.state === "recording" && !rec){
    for (const p of it.parts) if (!p.ended) p.ended = new Date().toISOString();
    it.state = "interrupted"; await putItem(it);
  }
}

/* ------------------------------------------------------------ TAP: tag by tapping, no voice */
const TP = { rating: null, energy: [], join: "-", vibe: {}, elem: {}, role: {}, had: 0, fix: "", sent: "", snap: "", key: "" };
function tpFormat(){
  const L = S.legend; if (!L) return "";
  const parts = [];
  if (TP.energy.length){
    const en = TP.join === "&" ? [...TP.energy].sort((a, b) => L.order.energy.indexOf(a[0]) - L.order.energy.indexOf(b[0])) : TP.energy;
    parts.push(en.map(([c, m]) => c + m).join(TP.join));
  }
  for (const [g, o] of [["vibe", L.order.vibe], ["elem", L.order.elem], ["role", L.order.role]]){
    const seg = [...o].filter(c => c in TP[g]).map(c => c + TP[g][c]);
    if (seg.length) parts.push(seg.join("-"));
  }
  return parts.join(" / ");
}
function tpChip(c, cls, on){ const L = S.legend; return `<div class="chip ${cls}" onclick="${on}">${esc(c)}<small>${esc((L.short && L.short[c]) || "")}</small></div>`; }
function renderTap(){
  const L = S.legend;
  if (!L){ $("#tp-vibe").innerHTML = '<p class="muted" style="grid-column:1/-1">Connect in SETUP to load your legend.</p>'; return; }
  $("#tp-stars").innerHTML = [1, 2, 3, 4, 5].map(n => `<button class="${(TP.rating || 0) >= n ? "on" : ""}" onclick="tpStar(${n})">${n}★</button>`).join("");
  $("#tp-eadd").classList.add("chips", "ec");
  $("#tp-eadd").innerHTML = [...L.order.energy].map(c => tpChip(c, TP.energy.some(e => e[0] === c) ? "on" : "", `tpE('${c}')`)).join("");
  $("#tp-eseq").innerHTML = TP.energy.map(([c, m], i) => `<div class="chip on" onclick="tpEcyc(${i})">${esc(c + m)}</div>`).join("") || '<span class="muted">in the order it happens · tap again: + ? ✕</span>';
  $("#tp-arc").classList.toggle("on", TP.join === "-"); $("#tp-both").classList.toggle("on", TP.join === "&");
  for (const [g, o] of [["vibe", L.order.vibe], ["elem", L.order.elem], ["role", L.order.role]])
    $("#tp-" + g).innerHTML = [...o].map(c => tpChip(c, !(c in TP[g]) ? "" : TP[g][c] === "!" ? "strong" : "on", `tpCyc('${g}','${c}')`)).join("");
  tpMark();
  $("#tp-line").textContent = (tpLate() ? "EARLIER TRACK · " : "") + (TP.fix || (TP.sent && !tpSame()) ? "FIXING · " : "") + (TP.rating ? TP.rating + "★ " : TP.had ? "(had " + TP.had + "★) " : "") + (tpFormat() || "tap your tags");
}
/* the playing track is rated and plays on: its rating stays in the form, greyed. TP.sent is that rating's id;
   as soon as the form differs from what was sent (TP.snap), SEND goes out as a correction of it.
   TP.key: the file the form is about. That can be an earlier one: the music goes on without waiting for SEND */
const tpState = () => JSON.stringify([$("#tp-title").value, $("#tp-artist").value, $("#tp-misc").value, TP.rating, TP.energy, TP.join, TP.vibe, TP.elem, TP.role, gpSpec()]);
const tpSame = () => !!TP.sent && TP.snap === tpState();
function tpMark(){ const s = tpSame(); $("#v-tap").classList.toggle("sent", s); $("#tp-send").textContent = s ? "SAVED" : "SEND"; tpFit();
  if (!TP.key || TP.fix) return;
  if (tpBusy()) DRAFTS[TP.key] = { n: 0, ...DRAFTS[TP.key], title: $("#tp-title").value, artist: $("#tp-artist").value, misc: $("#tp-misc").value, genre: GP.touched ? GP.items : null,
    tp: { rating: TP.rating, energy: TP.energy, join: TP.join, vibe: TP.vibe, elem: TP.elem, role: TP.role, sent: TP.sent, snap: TP.snap } };      // sent: a correction that is not sent yet
  else delete DRAFTS[TP.key];
  save("cb-drafts", DRAFTS); }
/* half-made ratings, per file: they come back with their track. n: tracks played since then */
const DRAFTS = load("cb-drafts") || {};
function tpDrop(k){ delete DRAFTS[k]; save("cb-drafts", DRAFTS); }
const tpLate = () => fpOn() && TP.key && TP.key !== FP.tracks[LS.active.i].key ? FP.tracks.find(t => t.key === TP.key) : null;
function tpFill(t){
  const d = JSON.parse(JSON.stringify(DRAFTS[t.key] || {}));
  $("#tp-title").value = d.title || t.title; $("#tp-artist").value = d.title ? d.artist : t.artist || ""; tpKnow();
  if (d.tp){ Object.assign(TP, d.tp); $("#tp-misc").value = d.misc; if (d.genre){ GP.items = d.genre; GP.touched = true; } }
  TP.key = t.key || ""; TP.had = TP.had || (t.key && starsOf(t)) || 0; gpLine(); renderTap();
}
/* RATE fits the screen without scrolling: a little smaller if needed. Not while typing, the keyboard takes half the screen */
function tpFit(){
  const m = $("main"), v = $("#v-tap"); if (!v.classList.contains("on") || /^(INPUT|SELECT)$/.test(document.activeElement.tagName) && document.activeElement.type !== "range") return;
  for (let z = 100; z >= 76; z -= 2){ v.style.zoom = z / 100; if (m.scrollHeight <= m.clientHeight) return; }
  v.style.zoom = 1;                              // a list or the options are open: those scroll
}
new ResizeObserver(tpFit).observe($("main"));
function tpStar(n){ TP.rating = TP.rating === n ? null : n; buzz(10); renderTap(); }
function tpE(c){ const i = TP.energy.findIndex(e => e[0] === c); if (i < 0) TP.energy.push([c, ""]); else TP.energy.splice(i, 1); buzz(10); renderTap(); }
function tpEcyc(i){ const e = TP.energy[i]; const n = { "": "+", "+": "?", "?": null }[e[1]]; if (n === null) TP.energy.splice(i, 1); else e[1] = n; buzz(10); renderTap(); }
function tpCyc(g, c){ const d = TP[g]; if (!(c in d)) d[c] = ""; else if (d[c] === "") d[c] = "!"; else delete d[c]; buzz(10); renderTap(); }
/* FIX in SENT: the rating comes back into the form; SEND then replaces it on the PC. If it was corrected before, its newest version comes */
async function tpFix(id){
  if (tpBusy() && !TP.key){ toast("Finish this rating first: SEND it or clear it with ✕."); show("tap"); return; }      // one with a file is kept
  const all = await allItems(); let it = all.find(i => i.id === id); if (!it) return;
  for (let n; (n = all.find(i => i.kind === "tap" && i.tap.fixes === it.id)); ) it = n;
  const t = it.tap, g = t.tags; tpClear();
  Object.assign(TP, JSON.parse(JSON.stringify({ rating: t.rating, energy: g.energy, join: g.ejoin, vibe: g.vibe, elem: g.elem, role: g.role })), { fix: it.id });
  $("#tp-title").value = t.title; $("#tp-artist").value = t.artist; $("#tp-misc").value = t.misc; tpKnow();
  if (t.genre_spec){ GP.items = gpParse(t.genre_spec); GP.touched = true; }
  gpLine(); renderTap(); show("tap");
}
/* back to the track that is playing (or next in the list) after a fix or ✕ */
function tpBack(){
  const a = LS.active, L = a && lsAll().find(l => l.name === a.name), t = L && L.tracks[a.i]; if (!t) return;
  if (fpOn() && fpA.ended){ lsStep(1); return; }
  tpFill(t);
}
function tpClear(){ Object.assign(TP, { rating: null, energy: [], join: "-", vibe: {}, elem: {}, role: {}, fix: "", sent: "", key: "" });
  ["#tp-title", "#tp-artist", "#tp-misc"].forEach(k => $(k).value = ""); TP.had = 0; gpReset(); renderTap(); }
async function tpSend(){
  if (tpSame()){ toast("Already saved. To correct it, tap what you want to change."); return; }
  const title = $("#tp-title").value.trim(), artist = $("#tp-artist").value.trim();
  if (!title){ toast("Add at least the title."); buzz([20, 40, 20]); return; }
  const comment = tpFormat(), misc = $("#tp-misc").value.trim(), genre = gpSpec();
  if (!comment && !TP.rating && !misc && !genre){ toast("Nothing tapped yet."); return; }
  const id = uid(), fix = TP.fix || TP.sent, back = TP.key && DRAFTS[TP.key] && DRAFTS[TP.key].n > 0;
  await putItem({ id, kind: "tap", recordedAt: new Date().toISOString(), status: "new",
    tap: { title, artist, rating: TP.rating, comment, tags: JSON.parse(JSON.stringify({ energy: TP.energy, ejoin: TP.join, vibe: TP.vibe, elem: TP.elem, role: TP.role })), genre_spec: genre, misc, ...(fix ? { fixes: fix } : {}) } });
  if (TP.rating){ RATED[lnorm(title) + "|" + lnorm(artist)] = TP.rating; save("cb-rated", RATED); }
  S.sentNames = [lnorm(title + " " + artist), ...(S.sentNames || [])].slice(0, 400); save("cb-sent-names", { day: new Date().toDateString(), n: S.sentNames });
  buzz(60); toast("Saved · " + title + (fix ? "" : " · +1 XP")); if (!fix) xpAdd(back, title, artist); render(); sendAll();
  const p = SETS.on && !PL.gap && PL.set && PL.set.tracks[PL.cur];
  const late = !!tpLate(); if (TP.key) tpDrop(TP.key);
  const cur = fpOn() ? (!!TP.sent || (!fix && lsSent(title, artist))) && !late : !!p && plNorm(p.title) === plNorm(title);
  if (cur && !(fpOn() && fpA.ended)){ TP.fix = ""; TP.sent = id; TP.snap = tpState(); renderTap(); }      // it plays to its end
  else { tpClear(); if (fix || fpOn()) tpBack(); else lsSent(title, artist); }
  if (SETS.on) plTick(true);
}

/* ------------------------------------------------------------ COUCH: Crate Boy on the PC plays, this opens its follow page (home Wi-Fi) */
function couchBtn(){ const u = load("cb-couch") || "", b = $("#couch-go"); if (!b) return;
  b.style.display = /^http:\/\/(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.[\d.]+:\d+\/\?k=[0-9a-f]+$/.test(u) ? "block" : "none"; b.href = u; }
couchBtn();
/* ------------------------------------------------------------ set player: listen back to a set and rate along
   The audio file is opened from the phone itself (never uploaded). Tracklists of the owner's own sets come from the
   private repo (tracklists.json, written by Crate Boy on the PC from the Track-ID tool). */
const PL = { sets: load("cb-tracklists") || [], set: null, cur: -1, url: null, file: "" };
async function plLoadSets(){
  if (!S.cfg) return;
  try {
    const r = await gh("/contents/tracklists.json");
    if (!r.ok){ if (r.status === 404) $("#pl-hint").textContent = "No tracklists yet: they appear once Crate Boy on the PC has run the Track-ID tool on a set."; return; }
    const j = await r.json();
    const txt = new TextDecoder().decode(Uint8Array.from(atob(j.content.replace(/\n/g, "")), c => c.charCodeAt(0)));
    const J = JSON.parse(txt); PL.sets = J.sets || []; save("cb-tracklists", PL.sets);
    save("cb-couch", J.couch || ""); couchBtn();
    LS.lists = J.lists || []; save("cb-notelists", LS.lists); lsRender();
  } catch(e){}
  plRenderSets();
}
function plRenderSets(){
  const v = $("#pl-set").value || localStorage.getItem("cb-pl-set") || "";
  $("#pl-set").innerHTML = '<option value="">tracklist…</option>' + PL.sets.map(s => `<option ${s.name === v ? "selected" : ""}>${esc(s.name)}</option>`).join("");
  if (v) plPick(v, true);
}
function plNorm(s){ return String(s || "").toLowerCase().replace(/\.[a-z0-9]+$/, "").replace(/[^a-z0-9]+/g, " ").trim(); }
function plGuess(fileName){        // tracklist whose name looks most like the audio file name
  const f = new Set(plNorm(fileName).split(" ").filter(w => w.length > 1));
  let best = null, bs = 0;
  for (const s of PL.sets){ const w = plNorm(s.name).split(" ").filter(x => x.length > 1); const sc = w.filter(x => f.has(x)).length / Math.max(1, w.length); if (sc > bs){ bs = sc; best = s; } }
  return bs >= 0.5 ? best : null;
}
function plPick(name, quiet){
  PL.set = PL.sets.find(s => s.name === name) || null; PL.cur = -1; PL.gap = false;
  localStorage.setItem("cb-pl-set", name || ""); $("#pl-set").value = name || "";
  plRenderTl(); plTick(true); if (!quiet && PL.set) toast(PL.set.tracks.length + " tracks");
}
const RATED = load("cb-rated") || {};           // what was rated on this phone: the PC's list only knows it after the import
function starsOf(t){
  const k = lnorm(t.title), a = lnorm(t.artist), mine = RATED[k + "|" + a]; if (mine) return mine;
  if (LIB.done.has(k + "|" + a)) return LIB.done.get(k + "|" + a);
  const l = LIB.by.get(k + "|" + a) || ((LIB.titles && LIB.titles.get(k)) || []).find(x => !a || x.n.includes(a) || (lnorm(x.artist) && a.includes(lnorm(x.artist))));
  return l ? l.stars : 0;
}
function plRenderTl(){
  const T = PL.set ? PL.set.tracks : [];
  $("#pl-tl").innerHTML = T.map((t, i) => `<div class="${i === PL.cur && !PL.gap ? "on" : i <= PL.cur ? "done" : ""}" onclick="plSeek(${i})"><b>${hms(t.t * 1000).replace(/^0:/, "")}</b><span>${esc(t.artist)} – ${esc(t.title)}</span><i>${starsOf(t) ? starsOf(t) + "★" : "–"}</i></div>`).join("");
}
function plSeek(i){ const A = $("#pl-audio"), t = PL.set && PL.set.tracks[i]; if (!t) return; A.currentTime = t.t + 1; if (A.paused) A.play().catch(() => {}); plTick(true); }
function tpBusy(){ return !tpSame() && !!(TP.rating || TP.energy.length || [TP.vibe, TP.elem, TP.role].some(x => Object.keys(x).length) || GP.touched || $("#tp-misc").value); }
/* the stretches of a set nobody can name, numbered: before your first track, after one is over, Track-ID's "ID" rows */
const plUnknown = t => t.title === "ID" && t.artist === "ID";
function plGapNo(i){ const T = PL.set.tracks; let n = T[0].t > 30 ? 1 : 0; for (let k = 0; k <= i; k++) if (plUnknown(T[k]) || T[k].to < (k + 1 < T.length ? T[k + 1].t : Infinity)) n++; return n; }
function plTick(force){
  const A = $("#pl-audio"), T = PL.set ? PL.set.tracks : [];
  if (!SETS.on || !T.length){ $("#pl-now").style.display = "none"; return; }
  let i = -1; for (let k = 0; k < T.length; k++) if (T[k].t <= A.currentTime + 0.5) i = k;
  // unknown: before your first track, after one is over (a partner's turn?), or a stretch Track-ID could not name
  const last = T[i], gap = !last || A.currentTime > last.to || plUnknown(last);
  if (i === PL.cur && gap === PL.gap && !force) return;
  const changed = i !== PL.cur || gap !== PL.gap; PL.cur = i; PL.gap = gap; plRenderTl();
  const t = gap ? null : last;
  $("#pl-now").style.display = "block";
  if (gap){
    $("#pl-now").classList.remove("open");
    $("#pl-now").innerHTML = `<small>${last && !plUnknown(last) ? "TRACK " + (i + 1) + "/" + T.length + " OVER" : "NOT LISTED"} · TAP TO MARK</small>UNKNOWN ${plGapNo(i)} (your partner's?)`;
    if (changed){ setMedia({ artist: "", title: "Unknown track" }); if (!tpBusy() && !TP.sent && last && $("#tp-title").value === last.title){ $("#tp-title").value = $("#tp-artist").value = ""; tpKnow(); } }
  }
  else { const s = starsOf(t); $("#pl-now").classList.toggle("open", !s);
    $("#pl-now").innerHTML = `<small>NOW · TRACK ${i + 1}/${T.length} · ${t.est ? "THEIRS · TIME GUESSED" : t.other ? "NOT FROM YOUR STICKS" : s ? "RATED " + s + "★" : "NOT RATED: TAP TO RATE"}</small>${esc(t.artist)} – ${esc(t.title)}`;
    if (changed && SETS.on) setMedia(t); }
  // fill the rating form with the playing track, unless the owner is in the middle of rating another one
  if (changed && TP.sent && !tpBusy()) tpClear();
  const busy = tpBusy();
  if (t && (changed ? (!busy || !$("#tp-title").value) : !$("#tp-title").value)){ $("#tp-title").value = t.title; $("#tp-artist").value = t.artist; tpKnow(); }
  const row = $("#pl-tl").children[i]; if (row && changed && !gap) row.scrollIntoView({ block: "nearest" });
}
/* ------------------------------------------------------------ LIST: tracks in the order you named them, rate one by one */
const LS = { lists: load("cb-notelists") || [], done: load("cb-list-done") || {}, active: load("cb-list-active") };
function lsAll(){ return (FP.tracks.length ? [{ name: FP.name, kind: "files", tracks: FP.tracks }] : []).concat(LS.lists, PL.sets.map(s => ({ name: "SET: " + s.name, kind: "set", tracks: s.tracks }))); }
/* rated: here, or on the other device (the PC sends what is on its way into Rekordbox) */
const isDone = t => FP.done.includes(t.key) || LIB.done.has(lnorm(t.title) + "|" + lnorm(t.artist));
function lsDone(L){ return !L ? new Set() : L.kind === "files" ? new Set(L.tracks.map((t, i) => isDone(t) ? i : -1)) : new Set(LS.done[L.name] || []); }
function lsCur(){ const n = $("#ls-pick").value || (LS.active && LS.active.name) || ""; return lsOther().find(l => l.name === n) || null; }
const lsOther = () => lsAll().filter(l => l.kind !== "files");      // the open music has its own place: MUSIC, TRACKS
function lsRender(){
  setsRender();
  const all = lsOther(), opt = l => `<option value="${esc(l.name)}" ${l.name === want ? "selected" : ""}>${esc(l.name.replace(/^SET: /, ""))} (${l.tracks.length})</option>`, group = (n, k) => { const a = all.filter(l => (l.kind === "set") === k); return a.length ? `<optgroup label="${n}">${a.map(opt).join("")}</optgroup>` : ""; }, want = $("#ls-pick").value || (LS.active && LS.active.name) || (all[0] && all[0].name) || "";
  $("#ls-pick").innerHTML = '<option value="">list…</option>' + group("SPOKEN LISTS", false) + group("TRACKLISTS OF YOUR SETS", true);
  const L = lsCur(), done = lsDone(L);
  $("#ls-items").innerHTML = !L ? '<p class="muted">No lists yet. Speak notes with just the track names (phone or desk mic); once the PC has them they show up here.</p>' :
    L.tracks.map((t, i) => `<div class="it ${done.has(i) ? "done" : ""} ${LS.active && LS.active.name === L.name && LS.active.i === i ? "cur" : ""}" onclick="lsUse(${i})"><span class="n">${i + 1}</span><span class="m">${esc(t.title)}${t.artist ? " · " + esc(t.artist) : ""}</span></div>`).join("");
  lsFrom();
}
function lsFrom(){ const a = LS.active, L = a && lsAll().find(l => l.name === a.name);
  fpDraw();
  $("#tp-from").style.display = L && L.kind !== "files" ? "block" : "none";
  if (L) $("#tp-from").innerHTML = `FROM ${esc(L.name)} · ${a.i + 1}/${L.tracks.length} <button class="btn sm" onclick="lsStep(1)">SKIP ▶</button> <button class="btn sm" onclick="lsStop()">✕</button>`; }
function lsUse(i){ const L = lsCur(); if (!L || !L.tracks[i]) return; const t = L.tracks[i];
  if (SETS.on) setClose(); else if (fpOn()) lsStop(); else tpClear();
  LS.active = { name: L.name, i }; save("cb-list-active", LS.active);
  $("#tp-title").value = t.title; $("#tp-artist").value = t.artist || ""; buzz(10); show("tap"); lsFrom(); tpKnow(); }
function lsStep(d){ const a = LS.active, L = a && lsAll().find(l => l.name === a.name); if (!L) return;
  if (L.kind === "files"){
    const n = fpNext(a.i);
    if (n < 0){ toast(FP.show === "open" ? "That was the last one without a rating ✓" : "Nothing else to play. MUSIC shows more."); lsStop(); return; }
    FP.past.push(a.i); fpPlay(n); return; }
  const done = lsDone(L); let i = a.i + d;
  while (i < L.tracks.length && done.has(i)) i++;
  if (i >= L.tracks.length){ toast("End of the list ✓"); lsStop(); return; }
  tpClear();                                     // half-tapped tags belong to the track you skipped
  LS.active = { name: L.name, i }; save("cb-list-active", LS.active);
  $("#tp-title").value = L.tracks[i].title; $("#tp-artist").value = L.tracks[i].artist || ""; lsFrom(); tpKnow(); toast("Next: " + L.tracks[i].title); }
function lsStop(){ if (fpOn()) fpStop(); LS.active = null; save("cb-list-active", null); lsFrom(); setsRender(); }
function lsSent(title, artist){ const a = LS.active, L = a && lsAll().find(l => l.name === a.name); if (!L) return false;
  const t = tpLate() || L.tracks[a.i], same = plNorm(t.title) === plNorm(title);
  if (L.kind === "files"){                       // a corrected title still counts if the artist is the same
    if (!same && !(t.artist && plNorm(t.artist) === plNorm(artist))) return false;
    FP.done = [...new Set([...FP.done, t.key])].slice(-3000); save("cb-files-done", FP.done); fpDraw(); setsRender(); return true; }
  if (!same) return false;
  LS.done[L.name] = [...new Set([...(LS.done[L.name] || []), a.i])]; save("cb-list-done", LS.done); lsStep(1); return true; }
$("#ls-pick").addEventListener("change", () => lsRender());
$("#ls-reload").addEventListener("click", () => plLoadSets().then(() => toast("Lists loaded")));
/* ------------------------------------------------------------ player for MP3s on this phone: play, rate, next.
   The files are only opened here, never uploaded. They run as one more list (LS), and the next one starts when a track is over. */
const FP = { name: "ON THIS PHONE", tracks: [], done: load("cb-files-done") || [], url: null, shuffle: !!load("cb-shuffle"), show: load("cb-show") || "open", past: [], heard: new Set(), next: -1 };
const fpA = $("#fp-audio");
const fpOn = () => !!(LS.active && LS.active.name === FP.name && FP.tracks.length);
const fpT = s => isFinite(s) ? hms(s * 1000).replace(/^0:/, "") : "–:––";
function nameTags(file){                 // "01 - Artist - Title.mp3" when the file has no tags inside
  const n = file.replace(/\.[^.]+$/, "").replace(/^\d{1,3}\s*[.\-_]\s*|^0\d\s+/, ""), m = n.match(/^(.+?)\s+-\s+(.+)$/);
  return m ? { title: m[2].trim(), artist: m[1].trim() } : { title: n.trim(), artist: "" };
}
function id3(b, ver, flags){             // title and artist out of the body of an ID3v2 tag
  const out = {}, safe = i => b[i] << 21 | b[i + 1] << 14 | b[i + 2] << 7 | b[i + 3], big = i => (b[i] << 24 | b[i + 1] << 16 | b[i + 2] << 8 | b[i + 3]) >>> 0;
  const unsync = x => x.filter((v, i) => !(v === 0 && x[i - 1] === 0xff));
  if (flags & 0x80 && ver < 4) b = unsync(b);
  const h = ver === 2 ? 6 : 10;
  let p = flags & 0x40 && ver > 2 ? (ver === 4 ? safe(0) : big(0) + 4) : 0;
  while (p + h <= b.length && b[p]){
    const id = String.fromCharCode(...b.subarray(p, p + (ver === 2 ? 3 : 4)));
    const size = ver === 2 ? b[p + 3] << 16 | b[p + 4] << 8 | b[p + 5] : ver === 4 ? safe(p + 4) : big(p + 4);
    const key = { TIT2: "title", TT2: "title", TPE1: "artist", TP1: "artist" }[id];
    if (key){
      let d = b.subarray(p + h, p + h + size); const f = ver === 4 ? b[p + 9] : 0;
      if (f & 1) d = d.subarray(4);
      if (f & 2) d = unsync(d);
      const be = d[0] === 2 || (d[0] === 1 && d[1] === 0xfe);
      out[key] = new TextDecoder(["windows-1252", be ? "utf-16be" : "utf-16le", "utf-16be", "utf-8"][d[0]] || "utf-8").decode(d.subarray(1))
        .replace(/\uFEFF/g, "").split("\0").map(x => x.trim()).filter(Boolean).join(", ");
    }
    p += h + size;
  }
  return out;
}
async function fileTags(f){
  const out = nameTags(f.name), bytes = async (a, z) => new Uint8Array(await f.slice(a, z).arrayBuffer());
  let t = {};
  try {
    const h = await bytes(0, 10);
    if (String.fromCharCode(h[0], h[1], h[2]) === "ID3") t = id3(await bytes(10, 10 + (h[6] << 21 | h[7] << 14 | h[8] << 7 | h[9])), h[3], h[5]);
    if (!t.title && f.size > 128){           // the old short tag at the end of the file
      const e = await bytes(f.size - 128), s = (a, z) => new TextDecoder("windows-1252").decode(e.subarray(a, z)).split("\0")[0].trim();
      if (s(0, 3) === "TAG") t = { title: s(3, 33), artist: s(33, 63) };
    }
  } catch(e){}
  return t.title ? { title: t.title, artist: t.artist || "" } : out;
}
/* what MUSIC shows is what the player plays */
const SHOWS = [["open", "TO RATE"], ["all", "ALL"], ["rated", "RATED"], ["3", "3★+"], ["4", "4★+"], ["5", "5★"]];
function fpFits(t){ return FP.show === "all" || (+FP.show ? starsOf(t) >= +FP.show : isDone(t) === (FP.show === "rated")); }
function fpShow(s){ FP.picked = true; FP.show = s; save("cb-show", s); FP.next = -1; FP.heard.clear(); fpDraw(); setsRender(); buzz(10);
  const n = fpOn() ? fpNext(LS.active.i) : -1; if (n >= 0) fpReady(FP.tracks[n]).catch(() => {}); }
/* what plays after track i: only tracks that MUSIC shows (at first those without a rating). In order it starts over at the end, so skipped ones come
   back; with shuffle each one is heard once before any comes again */
function fpNext(i){
  const open = FP.tracks.map((t, k) => k).filter(k => k !== i && fpFits(FP.tracks[k]));
  if (!open.length) return -1;
  if (!FP.shuffle) return open.find(k => k > i) ?? open[0];
  if (open.includes(FP.next)) return FP.next;           // chosen already, so that it could be loaded ahead
  // half-rated ones come back early, but softly: after 10 other tracks, and then about one track in ten
  const half = open.filter(k => DRAFTS[FP.tracks[k].key]), back = half.filter(k => DRAFTS[FP.tracks[k].key].n >= 10), rest = open.filter(k => !half.includes(k));
  let fresh = rest.filter(k => !FP.heard.has(k)); if (!fresh.length){ FP.heard.clear(); fresh = rest.length ? rest : open; }
  if (back.length && Math.random() < Math.max(.1, 1.5 * back.length / (1.5 * back.length + fresh.length))) fresh = back;
  return FP.next = fresh[Math.floor(Math.random() * fresh.length)];
}
const isMusic = f => /^audio\//.test(f.type || "") || /\.(mp3|m4a|aac|flac|wav|ogg|opus)$/i.test(f.name);
/* items: files, or entries of a remembered folder (a hundred of those would be slow to open, so each is opened when its turn comes) */
async function fpOpen(items, folder){
  const rank = new Map(LIB.pool.map((n, i) => [n, i])), at = f => rank.has(f.name) ? rank.get(f.name) : 1e9;      // the PC's priority first, then by name
  const files = [...items].filter(isMusic).sort((a, b) => at(a) - at(b) || a.name.localeCompare(b.name, undefined, { numeric: true }));
  if (!files.length){ if (folder && SETS.files.length){ srcPick("sets"); show("list"); } else toast("No music files in there."); return; }
  if (SETS.on) setClose();
  if (fpOn()) fpStop();
  const tracks = FP.tracks = files.map(f => ({ key: f.getFile ? f.name + "|folder" : f.name + "|" + f.size, file: f.getFile ? null : f, handle: f.getFile ? f : null, name: f.name, ...nameTags(f.name) }));
  FP.past = []; FP.heard.clear(); FP.next = -1;
  LS.active = null; srcPick("tracks"); lsRender();
  const done = lsDone(lsAll()[0]), left = tracks.filter((t, i) => !done.has(i)).length;
  $("#fp-hint").textContent = `${folder ? folder + ": " : ""}${tracks.length} tracks · ${left} still to rate${folder && SETS.files.length ? ` · ${SETS.files.length} of your sets` : ""}`;
  if (!tracks.some(fpFits)){ toast(left ? "Nothing to play with this filter. MUSIC shows more." : "All of these are rated ✓"); return; }
  const last = tracks.findIndex(t => t.key === localStorage.getItem("cb-files-last"));      // go on where you were
  await fpPlay(last >= 0 && fpFits(tracks[last]) ? last : fpNext(-1)); show("tap");
  if (!folder){ for (const t of tracks) await fpReady(t); if (FP.tracks === tracks) lsRender(); }      // titles for the list
}
/* the file itself and the title inside it, once */
function fpReady(t){
  return t.ready || (t.ready = (async () => {
    if (!t.file) t.file = await t.handle.getFile();
    Object.assign(t, await fileTags(t.file));
  })().catch(e => { t.ready = null; throw e; }));
}
async function fpPlay(i){
  const tracks = FP.tracks, t = tracks[i]; if (!t) return;
  $("#pl-audio").pause(); FP.heard.add(i); FP.next = -1;
  LS.active = { name: FP.name, i }; save("cb-list-active", LS.active); FP.picked = false;
  const here = () => FP.tracks === tracks && fpOn() && LS.active.i === i;
  if (t.file || t.url) fpStart(t);                        // at once: a locked phone only goes on if there is no wait in between
  try { await fpReady(t); }
  catch(e){                                      // the folder changed meanwhile: rated on the PC and taken out
    if (!here()) return;
    t.key = t.key + "|gone"; FP.done.push(t.key); toast(t.name + " is no longer there."); lsStep(1); return;
  }
  if (!here()) return;
  if (fpA._t !== t) fpStart(t);
  localStorage.setItem("cb-files-last", t.key);
  for (const k in DRAFTS) DRAFTS[k].n = k === t.key ? 0 : DRAFTS[k].n + 1;
  save("cb-drafts", DRAFTS);
  if (FP.over && tpBusy()) renderTap(); else { tpClear(); tpFill(t); }      // over by itself: you may still be tapping
  FP.over = false;
  lsFrom(); setsRender();
  if ("mediaSession" in navigator){          // lock screen and headphone buttons
    navigator.mediaSession.metadata = new MediaMetadata({ title: t.title, artist: t.artist, album: `Crate Boy ${i + 1}/${tracks.length}`, artwork: [{ src: "icons/icon-512.png", sizes: "512x512", type: "image/png" }] });
    for (const [k, fn] of [["play", () => fpA.play()], ["pause", () => fpA.pause()], ["nexttrack", () => lsStep(1)], ["previoustrack", fpPrev],
      ["seekbackward", () => fpSeek(-10)], ["seekforward", () => fpSeek(30)], ["seekto", d => { fpA.currentTime = d.seekTime; }]])
      try { navigator.mediaSession.setActionHandler(k, fn); } catch(e){}
  }
  const next = fpNext(i);
  if (next >= 0) fpReady(tracks[next]).catch(() => {});
}
function fpStart(t){
  if (FP.url) URL.revokeObjectURL(FP.url);
  FP.url = t.url ? null : URL.createObjectURL(t.file); fpA._t = t; fpA.src = t.url || FP.url; fpA.play().catch(() => fpDraw());
}
/* a folder that stays: Android may ask for permission again, but you do not have to look for it */
const IPAD = /iP(ad|hone|od)/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);      // no folders there, only files
async function fpFolder(again){
  if (PC){ await pcLoad(); toast("List updated"); return; }
  if (!window.showDirectoryPicker){ $(IPAD ? "#fp-file" : "#fp-dirfile").click(); return; }      // Brave: the older way, the folder is picked each time
  try {
    let d = again ? (await chunksOf("folder:"))[0] : null;
    if (d && await d.requestPermission({ mode: "read" }) !== "granted") return;
    if (!d) d = await showDirectoryPicker({ id: "music", mode: "read" });
    const items = [], own = []; for await (const f of d.values()){ if (f.kind === "file") items.push(f); else if (f.name === "my sets") for await (const g of f.values()) if (g.kind === "file" && isMusic(g)) own.push(g); }
    setsOpen(own);
    if (!again) await putChunk("folder:0", d);
    fpFolderBtn(); await fpOpen(items, d.name);
  } catch(e){ if (e.name !== "AbortError") toast("The folder could not be opened. Use SINGLE FILES instead.", 4000); }
}
async function fpFolderBtn(){
  const update = n => "↻ UPDATE + PLAY “" + n + "”", b = $("#fp-dir"), first = "📁 CHOOSE YOUR MUSIC FOLDER";
  if (PC){ b.textContent = "↻ UPDATE THE LIST"; b.style.display = "block"; }
  else if (!window.showDirectoryPicker){                                     // Brave: the same button, it asks for the folder again
    const n = localStorage.getItem("cb-folder"); b.textContent = IPAD ? "📁 OPEN MUSIC FILES" : n ? update(n) : first;
    b.style.display = IPAD || "webkitdirectory" in $("#fp-dirfile") ? "block" : "none"; }
  else {
    const d = (await chunksOf("folder:").catch(() => []))[0];
    $("#fp-again").style.display = d ? "block" : "none"; if (d) $("#fp-again").textContent = update(d.name);
    b.style.display = d ? "none" : "block"; b.textContent = first; $("#fp-other").style.display = d ? "block" : "none";
  }
  const g = fpStart1(), n = FP.tracks.filter(t => !isDone(t)).length; $("#fp-go").hidden = PC ? !n : !g; if (g) $("#fp-go").textContent = PC ? `▶ PLAY ${n} TRACKS TO RATE` : g.textContent; tpFit();
}
const fpStart1 = () => ["#fp-again", "#fp-dir"].map(k => $(k)).find(x => x.style.display === "block");
$("#fp-go").onclick = () => PC ? srcPlay(-1) : fpStart1().click();          // the same button in RATE, as long as nothing plays
function fpStop(){ fpA.pause(); fpA.removeAttribute("src"); fpA._t = null; fpA.load(); if (FP.url) URL.revokeObjectURL(FP.url); FP.url = null; tpClear();
  if ("mediaSession" in navigator) navigator.mediaSession.metadata = null; }
function fpSeek(d){ fpA.currentTime = Math.max(0, Math.min(fpA.duration || 0, fpA.currentTime + d)); }
function fpPrev(){ if (!fpOn()) return; if (fpA.currentTime > 5) fpA.currentTime = 0;
  else if (FP.past.length) fpPlay(FP.past.pop()); else if (!FP.shuffle && LS.active.i) fpPlay(LS.active.i - 1); else fpA.currentTime = 0; }
function fpDraw(){
  const on = fpOn(); $("#v-tap").classList.toggle("files", on); if (!on) return;
  const t = FP.tracks[LS.active.i], n = lsDone({ kind: "files", tracks: FP.tracks }); n.delete(-1);
  const half = FP.tracks.filter(x => DRAFTS[x.key]).length;
  $("#fp-now").innerHTML = `<small>${FP.show === "open" ? "" : "PLAYING " + SHOWS.find(x => x[0] === FP.show)[1] + " · "}${FP.tracks.length - n.size} LEFT TO RATE${n.size ? ` · ${n.size} DONE` : ""}${half ? ` · ${half} HALF` : ""}</small>${esc(t.title)}${t.artist ? " · " + esc(t.artist) : ""}`;
  $("#fp-now").classList.toggle("long", (t.title + (t.artist || "")).length > 24);
  $("#fp-pp").textContent = fpA.paused ? "▶" : "❚❚"; $("#fp-pp").setAttribute("aria-label", fpA.paused ? "play" : "pause");
  $("#fp-mix").classList.toggle("dark", FP.shuffle); $("#fp-mix").setAttribute("aria-pressed", FP.shuffle);
  fpTime(); tpFit();
}
function fpTime(){ const d = fpA.duration || 0; $("#fp-t").textContent = fpT(fpA.currentTime); $("#fp-d").textContent = fpT(fpA.duration);
  $("#fp-pos").max = d || 1; if (!FP.drag) $("#fp-pos").value = fpA.currentTime; }
for (const k of ["play", "pause", "loadedmetadata"]) fpA.addEventListener(k, fpDraw);
fpA.addEventListener("timeupdate", fpTime);
fpA.addEventListener("error", () => { if (fpOn() && fpA.getAttribute("src")) toast("This file can't be played: " + FP.tracks[LS.active.i].name + ". Tap ▶| for the next one.", 5000); });
fpA.addEventListener("ended", () => { if (!fpOn()) return; /* the music never waits: a rating without SEND stays in the form */
  if (tpBusy()){ if (fpNext(LS.active.i) < 0){ toast("That was the last track. SEND your rating.", 5000); return; } }
  FP.over = true; lsStep(1); });
$("#pl-audio").addEventListener("play", () => fpA.pause());
$("#fp-file").addEventListener("change", e => { const fs = [...e.target.files]; e.target.value = ""; if (fs.length) fpOpen(fs); });
$("#fp-dirfile").addEventListener("change", e => {      // only the folder itself, not what a sync tool keeps below it
  const all = [...e.target.files], part = f => f.webkitRelativePath.split("/"), fs = all.filter(f => part(f).length <= 2); e.target.value = "";
  setsOpen(all.filter(f => part(f).length === 3 && part(f)[1] === "my sets" && isMusic(f)));
  const n = (fs[0] && fs[0].webkitRelativePath.split("/")[0]) || "Folder"; localStorage.setItem("cb-folder", n); fpFolderBtn(); fpOpen(fs, n); });
$("#fp-dir").onclick = $("#fp-other").onclick = () => fpFolder(false);
$("#fp-more").onclick = () => { const o = $("#fp-opts"); o.hidden = !o.hidden; $("#fp-more").setAttribute("aria-expanded", !o.hidden); };
 $("#fp-again").onclick = () => fpFolder(true); fpFolderBtn();
$("#fp-pos").addEventListener("input", e => { FP.drag = true; $("#fp-t").textContent = fpT(+e.target.value); });
$("#fp-pos").addEventListener("change", e => { FP.drag = false; fpA.currentTime = +e.target.value; });
$("#fp-pp").onclick = () => fpA.paused ? fpA.play().catch(() => {}) : fpA.pause();
$("#fp-back").onclick = () => fpSeek(-10); $("#fp-fwd").onclick = () => fpSeek(30);
$("#fp-prev").onclick = fpPrev; $("#fp-next").onclick = () => lsStep(1); $("#fp-x").onclick = () => lsStop();
$("#fp-mix").onclick = () => { FP.shuffle = !FP.shuffle; save("cb-shuffle", FP.shuffle); FP.next = -1; fpDraw(); buzz(10); toast(FP.shuffle ? "Shuffle on" : "Shuffle off: by priority"); const n = fpOn() ? fpNext(LS.active.i) : -1; if (n >= 0) fpReady(FP.tracks[n]).catch(() => {}); };
function plUse(i){ const t = PL.set && PL.set.tracks[i]; if (t){ $("#tp-title").value = t.title; $("#tp-artist").value = t.artist; tpKnow(); } }
$("#pl-file").addEventListener("change", e => {
  const f = e.target.files[0]; if (!f) return;
  e.target.value = ""; setOpen(f); if (!PL.set) toast("No tracklist found by its name. Pick one in MUSIC, SETS.", 5000);
});
$("#pl-set").addEventListener("change", e => plPick(e.target.value));
// in an unknown stretch a tap marks this minute: stars and SEND keep it, to look the song up later
function plMark(){ $("#tp-title").value = `Unknown ${plGapNo(PL.cur)} at ${hms($("#pl-audio").currentTime * 1000)}`; $("#tp-artist").value = PL.set.name; tpKnow(); }
$("#pl-now").addEventListener("click", () => { tpClear(); PL.gap ? plMark() : plUse(PL.cur); buzz(10); $("#pl").classList.remove("list"); $("#tp-title").parentNode.scrollIntoView({ block: "start" }); });
/* ------------------------------------------------------------ your own sets in the music folder: listen, see what plays, rate it */
const SETS = { files: [], on: "", saved: 0, pick: "tracks" };
function setsOpen(files){ SETS.files = files.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true })); setsRender(); }
const setList = f => PL.sets.find(s => s.name === f.name.replace(/\.[^.]+$/, "")) || plGuess(f.name);
/* MUSIC: tracks, sets and names, one at a time */
function srcPick(k){ SETS.pick = k; setsRender(); $("main").scrollTop = 0; if (k === "sets" && !PL.sets.length) plLoadSets(); }
function setsRender(){
  const L = FP.tracks.length ? lsAll()[0] : null, done = lsDone(L), n = L ? L.tracks.filter(fpFits).length : 0;
  for (const b of document.querySelectorAll("#mu-src [data-k]")){ const on = b.dataset.k === SETS.pick; b.classList.toggle("dark", on); b.setAttribute("aria-pressed", on); $("#mu-" + b.dataset.k).hidden = !on; }
  if (S.view !== "list") return;                 // long lists are only drawn when you look at them
  $("#ls-own").innerHTML = SETS.files.map((f, i) => { const s = setList(f), T = s ? s.tracks : [];
    return `<div class="it ${SETS.on === f.name ? "cur" : ""}" onclick="setPlay(${i})"><span class="m">▶ ${esc(f.name.replace(/\.[^.]+$/, ""))}<br><span class="muted">${s ? T.filter(t => !starsOf(t)).length + " of " + T.length + " without a rating" : "no tracklist yet: it comes with the next contact to the PC"}</span></span></div>`; }).join("") ||
    `<p class="muted">${L ? "No sets in this folder." : "Open your music folder in TRACKS first: your sets come with it."}</p>`;
  $("#ls-tracks").innerHTML = !L ? "" : `<p class="shows"><button class="btn dark" style="flex:3" onclick="srcPlay(-1)">▶ ${fpStays() ? "KEEP PLAYING" : "PLAY THIS LIST"}</button><button class="btn sm ${FP.shuffle ? "dark" : ""}" aria-pressed="${FP.shuffle}" onclick="$('#fp-mix').click();setsRender()">SHUFFLE</button></p><p class="shows">` +
    SHOWS.map(([s, w]) => `<button class="btn sm ${FP.show === s ? "dark" : ""}" aria-pressed="${FP.show === s}" onclick="fpShow('${s}')">${w}</button>`).join("") + `</p><p class="muted">${n ? n + (n === 1 ? " track" : " tracks") : "No tracks here."}</p>` +
    L.tracks.map((t, i) => !fpFits(t) ? "" : `<div class="it ${done.has(i) && FP.show === "all" ? "done" : ""} ${fpOn() && LS.active.i === i ? "cur" : ""}" onclick="srcPlay(${i})"><span class="n">${i + 1}</span><span class="m">${DRAFTS[t.key] ? "½ " : ""}${esc(t.title)}${t.artist ? " · " + esc(t.artist) : ""}</span><b>${starsOf(t) ? starsOf(t) + "★" : done.has(i) ? "✓" : "–"}</b></div>`).join("");
}
/* a track that plays is never cut off by going back to the player, rated or not; only another filter starts something new */
const fpStays = () => fpOn() && (!FP.picked || fpFits(FP.tracks[LS.active.i]));
function srcPlay(i){
  if (i < 0 ? fpStays() : fpOn() && i === LS.active.i){ show("tap"); fpA.play().catch(() => {}); return; }
  if (i < 0){ const last = FP.tracks.findIndex(t => t.key === localStorage.getItem("cb-files-last")); i = last >= 0 && fpFits(FP.tracks[last]) ? last : fpNext(-1); }
  if (i < 0){ toast("Nothing in this list. Pick another one above."); return; }
  if (SETS.on) setClose(); show("tap"); fpPlay(i); }
$("#mu-src").onclick = e => { const b = e.target.closest("button"); if (b) b.dataset.k ? srcPick(b.dataset.k) : show("tap"); };
for (const b of document.querySelectorAll(".mu-go")) b.onclick = () => show("list");
async function setPlay(i){
  const f = SETS.files[i]; if (!f) return;
  let file; try { file = f.getFile ? await f.getFile() : f; } catch(e){ toast("This set is no longer in the folder."); return; }
  setOpen(file);
}
function setOpen(f){
  const A = $("#pl-audio"); if (SETS.on) setClose(); else if (fpOn()) lsStop(); else tpClear();
  if (PL.url) URL.revokeObjectURL(PL.url);
  SETS.on = f.name; PL.url = f.url || URL.createObjectURL(f); PL.file = f.name; A.src = PL.url;
  const at = (load("cb-set-pos") || {})[f.name]; if (at) A.currentTime = at;             // goes on where you were
  $("#v-tap").classList.add("setmode"); $("#pl").classList.remove("list");
  const s = setList(f); plPick(s ? s.name : "", true); A.play().catch(() => {}); show("tap"); setsRender();
}
function setClose(){ setPos(); $("#pl-audio").pause(); SETS.on = ""; $("#v-tap").classList.remove("setmode"); tpClear(); setsRender(); }
function setPos(){ if (!SETS.on) return; const p = load("cb-set-pos") || {}; p[SETS.on] = $("#pl-audio").currentTime; save("cb-set-pos", p); SETS.saved = Date.now(); }
function setMedia(t){ if (!("mediaSession" in navigator)) return; const A = $("#pl-audio");
  navigator.mediaSession.metadata = new MediaMetadata({ title: t.title, artist: t.artist, album: PL.set.name, artwork: [{ src: "icons/icon-512.png", sizes: "512x512", type: "image/png" }] });
  for (const [k, fn] of [["play", () => A.play()], ["pause", () => A.pause()], ["nexttrack", () => $("#pl-next").click()], ["previoustrack", () => $("#pl-prev").click()], ["seekbackward", () => $("#pl-back").click()], ["seekforward", () => $("#pl-fwd").click()], ["seekto", d => { A.currentTime = d.seekTime; }]])
    try { navigator.mediaSession.setActionHandler(k, fn); } catch(e){} }
$("#pl-audio").addEventListener("timeupdate", () => { if (Date.now() - SETS.saved > 5000) setPos(); });
$("#pl-audio").addEventListener("pause", setPos);
$("#pl-list").onclick = () => $("#pl").classList.toggle("list"); $("#pl-x").onclick = () => setClose();
$("#pl-reload").addEventListener("click", () => plLoadSets().then(() => libLoad(true)).then(() => toast("Tracklists loaded")));
$("#pl-audio").addEventListener("timeupdate", () => plTick(false));
$("#pl-audio").addEventListener("seeked", () => plTick(false));
$("#pl-back").addEventListener("click", () => { $("#pl-audio").currentTime -= 10; });
$("#pl-fwd").addEventListener("click", () => { $("#pl-audio").currentTime += 30; });
$("#pl-prev").addEventListener("click", () => plSeek(Math.max(0, PL.cur - (($("#pl-audio").currentTime - ((PL.set && PL.set.tracks[PL.cur]) || { t: 0 }).t) < 5 ? 1 : 0))));
$("#pl-next").addEventListener("click", () => plSeek(PL.cur + 1));

/* ------------------------------------------------------------ fast entry: your library on the phone
   pocket_lib.json.gz (written by Crate Boy on the PC to the private repo): your genre words with how often you
   use them together, and every track you might name (stick / intake / wants / collection). */
const LIB = { done: new Map(), pool: [], labels: [], tracks: [], genres: [], combos: [], gs: [], made: "", by: new Map() };
const unacc = s => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
const lnorm = s => unacc(s).toLowerCase().replace(/&/g, " and ").replace(/[^a-z0-9]+/g, " ").trim();
/* gzip by hand (RFC 1951/1952), only for browsers without DecompressionStream (Safari before 16.4) */
function gunzipOld(b){
  let p = 10, bit = 0, n = 0, o = 0; const f = b[3];
  if (f & 4) p += 2 + b[p] + (b[p + 1] << 8);
  for (const k of [8, 16]) if (f & k){ while (b[p]) p++; p++; }
  if (f & 2) p += 2;
  const out = new Uint8Array(new DataView(b.buffer, b.byteOffset).getUint32(b.length - 4, true));
  const get = k => { while (n < k){ if (p >= b.length) throw new Error("gzip: cut off"); bit |= b[p++] << n; n += 8; } const v = bit & ((1 << k) - 1); bit >>>= k; n -= k; return v; };
  const tree = L => { const c = new Uint16Array(16), at = new Uint16Array(16), s = []; for (const l of L) c[l]++; c[0] = 0; for (let i = 1; i < 16; i++) at[i] = at[i - 1] + c[i - 1]; L.forEach((l, i) => { if (l) s[at[l]++] = i; }); return { c, s }; };
  const sym = t => { let code = 0, first = 0, i = 0; for (let l = 1; l < 16; l++){ code |= get(1); const c = t.c[l]; if (code - c < first) return t.s[i + code - first]; i += c; first = (first + c) << 1; code <<= 1; } throw new Error("gzip: damaged"); };
  const LB = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258], DB = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577];
  for (let last = 0; !last; ){
    last = get(1); const kind = get(2); let lt, dt;
    if (!kind){ bit = n = 0; const len = b[p] | b[p + 1] << 8; p += 4; out.set(b.subarray(p, p + len), o); p += len; o += len; continue; }
    if (kind === 1){ lt = tree(Array.from({ length: 288 }, (_, i) => i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8)); dt = tree(Array(30).fill(5)); }
    else {
      const nl = get(5) + 257, nd = get(5) + 1, nc = get(4) + 4, cl = Array(19).fill(0), L = [];
      for (let i = 0; i < nc; i++) cl[[16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15][i]] = get(3);
      const ct = tree(cl);
      while (L.length < nl + nd){ const s = sym(ct); if (s < 16) L.push(s); else { const v = s === 16 ? L[L.length - 1] : 0; for (let r = s === 16 ? 3 + get(2) : s === 17 ? 3 + get(3) : 11 + get(7); r; r--) L.push(v); } }
      lt = tree(L.slice(0, nl)); dt = tree(L.slice(nl));
    }
    for (let s; (s = sym(lt)) !== 256; ){
      if (s < 256){ out[o++] = s; continue; }
      s -= 257; let len = LB[s] + (s < 8 || s === 28 ? 0 : get((s >> 2) - 1)); const d = sym(dt), from = DB[d] + (d < 4 ? 0 : get((d >> 1) - 1));
      for (; len; len--, o++) out[o] = out[o - from];
    }
  }
  return out;
}
const doneUse = rows => { LIB.done = new Map((rows || []).map(([t, a, s]) => [lnorm(t) + "|" + lnorm(a), s])); };
async function gunzipJSON(blob){
  if (!window.DecompressionStream) return JSON.parse(new TextDecoder().decode(gunzipOld(new Uint8Array(await blob.arrayBuffer()))));
  const st = blob.stream().pipeThrough(new DecompressionStream("gzip"));
  return JSON.parse(await new Response(st).text());
}
function libUse(J){
  LIB.genres = J.genres || []; LIB.combos = J.combos || []; LIB.gs = J.gs || []; LIB.made = J.made || ""; LIB.pool = J.pool || []; LIB.labels = J.labels || [];
  LIB.by = new Map(); LIB.titles = new Map(); doneUse(J.done);
  LIB.tracks = (J.tracks || []).map(([title, artist, src, stars, gi, letters]) => {
    const t = { title, artist, src, stars, k: lnorm(title) + "|" + lnorm(artist), letters: letters || "", genre: gi >= 0 ? LIB.gs[gi] || "" : "", n: lnorm(title + " " + artist) };
    t.w = t.n.split(" "); LIB.by.set(t.k, t); const k = lnorm(title); LIB.titles.has(k) ? LIB.titles.get(k).push(t) : LIB.titles.set(k, [t]);
    return t;
  });
  SUGP = null; gpLine(); if (S.view === "crate") render();
}
/* other versions of the same song in your collection (remix, instrumental …), the same rule as song() on the PC */
function songOf(title, artist){
  const t = unacc(title).toLowerCase(), base = lnorm(lnorm(t.replace(/[(\[].*?[)\]]|\s-\s.*$/g, " ")).replace(/\s+(instrumental|acapella|a cappella|extended( mix| version)?|original( mix| version)?|radio edit|club mix|remaster(ed)?)$/, "")) || lnorm(t);
  const arts = unacc(artist).toLowerCase().split(/\s*(?:[,&;\/]| x | vs\.? | feat\.? | ft\.? | featuring | and )\s*/).map(lnorm).filter(a => a.length > 2 && !/^(various( artists)?|va)$/.test(a));
  return { base: /^(untitled|intro|outro|interlude|skit)$/.test(base) ? "" : base, arts, all: " " + lnorm(t) + " " + arts.join(" ") + " " };
}
function versions(){
  const title = $("#tp-title").value, artist = $("#tp-artist").value, me = songOf(title, artist), key = lnorm(title) + "|" + lnorm(artist);
  if (!me.base) return [];
  const named = (a, b) => a.arts.some(n => b.all.includes(" " + n + " "));
  return LIB.tracks.filter(t => {
    if (!/[cs]/.test(t.src) || !t.n.startsWith(me.base) || lnorm(t.title) + "|" + lnorm(t.artist) === key) return false;
    const o = songOf(t.title, t.artist); return o.base === me.base && (named(me, o) || named(o, me));
  }).sort((a, b) => (!!b.genre - !!a.genre) || b.stars - a.stars);
}
function verOpen(){
  const V = versions();
  $("#ver-l").innerHTML = V.slice(0, 12).map((t, i) => `<div class="it"><span class="m">${esc(t.title)}<br><span class="muted">${esc(t.artist)}</span><br>${t.stars ? t.stars + "★ " : "no stars · "}${esc([t.genre || "no genre", t.letters].filter(Boolean).join(" · "))}</span>${t.genre ? `<button class="btn sm dark" data-i="${i}">TAKE GENRE</button>` : ""}</div>`).join("") + (V.length > 12 ? `<p class="muted">and ${V.length - 12} more</p>` : "");
  $("#ver-l")._v = V; $("#ver").classList.add("on");
}
$("#ver").addEventListener("click", e => {
  const b = e.target.closest("[data-i]");
  if (b){ GP.undo = { items: JSON.parse(JSON.stringify(GP.items)), touched: GP.touched }; GP.items = gpParse($("#ver-l")._v[+b.dataset.i].genre); GP.touched = true; buzz(12); gpLine(); }
  if (b || e.target.id === "ver" || e.target.id === "ver-x") $("#ver").classList.remove("on");
});
async function libLoad(fresh){
  if (!LIB.tracks.length){ try { const b = await chunksOf("pocketlib:"); if (b.length) libUse(await gunzipJSON(b[0])); } catch(e){} }
  if (!S.cfg) return;
  if (!fresh && Date.now() - (+localStorage.getItem("cb-lib-t") || 0) < 30 * 60 * 1000 && LIB.tracks.length) return;
  try {
    const r = await gh("/contents/pocket_lib.json.gz", {}, "application/vnd.github.raw+json");
    if (!r.ok) return;
    const blob = new Blob([await r.arrayBuffer()], { type: "application/gzip" });
    libUse(await gunzipJSON(blob));
    await putChunk("pocketlib:0", blob); localStorage.setItem("cb-lib-t", Date.now());
  } catch(e){}
}

/* ---- track lookup: a few letters of title and/or artist -> the track, stick tracks first */
const SRC = { s: ["STICK", 4], p: ["SET", 3.5], i: ["INTAKE", 2.5], w: ["WANT", 1.5], c: ["", 0] };
function sugPool(){
  const out = LIB.tracks.slice(), have = new Set(LIB.tracks.map(t => t.n));
  const extra = (PL.set ? PL.set.tracks : []).concat(...LS.lists.map(l => l.tracks));
  for (const x of extra){ const n = lnorm(x.title + " " + (x.artist || "")); if (!n || have.has(n)) { const t = LIB.by.get(lnorm(x.title) + "|" + lnorm(x.artist)); if (t && !t.src.includes("p")) t.src += "p"; continue; }
    have.add(n); out.push({ title: x.title, artist: x.artist || "", src: "p", stars: 0, genre: "", n, w: n.split(" ") }); }
  return out;
}
let SUGP = null;
function sugFind(q){
  const qw = lnorm(q).split(" ").filter(Boolean); if (!qw.length) return [];
  const sent = new Set((S.sentNames || []));
  const res = [];
  for (const t of (SUGP || (SUGP = sugPool()))){
    let sc = 0, ok = true;
    for (const w of qw){
      let b = 0;
      for (const x of t.w){ if (x === w){ b = 3; break; } if (x.startsWith(w)) b = Math.max(b, 2); else if (w.length >= 3 && x.includes(w)) b = Math.max(b, 1); }
      if (!b){ ok = false; break; } sc += b;
    }
    if (!ok) continue;
    let bonus = 0; for (const c of t.src) bonus = Math.max(bonus, (SRC[c] || [0, 0])[1]);
    sc += bonus + (t.stars ? 0 : 0.5) - (sent.has(t.n) ? 3 : 0);
    res.push([sc, t]);
  }
  return res.sort((a, b) => b[0] - a[0]).slice(0, 6).map(x => x[1]);
}
function sugShow(){
  const q = ($("#tp-title").value + " " + $("#tp-artist").value).trim(), box = $("#tp-sug");
  if (q.length < 2 || !(LIB.tracks.length || PL.sets.length || LS.lists.length)){ box.classList.remove("on"); return; }
  const r = sugFind(q);
  if (!r.length){ box.innerHTML = '<div class="hd">NOT IN YOUR LIBRARY · KEEP TYPING, IT SENDS AS TYPED</div>'; box.classList.add("on"); return; }
  box.innerHTML = r.map((t, i) => {
    const tags = [...t.src].map(c => SRC[c] && SRC[c][0] ? `<em class="${c === "s" ? "s" : ""}">${SRC[c][0]}</em>` : "").join("");
    return `<div class="sg" data-i="${i}"><span class="m">${esc(t.title)}<small>${esc(t.artist)}</small></span>${tags}${t.stars ? `<em>${t.stars}★</em>` : ""}</div>`;
  }).join("");
  box._r = r; box.classList.add("on");
}
function sugPick(t){
  $("#tp-title").value = t.title; $("#tp-artist").value = t.artist; $("#tp-sug").classList.remove("on");
  document.activeElement && document.activeElement.blur && document.activeElement.blur();
  buzz(15); tpKnow();
}
/* the track in the form: its stars and genre in your collection, if known */
function tpKnow(){
  const t = LIB.by.get(lnorm($("#tp-title").value) + "|" + lnorm($("#tp-artist").value)) ||
    LIB.tracks.find(x => lnorm(x.title) === lnorm($("#tp-title").value) && (!$("#tp-artist").value || x.n.includes(lnorm($("#tp-artist").value))));
  TP.had = t ? t.stars : 0;
  const key = lnorm($("#tp-title").value) + "|" + lnorm($("#tp-artist").value);
  if (!GP.touched && key !== GP.key){ GP.orig = t ? t.genre : ""; GP.items = gpParse(GP.orig); GP.undo = null; }
  GP.key = key;
  gpLine(); if (S.legend) renderTap();
}

/* ---- genre picker: Genre, then its descriptors, then + GENRE or DONE. Your own words, most used first. */
const GP = { items: [], orig: "", touched: false, undo: null, cur: -1, step: "g", az: "" };
function gpParse(g){
  const out = [];
  for (const part of String(g || "").split(",")) for (const tok of part.split("/").map(x => x.trim()).filter(Boolean)){
    if (/^[A-Z0-9]/.test(tok) || !out.length) out.push({ g: tok[0].toUpperCase() + tok.slice(1), d: [] });
    else if (!out[out.length - 1].d.includes(tok.toLowerCase())) out[out.length - 1].d.push(tok.toLowerCase());
  }
  return out;
}
const gpStr = items => items.map(x => [x.g, ...x.d].join("/")).join(", ");
function gpSpec(){ const s = gpStr(GP.items); return GP.touched && s !== gpStr(gpParse(GP.orig)) ? s : ""; }
function gpVocab(){
  if (LIB.genres.length) return LIB.genres;
  const L = S.legend, seen = new Map();          // before the PC sent your words: the genre folder names
  for (const c of (L && L.genre_clusters) || []) for (const x of gpParse(c.replace(/\//g, ","))) if (!seen.has(x.g.toLowerCase())) seen.set(x.g.toLowerCase(), { g: x.g, n: 1, f: 1, d: [], w: [] });
  return [...seen.values()];
}
function gpLine(){
  const e = $("#tp-gline"); if (!e) return;
  const s = gpStr(GP.items);
  e.textContent = s || "GENRE ▸ tap to search";
  e.classList.toggle("empty", !s); e.classList.toggle("kept", !!s && !gpSpec()); tpMark();
  gqRender();
}
/* quick genre row on the page: your top genres, then what usually goes with the last one (/detail, + genre) */
function gqRender(){
  const V = gpVocab(), find = g => V.find(x => x.g.toLowerCase() === g.toLowerCase()), it = GP.items, last = it[it.length - 1], out = [];
  const add = (kind, w, label, cls = "") => out.push(`<button class="${cls}" data-k="${kind}" data-w="${esc(w)}">${esc(label)}</button>`);
  const vs = $("#tp-title").value.trim() ? versions().length : 0;
  if (vs) out.push(`<button class="v" data-k="v">${vs} OTHER VERSION${vs === 1 ? "" : "S"}</button>`);
  if (GP.undo) out.push('<button class="u" data-k="u" aria-label="undo genre">↶</button>');
  if (!last) V.slice().sort((a, b) => (b.f - a.f) || (b.n - a.n)).slice(0, 10).forEach(x => add("g", x.g, x.g));
  else {
    ((find(last.g) || {}).d || []).map(x => x[0]).filter(d => !last.d.includes(d)).slice(0, 6).forEach(d => add("d", d, "/" + d));
    const taken = new Set(it.map(x => x.g.toLowerCase())), sc = new Map();
    for (const x of it) for (const [g, n] of (find(x.g) || {}).w || []) if (!taken.has(g.toLowerCase())) sc.set(g, (sc.get(g) || 0) + n);
    [...sc.keys()].sort((a, b) => sc.get(b) - sc.get(a)).slice(0, 5).forEach(g => add("g", g, "+ " + g, "add"));
  }
  $("#tp-gq").innerHTML = out.join(""); $("#tp-gq").scrollLeft = 0;
}
$("#tp-gq").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.k === "v"){ verOpen(); return; }
  if (b.dataset.k === "u"){ Object.assign(GP, GP.undo, { undo: null }); }
  else {
    GP.undo = { items: JSON.parse(JSON.stringify(GP.items)), touched: GP.touched }; GP.touched = true;
    if (b.dataset.k === "g") GP.items.push({ g: b.dataset.w, d: [] }); else GP.items[GP.items.length - 1].d.push(b.dataset.w);
  }
  buzz(10); gpLine();
});
function gpOpen(){ GP.cur = -1; GP.step = "g"; GP.az = ""; $("#gp-q").value = ""; $("#gp").classList.add("on"); gpRender(); }
function gpClose(){ $("#gp").classList.remove("on"); GP.undo = null; gpLine(); if (S.legend) renderTap(); }
const gpMatch = (name, q) => !q || lnorm(name).split(" ").some(w => w.startsWith(q)) || (q.length >= 3 && lnorm(name).includes(q));
function gpRender(){
  const V = gpVocab(), q = lnorm($("#gp-q").value), cur = GP.items[GP.cur];
  $("#gp-built").innerHTML = GP.items.length ? GP.items.map((x, i) => `<span class="gb ${i === GP.cur ? "cur" : ""}" onclick="gpEdit(${i})">${esc([x.g, ...x.d].join("/"))}</span>`).join("")
    : `<span class="muted">${GP.orig ? "was: " + esc(GP.orig) : "first genre = main one"}</span>`;
  $("#gp-more").style.display = GP.step === "d" ? "" : "none";
  const same = !gpSpec() && GP.items.length && GP.orig;
  $("#gp-done").textContent = same ? "✓ RIGHT AS IT IS" : "DONE ✓";
  let h = "";
  if (GP.step === "g"){
    $("#gp-step").textContent = GP.items.length ? "+ GENRE" : "GENRE";
    if (GP.items.length && !GP.touched) h += '<h4>TAP ONE ABOVE TO FIX IT · PICK BELOW TO ADD</h4>';
    const taken = new Set(GP.items.map(x => x.g.toLowerCase()));
    let list;
    if (GP.az) list = V.filter(x => lnorm(x.g)[0] === GP.az.toLowerCase()).sort((a, b) => a.g.localeCompare(b.g));
    else if (q) list = V.filter(x => gpMatch(x.g, q));
    else if (GP.items.length){                   // what you usually put next to what is already there
      const sc = new Map();
      for (const it of GP.items){ const v = V.find(x => x.g.toLowerCase() === it.g.toLowerCase()); for (const [g, n] of (v && v.w) || []) sc.set(g, (sc.get(g) || 0) + n); }
      list = [...sc.keys()].sort((a, b) => sc.get(b) - sc.get(a)).map(g => V.find(x => x.g === g) || { g, n: 0, d: [], w: [] });
      for (const v of V) if (list.length < 15 && !list.includes(v)) list.push(v);
    } else list = V.slice().sort((a, b) => (b.f - a.f) || (b.n - a.n));
    list = list.filter(x => !taken.has(x.g.toLowerCase())).slice(0, GP.az ? 60 : 15);
    if (!GP.items.length && !q && !GP.az && LIB.combos.length)
      h += `<h4>YOUR USUAL</h4><div class="gp-grid two">` + LIB.combos.slice(0, 4).map((c, i) => `<div class="gc combo" onclick="gpCombo(${i})">${esc(c[0])}</div>`).join("") + "</div><h4>GENRE</h4>";
    h += `<div class="gp-grid">` + list.map(x => `<div class="gc${x.g.length > 8 ? " long" : ""}" onclick="gpPickG('${esc(x.g).replace(/'/g, "\\'")}')">${esc(x.g)}</div>`).join("");
    const typed = $("#gp-q").value.trim();
    if (typed && !V.some(x => lnorm(x.g) === q)) h += `<div class="gc new" onclick="gpPickG(null)">+ ${esc(typed[0].toUpperCase() + typed.slice(1))}<small>new</small></div>`;
    h += "</div>";
    if (!list.length && !typed) h += '<p class="muted">Nothing here yet.</p>';
    const letters = [...new Set(V.map(x => lnorm(x.g)[0]).filter(Boolean))].sort();
    $("#gp-az").innerHTML = letters.map(l => `<button class="${GP.az === l.toUpperCase() ? "on" : ""}" onclick="gpAZ('${l.toUpperCase()}')">${l.toUpperCase()}</button>`).join("");
    $("#gp-az").style.display = "flex";
  } else {
    $("#gp-step").textContent = cur.g + " / …";
    const v = V.find(x => x.g.toLowerCase() === cur.g.toLowerCase()), all = new Map();
    for (const [d, n] of (v && v.d) || []) all.set(d, n * 100);
    for (const g of V) for (const [d, n] of g.d || []) all.set(d, (all.get(d) || 0) + n / 100);
    let list = [...all.keys()].sort((a, b) => all.get(b) - all.get(a));
    list = (q ? list.filter(d => gpMatch(d, q)) : list).slice(0, 18);
    for (const d of cur.d) if (!list.includes(d)) list.unshift(d);
    h += `<div class="gp-tools"><button class="btn sm" onclick="gpFirst()">◀ MAKE MAIN</button><button class="btn sm" onclick="gpDrop()">✕ REMOVE ${esc(cur.g)}</button></div>`;
    h += `<div class="gp-grid">` + list.map(d => `<div class="gc ${cur.d.includes(d) ? "on" : ""}${d.length > 8 ? " long" : ""}" onclick="gpPickD('${esc(d).replace(/'/g, "\\'")}')">${esc(d)}</div>`).join("");
    const typed = $("#gp-q").value.trim().toLowerCase();
    if (typed && !list.includes(typed)) h += `<div class="gc new" onclick="gpPickD(null)">+ ${esc(typed)}<small>new</small></div>`;
    h += "</div>";
    if (!list.length && !typed) h += '<p class="muted">No descriptors used with this genre yet: type one, or DONE / + GENRE.</p>';
    $("#gp-az").style.display = "none";
  }
  $("#gp-body").innerHTML = h; $("#gp-body").scrollTop = 0;
}
function gpPickG(g){
  if (g === null){ const t = $("#gp-q").value.trim(); g = t[0].toUpperCase() + t.slice(1); }
  GP.touched = true; GP.items.push({ g, d: [] }); GP.cur = GP.items.length - 1; GP.step = "d"; GP.az = "";
  $("#gp-q").value = ""; buzz(12); gpRender();
}
function gpPickD(d){
  if (d === null){ d = $("#gp-q").value.trim().toLowerCase().replace(/[\/,]/g, " "); if (!d) return; }
  const c = GP.items[GP.cur]; const i = c.d.indexOf(d); if (i < 0) c.d.push(d); else c.d.splice(i, 1);
  GP.touched = true; $("#gp-q").value = ""; buzz(10); gpRender();
}
function gpCombo(i){ GP.items = gpParse(LIB.combos[i][0]); GP.touched = true; buzz(15); gpClose(); }
function gpEdit(i){ GP.cur = i; GP.step = "d"; $("#gp-q").value = ""; gpRender(); }
function gpFirst(){ const [x] = GP.items.splice(GP.cur, 1); GP.items.unshift(x); GP.cur = 0; GP.touched = true; gpRender(); }
function gpDrop(){ GP.items.splice(GP.cur, 1); GP.touched = true; GP.cur = -1; GP.step = "g"; gpRender(); }
function gpAZ(l){ GP.az = GP.az === l ? "" : l; $("#gp-q").value = ""; gpRender(); }
function gpMore(){ GP.cur = -1; GP.step = "g"; GP.az = ""; $("#gp-q").value = ""; gpRender(); }
function gpReset(){ Object.assign(GP, { items: [], orig: "", touched: false, undo: null, cur: -1, step: "g", az: "" }); gpLine(); }
$("#tp-gline").onclick = gpOpen;
$("#gp-done").onclick = gpClose; $("#gp-more").onclick = gpMore;
$("#gp").addEventListener("click", e => { if (e.target.id === "gp") gpClose(); });
$("#gp-q").addEventListener("input", () => { GP.az = ""; gpRender(); });
$("#gp-q").addEventListener("keydown", e => { if (e.key === "Enter"){ e.preventDefault(); const f = $("#gp-body .gc:not(.combo)"); if (f) f.click(); } });
$("#gp-qx").onclick = () => { $("#gp-q").value = ""; gpRender(); };
for (const k of ["#tp-title", "#tp-artist"]){
  $(k).addEventListener("input", () => { TP.had = 0; if (!GP.touched){ GP.items = []; GP.orig = ""; gpLine(); } tpMark(); sugShow(); });
  $(k).addEventListener("focus", () => { SUGP = null; sugShow(); });
  $(k).addEventListener("blur", () => setTimeout(() => { $("#tp-sug").classList.remove("on"); tpKnow(); }, 200));
}
$("#tp-sug").addEventListener("pointerdown", e => e.preventDefault());   // keeps the keyboard field focused until the tap lands
$("#tp-sug").addEventListener("click", e => { const r = e.target.closest(".sg"); if (r) sugPick($("#tp-sug")._r[+r.dataset.i]); });
$("#tp-misc").addEventListener("input", tpMark);
$("#tp-tx").onclick = () => { $("#tp-title").value = ""; $("#tp-artist").value = ""; TP.had = 0; if (!GP.touched) gpReset(); $("#tp-title").focus(); };

/* ------------------------------------------------------------ GitHub (private repo) */
function timeLimit(ms){                // Safari 15 has no AbortSignal.timeout
  if (AbortSignal.timeout) return AbortSignal.timeout(ms);
  const c = new AbortController(); setTimeout(() => c.abort(), ms); return c.signal;
}
function gh(path, init = {}, accept){
  const c = S.cfg;
  return fetch("https://api.github.com/repos/" + encodeURIComponent(c.owner) + "/" + encodeURIComponent(c.repo) + path, Object.assign({ cache: "no-store", signal: timeLimit(120000) }, init, {
    headers: Object.assign({ Authorization: "Bearer " + c.token, Accept: accept || "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28" }, init.headers || {})
  }));
}
async function ghJSON(path, init){ const r = await gh(path, init); if (!r.ok){ const e = new Error(r.status + " " + (await r.text()).slice(0, 120)); e.status = r.status; throw e; } return r.json(); }
async function ensureInbox(){
  if (S.inboxOk) return;
  const r = await gh("/branches/inbox");
  if (r.status === 404){
    const repo = await ghJSON("");
    const ref = await ghJSON("/git/ref/heads/" + repo.default_branch);
    const c = await gh("/git/refs", { method: "POST", body: JSON.stringify({ ref: "refs/heads/inbox", sha: ref.object.sha }) });
    if (!c.ok && c.status !== 422) throw Object.assign(new Error("Could not create the inbox"), { status: c.status });
  } else if (!r.ok) throw Object.assign(new Error("GitHub " + r.status), { status: r.status });
  S.inboxOk = true;
}
function b64(blob){ return new Promise((ok, no) => { const fr = new FileReader(); fr.onload = () => ok(String(fr.result).split(",")[1]); fr.onerror = () => no(fr.error); fr.readAsDataURL(blob); }); }
async function putFile(path, content64, msg){
  const r = await gh("/contents/" + path, { method: "PUT", body: JSON.stringify({ message: msg, content: content64, branch: "inbox" }) });
  if (r.ok) return;
  const why = await r.text().catch(() => "");
  if (r.status === 422 && /sha/.test(why)) return;            // already there (resend after a crash)
  const e = new Error("Upload failed (" + r.status + ")"); e.status = r.status; throw e;
}
const utf8b64 = s => btoa(unescape(encodeURIComponent(s)));
async function loadLegend(){
  const r = await gh("/contents/legend.json");
  if (!r.ok) throw new Error(r.status === 404 ? "legend.json is not in the private repo yet" : "GitHub " + r.status);
  const j = await r.json();
  const txt = new TextDecoder().decode(Uint8Array.from(atob(j.content.replace(/\n/g, "")), c => c.charCodeAt(0)));
  S.legend = JSON.parse(txt); save(LEG_KEY, S.legend); renderLegend();
}

/* ------------------------------------------------------------ what is waiting, what arrived, what went wrong */
S.pc = load("cb-pc"); S.err = "";          // pc = the PC's own report (pc_status.json) + what lies in the inbox
function plainErr(e){
  if (!navigator.onLine) return "no internet on this phone";
  if (e.status === 401) return "GitHub says the key is wrong or expired. Put a new one into SETUP";
  if (e.status === 403 || e.status === 404) return "GitHub refused (" + e.status + "). The key may not cover the private repo: check SETUP";
  if (e.status === 409) return "the inbox was busy";
  if (e.status) return "GitHub answered with error " + e.status;
  return "no connection to GitHub";
}
/* one state per upload: phone, inbox, pc, problem, lost (sent, but neither in the inbox nor on the PC), sent (no report yet) */
function fate(name, sent, sentAt){
  if (!sent) return { k: "phone", t: PC ? "NOT SAVED YET" : "ON THIS PHONE" };
  if (PC) return { k: "pc", t: "SAVED ✓" };
  const P = S.pc || {}, bad = (P.failed || []).find(x => x.name === name);
  if (bad) return { k: "problem", t: "⚠ PC PROBLEM", why: bad.why };
  if ((P.got || []).includes(name)) return { k: "pc", t: "ON THE PC ✓" };
  if ((P.inbox || []).includes(name)) return { k: "inbox", t: "IN THE INBOX" };
  const stamp = n => n.split("_")[1], old = (P.got || []).length >= 1000 && stamp(name) < stamp(P.got[0]);
  if (P.inbox && P.seen && sentAt && !old && new Date(P.seen) > new Date(sentAt)) return { k: "lost", t: "⚠ NOT FOUND" };
  return { k: "sent", t: "SENT" };
}
function fates(it){
  if (it.kind !== "set") return [fate(it.kind + "_" + it.id, it.status === "sent", it.sentAt)];
  return it.parts.map(p => fate(`set_${it.id}_p${String(p.no).padStart(3, "0")}`, p.sent, p.sentAt));
}
async function loadPc(force){
  if (!S.cfg || !navigator.onLine || (!force && Date.now() - (S.pcT || 0) < 60000)) return;
  S.pcT = Date.now();
  try {
    const t = await gh("/git/trees/inbox?recursive=1");           // inbox first: what leaves it meanwhile is in the report
    const r = await gh("/contents/pc_status.json", {}, "application/vnd.github.raw+json");
    if (!t.ok && t.status !== 404) return;
    const inbox = t.ok ? (await t.json()).tree.filter(x => /^inbox\/.+\.json$/.test(x.path)).map(x => x.path.slice(6, -5)) : [];
    if (!r.ok && r.status !== 404) return;
    S.pc = { ...(r.ok ? await r.json() : {}), inbox }; save("cb-pc", S.pc); render();
  } catch(e){}
}
async function sendAgain(){
  for (const it of await allItems()){
    if (it.kind !== "set"){ if (fates(it)[0].k === "lost"){ it.status = "new"; await putItem(it); } continue; }
    const f = fates(it); if (!f.some(x => x.k === "lost")) continue;
    it.parts.forEach((p, i) => { if (f[i].k === "lost") p.sent = false; }); await putItem(it);
  }
  render(); sendAll();
}

/* ------------------------------------------------------------ sending */
async function sendItem(it){
  if (it.kind === "note" && it.status !== "sent"){
    const blob = new Blob(await chunksOf(it.id + ":"), { type: it.mime || "audio/webm" });
    const base = `inbox/note_${it.id}`;
    await putFile(`${base}.${it.ext}`, await b64(blob), "note");
    await putFile(`${base}.json`, utf8b64(JSON.stringify({ kind: "note", id: it.id, recordedAt: it.recordedAt, durMs: it.dur, app: APP_VERSION, playingTitle: it.playingTitle, playingArtist: it.playingArtist })), "note meta");
    it.status = "sent"; it.sentAt = new Date().toISOString(); await putItem(it); render();
  }
  if (it.kind === "tap" && it.status !== "sent"){
    await putFile(`inbox/tap_${it.id}.json`, utf8b64(JSON.stringify({ kind: "tap", id: it.id, recordedAt: it.recordedAt, app: APP_VERSION, ...it.tap })), "tap");
    it.status = "sent"; it.sentAt = new Date().toISOString(); await putItem(it); render();
  }
  if (it.kind === "set"){
    let changed = false;
    for (const p of it.parts){
      if (p.sent || !p.ended) continue;
      const prefix = `${it.id}:${String(p.no).padStart(4, "0")}:`;
      const blobs = await chunksOf(prefix);
      if (!blobs.length){ p.sent = true; changed = true; continue; }
      const base = `inbox/set_${it.id}_p${String(p.no).padStart(3, "0")}`;
      await putFile(`${base}.${it.ext}`, await b64(new Blob(blobs, { type: it.mime || "audio/webm" })), "set part");
      const meta = { kind: "set", set: it.id, name: it.name || "Phone set", part: p.no, setStarted: it.setStarted, partStarted: p.started,
        offsetSec: (new Date(p.started) - new Date(it.setStarted)) / 1000, final: !!p.final, app: APP_VERSION };
      await putFile(`${base}.json`, utf8b64(JSON.stringify(meta)), "set part meta");
      p.sent = true; p.sentAt = new Date().toISOString(); changed = true; await putItem(it); render();
    }
    if (changed) await putItem(it);
  }
}
async function sendAll(){
  if (PC && !S.sending){
    S.sending = true;
    try { for (const it of await allItems()) if (it.kind === "tap" && it.status !== "sent"){ await pcApi("player/rate", { id: it.id, recordedAt: it.recordedAt, ...it.tap }); it.status = "sent"; await putItem(it); } S.err = ""; }
    catch(e){ S.err = "Crate Boy does not answer"; }
    S.sending = false; render(); return;
  }
  if (S.sending || !S.cfg) return;
  if (!navigator.onLine){ S.err = ""; render(); return; }
  S.sending = true; let err = null;
  try {
    const items = await allItems();
    if (items.some(it => fates(it).some(f => f.k === "phone"))){
      $("#net").textContent = "sending…";
      await ensureInbox();
      for (const it of items)
        try { await sendItem(it); }
        catch(e){ err = e; if (![409, 413, 422].includes(e.status)) break; }      // one bad item must not hold up the rest
    }
  } catch(e){ err = e; }
  finally { S.sending = false; }
  S.err = err ? plainErr(err) : "";
  if (document.visibilityState === "visible") await loadPc();
  render();
}
async function clearSent(){
  const items = await allItems(), done = items.filter(it => (it.kind !== "set" || it.state === "done") && fates(it).length && fates(it).every(f => f.k === "pc"));
  if (!done.length){ toast("Nothing to clear: only what the PC has confirmed can go.", 4000); return; }
  if (!confirm(`Delete ${done.length} item(s) from the phone? The PC has confirmed them. Everything else stays.`)) return;
  for (const it of done){ await delChunks(it.id + ":"); await delItem(it.id); }
  render();
}
async function share(id){
  const it = await getItem(id); const files = [];
  if (it.kind === "tap") files.push(new File([JSON.stringify({ kind: "tap", id, recordedAt: it.recordedAt, ...it.tap })], `tap_${id}.json`, { type: "application/json" }));
  else if (it.kind === "note") files.push(new File(await chunksOf(id + ":"), `note_${id}.${it.ext}`, { type: it.mime }));
  else for (const p of it.parts){ const b = await chunksOf(`${id}:${String(p.no).padStart(4, "0")}:`); if (b.length) files.push(new File(b, `set_${id}_p${String(p.no).padStart(3, "0")}.${it.ext}`, { type: it.mime })); }
  if (navigator.canShare && navigator.canShare({ files })) navigator.share({ files }).catch(() => {});
  else toast("Sharing files isn't supported in this browser.");
}

/* ------------------------------------------------------------ render */
function show(v){ if (S.view !== v) $("main").scrollTop = 0; S.view = v; if (v === "list") lsRender(); if (v === "queue") loadPc(true); document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.v === (v === "list" ? "tap" : v))); document.querySelectorAll(".view").forEach(e => e.classList.toggle("on", e.id === "v-" + v)); tpFit(); render(); }
async function render(){
  const items = (await allItems()).sort((a, b) => (b.recordedAt || b.setStarted).localeCompare(a.recordedAt || a.setStarted));
  const when = iso => { const d = new Date(iso); return d.toLocaleDateString([], { day: "2-digit", month: "2-digit" }) + " " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); };
  const notes = items.filter(i => i.kind === "note"), sets = items.filter(i => i.kind === "set"), taps = items.filter(i => i.kind === "tap");
  const unsent = notes.filter(n => n.status !== "sent").length + taps.filter(n => n.status !== "sent").length + sets.reduce((a, s) => a + s.parts.filter(p => !p.sent).length, 0);
  $("#qn").textContent = unsent ? "(" + unsent + ")" : "";
  const n = {}; for (const f of items.flatMap(fates)) n[f.k] = (n[f.k] || 0) + 1;
  const seen = S.pc && S.pc.seen, off = !navigator.onLine;
  if (!S.sending) $("#net").textContent = n.phone ? `${S.err ? "⚠" : "·"} ${n.phone} waiting` : n.problem || n.lost ? "⚠ see SENT" : n.inbox || n.sent ? "✓ sent" : n.pc ? "✓ on the PC" : "·";
  $("#q-sum").innerHTML = [
    n.phone ? `<b>${n.phone}</b> on this phone, not sent yet${off ? ": no internet, goes out by itself later" : S.err ? ": " + esc(S.err) + ". Tries again by itself" : !S.cfg ? ": not connected, see SETUP" : ""}` : "",
    n.inbox ? `<b>${n.inbox}</b> safe in the inbox. The PC has not picked ${n.inbox === 1 ? "it" : "them"} up yet: open Crate Boy on the PC` : "",
    n.sent ? `<b>${n.sent}</b> sent, no word from the PC yet` : "",
    n.pc ? `<b>${n.pc}</b> arrived on the PC ✓` : "",
    n.problem ? `<b>${n.problem}</b> with a problem on the PC (reason below)` : "",
    n.lost ? `<b>${n.lost}</b> sent, but neither in the inbox nor on the PC. <button class="btn sm" onclick="sendAgain()">SEND AGAIN</button>` : "",
  ].filter(Boolean).map(x => `<p>${x}.</p>`).join("") + `<p class="muted">${seen ? "PC last reported " + when(seen) : "The PC has not reported yet: it does after its next update and start"}.</p>`;
  $("#sets").innerHTML = sets.map(s => {
    const sent = s.parts.filter(p => p.sent).length;
    const act = s.state === "interrupted" ? `<button class="btn sm dark" onclick="setStart('${s.id}')">RESUME</button>` : "";
    return `<div class="it"><span class="k">SET</span><span class="m">${esc(s.name || "set")} · ${when(s.setStarted)}<br><span class="muted">${s.parts.length} part(s) · ${sent} sent · ${s.state}</span></span>${act}<button class="btn sm" onclick="share('${s.id}')">SHARE</button></div>`;
  }).join("") || '<p class="muted">No sets yet.</p>';
  $("#queue").innerHTML = items.map(i => {
    const F = fates(i), worst = ["problem", "lost", "phone", "inbox", "sent", "pc"].map(k => F.find(f => f.k === k)).find(Boolean) || { t: "EMPTY" };
    return `<div class="it"><span class="k">${i.kind.toUpperCase()}</span><span class="m">${i.kind === "tap" ? esc(i.tap.title) + (i.tap.rating ? " · " + i.tap.rating + "★" : "") + "<br>" : i.playingTitle ? "during " + esc(i.playingTitle) + "<br>" : ""}${when(i.recordedAt || i.setStarted)}${i.kind === "set" ? " · " + i.parts.length + " parts" : ""}${worst.why ? "<br>" + esc(worst.why) : ""}</span><span class="s">${worst.t}</span>${i.kind === "tap" ? `<button class="btn sm" onclick="tpFix('${i.id}')">FIX</button>` : ""}${worst.k === "pc" ? "" : `<button class="btn sm" onclick="share('${i.id}')">SHARE</button>`}</div>`;
  }).join("") || '<p class="muted">Nothing sent yet.</p>';
  if (S.view === "crate") crateRender(taps.filter(t => fates(t)[0].k !== "pc").length);
  const intr = sets.find(s => s.state === "interrupted");
  $("#resume").innerHTML = intr && !rec ? `<div class="banner">A set was interrupted. <button class="btn sm" onclick="setStart('${intr.id}')">RESUME IT</button></div>` : "";
  if (!S.cfg && !PC) $("#resume").innerHTML += '<div class="banner">Not connected yet: open SETUP. Recording works anyway, it sends later.</div>';
}
function renderLegend(){
  const L = S.legend;
  renderTap();
  gpLine();
  if (!L){ $("#legend").innerHTML = "<h2>LEGEND</h2><p>Connect in SETUP to load your legend from the private repo.</p>"; $("#b-legend").innerHTML = "";
    return; }
  const groups = [["ENERGY", L.order.energy], ["VIBE", L.order.vibe], ["ELEMENTS", L.order.elem], ["ROLE", L.order.role]];
  $("#legend").innerHTML = "<h2>WHAT THE LETTERS MEAN</h2>" + groups.map(([g, o]) => `<h3>${g}</h3>` + [...o].map(c => `<div class="l"><b>${esc(c)}</b><span>${esc(L.legend[c] || "")}</span></div>`).join("")).join("") +
    `<h3>WRITING</h3><p>- = from … to … · &amp; = both at once · + = stronger · ! = very (rare)</p>`;
  $("#b-legend").innerHTML = groups.map(([g, o]) => [...o].map(c => `<div><b>${esc(c)}</b>${esc(L.short && L.short[c] || L.legend[c] || "")}</div>`).join("")).join("");
}

/* ------------------------------------------------------------ CRATE: score, quests, facts about the collection.
   The PC keeps the score (pc_status.json: xp). Until it sends it, the phone counts what was rated on it, 25 a level like the PC. */
const LEVELS = ["CRATE ROOKIE", "DIGGER", "SELECTOR", "CRATE KEEPER", "SELECTA", "RECORD SAGE", "CRATE WIZARD"];
let DAYS = load("cb-days");                      // {"2030-01-31": {n: rated, half: finished later, blind: from the blind spot}}
const dayKey = (d = new Date()) => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
function daysStart(items){ if (DAYS) return; DAYS = {};
  for (const i of items) if (i.kind === "tap" && !i.tap.fixes){ const k = dayKey(new Date(i.recordedAt)); (DAYS[k] = DAYS[k] || { n: 0 }).n++; }
  save("cb-days", DAYS); }
function score(){
  const D = DAYS || {}, n = Object.values(D).reduce((a, d) => a + d.n, 0), lv = Math.floor(n / 25); let streak = 0; const d = new Date();
  if (!D[dayKey(d)]) d.setDate(d.getDate() - 1);
  while (D[dayKey(d)]){ streak++; d.setDate(d.getDate() - 1); }
  const me = { xp: n, level: lv + 1, title: LEVELS[Math.min(lv, LEVELS.length - 1)], into: n % 25, need: 25, streak }, pc = S.pc && S.pc.xp;
  return { ...me, ...(pc && pc.need ? pc : {}), pc: !!(pc && pc.need), today: (D[dayKey()] || { n: 0 }).n, streak: Math.max(streak, (pc && pc.streak) || 0) };
}
function xpAdd(back, title, artist){
  DAYS = DAYS || {}; const d = DAYS[dayKey()] = DAYS[dayKey()] || { n: 0 }, t = LIB.by.get(lnorm(title) + "|" + lnorm(artist)), was = score();
  d.n++; if (back) d.half = (d.half || 0) + 1; if (t && S.blind && mainGenre(t) === S.blind) d.blind = (d.blind || 0) + 1;
  save("cb-days", DAYS); const now = score();
  if (now.level > was.level){ buzz([40, 60, 40, 60, 120]); toast("★ LEVEL UP! LV " + now.level + " · " + now.title + " ★", 4000); }
}
const mainGenre = t => t.genre.split(/[\/,]/)[0].trim();
function crateFacts(){
  const o = (S.legend && S.legend.order) || {}, F = { n: 0, rated: 0, sum: 0, stars: [0, 0, 0, 0, 0], ready: 0, role: {}, energy: {}, vibe: {}, genre: new Map(), artist: new Map(), song: new Map() };
  const add = (m, k, s) => { const x = m.get(k) || { name: k, n: 0, rated: 0, sum: 0, good: 0 }; x.n++; if (s){ x.rated++; x.sum += s; if (s > 3) x.good++; } m.set(k, x); };
  for (const t of LIB.tracks){
    if (!t.src.includes("c")) continue;
    const s = RATED[t.k] || LIB.done.get(t.k) || t.stars, g = mainGenre(t), a = t.artist.split(/\s*(?:[,;]|\s(?:feat|ft)\.?\s)\s*/i)[0].trim();
    F.n++; if (s){ F.rated++; F.sum += s; F.stars[s - 1]++; }
    if (g) add(F.genre, g, s);
    if (a && !/^(various( artists)?|va|unknown( artist)?)$/i.test(a)){ add(F.artist, a, s);
      const b = t.title.replace(/\s*[(\[].*$|\s+-\s.*$/, "").trim(); if (b.length > 2) add(F.song, b + " · " + a, s); }
    if (s > 3) for (const c of new Set(t.letters)) if ((o.vibe || "").includes(c)) F.vibe[c] = (F.vibe[c] || 0) + 1;
    const E = [...new Set(t.letters)].filter(c => (o.energy || "").includes(c));
    if (s > 3 && g && E.length){ F.ready++; for (const c of E) F.energy[c] = (F.energy[c] || 0) + 1; for (const c of new Set(t.letters)) if ((o.role || "").includes(c)) F.role[c] = (F.role[c] || 0) + 1; }
  }
  const G = [...F.genre.values()].sort((a, b) => b.n - a.n), big = G.filter(x => x.n >= 20);
  F.genres = G.slice(0, 8); F.blind = big.filter(x => x.rated < x.n).sort((a, b) => a.rated / a.n - b.rated / b.n)[0];
  F.dig = big.filter(x => x.rated >= 20 && x.good).sort((a, b) => b.good / b.rated - a.good / a.rated)[0];
  const A = [...F.artist.values()], mean = F.sum / (F.rated || 1), fair = x => (x.sum + 3 * mean) / (x.rated + 3);      // two lucky tracks do not beat ten good ones
  F.best = A.filter(x => x.rated > 2).sort((a, b) => fair(b) - fair(a)).slice(0, 8); F.most = A.filter(x => x.n > 1).sort((a, b) => b.n - a.n).slice(0, 8);
  F.artists = A.length; F.mean = mean; F.twin = [...F.song.values()].sort((a, b) => b.n - a.n)[0];
  return F;
}
const pct = (a, b) => b ? Math.round(100 * a / b) + "%" : "–";
function quests(F){
  const d = (DAYS && DAYS[dayKey()]) || { n: 0 }, half = Object.keys(DRAFTS).length, Q = [], q = (w, have, need) => Q.push([w, Math.min(have, need), need]);
  if (half || d.half){ const n = Math.min(3, half + (d.half || 0)); q(`Finish ${n} half-rated ${n === 1 ? "track" : "tracks"}`, d.half || 0, n); }
  q("Rate 10 tracks today", d.n, 10);
  const open = F.blind ? FP.tracks.filter(t => !isDone(t) && (x => x && mainGenre(x) === F.blind.name)(LIB.by.get(lnorm(t.title) + "|" + lnorm(t.artist)))).length : 0;
  if (F.blind && open + (d.blind || 0) > 4) q("Rate 5 from your blind spot: " + F.blind.name, d.blind || 0, 5);
  return Q;
}
function crateRender(way){
  const X = score(), F = crateFacts(), L = S.legend || {}, word = c => (L.short && L.short[c]) || c, box = (h, b) => `<div class="box">${h ? `<h2>${h}</h2>` : ""}${b}</div>`; S.blind = F.blind ? F.blind.name : "";
  const cols = (list, max = Math.max(1, ...list.map(x => x[1]))) => `<div class="cols">${list.map(([w, n]) => `<div><p><i style="height:${100 * n / max}%"></i></p><b class="px">${n}</b><span>${esc(w)}</span></div>`).join("")}</div>`;
  const per = (k, o) => [...(o || "")].map(c => [word(c), F[k][c] || 0]), low = l => l.reduce((a, b) => b[1] < a[1] ? b : a);
  const tbl = (h, rows) => rows.length ? `<table class="tbl"><tr><th>${h}</th><th>TRACKS</th><th>RATED</th><th>AVERAGE</th></tr>${rows.map(x => `<tr><td>${esc(x.name)}</td><td>${x.n}</td><td>${pct(x.rated, x.n)}</td><td>${x.rated ? (x.sum / x.rated).toFixed(1) + "★" : "–"}</td></tr>`).join("")}</table>` : '<p class="muted">Not enough ratings yet.</p>';
  const vibe = Object.entries(F.vibe).sort((a, b) => b[1] - a[1])[0], role = per("role", (L.order || {}).role), en = per("energy", (L.order || {}).energy);
  const week = [...Array(7)].reduce((a, _, i) => { const d = new Date(); d.setDate(d.getDate() - i); return a + (((DAYS || {})[dayKey(d)] || {}).n || 0); }, 0), left = FP.tracks.filter(t => !isDone(t)).length;
  const fun = [F.stars[4] && `${pct(F.stars[4], F.rated)} of the tracks you rated got 5★.`, vibe && `Your taste in one word: ${word(vibe[0])}. ${pct(vibe[1], F.stars[3] + F.stars[4])} of your 4★ and 5★ tracks have it.`,
    F.twin && F.twin.n > 2 && `You own ${F.twin.n} versions of ${F.twin.name}.`, F.rated && `Your average rating is ${F.mean.toFixed(1)}★.`, F.artists > 9 && `${F.artists} different artists live in your crate.`,
    week && left && `At this week's pace, this folder is rated in ${Math.ceil(left / week * 7)} days.`].filter(Boolean);
  $("#v-crate").innerHTML = box("", `<div style="display:flex;gap:12px;align-items:center"><div class="disc ${fpA.paused && $("#pl-audio").paused ? "" : "on"}"></div><div style="flex:1;min-width:0"><h2 style="font-size:12px;margin:0 0 6px">${esc(X.title)}</h2><span class="px">LV ${X.level} · ${X.need - X.into} XP TO NEXT</span><div class="xbar"><i style="width:${100 * X.into / X.need}%"></i></div></div></div>
      <div class="nums"><div>${X.xp}<small>XP</small></div><div>${X.today}<small>TODAY</small></div><div>${X.streak}<small>${X.streak === 1 ? "DAY" : "DAYS"} IN A ROW</small></div></div>
      <p class="muted">${PC ? "1 XP for every track on its way into Rekordbox." : X.pc ? (way ? way + " more on the way to the PC." : "The same score as on the PC.") : "1 XP a track, counted on this phone. The score of your PC joins in later."}</p>`)
    + box("TODAY'S QUESTS", quests(F).map(([w, h, n]) => `<p>${h >= n ? "☑" : "☐"} ${esc(w)} · ${h >= n ? "done!" : h + "/" + n}</p>`).join(""))
    + (!F.n ? box("YOUR CRATE", '<p class="muted">The facts appear as soon as the PC has sent your track list (needs internet once).</p>')
    : (fun.length ? box("FACT OF THE DAY", `<p>${esc(fun[Math.floor(Date.now() / 864e5) % fun.length])}</p>`) : "")
    + box("YOUR CRATE", `<span class="px">${pct(F.rated, F.n)} RATED · ${F.rated} OF ${F.n}</span><div class="xbar"><i style="width:${100 * F.rated / F.n}%"></i></div><h3>YOUR STARS</h3>${cols(F.stars.map((n, i) => [i + 1 + "★", n]))}`)
    + box("READY TO PLAY", `<div class="nums" style="margin:0 0 8px"><div>${F.ready}<small>WITH 4★ OR 5★, GENRE AND ENERGY</small></div></div>${F.ready ? `${en.length ? "<h3>BY ENERGY</h3>" + cols(en) : ""}${role.length ? "<h3>BY ROLE</h3>" + cols(role) + `<p>Biggest gap: ${esc(low(role)[0])}, only ${low(role)[1]}.</p>` : ""}` : ""}`)
    + box("GENRES", `${F.dig ? `<p>Best dig: ${esc(F.dig.name)}. ${pct(F.dig.good, F.dig.rated)} of what you rated there got 4★ or 5★.</p>` : ""}${F.blind ? `<p>Blind spot: ${esc(F.blind.name)}. Only ${pct(F.blind.rated, F.blind.n)} rated.</p>` : ""}${tbl("GENRE", F.genres)}`)
    + box("ARTISTS", `<h3>HIGHEST RATED, FROM 3 RATINGS ON</h3>${tbl("ARTIST", F.best)}<h3>MOST TRACKS IN YOUR CRATE</h3>${tbl("ARTIST", F.most)}`)
    + (LIB.labels.length ? box("LABELS", tbl("LABEL", LIB.labels.slice(0, 10).map(([name, n, rated, sum]) => ({ name, n, rated, sum })))) : ""));
}

/* ------------------------------------------------------------ inside Crate Boy on the PC */
let pcReady = null;
function pcLoad(){ return pcReady = (async () => {
  const J = await pcApi("player"), cur = fpOn() && fpA._t ? FP.tracks[LS.active.i] : null;
  S.legend = J.legend; S.pc = { xp: J.xp }; PL.sets = J.sets; LS.lists = J.lists; libUse(J.lib); renderLegend(); plRenderSets();
  SETS.files = J.own.map(n => ({ name: n + ".mp3", url: "/api/play/audio?set=" + encodeURIComponent(n) }));
  const T = J.tracks.map(([id, name, size, title, artist]) => ({ key: name + "|" + size, name, title, artist, url: "/api/player/audio?id=" + encodeURIComponent(id), ready: Promise.resolve() }));
  if (cur){ let i = T.findIndex(t => t.key === cur.key); if (i < 0) i = T.push(cur) - 1; else T[i] = cur; LS.active.i = i; }      // what plays goes on
  else if (LS.active && LS.active.name === FP.name) LS.active = null;
  FP.tracks = T; FP.past = []; FP.heard.clear(); FP.next = -1;
  $("#fp-hint").textContent = `${T.length} to rate: the same tracks as on the phone, if playlists are chosen for it on HOME.` + (J.away ? ` Not found on this PC: ${J.away}. Is the drive with your music connected?` : "");
  fpFolderBtn(); lsRender(); render();
})(); }
function pcNext(){ $(SETS.on ? "#pl-next" : "#fp-next").click(); }
async function pcSet(name){ await pcReady; const i = SETS.files.findIndex(f => f.name === name + ".mp3"); if (i < 0) toast("This set is not in Track-ID's my sets."); else setPlay(i); }
if (PC){
  document.body.classList.add("pc"); $("[data-v=tap]").textContent = "PLAYER"; pcLoad().catch(() => toast("Crate Boy does not answer. Is its window still open?", 6000));
  const A = $("#pl-audio"); let was = false, last = 0;
  setInterval(async () => {                      // the phone's follow page: what plays in a set, and its buttons
    const on = !!SETS.on; if (!on && !was) return; was = on; const pos = A.currentTime, seek = Math.abs(pos - last - 1) > 2; last = pos;
    try { await pcApi("play/report", { set: on ? SETS.on.replace(/\.mp3$/, "") : "", state: !on ? "stopped" : A.paused ? "paused" : "playing", pos_s: pos, seek });
      for (const c of (await pcApi("play/cmd")).cmds || []) c === "toggle" ? (A.paused ? A.play().catch(() => {}) : A.pause()) : $(c === "next" ? "#pl-next" : "#pl-prev").click(); } catch(e){}
  }, 1000);
  setInterval(async () => { try { const J = await pcApi("player/done"), n = LIB.done.size; doneUse(J.done); S.pc = { xp: J.xp }; if (n !== LIB.done.size){ fpDraw(); setsRender(); fpFolderBtn(); } } catch(e){} }, 15000);
  for (const a of [fpA, A]) a.addEventListener("play", () => parent.document.querySelectorAll("audio").forEach(x => x.pause()));
  // keys: space, 1 to 5, the letters, Enter sends, right = next track
  document.addEventListener("keydown", e => {
    if (S.view !== "tap" || e.target.matches("input,select") && e.target.type !== "range" || e.ctrlKey || e.altKey || e.metaKey || $("#gp").classList.contains("on")) return;
    const k = e.key, c = k.toUpperCase(), o = (S.legend || {}).order || {}, g = ["vibe", "elem", "role"].find(g => (o[g] || "").includes(c));
    if (k === " ") SETS.on ? (A.paused ? A.play() : A.pause()) : fpOn() ? $("#fp-pp").click() : $("#fp-go").click();
    else if (/^[1-5]$/.test(k)) tpStar(+k); else if (k === "Enter") tpSend(); else if (k === "ArrowRight") pcNext();
    else if (k.length === 1 && (o.energy || "").includes(c)) tpE(c); else if (k.length === 1 && g) tpCyc(g, c); else return;
    e.preventDefault();
  });
}

/* ------------------------------------------------------------ setup */
async function saveSetup(){
  const owner = $("#s-owner").value.trim(), repo = $("#s-repo").value.trim(), token = $("#s-token").value.trim() || (S.cfg && S.cfg.token);
  if (!owner || !repo || !token){ $("#s-status").textContent = "Fill in all three."; return; }
  S.cfg = { owner, repo, token }; S.inboxOk = false; $("#s-status").textContent = "Testing…";
  try {
    const info = await ghJSON("");
    if (!info.private){ $("#s-status").textContent = "That repo is PUBLIC. Use the private one."; return; }
    save(CFG_KEY, S.cfg); $("#s-token").value = "";
    try { await loadLegend(); $("#s-status").textContent = "Connected ✓ Legend loaded."; }
    catch(e){ $("#s-status").textContent = "Connected ✓ but: " + e.message; }
    render(); sendAll();
  } catch(e){ $("#s-status").textContent = e.status === 401 ? "Token wrong or expired." : e.status === 404 ? "Repo not found, or the token has no access to it." : "Failed: " + e.message; }
}

/* ------------------------------------------------------------ boot */
$("#tabs").onclick = e => { const b = e.target.closest("button"); if (b) show(b.dataset.v); };
const hb = $("#hold");
hb.addEventListener("pointerdown", holdStart); hb.addEventListener("pointerup", holdEnd); hb.addEventListener("pointercancel", holdEnd); hb.addEventListener("pointerleave", holdEnd);
hb.addEventListener("contextmenu", e => e.preventDefault());
$("#set-start").onclick = () => setStart();
$("#b-pause").onclick = setPause; $("#b-stop").onclick = setStop;
$("#send-now").onclick = () => { S.pcT = 0; sendAll(); toast(navigator.onLine ? "Sending…" : "No internet. It goes out by itself later."); };
$("#clear-sent").onclick = clearSent;
$("#s-save").onclick = saveSetup;
$("#tp-send").onclick = tpSend; $("#tp-clear").onclick = () => { const back = TP.fix || fpOn(), late = tpLate(), sent = late ? "" : TP.sent; if (TP.key && !late) tpDrop(TP.key); tpClear(); TP.sent = sent; if (back) tpBack(); if (SETS.on) plTick(true); }; $("#net").onclick = () => show("queue");
$("#tp-arc").onclick = () => { TP.join = "-"; renderTap(); }; $("#tp-both").onclick = () => { TP.join = "&"; renderTap(); };
{ const sn = load("cb-sent-names"); S.sentNames = sn && sn.day === new Date().toDateString() ? sn.n : []; }
/* The grow app (tank-log) runs on the same site, so its saved key can be reused without copying it. */
const growKey = (load("tanklog-cfg") || {}).token;
if (growKey){ $("#s-grow").style.display = "block";
  $("#s-grow").onclick = () => { $("#s-token").value = growKey; saveSetup(); }; }
if (S.cfg){ $("#s-owner").value = S.cfg.owner; $("#s-repo").value = S.cfg.repo; $("#s-token").placeholder = "saved · paste a new one to replace"; }
$("#s-ver").textContent = "Crate Boy Pocket " + APP_VERSION + " · " + (MIME || "no recorder support in this browser");
window.addEventListener("online", sendAll); window.addEventListener("offline", render);
if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});     // unsent ratings must survive a full phone
window.addEventListener("beforeunload", e => { if (rec){ e.preventDefault(); e.returnValue = ""; } });
setInterval(sendAll, 20000);
if (!PC && "serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
renderLegend();
checkInterrupted().then(render).then(sendAll);
allItems().then(L => { for (const i of L) if (i.kind === "tap" && i.tap.rating) RATED[lnorm(i.tap.title) + "|" + lnorm(i.tap.artist)] = i.tap.rating; daysStart(L); });
if (S.cfg) loadLegend().catch(() => {});
if (S.cfg) plLoadSets(); else plRenderSets();
libLoad();
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible"){ libLoad(); sendAll(); } });
lsRender();
