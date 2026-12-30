/* The phone page on Safari 15.6 (old tablets). 1: no newer call without a fallback. 2: the page in Chromium with those calls taken away.
   Not the real Safari: how it sounds and records there only the device shows. Run: node tests/old_browser.cjs [folder for screenshots] */
const { chromium } = require("playwright"), { spawn, execFileSync } = require("child_process"), http = require("http"), fs = require("fs"), path = require("path"), os = require("os"), zlib = require("zlib"), assert = require("assert");
const ROOT = path.join(__dirname, ".."), TMP = fs.mkdtempSync(path.join(os.tmpdir(), "cb-old-")), SHOTS = process.argv[2], GH = 8941, WEB = 8942, sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (what, fn) => { for (let t = Date.now(); Date.now() - t < 15000; await sleep(100)) if (await fn()) return; throw new Error("never happened: " + what); };

/* newer than Safari 15.6. The line that asks for it first, and the line it guards, are allowed */
const NEW = ["AbortSignal\\.(timeout|any)", "DecompressionStream", "CompressionStream", "\\.(toSorted|toReversed|toSpliced|with|isWellFormed|union|intersection|difference|isSubsetOf)\\(", "(Object|Map)\\.groupBy", "Promise\\.(withResolvers|try)", "Array\\.fromAsync",
  "OffscreenCanvas", "requestIdleCallback", "showDirectoryPicker", "showOpenFilePicker", "storage\\.estimate", "structuredClone\\(.*transfer", "URL\\.(canParse|parse)\\(", "\\(\\?<[=!]", "/[a-z]*v[a-z]*\\.(test|exec)", "static\\s*\\{", "navigator\\.(vibrate|wakeLock|userActivation)", "scheduler\\.", "startViewTransition"];
const GUARDED = { "AbortSignal\\.(timeout|any)": /if \(AbortSignal\.timeout\) return AbortSignal\.timeout\(ms\);/, "DecompressionStream": /if \(!window\.DecompressionStream\)|new DecompressionStream\("gzip"\)|browsers without DecompressionStream/,
  "showDirectoryPicker": /!window\.showDirectoryPicker|if \(!d\) d = await showDirectoryPicker/, "navigator\\.(vibrate|wakeLock|userActivation)": /navigator\.vibrate && |"wakeLock" in navigator/ };
const CSS_NEW = /@container|@layer\s+\w+\s*\{\s*@scope|color-mix\(|text-wrap|\bsubgrid\b|@starting-style|:popover-open|anchor-name|^\s*&[.:# ]/m;
const scan = src => src.split("\n").flatMap((l, i) => NEW.filter(p => new RegExp(p).test(l) && !(GUARDED[p] && GUARDED[p].test(l))).filter(p => !/^\s*(\/\/|\/\*|\*)/.test(l) && !(/^function timeLimit/.test(l))).map(p => `${i + 1}: ${p}`));

(async () => {
  assert.deepEqual(scan("x.toSorted()\nfetch(u, { signal: AbortSignal.timeout(5) })\n/(?<=a)b/.test(s)").length, 3, "the check itself must find something");
  for (const f of ["app.js", "sw.js", "index.html"]) assert.deepEqual(scan(fs.readFileSync(path.join(ROOT, f), "utf8")), [], f + " uses calls that Safari 15.6 does not have");
  assert.ok(!CSS_NEW.test(fs.readFileSync(path.join(ROOT, "index.html"), "utf8")), "index.html uses styles that Safari 15.6 does not have");

  const files = ["One", "Two"].map(t => { const f = path.join(TMP, t + ".mp3"); execFileSync("ffmpeg", ["-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=30", "-b:a", "64k", "-metadata", "title=" + t, "-metadata", "artist=Nobody", f]); return f; });
  const py = spawn("python3", [path.join(__dirname, "fake_github.py"), String(GH)], { stdio: "ignore" }); process.on("exit", () => { py.kill(); fs.rmSync(TMP, { recursive: true, force: true }); });
  const types = { ".html": "text/html", ".js": "text/javascript", ".woff2": "font/woff2", ".png": "image/png" };
  http.createServer((q, r) => { const f = path.join(ROOT, q.url.split("?")[0].replace(/\/$/, "/index.html")); fs.readFile(f, (e, b) => { r.writeHead(e ? 404 : 200, { "Content-Type": types[path.extname(f)] || "text/plain" }); r.end(b); }); }).listen(WEB);
  await until("fake GitHub", () => fetch(`http://127.0.0.1:${GH}/repos/a/b`).then(r => r.ok, () => false));
  const E = { vibe: "WDIFUSCGQ@TY", elem: "$XV§", role: "OBRE", energy: "ALMHP" };
  await fetch(`http://127.0.0.1:${GH}/repos/a/b/contents/legend.json`, { method: "PUT", body: JSON.stringify({ content: Buffer.from(JSON.stringify({ order: E, legend: {}, short: Object.fromEntries([...Object.values(E).join("")].map(c => [c, "Sample"])) })).toString("base64") }) });
  const lib = { gs: ["Dub"], tracks: Array.from({ length: 5000 }, (_, i) => ["Tüne " + i * 7919 % 5003, "Artist 東 " + i % 97, "c", i % 6, 0]) }, gz = zlib.gzipSync(JSON.stringify(lib), { level: 9 });

  const br = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] });
  const ctx = await br.newContext({ viewport: { width: 1024, height: 768 }, hasTouch: true, userAgent: "Mozilla/5.0 (iPad; CPU OS 15_8 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/15.6 Mobile/15E148 Safari/604.1" });
  await ctx.route("https://api.github.com/**", async rt => { const q = rt.request(), h = { "access-control-allow-origin": "*" }; if (/pocket_lib/.test(q.url())) return rt.fulfill({ status: 200, headers: h, body: gz });
    const r = await fetch(q.url().replace("https://api.github.com", `http://127.0.0.1:${GH}`), { method: q.method(), headers: { accept: q.headers().accept || "" }, body: q.postData() || undefined }); await rt.fulfill({ status: r.status, headers: h, body: Buffer.from(await r.arrayBuffer()) }); });
  await ctx.addInitScript(() => { delete AbortSignal.timeout; delete AbortSignal.any; for (const k of ["DecompressionStream", "CompressionStream", "requestIdleCallback"]) delete window[k]; delete window.showDirectoryPicker; delete Window.prototype.showDirectoryPicker; delete Navigator.prototype.vibrate; delete Navigator.prototype.wakeLock;
    for (const k of ["toSorted", "toReversed", "toSpliced", "with"]) delete Array.prototype[k]; delete Object.groupBy;
    Object.defineProperty(HTMLMediaElement.prototype, "volume", { get: () => 1, set(){} });      // read only on an iPad
    localStorage.setItem("cb-cfg", JSON.stringify({ owner: "a", repo: "b", token: "t" })); });
  const page = await ctx.newPage(), errors = []; page.on("pageerror", e => errors.push(e.message)); const shot = n => SHOTS && page.screenshot({ path: path.join(SHOTS, n + ".png") });
  await page.goto(`http://localhost:${WEB}/`); await until("track list without DecompressionStream", () => page.evaluate(() => LIB.tracks.length === 5000));
  assert.deepEqual(await page.evaluate(() => [LIB.tracks[4999].title, LIB.tracks[4999].artist]), [lib.tracks[4999][0], lib.tracks[4999][1]]);
  // every kind of gzip block: stored, fixed and own tables, with a file name in the head, and damaged ones
  const texts = ["", "a", "ab".repeat(70000), JSON.stringify(lib), Array.from({ length: 90000 }, (_, i) => String.fromCharCode(32 + i * i * 31 % 95)).join("")];
  for (const t of texts) for (const o of [{ level: 0 }, { level: 9 }, { level: 9, strategy: zlib.constants.Z_FIXED }, { level: 1, strategy: zlib.constants.Z_HUFFMAN_ONLY }]){ const z = zlib.gzipSync(t, o);
    assert.ok(await page.evaluate(([b, t]) => new TextDecoder().decode(gunzipOld(Uint8Array.from(atob(b), c => c.charCodeAt(0)))) === t, [z.toString("base64"), t]), "gzip " + t.length + JSON.stringify(o)); }
  const named = zlib.gzipSync("named"); named[3] = 8; assert.equal(await page.evaluate(b => new TextDecoder().decode(gunzipOld(new Uint8Array(b))), [...named.subarray(0, 10), 120, 0, ...named.subarray(10)]), "named");
  assert.equal(await page.evaluate(b => { try { gunzipOld(new Uint8Array(b)); return "read"; } catch(e){ return "error"; } }, [...gz.subarray(0, 900)]), "error");

  // no folder there: the button opens files; rate, send, talk
  assert.equal(await page.textContent("#fp-go"), "📁 OPEN MUSIC FILES"); const [c] = await Promise.all([page.waitForEvent("filechooser"), page.click("#fp-go")]); assert.ok(c.isMultiple()); await c.setFiles(files);
  await until("plays", () => page.evaluate(() => fpOn() && !fpA.paused && document.querySelector("#tp-title").value === "One"));
  await page.click("#tp-stars button:nth-child(4)"); await page.click("#tp-send"); await until("sent", async () => /safe in the inbox|sent, no word/.test(await page.textContent("#q-sum")));
  const b = await page.locator("#hold").boundingBox(); await page.mouse.move(b.x + 30, b.y + 30); await page.mouse.down(); await sleep(1300); assert.ok(await page.evaluate(() => fpA.paused), "without a volume the music has to stop while you talk"); await page.mouse.up();
  await until("music goes on", () => page.evaluate(async () => !fpA.paused && (await allItems()).some(i => i.kind === "note")));
  for (const [w, h] of [[1024, 768], [768, 1024]]){ await page.setViewportSize({ width: w, height: h }); await sleep(200);
    for (const v of ["tap", "list", "crate", "queue", "setup"]){ await page.evaluate(v => show(v), v); await sleep(150); await shot(`old-${w}-${v}`); const o = await page.evaluate(() => { const m = document.querySelector("main"); return [m.scrollWidth - m.clientWidth, S.view === "tap" ? m.scrollHeight - m.clientHeight : 0]; }); assert.ok(o[0] <= 0 && o[1] <= 0, `${v} at ${w}x${h}: ${o}`); } }
  assert.deepEqual(errors, []); console.log("all good"); process.exit(0);
})().catch(e => { console.log("FAILED", e); process.exit(1); });
