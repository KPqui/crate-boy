"""
Listening check: where each track of a stick history really plays in a set recording.

The stick holds the very audio files that were played, so every track is looked for in the recording by its
sound (no Shazam, nothing leaves the PC). Tracks are compared as band envelopes (about 21 frames a second,
28 log-spaced bands), with the static EQ of the mix taken out, at a range of tempos (hand beatmatching moves
a track a few percent). The history's play order is kept: a track loaded but never played simply isn't found.
"""
import numpy as np

SR = 11025
HOP = 512
NFFT = 2048
FPS = SR / HOP
NB = 28
SNIP_S = 20.0
RATIOS = [round(0.92 + 0.01 * i, 2) for i in range(17)]      # 0.92 .. 1.08
SNIP_AT = (0.08, 0.3, 0.5, 0.7, 0.9)


def decode(path, sr=SR, t0=None, t1=None):
    """Mono float32 at sr; t0/t1 in seconds (only that part)."""
    import av
    out = []
    with av.open(str(path)) as c:
        s = c.streams.audio[0]
        if t0:
            c.seek(int(t0 / s.time_base), stream=s)
        rs = av.AudioResampler(format="flt", layout="mono", rate=sr)
        got = 0
        for fr in c.decode(s):
            ft = float(fr.pts * s.time_base) if fr.pts is not None else None
            for f in rs.resample(fr):
                a = f.to_ndarray().reshape(-1)
                if t0 and ft is not None and ft < t0:
                    a = a[int((t0 - ft) * sr):]
                out.append(a)
                got += len(a)
            if t1 is not None and got >= (t1 - (t0 or 0)) * sr:
                break
    x = np.concatenate(out) if out else np.zeros(0, np.float32)
    if t1 is not None:
        x = x[:int((t1 - (t0 or 0)) * sr)]
    return x.astype(np.float32)


_BANDS = None


def _bands():
    global _BANDS
    if _BANDS is None:
        f = np.fft.rfftfreq(NFFT, 1 / SR)
        edges = np.geomspace(55, 5000, NB + 1)
        W = np.zeros((NB, len(f)), np.float32)
        for i in range(NB):
            W[i, (f >= edges[i]) & (f < edges[i + 1])] = 1.0
        W /= np.maximum(1, W.sum(1, keepdims=True))
        _BANDS = W
    return _BANDS


def features(x):
    """Band envelopes (frames x NB): log energy, slow trend removed (static EQ / gain differences cancel)."""
    if len(x) < NFFT:
        return np.zeros((0, NB), np.float32)
    n = 1 + (len(x) - NFFT) // HOP
    win = np.hanning(NFFT).astype(np.float32)
    W = _bands()
    out = np.empty((n, NB), np.float32)
    for a in range(0, n, 4096):                         # in blocks: a 3 h set stays small in memory
        b = min(n, a + 4096)
        idx = (np.arange(a, b) * HOP)[:, None] + np.arange(NFFT)[None, :]
        sp = np.abs(np.fft.rfft(x[idx] * win, axis=1)).astype(np.float32)
        out[a:b] = np.log1p(1000 * (sp ** 2) @ W.T)
    k = int(2 * FPS)                                     # remove the 2 s trend per band
    cs = np.cumsum(np.vstack([np.zeros((1, NB), np.float32), out]), axis=0)
    lo = np.clip(np.arange(n) - k, 0, n)
    hi = np.clip(np.arange(n) + k + 1, 0, n)
    out = out - (cs[hi] - cs[lo]) / (hi - lo)[:, None]
    return out


def _stretch(F, r):
    """Track features as heard at tempo ratio r (r > 1: played faster, so shorter)."""
    n = max(2, int(round(len(F) / r)))
    src = np.linspace(0, len(F) - 1, n)
    i = np.floor(src).astype(int)
    j = np.minimum(i + 1, len(F) - 1)
    w = (src - i)[:, None]
    return F[i] * (1 - w) + F[j] * w


class Recording:
    """The set's features plus their FFT in short overlapping blocks, ready for many look-ups (one long FFT gives the
    same numbers, but took 15 times as long on a 6 h night)."""
    M, B = int(SNIP_S * FPS), 4096
    STEP = B - M + 1

    def __init__(self, F):
        self.F = F
        self.n = len(F)
        P = np.zeros((max(1, int(np.ceil((self.n - self.M + 1) / self.STEP))), self.B, NB), np.float32)
        for i in range(len(P)):
            x = F[i * self.STEP:i * self.STEP + self.B]
            P[i, :len(x)] = x
        self.R = np.fft.rfft(P, axis=1)
        e = np.concatenate([[0.0], np.cumsum((F.astype(np.float64) ** 2).sum(1))])
        self.cum = e

    def ncc(self, S):
        """Normalised match of snippet S (M x NB) at every start frame of the recording."""
        m = len(S)
        assert m == self.M
        if self.n < m:
            return np.zeros(0)
        S = S - S.mean(0, keepdims=True)
        sn = np.sqrt((S.astype(np.float64) ** 2).sum()) + 1e-9
        Q = np.conj(np.fft.rfft(S, n=self.B, axis=0))
        c = np.fft.irfft(np.einsum("nfb,fb->nf", self.R, Q), n=self.B, axis=1)[:, :self.STEP].reshape(-1)[:self.n - m + 1]
        loc = np.sqrt(np.maximum(self.cum[m:self.n + 1] - self.cum[:self.n - m + 1], 1e-9))
        return c / (loc * sn)


def candidates(rec, T, top=6):
    """Possible start frames of a track (features T) in the recording: [(start_frame, score, ratio, first_part)].
    Each snippet votes for where the track's beginning would be; votes that agree add up."""
    m = int(SNIP_S * FPS)
    if len(T) < m * 2:
        return []
    votes = []
    for r in RATIOS:
        Tr = _stretch(T, r)
        for k, at in enumerate(SNIP_AT):
            a = int(at * (len(Tr) - m))
            c = rec.ncc(Tr[a:a + m])
            if not len(c):
                continue
            # the best few peaks, kept apart by 20 s
            sep = int(20 * FPS)
            cc = c.copy()
            peaks = []
            for _ in range(4):
                p = int(np.argmax(cc))
                peaks.append((p, float(cc[p])))
                cc[max(0, p - sep):p + sep] = -1
            for j, (p, v) in enumerate(peaks[:3]):
                if v < 0.35:
                    break
                margin = v - max([w for jj, (_, w) in enumerate(peaks) if jj != j] or [0.0])
                votes.append((p - a, v, r, k, max(0.0, margin)))
    if not votes:
        return []
    votes.sort(key=lambda x: x[0])
    tol = int(4 * FPS)
    out = []
    for s0, _, r0, _, _ in votes:
        grp = {}
        for s, v, r, k, mg in votes:
            if abs(s - s0) <= tol and abs(r - r0) <= 0.011:
                if v + 2 * mg > sum(grp.get(k, (0.0, 0.0))):
                    grp[k] = (v, 2 * mg)
        if len(grp) >= 2:
            # agreeing snippets count; a snippet that stands out clearly from its next best spot counts double
            sc = sum(v for v, _ in grp.values()) + sum(m for _, m in grp.values())
            out.append((s0, sc, r0, min(grp)))
    best = []
    for c in sorted(out, key=lambda x: -x[1]):
        if all(abs(c[0] - b[0]) > int(30 * FPS) for b in best):
            best.append(c)
        if len(best) >= top:
            break
    return best


def place(set_audio, tracks, progress=None, min_score=2.2):
    """set_audio: path of the set (the MP3 as it is in Track-ID). tracks: [{"file", ...}] in play order.
    Returns [{"i": index, "start": seconds or None, "score": float, "ratio": float}] in list order;
    start None = not heard in the recording (loaded but not played, or the other DJ's stick)."""
    x = decode(set_audio)
    rec = Recording(features(x))
    del x
    cands, feats = [], []
    for i, t in enumerate(tracks):
        cs, T = [], None
        try:
            if t.get("file"):
                T = features(decode(t["file"]))
                cs = []
                for c in candidates(rec, T):
                    if c[1] < min_score:
                        continue
                    sp = heard_span(rec, T, c[0], c[2])      # must really play for a while, not just look alike
                    if sp:
                        cs.append((sp[0], c[1], c[2], c[3], sp[1]))
        except Exception:
            cs = []
        cands.append(cs)
        feats.append(T)
        if progress:
            progress((i + 1) / max(1, len(tracks)))
    # play order: pick at most one candidate per track with rising starts, most total score
    n = len(tracks)
    best = {}                                   # (i, last_start) -> (score, picks)

    def go(i, last):
        if i == n:
            return (0.0, ())
        key = (i, last)
        if key in best:
            return best[key]
        res = go(i + 1, last)                   # not heard
        for c in cands[i]:
            if c[0] > last + int(20 * FPS):
                sub = go(i + 1, c[0])
                tot = c[1] + sub[0]
                if tot > res[0]:
                    res = (tot, ((i, c),) + sub[1])
        best[key] = res
        return res

    import sys
    sys.setrecursionlimit(max(10000, sys.getrecursionlimit()))
    _, picks = go(0, -10 ** 9)
    got = {i: c for i, c in picks}
    out = []
    for i in range(n):
        c = got.get(i)
        if not c:
            out.append({"i": i, "start": None, "score": 0.0, "ratio": None})
            continue
        st, sc, r, _, en = c
        out.append({"i": i, "start": round(max(0.0, st / FPS), 1), "end": round(en / FPS, 1), "score": round(sc, 2),
                    "ratio": r, "sure": sc >= 2.6})
    return out


def find(set_audio, tracks, progress=None, min_score=2.6):
    """Like place(), for tracks in no known order (every list of every stick): each one has to prove itself by its own
    sound. [{"start", "end", "score"} or None], in the order of tracks."""
    x = decode(set_audio)
    rec = Recording(features(x))
    del x
    out = []
    for i, t in enumerate(tracks):
        hit = None
        try:
            T = features(decode(t["file"]))
            for c in candidates(rec, T):
                sp = heard_span(rec, T, c[0], c[2]) if c[1] >= min_score else None
                if sp:
                    hit = {"start": round(max(0.0, sp[0] / FPS), 1), "end": round(sp[1] / FPS, 1), "score": round(c[1], 2)}
                    break                                   # best first
        except Exception:
            pass                                            # a file that cannot be read is simply not found
        out.append(hit)
        if progress:
            progress((i + 1) / max(1, len(tracks)))
    return out


BLOCK_S = 6.0


def follow(rec, T, s, r):
    """How the recording follows the track placed at virtual start s (frames) and tempo r, block by block
    (6 s). Each block may sit a little early or late, following on from the block before: a hand-beatmatched
    track drifts and gets nudged, and r is only known to about 1 %. Returns (block starts in recording
    frames, similarity per block)."""
    Tr = _stretch(T, r)
    B = int(BLOCK_S * FPS)
    W0, W = int(3 * FPS), int(0.7 * FPS)
    lag, pos, sims = 0, [], []
    from numpy.lib.stride_tricks import sliding_window_view as swv
    for p in range(0, len(Tr) - B + 1, B):
        w = W0 if not sims or sims[-1] < 0.3 else W
        lo = s + p + lag - w
        hi = s + p + lag + w + B
        if hi <= 0 or lo >= rec.n:
            pos.append(s + p + lag)
            sims.append(0.0)
            continue
        lo2, hi2 = max(0, lo), min(rec.n, hi)
        X = rec.F[lo2:hi2]
        if len(X) < B:
            pos.append(s + p + lag)
            sims.append(0.0)
            continue
        Y = Tr[p:p + B] - Tr[p:p + B].mean(0)
        V = swv(X, (B, NB))[:, 0]                       # every placement of the block in the search range
        num = np.einsum("lbk,bk->l", V, Y)
        den = np.sqrt(np.einsum("lbk,lbk->l", V, V) * (Y * Y).sum()) + 1e-9
        c = num / den
        k = int(np.argmax(c))
        if c[k] > 0.3:
            lag = lo2 + k - (s + p)
        pos.append(s + p + lag)
        sims.append(float(c[k]))
    return np.array(pos), np.array(sims)


def heard_span(rec, T, s, r, min_s=40.0):
    """(start, end) frames where the track really plays: the longest stretch of blocks the recording keeps
    following (one weak block allowed, e.g. a filter sweep). None = not followed for min_s seconds (a false
    look-alike)."""
    pos, sim = follow(rec, T, s, r)
    if not len(sim):
        return None
    on = sim > 0.45
    runs, i = [], 0
    while i < len(on):
        if not on[i]:
            i += 1
            continue
        j, last = i, i
        while j < len(on) and (on[j] or j - last <= 1):
            if on[j]:
                last = j
            j += 1
        runs.append((i, last))
        i = j
    if not runs:
        return None
    i, j = max(runs, key=lambda x: x[1] - x[0])
    if (j - i + 1) * BLOCK_S < min_s:
        return None
    while i > 0 and sim[i - 1] > 0.25:          # the way in: a slow blend, the track still faintly there
        i -= 1
    return int(pos[i]), int(pos[j] + BLOCK_S * FPS)
