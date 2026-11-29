"""Read cumulative CPU time and resident pages for local Ollama processes on Linux."""

import os
from pathlib import Path


def ollama_processes():
    result = {}
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            stat = path.read_text()
            name, sep, fields = stat[stat.index("(") + 1 :].rpartition(")")
            if not sep or not name.startswith("ollama"):
                continue
            fields = fields.split()
            result[(path.parent.name, fields[19])] = {
                "cpu_seconds": (int(fields[11]) + int(fields[12]))
                / os.sysconf("SC_CLK_TCK"),
                "rss_bytes": int(fields[21]) * os.sysconf("SC_PAGE_SIZE"),
            }
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    return result
