/* PST-EE-Forever-Assets showcase: gallery, lightbox and comparison slider. No dependencies. */
(function () {
  "use strict";

  var gallery = null;
  var galleryPromise = null;

  function loadGallery() {
    // the pages load the manifest as a plain script (window.GALLERY): no fetch, no server needed
    if (window.GALLERY) return Promise.resolve(window.GALLERY);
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

  /* ---------------------------------------------------------------- lightbox */

  var lb = null;

  function ensureLightbox() {
    if (lb) return lb;
    lb = el("div", "lightbox");
    lb.setAttribute("role", "dialog");
    lb.setAttribute("aria-modal", "true");
    lb.setAttribute("aria-label", "Image viewer");
    lb.innerHTML =
      '<div class="tools">' +
      '<button class="mini" data-lb="zoom" aria-pressed="false">Zoom</button>' +
      '<button class="mini" data-lb="full">Fullscreen</button>' +
      '<button class="mini" data-lb="close">Close ✕</button>' +
      "</div>" +
      '<button class="navbtn prev" data-lb="prev" aria-label="Previous">‹</button>' +
      '<button class="navbtn next" data-lb="next" aria-label="Next">›</button>' +
      "<figure><div class=\"stagebox\"></div><figcaption></figcaption></figure>";
    document.body.appendChild(lb);

    lb.addEventListener("click", function (ev) {
      var t = ev.target.closest("[data-lb]");
      if (!t) { if (ev.target === lb) closeLightbox(); return; }
      var a = t.getAttribute("data-lb");
      if (a === "close") closeLightbox();
      else if (a === "prev") step(-1);
      else if (a === "next") step(1);
      else if (a === "zoom") toggleZoom();
      else if (a === "full") fullscreen(lb);
    });
    lb.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") closeLightbox();
      else if (ev.key === "ArrowLeft") step(-1);
      else if (ev.key === "ArrowRight") step(1);
    });
    return lb;
  }

  var lbItems = [], lbIndex = 0, lbZoom = false;

  function openLightbox(items, index) {
    ensureLightbox();
    lbItems = items; lbIndex = index || 0; lbZoom = false;
    lb.classList.remove("zoom");
    lb.querySelector('[data-lb="zoom"]').setAttribute("aria-pressed", "false");
    renderLightbox();
    lb.classList.add("open");
    document.body.style.overflow = "hidden";
    lb.focus();
  }

  function closeLightbox() {
    if (!lb) return;
    lb.classList.remove("open", "zoom");
    lb.querySelector(".stagebox").innerHTML = "";
    document.body.style.overflow = "";
  }

  function step(d) {
    if (!lbItems.length) return;
    lbIndex = (lbIndex + d + lbItems.length) % lbItems.length;
    renderLightbox();
  }

  function toggleZoom() {
    lbZoom = !lbZoom;
    lb.classList.toggle("zoom", lbZoom);
    lb.querySelector('[data-lb="zoom"]').setAttribute("aria-pressed", String(lbZoom));
  }

  function fullscreen(node) {
    if (node.requestFullscreen) node.requestFullscreen().catch(function () {});
    else if (node.webkitRequestFullscreen) node.webkitRequestFullscreen();
  }

  function renderLightbox() {
    var it = lbItems[lbIndex];
    if (!it) return;
    var box = lb.querySelector(".stagebox");
    var cap = lb.querySelector("figcaption");
    box.innerHTML = "";
    var view = it;
    if (it.full_image) {
      // cards show a few tiles; the lightbox shows the whole area
      view = { id: it.id, name: it.name, category: it.category, description: it.description,
               image: it.full_image, original: it.full_original, animation: null };
    }
    if (view.original || view.animationCompare) {
      box.appendChild(buildCompare(view, { inLightbox: true }));
    } else {
      var src = it.animation || it.image;
      var img = el("img");
      img.src = src;
      img.alt = it.name;
      box.appendChild(img);
    }
    cap.innerHTML = "<b></b><span class='muted'></span>";
    cap.querySelector("b").textContent = it.name;
    cap.querySelector("span").textContent = catTitle(it.category) +
      (it.description ? " — " + it.description : "") +
      (lbItems.length > 1 ? "  ·  " + (lbIndex + 1) + " / " + lbItems.length : "");
  }

  /* ---------------------------------------------------------------- comparison */

  function buildCompare(item, opts) {
    opts = opts || {};
    var wrap = el("div", "compare");
    wrap.setAttribute("data-id", item.id);
    var enhanced = item.image;
    var other = item.original;
    // which picture sits on the left of the handle; the right side moves when there is a loop
    var leftSrc = other || enhanced;
    var rightSrc = item.animation || enhanced;

    var stage = el("div", "stage");
    var imgL = el("img"); imgL.src = leftSrc; imgL.alt = item.name + " — original"; imgL.draggable = false;
    var imgR = el("img"); imgR.src = rightSrc; imgR.alt = item.name + " — enhanced"; imgR.draggable = false;
    var eager = (opts.index || 0) < 6;   // lightbox and the home row load at once; the long compare list waits
    [imgL, imgR].forEach(function (im) {
      im.loading = eager ? "eager" : "lazy";
      // first-view pictures decode before they paint; the long list decodes off the critical path
      im.decoding = eager ? "sync" : "async";
    });
    imgR.className = "top";
    stage.appendChild(imgL);
    stage.appendChild(imgR);

    var handle = el("div", "handle");
    handle.tabIndex = 0;
    handle.setAttribute("role", "slider");
    handle.setAttribute("aria-label", "Comparison position");
    handle.setAttribute("aria-valuemin", "0");
    handle.setAttribute("aria-valuemax", "100");
    handle.setAttribute("aria-valuenow", "50");
    stage.appendChild(handle);

    var tagL = el("div", "tag left", "Original");
    var tagR = el("div", "tag right", "Enhanced");
    if (!other) { tagL.remove(); tagR.textContent = "Enhanced"; }
    stage.appendChild(tagL);
    stage.appendChild(tagR);

    wrap.appendChild(stage);

    var bar = el("div", "bar");
    bar.innerHTML = '<span class="title"></span>';
    bar.querySelector(".title").textContent = item.name;
    if (other) {
      var bSbs = el("button", "mini", "Side by side");
      bSbs.setAttribute("aria-pressed", "false");
      bSbs.addEventListener("click", function () {
        var on = wrap.classList.toggle("sbs");
        bSbs.setAttribute("aria-pressed", String(on));
      });
      var bZoom = el("button", "mini", "Zoom");
      bZoom.setAttribute("aria-pressed", "false");
      var scale = 1, ox = 50, oy = 50;
      bZoom.addEventListener("click", function () {
        var on = wrap.classList.toggle("zoomed");
        bZoom.setAttribute("aria-pressed", String(on));
        scale = 1; ox = 50; oy = 50;
        applyZoom();
      });
      function applyZoom() {
        var t = "scale(" + scale + ")";
        [imgL, imgR].forEach(function (im) { im.style.transformOrigin = ox + "% " + oy + "%"; im.style.transform = t; });
      }
      stage.addEventListener("wheel", function (ev) {
        if (!wrap.classList.contains("zoomed")) return;
        ev.preventDefault();
        scale = Math.min(5, Math.max(1, scale * (ev.deltaY < 0 ? 1.15 : 0.87)));
        var r = stage.getBoundingClientRect();
        ox = ((ev.clientX - r.left) / r.width) * 100;
        oy = ((ev.clientY - r.top) / r.height) * 100;
        applyZoom();
      }, { passive: false });
      var bFull = el("button", "mini", "Fullscreen");
      bFull.addEventListener("click", function () { fullscreen(wrap); });
      bar.appendChild(bSbs); bar.appendChild(bZoom); bar.appendChild(bFull);
    } else {
      var bFull2 = el("button", "mini", "Fullscreen");
      bFull2.addEventListener("click", function () { fullscreen(wrap); });
      bar.appendChild(bFull2);
    }
    wrap.appendChild(bar);

    /* slider drag */
    var pos = 50;
    function setPos(p) {
      pos = Math.max(0, Math.min(100, p));
      wrap.style.setProperty("--pos", pos + "%");
      handle.setAttribute("aria-valuenow", String(Math.round(pos)));
    }
    setPos(50);
    var dragging = false;
    stage.addEventListener("pointerdown", function (ev) {
      if (wrap.classList.contains("sbs") || wrap.classList.contains("zoomed")) return;
      if (ev.target === handle || handle.contains(ev.target)) return;
      dragging = true;
      stage.setPointerCapture(ev.pointerId);
      moveTo(ev);
    });
    stage.addEventListener("pointermove", function (ev) { if (dragging) moveTo(ev); });
    stage.addEventListener("pointerup", function () { dragging = false; });
    stage.addEventListener("pointercancel", function () { dragging = false; });
    function moveTo(ev) {
      var r = stage.getBoundingClientRect();
      setPos(((ev.clientX - r.left) / r.width) * 100);
    }
    handle.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowLeft") { setPos(pos - (ev.shiftKey ? 10 : 2)); ev.preventDefault(); }
      else if (ev.key === "ArrowRight") { setPos(pos + (ev.shiftKey ? 10 : 2)); ev.preventDefault(); }
      else if (ev.key === "Home") { setPos(0); ev.preventDefault(); }
      else if (ev.key === "End") { setPos(100); ev.preventDefault(); }
    });
    /* handle itself drags too */
    handle.addEventListener("pointerdown", function (ev) {
      dragging = true;
      handle.setPointerCapture(ev.pointerId);
      ev.stopPropagation();
    });
    handle.addEventListener("pointermove", function (ev) { if (dragging) moveTo(ev); });
    handle.addEventListener("pointerup", function () { dragging = false; });

    if (opts.inLightbox) wrap.classList.add("in-lb");
    return wrap;
  }

  /* ---------------------------------------------------------------- gallery */

  function letterOf(name) {
    var n = String(name).replace(/^(Effect|Area)\s+/, "");
    var c = n.charAt(0).toUpperCase();
    return /[A-Z]/.test(c) ? c : "#";
  }

  var LETTER_RANGES = [["all", "All letters"], ["A–F", "A", "F"], ["G–M", "G", "M"],
                       ["N–S", "N", "S"], ["T–Z", "T", "Z"]];

  function itemMatches(it, cat, letter) {
    if (cat !== "all" && it.category !== cat) return false;
    if (letter !== "all") {
      var b = letterOf(it.name);
      if (!(b >= letter[1] && b <= letter[2])) return false;
    }
    return true;
  }

  function cardFor(it, itemsRef, index) {
    var card = el("div", "card" + (it.category === "paperdolls" || it.category === "faces" ? " tall" : ""));
    var frame = el("div", "frame");
    var img = el("img");
    // the first rows are the content itself: eager; the rest wait for the scroll
    img.loading = (index || 0) < 9 ? "eager" : "lazy";
    img.decoding = (index || 0) < 9 ? "sync" : "async";
    img.src = it.animation || it.image;
    img.alt = it.name;
    frame.appendChild(img);
    card.appendChild(frame);
    var meta = el("div", "meta");
    meta.innerHTML = '<div class="name"></div><div class="sub"></div>';
    meta.querySelector(".name").textContent = it.name;
    meta.querySelector(".sub").textContent = catTitle(it.category);
    card.appendChild(meta);
    var hit = el("button", "zoomhit");
    hit.setAttribute("aria-label", "View " + it.name);
    hit.addEventListener("click", function () {
      var list = itemsRef.filtered || itemsRef.all;
      var i = list.indexOf(it);
      openLightbox(list, i < 0 ? 0 : i);
    });
    card.appendChild(hit);
    return card;
  }

  function mountGallery(root) {
    var mode = root.getAttribute("data-mode") || "grid";
    var onlyCat = root.getAttribute("data-filter") || "all";
    var limit = parseInt(root.getAttribute("data-limit") || "0", 10);

    loadGallery().then(function (g) {
      var all = g.items.slice();
      var wantFeatured = root.getAttribute("data-featured") === "true";
      var state = { cat: onlyCat, letter: "all", all: all, filtered: all };

      var filters = el("div", "filters");

      var cats = ["all"];
      g.categories.forEach(function (c) {
        if (all.some(function (it) { return it.category === c.id; })) cats.push(c.id);
      });
      if (onlyCat !== "all") cats = [onlyCat];
      cats.forEach(function (c) {
        var chip = el("button", "chip C", c === "all" ? "All" : catTitle(c));
        chip.setAttribute("aria-pressed", String(c === state.cat));
        chip.addEventListener("click", function () {
          state.cat = c;
          filters.querySelectorAll(".chip.C").forEach(function (ch) {
            ch.setAttribute("aria-pressed", String(ch === chip));
          });
          refresh();
        });
        filters.appendChild(chip);
      });

      LETTER_RANGES.forEach(function (r, i) {
        var chip = el("button", "chip L", r[0]);
        chip.setAttribute("aria-pressed", String(i === 0));
        chip.addEventListener("click", function () {
          state.letter = r[0] === "all" ? "all" : r;
          filters.querySelectorAll(".chip.L").forEach(function (ch) {
            ch.setAttribute("aria-pressed", String(ch === chip));
          });
          refresh();
        });
        filters.appendChild(chip);
      });

      var count = el("span", "count");
      filters.appendChild(count);
      root.appendChild(filters);

      var grid = el("div", mode === "compare" ? "grid cols-2" : "grid");
      if (root.getAttribute("data-big") === "true") grid.classList.add("big");
      root.appendChild(grid);

      function refresh() {
        var list = all.filter(function (it) {
          return itemMatches(it, state.cat, state.letter) && (!wantFeatured || it.featured);
        });
        if (limit) list = list.slice(0, limit);
        state.filtered = list;
        grid.innerHTML = "";
        var shown = 0;
        list.forEach(function (it, i) {
          if (mode === "compare" && !it.original) return;
          if (mode === "compare") {
            var cell = el("div");
            if (it.category === "areas") cell.style.gridColumn = "1 / -1";  // one tileset per row
            cell.appendChild(buildCompare(it, { index: i }));
            grid.appendChild(cell);
          } else {
            grid.appendChild(cardFor(it, state, i));
          }
          shown += 1;
        });
        count.textContent = shown + (shown === 1 ? " item" : " items");
      }
      refresh();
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
        var card = el("div", "card");
        var frame = el("div", "frame");
        var img = el("img");
        img.loading = "lazy"; img.decoding = "async";
        img.src = it.image; img.alt = it.name;
        frame.appendChild(img);
        card.appendChild(frame);
        var meta = el("div", "meta", '<div class="name"></div>');
        meta.querySelector(".name").textContent = it.name;
        card.appendChild(meta);
        return card;
      });

      // featured animations
      var anims = g.items.filter(function (it) { return it.animation && it.category !== "faces"; }).slice(0, 4);
      fill("[data-home-anims]", anims.map(function (it) { return it.id; }), function (it) {
        var card = el("div", "card");
        var frame = el("div", "frame");
        var img = el("img");
        img.loading = "lazy"; img.decoding = "async";
        img.src = it.animation; img.alt = it.name;
        frame.appendChild(img);
        card.appendChild(frame);
        var meta = el("div", "meta", '<div class="name"></div>');
        meta.querySelector(".name").textContent = it.name;
        card.appendChild(meta);
        return card;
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