/* PST-EE-Forever-Assets showcase: gallery, full-window viewer and comparison slider. No dependencies. */
(function () {
  "use strict";

  var gallery = null;
  var galleryPromise = null;

  function loadGallery() {
    // the pages load the manifest as a plain script (window.GALLERY): no fetch, no server needed
    if (window.GALLERY) { gallery = window.GALLERY; return Promise.resolve(gallery); }
    if (!galleryPromise) {
      galleryPromise = fetch("assets/data/gallery.json")
        .then(function (r) { if (!r.ok) throw new Error("gallery.json " + r.status); return r.json(); })
        .then(function (d) { gallery = d; return d; })
        .catch(function (e) { console.error(e); gallery = { categories: [], items: [] }; return gallery; });
    }
    return galleryPromise;
  }

  function catTitle(id) {
    var c = (gallery && gallery.categories || []).filter(function (c) { return c.id === id; })[0];
    return c ? c.title : id;
  }

  function el(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html !== undefined && html !== null) e.innerHTML = html;
    return e;
  }

  function button(cls, label, title, fn) {
    var b = el("button", cls);
    b.type = "button";
    b.textContent = label;
    if (title) { b.title = title; b.setAttribute("aria-label", title); }
    b.addEventListener("click", fn);
    return b;
  }

  function subOf(it) {
    if (it.category === "encounters" && it.origin) return "From " + (gallery.origins || {})[it.origin];
    return catTitle(it.category) + (it.category === "areas" ? " · " + it.id.toUpperCase() : "");
  }

  /* ---------------------------------------------------------------- picture stage
     One picture, or an original / rebuilt pair under a slider, with zoom and pan. The cards on the
     before/after page and the full-window viewer both use it. */

  function buildStage(item, opts) {
    opts = opts || {};
    var big = !!opts.big;                       // the full-window viewer
    var pair = !!item.original;
    var root = el("div", "stage" + (pair ? " pair" : ""));
    var paneL = el("div", "pane left"), paneR = el("div", "pane right");
    var imgR = el("img"), imgL = pair ? el("img") : null;
    var imgs = pair ? [imgL, imgR] : [imgR];
    var pos = 50, scale = 1, tx = 0, ty = 0, listeners = [], dead = false;

    imgs.forEach(function (im) {
      im.draggable = false;
      im.loading = opts.lazy ? "lazy" : "eager";
      im.decoding = "sync";      // async: Chrome sometimes never paints the clipped side
      im.addEventListener("error", function () { if (!dead) note.textContent = "This picture did not load."; });
    });
    imgR.alt = item.name + (pair ? ", rebuilt" : "");
    if (pair) imgL.alt = item.name + ", original";

    var note = el("div", "note");
    note.setAttribute("aria-live", "polite");
    if (pair) { paneL.appendChild(imgL); root.appendChild(paneL); }
    paneR.appendChild(imgR);
    root.appendChild(paneR);

    if (big) {
      // small art is not blown up past three times its size; both sides get the same limit
      imgR.addEventListener("load", function () {
        if (item.category === "areas") return;
        imgs.forEach(function (im) {
          im.style.maxWidth = imgR.naturalWidth * 3 + "px";
          im.style.maxHeight = imgR.naturalHeight * 3 + "px";
        });
      }, { once: true });
    }
    imgR.src = (big && item.full_image) || item.animation || item.image;
    if (pair) imgL.src = (big && item.full_original) || item.original;

    // areas: the medium picture shows at once, the big one replaces it when it is in
    if (big && item.huge_image && !window.matchMedia("(max-width: 860px)").matches) {
      note.textContent = "Loading full resolution…";
      var h = [item.huge_image, item.huge_original].map(function (src) {
        var im = new Image();
        im.src = src;
        return im.decode().then(function () { return im.src; });
      });
      Promise.all(h).then(function (src) {
        if (dead) return;
        imgR.src = src[0];
        if (pair) imgL.src = src[1];
        note.textContent = "";
      }).catch(function () { if (!dead) note.textContent = ""; });
    }

    var handle = null;
    if (pair) {
      handle = el("div", "handle");
      handle.tabIndex = 0;
      handle.setAttribute("role", "slider");
      handle.setAttribute("aria-label", "Comparison position");
      handle.setAttribute("aria-valuemin", "0");
      handle.setAttribute("aria-valuemax", "100");
      root.appendChild(handle);
      root.appendChild(el("div", "tag left", "Original"));
      root.appendChild(el("div", "tag right", "Rebuilt"));
      handle.addEventListener("keydown", function (ev) {
        var d = ev.shiftKey ? 10 : 2;
        if (ev.key === "ArrowLeft") setPos(pos - d);
        else if (ev.key === "ArrowRight") setPos(pos + d);
        else if (ev.key === "Home") setPos(0);
        else if (ev.key === "End") setPos(100);
        else return;
        ev.preventDefault();
        ev.stopPropagation();
      });
    }
    root.appendChild(note);

    function setPos(p) {
      pos = Math.max(0, Math.min(100, p));
      root.style.setProperty("--pos", pos + "%");
      if (handle) handle.setAttribute("aria-valuenow", String(Math.round(pos)));
    }
    setPos(50);

    function apply() {
      var mx = paneR.clientWidth * (scale - 1) / 2, my = paneR.clientHeight * (scale - 1) / 2;
      tx = Math.max(-mx, Math.min(mx, tx));
      ty = Math.max(-my, Math.min(my, ty));
      imgs.forEach(function (im) {
        im.style.transform = scale === 1 ? "" : "translate(" + tx + "px," + ty + "px) scale(" + scale + ")";
      });
      root.classList.toggle("zoomed", scale > 1);
      listeners.forEach(function (f) { f(scale); });
    }

    // keep the point under the pointer where it is
    function zoomTo(s, cx, cy) {
      s = Math.max(1, Math.min(12, s));
      if (s < 1.02) s = 1;
      var r = paneR.getBoundingClientRect(), px = 0, py = 0;
      if (cx !== undefined) {
        if (cx < r.left) r = paneL.getBoundingClientRect();     // side by side: the left half
        px = cx - (r.left + r.width / 2);
        py = cy - (r.top + r.height / 2);
      }
      tx = px - (px - tx) * s / scale;
      ty = py - (py - ty) * s / scale;
      scale = s;
      apply();
    }

    root.addEventListener("wheel", function (ev) {
      if (!big && scale === 1) return;          // on a card the wheel scrolls the page until it is zoomed
      ev.preventDefault();
      zoomTo(scale * Math.exp(-ev.deltaY * (ev.deltaMode === 1 ? 0.05 : 0.0016)), ev.clientX, ev.clientY);
    }, { passive: false });
    root.addEventListener("dblclick", function (ev) {
      if (ev.target === handle) return;
      zoomTo(scale > 1 ? 1 : 3, ev.clientX, ev.clientY);
    });

    var pts = {}, mode = null, lastX = 0, lastY = 0, spread = 0;
    function two() {
      var k = Object.keys(pts), a = pts[k[0]], b = pts[k[1]];
      return { d: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
    }
    function slide(ev) {
      var r = root.getBoundingClientRect();
      setPos((ev.clientX - r.left) / r.width * 100);
    }
    root.addEventListener("pointerdown", function (ev) {
      if (ev.button) return;
      pts[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
      root.setPointerCapture(ev.pointerId);
      lastX = ev.clientX; lastY = ev.clientY;
      if (Object.keys(pts).length === 2) { mode = "pinch"; spread = two().d; return; }
      if (ev.target === handle) mode = "slide";
      else if (scale > 1) mode = "pan";
      else mode = pair && !root.classList.contains("sbs") ? "slide" : null;
      if (mode === "slide") slide(ev);
      root.classList.toggle("panning", mode === "pan");
    });
    root.addEventListener("pointermove", function (ev) {
      if (!pts[ev.pointerId]) return;
      pts[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
      if (mode === "slide") slide(ev);
      else if (mode === "pan") {
        tx += ev.clientX - lastX; ty += ev.clientY - lastY;
        apply();
      } else if (mode === "pinch" && Object.keys(pts).length === 2) {
        var t = two();
        if (spread) zoomTo(scale * t.d / spread, t.x, t.y);
        spread = t.d;
      }
      lastX = ev.clientX; lastY = ev.clientY;
    });
    function up(ev) {
      delete pts[ev.pointerId];
      if (!Object.keys(pts).length) mode = null;
      else if (mode === "pinch") mode = "held";
      root.classList.remove("panning");
    }
    root.addEventListener("pointerup", up);
    root.addEventListener("pointercancel", up);

    var controls = [];
    if (pair) {
      var bSbs = button("mini", "Side by side", "", function () {
        var on = root.classList.toggle("sbs");
        bSbs.setAttribute("aria-pressed", String(on));
        zoomTo(1);
      });
      bSbs.setAttribute("aria-pressed", "false");
      controls.push(bSbs);
    }
    var bOut = button("mini sq", "−", "Zoom out", function () { zoomTo(scale / 1.6); });
    var bIn = button("mini sq", "+", "Zoom in", function () { zoomTo(scale * 1.6); });
    listeners.push(function (s) { bOut.disabled = s <= 1; bIn.disabled = s >= 12; });
    controls.push(bOut, bIn);
    apply();

    return {
      el: root, controls: controls,
      zoomIn: function () { zoomTo(scale * 1.6); },
      zoomOut: function () { zoomTo(scale / 1.6); },
      reset: function () { zoomTo(1); },
      refit: apply,
      destroy: function () { dead = true; }
    };
  }

  /* ---------------------------------------------------------------- viewer (whole window) */

  var lb = null, lbItems = [], lbIndex = 0, lbStage = null, lbBack = null, lbPushed = false;

  function lbOpen() { return !!lb && lb.classList.contains("open"); }

  function ensureLightbox() {
    if (lb) return;
    lb = el("div", "lightbox");
    lb.tabIndex = -1;
    lb.setAttribute("role", "dialog");
    lb.setAttribute("aria-modal", "true");
    lb.setAttribute("aria-label", "Picture viewer");
    lb.innerHTML =
      '<div class="top"><div class="cap"><b></b><span class="sub"></span></div><div class="tools"></div></div>' +
      '<div class="view"></div><p class="desc"></p>';
    var view = lb.querySelector(".view");
    view.appendChild(el("div", "slot"));
    view.appendChild(button("navbtn prev", "‹", "Previous picture", function () { step(-1); }));
    view.appendChild(button("navbtn next", "›", "Next picture", function () { step(1); }));
    document.body.appendChild(lb);

    document.addEventListener("keydown", function (ev) {
      if (!lbOpen() || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      if (ev.key === "Escape") closeLightbox();
      else if (ev.key === "ArrowLeft") step(-1);
      else if (ev.key === "ArrowRight") step(1);
      else if (ev.key === "+" || ev.key === "=") lbStage.zoomIn();
      else if (ev.key === "-") lbStage.zoomOut();
      else if (ev.key === "0") lbStage.reset();
      else return;
      ev.preventDefault();
    });
    // Back closes the viewer
    window.addEventListener("popstate", function () { if (lbOpen()) hideLightbox(); });
    window.addEventListener("resize", function () { if (lbOpen()) lbStage.refit(); });
  }

  function setHash(id, push) {
    try {
      history[push ? "pushState" : "replaceState"](null, "", id ? "#" + id : location.pathname + location.search);
    } catch (e) { /* opened straight from disk in a browser that forbids it */ }
  }

  function openLightbox(items, index, fromLink) {
    ensureLightbox();
    lbItems = items; lbIndex = index || 0;
    lbBack = document.activeElement;
    lb.classList.add("open");
    lb.classList.toggle("single", items.length < 2);
    document.documentElement.classList.add("viewing");
    Array.prototype.forEach.call(document.body.children, function (n) { if (n !== lb) n.inert = true; });
    lbPushed = !fromLink;
    if (lbPushed) setHash(items[lbIndex].id, true);
    renderLightbox();
    lb.focus();
  }

  function hideLightbox() {
    if (document.fullscreenElement) document.exitFullscreen();
    lb.classList.remove("open");
    lbStage.destroy();
    lb.querySelector(".slot").innerHTML = "";
    document.documentElement.classList.remove("viewing");
    Array.prototype.forEach.call(document.body.children, function (n) { n.inert = false; });
    if (lbBack && lbBack.focus) lbBack.focus({ preventScroll: true });
  }

  function closeLightbox() {
    hideLightbox();
    if (lbPushed) history.back(); else setHash("", false);
  }

  function step(d) {
    if (lbItems.length < 2) return;
    lbIndex = (lbIndex + d + lbItems.length) % lbItems.length;
    setHash(lbItems[lbIndex].id, false);
    renderLightbox();
  }

  function toggleFullscreen() {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (lb.requestFullscreen) lb.requestFullscreen().catch(function () {});
  }

  function renderLightbox() {
    var it = lbItems[lbIndex];
    if (lbStage) lbStage.destroy();
    lbStage = buildStage(it, { big: true });
    var slot = lb.querySelector(".slot");
    slot.innerHTML = "";
    slot.appendChild(lbStage.el);
    lb.querySelector(".cap b").textContent = it.name;
    lb.querySelector(".cap .sub").textContent = subOf(it) +
      (lbItems.length > 1 ? " · " + (lbIndex + 1) + " of " + lbItems.length : "");
    lb.querySelector(".desc").textContent = it.description || "";
    var tools = lb.querySelector(".tools");
    tools.innerHTML = "";
    lbStage.controls.forEach(function (c) { tools.appendChild(c); });
    if (lb.requestFullscreen) tools.appendChild(button("mini fs", "Fullscreen", "", toggleFullscreen));
    tools.appendChild(button("mini", "Close ✕", "Close (Esc)", closeLightbox));
  }

  /* ---------------------------------------------------------------- comparison card */

  function buildCompare(item, opts) {
    var wrap = el("div", "compare");
    var stage = buildStage(item, { lazy: (opts.index || 0) >= 6 });
    wrap.appendChild(stage.el);
    var bar = el("div", "bar", '<span class="title"></span>');
    bar.querySelector(".title").textContent = item.name;
    if (item.category === "encounters") bar.querySelector(".title").appendChild(el("small", null, subOf(item)));
    stage.controls.forEach(function (c) { bar.appendChild(c); });
    bar.appendChild(button("mini", "Full size", "View " + item.name + " full size", function () {
      var list = opts.list ? opts.list() : [item];
      openLightbox(list, Math.max(0, list.indexOf(item)));
    }));
    wrap.appendChild(bar);
    return wrap;
  }

  /* ---------------------------------------------------------------- gallery */

  function letterOf(name) {
    var c = String(name).replace(/^(Effect|Area animation|Area)\s+/, "").charAt(0).toUpperCase();
    return /[A-Z]/.test(c) ? c : "#";
  }

  var LETTERS = [["A–F", "A", "F"], ["G–M", "G", "M"], ["N–S", "N", "S"], ["T–Z", "T", "Z"]];

  function inRange(it, r) {
    var c = letterOf(it.name);
    return c >= r[1] && c <= r[2];
  }

  function cardFor(it, listOf, index) {
    var card = el("div", "card" + (it.category === "paperdolls" ? " tall" : it.category === "areas" ? " wide" : ""));
    var frame = el("div", "frame");
    var img = el("img");
    img.loading = index < 9 ? "eager" : "lazy";
    img.decoding = "async";
    img.src = it.animation || it.image;
    img.alt = "";                              // the button below carries the name
    frame.appendChild(img);
    card.appendChild(frame);
    var meta = el("div", "meta", '<div class="name"></div><div class="sub"></div>');
    meta.querySelector(".name").textContent = it.name;
    meta.querySelector(".sub").textContent = subOf(it);
    card.appendChild(meta);
    var hit = el("button", "zoomhit");
    hit.setAttribute("aria-label", "View " + it.name);
    hit.addEventListener("click", function () {
      var list = listOf();
      openLightbox(list, Math.max(0, list.indexOf(it)));
    });
    card.appendChild(hit);
    return card;
  }

  // A row of filter chips. Only choices that have something in them are drawn, and a row with a
  // single choice is not drawn at all.
  function chipRow(host, allLabel, choices, current, pick) {
    host.innerHTML = "";
    host.hidden = choices.length < 2;
    if (host.hidden) return;
    var total = choices.reduce(function (n, c) { return n + c.n; }, 0);
    [{ id: "all", title: allLabel, n: total }].concat(choices).forEach(function (c) {
      var chip = button("chip", c.title, "", function () {
        pick(c.id);
        var again = host.querySelector('[data-id="' + c.id + '"]');   // the row was redrawn: keep the focus
        if (again) again.focus();
      });
      chip.setAttribute("data-id", c.id);
      chip.appendChild(el("i", null, String(c.n)));
      chip.setAttribute("aria-pressed", String(c.id === current));
      host.appendChild(chip);
    });
  }

  function mountGallery(root) {
    var compare = root.getAttribute("data-mode") === "compare";
    var only = (root.getAttribute("data-filter") || "").split(",")
      .filter(function (c) { return c && c !== "all"; });
    var featured = root.getAttribute("data-featured") === "true";
    var byOrigin = root.getAttribute("data-group") === "origin";   // PST / BG2 / IWD instead of categories

    loadGallery().then(function (g) {
      var all = g.items.filter(function (it) {
        return (!only.length || only.indexOf(it.category) >= 0) &&
          (!featured || it.featured) && (!compare || it.original);
      });
      var groups = byOrigin
        ? Object.keys(g.origins).map(function (k) { return { id: k, title: g.origins[k] }; })
        : g.categories;
      var keyOf = function (it) { return byOrigin ? it.origin : it.category; };
      var state = { group: "all", letter: "all" }, shown = [];

      var filters = el("div", "filters");
      var rowG = el("div", "chips"), rowL = el("div", "chips small");
      rowG.setAttribute("role", "group"); rowG.setAttribute("aria-label", byOrigin ? "Game" : "Category");
      rowL.setAttribute("role", "group"); rowL.setAttribute("aria-label", "First letter");
      var count = el("span", "count");
      count.setAttribute("aria-live", "polite");
      filters.appendChild(rowG); filters.appendChild(rowL); filters.appendChild(count);
      root.appendChild(filters);
      var grid = el("div", compare ? "grid cols-2" : "grid");
      if (root.getAttribute("data-big") === "true") grid.classList.add("big");
      root.appendChild(grid);

      function refresh() {
        var inGroup = all.filter(function (it) { return state.group === "all" || keyOf(it) === state.group; });
        var letters = LETTERS.map(function (r) {
          return { id: r[0], title: r[0], r: r, n: inGroup.filter(function (it) { return inRange(it, r); }).length };
        }).filter(function (l) { return l.n; });
        var letter = letters.filter(function (l) { return l.id === state.letter; })[0];
        if (!letter) state.letter = "all";
        chipRow(rowG, "All", groups.map(function (c) {
          return { id: c.id, title: c.title, n: all.filter(function (it) { return keyOf(it) === c.id; }).length };
        }).filter(function (c) { return c.n; }), state.group, function (id) { state.group = id; refresh(); });
        chipRow(rowL, "All letters", letters, state.letter, function (id) { state.letter = id; refresh(); });

        shown = letter ? inGroup.filter(function (it) { return inRange(it, letter.r); }) : inGroup;
        grid.innerHTML = "";
        var listOf = function () { return shown; };
        shown.forEach(function (it, i) {
          if (!compare) { grid.appendChild(cardFor(it, listOf, i)); return; }
          var cell = buildCompare(it, { index: i, list: listOf });
          if (it.category === "areas") cell.classList.add("full");   // one area per row
          grid.appendChild(cell);
        });
        count.textContent = shown.length + (shown.length === 1 ? " picture" : " pictures");
      }
      refresh();

      // a link to one picture: environments.html#ar0400
      function fromHash() {
        var id = decodeURIComponent(location.hash.slice(1));
        if (!id || lbOpen()) return;
        var i = all.map(function (it) { return it.id; }).indexOf(id);
        if (i >= 0) openLightbox(all, i, true);
      }
      fromHash();
      window.addEventListener("hashchange", fromHash);
    });
  }

  /* ---------------------------------------------------------------- home page */

  function mountHome(root) {
    loadGallery().then(function (g) {
      var byId = {};
      g.items.forEach(function (it) { byId[it.id] = it; });

      function fill(sel, ids, mapper) {
        var host = document.querySelector(sel);
        if (!host) return;
        ids.forEach(function (id) {
          var it = byId[id];
          if (!it) return;
          host.appendChild(mapper(it));
        });
      }

      // featured comparisons: a clear sprite pair, an area, and a spell effect
      var compIds = [];
      ["cat1absb", "dat1annb", "ar0100", "s056frbl"].forEach(function (id) {
        if (byId[id] && byId[id].original) compIds.push(id);
      });
      g.items.forEach(function (it) {
        if (compIds.length >= 4) return;
        if (it.original && compIds.indexOf(it.id) < 0 &&
            ["creatures", "areas", "effects"].indexOf(it.category) >= 0) compIds.push(it.id);
      });
      fill("[data-home-compare]", compIds.slice(0, 4), function (it) {
        var cell = el("div");
        cell.appendChild(buildCompare(it, {}));
        return cell;
      });

      // featured sprites: the party
      var party = g.items.filter(function (it) { return (it.tags || []).indexOf("party") >= 0; }).slice(0, 8);
      fill("[data-home-sprites]", party.map(function (it) { return it.id; }), function (it) {
        return cardFor(it, function () { return party; }, 99);
      });

      // featured animations
      var anims = g.items.filter(function (it) { return it.animation && it.category !== "faces"; }).slice(0, 4);
      fill("[data-home-anims]", anims.map(function (it) { return it.id; }), function (it) {
        return cardFor(it, function () { return anims; }, 99);
      });

      // featured environments: the curated sample, by type
      var areas = g.items.filter(function (it) { return it.category === "areas" && it.featured; }).slice(0, 4);
      fill("[data-home-areas]", areas.map(function (it) { return it.id; }), function (it) {
        var a = el("a", "card wide");
        a.href = "environments.html#" + it.id;
        var frame = el("div", "frame");
        frame.style.aspectRatio = "16 / 10";
        var img = el("img");
        img.loading = "lazy"; img.decoding = "async";
        img.src = it.image; img.alt = it.name;
        frame.appendChild(img);
        a.appendChild(frame);
        var meta = el("div", "meta", '<div class="name"></div><div class="sub">Environments</div>');
        meta.querySelector(".name").textContent = it.name;
        a.appendChild(meta);
        return a;
      });

      // hero image: first area, HD
      var hero = document.querySelector(".hero .bg");
      if (hero && g.items.length) {
        var ar = g.items.filter(function (it) { return it.category === "areas"; })[0];
        if (ar) hero.style.backgroundImage = "url('" + (ar.full_image || ar.image) + "')";
      }
    });
  }

  /* ---------------------------------------------------------------- boot */

  document.addEventListener("DOMContentLoaded", function () {
    var burger = document.querySelector(".nav button.burger");
    var nav = document.querySelector(".nav nav");
    if (burger && nav) {
      burger.addEventListener("click", function () {
        var open = nav.classList.toggle("open");
        burger.setAttribute("aria-expanded", String(open));
      });
    }
    document.querySelectorAll("[data-gallery-root]").forEach(mountGallery);
    var home = document.querySelector("[data-home]");
    if (home) mountHome(home);
  });
})();