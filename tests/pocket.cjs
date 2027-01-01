/* The phone page and the PC app together, with invented music and a stand-in for GitHub.
   Needs playwright + ffmpeg + python. Run: node tests/pocket.cjs [folder for screenshots] */
const { chromium } = require("playwright"), { spawn, execFileSync } = require("child_process"), http = require("http"), fs = require("fs"), path = require("path"), os = require("os"), assert = require("assert");
const ROOT = path.join(__dirname, ".."), TMP = fs.mkdtempSync(path.join(os.tmpdir(), "cb-e2e-")), SHOTS = process.argv[2];
const GH = 8931, WEB = 8932, PC = 8818, procs = [], sleep = ms => new Promise(r => setTimeout(r, ms));
async function until(what, fn, ms = 20000){ const t = Date.now(); let e; while (Date.now() - t < ms){ try { if (await fn()) return; } catch(x){ e = x; } await sleep(150); } throw new Error("never happened: " + what + (e ? " (" + e.message + ")" : "")); }
const run = (cmd, args, opt) => { const p = spawn(cmd, args, { stdio: "ignore", ...opt }); procs.push(p); return p; };

(async () => {
  // invented music: three tagged in different ways, one with only a file name
  const M = path.join(TMP, "music"); fs.mkdirSync(M);
  const mp3 = (n, secs, ...a) => execFileSync("ffmpeg", ["-loglevel", "error", "-f", "lavfi", "-i", `sine=frequency=300:duration=${secs}`, "-b:a", "64k", ...a, path.join(M, n)]);
  mp3("a.mp3", 30, "-id3v2_version", "3", "-metadata", "title=Überfluß 東京", "-metadata", "artist=Sample Artist");
  mp3("b.mp3", 3, "-id3v2_version", "4", "-metadata", "title=Second <b>Tune</b>", "-metadata", "artist=Another & Friend");
  mp3("03 - File Name Guy - Third Tune.mp3", 30, "-id3v2_version", "0", "-write_id3v1", "0", "-map_metadata", "-1");
  mp3("d.mp3", 30, "-id3v2_version", "0", "-map_metadata", "-1");
  fs.appendFileSync(path.join(M, "d.mp3"), Buffer.concat([Buffer.from("TAG" + "Old Tag".padEnd(30, "\0") + "Short".padEnd(30, "\0")), Buffer.alloc(65)]));
  const files = ["a.mp3", "b.mp3", "03 - File Name Guy - Third Tune.mp3", "d.mp3"].map(f => path.join(M, f));

  // the PC app in its own folder, the stand-in for GitHub, the phone page
  const CB = path.join(TMP, "cb"); fs.cpSync(path.join(ROOT, "desktop/app"), path.join(CB, "app"), { recursive: true });
  fs.mkdirSync(path.join(CB, "OUT/.crateboy"), { recursive: true }); fs.mkdirSync(path.join(CB, "IN"));
  fs.writeFileSync(path.join(CB, "OUT/.crateboy/settings.json"), JSON.stringify({ github: { owner: "someone", repo: "data", token: "x" }, intake: Object.fromEntries(["drop", "flac", "mp3"].map(k => [k, path.join(TMP, k)])) }));
  fs.writeFileSync(path.join(CB, "IN/collection.xml"), `<DJ_PLAYLISTS Version="1.0.0"><COLLECTION>${files.map((f, i) => `<TRACK TrackID="${i}" Name="${i === 1 ? "Second &lt;b&gt;Tune&lt;/b&gt;" : "Tune " + i}" Artist="${i === 1 ? "Another &amp; Friend" : "Nobody"}" Rating="0" DateAdded="2030-01-0${i + 1}" Location="file://localhost${encodeURI(f)}"/>`).join("")}</COLLECTION></DJ_PLAYLISTS>`);
  // an album that is filed already, and the same music from another source waiting in NEW MUSIC, next to a new one
  for (const [to, f] of [["mp3/Dub/Filed release", 0], ["flac/Dub/Filed release", 0], ["drop/Second source", 0], ["drop/Brand new", 3]]){
    fs.mkdirSync(path.join(TMP, to), { recursive: true }); fs.copyFileSync(files[f], path.join(TMP, to, "some name.mp3")); }
  run("python3", [path.join(__dirname, "fake_github.py"), String(GH)]);
  const startPC = () => run("python3", ["server.py"], { cwd: path.join(CB, "app"), env: { ...process.env, CRATEBOY_NO_BROWSER: "1", CRATEBOY_RB_DB: path.join(TMP, "rb/master.db"), CRATEBOY_GH_API: `http://127.0.0.1:${GH}` } });
  const types = { ".html": "text/html", ".js": "text/javascript", ".woff2": "font/woff2", ".png": "image/png", ".webmanifest": "application/json" };
  let web = http.createServer((q, r) => { if (q.url === "/tests-sound") return r.end(fs.readFileSync(files[2])); const f = path.join(ROOT, q.url.split("?")[0].replace(/\/$/, "/index.html")); fs.readFile(f, (e, b) => { r.writeHead(e ? 404 : 200, { "Content-Type": types[path.extname(f)] || "text/plain" }); r.end(b); }); }).listen(WEB);
  const gh = (p, o) => fetch(`http://127.0.0.1:${GH}/repos/a/b${p}`, o);
  await until("fake GitHub", async () => (await gh("")).ok);
  const E = { vibe: "WDIFUSCGQ@TY", elem: "$XV§", role: "OBRE", energy: "ALMHP" };
  await gh("/contents/legend.json", { method: "PUT", body: JSON.stringify({ content: Buffer.from(JSON.stringify({ order: E, legend: {}, short: Object.fromEntries([...Object.values(E).join("")].map(c => [c, "Sample"])) })).toString("base64") }) });

  const br = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] });
  const ctx = await br.newContext({ viewport: { width: 360, height: 740 }, deviceScaleFactor: 2, hasTouch: true });
  const uploads = [], errors = [];
  await ctx.route("https://api.github.com/**", async rt => { const q = rt.request(); if (q.method() !== "GET") uploads.push(q.url() + " " + (q.postData() || "").length);
    const r = await fetch(q.url().replace("https://api.github.com", `http://127.0.0.1:${GH}`), { method: q.method(), headers: { accept: q.headers().accept || "" }, body: q.postData() || undefined });
    await rt.fulfill({ status: r.status, headers: { "access-control-allow-origin": "*" }, body: Buffer.from(await r.arrayBuffer()) }); });
  const page = await ctx.newPage(); page.on("pageerror", e => errors.push(e.message)); page.on("dialog", d => d.accept());
  const outside = []; page.on("request", q => { if (!/^(http:\/\/localhost|https:\/\/api\.github\.com|blob:|data:)/.test(q.url())) outside.push(q.url()); });
  const shot = async (n, p = page) => SHOTS && p.screenshot({ path: path.join(SHOTS, n + ".png") });
  const val = s => page.inputValue(s), txt = s => page.textContent(s), tab = async v => { await page.click(`#tabs [data-v=${v === "list" ? "tap" : v}]`); if (v === "list") await page.click(".mu-go:visible"); };
  await page.addInitScript(() => { if (!localStorage.getItem("cb-cfg")) localStorage.setItem("cb-cfg", JSON.stringify({ owner: "a", repo: "b", token: "t" })); });
  await page.goto(`http://localhost:${WEB}/`); await page.evaluate(() => navigator.serviceWorker.ready); await sleep(800); await page.reload(); await sleep(800);

  // open many files, titles come out of the files
  await tab("tap"); await shot("0-tap"); assert.ok(await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollHeight <= m.clientHeight; }), "rating fits one screen");
  // every function has its place: four tabs, and MUSIC inside RATE with tracks, sets and names
  const mu = async k => { await tab("list"); await page.click(`#mu-src [data-k=${k}]`); }, seen = (...ids) => Promise.all(ids.map(async id => assert.ok(await page.isVisible(id), id + " must be there")));
  assert.deepEqual(await page.evaluate(() => [...document.querySelectorAll("#tabs button")].map(b => b.textContent.trim())), ["RATE", "CRATE", "SENT", "SETUP"]);
  await seen("#fp-go", "#tp-send"); await mu("tracks"); await seen("#fp-dir", "#fp-hint"); await page.click("#fp-more"); await seen("#fp-opts label"); await shot("0b-more"); await page.click("#fp-more");
  await mu("sets"); await seen("#ls-own", "#pl-src label", "#pl-set", "#set-name", "#set-start", "#sets"); await shot("1-sets"); await mu("names"); await seen("#ls-pick", "#ls-reload", "#ls-items"); await shot("1b-names");
  await tab("setup"); await seen("#s-save", "#s-token", "#s-ver", "#legend .l"); await shot("1c-setup"); await tab("queue"); await seen("#send-now", "#clear-sent"); await tab("crate"); await until("CRATE is drawn", () => page.isVisible(".disc")); await shot("1d-crate-empty"); await mu("tracks"); await tab("tap"); await page.setInputFiles("#fp-file", files);
  await until("first track plays", async () => (await val("#tp-title")) === "Third Tune" && await page.evaluate(() => !document.querySelector("#fp-audio").paused));
  assert.equal(await val("#tp-artist"), "File Name Guy");
  await until("all titles read", () => page.evaluate(() => FP.tracks[3].title === "Old Tag"));
  assert.deepEqual(await page.evaluate(() => FP.tracks.map(t => [t.title, t.artist])), [["Third Tune", "File Name Guy"], ["Überfluß 東京", "Sample Artist"], ["Second <b>Tune</b>", "Another & Friend"], ["Old Tag", "Short"]]);
  assert.deepEqual(await page.evaluate(() => { const u = [0x54, 0x49, 0x54, 0x32, 0, 0, 0, 5, 0, 0, 1, 0xff, 0, 0xfe, 0x41, 0]; return [id3(new Uint8Array(u), 3, 0x80).title, id3(new Uint8Array([0x54, 0x54, 0x32, 0, 0, 3, 0, 0x48, 0x69]), 2, 0).title]; }), ["A", "Hi"]);
  // quick genre row: no pop-up, your top genres, then details and what goes with it, and one step back
  await page.evaluate(() => { libUse({ genres: [{ g: "Dub", n: 9, f: 9, d: [["deep'n'slow", 5], ["warm", 3]], w: [["House", 4]] }, { g: "House", n: 3, f: 3, d: [], w: [] }], combos: [], gs: [], tracks: [] }); });
  assert.ok(!await page.evaluate(() => document.querySelector("#gp").classList.contains("on")), "no pop-up on a new track");
  const gq = t => page.click(`#tp-gq button:text-is("${t}")`), spec = () => page.evaluate(() => gpSpec());
  await gq("Dub"); await gq("/deep'n'slow"); await gq("+ House"); assert.equal(await spec(), "Dub/deep'n'slow, House"); await gq("↶"); assert.equal(await spec(), "Dub/deep'n'slow");
  await shot("2-player"); assert.ok(await page.evaluate(() => document.querySelector("#tp-send").getBoundingClientRect().bottom <= document.querySelector("main").getBoundingClientRect().bottom), "SEND must be in reach");
  assert.ok(await page.evaluate(() => document.querySelector("#tp-stars").getBoundingClientRect().bottom <= document.querySelector("#tp-send").getBoundingClientRect().top), "stars sit right above SEND");
  const over = await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollHeight - m.clientHeight; }); assert.ok(over <= 0, "rating while playing must fit one screen, too tall by " + over);
  await page.click("#tp-gline"); await page.click("#gp-done"); await page.click("#tp-clear"); assert.equal(await val("#tp-title"), "Third Tune");
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "page is wider than the phone");

  // other versions of the song are pointed out, with how you named them
  assert.equal(await page.locator("#tp-gq .v").count(), 0);
  await page.evaluate(() => { libUse({ genres: [], combos: [], gs: ["Dub/warm, House"], tracks: [["Third Tune (Someone Remix)", "File Name Guy", "c", 4, 0, "A-L / D"], ["Third Tune - Instrumental", "File Name Guy, Friend", "c", 0, -1], ["Third Tune", "Another Guy", "c", 5, 0], ["Third Tune (VIP)", "File Name Guy", "w", 0, -1], ["Third Tune", "File Name Guy", "c", 0, -1]] }); });
  await page.click('#tp-gq button:text-is("2 OTHER VERSIONS")'); assert.match(await txt("#ver-l"), /Someone Remix.*4★ Dub\/warm, House · A-L \/ D.*Instrumental.*no stars · no genre/s); await shot("2a-versions");
  await page.click("#ver-l button"); assert.equal(await page.evaluate(() => gpSpec()), "Dub/warm, House"); assert.ok(!await page.isVisible("#ver")); await page.click("#tp-clear");

  // pause, seek, skip, back
  await page.click("#fp-pp"); assert.ok(await page.evaluate(() => fpA.paused)); await page.click("#fp-fwd");
  assert.ok(await page.evaluate(() => fpA.currentTime) > 20); await page.click("#fp-back"); await page.click("#fp-pp");
  await page.evaluate(() => { const e = document.querySelector("#fp-pos"); e.value = 12; e.dispatchEvent(new Event("input")); e.dispatchEvent(new Event("change")); });
  assert.ok(Math.abs(await page.evaluate(() => fpA.currentTime) - 12) < 1.5);
  await page.click("#tp-stars button:nth-child(2)"); await page.click("#fp-next");
  await until("skip", async () => (await val("#tp-title")) === "Überfluß 東京"); assert.equal(await page.evaluate(() => TP.rating), null, "stars of the skipped track must not stick");
  assert.match(await txt("#fp-now"), /1 HALF/); await page.click("#fp-prev"); await until("back", async () => (await val("#tp-title")) === "Third Tune"); assert.equal(await page.evaluate(() => TP.rating), 2, "a half-made rating comes back with its track");
  await page.reload(); await sleep(500); await tab("tap"); await page.setInputFiles("#fp-file", files); await until("also after a restart", async () => (await val("#tp-title")) === "Third Tune" && await page.evaluate(() => TP.rating === 2));
  await page.click("#tp-clear"); assert.deepEqual(await page.evaluate(() => [TP.rating, Object.keys(DRAFTS).length, document.querySelector("#tp-title").value]), [null, 0, "Third Tune"]); await page.click("#fp-next");

  // offline (also after a restart of the page): rate, next track, nothing lost
  await ctx.setOffline(true); await page.reload(); await sleep(500); await tab("tap"); await page.setInputFiles("#fp-file", files);
  await until("goes on where it was", async () => (await val("#tp-title")) === "Überfluß 東京");
  await page.click("#tp-stars button:nth-child(4)"); await page.click("#tp-send");
  // the track plays on with its rating in grey; a change to it goes out as a correction; ▶| goes on
  const grey = () => page.evaluate(() => document.querySelector("#v-tap").classList.contains("sent"));
  await until("grey after SEND", grey); assert.equal(await val("#tp-title"), "Überfluß 東京"); assert.ok(await page.evaluate(() => fpOn() && !fpA.paused && TP.rating === 4 && !tpBusy())); await shot("2c-sent");
  assert.match(await txt("#fp-now"), /^3 LEFT TO RATE · 1 DONE/); await page.click("#tp-send"); assert.equal(await page.evaluate(async () => (await allItems()).length), 1, "a second tap on SEND must not save twice");
  await page.click("#tp-stars button:nth-child(5)"); assert.ok(!await grey() && await page.evaluate(() => tpBusy())); await page.click("#tp-stars button:nth-child(4)"); assert.ok(await grey(), "changed back is saved again");
  await page.fill("#tp-misc", "late idea"); assert.ok(!await grey()); await page.click("#tp-send"); await until("grey again", grey); assert.equal(await val("#tp-title"), "Überfluß 東京");
  assert.deepEqual(await page.evaluate(async () => { const a = await allItems(), c = a.find(x => x.tap.fixes); return [a.length, a.some(x => x.id === c.tap.fixes && x.id < c.id && c.id.length === 18), c.tap.rating, c.tap.misc]; }), [2, true, 4, "late idea"]);
  const small = async what => { for (const [width, height] of [[360, 640], [393, 700], [412, 780], [360, 740]]){ await page.setViewportSize({ width, height }); await sleep(100); const o = await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollHeight - m.clientHeight; }); assert.ok(o <= 0, `${what} must not scroll at ${width}x${height}, too tall by ${o}`); if (width === 393) await shot("2e-fit " + what); } };
  await page.evaluate(() => { document.activeElement.blur(); window._t = FP.tracks[LS.active.i].title; FP.tracks[LS.active.i].title = "A rather long title of a track (Somebody Extended Remix)"; TP.energy = [["A", "+"], ["M", ""], ["P", ""]]; TP.vibe = { W: "", D: "!" }; fpDraw(); renderTap(); }); await small("player");
  await page.evaluate(() => { FP.tracks[LS.active.i].title = window._t; fpDraw(); });
  await page.click("#fp-next"); await until("next after ▶|", async () => (await val("#tp-title")) === "Second <b>Tune</b>"); assert.match(await txt("#fp-now"), /^3 LEFT TO RATE · 1 DONE/);
  await until("a finished track goes on by itself", async () => (await val("#tp-title")) === "Old Tag");
  await page.click("#fp-prev"); await page.click("#tp-stars button:nth-child(5)");   // the music never waits for a rating: the half-made one stays in the form, its SEND counts for its own track
  await until("the next one plays without SEND", () => page.evaluate(() => fpOn() && FP.tracks[LS.active.i].title === "Old Tag" && !!tpLate() && !fpA.paused));
  assert.equal(await val("#tp-title"), "Second <b>Tune</b>"); assert.equal(await page.evaluate(() => TP.rating), 5); assert.match(await txt("#tp-line"), /^EARLIER TRACK/); await shot("2d-late");
  await page.click("#tp-send"); await until("form is with the music again", async () => (await val("#tp-title")) === "Old Tag" && await page.evaluate(() => !tpLate() && !TP.rating && !fpA.paused && FP.tracks[LS.active.i].title === "Old Tag"));
  // FIX LAST: the rating comes back, goes out as a correction, and the playing track returns
  const now = "Old Tag"; await until("next one plays", async () => (await val("#tp-title")) === now); await tab("queue"); await shot("2h-sent"); await page.click("#queue .it:has-text('Second <b>') button:text-is('FIX')"); await until("last rating is back", async () => (await val("#tp-title")) === "Second <b>Tune</b>");
  assert.equal(await page.evaluate(() => TP.rating), 5); await page.click("#tp-stars button:nth-child(3)"); await shot("2b-fix"); await page.click("#tp-send");
  await until("back to the playing track", async () => (await val("#tp-title")) === now); assert.equal(await page.evaluate(() => TP.rating || TP.fix), "");
  await page.reload(); await sleep(500); await tab("tap"); await page.setInputFiles("#fp-file", files);      // opened again after a refresh: what is rated stays rated
  await until("still counted", async () => /^2 LEFT TO RATE · 2 DONE/.test(await txt("#fp-now")));
  await tab("queue"); await until("two wait", async () => /4 on this phone, not sent yet: no internet/.test(await txt("#q-sum"))); await shot("3-waiting-offline");

  // online again, PC still closed
  await ctx.setOffline(false); await until("in the inbox", async () => { await page.evaluate(() => { S.pcT = 0; return sendAll(); }); return /4 safe in the inbox/.test(await txt("#q-sum")); }); await shot("4-inbox");
  await page.click("#clear-sent"); assert.equal(await page.evaluate(async () => (await allItems()).length), 4, "nothing unconfirmed may be cleared");
  startPC(); const api = p => fetch(`http://127.0.0.1:${PC}${p}`).then(r => r.json());
  await until("PC got both", async () => (await api("/api/link")).arrived.length === 4);
  await until("phone hears it", async () => { await page.evaluate(() => { S.pcT = 0; return loadPc(true); }); return /4 arrived on the PC/.test(await txt("#q-sum")); }); await shot("5-arrived");
  assert.deepEqual((await api("/api/inbox")).map(i => [i.tap.title, i.tap.artist, i.tap.rating]), [["Überfluß 東京", "Sample Artist", 4], ["Second <b>Tune</b>", "Another & Friend", 3]]);
  assert.ok(uploads.every(u => /\/contents\/inbox\/tap_.*\.json \d{2,3}$/.test(u)), "only small rating files may leave the phone: " + uploads);

  // a folder that is remembered: after a restart one tap goes on, a file that was taken out meanwhile is passed over
  await page.addInitScript(() => { window.showDirectoryPicker = async () => { const d = await (await navigator.storage.getDirectory()).getDirectoryHandle("2 rate", { create: true });
    for (const n of ["a - gone.mp3", "Folder Guy - Folder Tune.mp3", "Next Guy - Next Tune.mp3"]){ const w = await (await d.getFileHandle(n, { create: true })).createWritable(); await w.write(await (await fetch("/tests-sound")).blob()); await w.close(); } return d; }; });
  await page.reload(); await sleep(500); await tab("tap"); await page.evaluate(() => { LIB.pool = ["z.mp3", "a - gone.mp3"]; }); await page.click("#fp-go");
  await until("folder plays", async () => (await val("#tp-title")) === "gone"); await page.reload(); await sleep(500); await tab("tap"); await shot("5b-folder"); assert.match(await txt("#fp-go"), /UPDATE \+ PLAY “2 rate”/);
  await page.evaluate(async () => { const d = await (await navigator.storage.getDirectory()).getDirectoryHandle("2 rate"); await d.removeEntry("a - gone.mp3"); FileSystemHandle.prototype.requestPermission = async () => "granted"; });
  await page.click("#fp-go"); await until("goes on", async () => (await val("#tp-title")) === "Folder Tune");
  await page.evaluate(async () => { const d = await (await navigator.storage.getDirectory()).getDirectoryHandle("2 rate"); FP.tracks[1].file = null; FP.tracks[1].ready = null; await d.removeEntry("Next Guy - Next Tune.mp3"); });
  await page.click("#fp-next"); await until("passes over a missing file", async () => /no longer there|End of the list/.test(await txt("#toast"))); await page.evaluate(() => lsStop());

  // shuffle: every track without a rating once before any repeats, never a rated one, back goes to what was heard before
  await tab("tap"); await page.setInputFiles("#fp-file", files); await until("open again", () => page.evaluate(() => fpOn() && FP.tracks.length === 4));
  const mix = await page.evaluate(async () => {
    FP.tracks = Array.from({ length: 30 }, (_, i) => ({ ...FP.tracks[0], key: "k" + i, title: "T" + i, name: i + ".mp3", ready: Promise.resolve() })); FP.done = ["k3", "k7"]; FP.past = []; FP.heard.clear();
    document.querySelector("#fp-mix").click(); await fpPlay(0); const seen = [0];
    for (let n = 0; n < 27; n++){ lsStep(1); await new Promise(r => setTimeout(r)); seen.push(LS.active.i); }
    const before = seen[seen.length - 2]; fpA.currentTime = 0; fpPrev(); await new Promise(r => setTimeout(r)); const back = LS.active.i === before;
    document.querySelector("#fp-mix").click(); FP.past = []; await fpPlay(29); lsStep(1); await new Promise(r => setTimeout(r)); const wrap = LS.active.i;
    FP.done = FP.tracks.map(t => t.key).filter(k => k !== "k0"); lsStep(1); const end = !fpOn(); FP.done = []; return { n: new Set(seen).size, rated: seen.includes(3) || seen.includes(7), sorted: seen.every((x, i) => !i || x > seen[i - 1]), back, wrap, end }; });
  assert.deepEqual(mix, { n: 28, rated: false, sorted: false, back: true, wrap: 0, end: true });

  // half-rated tracks: not before 10 others have played, then about one in ten; never lost
  const soft = await page.evaluate(() => { const keep = [FP.tracks, FP.done, FP.shuffle]; FP.tracks = Array.from({ length: 200 }, (_, i) => ({ key: "h" + i, title: "H" + i })); FP.done = []; FP.shuffle = true;
    const share = n => { DRAFTS.h5 = { n }; let hit = 0; for (let k = 0; k < 4000; k++){ FP.heard = new Set([5]); FP.next = -1; if (fpNext(0) === 5) hit++; } return hit / 4000; };
    const out = [share(9), share(10)]; FP.done = FP.tracks.map(t => t.key).filter(k => k !== "h5" && k !== "h0"); DRAFTS.h5.n = 0; FP.next = -1; out.push(fpNext(0)); delete DRAFTS.h5; [FP.tracks, FP.done, FP.shuffle] = keep; FP.heard.clear(); FP.next = -1; return out; });
  assert.ok(soft[0] === 0 && soft[1] > .07 && soft[1] < .13 && soft[2] === 5, "soft push: " + soft);

  // LIST picks what is shown, with the stars, and the player plays just that
  await page.evaluate(() => { window._k = [FP.tracks, FP.done, FP.shuffle]; FP.shuffle = false; FP.tracks = [["Five", 5], ["Four", 4], ["Three", 3], ["Only tags", 0], ["Open", 0]].map(([title, r]) => { if (r) RATED[lnorm(title) + "|" + lnorm("Rater")] = r; return { ..._k[0][0], key: "s" + title, title, artist: "Rater", ready: Promise.resolve() }; });
    FP.done = ["sFive", "sFour", "sThree", "sOnly tags"]; fpPlay(4); }); await until("open one plays", async () => (await val("#tp-title")) === "Open"); await tab("list");
  const listed = () => page.evaluate(() => [...document.querySelectorAll("#ls-tracks .it .m")].map(e => e.textContent.split(" · ")[0])), pick = t => page.click(`#ls-tracks .shows button:text-is("${t}")`);
  assert.deepEqual(await listed(), ["Open"]); await pick("ALL"); assert.equal((await listed()).length, 5); assert.match(await txt("#ls-tracks"), /Five.*5★.*Four.*4★/s); await shot("2f-list");
  assert.ok(await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollWidth <= m.clientWidth; }), "filter buttons must fit");
  await pick("RATED"); assert.deepEqual(await listed(), ["Five", "Four", "Three", "Only tags"]); await pick("3★+"); assert.deepEqual(await listed(), ["Five", "Four", "Three"]); await pick("5★"); assert.deepEqual(await listed(), ["Five"]); await pick("4★+"); assert.deepEqual(await listed(), ["Five", "Four"]);
  await page.click('#ls-tracks button:text-is("▶ PLAY THIS LIST")'); await until("plays a rated one", async () => (await val("#tp-title")) === "Five"); assert.match(await txt("#fp-now"), /PLAYING 4★\+/); assert.match(await txt("#tp-line"), /had 5★/); await shot("2g-rated");
  assert.ok(await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollHeight <= m.clientHeight; }), "still one screen");
  for (const t of ["Four", "Five"]){ await page.click("#fp-next"); await until(t, async () => (await val("#tp-title")) === t); }
  await page.evaluate(() => { fpA.currentTime = 9; }); await tab("list"); await page.click('#ls-tracks button:text-is("▶ KEEP PLAYING")'); assert.ok(await page.evaluate(() => fpA.currentTime >= 9), "the playing track must not restart");
  await page.evaluate(() => { fpShow("open"); FP.done = FP.done.filter(k => k !== "sThree"); fpPlay(4); }); await until("open one again", async () => (await val("#tp-title")) === "Open"); await page.click("#tp-stars button:nth-child(2)"); await page.click("#tp-send"); await until("sent", grey);
  await page.evaluate(() => { fpA.currentTime = 9; }); await tab("list"); await page.click('#ls-tracks button:text-is("▶ KEEP PLAYING")'); await sleep(300);
  assert.ok(await page.evaluate(() => FP.tracks[LS.active.i].title === "Open" && fpA.currentTime >= 9 && !fpA.paused) && await grey(), "a track that was just rated must not be cut off either");
  // more tags after SEND: LIST and back keeps them, skipping and coming back too, and SEND still corrects the first try
  const more = () => page.evaluate(() => [FP.tracks[LS.active.i].title, TP.rating, Object.keys(TP.vibe).length, !!TP.sent && !tpSame()]);
  await page.click("#tp-vibe .chip"); await tab("list"); await page.click('#ls-tracks button:text-is("▶ KEEP PLAYING")'); assert.deepEqual(await more(), ["Open", 2, 1, true]);
  await page.evaluate(() => fpPlay(2)); await until("another", async () => (await val("#tp-title")) === "Three"); await page.evaluate(() => fpPlay(4)); await until("back", async () => (await val("#tp-title")) === "Open"); assert.deepEqual(await more(), ["Open", 2, 1, true]); await page.click("#tp-clear"); assert.deepEqual(await page.evaluate(() => Object.keys(DRAFTS).filter(k => k[0] === "s")), [], "✕ throws the open changes away"); assert.deepEqual(await page.evaluate(() => Object.values(DRAFTS).map(d => [d.title, d.misc])), [["Überfluß 東京", "late idea"]], "only the correction skipped further up still waits");
  await page.evaluate(() => { fpShow("open"); lsStop(); [FP.tracks, FP.done, FP.shuffle] = _k; FP.past = []; });

  // a browser without folder access (Brave): the older folder picker, only the files right in the folder
  const SYNC = path.join(TMP, "phone folder"); fs.mkdirSync(path.join(SYNC, ".stversions"), { recursive: true }); fs.copyFileSync(files[0], path.join(SYNC, "one.mp3")); fs.copyFileSync(files[3], path.join(SYNC, "two.mp3")); fs.copyFileSync(files[3], path.join(SYNC, ".stversions/old.mp3"));
  await page.addInitScript(() => { delete window.showDirectoryPicker; delete Window.prototype.showDirectoryPicker; }); await page.reload(); await sleep(500); await tab("tap");
  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.click("#fp-go")]); await chooser.setFiles(SYNC);
  await until("folder of Brave plays", async () => (await page.evaluate(() => FP.tracks.length)) === 2 && /phone folder: 2 tracks/.test(await txt("#fp-hint"))); assert.match(await txt("#fp-dir"), /UPDATE \+ PLAY “phone folder”/); await page.evaluate(() => lsStop());

  // a whole set of your own from the folder: what plays now, rated or not, tap and rate; goes on where it was
  fs.mkdirSync(path.join(SYNC, "my sets")); fs.copyFileSync(files[0], path.join(SYNC, "my sets/Night One.mp3"));
  const openSets = async () => { await page.evaluate(() => { PL.sets = [{ name: "Night One", tracks: [{ t: 0, artist: "Known", title: "Rated Tune" }, { t: 10, artist: "New Guy", title: "Open Tune" }, { t: 20, artist: "New Guy", title: "Last Tune" }] }];
      libUse({ genres: [], combos: [], gs: [], tracks: [["Rated Tune", "Known", "c", 4, -1], ["Open Tune", "New Guy", "c", 0, -1]] }); });
    await mu("tracks"); const [c] = await Promise.all([page.waitForEvent("filechooser"), page.click("#fp-dir")]); await c.setFiles(SYNC); await until("folder open", () => page.evaluate(() => SETS.files.length === 1 && fpOn())); await mu("sets"); };
  await openSets(); await shot("5c-sets"); await mu("tracks"); assert.equal(await page.locator("#ls-tracks .it").count(), 2); await shot("5c-tracks");
  await page.click("#ls-tracks .it:nth-of-type(2)"); await until("tapped track plays", () => page.evaluate(() => fpOn() && LS.active.i === 1 && !fpA.paused)); assert.ok(await page.isVisible("#tp-send")); await shot("5c-player");
  const fit = await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollHeight - m.clientHeight; }); assert.ok(fit <= 0, "player must fit, too tall by " + fit);
  await page.evaluate(() => { fpA.currentTime = 9; }); await tab("list"); await page.click("#ls-tracks .cur"); assert.ok(await page.evaluate(() => fpA.currentTime >= 9 && S.view === "tap"), "a tap on the playing track goes back to it");
  await mu("names"); assert.equal(await page.locator("#ls-pick optgroup").count(), 1); assert.ok(!/ON THIS PHONE/.test(await txt("#ls-pick"))); assert.equal(await page.evaluate(() => FP.tracks.length), 2); await mu("sets"); assert.match(await txt("#ls-own"), /Night One.*2 of 3 without a rating/); await page.click("#ls-own .it");
  await until("set plays", async () => /TRACK 1\/3 · RATED 4★/.test(await txt("#pl-now")) && await page.evaluate(() => !document.querySelector("#pl-audio").paused && fpA.paused));
  await page.click("#pl-next"); await until("second", async () => /TRACK 2\/3 · NOT RATED/.test(await txt("#pl-now")) && (await val("#tp-title")) === "Open Tune"); await shot("5c-set"); await small("set");
  await page.click("#pl-now"); await page.click("#tp-stars button:nth-child(3)"); await page.click("#tp-send"); await until("now rated", async () => /TRACK 2\/3 · RATED 3★/.test(await txt("#pl-now")));
  assert.ok(await grey() && await page.evaluate(() => TP.rating === 3 && !document.querySelector("#pl-audio").paused)); await shot("5c-set-sent");
  await page.click("#pl-next"); await until("next of the set is empty", async () => (await val("#tp-title")) === "Last Tune" && !await grey() && await page.evaluate(() => TP.rating === null)); await page.click("#pl-prev"); await until("back one", async () => (await val("#tp-title")) === "Open Tune");
  await page.click("#pl-list"); assert.match(await txt("#pl-tl"), /Open Tune3★.*Last Tune–/s); await shot("5d-set-list"); await page.click("#pl-list");
  // your track is over and the next is not yours (b2b): it says so, and the old name does not sit in the form
  await page.evaluate(() => { const A = document.querySelector("#pl-audio"); A.pause(); tpClear(); PL.set.tracks[1].to = 14; A.currentTime = 11; plTick(true); }); await until("on my track", async () => (await val("#tp-title")) === "Open Tune");
  await page.evaluate(() => { document.querySelector("#pl-audio").currentTime = 16; }); await until("unknown stretch", async () => /TRACK 2\/3 OVER.*UNKNOWN 1 /.test(await txt("#pl-now")) && (await val("#tp-title")) === ""); await shot("5e-set-gap"); assert.equal(await page.evaluate(() => nowPlaying()), null);
  await page.click("#pl-now"); assert.match(await val("#tp-title"), /^Unknown 1 at 0:00:16$/); assert.equal(await val("#tp-artist"), "Night One", "a marker: which set, which minute");
  await page.evaluate(() => { delete PL.set.tracks[1].to; tpClear(); const A = document.querySelector("#pl-audio"); A.currentTime = 11; plTick(true); A.play(); });
  const at = await page.evaluate(() => document.querySelector("#pl-audio").currentTime); await page.click("#pl-x"); assert.ok(await page.isVisible("#fp-go") && !await page.isVisible("#pl-now")); await mu("tracks"); await page.click("#ls-tracks .btn"); await until("back to the tracks", () => page.evaluate(() => fpOn() && !fpA.paused && !SETS.on));
  await page.reload(); await sleep(500); assert.equal(await val("#tp-title"), "", "an old set must not fill the form at the start"); await openSets(); assert.match(await txt("#ls-own"), /1 of 3 without a rating/); await page.click("#ls-own .it"); await until("goes on", () => page.evaluate(t => Math.abs(document.querySelector("#pl-audio").currentTime - t) < 6 && document.querySelector("#pl-audio").currentTime > 8, at)); await page.click("#pl-x");
  await tab("list"); assert.ok(await page.evaluate(() => document.querySelector("#tabs .on").textContent === "RATE")); await page.click("#mu-back"); await seen("#tp-send"); await tab("list"); await tab("tap");
  // one set file picked by hand is played the same way
  await mu("sets"); await page.setInputFiles("#pl-file", path.join(SYNC, "my sets/Night One.mp3")); await until("set by hand", () => page.evaluate(() => SETS.on === "Night One.mp3" && S.view === "tap" && !document.querySelector("#pl-audio").paused)); await page.click("#pl-x");
  // a name without sound: the form opens with it, SEND goes to the next one
  await mu("names"); await page.selectOption("#ls-pick", { index: 1 }); await page.click("#ls-items .it:nth-child(2)"); assert.equal(await val("#tp-title"), "Open Tune"); await seen("#tp-from"); await page.click("#tp-stars button:nth-child(4)"); await page.click("#tp-send"); await until("next name", async () => (await val("#tp-title")) === "Last Tune"); await page.evaluate(() => { lsStop(); tpClear(); });

  // the red button records on every tab, the music gets quiet, the note knows its track; a short press saves nothing
  await mu("tracks"); await page.click("#ls-tracks .btn"); await until("plays", () => page.evaluate(() => fpOn() && !fpA.paused)); const track = await val("#tp-title");
  const press = async ms => { const b = await page.locator("#hold").boundingBox(); await page.mouse.move(b.x + 30, b.y + 30); await page.mouse.down(); await sleep(ms); }, notes = () => page.evaluate(async () => (await allItems()).filter(i => i.kind === "note").map(i => i.playingTitle));
  await press(150); await page.mouse.up(); await sleep(400); assert.deepEqual(await notes(), []); assert.ok(await page.evaluate(() => fpA.volume === 1 && !S.stream));
  await press(1800); assert.equal(await page.evaluate(() => S.view), "tap"); assert.match(await txt("#hold-t"), /RECORDING \d/); assert.ok(await page.evaluate(() => fpA.volume < .2 && !fpA.paused)); await shot("5e-talk"); await page.mouse.up();
  await until("note saved", async () => (await notes()).length === 1); assert.deepEqual(await notes(), [track]); assert.ok(await page.evaluate(() => fpA.volume === 1 && !S.stream) && !await page.isVisible("#recbar"));
  await tab("setup"); await press(1500); await page.mouse.up(); await until("also from SETUP", async () => (await notes()).length === 2); assert.equal(await page.evaluate(() => S.view), "setup");

  // CRATE: score, quests and facts, worked out from the list the phone has
  await page.evaluate(() => { const T = []; const add = (n, g, a, s, l) => { for (let i = 0; i < n; i++) T.push([g + a + " song " + i, a, "c", s, g, l]); };
    add(30, 0, "Good Artist", 5, "A-H / W / B"); add(10, 0, "Good Artist", 0); add(25, 1, "Fine Duo & Co", 3, "L / D"); add(75, 1, "Quiet One", 0); add(1, 0, "Lucky <b>Shot</b>", 5, "P / W / O"); add(5, 0, "Wanted", 0); T.slice(-5).forEach(t => t[2] = "w");
    for (const v of ["", " (Dub)", " (Live)"]) T.push(["Same Song" + v, "Twin", "c", 4, 0, "M / W / B"]); libUse({ gs: ["Dub/warm", "Electro"], tracks: T, labels: [["Sample Label", 12, 6, 24]] }); });
  const F = await page.evaluate(() => { const f = crateFacts(); return { n: f.n, rated: f.rated, stars: f.stars, ready: f.ready, blind: f.blind.name, dig: f.dig.name, best: f.best[0].name, most: f.most[0].name, twin: f.twin.n, role: f.role.B, e: f.energy.A }; });
  assert.deepEqual(F, { n: 144, rated: 59, stars: [0, 0, 25, 3, 31], ready: 34, blind: "Electro", dig: "Dub", best: "Good Artist", most: "Quiet One", twin: 3, role: 33, e: 30 });
  await tab("crate"); await until("facts", async () => /41% RATED · 59 OF 144/.test(await txt("#v-crate"))); const crate = await txt("#v-crate");
  for (const w of [/LV \d+ · \d+ XP TO NEXT/, /TODAY'S QUESTS/, /Rate 10 tracks today/, /Blind spot: Electro/, /Best dig: Dub/, /Good Artist4075%5\.0★/, /Sample Label1250%4\.0★/]) assert.match(crate, w);
  assert.equal(await page.locator("#v-crate b b").count(), 0); assert.ok(await page.evaluate(() => { const m = document.querySelector("main"); return m.scrollWidth <= m.clientWidth; }), "CRATE is wider than the phone");
  if (SHOTS){ await page.setViewportSize({ width: 360, height: 2300 }); await shot("5f-crate"); await page.setViewportSize({ width: 360, height: 740 }); }
  assert.deepEqual(await page.evaluate(() => { const keep = [DAYS, S.pc]; const day = n => { const d = new Date(); d.setDate(d.getDate() - n); return dayKey(d); }; S.pc = null; DAYS = { [day(1)]: { n: 20 }, [day(2)]: { n: 4 }, [day(4)]: { n: 9 } }; const a = score(); DAYS = { [day(1)]: { n: 24 } }; xpAdd(false, "x", "y"); const b = score(); S.pc = { xp: { xp: 900, level: 37, title: "HIGHER ONE", into: 0, need: 25, streak: 9, today: 3 } }; const c = score(); [DAYS, S.pc] = keep; save("cb-days", DAYS);
    return [a.xp, a.level, a.title, a.into, a.streak, a.today, b.level, b.title, b.streak, c.title, c.streak, c.pc]; }), [33, 2, "DIGGER", 8, 2, 0, 2, "DIGGER", 2, "HIGHER ONE", 9, true]);
  await page.evaluate(() => lsStop()); await tab("tap");

  // a wrong key is said in words, and stays on screen
  await page.evaluate(async () => { window._gh = gh; gh = async () => new Response("", { status: 401 }); S.inboxOk = false; await putItem({ id: "20300101120000zzzz", kind: "tap", recordedAt: "2030-01-01T12:00:00Z", status: "new", tap: { title: "X" } }); await sendAll(); });
  await until("wrong key is named", async () => { await page.evaluate(() => sendAll()); return /key is wrong or expired/.test(await txt("#q-sum")); }); await shot("6-wrong-key");
  assert.deepEqual(outside, [], "the page may only talk to GitHub"); assert.deepEqual(errors, []);

  // the PC window
  const pc = await br.newPage({ viewport: { width: 1180, height: 920 }, deviceScaleFactor: 2 }); pc.on("pageerror", e => errors.push("PC: " + e.message));
  await pc.goto(`http://127.0.0.1:${PC}/`); await until("the unsure one waits", async () => /1 card needs a look/.test(await pc.textContent("#quests")));
  // the rating that fits exactly one track went into the import file without a click
  await until("import file made", async () => /1 change in the file/.test(await pc.textContent("#sync"))); const RB = path.join(CB, "OUT/crateboy_import.xml");
  assert.match(fs.readFileSync(RB, "utf8"), /Name="Second &lt;b&gt;Tune&lt;\/b&gt;"[^>]*Rating="153"/);
  assert.equal(await pc.$$eval("#tabs .tab", t => t.length), 6); await shot("7a-pc-sync", pc); await pc.click("#rdy summary");
  // CHANGE: opens it in RATE, out of the file; four stars, keep, and the file is made again
  await pc.click("#rdy-l button"); await until("in RATE", async () => pc.evaluate(() => view === "rate" && card() && card().title === "Second <b>Tune</b>" && card().status === "new")); assert.ok(!fs.existsSync(RB));
  await pc.keyboard.press("4"); await pc.keyboard.press("Enter"); await sleep(700); await pc.click('.tab[data-v="home"]');
  await until("changed file", async () => fs.existsSync(RB) && /Rating="204"/.test(fs.readFileSync(RB, "utf8")));
  // Rekordbox read directly: switched on with one click, a newer track is known at once, and the import is noticed without an export
  const rekordbox = (stars, comment) => execFileSync("python3", [path.join(__dirname, "fake_rekordbox.py"), path.join(TMP, "rb/master.db"), JSON.stringify([
    ["70", "Tune 0", "Nobody", "", 0, files[0]], ["71", "Second <b>Tune</b>", "Another & Friend", comment, stars, files[1]], ["72", "Tune 2", "Nobody", "", 0, files[2]], ["73", "Tune 3", "Nobody", "", 0, files[3]], ["74", "Only in Rekordbox", "Nobody", "", 2, "/m/new.mp3"]]), JSON.stringify([["1", "2 rate", [["rating", 1, "0"]]], ["2", "2rate tunes", [["rating", 1, "0"], ["name", 10, "Tune"]]], ["3", "Everything", [["rating", 4, "9"]]]])]);
  fs.mkdirSync(path.join(TMP, "rb")); rekordbox(0, ""); pc.on("dialog", d => d.accept()); await pc.click('#sync button:text-is("READ DIRECTLY")');
  await until("read directly", async () => /read directly: 5 tracks/.test(await pc.textContent("#sync"))); await shot("7b-pc-direct", pc);
  assert.match(await pc.textContent("#sync"), /1 change in the file/);
  rekordbox(4, ""); await pc.click('#back button:text-is("DONE IN REKORDBOX ▶")'); await until("import noticed", async () => /ALL BACK · 1 TRACKS IN REKORDBOX/.test(await pc.textContent("#back"))); await shot("7c-pc-done", pc);
  // the "2 rate" folder: sizes per smart playlist, and it follows
  await until("playlists", async () => /2 rate/.test(await pc.textContent("#pool"))); const POOL = path.join(CB, "OUT/2 rate");
  await pc.click('#pool label:has-text("2 rate") input'); await until("together", async () => /TOGETHER: 3 tracks/.test(await pc.textContent("#pool")));
  await pc.click('#pool label:has-text("2rate tunes") input'); await sleep(300); assert.match(await pc.textContent("#pool"), /TOGETHER: 3 tracks/); assert.ok(!fs.existsSync(POOL), "nothing is copied before you say so");
  await pc.click('#pool button:text-is("KEEP THIS FOLDER UP TO DATE")'); await until("folder filled", async () => fs.existsSync(POOL) && fs.readdirSync(POOL).length === 3 && /3 tracks in the folder/.test(await pc.textContent("#pool")));
  await pc.selectOption("#pool-gb", { label: "500 tracks" }); await until("limit saved", async () => (await api("/api/pool")).max === 500 && await pc.inputValue("#pool-gb") === "0,500");
  await pc.locator("#pool").scrollIntoViewIfNeeded(); await shot("7d-pc-pool", pc);
  await pc.click('#sync button:text-is("OFF")'); await until("off again", async () => /your collection from/.test(await pc.textContent("#sync"))); fs.utimesSync(path.join(CB, "IN/collection.xml"), new Date(), new Date());
  // a tidied comment joins the next file
  await pc.evaluate(() => api("/api/fixes", { add: [{ trackid: "0", comment: "A" }] })); await until("fix joined", async () => /Comments="A"/.test(fs.readFileSync(RB, "utf8")));
  await pc.click('summary:text-is("OR ONE FOLDER, ONCE")'); await pc.click("#torate button:nth-of-type(1)"); await until("folder", async () => /3 tracks ready/.test(await pc.textContent("#torate"))); await shot("7-pc-home", pc);
  assert.equal(fs.readdirSync(path.join(CB, "OUT", fs.readdirSync(path.join(CB, "OUT")).find(d => d.startsWith("to rate")))).length, 3);
  await pc.click('.tab[data-v="gear"]'); await until("arrivals", async () => /Sample Artist/.test(await pc.textContent("#lk-list"))); await shot("8-pc-link", pc);
  await pc.setViewportSize({ width: 700, height: 700 }); await shot("9-pc-narrow", pc);
  // NEW MUSIC warns about music that is already there, in the list and again before filing
  await pc.setViewportSize({ width: 1180, height: 920 }); await pc.click('.tab[data-v="albums"]');
  await until("double found", async () => /1 may be doubles/.test(await pc.textContent("#i-dup")));
  const rows = await pc.$$eval("#i-list .ia", r => r.map(x => [/Second source/.test(x.innerHTML) || /Überfluß/.test(x.textContent) || !!x.querySelector(".dup"), (x.querySelector(".dup") || {}).textContent || ""]));
  assert.equal(rows.filter(r => /DOUBLE\? 1 of 1 track already in the library: Dub \/ Filed release/.test(r[1])).length, 1); assert.equal(rows.filter(r => !r[1]).length, 1);
  await pc.evaluate(() => { const i = IT._shown.findIndex(a => a.dup); $("i-g" + i).value = "Dub"; $("i-f" + i).value = "Dub"; $("i-c" + i).checked = true; });
  await shot("11-pc-doubles", pc); await pc.evaluate(() => iPreview()); await until("warned before GO", async () => /DOUBLE\?/.test(await pc.textContent("#i-prev")));
  assert.deepEqual(errors, []);
  // a damaged file: the window opens, says so, and the file stays as it is
  const box = path.join(CB, "OUT/.crateboy/inbox.json"); fs.writeFileSync(box, "[{"); await pc.setViewportSize({ width: 1180, height: 920 });
  await pc.reload(); await until("warning", async () => /inbox\.json is damaged/.test(await pc.textContent("#trouble"))); await shot("10-pc-damaged", pc);
  assert.match(await pc.textContent("#trouble"), /Last good copy: crateboy-/); assert.equal(fs.readFileSync(box, "utf8"), "[{");
  assert.deepEqual(errors, []);
  console.log("all good");
})().catch(e => { console.error("FAILED", e); process.exitCode = 1; }).finally(() => { for (const p of procs) p.kill(); fs.rmSync(TMP, { recursive: true, force: true }); process.exit(); });
