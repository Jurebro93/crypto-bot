"""The range of a price after h days, from closing prices alone. Pure functions: no clock, no database, no numpy.

A day's movement is the logarithm of its price against the day before; a single wild day counts at most KAPA times what is usual for that coin, so one
crash does not keep the range wide for a year. Two memories of it are mixed: S fades by LAM a day (the last weeks), L is the plain mean of a year (or of
all there is, from NAJMANJE days on). The range is the price times exp(-s) to exp(+s), s = q x root(L + k (S - L)) x root of h: the same on both sides,
because nothing we measured tells up from down. How much of the short memory (k) and how wide (q) is not decided here: mjera.py fits both on our own
prices so that CILJ of all ranges hold at the END of the h days; on the way the price may leave them.
"""
import math
from statistics import median

H = (7, 30)
CILJ = .8
LAM, DUGO, NAJMANJE = .94, 365, 60
KAPA, UOBICAJENO, ZA_UOBICAJENO = 5, 90, 10      # so many times the middle movement of the days before, when there are enough of them
MJESAVINE = (0, .25, .5, .75, 1)                  # the grid of k: from only the year to only the last weeks
RECEPT = 1                                        # goes up when something above changes: then everything is measured again at once


def velicine(niz):
    """(S, L), two lists beside niz = [(day number, price)], the oldest first: what was known at the close of each day; None before NAJMANJE changes."""
    S, L, pomaci, kvadrati, zbroj, a, b = [None] * len(niz), [None] * len(niz), [], [], 0.0, 0.0, 0.0
    for i in range(1, len(niz)):
        (d0, p0), (d1, p1) = niz[i - 1], niz[i]
        x = abs(math.log(p1 / p0)) / math.sqrt(d1 - d0)
        prije = pomaci[-UOBICAJENO:]
        m = median(prije) if len(prije) >= ZA_UOBICAJENO else 0
        pomaci.append(x)
        x = min(x, KAPA * m) ** 2 if m else x * x
        kvadrati.append(x)
        zbroj += x - (kvadrati[-DUGO - 1] if len(kvadrati) > DUGO else 0)
        a, b = LAM * a + (1 - LAM) * x, LAM * b + 1 - LAM
        if i >= NAJMANJE:
            S[i], L[i] = a / b, max(zbroj, 0) / min(i, DUGO)
    return S, L


def velicina(S, L, k):
    """The size of a usual day right now."""
    return math.sqrt(max(L + k * (S - L), 1e-12))


def granice(px, S, L, h, k, q):
    s = q * velicina(S, L, k) * math.sqrt(h)
    return px * math.exp(-s), px * math.exp(s)
