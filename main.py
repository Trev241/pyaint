"""Convenience launcher for ``python main.py``.

The canonical entry point is ``pyaint.__main__`` (``python -m pyaint``).

On Windows, double-clicking this file opens a console window that belongs to
Pyaint alone. In that case the app is re-launched under ``pythonw.exe`` and
this process exits, so the console disappears. Started from an existing
terminal the console is kept, because that terminal owns it and shows the log.
Set ``PYAINT_CONSOLE=1`` to keep the console either way.
"""

import os
import subprocess
import sys


def _relaunch_without_console() -> None:
    """Replace our own Explorer-spawned console with a windowless process."""
    if os.name != "nt" or os.environ.get("PYAINT_CONSOLE"):
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handles = (ctypes.c_uint * 8)()
        attached = kernel32.GetConsoleProcessList(handles, 8)
    except Exception:
        return
    # 1 means this process is the only one using the console: Explorer created
    # it for us. 0 means there is no console, and 2+ means a shell shares it.
    if attached != 1:
        return
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        return
    # DETACHED_PROCESS keeps the child off this console, so closing it here does
    # not take the app down with it (and no stray console window is created).
    detached = 0x00000008
    subprocess.Popen(
        [pythonw, os.path.abspath(sys.argv[0])] + sys.argv[1:],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=detached,
    )
    sys.exit(0)


_relaunch_without_console()

from pyaint.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main()
