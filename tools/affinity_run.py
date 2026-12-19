"""Run a command on at most N logical CPUs (Windows process affinity, inherited by every child process).

usage: python tools/affinity_run.py <threads> -- <command ...>
Used by the data panel to cap game generation (32-thread generators then share N CPUs) without touching any
global setting; the exit code is the command's. On non-Windows systems the command runs unchanged.
"""
import ctypes
import os
import subprocess
import sys


def main(argv):
    if len(argv) < 3 or argv[1] != '--' or not argv[0].isdigit():
        sys.exit(__doc__)
    n = max(1, min(int(argv[0]), os.cpu_count() or 1))
    if os.name == 'nt':
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        ok = k.SetProcessAffinityMask(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.c_size_t((1 << n) - 1))
        if not ok:
            sys.exit(f'affinity_run: SetProcessAffinityMask failed for {n} CPUs')
    sys.exit(subprocess.call(argv[2:], stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))


if __name__ == '__main__':
    main(sys.argv[1:])
