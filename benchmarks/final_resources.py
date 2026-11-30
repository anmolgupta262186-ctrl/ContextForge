"""Sample Linux counters for the disposable Neo4j server and local Ollama processes."""

import argparse
import json
import os
from pathlib import Path
from time import monotonic, sleep


def ollama_snapshot():
    processes = {}
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            name, fields = path.read_text().split("(", 1)[1].rsplit(")", 1)
        except (OSError, ValueError):
            continue
        pid = path.parent.name
        fields = fields.split()
        if len(fields) > 21:
            processes[pid] = (name, fields)
    servers = {pid for pid, (name, _) in processes.items() if name.startswith("ollama")}
    return {
        f"ollama/{pid}/{fields[19]}": {
            "name": name,
            "cpu_seconds": (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"),
            "rss_bytes": int(fields[21]) * os.sysconf("SC_PAGE_SIZE"),
        }
        for pid, (name, fields) in processes.items()
        if pid in servers or fields[1] in servers
    }


def sample(neo4j_pid, output, interval):
    server = Path(f"/proc/{neo4j_pid}")
    if output.exists():
        raise FileExistsError(output)
    with output.open("x", buffering=1) as stream:
        while True:
            try:
                stat = (server / "stat").read_text().rsplit(")", 1)[1].split()
                peak = next(int(line.split()[1]) for line in (server / "status").read_text().splitlines()
                            if line.startswith("VmHWM:"))
            except (OSError, StopIteration):
                return
            row = {
                "monotonic_seconds": monotonic(),
                "neo4j_lifetime_cpu_seconds": (int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK"),
                "neo4j_lifetime_peak_rss_kib": peak,
                "ollama": ollama_snapshot(),
            }
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")
            sleep(interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--neo4j-pid", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--interval", type=float, default=1)
    settings = parser.parse_args()
    sample(settings.neo4j_pid, settings.output, settings.interval)
