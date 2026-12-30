"""Rendered-page cache for the dashboard, so a phone never waits for a page to be built.

Building the overview or the token list reads every hype signal (tens of thousands of rows, JSON per row) and on
Render's 0.5 CPU, shared with all the bot loops, that takes many seconds. Pages are kept here already rendered and
gzipped: a request inside FRESH_S gets the stored copy, an older copy is served at once while one background thread
renders the new one (stale-while-revalidate), and only a page without any copy is built while the visitor waits.

The warmed pages are also saved to the server disk (snapshot). Memory is empty after every deploy and the first build
can take ~45 s while all bot loops start (4.11., /pregled), so a visitor then gets the last saved copy at once while
the new one is built in the background.

25.12. (brzina; vlasnik: "ne može se čekati 30 sekundi da se ekran otvori"):
  - a copy that exists is always served at once, whatever its age up to SNAP_MAX_S; the new one is built behind it. The
    copy keeps the time its build STARTED, so its age is the age of its data, and run_ui prints that age (served());
  - the main views, with their filters (views()), live on disk too, so a deploy does not empty them;
  - a POST drops the small pages and only marks the main ones as "from before the change" (changed()): they are served
    with that said on them and rebuilt behind. clear() still forgets everything in memory (the kill switch uses it);
  - a slow page is not rebuilt more often than SLOW_X times its own build time, and nobody's page waits for a child
    build of another page (two separate slots; a build counts as running only once it has its slot, so a visitor
    without a copy never joins one that is still queued);
  - a build that keeps failing is said on the page (failing()) and reported (ops/sentry), because the old copy hides it;
  - warm() with idle_s builds a view only while somebody looks at it, or once per idle_s when its data changed.
"""
import gzip
import os
import threading
import time
import zlib

FRESH_S = int(os.environ.get("UI_CACHE_FRESH_S", "45"))
STALE_S = int(os.environ.get("UI_CACHE_STALE_S", "900"))
MAX_ENTRIES = 120       # 25.12.: 60 before the main views with their filters, times the role and language copies
MAX_MB = float(os.environ.get("UI_CACHE_MAX_MB", "25"))   # gzipped bytes kept in all entries together
BUILDS = int(os.environ.get("UI_BUILDS", "1"))            # pages built at the same time (each holds its rows in RAM);
                                                          # 9.11.: one at a time, two children + corr + ui came near 2 GiB
SLOW_S = 2.0
SLOW_X = 5              # a page that took longer than SLOW_S is fresh for this many times its build time ...
SLOW_FRESH_MAX_S = 900  # ... at most this long
RETRY_S = 60            # a background build that failed is not tried again before this
ALERT_FAILS = 3         # this many failed builds in a row, with no copy younger than ALERT_AGE_S, are reported ...
ALERT_AGE_S = 3600
ALERT_EVERY_S = 6 * 3600   # ... again only after this long
LOOK_S = 900            # "somebody is looking": a visit in the last 15 minutes
_data = os.environ.get("DATA_DIR")
SNAP_DIR = os.environ.get("UI_SNAP_DIR") or (os.path.join(_data, "pagecache") if _data else "")
SNAP_MAX_S = int(os.environ.get("UI_SNAP_MAX_S", str(7 * 24 * 3600)))   # older copies are not served (25.12.: was 24 h; run_ui
                                                                         # prints the date of an old one on the page)
_cleared_at = 0.0   # clear() time: a snapshot saved before it is out of date
_snap_paths = set()  # paths registered by warm(): only their plain view (no query, Croatian) is saved

_snap_views = set()  # 25.12.: (path, query) registered by views(): filters of the main pages, saved the same way
_dropped_at = 0.0    # the last changed() of any kind
_changed_at = 0.0    # changed() time: a main copy built before it does not show the last change yet

_lock = threading.Lock()
_store = {}          # key -> (ts, code, None, gzipped bytes): only the gzipped copy is kept, run_ui unzips when needed
_build_slots = threading.BoundedSemaphore(BUILDS)
_child_slots = threading.BoundedSemaphore(1)   # 25.12.: a page built by a child process, apart from the slots above
_took = {}           # key -> seconds of its last build
_failed = {}         # key -> time of its last failed background build
_from_disk = set()   # keys whose copy came from the disk (an earlier process, maybe older code): refreshed when opened
_fails = {}          # key -> failed builds in a row (0 = the last one was good)
_alerted = {}        # key -> time of the last report about it
_looked = {}         # key -> last time a person opened it
_served = threading.local()
_busy = set()        # keys being rendered in the background
_inflight = {}       # key -> Event while some thread renders it: a second visitor waits for that one


PRIVREMENO = "<!--privremeno-->"   # 25.12.: on a page that says "cannot be read right now": answered, never kept, in any
                                   # role's or language's copy (else the next visitor read it with the database free again)


class Old(tuple):
    """(code, raw) that a build answers when it could only find the last saved copy: served, never kept as a new one
    (25.12.: repacked with a new time it looked fresh although its data was hours old)."""


def _pack(code, raw, ts=None):
    return ts or time.time(), code, None, gzip.compress(raw, 5)


def trim():
    from ops import mem   # the dashboard keeps a page build's memory otherwise
    mem.trim()


def _fail(key, why):
    """A build gave no new page: remembered, and reported when it repeats and people already see an old copy (25.12.:
    the copy is served for days, so without this a broken page would only be a line in the log)."""
    now = time.time()
    with _lock:
        _failed[key] = now
        n = _fails[key] = _fails.get(key, 0) + 1
        hit = _store.get(key)
    if not is_main(key):   # a wrong address of a small page (404) is nobody's outage
        return
    hit = hit or _load_snap(key, stale_ok=True)
    age = now - hit[0] if hit else None
    with _lock:
        if n < ALERT_FAILS or (age is not None and age < ALERT_AGE_S) or now - _alerted.get(key, 0) < ALERT_EVERY_S:
            return
        _alerted[key] = now
    view = key[0] + (f"?{key[1]}" if key[1] else "")
    text = (f"stranica {view} nije se uspjela složiti {n} puta zaredom, "
            + (f"korisnici vide kopiju staru {age / 3600:.1f} h" if hit else "kopije nema") + f" ({why})")
    print(f"pagecache UPOZORENJE: {text}", flush=True)
    try:
        from ops import sentry
        sentry.message(text, level="error", where="ui.pagecache")
    except Exception:  # noqa: BLE001 - the log line is there anyway
        pass


def failing(key):
    """The last build of `key` failed (or could not start): the copy being served has no newer one on its way yet."""
    with _lock:
        return bool(_fails.get(key))


def _render(key, build, light=False, child=False):
    """Render once even when several threads ask at the same moment (0.5 CPU can't afford doing it twice). child: the
    slot is taken first and the build is announced only then, so nobody waits for one that is itself only waiting."""
    if not child:
        return _once(key, build, light)
    with _lock:
        before = _store.get(key)
    with _child_slots:
        with _lock:
            hit = _store.get(key)
            new = hit is not None and hit is not before and key not in _from_disk
        if new and not _before_change(key, hit[0]):   # a visitor built it while this one was queued
            return hit
        return _once(key, build, light=True)


def _once(key, build, light=False):
    with _lock:
        ev = _inflight.get(key)
        mine = ev is None
        if mine:
            ev = _inflight[key] = threading.Event()
    if not mine:
        ev.wait(120)
        with _lock:
            hit = _store.get(key)
        if hit:
            return hit
    try:
        return _build(key, build, light)
    finally:
        if mine:
            with _lock:
                _inflight.pop(key, None)
            ev.set()


def is_main(key):
    """A view kept on disk (views(), snapshot(), warm()), or a role / language copy of one."""
    return key[2] is None and ((not key[1] and key[0] in _snap_paths) or (key[0], key[1]) in _snap_views)


def _snap_file(key):
    if not SNAP_DIR or len(key) != 3 or not is_main(key):
        return None
    name = key[0].strip("/").replace("/", "_") or "index"
    if key[1]:
        name += "__" + "".join(c if c.isalnum() else "_" for c in key[1])
    # 28.12.: one folder per state of the source switches, so a copy made before a source was taken off is never served after it. 29.12.: the same for the switch of silom/,
    # whose numbers stand in the pages too; while it is on the name is the one from before, so no copy is lost
    try:
        import silom
        from makrosit import izvori
        mapa = os.path.join(SNAP_DIR, izvori.otisak() + ("" if silom.prikaz() else "-bez-silom"))
    except Exception:  # noqa: BLE001 - without the switches no copy from the disk
        return None
    return os.path.join(mapa, name + ".html.gz")


def _same_snapshot(f, gz):
    """True when the file already holds this page (gzip bytes differ per call because of the header time, so the
    contents are compared). run_ui._last_copy serves the old snapshot as a 200 and _build would save it again with
    a new mtime, so the copy would never count as older than SNAP_MAX_S while the heavy lock stays busy (9.11.)."""
    try:
        with open(f, "rb") as fh:
            old = fh.read()
        return gzip.decompress(old) == gzip.decompress(gz)
    except (OSError, EOFError, gzip.BadGzipFile, ValueError):
        return False


def _cijela(raw, ime=""):
    """Does a page have its end (30.12.: one was stored that stopped in the middle, seen after a start; cause not found). What is no page is whole. The log says where it stopped."""
    if b"<main>" not in raw or b"</main>" in raw:
        return True
    print(f"pagecache: stranica {ime} bez kraja ({len(raw)} B), ne uzimam je: … {raw[-160:]!r}", flush=True)
    return False


def _save_snap(key, gz, ts=None):
    f = _snap_file(key)
    if not f:
        return
    try:
        if _same_snapshot(f, gz):   # 9.11. (audit P33 review): a served-again old copy keeps its age
            return
        os.makedirs(os.path.dirname(f), exist_ok=True)
        tmp = f + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(gz)
        if ts:   # the time its data was read, so the age is the real one after a restart too
            os.utime(tmp, (ts, ts))
        os.replace(tmp, f)
    except OSError:
        pass


def _load_snap(key, stale_ok=False):
    """(ts, 200, None, gz) from disk with its real time, or None (_find marks it for a refresh).
    stale_ok: also a copy saved before the last clear() (a POST changed data since). 9.11. 18:08: a follow click
    cleared the cache while the KOL round held the heavy lock, so Pregled was a 503 for 20 min instead of the copy
    from 18:01 - the page shows its own build time, an older copy beats "try again in a minute"."""
    f = _snap_file(key)
    try:
        mt = os.path.getmtime(f) if f else 0
        if not f or time.time() - mt > SNAP_MAX_S or (mt < _cleared_at and not stale_ok):
            return None
        with open(f, "rb") as fh:
            gz = fh.read()
        cijela = not gz or _cijela(gzip.decompress(gz), key[0] + " s diska")
    except (OSError, EOFError, zlib.error):
        return None
    return (mt, 200, None, gz) if gz and cijela else None


class _NoSlot:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _build(key, build, light=False):
    # light: the English copy of a cached page (a text walk that may wait for translations, 13.11.): it holds no rows,
    # so it does not take the one build slot the heavy page builds share. The same for a page made by a child process:
    # _render already holds the child slot
    from ops import mem
    with (_NoSlot() if light else _build_slots):
        t0 = time.time()
        with mem.watch(key[0]):   # 20.11. (2): a build in the background (warm, refresh) is named too
            res = build()
        dt = time.time() - t0
    if isinstance(res, Old):
        _fail(key, "poslužena je zadnja kopija")
        with _lock:
            hit = _store.get(key)
        hit = hit or _load_snap(key, stale_ok=True)
        if hit:
            return hit
    code, raw = res[0], res[1]
    keep = res[2] if len(res) > 2 else True   # 13.11.: an English copy still partly Croatian is served, not kept
    if code == 200 and not _cijela(raw, key[0]):
        _fail(key, "stranica bez kraja")
        with _lock:
            hit = _store.get(key)
        hit = hit or _load_snap(key, stale_ok=True)
        if hit:
            return hit
        keep = False
    entry = _pack(code, raw, t0)
    keep = keep and not isinstance(res, Old) and PRIVREMENO.encode() not in raw
    del raw, res
    trim()
    if dt > SLOW_S:
        print(f"ui: {key[0]} se gradio {dt:.1f} s", flush=True)
    if code == 200 and keep:
        _save_snap(key, entry[3], t0)
        with _lock:
            _took[key] = dt
            _failed.pop(key, None)
            _fails.pop(key, None)
            _alerted.pop(key, None)
            _from_disk.discard(key)
        _keep(key, entry)
    elif code != 200:
        _fail(key, f"kod {code}")
    return entry


def _keep(key, entry):
    """Store one copy; over the limits the oldest go first, the main views' own copies last. A small page read before
    the last POST is not kept: the next view builds it with the change in it."""
    with _lock:
        if not is_main(key) and entry[0] < max(_dropped_at, _cleared_at):
            return
        _store[key] = entry
        old = sorted(_store.items(), key=lambda kv: (len(kv[0]) == 3 and is_main(kv[0]), kv[1][0]))
        total = sum(len(v[3]) for _, v in old)
        while old and (len(_store) > MAX_ENTRIES or total > MAX_MB * 1e6):
            k, v = old.pop(0)
            if k == key:
                continue
            _store.pop(k, None)
            total -= len(v[3])
        for d in (_took, _failed, _fails, _alerted, _looked):   # only times, but one per address ever opened
            if len(d) > 2000:
                d.clear()


def _refresh(key, build, light=False, child=False):
    try:
        _render(key, build, light, child)
    except Exception as e:  # noqa: BLE001 - 5.11.: used to be silent, so a page could stay stale for days
        _fail(key, type(e).__name__)
        print(f"pagecache: osvježavanje {key[0]} palo: {type(e).__name__}: {str(e)[:120]}", flush=True)
    finally:
        with _lock:
            _busy.discard(key)


def _find(key):
    """The stored copy of `key`: memory, else the disk (then put in memory), else None."""
    with _lock:
        hit = _store.get(key)
    if hit is None:   # right after a deploy (or a clear()): the copy saved on disk, refreshed in the background
        snap = _load_snap(key, stale_ok=True)   # 9.11. 19:05: waiting for a fresh build took 60 s+ behind the heavy lock
        if snap:
            with _lock:
                if key not in _store:
                    _from_disk.add(key)
                hit = _store.setdefault(key, snap)
    return hit


def fresh_for(key):
    """Seconds a copy of `key` is served without a refresh."""
    t = _took.get(key) or 0
    return max(FRESH_S, min(SLOW_FRESH_MAX_S, SLOW_X * t)) if t >= SLOW_S else FRESH_S


def _before_change(key, ts):
    return ts < _cleared_at or (ts < _changed_at and is_main(key))


def _stale(key, hit, now):
    return now - hit[0] >= fresh_for(key) or key in _from_disk or _before_change(key, hit[0])


def _start(key, build, light=False, child=False):
    now = time.time()
    with _lock:
        if key in _busy or now - _failed.get(key, 0) < RETRY_S:
            return
        _busy.add(key)
    threading.Thread(target=_refresh, args=(key, build, light, child), daemon=True, name="page-refresh").start()


def _answer(key, hit):
    _served.v = (hit[0], _before_change(key, hit[0]))
    return hit[1:]


def served():
    """(ts, before) of the copy this thread's last get() / get_bg() / derive() answered: when its data was read, and
    whether that was before the last change made in the app."""
    return getattr(_served, "v", (time.time(), False))


def looked(key):
    """A person opened this page now (warm() keeps it fresh for LOOK_S)."""
    with _lock:
        _looked[key] = time.time()


def get(key, build, light=False, refresh=None, max_age=None):
    """(code, raw, gz) for `key`; build() -> (code, raw bytes[, keep]) renders the page. Only 200 answers are stored,
    and not those with keep=False. A stored copy younger than SNAP_MAX_S is answered at once and refreshed behind
    (25.12.: past 15 minutes the visitor used to wait for the build). refresh: the build used behind a stored copy, run
    in a child process (it takes the child slot); without it build() is used there too. max_age: a copy older than this
    is never answered (the token page, which leads to a purchase)."""
    hit = _find(key)
    now = time.time()
    if hit and now - hit[0] < (max_age or SNAP_MAX_S):
        if _stale(key, hit, now):
            _start(key, refresh or build, light, refresh is not None)
        return _answer(key, hit)
    return _answer(key, _render(key, build, light))


def get_bg(key, build, placeholder):
    """Like get(), but a page that is in neither memory nor on disk is rendered in the background and placeholder()
    -> (code, raw bytes) is returned at once. For the HEAVY pages (run_ui): 9.11. 19:32 a visitor waited 60-180 s for
    the child, Cloudflare gave up at 100 s, and the UI process was meanwhile pushed past the memory watchdog."""
    hit = _find(key)
    now = time.time()
    if hit and now - hit[0] >= SNAP_MAX_S:   # 25.12.: the limit of the disk copies holds for one in memory too
        hit = None
    if hit is None or _stale(key, hit, now):
        _start(key, build, child=True)
    if hit:
        return _answer(key, hit)
    code, raw = placeholder()
    _served.v = (now, False)
    return code, raw, None


def derive(key, ts, make, behind=False):
    """(code, raw, gz) of a copy made from another one (a role's or a language's), stored with that one's time `ts` and
    valid only for it: a copy made from an older page is never answered as the new page. behind: the making is slow
    (translation), so a copy at most STALE_S behind the page is answered with its own time while the new one is made."""
    with _lock:
        hit = _store.get(key)
    if hit and hit[0] == ts:
        return _answer(key, hit)

    def store(entry, keep):
        if entry[1] == 200 and keep:
            _keep(key, entry)
        return entry

    def run():
        res = make()
        keep = (res[2] if len(res) > 2 else True) and PRIVREMENO.encode() not in (res[1] or b"")
        return store(_pack(res[0], res[1], ts), keep)

    def later():
        try:
            run()
        except Exception as e:  # noqa: BLE001 - the older copy stays, the next view tries again
            print(f"pagecache: kopija {key[0]} pala: {type(e).__name__}: {str(e)[:120]}", flush=True)
        finally:
            with _lock:
                _busy.discard(key)
    if behind and hit and 0 <= ts - hit[0] < STALE_S:
        with _lock:
            go = key not in _busy
            _busy.add(key)
        if go:
            threading.Thread(target=later, daemon=True, name="page-derive").start()
        return _answer(key, hit)
    return _answer(key, run())


def views(items):
    """Register (path, query) views that are main pages too: kept on disk, never emptied by a POST."""
    for path, query in items:
        if query:
            _snap_views.add((path, query))
        else:
            _snap_paths.add(path)


def snapshot(paths):
    """Keep the plain view of `paths` on disk like warm() does, without rendering them now (9.11.: /ekipe, /kol)."""
    _snap_paths.update(paths)


def clear():
    """Forget every copy in memory (a main view then comes from the disk, marked as from before this moment)."""
    global _cleared_at
    _cleared_at = time.time()
    with _lock:
        _store.clear()


def changed(main=True):
    """A POST changed something: the small pages are forgotten (built anew on the next view), as clear() did. The main
    views stay; with main they count as older than the change: the next visitor gets them at once, with that said on
    the page, and the new one is built behind. main=False: the POST cannot change what they show."""
    global _changed_at, _dropped_at
    _dropped_at = time.time()
    if main:
        _changed_at = _dropped_at
    with _lock:
        for k in [k for k in _store if not is_main(k)]:
            _store.pop(k, None)


def _due(key, now, skip_fresh_s, idle_s, data_changed, zastarjela=None):
    """Does warm() build this view in this pass? zastarjela(key, gzipped page): a copy of an earlier process that must not
    wait for a visitor or for new data (it still shows the menu from before a deploy)."""
    hit = _find(key) if idle_s else _store.get(key)
    if not hit:
        return True
    age = now - hit[0]
    if skip_fresh_s and age < skip_fresh_s:
        return False
    if not idle_s or (zastarjela and key in _from_disk and zastarjela(key, hit[3])):
        return True
    if now - _looked.get(key, 0) < LOOK_S:
        return _stale(key, hit, now)
    return age >= idle_s and (data_changed is None or bool(data_changed(hit[0])))


def warm(paths, build_for, every_s=None, skip_fresh_s=0, idle_s=None, data_changed=None, zastarjela=None):
    """Render `paths` ("/tokens" or "/tokens?t=novi") in the background now (and every `every_s` seconds if given), one
    after another. Their views are also kept on disk (see SNAP_DIR). skip_fresh_s: a page whose stored copy is younger
    than this is not rendered at all in that pass. 9.11. (audit): run_ui.warm_build returned the stored bytes for such a
    page, but _build packed them again with ts=now, so the copy's age restarted on every pass; skipping here keeps the
    real age. idle_s (25.12.): a view nobody opened in the last LOOK_S is built only when its copy is older than idle_s
    and data_changed(its time) is true; without it every view is built on every pass, as before.
    zastarjela: see _due."""
    keys = [(p.partition("?")[0], p.partition("?")[2], None) for p in paths]
    views([k[:2] for k in keys])

    def run():
        while True:
            for p, key in zip(paths, keys):
                try:
                    if _due(key, time.time(), skip_fresh_s, idle_s, data_changed, zastarjela):
                        _render(key, lambda p=p: build_for(p), child=True)
                except Exception as e:  # noqa: BLE001
                    _fail(key, type(e).__name__)
                    print(f"pagecache: priprema {key[0]} pala: {type(e).__name__}: {str(e)[:120]}", flush=True)
            if not every_s:
                return
            time.sleep(every_s)
    threading.Thread(target=run, daemon=True, name="page-warm").start()
