#!/usr/bin/env python3
"""WS0 source-sync runner (ADR-001 §12).

Fetches an allow-listed set of files from the TAPPaaS source repo (Codeberg —
the dev home since the Codeberg migration; see the code repo's
docs/codeberg-migration.md) at a pinned ref and transforms them into site
pages under docs/generated/:

  - prepends a "generated from source — edit upstream" banner,
  - injects front matter (title),
  - rewrites relative links/images to absolute Codeberg URLs at the pinned ref,
  - expands GLOB rules (e.g. every manager/controller README) and emits a
    SUMMARY.md per output directory for mkdocs-literate-nav, so new upstream
    managers/controllers appear in the nav with zero docs-repo changes,
  - FAILS the build if an expected exact file is missing (drift guard), naming each
    missing file, the page it is published as and where a file of that name now is.

--check runs only the drift guard and writes nothing under docs/: the source repository's
own tests can run it on a checkout (TAPPAAS_SOURCE_DIR=<checkout>) to catch a move that
would orphan a page before it is merged.

Run before `mkdocs build` (CI does; locally: python3 scripts/sync-source.py).
Local checkout instead of a clone: TAPPAAS_SOURCE_DIR=<path> (for trying a source
branch before it is pushed; the banner still names REPO@REF).
The Roadmap page (scripts/roadmap_page.py) is built from roadmap/ROADMAP.public.md in THIS
repository when it exists — the published copy generated from Vikunja after the self-hosting
cut-over (BUILD.md, *The roadmap*); TAPPAAS_ROADMAP_FILE names another file. Without it, from the
source repo's ROADMAP.md, as before the cut-over.
Where the source is read from, all overridable from the environment:
  TAPPAAS_SOURCE_FORGE  default https://codeberg.org
  TAPPAAS_SOURCE_REPO   default TAPPaaS/TAPPaaS
  TAPPAAS_SOURCE_REF    default main
  TAPPAAS_SOURCE_TOKEN  a read token, for a source repository that is private. It reaches git
                        as an HTTP header through the environment: never in the clone URL, the
                        command line, the log or a page.
What a READER is sent to is separate, because the source may be private while the site is
public: "view source" links, images that are not synced pages and `#N` issue links use
  TAPPAAS_LINK_FORGE / TAPPAAS_LINK_REPO / TAPPAAS_LINK_REF
which default to the source values. With a private source they name the public repository and
its released branch (codeberg.org, TAPPaaS/TAPPaaS, stable): a file or image not released yet
is then a dead link until its release, never a link into the private repository.
"""

import base64
import fnmatch
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

import roadmap_page  # scripts/roadmap_page.py: the Roadmap page, from ROADMAP.md

FORGE = os.environ.get("TAPPAAS_SOURCE_FORGE", "https://codeberg.org").rstrip("/")
REPO = os.environ.get("TAPPAAS_SOURCE_REPO", "TAPPaaS/TAPPaaS")
REF = os.environ.get("TAPPAAS_SOURCE_REF", "main")
TOKEN = os.environ.get("TAPPAAS_SOURCE_TOKEN", "").strip()
# Where readers are sent (see the module docstring).
LINK_FORGE = os.environ.get("TAPPAAS_LINK_FORGE", FORGE).rstrip("/")
LINK_REPO = os.environ.get("TAPPAAS_LINK_REPO", REPO)
LINK_REF = os.environ.get("TAPPAAS_LINK_REF", REF)

# Exact files: (path in source repo, output under docs/, page title).
# Paths follow the pinned ref (ADR007); the build fails if one goes missing.
#
# "@<module>/<file>" names a file in a module's own directory wherever it sits:
# src/<dir>/<module>/<file> outside src/foundation, exactly one match. Modules
# are grouped by stack (TAPPaaS #421: src/apps/hass -> src/home/hass), so a
# module page must not depend on which directory its stack is.
ALLOW_LIST = [
    # Install
    ("INSTALL.md", "install/index.md", "Install Overview"),
    ("docs/install/SINGLE-NODE-LOCAL.md", "generated/install-single-node-local.md", "Single Node, Local"),
    ("docs/install/SINGLE-NODE-HETZNER.md", "generated/install-single-node-hetzner.md", "Single Node in Hetzner"),
    ("docs/install/CLUSTER-LOCAL.md", "generated/install-cluster-local.md", "Multi Node Cluster, Local"),
    ("docs/install/CLUSTER-HETZNER.md", "generated/install-cluster-hetzner.md", "Multi Node Cluster in Hetzner"),
    ("docs/install/WINDOWS.md", "generated/install-windows.md", "Appendix A: Install from a Windows PC"),
    ("docs/install/HARDWARE.md", "generated/hardware-selection.md", "Appendix B: Hardware Selection"),
    ("docs/install/SATELLITE.md", "generated/install-satellite.md", "Appendix C: Adding a Satellite"),
    ("docs/install/PREPARATION.md", "generated/preparation.md", "Appendix D: Preparation"),
    ("docs/install/FOUNDATION.md", "generated/install-foundation.md", "Appendix E: The Foundation Install in Detail"),
    ("docs/install/ENVIRONMENTS.md", "generated/install-environment.md", "Appendix F: Environments"),
    ("docs/install/HETZNER.md", "generated/install-hetzner.md", "Appendix G: Servers in Hetzner"),
    ("src/foundation/INSTALL.md", "generated/install.md", "Appendix H: The Install from the Command Line"),
    ("src/foundation/satellite/INSTALL.md", "generated/satellite-install.md", "Satellite Install Reference"),
    # What → Foundation: the computed module dependency graph
    # (regenerated upstream by src/generate-module-dependencies.sh)
    ("src/module-dependencies.md", "generated/module-dependencies.md", "Module Dependencies"),
    # Install → Add Workloads is not listed here: it is built from src/<stack>/ by
    # sync_stacks() below.
    # Operate references
    ("src/foundation/tappaas-cicd/manager/network-manager/ZONES.md", "generated/zones.md", "Network Zones"),
    ("src/foundation/tappaas-cicd/manager/network-manager/FIREWALL-RULES.md", "generated/firewall-rules.md", "Firewall Rules"),
    ("src/foundation/tappaas-cicd/manager/network-manager/IPV6.md", "generated/ipv6.md", "IPv6"),
    ("src/foundation/tappaas-cicd/manager/network-manager/ADMIN-VPN.md", "generated/admin-vpn.md", "Admin VPN (WireGuard)"),
    ("src/foundation/backup/RESTORE.md", "generated/disaster-recovery.md", "Disaster Recovery"),
    ("src/foundation/backup/BUDDY.md", "generated/backup-buddy.md", "Backup Buddy"),
    ("src/foundation/tappaas-cicd/RELEASE-TRAIN.md", "generated/release-train.md", "Release Train"),
    ("src/foundation/tappaas-cicd/VERIFIED-UPDATES.md", "generated/verified-updates.md", "Verified Updates"),
    ("src/foundation/tappaas-cicd/SIGNING.md", "generated/signing.md", "Signing Releases"),
    # What / Develop references. (src/README.md and src/foundation/README.md were
    # evaluated and skipped — they are 2-line stubs pointing back at tappaas.org.)
    ("GLOSSARY.md", "generated/ontology.md", "Glossary"),
    # The design records (docs/ADR) are not published as pages: the site describes what
    # TAPPaaS does, not how it was decided. Links to them go to the source repository.
    ("src/foundation/schemas/README.md", "generated/schemas.md", "Module Schemas"),
    ("@00-Template/DEVELOP.md", "generated/develop-a-module.md", "Develop a Module"),
    ("@00-Template/README.md", "generated/module-template.md", "Module Details"),
    ("src/foundation/tappaas-cicd/migrations/README.md", "generated/config-migrations.md", "Config Migrations"),
    ("src/foundation/tappaas-cicd/MOVE-MODULE.md", "generated/move-module.md", "Moving a Module's Source"),
    ("BUILD.md", "generated/build.md", "TAPPaaS Build Process"),
    ("TESTING.md", "generated/testing.md", "Testing"),
    # What → Design: module design notes surfaced under the "Design" submenu
    ("src/foundation/cluster/DESIGN.md", "generated/design/cluster.md", "Cluster Design"),
    ("src/foundation/network/DESIGN.md", "generated/design/network.md", "Network Design"),
    ("src/foundation/backup/DESIGN.md", "generated/design/backup.md", "Backup Design"),
    ("src/foundation/tappaas-cicd/DESIGN.md", "generated/design/cicd-mothership.md", "CICD Mothership"),
    ("src/foundation/tappaas-cicd/DESIGN-GIT.md", "generated/design/cicd-git.md", "Git & Repository Topology"),
    ("src/foundation/DEPENDENCIES.md", "generated/design/foundation-dependencies.md", "Foundation Dependencies"),
]

# Glob rules: (pattern, output dir under docs/, excluded component dirs, naming,
# excluded top-level dirs under src/ — "*" in the pattern's second part matches
# any of them otherwise).
# Every match becomes generated/<outdir>/<name>.md, and each output dir gets
# a SUMMARY.md for mkdocs-literate-nav. `naming` picks the page name/title:
#   "dir"            -> the README's own dir (e.g. network-manager); title = pretty_name.
#   "module-service" -> <module>-<service> (e.g. network-proxy), because service
#                       dir names collide across modules (cluster/backup both have
#                       a `vm`); title = the `module:service` coordinate.
GLOB_RULES = [
    ("src/foundation/tappaas-cicd/manager/*/README.md", "generated/managers", set(), "dir", set()),
    ("src/foundation/tappaas-cicd/controller/*/README.md", "generated/controllers", set(), "dir", set()),
    # Foundation service contracts — the provider:service pairs modules depend on.
    ("src/foundation/*/services/*/README.md", "generated/services", set(), "module-service", set()),
    # Module catalog entries (the Stacks section points at these).
    # schemas has its own synced page; Deprecated must never publish;
    # 00-Template is synced separately as the Module Template.
    ("src/foundation/*/README.md", "generated/foundation", {"schemas", "Deprecated"}, "dir", set()),
    # Every other module, in whichever stack directory it lives (src/apps/<m>
    # before TAPPaaS #421, src/<stack>/<m> after).
    ("src/*/*/README.md", "generated/modules", {"00-Template"}, "dir", {"foundation"}),
]


def glob_component(rel, naming):
    """Page name (without .md) for a globbed match under its output dir."""
    parts = rel.split("/")
    if naming == "module-service":
        return "{}-{}".format(parts[-4], parts[-2])  # <module>-<service>
    return parts[-2]  # the dir holding README.md


def glob_title(rel, naming):
    """Front-matter title / nav label for a globbed match."""
    parts = rel.split("/")
    if naming == "module-service":
        return "{}:{}".format(parts[-4], parts[-2])  # the module:service coordinate
    return pretty_name(parts[-2])

# Nicer titles for globbed component names.
TITLE_OVERRIDES = {
    "vllm-amd": "vLLM (AMD)",
    "nextcloud-hpb": "Nextcloud HPB",
    "hass": "Home Assistant",
    "deconz": "deCONZ",
    "euro-office": "EURO Office",
    "litellm": "LiteLLM",
    "openwebui": "OpenWebUI",
    "n8n": "n8n",
    "netbird-client": "NetBird Client",
    "tappaas-cicd": "TAPPaaS CICD",
    "opnsense-controller": "OPNsense Controller",
    "ap-controller": "AP Controller",
    "pvehost": "PVE Host",
    "debianhost": "Debian Host",
}

# Stacks (TAPPaaS #421, ADR-004): each stack directory src/<stack>/ has a README.md —
# what the stack is — and, once it has modules, an INSTALL.md — how to install it.
#   Stacks menu:              the README is the stack's page (stacks/<stack>.md, the URLs
#                             the hand-written pages had), its modules' READMEs under it.
#   Install → Add Workloads:  the INSTALL.md is the section overview, under it the INSTALL.md
#                             of every module its generated table lists, in that order — so a
#                             planned module (no catalogue entry) is never listed for install.
# A new stack or module appears in both menus with zero docs-repo changes.
STACK_PAGES_DIR = "stacks"
INSTALL_OUTDIR = "generated/install"
INSTALL_EXCLUDED = {"foundation"}           # has its own Install Foundation pages
STACK_TITLES = {"foundation": "Foundation Stack"}  # its README is titled "TAPPaaS Foundation"
STACKS_FIRST = ["foundation"]               # what everything else stands on
STACKS_LAST = ["misc"]                      # the leftovers go at the end of the nav
# Where each stack's module READMEs are synced (GLOB_RULES output dirs).
MODULE_PAGE_DIRS = {"foundation": "generated/foundation"}
MODULE_PAGE_DIR_DEFAULT = "generated/modules"

DOCS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
# The published roadmap, generated from Vikunja into this repository (BUILD.md, *The roadmap*).
ROADMAP_PUBLIC = os.environ.get("TAPPAAS_ROADMAP_FILE") or os.path.join(
    os.path.dirname(DOCS_DIR), "roadmap", "ROADMAP.public.md")

# The provenance note is an HTML comment — visible to editors viewing the
# source, invisible to readers of the page (per the 2026-07-11 review).
BANNER = """---
title: "{title}"
---

<!--
  GENERATED FROM SOURCE - do not edit here.
  Synced at build time from {src} in {repo}@{ref}
  ({link}).
  Changes belong upstream; edits to this page will be overwritten.
-->

"""

# Matches [text](target), ![alt](target), and the angle-bracket form
# [text](<target with spaces>) used by some upstream ADRs.
LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(\s*(?:<([^>]+)>|([^)\s]+))((?:\s+\"[^\"]*\")?)\s*\)")


def rewrite_links(markdown, src_path, out_path, syncmap):
    """Rewrite relative links. A link to another **synced** page is repointed at that
    page's on-site location (so the site cross-links internally); everything else points
    at Codeberg (src/raw) at the pinned ref."""
    src_dir = posixpath.dirname(src_path)
    out_dir = posixpath.dirname(out_path)

    def repl(m):
        bang, text, target_angled, target_plain, title = m.groups()
        target = target_angled or target_plain
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith(("#", "/")):
            return m.group(0)  # absolute URL, anchor or site-absolute — leave alone
        path, _, frag = target.partition("#")
        resolved = posixpath.normpath(posixpath.join(src_dir, path)) if path else src_path
        # Cross-link to another synced page → link within the site (relative to this page).
        if not bang and resolved in syncmap:
            target_out = posixpath.relpath(syncmap[resolved], out_dir) if out_dir else syncmap[resolved]
            return "{}[{}]({}{}{})".format(bang, text, target_out, ("#" + frag) if frag else "", title)
        quoted = urllib.parse.quote(resolved, safe="/")
        base = (
            "{}/{}/raw/branch/{}/{}".format(LINK_FORGE, LINK_REPO, LINK_REF, quoted)
            if bang
            else "{}/{}/src/branch/{}/{}".format(LINK_FORGE, LINK_REPO, LINK_REF, quoted)
        )
        if frag:
            base += "#" + frag
        return "{}[{}]({}{})".format(bang, text, base, title)

    # Not inside code: a fenced block, or a code span (a regex such as
    # `^[a-z]([a-z.-]*[a-z])?$` is link-shaped and was turned into a Codeberg link).
    out, fence = [], None
    for line in markdown.split("\n"):
        m = FENCE_RE.match(line)
        if fence or m:
            if fence and m and m.group(2) == fence:
                fence = None
            elif not fence:
                fence = m.group(2)
            out.append(line)
            continue
        spans = [c.span() for c in re.finditer(r"(`+).+?\1", line)]
        out.append(LINK_RE.sub(lambda lm: lm.group(0) if any(a <= lm.start() < b for a, b in spans) else repl(lm), line))
    return "\n".join(out)


# An issue reference "#123" in synced TAPPaaS text means a TAPPaaS/TAPPaaS issue on
# Codeberg. (pymdownx.magiclink can only link GitHub/GitLab/Bitbucket, so mkdocs.yml
# leaves "#123" alone and this links it.) Not inside code, an existing link's text or
# target, an HTML entity (&#123;) or an anchor such as "#1-step" — the number must
# stand alone.
FENCE_RE = re.compile(r"^(\s*)(```|~~~)")
ISSUE_RE = re.compile(r"(?<![\w&/#\[])#(\d{1,5})(?![\w-])")
INLINE_CODE_OR_LINK_RE = re.compile(r"(`+)(?:.+?)\1|!?\[[^\]]*\]\([^)]*\)|<[^>\n]+>")


def link_issues(markdown):
    out, fence = [], None
    for line in markdown.split("\n"):
        m = FENCE_RE.match(line)
        if fence:
            if m and m.group(2) == fence:
                fence = None
            out.append(line)
            continue
        if m:
            fence = m.group(2)
            out.append(line)
            continue
        parts, last = [], 0
        for c in INLINE_CODE_OR_LINK_RE.finditer(line):  # code spans and links stay as they are
            parts.append(ISSUE_RE.sub(_issue_link, line[last:c.start()]))
            parts.append(c.group(0))
            last = c.end()
        parts.append(ISSUE_RE.sub(_issue_link, line[last:]))
        out.append("".join(parts))
    return "\n".join(out)


# Published pages carry no project history: a parenthetical that only cites design records
# or issues — "(ADR-021 R3)", "(#806)", "(ADR-006 §4 exception, #806)", "(see ADR-044 D4)" —
# is dropped from every synced page, outside code. A sentence that names an ADR in its own
# words stays as written.
_QUAL = (r"(?:§\s*[\d.]+[a-z]?|[DRPQOC]\d+[a-z]?(?:[-–][DRPQOC]?\d+)?|Phase\s+[A-Z0-9]+"
         r"|v\d+(?:\.\d+)*|step\s+\d+|exception|revision|rev)")
_REF = (r"(?:(?:\[[^\]]*\]\([^)]*\)"                    # a link whose text is the reference
        r"|ADR[- ]?\d+[a-z]?|(?:issue\s+)?#\d{1,5})(?:\s+" + _QUAL + r")*"
        r"|" + _QUAL + r")")                               # "D5" after "ADR-044 D4,"
HISTORY_RE = re.compile(r"[ \t]?\((?:see\s+|per\s+|from\s+|cf\.\s+)?(?=\[|ADR|#|issue)" + _REF +
                        r"(?:\s*(?:[,;/]|and|&)\s*(?:see\s+)?" + _REF + r")*\)")


def _history_only(m):
    inner = m.group(0)
    links = re.findall(r"\[([^\]]*)\]\(", inner)
    # a link counts only when its text is itself a reference
    if any(not re.fullmatch(r"(?:ADR[- ]?\d+.*|#\d+)", t.strip()) for t in links):
        return inner
    return ""


def strip_history(markdown):
    out, fence = [], None
    for line in markdown.split("\n"):
        m = FENCE_RE.match(line)
        if fence:
            if m and m.group(2) == fence:
                fence = None
            out.append(line)
            continue
        if m:
            fence = m.group(2)
            out.append(line)
            continue
        parts, last = [], 0
        for c in re.finditer(r"(`+)(?:.+?)\1", line):          # code spans stay as they are
            parts.append(HISTORY_RE.sub(_history_only, line[last:c.start()]))
            parts.append(c.group(0))
            last = c.end()
        parts.append(HISTORY_RE.sub(_history_only, line[last:]))
        out.append("".join(parts))
    return "\n".join(out)


def _issue_link(m):
    return "[#{0}]({1}/{2}/issues/{0})".format(m.group(1), LINK_FORGE, LINK_REPO)


def pretty_name(component):
    """'backup-manager' -> 'Backup Manager' (with overrides for brand names)."""
    if component in TITLE_OVERRIDES:
        return TITLE_OVERRIDES[component]
    return " ".join(w.capitalize() for w in component.split("-"))


def write_page(src, out, title, content, syncmap):
    banner = BANNER.format(
        title=title, src=src, repo=REPO, ref=REF,
        link="{}/{}/src/branch/{}/{}".format(LINK_FORGE, LINK_REPO, LINK_REF, urllib.parse.quote(src, safe="/")),
    )
    out_path = os.path.join(DOCS_DIR, out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as fh:
        fh.write(banner + link_issues(strip_history(rewrite_links(content, src, out, syncmap))))
    print("WS0 sync: {} -> docs/{}".format(src, out))


def clone_source(dest):
    """Shallow-clone the source repo at REF into dest.

    Replaces the previous on-demand tarball download (…/archive/REF.tar.gz):
    Codeberg regenerates that tarball per request and it repeatedly exceeded the
    socket timeout for this large repo, failing the whole build (pipelines
    #76/#77). A shallow clone transfers a git pack instead — seconds, not
    minutes — and is far more reliable.
    """
    url = "{}/{}.git".format(FORGE, REPO)
    print("WS0 sync: shallow-cloning {}@{} from {}{} ...".format(
        REPO, REF, FORGE, " with a read token" if TOKEN else ""))
    env = dict(os.environ)
    if TOKEN:
        # The token as a request header, set through git's environment configuration: it is
        # in no URL, no argument list and no remote's config. Forgejo reads the password of
        # a Basic header as an access token, whatever the user name.
        basic = base64.b64encode("token:{}".format(TOKEN).encode()).decode()
        n = int(env.get("GIT_CONFIG_COUNT", "0") or 0)
        env["GIT_CONFIG_KEY_{}".format(n)] = "http.{}/.extraHeader".format(FORGE)
        env["GIT_CONFIG_VALUE_{}".format(n)] = "Authorization: Basic {}".format(basic)
        env["GIT_CONFIG_COUNT"] = str(n + 1)
        env["GIT_TERMINAL_PROMPT"] = "0"
    r = subprocess.run(
        ["git", "clone", "--depth", "1", "--branch", REF, url, dest],
        env=env,
    )
    if r.returncode != 0:
        sys.exit("WS0 sync FAILED: could not clone {}@{} from {} (exit {}){}".format(
            REPO, REF, FORGE, r.returncode,
            "" if TOKEN else " — a private source needs TAPPAAS_SOURCE_TOKEN"))


def resolve_module_paths(paths):
    """ALLOW_LIST with every "@<module>/<file>" replaced by the one path that holds
    it (src/<dir>/<module>/<file>, <dir> not foundation). Fails the build on none or
    several — the drift guard, applied to a module that moved."""
    out = []
    for src, page, title in ALLOW_LIST:
        if src.startswith("@"):
            module, _, name = src[1:].partition("/")
            hits = sorted(p for p in paths
                          if p.count("/") == 3 and p.startswith("src/") and not p.startswith("src/foundation/")
                          and p.split("/")[2] == module and p.split("/")[3] == name)
            if len(hits) != 1:
                sys.exit("WS0 sync FAILED: {} matched {} file(s) in {}@{}: {}".format(
                    src, len(hits), REPO, REF, ", ".join(hits) or "none"))
            src = hits[0]
        out.append((src, page, title))
    return out


def missing_report(missing, wanted, paths):
    """The build's failure text for allow-listed files the source no longer has: per file, the
    page it is published as and where a file of the same name now is (a move), or that none is
    (a delete or a rename), then what to change. One line per file, so a log shows them all."""
    lines = ["WS0 sync FAILED: {} file(s) the site publishes are missing in {}@{}:".format(
        len(missing), REPO, REF)]
    for src in missing:
        out, title = wanted[src]
        name = posixpath.basename(src)
        moved = sorted(p for p in paths if posixpath.basename(p) == name)
        if len(moved) > 3:  # a common name (README.md, DESIGN.md): only those in a directory of the same name
            parent = posixpath.basename(posixpath.dirname(src))
            moved = [p for p in moved if posixpath.basename(posixpath.dirname(p)) == parent]
        lines.append("  - {}  (the page \"{}\", docs/{})".format(src, title, out))
        lines.append("      " + ("a file of that name is now at: " + ", ".join(moved[:5]) if moved
                                 else "no file of that name anywhere in the source: deleted or renamed?"))
    lines.append("Fix: point ALLOW_LIST in scripts/sync-source.py at the new path (or take the page out of "
                 "the site), or restore the file in {}.".format(REPO))
    return "\n".join(lines)


def stack_title(readme_text, stack):
    """'# AI stack' -> 'AI Stack' (the site writes Stack with a capital)."""
    if stack in STACK_TITLES:
        return STACK_TITLES[stack]
    m = re.search(r"^#\s+(.+?)\s*$", readme_text, re.M)
    title = m.group(1) if m else pretty_name(stack)
    return re.sub(r"\bstack$", "Stack", title)


GENERATED_BLOCK_RE = re.compile(r"<!-- BEGIN GENERATED MODULES.*?<!-- END GENERATED MODULES -->", re.S)


def linked(text, filename):
    """Module dirs a stack document links as <module>/<filename>, in order, once each —
    from its generated module list when it has one (hand-written prose may link a module
    out of order, or a planned one)."""
    m = GENERATED_BLOCK_RE.search(text)
    return list(dict.fromkeys(re.findall(r"\]\(([^)/\s]+)/" + re.escape(filename) + r"\)",
                                         m.group(0) if m else text)))


def stack_sort_key(stack):
    if stack in STACKS_FIRST:
        return (0, STACKS_FIRST.index(stack), stack)
    if stack in STACKS_LAST:
        return (2, STACKS_LAST.index(stack), stack)
    return (1, 0, stack)


def read_stacks(tmp, paths):
    """{stack: {"readme": text, "install": text or None, "modules": {module: INSTALL text}}}
    for every src/<stack>/README.md. Fails the build when a stack INSTALL.md lists a module
    without an INSTALL.md (the drift guard)."""
    stacks = {}
    for p in sorted(paths):
        parts = p.split("/")
        if len(parts) == 3 and parts[0] == "src" and parts[2] == "README.md":
            stack = parts[1]
            with open(os.path.join(tmp, p), encoding="utf-8") as fh:
                entry = {"readme": fh.read(), "install": None, "modules": {}}
            install = "src/{}/INSTALL.md".format(stack)
            if stack not in INSTALL_EXCLUDED and install in paths:
                with open(os.path.join(tmp, install), encoding="utf-8") as fh:
                    entry["install"] = fh.read()
                for module in linked(entry["install"], "INSTALL.md"):
                    mi = "src/{}/{}/INSTALL.md".format(stack, module)
                    if mi not in paths:
                        sys.exit("WS0 sync FAILED: {} lists {} but {} is missing in {}@{}".format(
                            install, module, mi, REPO, REF))
                    with open(os.path.join(tmp, mi), encoding="utf-8") as fh:
                        entry["modules"][module] = fh.read()
            stacks[stack] = entry
    if not stacks:
        sys.exit("WS0 sync FAILED: no stack README src/<stack>/README.md in {}@{}".format(REPO, REF))
    return stacks


def main():
    found = {}
    globbed = {outdir: {} for _, outdir, _, _, _ in GLOB_RULES}

    local = os.environ.get("TAPPAAS_SOURCE_DIR")
    tmp = local or tempfile.mkdtemp(prefix="tappaas-src-")
    try:
        if not local:
            clone_source(tmp)
        paths = []
        for root, dirs, filenames in os.walk(tmp):
            if ".git" in dirs:
                dirs.remove(".git")
            paths += [os.path.relpath(os.path.join(root, fn), tmp) for fn in filenames]
        allow = resolve_module_paths(paths)
        stacks = read_stacks(tmp, set(paths))
        roadmap_published = os.path.isfile(ROADMAP_PUBLIC)
        if roadmap_published:
            rel = os.path.relpath(ROADMAP_PUBLIC, os.path.dirname(DOCS_DIR))
            roadmap_src, roadmap_from = ROADMAP_PUBLIC, (ROADMAP_PUBLIC if rel.startswith("..") else rel)
        else:
            if os.environ.get("TAPPAAS_ROADMAP_FILE"):
                sys.exit("WS0 sync FAILED: TAPPAAS_ROADMAP_FILE={} does not exist".format(ROADMAP_PUBLIC))
            roadmap_src, roadmap_from = os.path.join(tmp, "ROADMAP.md"), "ROADMAP.md of {}@{}".format(REPO, REF)
        if not os.path.isfile(roadmap_src):
            sys.exit("WS0 sync FAILED: ROADMAP.md missing in {}@{}".format(REPO, REF))
        with open(roadmap_src, encoding="utf-8") as fh:
            roadmap_text = fh.read()
        wanted = {src: (out, title) for src, out, title in allow}
        for root, dirs, filenames in os.walk(tmp):
            if ".git" in dirs:
                dirs.remove(".git")  # never descend into git metadata
            for fn in filenames:
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, tmp)  # repo-relative path (POSIX on Linux/macOS)
                if rel in wanted:
                    with open(full, encoding="utf-8") as fh:
                        found[rel] = fh.read()
                    continue
                for pattern, outdir, excluded, naming, tops in GLOB_RULES:
                    # fnmatch's * spans '/', so also require equal path depth —
                    # keeps nested files (e.g. opnsense-controller/patches/README.md) out.
                    if fnmatch.fnmatch(rel, pattern) and rel.count("/") == pattern.count("/"):
                        if rel.split("/")[-2] in excluded or rel.split("/")[1] in tops:
                            continue
                        component = glob_component(rel, naming)
                        with open(full, encoding="utf-8") as fh:
                            globbed[outdir][component] = (rel, fh.read())
    finally:
        if not local:
            shutil.rmtree(tmp, ignore_errors=True)

    missing = sorted(set(wanted) - set(found))
    if missing:
        sys.exit(missing_report(missing, wanted, paths))

    # Map every synced source path to its on-site output, so links between synced
    # pages resolve within the site instead of bouncing out to Codeberg.
    syncmap = {src: out for src, out, title in allow}
    for stack, st in stacks.items():
        syncmap["src/{}/README.md".format(stack)] = "{}/{}.md".format(STACK_PAGES_DIR, stack)
        if st["install"] is not None:
            syncmap["src/{}/INSTALL.md".format(stack)] = "{}/{}/index.md".format(INSTALL_OUTDIR, stack)
            for module in st["modules"]:
                syncmap["src/{}/{}/INSTALL.md".format(stack, module)] = "{}/{}/{}.md".format(
                    INSTALL_OUTDIR, stack, module)
    for _, outdir, _, _, _ in GLOB_RULES:
        for component, (rel, _content) in globbed[outdir].items():
            syncmap[rel] = "{}/{}.md".format(outdir, component)

    for src, (out, title) in wanted.items():
        write_page(src, out, title, found[src], syncmap)

    for pattern, outdir, _, naming, _ in GLOB_RULES:
        components = globbed[outdir]
        if not components:
            sys.exit("WS0 sync FAILED: glob '{}' matched nothing in {}@{}".format(pattern, REPO, REF))
        summary_lines = []
        for component in sorted(components):
            src, content = components[component]
            title = glob_title(src, naming)
            write_page(src, "{}/{}.md".format(outdir, component), title, content, syncmap)
            summary_lines.append("* [{}]({}.md)".format(title, component))
        if outdir in MODULE_PAGE_DIRS.values() or outdir == MODULE_PAGE_DIR_DEFAULT:
            # Module catalog pages: the Stacks nav (stacks/SUMMARY.md) lists them per stack.
            print("WS0 sync: {} pages -> docs/{}/".format(len(components), outdir))
            continue
        # Nav for this directory (consumed by mkdocs-literate-nav).
        summary_path = os.path.join(DOCS_DIR, outdir, "SUMMARY.md")
        with open(summary_path, "w") as fh:
            fh.write("\n".join(summary_lines) + "\n")
        print("WS0 sync: {} pages + SUMMARY.md -> docs/{}/".format(len(components), outdir))

    # Stacks menu: index (hand-written), then per stack its README and module READMEs.
    stack_nav = ["* [Overview](index.md)"]
    install_nav = []
    for stack in sorted(stacks, key=stack_sort_key):
        st = stacks[stack]
        title = stack_title(st["readme"], stack)
        write_page("src/{}/README.md".format(stack), "{}/{}.md".format(STACK_PAGES_DIR, stack),
                   title, st["readme"], syncmap)
        stack_nav += ["* {}".format(title), "    * [Overview]({}.md)".format(stack)]
        pagedir = MODULE_PAGE_DIRS.get(stack, MODULE_PAGE_DIR_DEFAULT)
        members = {c: rel for c, (rel, _t) in globbed[pagedir].items() if rel.split("/")[1] == stack}
        rank = {m: n for n, m in enumerate(linked(st["readme"], "README.md"))}
        for module in sorted(members, key=lambda m: (rank.get(m, len(rank)), m)):
            stack_nav.append("    * [{}](../{}/{}.md)".format(
                glob_title(members[module], "dir"), pagedir, module))
        if st["install"] is not None:
            write_page("src/{}/INSTALL.md".format(stack), "{}/{}/index.md".format(INSTALL_OUTDIR, stack),
                       title, st["install"], syncmap)
            install_nav += ["* {}".format(title), "    * [Overview]({}/index.md)".format(stack)]
            for module, text in st["modules"].items():  # dict order = the table's order
                write_page("src/{}/{}/INSTALL.md".format(stack, module),
                           "{}/{}/{}.md".format(INSTALL_OUTDIR, stack, module), pretty_name(module), text, syncmap)
                install_nav.append("    * [{}]({}/{}.md)".format(pretty_name(module), stack, module))
    for outdir, lines in ((STACK_PAGES_DIR, stack_nav), (INSTALL_OUTDIR, install_nav)):
        os.makedirs(os.path.join(DOCS_DIR, outdir), exist_ok=True)
        with open(os.path.join(DOCS_DIR, outdir, "SUMMARY.md"), "w") as fh:
            fh.write("\n".join(lines) + "\n")
    print("WS0 sync: {} stacks -> docs/{}/, {} with install pages -> docs/{}/".format(
        len(stacks), STACK_PAGES_DIR, sum(1 for st in stacks.values() if st["install"] is not None), INSTALL_OUTDIR))

    # The Roadmap page is a view of the roadmap (scripts/roadmap_page.py): the published copy in
    # roadmap/, else ROADMAP.md; a file it cannot read fails the build rather than publishing a
    # half-empty page. Parentheses that only cite a design record or an issue go, as on every
    # synced page.
    try:
        page = roadmap_page.build(strip_history(roadmap_text), published=roadmap_published)
    except ValueError as exc:
        sys.exit("WS0 sync FAILED: {}".format(exc))
    os.makedirs(os.path.join(DOCS_DIR, "roadmap"), exist_ok=True)
    with open(os.path.join(DOCS_DIR, "roadmap", "index.md"), "w") as fh:
        fh.write(page)
    print("WS0 sync: {} -> docs/roadmap/index.md".format(roadmap_from))

    print("WS0 sync: OK ({}@{})".format(REPO, REF))


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        # Only the drift guard: every file the site reads is where the site expects it. Pages are
        # built into a scratch directory and thrown away, docs/ is not touched. For the source
        # repository's own tests: TAPPAAS_SOURCE_DIR=<checkout> sync-source.py --check
        DOCS_DIR = tempfile.mkdtemp(prefix="tappaas-docs-check-")
        try:
            main()
        finally:
            shutil.rmtree(DOCS_DIR, ignore_errors=True)
    elif sys.argv[1:]:
        sys.exit("usage: sync-source.py [--check]")
    else:
        main()
