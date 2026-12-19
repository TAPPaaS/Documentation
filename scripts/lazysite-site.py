#!/usr/bin/env python3
"""Spike: turn the MkDocs source tree into a lazysite site (TAPPaaS docs on lazysite).

Run after scripts/sync-source.py (which fills docs/generated, docs/stacks, the
SUMMARY.md files and the roadmap page). Writes a lazysite content tree to OUT:

  - every docs/**/*.md as a lazysite page at the same path (a/b.md -> /a/b,
    a/index.md -> /a/), front matter reduced to `title:`;
  - the Markdown normalised for Text::MultiMarkdown, lazysite's renderer:
      relative .md links -> the page's clean URL; images -> site-absolute;
      a GitHub-style anchor on every heading; a blank line before a list that
      follows a paragraph; `\\|` in a table cell -> &#124;; task lists -> ☐/☑;
      bare URLs -> <url>; MkDocs admonitions -> `::: note` boxes; Material
      icons and attribute lists removed;
  - assets/tappaas/nav.json (the whole navigation tree, from nav.yml
    and the SUMMARY.md files) and assets/tappaas/search.json (full text);
  - assets/tappaas/map.json (the information map at /map, from map.yml);
  - the layout under lazysite/ (copied from lazysite-layout/);
  - robots.txt and sitemap.xml (every page), as lazysite registry templates
    under lazysite/templates/registries/; the build fails if either is missing.

Usage: python3 scripts/lazysite-site.py OUT
"""

import hashlib
import json
import os
import posixpath
import re
import shutil
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
LAYOUT_SRC = os.path.join(ROOT, "lazysite-layout")
SKIP_DIRS = {"includes", "javascripts", "stylesheets"}
ASSET_EXT = {".png", ".svg", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf"}

STATS = {k: 0 for k in ("pages", "links_rewritten", "links_unresolved", "anchors", "list_blank",
                        "pipes", "tasks", "table_blank", "after_table", "bare_urls", "admonitions", "icons", "attr_lists",
                        "kroki_fences", "kroki_rendered", "mermaid_fences")}
UNRESOLVED = []


# ---------------------------------------------------------------- URLs

def page_url(rel):
    """docs-relative .md path -> the URL lazysite serves it at."""
    rel = rel[:-3]
    if rel == "index":
        return "/"
    if rel.endswith("/index"):
        return "/" + rel[: -len("index")]
    return "/" + rel


# ---------------------------------------------------------------- slugs

def slugify(text, seen):
    """GitHub/MkDocs-style heading id: lower case, punctuation dropped, spaces -> '-'."""
    t = re.sub(r"<[^>]+>", "", text)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)   # link text only
    t = t.replace("`", "").lower().strip()
    t = re.sub(r"[^\w\- ]", "", t)
    t = re.sub(r" ", "-", t)
    base, n = t, 1
    while t in seen:
        t = "{}_{}".format(base, n)
        n += 1
    seen.add(t)
    return t


# ---------------------------------------------------------------- normalise

LINK_RE = re.compile(r"(!?)\[((?:[^\[\]]|\[[^\]]*\])*)\]\(\s*(?:<([^>]+)>|([^)\s]+))((?:\s+\"[^\"]*\")?)\s*\)")
LIST_RE = re.compile(r"^\s{0,3}([-*+]|\d+[.)])\s")
TASK_RE = re.compile(r"^(\s*[-*+]\s)\[([ xX])\]\s")
BARE_URL_RE = re.compile(r"(?<![(<\[\"'=`])\bhttps?://[^\s)<>`\]]+[^\s)<>`\].,;:!?'\"]")
ICON_RE = re.compile(r":(?:material|fontawesome|octicons|simple)-[a-z0-9-]+:(?:\{[^}]*\})?")
ATTR_RE = re.compile(r"\{:?\s*(?:[.#][\w-]+\s*|[\w-]+=\"[^\"]*\"\s*)+\}")
CODE_SPAN_RE = re.compile(r"(`+).+?\1")


def outside_code(line, fn):
    """Apply fn to the parts of a line that are not code spans."""
    out, last = [], 0
    for m in CODE_SPAN_RE.finditer(line):
        out.append(fn(line[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(fn(line[last:]))
    return "".join(out)


def rewrite_link(m, page_rel, pages):
    bang, text, angled, plain, title = m.groups()
    target = angled or plain
    if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith(("#", "/")):
        return m.group(0)
    path, _, frag = target.partition("#")
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(page_rel), path))
    if bang or os.path.splitext(path)[1].lower() in ASSET_EXT:
        return "{}[{}](/{}{})".format(bang, text, resolved, title)
    if resolved.endswith("/"):
        resolved += "index.md"
    if not resolved.endswith(".md") and resolved + "/index.md" in pages:
        resolved += "/index.md"
    if resolved in pages:
        STATS["links_rewritten"] += 1
        return "[{}]({}{}{})".format(text, page_url(resolved), "#" + frag if frag else "", title)
    STATS["links_unresolved"] += 1
    UNRESOLVED.append((page_rel, target))
    return m.group(0)


def normalise(body, page_rel, pages):
    lines = body.split("\n")
    out, fence, seen, prev, in_list = [], None, set(), "", False
    i = 0
    while i < len(lines):
        line = lines[i]
        fm = re.match(r"^\s*(```+|~~~+)\s*([\w-]*)", line)
        if fence:
            if fm and fm.group(1)[0] == fence[0] and len(fm.group(1)) >= len(fence):
                fence = None
            out.append(line)
            i += 1
            continue
        if fm:
            fence = fm.group(1)
            lang = fm.group(2)
            if lang == "mermaid":
                STATS["mermaid_fences"] += 1
            elif lang.startswith("kroki") or lang in KROKI_TYPES:
                STATS["kroki_fences"] += 1
                body_lines, j = [], i + 1
                while j < len(lines) and not re.match(r"^\s*" + re.escape(fence) + r"\s*$", lines[j]):
                    body_lines.append(lines[j])
                    j += 1
                img = kroki_svg(lang[len("kroki-"):] if lang.startswith("kroki-") else lang, "\n".join(body_lines))
                if img:
                    STATS["kroki_rendered"] += 1
                    out += ["", "![diagram]({})".format(img), ""]
                    fence, prev, i = None, "", j + 1
                    continue
            if prev.strip() and not prev.startswith((" ", "\t")):
                out.append("")
            out.append(line)
            prev = line
            i += 1
            continue

        # MkDocs admonition: !!! type "Title" + 4-space indented body
        am = re.match(r'^(!!!|\?\?\?\+?)\s+(\w+)(?:\s+"([^"]*)")?\s*$', line)
        if am:
            STATS["admonitions"] += 1
            kind, title = am.group(2), am.group(3)
            block = []
            i += 1
            while i < len(lines) and (lines[i].startswith("    ") or not lines[i].strip()):
                block.append(lines[i][4:] if lines[i].startswith("    ") else "")
                i += 1
            while block and not block[-1].strip():
                block.pop()
            out += ["", "::: admonition-" + kind.lower()]
            if title:
                out += ["**{}**".format(title), ""]
            out += [normalise_inline(b, page_rel, pages) for b in block]
            out += [":::", ""]
            prev = ""
            continue

        # headings: GitHub-style anchor
        hm = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if hm:
            slug = slugify(hm.group(2), seen)
            STATS["anchors"] += 1
            text = normalise_inline(hm.group(2), page_rel, pages)
            line = '{} <a id="{}"></a>{}'.format(hm.group(1), slug, text)
            out.append(line)
            prev = line
            i += 1
            continue

        # MultiMarkdown takes the blank line after a table into the table, so what
        # follows a table (a list, above all) needs two
        if prev.lstrip().startswith("|") and not line.lstrip().startswith("|"):
            out += [""] if not line.strip() else ["", ""]
            STATS["after_table"] += 1

        # a list straight after a paragraph line or a table needs a blank line; so
        # does one after an indented line that continues a paragraph, not a list
        if LIST_RE.match(line) and prev.strip() and not LIST_RE.match(prev) \
                and (not prev.startswith((" ", "\t", "#", "<", ">", ":::")) or (prev[:1] in " \t" and not in_list)):
            out.append("")
            STATS["list_blank"] += 1
        if LIST_RE.match(line):
            in_list = True
        elif not line.strip() or not line.startswith((" ", "\t")):
            in_list = False

        # a table straight after a paragraph line needs a blank line
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if line.lstrip().startswith("|") and re.match(r"^\s*\|?\s*:?-{2,}", nxt) \
                and prev.strip() and not prev.lstrip().startswith("|"):
            out.append("")
            STATS["table_blank"] += 1

        tm = TASK_RE.match(line)
        if tm:
            STATS["tasks"] += 1
            line = tm.group(1) + ("☑ " if tm.group(2) in "xX" else "☐ ") + line[tm.end():]

        if line.lstrip().startswith("|") and "\\|" in line:
            STATS["pipes"] += line.count("\\|")
            line = line.replace("\\|", "&#124;")

        line = normalise_inline(line, page_rel, pages)
        out.append(line)
        prev = line
        i += 1
    return "\n".join(out)


def normalise_inline(line, page_rel, pages):
    # links first, on the whole line (their text may hold a code span), but not a
    # link that sits inside a code span
    spans = [m.span() for m in CODE_SPAN_RE.finditer(line)]

    def link(m):
        if any(a <= m.start() < b for a, b in spans):
            return m.group(0)
        return rewrite_link(m, page_rel, pages)
    line = LINK_RE.sub(link, line)

    def fix(seg):
        n = len(ICON_RE.findall(seg))
        if n:
            STATS["icons"] += n
            seg = ICON_RE.sub("", seg)
        n = len(ATTR_RE.findall(seg))
        if n:
            STATS["attr_lists"] += n
            seg = ATTR_RE.sub("", seg)

        def bare(m):
            STATS["bare_urls"] += 1
            return "<{}>".format(m.group(0))
        # bare URLs, but not inside an existing link's target or text
        parts, last = [], 0
        for lm in re.finditer(r"!?\[[^\]]*\]\([^)]*\)|<[^>\n]+>", seg):
            parts.append(BARE_URL_RE.sub(bare, seg[last:lm.start()]))
            parts.append(lm.group(0))
            last = lm.end()
        parts.append(BARE_URL_RE.sub(bare, seg[last:]))
        return "".join(parts)
    return outside_code(line, fix)


# ---------------------------------------------------------------- diagrams

KROKI_TYPES = ("plantuml", "blockdiag", "seqdiag", "graphviz", "dot", "d2", "bpmn", "c4plantuml")
KROKI_URL = os.environ.get("KROKI_URL", "").rstrip("/")
DIAGRAMS = {}


def kroki_svg(kind, source):
    """Render a diagram once through Kroki (CI runs its own Kroki service); the
    SVG becomes a static asset. Without KROKI_URL the fence stays as code."""
    if not KROKI_URL:
        return None
    import hashlib
    import urllib.request
    name = hashlib.sha256((kind + "\0" + source).encode()).hexdigest()[:16] + ".svg"
    if name not in DIAGRAMS:
        req = urllib.request.Request("{}/{}/svg".format(KROKI_URL, kind), data=source.encode(),
                                     headers={"Content-Type": "text/plain", "User-Agent": "tappaas-docs-build"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                DIAGRAMS[name] = r.read()
        except Exception as exc:
            print("kroki: {} diagram not rendered ({})".format(kind, exc))
            return None
    return "/assets/tappaas/diagrams/" + name


# ---------------------------------------------------------------- landing page

def landing_page():
    """The home page: the MkDocs landing template's hero block, as the HTML of a
    lazysite page (its styles and script are copied as they are)."""
    tpl = open(os.path.join(ROOT, "overrides", "home.html"), encoding="utf-8").read()
    body = re.search(r"\{% block hero %\}(.*?)\{% endblock %\}", tpl, re.S).group(1)
    def url(m):
        # MkDocs writes every page as <page>/; lazysite serves a page at /<page>
        # and a section (an index.md) at /<section>/.
        p = m.group(1).strip("/")
        if p and os.path.isfile(os.path.join(DOCS, p + ".md")):
            return "/" + p
        return "/" + p + ("/" if p else "")
    body = re.sub(r"\{\{\s*'([^']*)'\s*\|\s*url\s*\}\}", url, body)

    def loop(m):
        items = re.findall(r'"([^"]+)"', m.group(1))
        return "\n".join(m.group(2).replace("{{ app }}", it) for it in items)
    body = re.sub(r"\{%\s*for app in \[(.*?)\]\s*%\}(.*?)\{%\s*endfor\s*%\}", loop, body, flags=re.S)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    # one line per element: Markdown leaves an HTML block alone only while it has no blank lines
    body = "\n".join(l for l in body.split("\n") if l.strip())
    return body.strip() + "\n"


# ---------------------------------------------------------------- front matter

def split_front_matter(text):
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            meta = yaml.safe_load(text[4:end]) or {}
            return meta, text[end + 4:].lstrip("\n")
    return {}, text


def first_h1(body):
    m = re.search(r"^#\s+(.+?)\s*$", body, re.M)
    return m.group(1) if m else None


# ---------------------------------------------------------------- nav

class Loader(yaml.SafeLoader):
    pass


Loader.add_multi_constructor("tag:yaml.org,2002:python/", lambda l, s, n: None)
Loader.add_multi_constructor("!", lambda l, s, n: None)


def summary_tree(dir_rel):
    """A literate-nav SUMMARY.md -> [{label, url?, children}]."""
    path = os.path.join(DOCS, dir_rel, "SUMMARY.md")
    root = []
    stack = [(-1, root)]
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            indent = len(line) - len(line.lstrip())
            item = line.strip().lstrip("*-").strip()
            m = re.match(r"\[([^\]]+)\]\(([^)]+)\)", item)
            node = {"label": m.group(1) if m else item, "children": []}
            if m:
                node["url"] = page_url(posixpath.normpath(posixpath.join(dir_rel, m.group(2))))
            while stack[-1][0] >= indent:
                stack.pop()
            stack[-1][1].append(node)
            stack.append((indent, node["children"]))
    return root


def nav_tree(entries):
    out = []
    for e in entries:
        (label, val), = e.items() if isinstance(e, dict) else (("", e),)
        if isinstance(val, list):
            out.append({"label": label, "children": nav_tree(val)})
        elif isinstance(val, str) and val.endswith("/"):
            out.append({"label": label, "children": summary_tree(val.rstrip("/"))})
        else:
            out.append({"label": label, "url": page_url(val), "children": []})
    return out


# ---------------------------------------------------------------- information map

def map_link(link, titles, where, errors):
    url, text = (link, None) if isinstance(link, str) else (link.get("url"), link.get("label"))
    if not url:
        errors.append("{}: a link without a url".format(where))
    elif url.startswith("/"):
        page = url.split("#")[0]
        if page not in titles:
            errors.append("{}: no page at {}".format(where, page))
        return {"label": text or titles.get(page, page), "url": url}
    elif text:
        return {"label": text, "url": url}
    else:
        errors.append("{}: the link to {} needs a label".format(where, url))
    return None


def map_tree(node, titles, trail=(), seen=None, errors=None, qualities=None, inherited=()):
    """map.yml -> the tree map.js draws: every topic gets an id (its labels as a
    path, the address of the topic: /map#security/firewall) and its links a label
    (the page's title). A link to a page the site does not have is an error.
    A topic serves the qualities it names, or else those of the topic above it."""
    seen = set() if seen is None else seen
    errors = [] if errors is None else errors
    label = str(node.get("label") or "").strip()
    if not label:
        errors.append("a topic without a label under '{}'".format("/".join(trail) or "the root"))
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    here = trail + (slug,) if trail or node.get("_child") else ()
    out = {"id": "/".join(here), "label": label, "text": str(node.get("text") or "").strip()}
    if out["id"] in seen:
        errors.append("two topics share the address '{}'".format(out["id"]))
    seen.add(out["id"])
    if node.get("side"):
        if node["side"] != "left" or len(trail) != 0 or not node.get("_child"):
            errors.append("{}: side is 'left', on a top branch only".format(out["id"]))
        out["side"] = node["side"]
    if node.get("status"):
        if node["status"] != "planned":
            errors.append("{}: status is 'planned' or left out".format(out["id"]))
        out["status"] = node["status"]
    serves = node.get("qualities")
    if serves is not None:
        for q in serves:
            if qualities is not None and q not in qualities:
                errors.append("{}: '{}' is not one of the qualities".format(out["id"], q))
        out["qe"] = True
    else:
        serves = inherited
    if serves:
        out["q"] = list(serves)
    links = [l for l in (map_link(link, titles, out["id"], errors) for link in node.get("links") or []) if l]
    if links:
        out["links"] = links
    if node.get("action"):
        action = map_link(node["action"], titles, out["id"], errors)
        if action:
            out["action"] = action
    kids = [map_tree(dict(c, _child=True), titles, here, seen, errors, qualities, tuple(serves))
            for c in node.get("children") or []]
    if kids:
        out["children"] = kids
    return out


def write_map(adir, titles):
    path = os.path.join(ROOT, "map.yml")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as fh:
        errors = []
        doc = yaml.safe_load(fh)
        quals = doc.get("qualities") or []
        tree = map_tree(doc["map"], titles, errors=errors, qualities={q["id"] for q in quals})
        tree["qualities"] = [{"id": q["id"], "label": q["label"], "text": str(q.get("text") or "").strip()}
                             for q in quals]
    if errors:
        sys.exit("map.yml:\n  " + "\n  ".join(errors))
    with open(os.path.join(adir, "map.json"), "w", encoding="utf-8") as fh:
        json.dump(tree, fh, ensure_ascii=False)


# ---------------------------------------------------------------- search

def plain_text(md):
    t = re.sub(r"```.*?```", " ", md, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"[#*_`|>:-]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ---------------------------------------------------------------- main

def section_aliases(pages):
    """A section's address without its trailing slash (/install) answers 301 to /install/."""
    return {"/" + rel[: -len("/index.md")]: "/" + rel[: -len("index.md")]
            for rel in sorted(pages) if rel.endswith("/index.md")}


def write_aliases(out_dir, pages):
    # lazysite answers a path that is no page from lazysite/aliases.json.
    with open(os.path.join(out_dir, "lazysite", "aliases.json"), "w", encoding="utf-8") as fh:
        json.dump(section_aliases(pages), fh, indent=1, sort_keys=True)


# robots.txt and sitemap.xml: lazysite answers both names itself, from a "registry"
# template in lazysite/templates/registries/, and never from a file at the site root
# (one there would make the answer 404). So the build writes the finished text as
# those templates; it holds no template code, so lazysite serves it as it is.
SITE_URL = os.environ.get("TAPPAAS_SITE_URL", "https://tappaas.org").rstrip("/")
CRAWL_FILES = ("robots.txt", "sitemap.xml")


def registry_dir(out_dir):
    return os.path.join(out_dir, "lazysite", "templates", "registries")


def robots_txt(site_url):
    return "User-agent: *\nAllow: /\n\nSitemap: {}/sitemap.xml\n".format(site_url)


def sitemap_xml(urls, site_url):
    from xml.sax.saxutils import escape
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in sorted(set(urls)):
        lines.append("  <url><loc>{}</loc></url>".format(escape(site_url + u)))
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def write_crawl_files(out_dir, urls, site_url=SITE_URL):
    """robots.txt (everything allowed, names the sitemap) and sitemap.xml (every page)."""
    rdir = registry_dir(out_dir)
    os.makedirs(rdir, exist_ok=True)
    for name, text in (("robots.txt", robots_txt(site_url)), ("sitemap.xml", sitemap_xml(urls, site_url))):
        with open(os.path.join(rdir, name + ".tt"), "w", encoding="utf-8") as fh:
            fh.write(text)


def check_crawl_files(out_dir, urls, site_url=SITE_URL):
    """The build fails unless both files are there, complete and servable. Returns the errors."""
    import xml.etree.ElementTree as ET
    errors = []
    rdir = registry_dir(out_dir)
    for name in CRAWL_FILES:
        path = os.path.join(rdir, name + ".tt")
        if not os.path.isfile(path) or not os.path.getsize(path):
            errors.append("{} is missing ({})".format(name, os.path.relpath(path, out_dir)))
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if "[%" in text or "%]" in text:
            errors.append("{} contains template markers lazysite would run".format(name))
        if os.path.exists(os.path.join(out_dir, name)):
            errors.append("{} at the site root would make lazysite answer 404".format(name))
        if name == "robots.txt" and "Sitemap: {}/sitemap.xml".format(site_url) not in text:
            errors.append("robots.txt does not name {}/sitemap.xml".format(site_url))
        if name == "sitemap.xml":
            try:
                ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
                locs = {e.text for e in ET.fromstring(text.encode("utf-8")).iter(ns + "loc")}
            except ET.ParseError as e:
                errors.append("sitemap.xml is not XML: {}".format(e))
                continue
            missing = sorted(u for u in set(urls) if site_url + u not in locs)
            if missing:
                errors.append("sitemap.xml lacks {} page(s), e.g. {}".format(len(missing), missing[0]))
    return errors


def stamp_assets(out_dir, adir):
    """Every stylesheet and script the layout names gets ?v=<hash of this build's
    assets>: a browser that kept files from an older build fetches the new ones
    with the new page, instead of pairing the two."""
    digest = hashlib.sha256()
    for root, dirs, files in os.walk(adir):
        dirs.sort()
        for fn in sorted(files):
            digest.update(fn.encode())
            with open(os.path.join(root, fn), "rb") as fh:
                digest.update(fh.read())
    version = digest.hexdigest()[:10]
    for root, _dirs, files in os.walk(os.path.join(out_dir, "lazysite", "layouts")):
        for fn in files:
            if fn.endswith(".tt"):
                path = os.path.join(root, fn)
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
                text = re.sub(r'(/assets/tappaas/[\w./-]+\.(?:css|js))"', r'\1?v={}"'.format(version), text)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out_dir = os.path.abspath(sys.argv[1])
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)

    pages = set()
    assets = []
    for root, dirs, files in os.walk(DOCS):
        rel_root = os.path.relpath(root, DOCS)
        if rel_root.split(os.sep)[0] in SKIP_DIRS:
            dirs[:] = []
            continue
        for fn in files:
            rel = os.path.normpath(os.path.join(rel_root, fn)).replace(os.sep, "/")
            if fn.endswith(".md") and fn != "SUMMARY.md":
                pages.add(rel)
            elif os.path.splitext(fn)[1].lower() in ASSET_EXT:
                assets.append(rel)

    search = []
    for rel in sorted(pages):
        with open(os.path.join(DOCS, rel), encoding="utf-8") as fh:
            meta, body = split_front_matter(fh.read())
        title = str(meta.get("title") or first_h1(body) or rel)
        if rel == "index.md":
            body = landing_page()
            dest = os.path.join(out_dir, rel)
            with open(dest, "w", encoding="utf-8") as fh:
                fh.write('---\ntitle: "{}"\n---\n\n{}'.format(title.replace('"', "'"), body))
            STATS["pages"] += 1
            search.append({"u": "/", "t": title, "x": plain_text(body)[:5000]})
            continue
        elif not first_h1(body):
            body = "# {}\n\n{}".format(title, body)
        text = normalise(body, rel, pages)
        dest = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write('---\ntitle: "{}"\n---\n\n{}\n'.format(title.replace('"', "'"), text))
        STATS["pages"] += 1
        search.append({"u": page_url(rel), "t": title, "x": plain_text(body)[:20000]})

    for rel in assets:
        dest = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(os.path.join(DOCS, rel), dest)

    with open(os.path.join(ROOT, "nav.yml"), encoding="utf-8") as fh:
        nav = yaml.safe_load(fh)["nav"]
    # While the MkDocs build runs, mkdocs.yml carries its own copy of the list.
    mk = os.path.join(ROOT, "mkdocs.yml")
    if os.path.isfile(mk):
        with open(mk, encoding="utf-8") as fh:
            if yaml.load(fh, Loader=Loader).get("nav") != nav:
                print("warning: mkdocs.yml's nav differs from nav.yml (nav.yml is used)", file=sys.stderr)
    adir = os.path.join(out_dir, "assets", "tappaas")
    os.makedirs(adir, exist_ok=True)
    with open(os.path.join(adir, "nav.json"), "w", encoding="utf-8") as fh:
        json.dump(nav_tree(nav), fh, ensure_ascii=False)
    with open(os.path.join(adir, "search.json"), "w", encoding="utf-8") as fh:
        json.dump(search, fh, ensure_ascii=False)
    write_map(adir, {p["u"]: p["t"] for p in search})

    # the MkDocs site's own styles and landing script, used as they are
    for src, name in (("stylesheets/landing.css", "landing.css"), ("stylesheets/extra.css", "extra.css"),
                      ("javascripts/landing.js", "landing.js")):
        os.makedirs(adir, exist_ok=True)
        shutil.copy2(os.path.join(DOCS, src), os.path.join(adir, name))
    if DIAGRAMS:
        os.makedirs(os.path.join(adir, "diagrams"), exist_ok=True)
        for name, svg in DIAGRAMS.items():
            with open(os.path.join(adir, "diagrams", name), "wb") as fh:
                fh.write(svg)

    # the layout and the site's static assets
    shutil.copytree(os.path.join(LAYOUT_SRC, "lazysite"), os.path.join(out_dir, "lazysite"))
    for fn in os.listdir(os.path.join(LAYOUT_SRC, "assets")):
        src = os.path.join(LAYOUT_SRC, "assets", fn)
        (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, os.path.join(adir, fn))
    write_aliases(out_dir, pages)
    stamp_assets(out_dir, adir)
    urls = [p["u"] for p in search]
    write_crawl_files(out_dir, urls)
    errors = check_crawl_files(out_dir, urls)
    if errors:
        sys.exit("robots.txt / sitemap.xml:\n  " + "\n  ".join(errors))
    STATS["sitemap_urls"] = len(set(urls))

    print(json.dumps(STATS, indent=1))
    if UNRESOLVED:
        print("unresolved relative links (kept as written):")
        for p, t in UNRESOLVED[:40]:
            print("  {} -> {}".format(p, t))


if __name__ == "__main__":
    main()
