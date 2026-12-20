#!/usr/bin/env python3
"""test_sync_source.py — the drift guard's report (scripts/sync-source.py).

    python3 scripts/test_sync_source.py

A file the site publishes that is gone from the source is named with its page, and with where a
file of that name now is (a move) or that there is none (a delete or rename). Stdlib only, no
network. Exit 0 when all pass.
"""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("sync_source", os.path.join(HERE, "sync-source.py"))
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

WANTED = {
    "src/foundation/tappaas-cicd/ADMIN-VPN.md": ("generated/admin-vpn.md", "Admin VPN"),
    "src/foundation/backup/BUDDY.md": ("generated/backup-buddy.md", "Backup Buddy"),
    "src/foundation/cluster/DESIGN.md": ("generated/design/cluster.md", "Cluster Design"),
}
PATHS = [
    "src/foundation/tappaas-cicd/manager/network-manager/ADMIN-VPN.md",  # moved
    "src/foundation/nodes/cluster/DESIGN.md",                            # moved, common name
    "src/foundation/network/DESIGN.md",
    "src/foundation/backup/DESIGN.md",
    "src/foundation/tappaas-cicd/DESIGN.md",
]


def main():
    report = sync.missing_report(sorted(WANTED), WANTED, PATHS)
    lines = report.splitlines()
    checks = [
        ("headline counts the files", lines[0].startswith("WS0 sync FAILED: 3 file(s)")),
        ("names the page", '"Backup Buddy", docs/generated/backup-buddy.md' in report),
        ("a move names the new path",
         "now at: src/foundation/tappaas-cicd/manager/network-manager/ADMIN-VPN.md" in report),
        ("a common name narrows to the same directory name",
         "now at: src/foundation/nodes/cluster/DESIGN.md" in report
         and "network/DESIGN.md" not in report),
        ("a delete says so", "no file of that name anywhere in the source" in report),
        ("ends with the fix", lines[-1].startswith("Fix: point ALLOW_LIST")),
    ]
    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print("{} {}".format("ok  " if ok else "FAIL", name))
    if failed:
        print(report)
        sys.exit(1)


if __name__ == "__main__":
    main()
