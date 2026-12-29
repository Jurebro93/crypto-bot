"""Why did it move: a finished UTC day of a coin shared out hour by hour, by the machine of the pilot of 28.12.2026. (its order, its strengths, its controls). Pure functions: hourly closing
prices, premiums and the hours of planned releases in, numbers out; no clock, no database, no words.

The change of every hour (the logarithm of its last price against the one before) goes, in this order, to

    bitcoin         only for the coins besides Bitcoin and Ether: what they would have done had they followed Bitcoin
    svijet          the same with the round-the-clock markets of technology shares and gold, on what is left
    objava          what is left of the two hours of a planned US release (inflation, jobs, the interest rate)
    posudeno        what is left of an hour in which the gap between the price of the bets with borrowed money and the plain price was unusual the way that rest went: above the gaps of
                    95 of 100 hours of the 90 days before when the price rose, below them when it fell
    neobjasnjeno    everything else

"Followed": least squares without a constant on the 60 days before that day, at least 30; so nothing of a day helps to explain it, and nothing after it is ever read. The parts are kept as they
come, also when they pull against each other, and always add up to the change of the day.

    racun(px, slojevi)                    the hours of a coin, with what goes to the layers and what is left: the table R the others read
    visine(premije)                       {hour: how high its premium stood among the 90 days before}
    podijeli(R, visine, objave)           {day: {"pomak", part: ..., "razmak_h": in how many hours the gap was unusual, to either side}} of the whole days
    udjeli(dani, blok)                    {part: (share, low, high)}: of 100 parts of all movement of those days so many went to it; low and high hold 90 of 100 draws of the days
    velicina(dani)                        how large what is left is beside that movement, by their squares: 100 = as large as the movement itself. The hours of the bets are still in it
    kontrole(R, visine, objave, izbor)    {part: (share, [the shares it gets from wrong hours])}: shares and gold of another week, the same hours of other weeks, the premium of another day.
    stvaran(share, wrong)                 does a part beat them: at most one in twenty wrong versions gives as much. Whether it counts follows from that night by night (posao._kontrola)

It says what went TOGETHER, never why. "posudeno" shows in which hours the gap was unusual, not who moved the price nor that anybody was forced out: the share of the trading that was closed by force
stands beside it as a number of its own (silom/), and neither may ever be told as "so much of the fall was leverage" (smjer/provjera: the same day gives 19 or 61 of 100, by the definition). Nor is the gap ever told as "farther from
the price": the usual one lies a little under zero, so an unusually high one can be no gap at all (Bitcoin, the week to 12 July 2026: 103 such hours, in all of them the two prices were nearer).

The shares add up to 100 and one can be under zero. That of "neobjasnjeno" does not say how much is left, because what was left on one day can cancel what was left on another: for Solana it is -1 of
100 in 147 days, while what is left is 31 by its squares. Whoever says how much our measures do not explain takes velicina(). The hours of the bets stay in that, for they take the rises of a stretch
and leave its falls: without them it is 106 for Bitcoin in July 2026, beside 54 of 100 with shares and gold; with them 46."""
import math
import random
from bisect import bisect_left, bisect_right, insort
from itertools import accumulate

RECEPT = 1                                          # goes up when something above changes: a day split by an older recipe stays as it was written
H, D = 3600, 86400
UCI, UCI_MIN, PREMIJA = 60 * 24, 30 * 24, 90 * 24   # hours
VRH = .95
OBJAVA_H = 2
SVIJET = ("tehno", "zlato")
DIJELOVI = ("bitcoin", "svijet", "objava", "posudeno", "neobjasnjeno")
TJEDNI, SATI_TJ, DANI_KRIVO = range(2, 22), [k for k in range(-10, 11) if k], range(3, 64)       # the wrong versions: weeks of the layers, weeks of the releases, days of the premium
NAJVISE_KRIVIH = .05
IZVLACENJA = 1000


def rijesi(A, b):
    """x of A x = b; an equation without a pivot gives 0."""
    n, A = len(b), [r[:] + [v] for r, v in zip(A, b)]
    x = [0.0] * n
    for i in range(n):
        p = max(range(i, n), key=lambda j: abs(A[j][i]))
        A[i], A[p] = A[p], A[i]
        for j in range(i + 1, n) if A[i][i] else ():
            f = A[j][i] / A[i][i]
            A[j] = [u - f * v for u, v in zip(A[j], A[i])]
    for i in reversed(range(n)):
        x[i] = (A[i][n] - sum(A[i][j] * x[j] for j in range(i + 1, n))) / A[i][i] if abs(A[i][i]) > 1e-18 else 0.0
    return x


def promjene(px):
    """{hour: the log change against the hour before}; next to a hole there is none."""
    return {t: math.log(p / px[t - H]) for t, p in px.items() if t - H in px}


def _slijedi(y, X, dani, od):
    """[what y would have been had it followed the series X, None before there is enough to learn from]. The rows before `od` are not known and are not learned from."""
    k, z = len(X), (*X, y)
    zbroj = {(a, b): list(accumulate((u * v for u, v in zip(z[a], z[b])), initial=0.0)) for a in range(k) for b in range(a, k + 1)}
    out = [None] * len(y)
    for _d, i, j in dani:
        a = max(od, i - UCI)
        if i - a >= UCI_MIN:
            m = {q: s[i] - s[a] for q, s in zbroj.items()}
            jakost = rijesi([[m[min(p, q), max(p, q)] for q in range(k)] for p in range(k)], [m[p, k] for p in range(k)])
            for t in range(i, j):
                out[t] = sum(c * x[t] for c, x in zip(jakost, X))
    return out


def racun(px, slojevi):
    """px: {hour: closing price} of the coin; slojevi: [(part, [the same of a series, ...])] in their order. R: "T" the hours, "y" the changes, "dani" [(day, first row, row after the last)],
    "slojevi" {part: (what was left before it, its series, what goes to it)}, "od" the first row of which everything is known, "ostatak" what is left after all layers."""
    r, X = promjene(px), [(ime, [promjene(x) for x in nizovi]) for ime, nizovi in slojevi]
    T = sorted(t for t in r if all(t in x for _ime, nizovi in X for x in nizovi))
    dani, y, od, out = [], [r[t] for t in T], 0, {}
    for i, t in enumerate(T):
        if not dani or dani[-1][0] != t // D:
            dani.append([t // D, i, i])
        dani[-1][2] = i + 1
    ostatak = y
    for ime, nizovi in X:
        nizovi = [[x[t] for t in T] for x in nizovi]
        f = _slijedi(ostatak, nizovi, dani, od)
        out[ime], od = (ostatak, nizovi, f, od), next((i for i, v in enumerate(f) if v is not None), len(T))
        ostatak = [0.0 if v is None else u - v for u, v in zip(ostatak, f)]
    return {"T": T, "y": y, "dani": dani, "slojevi": out, "od": od, "ostatak": ostatak}


def visine(premije):
    """{hour: (the share of the PREMIJA hours before it with a lower premium, with a higher one)}; premije: [(hour, premium)], the oldest first."""
    red, out = [], {}
    for i, (t, p) in enumerate(premije):
        if i >= PREMIJA:
            out[t] = bisect_left(red, p) / PREMIJA, (PREMIJA - bisect_right(red, p)) / PREMIJA
            del red[bisect_left(red, premije[i - PREMIJA][1])]
        insort(red, p)
    return out


def _vuklo(v, e):
    """Was the gap unusual the way the rest went."""
    return v is not None and v[0 if e > 0 else 1] >= VRH


def cijeli(R, visine):
    """The days that can be split: all 24 hours are there, their strengths and their premiums are known."""
    return [(d, i, j) for d, i, j in R["dani"] if j - i == 24 and i >= R["od"] and all(t in visine for t in R["T"][i:j])]


def podijeli(R, visine, objave):
    T, e, out = R["T"], R["ostatak"], {}
    for d, i, j in cijeli(R, visine):
        x = {**dict.fromkeys(DIJELOVI, 0.0), **{ime: sum(s[2][i:j]) for ime, s in R["slojevi"].items()}, "pomak": sum(R["y"][i:j]), "razmak_h": sum(max(visine[t]) >= VRH for t in T[i:j])}
        for t in range(i, j):
            x["objava" if T[t] in objave else "posudeno" if _vuklo(visine[T[t]], e[t]) else "neobjasnjeno"] += e[t]
        out[d] = x
    return out


def udjeli(dani, blok):
    """dani: rows of podijeli(), in the order of time; blok: so many days in a row are drawn together, because neighbours are alike. {} when nothing moved. Under three blocks low and high are
    None: every draw is nearly the same one, and what we know least about would look the surest."""
    ukupno = sum(x["pomak"] ** 2 for x in dani)
    if not ukupno:
        return {}
    n, rnd, out = len(dani), random.Random(len(dani)), {k: (100 * sum(x[k] * x["pomak"] for x in dani) / ukupno, None, None) for k in DIJELOVI}
    if n < 3 * blok:
        return out
    zbroj = [list(accumulate(v, initial=0.0)) for v in ([x["pomak"] ** 2 for x in dani], *([x[k] * x["pomak"] for x in dani] for k in DIJELOVI))]
    izvuceno = []
    for _ in range(IZVLACENJA):
        p = [rnd.randrange(n - blok + 1) for _ in range(math.ceil(n / blok))]
        svi, *dio = (sum(s[a + blok] - s[a] for a in p) for s in zbroj)
        if svi:
            izvuceno.append([100 * x / svi for x in dio])
    for k, v in zip(DIJELOVI, zip(*izvuceno)):
        v = sorted(v)
        out[k] = out[k][0], v[round(.05 * (len(v) - 1))], v[round(.95 * (len(v) - 1))]
    return out


def velicina(dani):
    return 100 * sum((x["neobjasnjeno"] + x["posudeno"]) ** 2 for x in dani) / sum(x["pomak"] ** 2 for x in dani)


def kontrole(R, visine, objave, izbor):
    """izbor: the days that count. The share of a part is the same as in udjeli()."""
    T, e, dani = R["T"], R["ostatak"], [x for x in cijeli(R, visine) if x[0] in izbor]
    pomak = {d: sum(R["y"][i:j]) for d, i, j in dani}
    ukupno = sum(v * v for v in pomak.values())
    if not ukupno:
        return {}
    tezina = [(t, 100 * pomak[d] / ukupno) for d, i, j in dani for t in range(i, j)]
    out = {}
    for ime, (prije, nizovi, f, od) in R["slojevi"].items():
        krivo = []
        for s in (168 * k for k in TJEDNI if 168 * k <= len(T) - UCI_MIN):
            g = _slijedi(prije, [x[-s:] + x[:-s] for x in nizovi], R["dani"], od)
            krivo.append(sum(g[t] * w for t, w in tezina))
        out[ime] = sum(f[t] * w for t, w in tezina), krivo

    def u_satima(k):
        return sum(e[t] * w for t, w in tezina if T[t] + k * 7 * D in objave)
    out["objava"] = u_satima(0), [u_satima(k) for k in SATI_TJ]
    obicni, prvi = [(T[t], e[t], e[t] * w) for t, w in tezina if T[t] not in objave], T[tezina[0][0]]

    def posudeno(s):
        return sum(x for t, r, x in obicni if _vuklo(visine.get(t - s * D), r))
    out["posudeno"] = posudeno(0), [posudeno(s) for s in DANI_KRIVO if prvi - s * D in visine]      # a wrong day that is only half known would look weak
    return out


def stvaran(udio, krivo):
    return udio > 0 and (1 + sum(x >= udio for x in krivo)) / (1 + len(krivo)) <= NAJVISE_KRIVIH
