// JPHON Launcher website.
// - Lists apps from catalog/catalog.json (the same catalog the launcher reads).
// - Points the download buttons at the newest launcher installer on GitHub Releases,
//   falling back to the releases page when there is no release yet or the API is unavailable.
(() => {
  "use strict";

  const REPO = "jijialbor/JPHONLauncher";
  const RELEASES_PAGE = `https://github.com/${REPO}/releases/latest`;
  const ASSET_PATTERNS = {
    windows: /^JPHON.*Launcher.*Setup.*\.exe$/i,
    macos: /^JPHON.*Launcher.*\.dmg$/i,
  };
  const OS_META = {
    windows: { label: "Download for Windows", meta: "Windows 10 / 11 · 64-bit" },
    macos: { label: "Download for macOS", meta: "Apple silicon & Intel" },
  };

  const $ = (sel) => document.querySelector(sel);
  const el = (tag, attrs = {}, ...children) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else node.setAttribute(k, v);
    }
    for (const c of children.flat()) if (c != null) node.append(c);
    return node;
  };

  $("#year").textContent = new Date().getFullYear();

  // ---------- Download buttons ----------
  const detectOS = () => {
    const p = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || navigator.userAgent;
    return /mac|iphone|ipad/i.test(p) ? "macos" : "windows";
  };
  const primaryOS = detectOS();
  const secondaryOS = primaryOS === "windows" ? "macos" : "windows";

  const setButton = (slot, os, href, extra) => {
    const btn = $(`#dl-${slot}`);
    btn.href = href;
    btn.querySelector(".os-icon").dataset.os = os;
    $(`#dl-${slot}-label`).textContent = OS_META[os].label;
    $(`#dl-${slot}-meta`).textContent = extra ? `${OS_META[os].meta} · ${extra}` : OS_META[os].meta;
  };
  setButton("primary", primaryOS, RELEASES_PAGE);
  setButton("secondary", secondaryOS, RELEASES_PAGE);

  const fmtSize = (bytes) => (bytes ? `${(bytes / 1048576).toFixed(0)} MB` : "");

  const note = $("#release-note");
  // This repo also hosts app installers (as pre-releases), so look for the newest regular
  // release that actually contains a launcher installer instead of trusting /releases/latest.
  fetch(`https://api.github.com/repos/${REPO}/releases?per_page=30`, { headers: { Accept: "application/vnd.github+json" } })
    .then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then((list) => {
      const rel = (Array.isArray(list) ? list : []).find((x) => !x.draft && !x.prerelease &&
        (x.assets || []).some((a) => ASSET_PATTERNS.windows.test(a.name) || ASSET_PATTERNS.macos.test(a.name)));
      if (!rel) throw Object.assign(new Error("none"), { none: true });
      return rel;
    })
    .then((rel) => {
      const assets = rel.assets || [];
      const found = {};
      for (const os of ["windows", "macos"]) {
        const a = assets.find((x) => ASSET_PATTERNS[os].test(x.name));
        if (a) found[os] = a;
      }
      for (const [slot, os] of [["primary", primaryOS], ["secondary", secondaryOS]]) {
        const a = found[os];
        if (a) setButton(slot, os, a.browser_download_url, fmtSize(a.size));
      }
      const version = (rel.tag_name || "").replace(/^v/i, "");
      note.replaceChildren(
        "Latest version ", el("b", { text: version || rel.name || "release" }),
        rel.published_at ? ` · released ${new Date(rel.published_at).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" })}` : "",
        " · ", el("a", { href: rel.html_url || RELEASES_PAGE, text: "Release notes" })
      );
    })
    .catch((err) => {
      note.textContent = err.none
        ? "The first public release is on its way. The buttons will lead to it once it's published."
        : "Downloads open the official GitHub releases page.";
    });

  // ---------- Apps ----------
  const grid = $("#app-grid");
  const preview = $("#hero-preview");
  let apps = [];

  const platformPills = (app) => {
    if (app.platform === "android") return [el("span", { class: "pill", text: "Android" })];
    const out = [];
    const p = app.platforms || {};
    if (p.windows && p.windows.enabled) out.push(el("span", { class: "pill", text: "Windows" }));
    if (p.macos && p.macos.enabled) out.push(el("span", { class: "pill", text: "macOS" }));
    return out;
  };

  const statusPill = (app) => {
    if (app.status === "coming_soon") return el("span", { class: "pill soon", text: "Coming soon" });
    if (app.status === "beta") return el("span", { class: "pill info", text: "Beta" });
    if (app.status === "discontinued") return el("span", { class: "pill", text: "Discontinued" });
    return null;
  };

  const actions = (app) => {
    const out = [];
    if (app.status === "coming_soon") return out;
    if (app.platform === "android") {
      const url = (app.android && (app.android.store_url || app.android.download_page)) || null;
      if (url) out.push(el("a", { class: "btn btn-primary", href: url, target: "_blank", rel: "noopener", text: "Download APK" }));
    } else {
      const win = directDownload(app, "windows");
      const mac = directDownload(app, "macos");
      if (win || mac) {
        // GitHub serves release files as attachments, so the click starts the download right away.
        const dl = (d, text) => el("a", { class: "btn btn-primary", href: d.url, download: d.name,
          title: `${d.name}${d.size ? ` (${fmtSize(d.size)})` : ""}`, text });
        if (win) out.push(dl(win, "Download for Windows"));
        if (mac) out.push(dl(mac, /arm64|apple.?silicon/i.test(mac.name) ? "Mac (Apple silicon)" : "Download for Mac"));
        out.push(el("a", { class: "btn btn-ghost", href: "#download", text: "Get in Launcher" }));
      } else {
        out.push(el("a", { class: "btn btn-primary", href: "#download", text: "Get in Launcher" }));
      }
    }
    if (app.website) out.push(el("a", { class: "btn btn-ghost", href: app.website, target: "_blank", rel: "noopener", text: "Website" }));
    return out;
  };

  // Installer pinned in the catalog (uploaded to this repo's Releases): {url, name, size, version}.
  const directDownload = (app, os) => {
    const cfg = app.platforms && app.platforms[os];
    if (!cfg || !cfg.enabled || !cfg.download_url) return null;
    const name = cfg.asset_name || cfg.download_url.split("/").pop();
    const m = name.match(/(\d+(?:\.\d+){1,3})(?=\D*$)/);
    return { url: cfg.download_url, name, size: cfg.size || 0, version: m ? m[1] : "" };
  };

  const card = (app) => {
    const req = app.system_requirements && (app.system_requirements.windows || app.system_requirements.android);
    let win = app.platform === "desktop" ? (directDownload(app, "windows") || directDownload(app, "macos")) : null;
    if (app.platform === "android" && app.status !== "coming_soon" && app.android &&
        /\.apk$/i.test(app.android.download_page || "")) {
      const name = app.android.download_page.split("/").pop();
      const m = name.match(/(\d+(?:\.\d+){1,3})(?=\D*$)/);
      win = { version: m ? m[1] : "", size: 0, name };
    }
    const meta = win ? ([win.version && `Version ${win.version}`, win.size && fmtSize(win.size)].filter(Boolean).join(" · ") || "Direct APK download") : "";
    return el("article", { class: "app", "data-platform": app.platform },
      el("div", { class: "app-head" },
        el("img", { src: `catalog/${app.icon}`, alt: "", width: 64, height: 64, loading: "lazy" }),
        el("div", {},
          el("h3", { text: app.name }),
          el("div", { class: "app-cat", text: app.category || "" })
        )
      ),
      el("p", { text: app.short_description || "" }),
      (app.features && app.features.length)
        ? el("ul", {}, app.features.slice(0, 4).map((f) => el("li", { text: f })))
        : null,
      req ? el("p", { class: "req", text: req }) : null,
      meta ? el("p", { class: "dl-meta" }, el("span", { class: "pill ok", text: "Ready to download" }), " ", meta) : null,
      el("div", { class: "app-foot" },
        el("div", { class: "platforms" }, platformPills(app), statusPill(app)),
        el("div", { class: "actions" }, actions(app))
      )
    );
  };

  const render = (filter) => {
    const list = apps.filter((a) => filter === "all" || a.platform === filter);
    grid.replaceChildren(...list.map(card));
  };

  document.querySelectorAll(".chip[data-filter]").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll(".chip[data-filter]").forEach((c) => {
        const on = c === chip;
        c.classList.toggle("is-active", on);
        c.setAttribute("aria-selected", String(on));
      });
      render(chip.dataset.filter);
    });
  });

  fetch("catalog/catalog.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
    .then((cat) => {
      apps = (cat.applications || []).filter((a) => a.status !== "discontinued");
      render("all");
      const featured = apps.filter((a) => a.platform === "desktop").slice(0, 6);
      preview.replaceChildren(...featured.map((a) =>
        el("div", { class: "mini" },
          el("img", { src: `catalog/${a.icon}`, alt: "" }),
          el("div", {}, el("b", { text: a.name }), el("span", { text: a.category || "" }))
        )
      ));
    })
    .catch(() => {
      grid.replaceChildren(el("p", { class: "muted", text: "Couldn't load the app list. Refresh the page to try again." }));
    });
})();
