#!/usr/bin/env python3
""""How this token started" (prijekupnje/, feature `provjera`, 21.12.2026): the job and the owner's list.

    python3 run_prijekupnje.py prolaz    one pass: the base table when the first-buyer file changed, then at most
                                         MAX_MINTA token pages inside BUDZET_S seconds. Reads survival.db,
                                         hkfirstbuyers.db, public.db and tokenstranice.db; writes prijekupnje.db only.
                                         No network, no paid call. Returns at once inside the night window (the
                                         heavy jobs' hours), with config "ukljuceno" false or without survival.db.
    python3 run_prijekupnje.py prolaz --rucno   the same pass by hand while "ukljuceno" is still false (it ships
                                         false): the timed run of the gate before the job is scheduled.
    python3 run_prijekupnje.py popis     read-only, by hand: per coin page which parts it would get, so the owner
                                         sees the list before the public switch. Writes nothing.

A token page gets a row only when the tracker has a graduation pool for it. A row is computed when it is missing or
of another version, and again once a day while the token is younger than MLAD_D days after graduation; later only
once more when a source that was missing at that moment has arrived (see dopuna): the earlier tokens of its creator
and first buyers are fixed at graduation; only their known outcomes move.
Any error keeps the old rows.
"""
import os
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

PREFIX = "prijekupnje: "
MAX_MINTA = 40
BUDZET_S = 60
PONOVI_S = 24 * 3600
MLAD_D = 14
FROZEN_D = 30          # ui/tokenstranica.SITEMAP_FROZEN_D: a frozen page stays in the sitemap window this long


def _log(s):
    print(PREFIX + s, flush=True)


def _public_db():
    return os.environ.get("PUBLIC_DB") or os.path.join(ROOT, "public.db")   # ui/coins.DB, without importing ui.*


def stranice(now=None):
    """[(mint, slug, enough 1 / 0 / None)] of the coin pages: the top 100 list (public.db `coins`) and the midcap
    pages inside the sitemap window (tokenstranice.db `pages`: active, or frozen less than FROZEN_D days ago). The
    list's own slug wins. Read-only; a missing file adds nothing."""
    from prijekupnje import izracun
    now = time.time() if now is None else now
    out, seen = [], set()
    con = izracun.ro(_public_db())
    if con is not None:
        try:
            for m, s in con.execute("SELECT mint, slug FROM coins WHERE rank IS NOT NULL ORDER BY rank"):
                if m and m not in seen:
                    seen.add(m)
                    out.append((m, s, None))
        except sqlite3.Error:
            pass
        finally:
            con.close()
    try:
        from tokenstranice import store as TS
        con = TS.ro()
    except Exception:  # noqa: BLE001
        con = None
    if con is not None:
        try:
            for m, s, en in con.execute("SELECT mint, slug, enough FROM pages WHERE active = 1 OR "
                                        "COALESCE(out_ts, 0) >= ? ORDER BY mcap DESC", (int(now - FROZEN_D * 86400),)):
                if m and m not in seen:
                    seen.add(m)
                    out.append((m, s, int(bool(en))))
        except sqlite3.Error:
            pass
        finally:
            con.close()
    return out


def na_redu(old, now, v):
    """Is a token's row due? Missing or of another version: yes. Else once every PONOVI_S while the token is younger
    than MLAD_D days after graduation; never later."""
    if old is None or old.get("v") != v:
        return True
    grad = old.get("grad_ts") or 0
    return now - (old.get("ts") or 0) >= PONOVI_S and now - grad < MLAD_D * 86400


def dopuna(old, now, sada):
    """21.12. (review): is an OLD token's row due once more because a source that was missing when it was computed
    is there now? (The tracker's cache of month rates, the first-buyer file, the base, the token's creator row,
    its first-buyer rows: the night read still brings rows of old pools.) At most once every PONOVI_S per token;
    a row without the record of its sources is left alone. sada: () -> izracun.izvori(...) of this moment, asked
    only when something was missing."""
    if old is None or now - (old.get("ts") or 0) < PONOVI_S:
        return False
    bilo = (old.get("javno") or {}).get("izv")
    if not isinstance(bilo, dict) or all(bilo.values()):
        return False
    ima = sada()
    return any(ima.get(k) and not v for k, v in bilo.items())


def _noc():
    """True inside the heavy jobs' night window (01-06 Zagreb), when one is set: this job never runs beside them."""
    try:
        from ops import heavy
        return heavy.night_hours() is not None and heavy.night_now()
    except Exception:  # noqa: BLE001
        return False


def prolaz(now=None, max_minta=MAX_MINTA, budzet_s=BUDZET_S, noc=None, rucno=False):
    """rucno: the hand run (`prolaz --rucno`): the same pass with config "ukljuceno" still false, so the run can be
    timed on production before the switch and the scheduler entry exist. The night window holds for it too."""
    from longtail import hkanaliza as HK
    from prijekupnje import izracun, spremi
    if not rucno and not spremi.config()["ukljuceno"]:
        _log("isključeno (config ukljuceno)")
        return 0
    if _noc() if noc is None else noc:
        _log("noćni prozor: preskačem")
        return 0
    now = time.time() if now is None else now
    t0 = time.monotonic()
    lcon, fcon = izracun.otvori()
    if lcon is None:
        _log("nema survival.db: ništa za raditi")
        return 0
    pcon = None
    st = {"redaka": 0, "kreator": 0, "kupci": 0, "drugi_pool": 0, "kreator_prevelik": 0, "max_ms": 0, "baza": 0,
          "greske": 0, "bez_poola": 0, "stope": False, "datoteka": fcon is not None}
    try:
        pcon = spremi.connect()
        if fcon is not None:
            try:
                st["baza"] = spremi.baza_osvjezi(pcon, HK.fb_path())
            except (sqlite3.Error, OSError) as e:      # the old base stays
                st["greske"] += 1
                _log(f"baza nije osvježena: {type(e).__name__}: {e}"[:200])
        rates = izracun.stope()
        st["stope"] = bool(rates)
        for mint, _slug, _en in stranice(now):
            if st["redaka"] >= max_minta or time.monotonic() - t0 > budzet_s:
                break
            try:
                old = spremi.red(pcon, mint)
                if not na_redu(old, now, izracun.V) and not dopuna(old, now, lambda: izracun.izvori(
                        mint, old.get("pool"), lcon, fcon, pcon, rates)):
                    continue
                res = izracun.za_mint(mint, lcon, fcon, pcon, rates, now=now)
                if res is None:               # not a tracked graduation: no row, the page stays silent
                    st["bez_poola"] += 1
                    continue
                spremi.upisi(pcon, mint, res, now)
                pcon.commit()
            except Exception as e:  # noqa: BLE001 - this token keeps its old row, the pass goes on
                st["greske"] += 1
                _log(f"{str(mint)[:6]}: {type(e).__name__}: {e}"[:200])
                continue
            st["redaka"] += 1
            st["kreator"] += 1 if res["javno"].get("cr") else 0
            st["kupci"] += 1 if res["javno"].get("fb") else 0
            st["drugi_pool"] += 1 if res["stanje"] == izracun.DRUGI_POOL else 0
            st["kreator_prevelik"] += 1 if res["kreator_prevelik"] else 0
            st["max_ms"] = max(st["max_ms"], res["kreator_ms"])
    except Exception as e:  # noqa: BLE001 - the old rows stay as they are
        st["greske"] += 1
        _log(f"prolaz prekinut: {type(e).__name__}: {e}"[:200])
    finally:
        for c in (lcon, fcon, pcon):
            if c is not None:
                c.close()
    _log(f"redaka {st['redaka']}, s kreatorom {st['kreator']}, s kupcima {st['kupci']}, drugi_pool "
         f"{st['drugi_pool']}, kreator_prevelik {st['kreator_prevelik']}, najsporiji kreator {st['max_ms']} ms, "
         f"baza redaka {st['baza']}, bez poola {st['bez_poola']}, grešaka {st['greske']}, "
         f"stope {_dn(st['stope'])}, datoteka kupaca {_dn(st['datoteka'])}, {time.monotonic() - t0:.1f} s")
    return 0


def _jezgra():
    """The /coin/... addresses of the indexed core as stored in public.db (ui/seoindex's tables, read-only), or None
    when it cannot be read."""
    import json
    from prijekupnje import izracun
    con = izracun.ro(os.environ.get("SEO_DB") or _public_db())
    if con is None:
        return None
    try:
        rows = {r[0] for r in con.execute("SELECT en FROM seo_core")}
        kv = con.execute("SELECT v FROM seo_kv WHERE k = 'jezgra'").fetchone()
        pick = json.loads(kv[0]) if kv and kv[0] else None
        return rows & set(pick) if isinstance(pick, list) else rows
    except (sqlite3.Error, ValueError, TypeError):
        return None
    finally:
        con.close()


def _snimke():
    """The mints whose coin page has a snapshot (tokenstranice.db `pages` with data), or None when the file cannot
    be read. Only a page with a snapshot can get the block (ui/tokenstranica.page, coin_extra)."""
    try:
        from tokenstranice import store as TS
        con = TS.ro()
    except Exception:  # noqa: BLE001
        con = None
    if con is None:
        return None
    try:
        return {r[0] for r in con.execute("SELECT mint FROM pages WHERE data IS NOT NULL AND data != ''")}
    except sqlite3.Error:
        return None
    finally:
        con.close()


def popis(now=None, out=print):
    """The owner's list, computed fresh and read-only (nothing is stored): the coin pages the public switch would
    change, by the pages' own rules. Columns: slug; in the indexed core; the page has a snapshot (without one a
    page never changes); the page changes with the switch (snapshot and a block: the block, the tile, results at
    call markers); creator part (da = with earlier graduations, 0 = the one sentence "no earlier graduation", ne);
    first-buyer part; seconds from graduation to the last counted first buyer; the buyers' earlier tokens that
    died next to the count expected at the rate of all measured tokens, filled only where the page prints that
    comparison."""
    from prijekupnje import izracun, spremi
    now = time.time() if now is None else now
    lcon, fcon = izracun.otvori()
    if lcon is None:
        out(PREFIX + "nema survival.db")
        return 0
    pcon = spremi.ro()
    core = _jezgra()
    snim = _snimke()
    rates = izracun.stope()
    tot = {"str": 0, "pool": 0, "cr": 0, "cr0": 0, "cr_usp": 0, "fb": 0, "idx": 0, "idx_mij": 0, "drugi": 0,
           "velik": 0, "usp": 0, "razl": 0, "ms": 0, "mij": 0, "bez_snimke": 0}
    spans = set()
    out("slug\tu_jezgri\tsnimka\tmijenja_se\tkreator\tkupci\tspan_s\tumrlo\tocekivano")
    try:
        for mint, slug, en in stranice(now):
            tot["str"] += 1
            idx = None if core is None else (f"/coin/{slug}" in core and en != 0)
            tot["idx"] += 1 if idx else 0
            sn = None if snim is None else mint in snim
            try:
                res = izracun.za_mint(mint, lcon, fcon, pcon, rates, now=now)
            except Exception as e:  # noqa: BLE001
                out(f"{slug}\t{_dn(idx)}\t{_dn(sn)}\tgreška: {type(e).__name__}")
                continue
            if res is None:
                continue
            tot["pool"] += 1
            tot["drugi"] += 1 if res["stanje"] == izracun.DRUGI_POOL else 0
            tot["velik"] += 1 if res["kreator_prevelik"] else 0
            tot["ms"] = max(tot["ms"], res["kreator_ms"])
            cr, fb = res["javno"].get("cr"), res["javno"].get("fb")
            blok = izracun.ima_blok(res)
            # 21.12. (review): the list says what the PAGE will show. No snapshot = the page does not change;
            # the comparison columns follow the page's own rule; a creator part with no earlier graduation is
            # counted apart (the page then only says that we saw none).
            mij = None if sn is None else bool(sn and blok)
            tot["bez_snimke"] += 1 if blok and sn is False else 0
            tot["mij"] += 1 if mij else 0
            tot["idx_mij"] += 1 if idx and mij else 0
            cr_n = int((cr or {}).get("n") or 0)
            tot["cr"] += 1 if cr and cr_n >= 1 else 0
            tot["cr0"] += 1 if cr and cr_n < 1 else 0
            tot["cr_usp"] += 1 if izracun.usporedba_cr(cr) else 0
            tot["fb"] += 1 if fb else 0
            usp = izracun.usporedba_fb(fb) and int(fb.get("j") or 0) >= 1
            tot["usp"] += 1 if usp else 0
            tot["razl"] += 1 if usp and fb["n_dead"] != fb["exp_dead"] else 0
            if fb and fb.get("span_s") is not None:
                spans.add(fb["span_s"])
            out("\t".join((str(slug), _dn(idx), _dn(sn), _dn(mij), ("da" if cr_n >= 1 else "0") if cr else "ne",
                           _dn(bool(fb)), str(fb["span_s"]) if fb and fb.get("span_s") is not None else "",
                           str(fb["n_dead"]) if usp else "", str(fb["exp_dead"]) if usp else ""))
                + ("\tdrugi_pool" if res["stanje"] == izracun.DRUGI_POOL else "")
                + ("\tkreator_prevelik" if res["kreator_prevelik"] else ""))
    finally:
        for c in (lcon, fcon, pcon):
            if c is not None:
                c.close()
    q = (lambda x: x) if core is not None else (lambda x: "?")
    s_ = (lambda x: x) if snim is not None else (lambda x: "?")
    out(PREFIX + f"stranica {tot['str']}, s poolom bondanja {tot['pool']}, mijenja se uz prekidač "
        f"{s_(tot['mij'])} (imaju snimku i blok), blok bez snimke (ne mijenja se) {s_(tot['bez_snimke'])}, "
        f"u jezgri (indeksirano) {q(tot['idx'])}, od toga se mijenja {q(s_(tot['idx_mij']))}, "
        f"kreator s ranijim bondanjima {tot['cr']}, od toga s usporedbom {tot['cr_usp']}, kreator bez ranijih "
        f"{tot['cr0']}, s dijelom o prvim kupcima {tot['fb']}, kupci s usporedbom {tot['usp']}, od toga se umrli "
        f"razlikuju od očekivanog {tot['razl']}, različitih span_s {len(spans)}, drugi_pool {tot['drugi']}, "
        f"kreator_prevelik {tot['velik']}, najsporiji kreator {tot['ms']} ms")
    return 0


def _dn(x):
    return "?" if x is None else ("da" if x else "ne")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else ""
    if cmd == "prolaz":
        return prolaz(rucno="--rucno" in argv[1:])
    if cmd == "popis":
        return popis()
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
