#!/usr/bin/env python3
"""test_lazysite_map.py — the information map's tree (scripts/lazysite-site.py, map.yml).

    python3 scripts/test_lazysite_map.py

A topic's address is its labels as a path, a link takes the page's title, and a
link to a page the site does not have is an error. The repository's own map.yml
must be well formed. Stdlib only (plus what lazysite-site.py imports), no network.
"""

import importlib.util
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lazysite_site", os.path.join(HERE, "lazysite-site.py"))
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)

fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


titles = {"/a": "Page A", "/b/": "Section B"}
src = {"label": "Root", "children": [
    {"label": "Net & Zones", "links": ["/a#x", {"label": "Out", "url": "https://example.org"}],
     "side": "left", "qualities": ["private"], "action": {"label": "Go", "url": "/b/"},
     "children": [{"label": "IPv6", "status": "planned"}, {"label": "Rules", "qualities": ["trusted", "nope"]}]},
    {"label": "Bad", "links": ["/missing", "https://example.org"], "children": [{"label": "Twin"}, {"label": "Twin"}]},
]}
errors = []
tree = site.map_tree(src, titles, errors=errors, qualities={"private", "trusted"})
net = tree["children"][0]
check("the root has the empty address", tree["id"] == "")
check("a topic's address is its labels as a path", net["id"] == "net-zones" and net["children"][0]["id"] == "net-zones/ipv6")
check("a page link takes the page's title and keeps its anchor", net["links"][0] == {"label": "Page A", "url": "/a#x"})
check("an outside link keeps its label", net["links"][1]["label"] == "Out")
check("planned is carried", net["children"][0]["status"] == "planned")
check("a topic serves the qualities of the topic above it", net["children"][0]["q"] == ["private"] and "qe" not in net["children"][0])
check("or the ones it names itself", net["children"][1]["q"][0] == "trusted" and net["children"][1]["qe"])
check("an unknown quality is an error", any("'nope' is not one of the qualities" in e for e in errors))
check("a top branch can be drawn left", net["side"] == "left")
check("an action is a link", net["action"] == {"label": "Go", "url": "/b/"})
check("a link to a missing page is an error", any("no page at /missing" in e for e in errors))
check("an outside link without a label is an error", any("needs a label" in e for e in errors))
check("two topics with one address is an error", any("share the address" in e for e in errors))

with open(os.path.join(site.ROOT, "map.yml"), encoding="utf-8") as fh:
    own = yaml.safe_load(fh)["map"]
errors = []
site.map_tree(own, {}, errors=errors, qualities={q["id"] for q in yaml.safe_load(open(os.path.join(site.ROOT, "map.yml"), encoding="utf-8"))["qualities"]})
check("map.yml: only missing-page errors without a site", all("no page at" in e for e in errors))

print("ALL PASSED" if not fails else "{} FAILED".format(fails))
sys.exit(1 if fails else 0)
