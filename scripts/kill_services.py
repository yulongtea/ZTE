#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TARGET_PORTS = (8000, 8080, 8081)
TERM_TIMEOUT_S = 4.0
KILL_TIMEOUT_S = 2.0

CMD_PATTERNS = (
    "python main.py",
    "/main.py",
    "frontend_proxy_server.py",
    "uvicorn app.main:app",
    "spring-boot:run",
    "elderly-care-agent",
    "ElderlyCareAgentApplication",
    str(ROOT / "algorithm" / "java"),
    str(ROOT / "algorithm" / "python"),
    str(ROOT / "frontend_proxy_server.py"),
)


@dataclass(frozen=True)
class ProcInfo:
    pid: int
    ppid: int
    stat: str
    args: str


def _run(cmd: list[str]) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return ""
    return proc.stdout.strip()


def _list_processes() -> dict[int, ProcInfo]:
    output = _run(["ps", "-eo", "pid=,ppid=,stat=,args="])
    processes: dict[int, ProcInfo] = {}
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
        except ValueError:
            continue
        processes[pid] = ProcInfo(pid=pid, ppid=ppid, stat=parts[2], args=parts[3])
    return processes


def _cmd_matches(proc: ProcInfo) -> bool:
    return any(pattern in proc.args for pattern in CMD_PATTERNS)


def _collect_lineage(pid: int, processes: dict[int, ProcInfo]) -> set[int]:
    lineage: set[int] = set()
    current = int(pid)
    while current > 1 and current not in lineage:
        lineage.add(current)
        proc = processes.get(current)
        if proc is None:
            break
        current = int(proc.ppid)
    return lineage


def _pids_by_port() -> set[int]:
    found: set[int] = set()
    for port in TARGET_PORTS:
        for cmd in (
            ["lsof", "-nP", "-t", f"-iTCP:{port}"],
            ["fuser", "-n", "tcp", str(port)],
        ):
            output = _run(cmd)
            if not output:
                continue
            for token in output.replace("\n", " ").split():
                token = token.strip()
                if token.endswith(":"):
                    token = token[:-1]
                if token.isdigit():
                    found.add(int(token))
    return found


def _seed_pids(processes: dict[int, ProcInfo], *, protected_pids: set[int] | None = None) -> set[int]:
    protected = set(protected_pids or set())
    seeds = _pids_by_port()
    seeds.difference_update(protected)
    for pid, proc in processes.items():
        if pid in protected:
            continue
        if _cmd_matches(proc):
            seeds.add(pid)
    return seeds


def _collect_descendants(
    seed_pids: set[int],
    processes: dict[int, ProcInfo],
    *,
    protected_pids: set[int] | None = None,
) -> set[int]:
    protected = set(protected_pids or set())
    selected = set(seed_pids)
    changed = True
    while changed:
        changed = False
        for pid, proc in processes.items():
            if pid in selected:
                continue
            if pid in protected:
                continue
            if proc.ppid in selected:
                selected.add(pid)
                changed = True
    selected.difference_update(protected)
    return selected


def _depth(pid: int, processes: dict[int, ProcInfo]) -> int:
    depth = 0
    seen: set[int] = set()
    current = pid
    while current in processes and current not in seen:
        seen.add(current)
        parent = processes[current].ppid
        if parent <= 1:
            break
        depth += 1
        current = parent
    return depth


def _signal_pids(pids: list[int], sig: int, dry_run: bool) -> None:
    for pid in pids:
        if dry_run:
            print(f"[dry-run] signal {sig} -> {pid}")
            continue
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass
        except PermissionError as exc:
            print(f"[warn] cannot signal {pid}: {exc}")


def _alive_pids(pids: set[int]) -> set[int]:
    alive: set[int] = set()
    for pid in pids:
        if Path("/proc") .joinpath(str(pid)).exists():
            alive.add(pid)
    return alive


def _wait_until_cleared(pids: set[int], timeout_s: float) -> set[int]:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        alive = _alive_pids(pids)
        if not alive:
            return set()
        time.sleep(0.2)
    return _alive_pids(pids)


def _format_proc(pid: int, processes: dict[int, ProcInfo]) -> str:
    proc = processes.get(pid)
    if not proc:
        return f"{pid:<8} <exited>"
    return f"{pid:<8} ppid={proc.ppid:<8} stat={proc.stat:<6} {proc.args}"


def _report(title: str, pids: list[int], processes: dict[int, ProcInfo]) -> None:
    print(title)
    if not pids:
        print("  (none)")
        return
    for pid in pids:
        print("  " + _format_proc(pid, processes))


def kill_services(dry_run: bool = False, *, protected_pids: set[int] | None = None) -> int:
    processes = _list_processes()
    protected = set(protected_pids or set())
    for pid in list(protected):
        protected.update(_collect_lineage(pid, processes))

    seeds = _seed_pids(processes, protected_pids=protected)
    targets = _collect_descendants(seeds, processes, protected_pids=protected)
    ordered = sorted(targets, key=lambda pid: (_depth(pid, processes), pid), reverse=True)

    print(f"Project root: {ROOT}")
    _report("Matched processes:", ordered, processes)

    if not ordered:
        print("No matching service processes found.")
        return 0

    if dry_run:
        _signal_pids(ordered, signal.SIGTERM, dry_run=True)
        print("Dry run complete.")
        return 0

    _signal_pids(ordered, signal.SIGTERM, dry_run)
    remaining = _wait_until_cleared(set(ordered), TERM_TIMEOUT_S)

    if remaining:
        remaining_ordered = sorted(remaining, key=lambda pid: (_depth(pid, processes), pid), reverse=True)
        _report("Still alive after SIGTERM:", remaining_ordered, _list_processes())
        _signal_pids(remaining_ordered, signal.SIGKILL, dry_run)
        remaining = _wait_until_cleared(remaining, KILL_TIMEOUT_S)

    refreshed = _list_processes()
    refreshed_protected = set()
    for pid in protected:
        refreshed_protected.update(_collect_lineage(pid, refreshed))
    post_seeds = _seed_pids(refreshed, protected_pids=refreshed_protected)
    post_targets = _collect_descendants(post_seeds, refreshed, protected_pids=refreshed_protected)
    leftovers = sorted(post_targets, key=lambda pid: (_depth(pid, refreshed), pid), reverse=True)

    if leftovers:
        _report("Uncleared processes after SIGKILL:", leftovers, refreshed)
        d_state = [pid for pid in leftovers if "D" in refreshed.get(pid, ProcInfo(pid, 0, "", "")).stat]
        if d_state:
            print("")
            print("Processes in D state were detected. These are usually blocked in kernel I/O and may survive kill -9.")
            print("A machine reboot is typically required to clear them fully.")
        return 1

    print("All matched services were cleared.")
    return 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Aggressively kill zte_project local service processes.")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be killed without sending signals.")
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    sys.exit(kill_services(dry_run=args.dry_run))
