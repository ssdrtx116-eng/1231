import re
import subprocess


def _tasklist_pids():
    try:
        out = subprocess.run(
            ['tasklist', '/FO', 'CSV', '/NH'],
            capture_output=True, text=True, timeout=10,
        ).stdout
    except Exception:
        return set()
    pids = set()
    for line in out.splitlines():
        parts = [p.strip().strip('"') for p in line.strip('"\n').split('","')]
        if len(parts) >= 2 and parts[0].lower() in ('javaw.exe', 'java.exe', 'minecraft.exe'):
            pids.add(parts[1])
    return pids


def find_lan_port():
    try:
        out = subprocess.run(
            ['netstat', '-ano'], capture_output=True, text=True, timeout=10
        ).stdout
    except Exception:
        return None
    port_pids = []
    for line in out.splitlines():
        line = line.strip()
        if not line.upper().startswith('TCP'):
            continue
        if 'LISTENING' not in line.upper():
            continue
        parts = line.split()
        if len(parts) < 5:
            continue
        m = re.search(r'[:\[](\d+)$', parts[1])
        if m:
            port_pids.append((int(m.group(1)), parts[4]))
    java = _tasklist_pids()
    for port, pid in port_pids:
        if port == 25565 and pid != '4':
            return port
    for port, pid in port_pids:
        if pid in java:
            return port
    return None