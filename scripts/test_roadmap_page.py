#!/usr/bin/env python3
"""test_roadmap_page.py — the Roadmap page's parser and links (scripts/roadmap_page.py).

    python3 scripts/test_roadmap_page.py [--file <ROADMAP.md or ROADMAP.public.md>]

On a small roadmap in each layout: `#N` rows (and references in prose) link to the public issue
list, `Roadmap#N` to the old public list, `<Repo>#N` to Codeberg, the base URLs follow their
environment variables, a published copy gets the published wording; in the sprint layout the rows
directly under a wave and the Future themes are read; with --file, that file builds too.
Stdlib only, no network. Exit 0 when all pass.
"""

import argparse
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

SAMPLE = """# TAPPaaS Roadmap

## Wave 7 — enhance the stacks

New modules.

### G7.1 DevOps stack — Ease H · Risk M · released: 1 · open: 2

The devops stack, see Roadmap#3 and #415.

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| Roadmap#3 | Backlog board | M | L | in test |
| ✅ #415 | Image builds off GitHub | M | L | done |
| Community#36 | unifi-os auto-upgrade | L | L | open |

## Next release

<!-- next-release summary -->
<!-- /next-release summary -->

## Release 2.5 — staging 2026-11-24 · production 2026-12-04

Tag `v2.5`. What it delivered: things.

The rows below are what it carried, by the wave and group they came from.

### Wave 7 — enhance the stacks

#### G7.1 DevOps stack — Ease H · Risk M

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| ✅ #900 | Vikunja | M | L | released |
"""

SPRINT = """# TAPPaaS Roadmap

## Wave 1 — finish and fix (14–27 Dec) · open: 2

Finish what is in flight.

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| #1042 | Hardware drift | L | M | started |
| ✅ #1014 | NIC names pinned | – | – | |
| #1019 | docs build | – | – | |

## Wave 2 — access and identity (28 Dec – 10 Jan) · open: 1

The console and identity.

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| #600 | Second factor | M | M | |

## Future · open: 2

Everything not in a sprint wave, by theme.

### F.security Security foundations · open: 1

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| #926 | CrowdSec blocklist | L | L | |

### F.storage Storage · open: 1

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| #700 | Pools | M | M | |

## Release 2.7 — staging 2026-12-08 · production at the next boundary

Tag `v2.7`, cut into staging 2026-12-08 by a release-train boundary.

11 issues done.
"""

# A cut in the sprint layout: the release keeps the wave its rows came from as `### Wave N`, and
# rows from before the recast under `### Old wave N` and its `#### G` groups.
SPRINT_CUT = """# TAPPaaS Roadmap

## Wave 1 — finish and fix (14–27 Dec) · open: 1

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| #1042 | Hardware drift | M | M | |

## Release 2.8 — staging 2026-12-21 · production at the next boundary

Tag `v2.8`, cut into staging 2026-12-21 by a release-train boundary.

4 issues done across wave 1, wave 3, G4.6.

### Wave 1 — finish and fix (14–27 Dec)

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| ✅ #1079 | Health: warn when a node is too full | M | L | |
| ✅ #1050 | Console: node memory | – | – | |

### Wave 3 — updates, backup and disks (11–24 Jan)

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| ✅ #995 | update: a site build cache | M | M | |

### Old wave 4 — additive capabilities

#### G4.6 Backup operations & buddy health — Ease M · Risk M

The backup server's own housekeeping.

| # | Issue | Ease | Risk | Note |
|---|-------|:-:|:-:|------|
| ✅ #1029 | backup: off-site key copy | M | L | |
"""

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not detail else "\n     " + str(detail)[:400]))
    if not cond:
        fails.append(name)


def load(**env):
    for k in ("TAPPAAS_ROADMAP_PUBLIC_REPO", "TAPPAAS_ROADMAP_ARCHIVE_ORG", "TAPPAAS_ISSUES_REPO"):
        os.environ.pop(k, None)
    os.environ.update(env)
    import roadmap_page
    return importlib.reload(roadmap_page)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    a = ap.parse_args()

    rp = load()
    page = rp.build(SAMPLE, published=True)
    check("Roadmap#N links to the public list on forgejo.tappaas.org",
          '<a href="https://forgejo.tappaas.org/TAPPaaS/Roadmap/issues/3">Roadmap#3</a>' in page, page)
    check("#N links to the public issue list on forgejo.tappaas.org",
          '<a href="https://forgejo.tappaas.org/tappaas/issues/issues/415">#415</a>' in page
          and '<a href="https://forgejo.tappaas.org/tappaas/issues/issues/900">#900</a>' in page)
    check("<Repo>#N links to Codeberg's TAPPaaS/<Repo>",
          '<a href="https://codeberg.org/TAPPaaS/Community/issues/36">Community#36</a>' in page)
    check("references in prose are linked the same way",
          page.count("https://forgejo.tappaas.org/TAPPaaS/Roadmap/issues/3") >= 2)
    check("the published copy says so", "roadmap/ROADMAP.public.md in this repository" in page
          and "public issue list" in page and "ROADMAP.md in TAPPaaS/TAPPaaS" not in page)
    check("a release card links to its tag's page, which Codeberg has (it has no release pages)",
          '/src/tag/v' in page and '/releases/tag/' not in page, page)
    waves, _future, releases = rp.parse(SAMPLE)
    check("every row is read, whatever it cites", len(waves[0]["groups"][0]["issues"]) == 3
          and releases[0]["groups"][0]["issues"][0]["num"] == "900")

    page = rp.build(SPRINT, published=True)
    waves, future, releases = rp.parse(SPRINT)
    check("sprint layout: a wave's own rows are read",
          [i["num"] for i in waves[0]["issues"]] == ["1042", "1014", "1019"] and len(waves[1]["issues"]) == 1)
    check("sprint layout: the wave title drops its counts", waves[0]["title"] == "finish and fix (14–27 Dec)")
    check("sprint layout: the wave card counts its rows",
          '<span class="tap-rm__tag">2 open</span> <span class="tap-rm__tag">1 done for 2.8</span>' in page, page)
    check("sprint layout: Future is one card with its themes",
          future and [g["title"] for g in future["groups"]] == ["Security foundations", "Storage"]
          and "Security foundations; Storage" in page and "2 themes" in page and "F.security" not in page)
    check("a release still in staging names its tag without a link (the public repository has none yet)",
          '<span class="tap-rm__tag">v2.7</span> <span class="tap-rm__tag">in staging</span>' in page
          and "/src/tag/v2.7" not in page)

    cut = SPRINT_CUT
    _w, _f, rels = rp.parse(cut)
    page = rp.build(cut, published=True)
    check("a release's `### Wave N` rows are read, beside its old-wave groups",
          [(g["id"], [i["num"] for i in g["issues"]]) for g in rels[0]["groups"]]
          == [("Wave 1", ["1079", "1050"]), ("Wave 3", ["995"]), ("G4.6", ["1029"])]
          and "#1079" in page and "#995" in page and "#1029" in page, rels[0]["groups"])

    rp = load(TAPPAAS_ROADMAP_PUBLIC_REPO="https://forge.example/TAPPaaS/Roadmap/",
              TAPPAAS_ROADMAP_ARCHIVE_ORG="https://archive.example/TAPPaaS",
              TAPPAAS_ISSUES_REPO="https://forge.example/tappaas/issues/")
    page = rp.build(SAMPLE)
    check("the base URLs follow their environment variables",
          "https://forge.example/TAPPaaS/Roadmap/issues/3" in page
          and "https://archive.example/TAPPaaS/Community/issues/36" in page
          and "https://forge.example/tappaas/issues/issues/415" in page)
    check("ROADMAP.md keeps today's wording", "ROADMAP.md in TAPPaaS/TAPPaaS" in page
          and "The details live on Codeberg" in page)

    if a.file:
        rp = load()
        text = open(a.file, encoding="utf-8").read()
        try:
            page = rp.build(text, published=a.file.endswith(".public.md"))
            check("{} builds".format(os.path.basename(a.file)), "tap-rm" in page)
        except ValueError as e:
            check("{} builds".format(os.path.basename(a.file)), False, e)

    print("FAILED: {}".format(fails) if fails else "ALL PASSED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
