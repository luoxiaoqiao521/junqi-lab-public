"""Launch P0b bridge jobs outside the Claude session (WMI; parent WmiPrvSE). usage: python tests/p0b/launch.py <name> <bridge args...>
Output: build/p0b/<name>.log. Runs with build/venv-dj python from the repo root."""
import subprocess
import sys

name, args = sys.argv[1], sys.argv[2:]
py = r"D:\junqi-lab\build\venv-dj\Scripts\python.exe"
cmd = f'cmd /c ""{py}" D:\\junqi-lab\\tests\\p0b\\bridge.py {" ".join(args)} > D:\\junqi-lab\\build\\p0b\\{name}.log 2>&1"'
r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", r"D:\junqi-lab\tools\launch_wmi.ps1",
                    "-Cmd", cmd, "-Dir", r"D:\junqi-lab"], capture_output=True, text=True)
print(name, r.stdout.strip(), r.stderr.strip()[-300:])
