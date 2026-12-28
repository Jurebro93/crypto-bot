"""One heavy job at a time on the 512 MB server.

Each bot loop runs its big work in a short child process (it gives its memory back when it ends), but on 2.11. the
server still ran out of memory every ~2 hours: the KOL round (~120 MB), a scheduler job, the wallet scan and a page
build happened to run at the same moment. Every heavy child now takes this lock first, so they run one after
another instead of on top of each other. The lock is a file lock: it is released when its holder ends or dies.

    python3 -m ops.heavy run_wallets.py score ...   # run a command under the lock (used by start.sh)
    with heavy.slot(wait=0) as got: ...              # in Python; wait=None blocks, 0 = skip if busy, N = seconds

8.12. (revizija, prijedlog 12: "teški poslovi dijele jednu bravu, pa noću čekaju do 202 minute; dijelimo je na dvije"):
two lanes. Lane "a" is the old lock (same file): every memory-heavy job and every job not named below, so two of
them still never run together. Lane "b" (LOCK + ".b") is for the jobs the audit saw waiting for hours that are short
on memory and mostly wait on the disk or the network (LANE_B below); a lane-b job also waits until the server has
LANE_B_FREE_MB of memory available, so it never starts on top of a lane-a job that is near the watchdog's limit.
"""
import contextlib
import fcntl
import os
import subprocess
import sys
import threading
import time

LOCK = os.environ.get("HEAVY_LOCK", "/tmp/memesonar-heavy.lock")
PRIO_MAX_AGE = 4 * 3600   # a priority ticket older than this is stale (its holder died without cleaning up)
WAIT_LOG_FIRST_S, WAIT_LOG_S = 120, 600   # a waiter logs after 2 min, then every 10 min (9.11., audit P63)


LANES = ("a", "b")
# Lane b: (script or "-m module", first argument or None). Chosen from the 6.-7.12. production logs (p1-render 4.3):
# these waited 122-182 min behind kopirljivost / osobe (the 800-1150 MB jobs) although each is small and waits on the
# disk or the network: the rug archive (hype.db rows, 22 min), the exit-profile rollback (a safety step of seconds),
# the KOL round (74 MB in the health line) and the event calendar (HTTP, its own calendar.db). Lane-b jobs still run one at a time, so the two hype.db writers among them (KOL, rug archive) never
# meet. Lane a keeps insajderi2, kopija, kopirljivost, osobe, dugo, veliki, tocnost, makroinf (400-1150 MB or not
# measured) and the hourly upkeep (-m ops.health --hourly), whose compaction must not run beside a writer of the same
# database, and the wallet history pass (it writes wallets.db, which the lane-a wallet jobs write too).
# 8.12. (review): the KOL round only ("once", after an optional --verbose); the paid KOL backfill (hours, its own
# priority ticket) stays in lane a as before.
LANE_B = (("-m rugfilter.archive", None), ("run_exits.py", "rollback"), ("run_kol.py", "once"),
          ("run_calendar.py", None))
LANE_B_FREE_MB = float(os.environ.get("HEAVY_B_FREE_MB", "500"))


def lane_path(lane="a"):
    return LOCK if lane != "b" else LOCK + ".b"


def lane_of(args):
    """"b" when the command is in LANE_B, else "a" (the safe default: unknown jobs keep the old single lock)."""
    parts = [os.path.basename(str(a)) for a in args if str(a) != sys.executable]
    if parts and parts[0] == "-m" and len(parts) > 1:
        head, rest = "-m " + parts[1], parts[2:]
    elif parts:
        head, rest = parts[0], parts[1:]
    else:
        return "a"
    for h, first in LANE_B:
        if head == h and (first is None or first in [r for r in rest if not r.startswith("-")][:1]):
            return "b"
    return "a"


def mem_available_mb():
    """MemAvailable from /proc/meminfo in MB; None where it cannot be read (then the guard does not hold a job)."""
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def _prio_path():
    return LOCK + ".prio"


def _prio_waiting():
    """True while a priority caller (the KOL backfill) is waiting for the lock: others let it go first."""
    try:
        return time.time() - os.path.getmtime(_prio_path()) < PRIO_MAX_AGE
    except OSError:
        return False


def _who_path(lane="a"):
    return lane_path(lane) + ".who"


def holder(lane="a"):
    """'cmd (od HH:MM UTC)' of the job holding the lock, as it wrote itself; '' when unknown."""
    try:
        with open(_who_path(lane)) as f:
            return f.read().strip()
    except OSError:
        return ""


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _label(args):
    """'run_learn.py masovno' for [python, /app/run_learn.py, masovno]: the interpreter dropped, paths shortened; a job in a
    folder of ours keeps it ('raspon/posao.py prolaz': nine jobs are called posao.py)."""
    def kratko(a):
        put = os.path.relpath(a, ROOT) if a.startswith(ROOT + os.sep) else a
        return put if put.endswith(".py") and not os.path.isabs(put) else os.path.basename(a)
    return " ".join(kratko(str(a)) for a in args if str(a) != sys.executable) or "?"


def _zapisi(label, od, wait):
    """28.12.: how long the job held the lock, for the day's shares (ops/skupine.py), written after it let go. It never raises; a
    page build (wait=0, in the web process) does not wait for it."""
    try:
        from ops import skupine
        if wait == 0:
            threading.Thread(target=skupine.brava, args=(label, od, time.time())).start()
        else:
            skupine.brava(label, od)
    except Exception:  # noqa: BLE001
        pass


@contextlib.contextmanager
def slot(wait=None, priority=False, label=None, lane="a"):
    """True once this process holds the heavy-job lock of `lane` (until the block ends); False if `wait` ran out.
    lane "b": also waits for LANE_B_FREE_MB of available memory before it takes the lock.
    priority=True: others queueing for the lock step aside until this one has it. 6.11.: the backfill queued at
    00:30 and was still waiting at 01:30 because the 30-min scheduler jobs kept taking the lock from each other
    (flock has no queue); it starts the night's work only once, so it goes first."""
    f = open(lane_path(lane), "a")
    got = False
    priority = priority and lane != "b"   # the KOL backfill's ticket is about lane a
    if priority:
        try:
            with open(_prio_path(), "w") as pf:
                pf.write(str(os.getpid()))
        except OSError:
            priority = False
    try:
        t0, told = time.time(), 0
        while True:
            # 7.11. 10:40: after a deploy the 6-hourly token status waited 40+ min behind the start-up jobs and nobody
            # could tell which one held the lock. Now the holder writes itself down and a waiter says so after 2 min,
            # then every WAIT_LOG_S (10 min; 9.11., audit P63: a 42-min wait was 21 lines per waiter).
            if time.time() - t0 >= told + (WAIT_LOG_FIRST_S if not told else WAIT_LOG_S):
                told = time.time() - t0
                print(f"brava{' b' if lane == 'b' else ''}: {label or 'posao'} čeka već {told / 60:.0f} min, drži je "
                      f"{holder(lane) or ('premalo slobodne memorije' if lane == 'b' else 'nepoznat posao')}", flush=True)
            if lane == "b":
                free = mem_available_mb()
                if free is not None and free < LANE_B_FREE_MB:
                    if wait is not None and time.time() - t0 >= wait:
                        break
                    time.sleep(5)
                    continue
            elif not priority and _prio_waiting():
                if wait is not None and time.time() - t0 >= wait:
                    break
                time.sleep(1)
                continue
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
                break
            except BlockingIOError:
                if wait is not None and time.time() - t0 >= wait:
                    break
                time.sleep(1)
        if got:
            od = time.time()
            try:
                with open(_who_path(lane), "w") as wf:
                    wf.write(f"{label or 'posao'} (od {time.strftime('%H:%M', time.gmtime())} UTC, pid {os.getpid()})")
            except OSError:
                pass
        if priority:
            try:
                os.remove(_prio_path())
            except OSError:
                pass
        yield got
    finally:
        if got:
            fcntl.flock(f, fcntl.LOCK_UN)
        f.close()
        if priority:
            try:
                os.remove(_prio_path())
            except OSError:
                pass
        if got:
            _zapisi(label, od, wait)


NICE = int(os.environ.get("HEAVY_NICE", "10"))   # 9.11. 19:05: CPU at 100 % from run_dugo/wallets score starved the UI

# 9.11. 21:40 (Jure: "brave zakaži za iza ponoć"): the heavy, non-urgent jobs (scoring, learning, wallet scoring,
# calendar, long-term layer) run only in this window of Zagreb hours; by day the single CPU belongs to the Autopilot,
# the live feeds and the pages. "from-to" with to exclusive; "" (empty) = any time, as before.
# 9.11. (audit): default 01-06 Zagreb, the window CLAUDE.md names (teški poslovi 01–06 CET) and learn/masovno.py
# already uses; at 00:xx deploys still come, so the heavy jobs start an hour later.
NIGHT = os.environ.get("HEAVY_NIGHT", "1-6")
NIGHT_TZ = "Europe/Zagreb"


def night_hours():
    """(from, to) Zagreb hours of the night window, or None when the window is off."""
    try:
        a, b = NIGHT.split("-")
        a, b = int(a), int(b)
    except (ValueError, AttributeError):
        return None
    if not NIGHT or a == b:
        return None
    return a, b


def night_now(now=None):
    """True when heavy jobs may run: inside the night window (or no window configured)."""
    win = night_hours()
    if win is None:
        return True
    import datetime as dt
    from zoneinfo import ZoneInfo
    h = (now or dt.datetime.now(dt.timezone.utc)).astimezone(ZoneInfo(NIGHT_TZ)).hour
    a, b = win
    return a <= h < b if a < b else (h >= a or h < b)   # "22-6" wraps midnight


def wait_for_night(label=None, step=60):
    """Block until the night window; one log line when the wait starts."""
    if night_now():
        return
    win = night_hours()
    print(f"noć: {label or 'posao'} čeka noćni prozor ({win[0]:02d}-{win[1]:02d} Zagreb)", flush=True)
    while not night_now():
        time.sleep(step)


def _nicer():
    """The child goes TO nice NICE, not down BY it. 10.11.: start.sh now starts the background loops themselves at
    nice 10 (low keep sched ...); another 10 on top would put a heavy job, which often holds a database lock that
    others wait for, below every light job."""
    try:
        now = os.nice(0)
        if now < NICE:
            os.nice(NICE - now)
    except OSError:
        pass


def run(args, wait=None, priority=False, lane=None, night=False, **kw):
    """subprocess.run(args, **kw) under the lock of its lane (lane_of(args) unless given); None if the lock was busy
    for longer than `wait` seconds. The child runs at a lower CPU priority (nice NICE) so the UI answers first.
    night=True: a job that got the lock only after the night window closed does not start (the owner's rule, heavy
    jobs 01-06; the audit saw night jobs run by day when the lock freed after 06:00) -> CompletedProcess rc 0."""
    lane = lane or lane_of(args)
    with slot(wait, priority=priority, label=_label(args), lane=lane) as got:
        if not got:
            return None
        if night and not night_now():
            print(f"noć: {_label(args)} je dobio bravu nakon noćnog prozora; ne počinje, ide sljedeće noći", flush=True)
            return subprocess.CompletedProcess(args, 0)
        kw.setdefault("preexec_fn", _nicer)
        return subprocess.run(args, **kw)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    priority = night = False
    lane = None
    while argv and argv[0] in ("--prio", "--night", "--lane"):
        if argv[0] == "--prio":
            priority = True
        elif argv[0] == "--lane":   # 8.12.: an explicit lane (a / b) instead of lane_of()
            if len(argv) < 2 or argv[1] not in LANES:
                sys.exit("upotreba: --lane a|b")
            lane = argv[1]
            argv = argv[1:]
        else:
            night = True   # 9.11.: wait for the night window (HEAVY_NIGHT) before taking the lock
        argv = argv[1:]
    if not argv:
        sys.exit("upotreba: python3 -m ops.heavy [--prio] [--night] [--lane a|b] SKRIPTA.py [argumenti]")
    if argv[0].endswith(".py") or argv[0] == "-m":
        argv = [sys.executable] + argv
    try:   # 15.11. (owner switch fokus_midcap, ops/fokus.py): a microcap job ends at once, before the night wait / lock
        from ops import fokus
        if fokus.skip_cmd(argv):
            return 0
    except Exception:  # noqa: BLE001 - unreadable: the old behaviour
        pass
    try:   # 19.11. (vlasnik: influenceri i Telegram jednom u 5 dana, ops/drustveni.py): outside the refresh window a
        from ops import drustveni   # social job ends at once, before the night wait and the lock (one line a day)
        if drustveni.skip_cmd(argv):
            return 0
    except Exception:  # noqa: BLE001 - unreadable: the old behaviour
        pass
    if night:
        wait_for_night(_label(argv))
    return run(argv, priority=priority, lane=lane, night=night).returncode


if __name__ == "__main__":
    sys.exit(main())
