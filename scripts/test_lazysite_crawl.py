#!/usr/bin/env python3
"""test_lazysite_crawl.py — robots.txt and sitemap.xml (scripts/lazysite-site.py).

    python3 scripts/test_lazysite_crawl.py

The build writes both as lazysite registry templates and fails when either is missing,
lacks a page, or sits at the site root (where lazysite would answer 404).
Stdlib only (plus what lazysite-site.py imports), no network. Exit 0 when all pass.
"""

import importlib.util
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


URL = "https://example.test"
urls = ["/", "/install/", "/generated/src/foundation/README", "/a&b"]

with tempfile.TemporaryDirectory() as d:
    check("missing files fail the check", len(site.check_crawl_files(d, urls, URL)) == 2)
    site.write_crawl_files(d, urls, URL)
    rdir = site.registry_dir(d)
    robots = open(os.path.join(rdir, "robots.txt.tt")).read()
    sitemap = open(os.path.join(rdir, "sitemap.xml.tt")).read()
    check("robots.txt allows everything", "User-agent: *\nAllow: /\n" in robots and "Disallow: /" not in robots)
    check("robots.txt names the sitemap", "Sitemap: https://example.test/sitemap.xml" in robots)
    check("sitemap lists the generated pages", "<loc>https://example.test/generated/src/foundation/README</loc>" in sitemap)
    check("sitemap escapes &", "/a&amp;b</loc>" in sitemap)
    check("sitemap lists each page once", sitemap.count("<url>") == 4)
    check("a complete build passes", site.check_crawl_files(d, urls, URL) == [])
    check("a page missing from the sitemap fails",
          any("lacks 1" in e for e in site.check_crawl_files(d, urls + ["/new"], URL)))
    open(os.path.join(d, "robots.txt"), "w").write("x")
    check("a robots.txt at the site root fails",
          any("site root" in e for e in site.check_crawl_files(d, urls, URL)))
    os.remove(os.path.join(d, "robots.txt"))
    os.remove(os.path.join(rdir, "sitemap.xml.tt"))
    check("a missing sitemap fails", any("sitemap.xml is missing" in e for e in site.check_crawl_files(d, urls, URL)))

sys.exit(1 if fails else 0)
