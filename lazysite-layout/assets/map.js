/* The information map: TAPPaaS in the centre, its topics as branches that open
   and close, and a panel right of the map with the selected topic's details. Data: map.json,
   written by scripts/lazysite-site.py from map.yml. No dependencies. */
(function () {
  "use strict";
  var host = document.getElementById("infomap");
  if (!host) return;
  document.body.classList.add("mapview");

  var ver = document.currentScript ? document.currentScript.src.split("?")[1] : "";
  var NS = "http://www.w3.org/2000/svg";
  var HGAP = 44, VGAP = 9, MARGIN = 28, KMIN = 0.07, KMAX = 2.5;
  var COLORS = ["#00796b", "#1565c0", "#c62828", "#6a1b9a", "#b45309", "#2e7d32",
                "#3949ab", "#ad1457", "#6d4c41", "#00838f", "#455a64", "#7b5e00"];
  var still = matchMedia("(prefers-reduced-motion: reduce)").matches;

  function h(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function s(tag, attrs) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }

  fetch("/assets/tappaas/map.json" + (ver ? "?" + ver : ""))
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(start)
    .catch(function () { host.textContent = "The map could not be loaded."; });

  function start(data) {
    // ------------------------------------------------------------ the tree
    var all = [], byId = {};
    function build(d, parent, depth, branch) {
      var n = { d: d, parent: parent, depth: depth, kids: [], open: depth === 0, branch: branch,
                side: 1, shown: false, cx: 0, cy: 0, tx: 0, ty: 0 };
      all.push(n);
      byId[d.id || ""] = n;
      (d.children || []).forEach(function (c, i) {
        n.kids.push(build(c, n, depth + 1, depth === 0 ? i : branch));
      });
      return n;
    }
    var root = build(data, null, 0, -1);
    // Left of the centre, top to bottom: what to understand in order to install.
    // Right: concepts and reference.
    function setSide(n, side) { n.side = side; n.kids.forEach(function (k) { setSide(k, side); }); }
    root.kids.forEach(function (k) { setSide(k, k.d.side === "left" ? -1 : 1); });
    var rightKids = root.kids.filter(function (k) { return k.side > 0; }),
        leftKids = root.kids.filter(function (k) { return k.side < 0; });

    // ------------------------------------------------------------ the page
    host.textContent = "";
    var wrap = h("div", "mm");
    var panel = h("aside", "mm__panel");
    panel.setAttribute("aria-live", "polite");
    var find = h("input", "mm__find");
    find.type = "search"; find.placeholder = "Find a topic"; find.setAttribute("aria-label", "Find a topic in the map");
    var detail = h("div", "mm__detail");
    var hint = h("p", "mm__hint", "Select a topic to read about it; the round mark on a topic opens and closes its branch. " +
      "Trusted, Automated, Private and Resilient light up the topics that deliver that quality. " +
      "Drag to move the map. Pinch, or hold Ctrl and scroll, to zoom.");
    panel.appendChild(find); panel.appendChild(detail); panel.appendChild(hint);

    var canvas = h("div", "mm__canvas");
    var svg = s("svg", { role: "tree", "aria-label": "TAPPaaS information map" });
    var view = s("g", {}), linkLayer = s("g", {}), nodeLayer = s("g", {});
    view.appendChild(linkLayer); view.appendChild(nodeLayer); svg.appendChild(view);
    canvas.appendChild(svg);

    var tools = h("div", "mm__tools");
    function tool(label, title, fn) {
      var b = h("button", null, label);
      b.type = "button"; b.title = title; b.setAttribute("aria-label", title);
      b.addEventListener("click", fn);
      tools.appendChild(b);
    }
    tool("+", "Zoom in", function () { zoomBy(1.25); });
    tool("−", "Zoom out", function () { zoomBy(0.8); });
    tool("Fit", "Fit the map to the window", function () { fit(); animate(); });
    tool("Overview", "Open the first two levels of every branch", function () {
      all.forEach(function (n) { n.open = n.depth < 2; });
      if (sel && sel.depth > 2) { var a = sel; while (a.depth > 2) a = a.parent; select(a); }
      relayout(null); fit(); animate();
    });
    tool("Close all", "Close every branch", function () {
      all.forEach(function (n) { n.open = n === root; });
      if (sel && sel.depth > 1) { var a = sel; while (a.depth > 1) a = a.parent; select(a); }
      relayout(null); fit(); animate();
    });
    canvas.appendChild(tools);

    // The qualities: a view of the map. Choosing one lights up the topics that serve it.
    var quals = data.qualities || [], lens = null, qbar = h("div", "mm__quals"), qbtn = {};
    quals.forEach(function (q) {
      var b = h("button", null, q.label);
      b.type = "button"; b.title = "Show what makes TAPPaaS " + q.label.toLowerCase();
      b.setAttribute("aria-pressed", "false");
      b.addEventListener("click", function () { setLens(lens === q.id ? null : q.id); });
      qbtn[q.id] = b; qbar.appendChild(b);
    });
    if (quals.length) canvas.appendChild(qbar);
    function serves(n, id) { return (n.d.q || []).indexOf(id) >= 0; }
    function setLens(id) {
      lens = id;
      quals.forEach(function (q) { qbtn[q.id].setAttribute("aria-pressed", q.id === id ? "true" : "false"); });
      all.forEach(function (n) {
        var dim = !!id && n !== root && !serves(n, id);
        n.g.classList.toggle("mm-dim", dim);
        if (n.path) n.path.classList.toggle("mm-dim", dim);
      });
      if (!id) { showDetail(sel); return; }
      // open the way to every topic that names the quality itself
      all.forEach(function (n) { n.open = n === root; });
      all.forEach(function (n) {
        if (n.d.qe && serves(n, id)) for (var p = n.parent; p; p = p.parent) p.open = true;
      });
      if (!visible(sel)) select(root);
      relayout(null); fit(); animate();
      showQuality(id);
    }
    wrap.appendChild(canvas); wrap.appendChild(panel);
    host.appendChild(wrap);

    // ------------------------------------------------------------ the nodes
    var ctx = document.createElement("canvas").getContext("2d");
    var family = getComputedStyle(document.body).fontFamily;
    all.forEach(function (n) {
      var d = n.depth;
      n.fs = d === 0 ? 20 : d === 1 ? 15 : 13.5;
      ctx.font = (d < 2 ? 600 : 400) + " " + n.fs + "px " + family;
      n.h = d === 0 ? 54 : d === 1 ? 36 : 28;
      n.w = Math.ceil(ctx.measureText(n.d.label).width) + (d === 0 ? 86 : d === 1 ? 34 : 26);

      var g = s("g", { "class": "mm-node mm-d" + Math.min(d, 2) + (n.d.status === "planned" ? " mm-planned" : ""),
                       role: "treeitem", tabindex: "-1", "aria-label": n.d.label });
      if (n.branch >= 0) g.style.setProperty("--c", COLORS[n.branch % COLORS.length]);
      g.appendChild(s("rect", { x: -n.w / 2, y: -n.h / 2, width: n.w, height: n.h, rx: d < 2 ? n.h / 2 : 8 }));
      var tx = 0;
      if (d === 0) {
        g.appendChild(s("circle", { cx: -n.w / 2 + 27, cy: 0, r: 20, "class": "mm-logo" }));
        g.appendChild(s("image", { href: "/assets/tappaas/tappaas-icon.png", x: -n.w / 2 + 9, y: -18, width: 36, height: 36 }));
        tx = 21;
      }
      var t = s("text", { x: tx, y: 0, "text-anchor": "middle", "dominant-baseline": "central", "font-size": n.fs });
      t.textContent = n.d.label;
      g.appendChild(t);
      if (n.kids.length && d > 0) {
        var tg = s("g", { "class": "mm-tog", transform: "translate(" + n.side * n.w / 2 + ",0)" });
        tg.appendChild(s("circle", { r: 9 }));
        n.togText = s("text", { "text-anchor": "middle", "dominant-baseline": "central", "font-size": 10.5 });
        tg.appendChild(n.togText);
        g.appendChild(tg);
      }
      g.style.display = "none";
      g.__n = n; n.g = g;
      nodeLayer.appendChild(g);
      if (n.parent) {
        n.path = s("path", { "class": "mm-link" });
        n.path.style.setProperty("--c", COLORS[n.branch % COLORS.length]);
        n.path.style.display = "none";
        linkLayer.appendChild(n.path);
      }
    });

    // ------------------------------------------------------------ layout
    function extent(n) {
      var own = n.h + VGAP;
      if (!n.open || !n.kids.length) return (n.ext = own);
      var sum = 0;
      n.kids.forEach(function (k) { sum += extent(k); });
      return (n.ext = Math.max(own, sum));
    }
    function place(n, edge, top) {
      n.tx = edge + n.side * n.w / 2;
      n.ty = top + n.ext / 2;
      if (!n.open || !n.kids.length) return;
      var sum = 0;
      n.kids.forEach(function (k) { sum += k.ext; });
      var y = top + (n.ext - sum) / 2;
      n.kids.forEach(function (k) { place(k, edge + n.side * (n.w + HGAP), y); y += k.ext; });
    }
    function layout() {
      root.tx = 0; root.ty = 0;
      [[rightKids, 1], [leftKids, -1]].forEach(function (p) {
        var sum = 0;
        p[0].forEach(function (k) { sum += extent(k); });
        var y = -sum / 2;
        p[0].forEach(function (k) { place(k, p[1] * (root.w / 2 + HGAP + 10), y); y += k.ext; });
      });
    }
    function visible(n) { for (var p = n.parent; p; p = p.parent) if (!p.open) return false; return true; }

    var cam = { x: 0, y: 0, k: 1, tx: 0, ty: 0, tk: 1 };
    function size() { return { w: canvas.clientWidth || 800, h: canvas.clientHeight || 600 }; }

    // Lay the tree out again. `anchor` keeps its place on the screen.
    function relayout(anchor) {
      var ox = anchor ? anchor.tx : 0, oy = anchor ? anchor.ty : 0;
      layout();
      all.forEach(function (n) {
        var vis = visible(n);
        if (vis && !n.shown) {
          var p = n.parent;
          while (p && !p.shown) p = p.parent;
          n.cx = p ? p.cx : 0; n.cy = p ? p.cy : 0;
        }
        n.shown = vis;
        n.g.style.display = vis ? "" : "none";
        if (n.path) n.path.style.display = vis ? "" : "none";
        if (n.kids.length) n.g.setAttribute("aria-expanded", n.open ? "true" : "false");
        if (n.togText) n.togText.textContent = n.open ? "−" : String(n.kids.length);
      });
      if (anchor) {
        cam.tx += (ox - anchor.tx) * cam.tk;
        cam.ty += (oy - anchor.ty) * cam.tk;
      }
    }

    // Move the view as little as needed to show `n` and, when open, its children.
    function ensure(n) {
      var sz = size(), list = [n].concat(n.open ? n.kids : []);
      var x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
      list.forEach(function (m) {
        x0 = Math.min(x0, m.tx - m.w / 2 - 10); x1 = Math.max(x1, m.tx + m.w / 2 + 10);
        y0 = Math.min(y0, m.ty - m.h / 2); y1 = Math.max(y1, m.ty + m.h / 2);
      });
      var k = cam.tk;
      function shift(lo, hi, len, keepLo) {
        lo = lo * k; hi = hi * k;
        if (hi - lo > len - 2 * MARGIN) return keepLo ? MARGIN - lo : len - MARGIN - hi;
        return null;
      }
      var a = cam.tx + x0 * k, b = cam.tx + x1 * k, dx = shift(x0, x1, sz.w, n.side > 0);
      if (dx !== null) cam.tx = dx;
      else if (a < MARGIN) cam.tx += MARGIN - a;
      else if (b > sz.w - MARGIN) cam.tx -= b - (sz.w - MARGIN);
      a = cam.ty + y0 * k; b = cam.ty + y1 * k;
      if ((y1 - y0) * k > sz.h - 2 * MARGIN) cam.ty = sz.h / 2 - n.ty * k;
      else if (a < MARGIN) cam.ty += MARGIN - a;
      else if (b > sz.h - MARGIN) cam.ty -= b - (sz.h - MARGIN);
    }

    function fit() {
      var sz = size(), x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
      all.forEach(function (n) {
        if (!n.shown) return;
        x0 = Math.min(x0, n.tx - n.w / 2 - 10); x1 = Math.max(x1, n.tx + n.w / 2 + 10);
        y0 = Math.min(y0, n.ty - n.h / 2); y1 = Math.max(y1, n.ty + n.h / 2);
      });
      var k = Math.min((sz.w - 2 * MARGIN) / (x1 - x0), (sz.h - 2 * MARGIN) / (y1 - y0), 1.15);
      cam.tk = Math.max(KMIN, k);
      cam.tx = sz.w / 2 - (x0 + x1) / 2 * cam.tk;
      cam.ty = sz.h / 2 - (y0 + y1) / 2 * cam.tk;
    }

    // ------------------------------------------------------------ drawing
    function draw() {
      view.setAttribute("transform", "translate(" + cam.x + "," + cam.y + ") scale(" + cam.k + ")");
      all.forEach(function (n) {
        if (!n.shown) return;
        n.g.setAttribute("transform", "translate(" + n.cx + "," + n.cy + ")");
        if (!n.path) return;
        var p = n.parent;
        var ax = p.cx + n.side * p.w / 2, ay = p.cy, bx = n.cx - n.side * n.w / 2, by = n.cy, mx = (ax + bx) / 2;
        n.path.setAttribute("d", "M" + ax + "," + ay + "C" + mx + "," + ay + " " + mx + "," + by + " " + bx + "," + by);
      });
    }
    var raf = 0;
    function animate(instant) {
      cancelAnimationFrame(raf);
      var from = all.map(function (n) { return [n.cx, n.cy]; });
      var c0 = { x: cam.x, y: cam.y, k: cam.k }, t0 = performance.now(), dur = instant || still ? 0 : 260;
      (function step(now) {
        var t = dur ? Math.min(1, (now - t0) / dur) : 1, e = 1 - Math.pow(1 - t, 3);
        all.forEach(function (n, i) {
          n.cx = from[i][0] + (n.tx - from[i][0]) * e;
          n.cy = from[i][1] + (n.ty - from[i][1]) * e;
        });
        cam.x = c0.x + (cam.tx - c0.x) * e; cam.y = c0.y + (cam.ty - c0.y) * e; cam.k = c0.k + (cam.tk - c0.k) * e;
        draw();
        if (t < 1) raf = requestAnimationFrame(step);
      })(t0);
    }
    function zoomAt(f, px, py, instant) {
      var k = Math.max(KMIN, Math.min(KMAX, cam.tk * f)), r = k / cam.tk;
      cam.tx = px - (px - cam.tx) * r; cam.ty = py - (py - cam.ty) * r; cam.tk = k;
      animate(instant);
    }
    function zoomBy(f) { var sz = size(); zoomAt(f, sz.w / 2, sz.h / 2); }

    // ------------------------------------------------------------ selection
    var sel = null;
    function setOpen(n, open) {
      if (!n.kids.length || n === root || n.open === open) return;
      n.open = open;
      if (!open && sel && sel !== n) {             // the selection never sits in a closed branch
        for (var p = sel.parent; p; p = p.parent) if (p === n) { select(n); break; }
      }
      relayout(n);
      if (open) ensure(n);
      animate();
    }
    function select(n, quiet) {
      if (sel) { sel.g.classList.remove("mm-sel"); sel.g.setAttribute("tabindex", "-1"); sel.g.removeAttribute("aria-selected"); }
      sel = n;
      n.g.classList.add("mm-sel"); n.g.setAttribute("tabindex", "0"); n.g.setAttribute("aria-selected", "true");
      showDetail(n);
      if (!quiet) history.replaceState(null, "", n === root ? location.pathname : "#" + n.d.id);
    }
    // Open the way to `n`, select it and bring it into view.
    function reveal(n, focus) {
      for (var p = n.parent; p; p = p.parent) p.open = true;
      relayout(null);
      select(n);
      ensure(n);
      animate();
      if (focus) n.g.focus({ preventScroll: true });
    }

    // ------------------------------------------------------------ the panel
    function crumbs(n) {
      var out = [];
      for (var p = n.parent; p; p = p.parent) out.unshift(p);
      return out;
    }
    function topicButton(n, cls) {
      var b = h("button", cls, n.d.label);
      b.type = "button";
      b.addEventListener("click", function () { reveal(n); });
      return b;
    }
    function qualityChips(list) {
      var box = h("p", "mm__chips");
      list.forEach(function (id) {
        var q = quals.filter(function (x) { return x.id === id; })[0];
        if (!q) return;
        var b = h("button", lens === id ? "on" : null, q.label);
        b.type = "button"; b.title = "Show what makes TAPPaaS " + q.label.toLowerCase();
        b.addEventListener("click", function () { setLens(id); });
        box.appendChild(b);
      });
      return box;
    }
    function showQuality(id) {
      var q = quals.filter(function (x) { return x.id === id; })[0];
      detail.textContent = "";
      detail.appendChild(h("p", "mm__crumbs", "A quality of TAPPaaS"));
      detail.appendChild(h("h2", null, q.label));
      q.text.split(/\n\s*\n/).forEach(function (para) { if (para.trim()) detail.appendChild(h("p", null, para.trim())); });
      detail.appendChild(h("h3", null, "What delivers it"));
      var ul = h("ul", "mm__hits");
      all.forEach(function (n) {
        if (!n.d.qe || !serves(n, id)) return;
        var li = h("li");
        li.appendChild(topicButton(n));
        var where = crumbs(n).slice(1).map(function (p) { return p.d.label; }).join(" \u203a ");
        if (where) li.appendChild(h("small", null, where));
        ul.appendChild(li);
      });
      detail.appendChild(ul);
      var back = h("button", "mm__clear", "Show the whole map again");
      back.type = "button";
      back.addEventListener("click", function () { setLens(null); });
      detail.appendChild(back);
      panel.scrollTop = 0;
    }
    function showDetail(n) {
      detail.textContent = "";
      var path = crumbs(n);
      if (path.length) {
        var nav = h("nav", "mm__crumbs");
        nav.setAttribute("aria-label", "Where this topic sits");
        path.forEach(function (p) { nav.appendChild(topicButton(p)); nav.appendChild(document.createTextNode(" › ")); });
        detail.appendChild(nav);
      }
      var title = h("h2", null, n.d.label);
      if (n.branch >= 0) title.style.setProperty("--c", COLORS[n.branch % COLORS.length]);
      detail.appendChild(title);
      if (n !== root && n.d.q && n.d.q.length) detail.appendChild(qualityChips(n.d.q));
      if (n.d.status === "planned") detail.appendChild(h("p", "mm__status", "Planned, not in the release yet"));
      String(n.d.text || "").split(/\n\s*\n/).forEach(function (para) {
        if (para.trim()) detail.appendChild(h("p", null, para.trim()));
      });
      if (n.d.action) {
        var cta = h("a", "mm__cta", n.d.action.label);
        cta.href = n.d.action.url;
        detail.appendChild(cta);
      }
      if (n === root && quals.length) {
        detail.appendChild(h("h3", null, "The qualities at its heart"));
        detail.appendChild(qualityChips(quals.map(function (q) { return q.id; })));
      }
      if (n.d.links && n.d.links.length) {
        detail.appendChild(h("h3", null, "Read more"));
        var ul = h("ul", "mm__links");
        n.d.links.forEach(function (l) {
          var li = h("li"), a = h("a", null, l.label);
          a.href = l.url;
          if (/^https?:/.test(l.url)) { a.target = "_blank"; a.rel = "noopener"; a.className = "mm__ext"; }
          li.appendChild(a); ul.appendChild(li);
        });
        detail.appendChild(ul);
      }
      if (n.kids.length) {
        detail.appendChild(h("h3", null, n === root ? "Branches" : "In this branch"));
        var kl = h("ul", "mm__kids");
        n.kids.forEach(function (k) { var li = h("li"); li.appendChild(topicButton(k)); kl.appendChild(li); });
        detail.appendChild(kl);
      }
      panel.scrollTop = 0;
    }
    find.addEventListener("input", function () {
      var q = find.value.trim().toLowerCase();
      if (q.length < 2) { showDetail(sel); return; }
      var words = q.split(/\s+/), hits = [];
      all.forEach(function (n) {
        if (n === root) return;
        var label = n.d.label.toLowerCase(), text = (n.d.text || "").toLowerCase();
        if (!words.every(function (w) { return label.indexOf(w) >= 0 || text.indexOf(w) >= 0; })) return;
        hits.push([words.every(function (w) { return label.indexOf(w) >= 0; }) ? 0 : 1, n]);
      });
      hits.sort(function (a, b) { return a[0] - b[0]; });
      detail.textContent = "";
      detail.appendChild(h("h3", null, hits.length ? "Topics found" : "No topic found"));
      var ul = h("ul", "mm__hits");
      hits.slice(0, 30).forEach(function (hit) {
        var n = hit[1], li = h("li"), b = h("button", null, n.d.label);
        b.type = "button";
        b.addEventListener("click", function () { find.value = ""; reveal(n); });
        li.appendChild(b);
        li.appendChild(h("small", null, crumbs(n).slice(1).map(function (p) { return p.d.label; }).join(" › ")));
        ul.appendChild(li);
      });
      detail.appendChild(ul);
    });

    // ------------------------------------------------------------ pointer
    var ptrs = {}, drag = null, moved = false;
    function local(e) { var r = canvas.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; }
    svg.addEventListener("pointerdown", function (e) {
      if (e.button) return;
      ptrs[e.pointerId] = local(e);
      var ids = Object.keys(ptrs);
      moved = ids.length > 1;
      if (ids.length === 1) drag = { x: e.clientX, y: e.clientY, cx: cam.tx, cy: cam.ty, on: false };
      else { drag = null; var a = ptrs[ids[0]], b = ptrs[ids[1]]; ptrs.dist = Math.hypot(a.x - b.x, a.y - b.y); }
    });
    svg.addEventListener("pointermove", function (e) {
      if (!(e.pointerId in ptrs)) return;
      ptrs[e.pointerId] = local(e);
      var ids = Object.keys(ptrs).filter(function (k) { return k !== "dist"; });
      if (ids.length === 2) {
        var a = ptrs[ids[0]], b = ptrs[ids[1]], dist = Math.hypot(a.x - b.x, a.y - b.y);
        if (ptrs.dist) zoomAt(dist / ptrs.dist, (a.x + b.x) / 2, (a.y + b.y) / 2, true);
        ptrs.dist = dist;
        return;
      }
      if (!drag) return;
      var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!drag.on && Math.hypot(dx, dy) < 5) return;
      if (!drag.on) { drag.on = true; moved = true; svg.setPointerCapture(e.pointerId); canvas.classList.add("mm--drag"); }
      cam.tx = drag.cx + dx; cam.ty = drag.cy + dy;
      animate(true);
    });
    function release(e) {
      delete ptrs[e.pointerId]; delete ptrs.dist;
      drag = null;
      canvas.classList.remove("mm--drag");
    }
    svg.addEventListener("pointerup", release);
    svg.addEventListener("pointercancel", release);
    svg.addEventListener("click", function (e) {
      if (moved) { moved = false; return; }
      var g = e.target.closest ? e.target.closest(".mm-node") : null;
      if (!g) return;
      var n = g.__n;
      if (e.target.closest(".mm-tog")) { setOpen(n, !n.open); return; }
      select(n);
      if (n.kids.length && !n.open) setOpen(n, true); else { ensure(n); animate(); }
    });
    canvas.addEventListener("wheel", function (e) {
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) {
        var p = local(e);
        zoomAt(Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.01)), p.x, p.y, true);
      } else {
        var unit = e.deltaMode ? 30 : 1;
        cam.tx -= e.deltaX * unit; cam.ty -= e.deltaY * unit;
        animate(true);
      }
    }, { passive: false });

    // ------------------------------------------------------------ keyboard
    function go(n) { if (n) { select(n); ensure(n); animate(); n.g.focus({ preventScroll: true }); } }
    function sibling(n, step) {
      var list = !n.parent ? [n] : n.parent === root ? (n.side > 0 ? rightKids : leftKids) : n.parent.kids;
      return list[list.indexOf(n) + step];
    }
    svg.addEventListener("keydown", function (e) {
      var g = e.target.closest ? e.target.closest(".mm-node") : null;
      if (!g) return;
      var n = g.__n, key = e.key;
      var outward = (key === "ArrowRight" && n.side > 0) || (key === "ArrowLeft" && n.side < 0);
      var inward = (key === "ArrowLeft" && n.side > 0) || (key === "ArrowRight" && n.side < 0);
      if (n === root && (key === "ArrowRight" || key === "ArrowLeft")) go(key === "ArrowRight" ? rightKids[0] : leftKids[0]);
      else if (outward) { if (n.kids.length && !n.open) setOpen(n, true); else go(n.kids[0]); }
      else if (inward) go(n.parent);
      else if (key === "ArrowDown") go(sibling(n, 1));
      else if (key === "ArrowUp") go(sibling(n, -1));
      else if (key === "Home") go(root);
      else if (key === "Enter" || key === " ") { if (n.kids.length && n !== root) setOpen(n, !n.open); }
      else return;
      e.preventDefault();
    });

    // ------------------------------------------------------------ first view
    function fromHash() {
      var id = decodeURIComponent(location.hash.replace(/^#/, ""));
      return id && byId[id] ? byId[id] : null;
    }
    var first = fromHash();
    if (first) for (var p = first.parent; p; p = p.parent) p.open = true;
    relayout(null);
    all.forEach(function (n) { n.cx = n.tx; n.cy = n.ty; });
    select(first || root, true);
    fit();
    animate(true);
    window.addEventListener("hashchange", function () { var n = fromHash(); if (n && n !== sel) reveal(n); });
    var rz = 0;
    window.addEventListener("resize", function () { clearTimeout(rz); rz = setTimeout(function () { ensure(sel); animate(); }, 150); });
  }
})();
