"""Checks that a converted file plays clean: no dropouts, stutters, clicks, cut-outs or broken frames.

- check_track(src, mp3): for INTAKE. Decodes the original and the MP3 completely, lines them up and compares
  them every 50 ms. A cut-out (MP3 much quieter than the original there) or a click/garbage burst (the
  difference is nearly as loud as the music) is a fault. MP3's own coding noise sits far below that.
- check_set(mp3, expect_secs): for sets made from a recording (there is no 1:1 original after mastering).
  Decodes the whole MP3: length as planned, no decode errors, no digital silence gaps or sudden holes inside
  the music, peak below 0 dB.
- scan_holes(path): the same hole search on any file, e.g. the raw recording, to tell a glitch that was
  already recorded apart from one made by the conversion.
Each returns {"ok": bool, "problems": [text, ...], ...}. Times in problems are m:ss in that file.
"""
import numpy as np

from devices import open_audio

BLK = 0.05     # seconds per compared block


def _mmss(t):
    t = int(max(0, t))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def _decode_mono(path, rate=44100):
    """Whole file -> mono float32 at rate, plus decode errors met on the way."""
    import av
    errs, parts = [], []
    rs = av.AudioResampler(format="flt", layout="mono", rate=rate)
    with av.open(str(path)) as c:
        s = c.streams.audio[0]
        try:
            for pkt in c.demux(s):
                try:
                    for fr in pkt.decode():
                        for f in rs.resample(fr):
                            parts.append(f.to_ndarray().reshape(-1))
                except av.error.InvalidDataError as ex:
                    errs.append(str(ex))
            for f in rs.resample(None):
                parts.append(f.to_ndarray().reshape(-1))
        except av.error.FFmpegError as ex:
            errs.append(str(ex))
    x = np.concatenate(parts).astype(np.float32) if parts else np.zeros(0, np.float32)
    return x, errs


def _levels(path, rate=44100, n_ms=10, t0=None, t1=None):
    """Stream the file: 10 ms block levels (dB), peak, decode errors, length. Low memory for long sets."""
    import av
    n = int(rate * n_ms / 1000)
    errs, out, peak, total = [], [], 0.0, 0
    carry = np.zeros(0, np.float32)
    rs = av.AudioResampler(format="flt", layout="mono", rate=rate)
    with open_audio(path) as c:
        s = c.streams.audio[0]
        if t0:
            c.seek(int(t0 / s.time_base), stream=s)
        start = None

        def eat(f):
            nonlocal carry, peak, total, start
            x = f.to_ndarray().reshape(-1)
            if start is None:
                start = float(f.pts * f.time_base) if f.pts is not None and f.time_base else 0.0
            total += len(x)
            if len(x):
                peak = max(peak, float(np.abs(x).max()))
            x = np.concatenate([carry, x])
            m = len(x) // n
            if m:
                bl = x[:m * n].reshape(m, n).astype(np.float64)
                out.append(10 * np.log10((bl * bl).mean(axis=1) + 1e-12))
            carry = x[m * n:]
        try:
            for pkt in c.demux(s):
                try:
                    for fr in pkt.decode():
                        for f in rs.resample(fr):
                            eat(f)
                except av.error.InvalidDataError as ex:
                    errs.append(str(ex))
                if t1 is not None and start is not None and start + total / rate > t1:
                    break
            for f in rs.resample(None):
                eat(f)
        except av.error.FFmpegError as ex:
            errs.append(str(ex))
    db = np.concatenate(out) if out else np.zeros(0)
    return db, peak, errs, total / rate, (start or 0.0)


def _blocks_db(x, n):
    m = len(x) // n
    if m == 0:
        return np.zeros(0)
    b = x[:m * n].reshape(m, n).astype(np.float64)
    return 10 * np.log10((b * b).mean(axis=1) + 1e-12)


def _group(times, gap=1.0):
    """Many flagged blocks close together -> one problem each."""
    out = []
    for t in times:
        if out and t - out[-1][1] <= gap:
            out[-1][1] = t
        else:
            out.append([t, t])
    return out


def _holes_db(db, step=0.01):
    """Digital silence or a sudden hole inside music, from 10 ms levels: [(start_s, length_s)]."""
    out = []
    if len(db) < 50:
        return out
    quiet = db < -70
    i = 0
    while i < len(db):
        if not quiet[i]:
            i += 1
            continue
        j = i
        while j < len(db) and quiet[j]:
            j += 1
        # music on both sides (the 150 ms before and after are clearly loud) -> a hole, not a pause
        before = db[max(0, i - 15):i]
        after = db[j:j + 15]
        if len(before) and len(after) and before.mean() > -35 and after.mean() > -35 and (j - i) <= 300:
            out.append((round(i * step, 2), round((j - i) * step, 2)))
        i = j
    return out


def scan_holes(path, t0=None, t1=None):
    """Holes in (part of) a file, e.g. the raw recording around a spot where the MP3 has one."""
    db, peak, errs, secs, start = _levels(path, t0=t0, t1=t1)
    h = [(start + t, l) for t, l in _holes_db(db)]
    return {"ok": not h and not errs, "holes": h, "errors": errs[:5], "secs": secs,
            "problems": [f"hole of {int(l * 1000)} ms at {_mmss(t)}" for t, l in h[:20]] + [f"broken data: {e}" for e in errs[:3]]}


def check_set(mp3, expect_secs=None):
    db, peak, errs, secs, _ = _levels(mp3)
    probs = [f"broken data in the MP3: {e}" for e in errs[:3]]
    if expect_secs and abs(secs - expect_secs) > 1.0:
        probs.append(f"length is {_mmss(secs)}, planned {_mmss(expect_secs)}")
    h = _holes_db(db)
    probs += [f"hole of {int(l * 1000)} ms at {_mmss(t)}" for t, l in h[:20]]
    peak_db = 20 * np.log10(peak + 1e-12)
    if peak_db > -0.1:
        probs.append(f"peak {peak_db:.1f} dB: may clip")
    return {"ok": not probs, "problems": probs, "secs": round(secs, 2), "peak_db": round(float(peak_db), 2), "holes": h}


def _align(a, b, rate, search=0.1):
    """Offset (samples) to add to b's index so it lines up with a. MP3 decoders mostly remove the encoder
    delay themselves; this catches what is left."""
    n = min(len(a), len(b))
    if n < rate * 2:
        return 0
    mid = n // 2
    w = int(min(5 * rate, n // 3))
    s = int(search * rate)
    ref = a[mid:mid + w]
    best, off = -1.0, 0
    lo, hi = max(-s, -mid), min(s, n - mid - w)
    seg = b[mid + lo:mid + hi + w]
    if len(seg) < w:
        return 0
    corr = np.correlate(seg, ref, mode="valid")
    k = int(np.argmax(corr))
    off = lo + k
    return off


def check_track(src, mp3, rate=32000):
    """32 kHz on purpose: above 16 kHz MP3 trims a little by design, which is not a fault."""
    import av
    try:
        with av.open(str(src)) as c:
            long_one = (c.duration or 0) / 1e6 > 25 * 60
    except av.error.FFmpegError:
        long_one = False
    if long_one:        # a whole mix as one file: too big to compare in memory, so the lighter check
        r = check_set(mp3)
        r["problems"] = [p for p in r["problems"] if not p.startswith("peak")]
        r["ok"] = not r["problems"]
        return r
    a, ea = _decode_mono(src, rate)
    b, eb = _decode_mono(mp3, rate)
    probs = [f"broken data in the MP3: {e}" for e in eb[:3]]
    off = _align(a, b, rate)
    if off > 0:
        b = b[off:]
    elif off < 0:
        b = np.concatenate([np.zeros(-off, np.float32), b])
    n = min(len(a), len(b))
    if abs(len(a) - len(b)) > rate * 0.5:
        probs.append(f"length differs: {_mmss(len(a) / rate)} vs {_mmss(len(b) / rate)}")
    a, b = a[:n], b[:n]
    k = int(rate * BLK)
    sa, sb, sr = _blocks_db(a, k), _blocks_db(b, k), _blocks_db(a - b, k)
    loud = sa > -45
    cut = np.flatnonzero(loud & (sb < sa - 6))                # MP3 much quieter than the original: cut-out
    junk = np.flatnonzero(loud & (sr > sa - 6))               # difference nearly as loud as the music: click/garbage
    # single-sample clicks: a spike in the difference far above the music's level in that block
    m = len(a) // k
    if m:
        d = np.abs(a[:m * k] - b[:m * k]).reshape(m, k).max(axis=1)
        spikes = np.flatnonzero(d > max(0.4, 3 * float(np.percentile(d, 99))))
        junk = np.union1d(junk, spikes)
    for t0, t1 in _group(cut * BLK)[:10]:
        probs.append(f"cut-out at {_mmss(t0)}" + (f" to {_mmss(t1)}" if t1 - t0 >= 1 else ""))
    for t0, t1 in _group(junk * BLK)[:10]:
        probs.append(f"click or distortion at {_mmss(t0)}" + (f" to {_mmss(t1)}" if t1 - t0 >= 1 else ""))
    # how far below the music the MP3's own noise sits (bigger = cleaner); for the log
    clean = float(np.median((sa - sr)[loud])) if loud.any() else 0.0
    return {"ok": not probs, "problems": probs, "offset": off, "noise_below_db": round(clean, 1)}
