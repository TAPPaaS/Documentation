#!/usr/bin/env python3
"""test_lazysite_aliases.py — section addresses without the slash redirect (scripts/lazysite-site.py).

    python3 scripts/test_lazysite_aliases.py

/install (no page of its own) must answer 301 to /install/: lazysite reads that from
lazysite/aliases.json, which the site build writes for every <section>/index.md.
Stdlib only (plus what lazysite-site.py imports), no network. Exit 0 when all pass.
"""

import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lazysite_site", os.path.join(HERE, "lazysite-site.py"))
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)

fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


pages = {"index.md", "install/index.md", "install/hetzner.md", "a/b/index.md", "about.md"}
m = site.section_aliases(pages)
check("/install -> /install/", m.get("/install") == "/install/")
check("nested section /a/b -> /a/b/", m.get("/a/b") == "/a/b/")
check("home page gets no alias", "" not in m and "/" not in m)
check("plain pages get no alias", "/about" not in m and "/install/hetzner" not in m)
check("only sections", len(m) == 2)

with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "lazysite"))
    site.write_aliases(d, pages)
    with open(os.path.join(d, "lazysite", "aliases.json"), encoding="utf-8") as fh:
        check("aliases.json written as lazysite reads it", json.load(fh) == m)

real = set()
docs = os.path.join(os.path.dirname(HERE), "docs")
for root, _, files in os.walk(docs):
    real |= {os.path.relpath(os.path.join(root, f), docs).replace(os.sep, "/") for f in files if f.endswith(".md")}
check("this site's /install is covered", site.section_aliases(real).get("/install") == "/install/"
      or "install/index.md" not in real)

sys.exit(1 if fails else 0)
