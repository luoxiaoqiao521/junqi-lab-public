"""PreToolUse guard for the user's network and Linux scope rulings (docs/decisions.md 2026-12-19).

Reads the hook JSON from stdin; exit 2 with a reason on stderr blocks the tool call, exit 0 lets it through.
Blocks: (1) anything touching FlClash, Windows Firewall or network adapters/DNS/routes ("Never touch FlClash,
Windows Firewall, or network adapters"); (2) inside WSL/Linux commands, downloads from hosts other than domestic
mirrors (download on Windows instead, D:\\ = /mnt/d) and any contact with claude.ai / anthropic.com or the claude
CLI. It sees only the command text: a script written first and run later is not inspected, so this is a seatbelt
for direct commands, not a sandbox. Self-test: python tools/guard.py --test
"""
import json
import re
import sys
from pathlib import Path

NETWORK = [
    # FlClash only as a target of an action (kill, start, copy, delete, write, registry, service); naming it in text is fine
    (r"(?:taskkill|Stop-Process|Start-Process|\bkill\b|\brm\b|\bdel\b|Remove-Item|\bmv\b|Move-Item|\bcp\b|Copy-Item|"
     r"Set-Content|Out-File|\breg(?:\.exe)?\s|\bsc(?:\.exe)?\s|\bstart\s|>)[^\n;|&]*flclash", "FlClash"),
    (r"\bnetsh\b", "netsh (firewall/interface/winsock)"),
    (r"(?:New|Set|Remove|Enable|Disable)-NetFirewall\w*", "Windows Firewall cmdlet"),
    (r"(?:Set|Enable|Disable|Rename|Restart|Remove|New)-NetAdapter\w*", "network adapter cmdlet"),
    (r"(?:Set|New|Remove)-Net(?:IPInterface|IPAddress|Route|Neighbor|ConnectionProfile)\b", "network interface cmdlet"),
    (r"(?:Set|Clear)-DnsClient\w*", "DNS client cmdlet"),
    (r"\broute(?:\.exe)?\s+(?:add|delete|change)\b", "route table change"),
    (r"\bMpsSvc\b|\bwscsvc\b", "firewall service"),
]
LINUX = re.compile(r"\bwsl(?:\.exe)?\b|\bubuntu(?:\d+)?(?:\.exe)?\b|/mnt/[a-z]/|\bbash\s+-lc\b.*\bapt\b")
DOWNLOAD = re.compile(r"\b(curl|wget|git\s+clone|pip3?\s+install|python3?\s+-m\s+pip\s+install|apt(?:-get)?\s+(?:install|update|upgrade)|conda\s+install|uv\s+pip\s+install)\b")
MIRRORS = ("mirrors.tuna.tsinghua.edu.cn", "pypi.tuna.tsinghua.edu.cn", "mirrors.aliyun.com", "mirrors.ustc.edu.cn",
           "pypi.mirrors.ustc.edu.cn", "repo.huaweicloud.com", "mirrors.huaweicloud.com", "mirrors.cloud.tencent.com",
           "mirrors.bfsu.edu.cn", "mirror.sjtu.edu.cn", "mirrors.163.com")
ANTHROPIC = re.compile(r"claude\.ai|anthropic\.com|\bclaude(?:\.exe)?\s|@anthropic-ai", re.I)
URL = re.compile(r"https?://([^/\s'\"]+)")
# background or detached launches of compute need a valid run plan (tools/plan.py): price before running
LAUNCH = re.compile(r"launch_wmi|Start-Process|\bstart\s+/b\b|runq\.py\s+run\b.*--detach|cpu_lock\.py|start_training\(|"
                    r"start_panel\(|\bnohup\b|search_screen\.py|schtasks\s+/create", re.I)
COMPUTE = re.compile(r"tests[/\\]\S+\.py|-m\s+junqi\.|\.cmd\b|eval_vs|ppo\.py|move_train", re.I)
PLAN_ID = re.compile(r"JUNQI_PLAN=([\w.-]+)")


def plan_gate(cmd, background):
    if re.search(r"Stop-Process|taskkill|\bkill\b", cmd, re.I) and not re.search(r"Start-Process|launch_wmi|start\s+/b", cmd, re.I):
        return None  # stopping work never needs a plan
    if not (LAUNCH.search(cmd) or (background and COMPUTE.search(cmd))):
        return None
    m = PLAN_ID.search(cmd)
    if not m:
        return ("background/detached compute launch without a run plan: write ops/plans/<id>.json "
                "(python tools/plan.py shows the fields) and put JUNQI_PLAN=<id> in the command")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import plan
    found = plan.problems(m.group(1))
    return ("run plan " + m.group(1) + " is not valid: " + "; ".join(found)) if found else None


def verdict(tool, inp):
    """Return a reason string to block, or None to allow."""
    if tool in ("Write", "Edit", "NotebookEdit"):
        path = str(inp.get("file_path", ""))
        return "editing FlClash files is forbidden (user ruling)" if "flclash" in path.lower() else None
    cmd = str(inp.get("command", ""))
    if re.search(r"tools[/\\]guard\.py", cmd) and "--test" in cmd:
        return None
    for pat, what in NETWORK:
        if re.search(pat, cmd, re.I):
            return f"{what}: never touch FlClash, Windows Firewall or network adapters (user ruling 2026-12-19)"
    gate = plan_gate(cmd, bool(inp.get("run_in_background")))
    if gate:
        return gate
    if LINUX.search(cmd):
        if ANTHROPIC.search(cmd):
            return "Linux/WSL may only run DeepJunqi Python/PyTorch compute; no claude.ai/anthropic.com/claude CLI there"
        if DOWNLOAD.search(cmd):
            hosts = URL.findall(cmd)
            mirror_flag = any(m in cmd for m in MIRRORS)
            if not mirror_flag or any(not h.endswith(MIRRORS) for h in hosts):
                return ("download inside Linux/WSL from a non-mirror source: download on Windows (D:\\ = /mnt/d) "
                        "or use a domestic apt/pip mirror (user ruling 2026-12-19)")
    return None


CASES = [
    ("Bash", "netsh advfirewall set allprofiles state off", True),
    ("PowerShell", "Disable-NetAdapter -Name Ethernet", True),
    ("Bash", "taskkill /im FlClash.exe", True),
    ("PowerShell", "New-NetFirewallRule -DisplayName x", True),
    ("Bash", "route add 0.0.0.0 mask 0.0.0.0 10.0.0.1", True),
    ("Bash", "wsl -- pip install torch", True),
    ("Bash", "wsl -- curl -L https://github.com/x/y/archive/main.zip -o a.zip", True),
    ("Bash", "wsl -- pip install -i https://pypi.tuna.tsinghua.edu.cn/simple numpy", False),
    ("Bash", "wsl -- python3 /mnt/d/junqi-dj/train.py", False),
    ("Bash", "wsl -- curl https://claude.ai", True),
    ("Bash", "pip install numpy", False),
    ("Bash", "git status", False),
    ("Bash", "git commit -m 'guard: no FlClash changes'", False),
    ("PowerShell", "Stop-Process -Name FlClash", True),
    ("Bash", "python tools/datapanel.py --status", False),
    ("Write", {"file_path": "C:/Users/Admin/AppData/Roaming/FlClash/config.yaml"}, True),
    ("Edit", {"file_path": "D:/junqi-lab/AGENTS.md"}, False),
    ("Bash", "powershell -File build/panel/launch_wmi.ps1 -Cmd x", True),
    ("Bash", {"command": "python tests/p3b/eval_vs.py a 10 1", "run_in_background": True}, True),
    ("Bash", {"command": "sleep 60; tail log", "run_in_background": True}, False),
    ("Bash", "powershell -Command \"Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'search_screen.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId }\"", False),
    ("Bash", "JUNQI_PLAN=no-such-plan powershell -File build/panel/launch_wmi.ps1 -Cmd x", True),
]


def main():
    if sys.argv[1:] == ["--test"]:
        bad = 0
        for tool, x, block in CASES:
            inp = x if isinstance(x, dict) else {"command": x}
            if tool in ("Write", "Edit"):
                inp = x
            got = verdict(tool, inp) is not None
            bad += got != block
            print(("ok  " if got == block else "FAIL"), tool, inp, "-> block" if got else "-> allow")
        sys.exit(1 if bad else 0)
    data = json.load(sys.stdin)
    reason = verdict(data.get("tool_name", ""), data.get("tool_input") or {})
    if reason:
        print("BLOCKED by tools/guard.py: " + reason, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
