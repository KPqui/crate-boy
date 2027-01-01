"""
Set mastering, the same chain the owner uses on the set channel in Ableton, plus tidy start/end.
The recording on the card is only read; the result is a new file.

Chain (Ableton -> here, ffmpeg filters through PyAV):
  Utility Bass Mono 120 Hz      -> lows below 120 Hz summed to mono (Linkwitz-Riley split, phase-flat)
  Glue Compressor x2            -> acompressor x2: threshold -12 dB, ratio 4, attack 1 ms, release 600 ms,
                                   makeup +3 dB, dry/wet 50 % each (parallel "glue")
  EQ Eight                      -> high-pass 20 Hz (24 dB/oct), low-pass 22 kHz (only when the rate allows)
  Limiter                       -> alimiter, release 100 ms, lookahead 3 ms, ceiling -1.0 dB
                                   (Ableton had -0.3; MP3 needs a little room or it clips after encoding)
Added: a gain stage at the start so every recording hits the glue at the same level, whatever the
H6 input gain was that night. OTT at 6 % is left out (too small to matter and no faithful match).

Start/end: cut the quiet bit before the music starts and after it ends, with soft fades (the owner likes soft
starts and landings). Start and end can also be set by hand in FUSE.
"""
import math
from fractions import Fraction

import numpy as np

from devices import open_audio

TARGET_DB = -18.0      # loudness of the music part going into the chain (gated RMS, dBFS)
BLOCK = 0.1            # seconds per level block in the analysis


def _db(p):
    return 10 * math.log10(max(p, 1e-12))


def envelope(power, secs, bins=600):
    """Level picture for the UI: per bin the average and the loudest 0.1 s, in dB (-60..0)."""
    p = np.asarray(power, dtype=np.float64)
    if not len(p):
        return {"secs": secs, "avg": [], "top": []}
    edges = np.linspace(0, len(p), min(bins, len(p)) + 1).astype(int)
    avg, top = [], []
    for a, b in zip(edges, edges[1:]):
        seg = p[a:max(b, a + 1)]
        avg.append(round(max(-60.0, _db(float(seg.mean()))), 1))
        top.append(round(max(-60.0, _db(float(seg.max()))), 1))
    return {"secs": round(secs, 1), "avg": avg, "top": top}


def analyze(path, progress=None):
    """One quick pass over the recording: level every 0.1 s -> loudness, peak, where the music is."""
    import av
    levels, peak, rate = [], 0.0, None
    buf = np.zeros(0, dtype=np.float32)
    with open_audio(path) as c:
        s = c.streams.audio[0]
        rate = s.rate
        n_blk = int(rate * BLOCK)
        total = float(s.duration * s.time_base) if s.duration else None
        rs = av.AudioResampler(format="flt", layout="stereo", rate=rate)
        done = 0
        for fr in c.decode(s):
            for f in rs.resample(fr):
                a = f.to_ndarray().reshape(-1, 2)
                peak = max(peak, float(np.abs(a).max()) if a.size else 0.0)
                m = a.mean(axis=1)
                buf = np.concatenate([buf, (m * m).astype(np.float32)])
                k = len(buf) // n_blk
                if k:
                    levels.extend(buf[:k * n_blk].reshape(k, n_blk).mean(axis=1).tolist())
                    buf = buf[k * n_blk:]
                done += f.samples
            if progress and total:
                progress(min(1.0, done / rate / total))
    lv = np.array(levels, dtype=np.float64)
    secs = len(lv) * BLOCK
    if not len(lv):
        return {"secs": 0, "rate": rate}
    db = 10 * np.log10(np.maximum(lv, 1e-12))
    g = lv[db > -60]
    if len(g):
        rel = _db(float(g.mean())) - 10
        g = g[10 * np.log10(g) > rel]
    loud = _db(float(g.mean())) if len(g) else -60.0
    # 3 s moving level, to find where the set starts and ends
    w = int(3 / BLOCK)
    mov = np.convolve(lv, np.ones(w) / w, mode="same")
    mdb = 10 * np.log10(np.maximum(mov, 1e-12))
    on = mdb >= loud - 15
    start = 0.0
    for i in np.flatnonzero(on):
        seg = on[i:i + int(30 / BLOCK)]
        if seg.mean() > 0.8:            # stays up: this is the set, not a bump or a test sound
            raw = np.flatnonzero(db[max(0, i - int(3 / BLOCK)):i + int(3 / BLOCK)] >= loud - 15)
            start = (max(0, i - int(3 / BLOCK)) + (raw[0] if len(raw) else int(3 / BLOCK))) * BLOCK
            break
    last = np.flatnonzero(on)
    end = (last[-1] * BLOCK) if len(last) else secs
    # let the last track ring out until it is really quiet (max 20 s)
    j = int(end / BLOCK)
    while j < len(mdb) - 1 and mdb[j] > loud - 40 and (j * BLOCK - end) < 20:
        j += 1
    end = min(secs, j * BLOCK)
    if start > 300:                     # a "start" this late is more likely a soft opening than noodling
        snd = np.flatnonzero(mdb >= loud - 35)
        start = snd[0] * BLOCK if len(snd) else 0.0
    cut_in = max(0.0, start - 1.0)
    lvl_at = lambda t: float(mdb[min(len(mdb) - 1, int(t / BLOCK))])
    # the owner likes soft starts and landings: gentle fades by default, longer when the cut lands in full sound
    fade_in = 4.0 if lvl_at(cut_in) > loud - 25 else 1.5
    abrupt = lvl_at(secs - 1.5) > loud - 15          # recording stopped while the music was still on
    cut_out = secs if abrupt else min(secs, end + 0.5)
    fade_out = 12.0 if abrupt else (8.0 if lvl_at(cut_out - 3) > loud - 30 else 3.0)
    return {"env": envelope(lv, secs), "secs": round(secs, 1), "rate": rate, "loud_db": round(loud, 1), "peak_db": round(_db(peak * peak), 1),
            "cut_in": round(cut_in, 1), "cut_out": round(cut_out, 1), "fade_in": fade_in, "fade_out": fade_out,
            "abrupt_end": bool(abrupt), "gain_db": round(max(-6.0, min(15.0, TARGET_DB - loud)), 1)}


def chain(rate, gain_db):
    """The filter chain as (name, args) steps; the bass-mono split is handled in build()."""
    steps = [("volume", f"volume={gain_db:.2f}dB")]
    comp = "threshold=0.2512:ratio=4:attack=1:release=600:makeup=1.4125:knee=2.8:mix=0.5"
    steps += [("acompressor", comp), ("acompressor", comp)]
    steps += [("highpass", "f=20:p=2"), ("highpass", "f=20:p=2")]
    if rate > 44100:
        steps += [("lowpass", "f=22000:p=2")]
    steps += [("alimiter", "limit=0.8913:attack=3:release=100:level=0:asc=1")]
    return steps


def render(src, dst, plan, progress=None, master=True, trim=True):
    """Write dst (MP3 320) from src with the chain and the start/end plan."""
    import av
    import av.filter
    t0 = plan.get("cut_in", 0.0) if trim else 0.0
    t1 = plan.get("cut_out") if trim else None
    with open_audio(src) as inp:
        ins = inp.streams.audio[0]
        rate = ins.rate if ins.rate in (32000, 44100, 48000) else 44100
        g = av.filter.Graph()
        a = g.add_abuffer(format="fltp", sample_rate=rate, layout="stereo", time_base=f"1/{rate}")
        node = a
        if master:
            # Utility "Bass Mono 120 Hz": lows summed to mono, highs untouched, crossover sums flat
            sp = g.add("asplit", "2")
            node.link_to(sp)
            lo = [g.add("pan", "stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1"),
                  g.add("lowpass", "f=120:p=2"), g.add("lowpass", "f=120:p=2")]
            hi = [g.add("highpass", "f=120:p=2"), g.add("highpass", "f=120:p=2")]
            sp.link_to(lo[0], 0, 0)
            sp.link_to(hi[0], 1, 0)
            for x, y in zip(lo, lo[1:]):
                x.link_to(y)
            for x, y in zip(hi, hi[1:]):
                x.link_to(y)
            mix = g.add("amix", "inputs=2:normalize=0")
            lo[-1].link_to(mix, 0, 0)
            hi[-1].link_to(mix, 0, 1)
            node = mix
            for name, args in chain(rate, plan.get("gain_db", 0.0)):
                f = g.add(name, args)
                node.link_to(f)
                node = f
        length = (t1 or plan.get("secs") or 0) - t0
        if trim and plan.get("fade_in"):
            f = g.add("afade", f"t=in:st=0:d={plan['fade_in']}")
            node.link_to(f)
            node = f
        if trim and plan.get("fade_out") and length > 0:
            f = g.add("afade", f"t=out:st={max(0.0, length - plan['fade_out']):.2f}:d={plan['fade_out']}")
            node.link_to(f)
            node = f
        fmt = g.add("aformat", f"sample_fmts=fltp:channel_layouts=stereo:sample_rates={rate}")
        node.link_to(fmt)
        sink = g.add("abuffersink")
        fmt.link_to(sink)
        g.configure()

        rs = av.AudioResampler(format="fltp", layout="stereo", rate=rate)
        with av.open(str(dst), "w", format="mp3") as out:
            st = out.add_stream("libmp3lame", rate=rate)
            st.bit_rate = 320000
            st.layout = "stereo"
            st.codec_context.options = {"b": "320k", "abr": "0"}

            def drain():
                while True:
                    try:
                        f = sink.pull()
                    except (av.BlockingIOError, av.EOFError):
                        return
                    arr = f.to_ndarray().astype(np.float32)
                    opow.append((f.samples, float((arr * arr).mean()) if arr.size else 0.0))
                    f.pts = None
                    for pkt in st.encode(f):
                        out.mux(pkt)

            opow = []    # (samples, power) of what comes out, for the AFTER picture
            pos = 0      # samples read from the recording
            outn = 0     # samples sent into the chain
            i0 = int(t0 * rate)
            i1 = int(t1 * rate) if t1 else None
            for fr in inp.decode(ins):
                for f in rs.resample(fr):
                    n = f.samples
                    lo_i, hi_i = max(i0 - pos, 0), n if i1 is None else min(n, i1 - pos)
                    pos += n
                    if hi_i <= lo_i:
                        continue
                    if lo_i > 0 or hi_i < n:
                        arr = f.to_ndarray()[:, lo_i:hi_i]
                        f = av.AudioFrame.from_ndarray(np.ascontiguousarray(arr), format="fltp", layout="stereo")
                        f.sample_rate = rate
                    f.pts = outn
                    f.time_base = Fraction(1, rate)
                    outn += f.samples
                    a.push(f)
                    drain()
                if progress and plan.get("secs"):
                    progress(min(1.0, pos / rate / plan["secs"]))
                if i1 is not None and pos >= i1:
                    break
            a.push(None)
            drain()
            try:
                for pkt in st.encode(None):
                    out.mux(pkt)
            except MemoryError:                         # PyAV 19 trips over the last second or so (inside the fade-out); everything else is written
                pass
    # AFTER picture on the same 0.1 s grid
    blk, acc, n_acc, out_lv = int(rate * BLOCK), 0.0, 0, []
    for n, pw in opow:
        acc += pw * n
        n_acc += n
        while n_acc >= blk:
            out_lv.append(acc / n_acc)
            acc, n_acc = 0.0, 0
    return {"length": round(outn / rate, 1), "env": envelope(out_lv, outn / rate)}
