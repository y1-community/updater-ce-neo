"""Text session entry used by ``launcher.py --tui``.

The AppImage, the tarball and the zip still open the window when no flag is
given. This module does not draw a menu of its own: it starts the Select
Software session in ``src.console.tui``, which is also what the lite payload
runs. PySide is not imported.
"""

from __future__ import annotations

import inspect
import os
import sys


def _run():
    try:
        from src.console.tui import run
    except ImportError:
        from console.tui import run
    return run


def _print_resume_summary() -> None:
    try:
        from src.console.session import load_session_handoff
    except ImportError:
        from console.session import load_session_handoff
    handoff = load_session_handoff()
    if not handoff:
        return
    parts = [p for p in (handoff.get("model"), handoff.get("software"), handoff.get("release_tag")) if p]
    summary = " / ".join(parts) or handoff.get("active_view") or "last view"
    reason = f" ({handoff['reason']})" if handoff.get("reason") else ""
    print(f"Resuming session{reason}: {summary}", flush=True)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv[1:])
    if "--help" in args or "-h" in args:
        print("Innioasis Updater text session")
        print("  updater-ce --tui              Select Software in the terminal")
        print("  updater-ce --tui --resume     Resume from the last GUI or CLI state")
        print("  updater-ce --tui --simulate   timed install and theme progress, no device")
        print("  updater-ce --cli              commands, no full-screen menu")
        print("The AppImage, tarball and zip still open the window when no flag is given.")
        return 0
    simulate = "--simulate" in args or os.environ.get("INNIOASIS_SIMULATE") == "1"
    refresh = "--refresh" in args
    resume = "--resume" in args or os.environ.get("INNIOASIS_RESUME") == "1"
    if resume:
        _print_resume_summary()
    run = _run()
    kwargs = {"refresh": refresh, "simulate": simulate}
    if resume and "resume" in inspect.signature(run).parameters:
        kwargs["resume"] = True
    return run(**kwargs)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
