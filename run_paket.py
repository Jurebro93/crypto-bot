"""The graduation data set: night starter and build child (paket/gradnja.py; 21.12.2026).

  python3 run_paket.py gradi         the scheduler's nightly call: a tiny starter (standard library + ops.heavy). It
                                     ends at once (exit 0, nothing written) unless ALL hold: the switch PAKET_GRADI is
                                     on, a build is due (none yet, or newer data AND the last build 6 days old), and it
                                     is night (ops.heavy, 01-06 Zagreb). Then it runs the build as a child under the
                                     heavy lane a with night=True: one heavy job at a time, and a lock won after the
                                     night window does not start (the next night tries again).
  python3 run_paket.py gradi sada    the same, skipping only the "due" test: never the switch, the lock or the night.
  python3 run_paket.py izradi        the build itself (the child). Not for the scheduler.

No network, no paid call. The tracker's modules are imported only in the child.
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)


def gradi(sada=False):
    from ops import heavy
    from paket import gradnja as G
    if not G.gradi_on():
        return 0
    if not sada and not G.due():
        return 0
    if not heavy.night_now():
        return 0
    r = heavy.run([sys.executable, os.path.join(ROOT, "run_paket.py"), "izradi"], lane="a", night=True, cwd=ROOT)
    return r.returncode if r is not None else 0


def izradi():
    from paket import gradnja as G
    if not G.gradi_on():
        return 0
    try:
        G.build()
    except Exception as e:  # noqa: BLE001 - the previous version stays; one line, never an address
        print(f"paket: izrada nije uspjela, ostaje prethodna verzija: {type(e).__name__}: {e}"[:300], file=sys.stderr,
              flush=True)
        return 1
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["gradi"] and argv[1:] in ([], ["sada"]):
        return gradi(sada=argv[1:] == ["sada"])
    if argv == ["izradi"]:
        return izradi()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
