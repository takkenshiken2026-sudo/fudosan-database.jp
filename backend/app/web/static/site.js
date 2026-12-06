(function () {
  "use strict";

  const RECENT_KEY = "reinfolib_recent_views";
  const MAX_RECENT = 8;

  // --- Recent views (localStorage) ---
  window.saveRecentView = function (item) {
    if (!item || !item.url) return;
    try {
      let items = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
      items = items.filter((i) => i.url !== item.url);
      items.unshift({ ...item, viewedAt: Date.now() });
      items = items.slice(0, MAX_RECENT);
      localStorage.setItem(RECENT_KEY, JSON.stringify(items));
    } catch {
      /* ignore */
    }
  };

  function renderRecentViews() {
    const section = document.getElementById("recent-views-section");
    const list = document.getElementById("recent-views-list");
    if (!section || !list) return;
    try {
      const items = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
      if (!items.length) return;
      section.classList.remove("hidden");
      // 新しいテンプレートは <ul class="link-list">（罫線区切りの一覧）、旧ビルドは箱を並べる <div>
      const asList = list.tagName === "UL";
      list.innerHTML = items
        .map((item) =>
          asList
            ? `<li><a href="${item.url}">${item.name}</a></li>`
            : `
        <a href="${item.url}" class="rounded-lg border border-slate-200 bg-white px-4 py-3 hover:border-brand-400 hover:bg-brand-50/50 transition group">
          <span class="font-medium text-ink-900 group-hover:text-brand-700 text-sm">${item.name}</span>
        </a>`
        )
        .join("");
    } catch {
      /* ignore */
    }
  }

  renderRecentViews();

  // --- Mobile menu ---
  const menuBtn = document.getElementById("mobile-menu-btn");
  const mobileMenu = document.getElementById("mobile-menu");
  if (menuBtn && mobileMenu) {
    menuBtn.addEventListener("click", () => {
      const open = mobileMenu.classList.toggle("hidden");
      menuBtn.setAttribute("aria-expanded", String(!open));
    });
  }

  // --- ヘッダーの高さを CSS 変数 --header-h に入れる（市区町村ページのタブ列を真下に固定するため）---
  const siteHeader = document.querySelector('header[role="banner"]');
  if (siteHeader) {
    const setHeaderH = () =>
      document.documentElement.style.setProperty("--header-h", `${siteHeader.offsetHeight}px`);
    setHeaderH();
    if (typeof ResizeObserver === "function") new ResizeObserver(setHeaderH).observe(siteHeader);
    else window.addEventListener("resize", setHeaderH);
  }

  // --- Mobile bottom nav active state ---
  const path = location.pathname;
  document.querySelectorAll(".mobile-nav-item").forEach((el) => {
    const nav = el.dataset.nav;
    const active =
      (nav === "home" && path === "/") ||
      (nav === "search" && path.startsWith("/search")) ||
      (nav === "rankings" && path.startsWith("/rankings")) ||
      (nav === "news" && path.startsWith("/news")) ||
      (nav === "compare" && path.startsWith("/compare")) ||
      (nav === "price" && path.startsWith("/price"));
    if (active) el.classList.add("mobile-nav-active");
  });

  // --- Share button ---
  const shareBtn = document.getElementById("share-btn");
  if (shareBtn) {
    shareBtn.addEventListener("click", async () => {
      const url = shareBtn.dataset.shareUrl || location.href;
      const title = document.title;
      if (navigator.share) {
        try {
          await navigator.share({ title, url });
          return;
        } catch {
          /* fall through */
        }
      }
      try {
        await navigator.clipboard.writeText(url);
        const orig = shareBtn.innerHTML;
        shareBtn.innerHTML = '<span class="text-emerald-600">コピーしました</span>';
        setTimeout(() => { shareBtn.innerHTML = orig; }, 2000);
      } catch {
        prompt("URLをコピーしてください:", url);
      }
    });
  }

  // --- 検索（静的データ /data/search/ を使う。GitHub Pages には /api が無い） ---
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // 全角半角・カタカナひらがな・大文字小文字・空白の違いを吸収する
  function normQuery(s) {
    return (s || "")
      .normalize("NFKC")
      .toLowerCase()
      .replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60))
      .replace(/[\s　]+/g, "");
  }

  const AreaSearch = (function () {
    let indexPromise = null;
    const shardCache = {};

    function loadIndex() {
      if (!indexPromise) {
        indexPromise = fetch("/data/search/municipalities.json")
          .then((r) => {
            if (!r.ok) throw new Error(String(r.status));
            return r.json();
          })
          .then((d) => ({
            munis: d.municipalities.map((r) => ({
              name: r[0], pref_name: r[1], pref_slug: r[2], slug: r[3], count: r[4],
              kana: r[5] || "", roman: r[6] || "",
              n: normQuery(r[0]), full: normQuery(r[1] + r[0]),
            })),
            prefs: d.prefectures.map((r) => ({
              name: r[0], slug: r[1], kana: r[2] || "", roman: r[3] || "", n: normQuery(r[0]),
            })),
            keys: {
              districts: new Set(d.districts_keys || []),
              stations: new Set(d.stations_keys || []),
            },
          }))
          .catch((e) => {
            indexPromise = null;
            throw e;
          });
      }
      return indexPromise;
    }

    // 地区・駅は件数が多いので、名前の 1 文字目ごとのファイルを必要なときだけ読む
    function loadShard(kind, raw, idx) {
      const ch = (raw || "").normalize("NFKC").trim()[0];
      if (!ch || /[\x00-\x7f]/.test(ch)) return Promise.resolve([]);
      const key = ch.codePointAt(0).toString(16);
      if (!idx.keys[kind].has(key)) return Promise.resolve([]);
      const k = kind + "/" + key;
      if (!(k in shardCache)) {
        shardCache[k] = fetch(`/data/search/${kind}/${key}.json`)
          .then((r) => (r.ok ? r.json() : []))
          .catch(() => []);
      }
      return shardCache[k];
    }

    function scoreMuni(m, q, ascii) {
      if (m.n === q) return 0;
      if (m.n.startsWith(q)) return 1;
      if (m.full.startsWith(q)) return 2;
      if (m.kana.startsWith(q)) return 3;
      if (ascii && m.roman.startsWith(q)) return 3;
      if (m.n.includes(q)) return 4;
      if (m.full.includes(q)) return 5;
      if (m.kana.includes(q)) return 6;
      if (ascii && q.length >= 3 && m.roman.includes(q)) return 7;
      return -1;
    }

    function muniItem(m) {
      return {
        type: "muni", href: `/price/${m.pref_slug}/${m.slug}`, title: m.name, sub: m.pref_name,
        count: m.count, pref_slug: m.pref_slug, slug: m.slug, pref_name: m.pref_name, name: m.name,
      };
    }

    async function search(raw, opts) {
      const o = opts || {};
      const q = normQuery(raw);
      if (!q) return [];
      const ascii = /^[a-z0-9-]+$/.test(q);
      const idx = await loadIndex();
      const out = [];
      if (!o.municipalitiesOnly) {
        idx.prefs.forEach((p) => {
          if (p.n.startsWith(q) || p.kana.startsWith(q) || (ascii && q.length >= 3 && p.roman.startsWith(q))) {
            out.push({ type: "pref", href: `/price/${p.slug}`, title: p.name, sub: "都道府県の相場", count: 0 });
          }
        });
      }
      const munis = [];
      idx.munis.forEach((m) => {
        const s = scoreMuni(m, q, ascii);
        if (s >= 0) munis.push([s, m]);
      });
      munis.sort((a, b) => a[0] - b[0] || b[1].count - a[1].count);
      munis.slice(0, o.limit || 8).forEach(([, m]) => out.push(muniItem(m)));
      if (o.municipalitiesOnly) return out;

      const extra = o.extraLimit == null ? 4 : o.extraLimit;
      if (extra > 0) {
        const [districts, stations] = await Promise.all([loadShard("districts", raw, idx), loadShard("stations", raw, idx)]);
        districts
          .filter((d) => normQuery(d[0]).startsWith(q))
          .slice(0, extra)
          .forEach((d) => out.push({
            type: "district", href: `/price/${d[3]}/${d[4]}/area/${d[5]}`, title: d[0], sub: `${d[2]}${d[1]}`, count: 0,
          }));
        stations
          .filter((s) => normQuery(s[0]).startsWith(q))
          .slice(0, extra)
          .forEach((s) => out.push({
            type: "station", href: `/station/${s[3]}`, title: `${s[0]}駅`, sub: [s[2], s[1]].filter(Boolean).join(" "), count: 0,
          }));
      }
      return out;
    }

    return { search, loadIndex, muniItem };
  })();
  window.AreaSearch = AreaSearch;

  const TYPE_HEADINGS = { pref: "都道府県", muni: "市区町村", district: "町名・地区", station: "駅" };

  function trackSearch(q, count) {
    if (typeof gtag === "function" && q) gtag("event", "search", { search_term: q, result_count: count });
  }

  var POPULAR_SEARCH_SUGGESTIONS = [
    ["渋谷区", "東京都", "tokyo", "shibuya-ku"],
    ["世田谷区", "東京都", "tokyo", "setagaya-ku"],
    ["港区", "東京都", "tokyo", "minato-ku"],
    ["横浜市中区", "神奈川県", "kanagawa", "naka-ku"],
    ["大阪市北区", "大阪府", "osaka", "kita-ku"],
    ["名古屋市中区", "愛知県", "aichi", "naka-ku"],
    ["福岡市中央区", "福岡県", "fukuoka", "chuuou-ku"],
  ].map(([name, pref_name, pref_slug, slug]) =>
    AreaSearch.muniItem({ name, pref_name, pref_slug, slug, count: 0 })
  );

  function setupAutocomplete(inputId, resultsId, wrapId, onSelect, options) {
    const searchInput = document.getElementById(inputId);
    const searchResults = document.getElementById(resultsId);
    if (!searchInput || !searchResults) return;

    const opts = options || {};
    const showPopularOnFocus = opts.showPopularOnFocus !== false;
    let searchTimer = null;
    let activeIndex = -1;
    let currentItems = [];
    let seq = 0;

    function getItems() {
      return searchResults.querySelectorAll(".search-result-item");
    }

    function setActive(index) {
      const items = getItems();
      activeIndex = index;
      items.forEach((el, i) => {
        el.classList.toggle("search-result-active", i === activeIndex);
        if (i === activeIndex) el.scrollIntoView({ block: "nearest" });
      });
    }

    function renderResults(items, meta) {
      currentItems = items;
      activeIndex = -1;
      const popular = !!(meta && meta.popular);
      if (!items.length) {
        searchResults.innerHTML =
          '<div class="px-4 py-3 text-sm text-slate-500">該当するエリアがありません。市区町村名の一部（例: 世田谷）でもお探しいただけます。</div>';
        searchResults.classList.remove("hidden");
        return;
      }
      let lastType = null;
      searchResults.innerHTML = items
        .map((item, i) => {
          let head = "";
          if (popular && i === 0) head = '<div class="search-suggest-heading">よく見られているエリア</div>';
          else if (!popular && item.type !== lastType && !opts.municipalitiesOnly) {
            head = `<div class="search-suggest-heading">${TYPE_HEADINGS[item.type] || ""}</div>`;
          }
          lastType = item.type;
          const count = item.count > 0
            ? `<span class="text-xs text-slate-500 ml-auto tabular-nums">取引${Number(item.count).toLocaleString()}件</span>`
            : "";
          return `${head}
        <a href="${esc(item.href)}" class="search-result-item" role="option" data-index="${i}">
          <span class="font-medium text-ink-900">${esc(item.title)}</span>
          <span class="text-xs text-slate-500">${esc(item.sub)}</span>
          ${count}
        </a>`;
        })
        .join("");
      searchResults.classList.remove("hidden");

      searchResults.querySelectorAll(".search-result-item").forEach((el) => {
        el.addEventListener("click", (e) => {
          const idx = parseInt(el.dataset.index, 10);
          if (currentItems[idx] && onSelect) {
            e.preventDefault();
            onSelect(currentItems[idx], searchInput, searchResults);
          }
        });
      });
    }

    function hideResults() {
      searchResults.classList.add("hidden");
      activeIndex = -1;
    }

    function showPopularSuggestions() {
      if (!showPopularOnFocus) return;
      renderResults(POPULAR_SEARCH_SUGGESTIONS, { popular: true });
    }

    searchInput.addEventListener("focus", () => {
      AreaSearch.loadIndex().catch(() => {});
      if (searchInput.value.trim().length < 1) showPopularSuggestions();
    });

    searchInput.addEventListener("click", () => {
      if (searchInput.value.trim().length < 1) showPopularSuggestions();
    });

    searchInput.addEventListener("input", () => {
      clearTimeout(searchTimer);
      const q = searchInput.value.trim();
      if (q.length < 1) {
        showPopularSuggestions();
        return;
      }
      const my = ++seq;
      searchTimer = setTimeout(async () => {
        try {
          const items = await AreaSearch.search(q, {
            limit: opts.limit || 8,
            municipalitiesOnly: !!opts.municipalitiesOnly,
          });
          if (my === seq) renderResults(items);
        } catch {
          if (my === seq) hideResults();
        }
      }, 120);
    });

    searchInput.addEventListener("keydown", (e) => {
      const items = getItems();
      if (e.key === "Escape") {
        hideResults();
        return;
      }
      if (!items.length) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActive(activeIndex < items.length - 1 ? activeIndex + 1 : 0);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActive(activeIndex > 0 ? activeIndex - 1 : items.length - 1);
      } else if (e.key === "Enter" && activeIndex >= 0) {
        e.preventDefault();
        if (currentItems[activeIndex]) onSelect(currentItems[activeIndex], searchInput, searchResults);
      }
    });

    const wrap = wrapId ? document.getElementById(wrapId) : searchInput.parentElement;
    document.addEventListener("click", (e) => {
      if (wrap && !wrap.contains(e.target)) hideResults();
    });
  }

  function goTo(item, input) {
    trackSearch(input && input.value.trim(), 1);
    location.href = item.href;
  }

  setupAutocomplete("global-search", "search-results", "global-search-wrap", goTo);
  setupAutocomplete("hero-search", "hero-search-results", "hero-search-wrap", goTo);
  setupAutocomplete("search-page-input", "search-page-results", "search-page-wrap", goTo);

  // --- 検索結果ページ（/search?q=...）: 静的ページなのでブラウザ側で結果を描く ---
  const searchList = document.getElementById("search-page-list");
  if (searchList) {
    const q = new URLSearchParams(location.search).get("q") || "";
    const input = document.getElementById("search-page-input");
    const heading = document.getElementById("search-page-heading");
    const summary = document.getElementById("search-page-summary");
    if (q.trim()) {
      if (input) input.value = q;
      if (heading) heading.textContent = `「${q}」の検索結果`;
      document.title = `「${q}」の検索結果｜${document.title.split("｜").pop()}`;
      AreaSearch.search(q, { limit: 30, extraLimit: 15 })
        .then((items) => {
          trackSearch(q, items.length);
          if (summary) summary.textContent = items.length ? `${items.length}件見つかりました` : "";
          if (!items.length) {
            searchList.innerHTML =
              '<p class="text-slate-600 text-sm">該当するエリアがありません。市区町村名の一部（例: 「世田谷」「よこはま」）や、町名・駅名の先頭の文字から探せます。</p>';
            return;
          }
          const groups = {};
          items.forEach((it) => (groups[it.type] = groups[it.type] || []).push(it));
          searchList.innerHTML = ["muni", "pref", "district", "station"]
            .filter((t) => groups[t])
            .map((t) => `
            <h2 class="text-sm font-bold text-slate-500 mb-3">${TYPE_HEADINGS[t]}（${groups[t].length}件）</h2>
            <ol class="space-y-2 list-none mb-8">${groups[t]
              .map((it) => `
              <li><a href="${esc(it.href)}" class="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 hover:border-brand-400 hover:bg-brand-50/50 transition">
                <span><span class="font-medium">${esc(it.title)}</span><span class="text-xs text-slate-500 ml-2">${esc(it.sub)}</span></span>
                ${it.count > 0 ? `<span class="text-xs text-slate-500 tabular-nums">取引${Number(it.count).toLocaleString()}件</span>` : ""}
              </a></li>`)
              .join("")}</ol>`)
            .join("");
        })
        .catch(() => {
          searchList.innerHTML = '<p class="text-slate-600 text-sm">検索データを読み込めませんでした。時間をおいて再度お試しください。</p>';
        });
    }
  }

  // --- エリア比較の選択欄 ---
  function comparePath(a, b) {
    return `/compare/?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`;
  }
  window.comparePath = comparePath;

  function setupComparePicker(side) {
    setupAutocomplete(`compare-search-${side}`, `compare-results-${side}`, null, (item, input, results) => {
      input.value = `${item.pref_name}${item.name}`;
      const hidden = document.getElementById(`compare-${side}`);
      if (hidden) hidden.value = `${item.pref_slug}/${item.slug}`;
      results.classList.add("hidden");
      const a = document.getElementById("compare-a")?.value;
      const b = document.getElementById("compare-b")?.value;
      if (a && b && a.includes("/") && b.includes("/")) location.href = comparePath(a, b);
    }, { municipalitiesOnly: true, showPopularOnFocus: false });
  }

  if (document.getElementById("compare-search-a")) {
    setupComparePicker("a");
    setupComparePicker("b");
  }

  // --- Municipality table filter ---
  const muniFilter = document.getElementById("muni-filter");
  const muniTable = document.getElementById("muni-table");
  if (muniFilter && muniTable) {
    muniFilter.addEventListener("input", () => {
      const q = muniFilter.value.trim();
      muniTable.querySelectorAll("tbody tr").forEach((row) => {
        const name = row.dataset.name || "";
        row.classList.toggle("hidden", q && !name.includes(q));
      });
    });
  }

  // --- Sortable table ---
  document.querySelectorAll(".sortable-table").forEach((table) => {
    const tbody = table.querySelector("tbody");
    if (!tbody) return;

    let currentSort = { key: "count", dir: "desc" };

    table.querySelectorAll("th[data-sort]").forEach((th) => {
      if (th.dataset.default) {
        currentSort = { key: th.dataset.sort, dir: th.dataset.default };
      }

      th.addEventListener("click", () => {
        const key = th.dataset.sort;
        const dir =
          currentSort.key === key && currentSort.dir === "desc" ? "asc" : "desc";
        currentSort = { key, dir };

        table.querySelectorAll(".sort-indicator").forEach((s) => {
          s.textContent = "↕";
          s.classList.remove("text-brand-500");
          s.classList.add("text-slate-300");
        });
        const indicator = th.querySelector(".sort-indicator");
        if (indicator) {
          indicator.textContent = dir === "asc" ? "↑" : "↓";
          indicator.classList.add("text-brand-500");
          indicator.classList.remove("text-slate-300");
        }

        const rows = Array.from(tbody.querySelectorAll("tr"));
        const type = th.dataset.type || "text";
        rows.sort((a, b) => {
          let av = a.dataset[key] || "";
          let bv = b.dataset[key] || "";
          if (type === "number") {
            av = parseFloat(av) || 0;
            bv = parseFloat(bv) || 0;
          }
          if (av < bv) return dir === "asc" ? -1 : 1;
          if (av > bv) return dir === "asc" ? 1 : -1;
          return 0;
        });
        rows.forEach((row) => tbody.appendChild(row));
      });
    });
  });

  // --- 取引事例の絞り込み・ページ送り（ページに埋め込んだ直近の取引から、ブラウザ側で行う） ---
  window.readPageData = function (id) {
    const el = document.getElementById(id);
    if (!el) return null;
    try {
      return JSON.parse(el.textContent);
    } catch {
      return null;
    }
  };

  const txPanel = document.getElementById("tx-panel");
  if (txPanel) {
    const pageData = window.readPageData("muni-data");
    const all = (pageData || {}).recent_transactions || [];
    const tbody = document.getElementById("tx-tbody");
    // 全ページ再ビルド前の公開ページは、取引の行が表に直接入っている（#muni-data が無い）。
    // その行を使って絞り込み・ページ送りをする。
    const domRows = !pageData && tbody ? Array.from(tbody.rows) : [];
    const typeSel = document.getElementById("tx-filter-type");
    const prevBtn = document.getElementById("tx-prev");
    const nextBtn = document.getElementById("tx-next");
    const pageInfo = document.getElementById("tx-page-info");
    const countEl = document.getElementById("tx-filter-count");
    const PAGE = 20;
    let page = 1;

    // サーバー側の format_man_yen と同じ書き方（1億円以上は「1.4億円」）
    function fmtMan(v) {
      if (v == null) return "—";
      const man = v / 10000;
      if (man >= 10000) return `${(man / 10000).toFixed(1)}億円`;
      return man >= 1 ? `${Math.round(man).toLocaleString()}万円` : `${v.toLocaleString()}円`;
    }
    // 全角英数字を半角に（間取り「２ＬＤＫ」→「2LDK」）
    const half = (s) => String(s).replace(/[\uFF01-\uFF5E]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xFEE0)).replace(/\u3000/g, " ");
    function fmtSqm(v) {
      return v != null ? `${Math.round(v).toLocaleString()}円/㎡` : "—";
    }
    // マンションは元データに㎡単価が無いので、価格÷面積で出す（サイト内の㎡単価と同じ定義）
    function unitOf(tx) {
      if (tx.unit_price != null) return tx.unit_price;
      return /マンション/.test(tx.property_type || "") && tx.trade_price && tx.area ? tx.trade_price / tx.area : null;
    }
    // 使われていない「価格区分」の選択欄（旧ページ）は出さない
    const priceClass = document.getElementById("tx-price-class");
    if (priceClass) {
      priceClass.classList.add("hidden");
      document.querySelector('label[for="tx-price-class"]')?.classList.add("hidden");
    }
    const cellText = (row, i) => (row.cells[i]?.textContent || "").trim();
    domRows.forEach((row) => {
      // 旧ページのマンションの㎡単価「—」を埋める（億円表示は丸めが粗いので対象外）
      const unitCell = row.cells[4];
      if (!unitCell || cellText(row, 4) !== "—" || !/マンション/.test(cellText(row, 1))) return;
      const price = cellText(row, 3).match(/^([\d,]+)万円$/);
      const area = parseFloat(cellText(row, 5).replace(/,/g, ""));
      if (price && area > 0) unitCell.textContent = fmtSqm((Number(price[1].replace(/,/g, "")) * 10000) / area);
    });

    function renderDom() {
      const type = typeSel?.value || "";
      const rows = type ? domRows.filter((r) => cellText(r, 1) === type) : domRows;
      const pages = Math.max(1, Math.ceil(rows.length / PAGE));
      page = Math.min(Math.max(1, page), pages);
      const shown = new Set(rows.slice((page - 1) * PAGE, page * PAGE));
      domRows.forEach((r) => { r.hidden = !shown.has(r); });
      if (countEl) countEl.textContent = `${rows.length.toLocaleString()}件`;
      if (pageInfo) pageInfo.textContent = `${page} / ${pages}ページ`;
      if (prevBtn) prevBtn.disabled = page <= 1;
      if (nextBtn) nextBtn.disabled = page >= pages;
    }

    function render() {
      const type = typeSel?.value || "";
      const rows = type ? all.filter((tx) => tx.property_type === type) : all;
      const pages = Math.max(1, Math.ceil(rows.length / PAGE));
      page = Math.min(Math.max(1, page), pages);
      if (tbody) {
        tbody.innerHTML = rows
          .slice((page - 1) * PAGE, page * PAGE)
          .map((tx) => `
        <tr class="hover:bg-slate-50">
          <td class="px-4 py-3 whitespace-nowrap text-slate-600">${esc(tx.period_label || `${tx.trade_year}年第${tx.trade_quarter}四半期`)}</td>
          <td class="px-4 py-3">${esc(tx.property_type || "—")}</td>
          <td class="px-4 py-3">${esc(tx.district_name || "—")}</td>
          <td class="px-4 py-3 text-right tabular-nums font-medium">${fmtMan(tx.trade_price)}</td>
          <td class="px-4 py-3 text-right tabular-nums">${fmtSqm(unitOf(tx))}</td>
          <td class="px-4 py-3 text-right tabular-nums">${tx.area ? Number(tx.area).toFixed(1) + "㎡" : "—"}</td>
          <td class="px-4 py-3 hidden md:table-cell">${esc(half(tx.floor_plan || "—"))}</td>
          <td class="px-4 py-3 hidden lg:table-cell">${esc(tx.building_year || "—")}</td>
          <td class="px-4 py-3 hidden xl:table-cell">${esc(tx.renovation || "—")}</td>
          <td class="px-4 py-3 hidden lg:table-cell">${esc(tx.city_planning || "—")}</td>
        </tr>`)
          .join("");
      }
      if (countEl) countEl.textContent = `${rows.length.toLocaleString()}件`;
      if (pageInfo) pageInfo.textContent = `${page} / ${pages}ページ`;
      if (prevBtn) prevBtn.disabled = page <= 1;
      if (nextBtn) nextBtn.disabled = page >= pages;
    }

    const draw = all.length ? render : domRows.length ? renderDom : null;
    if (draw) {
      const scrollToTable = () => txPanel.scrollIntoView({ block: "start", behavior: "smooth" });
      typeSel?.addEventListener("change", () => { page = 1; draw(); });
      prevBtn?.addEventListener("click", () => { page--; draw(); scrollToTable(); });
      nextBtn?.addEventListener("click", () => { page++; draw(); scrollToTable(); });
      draw();
    }
  }

  // --- 取引事例の表: スマホでは1件を2行のリストで見せる（見た目は site.css の table.tx-list）---
  // 見出しの文字で列を判定するので、旧ビルドのページや JS で描き直した行にも効く。
  (function setupTxLists() {
    const COLS = {
      period: ["期間", "時期"], type: ["種別"], district: ["地区"], price: ["取引価格"],
      unit: ["㎡単価"], area: ["面積"], plan: ["間取り"], year: ["築年"],
    };
    const isEmpty = (td) => {
      const t = (td.textContent || "").trim();
      return t === "" || t === "—" || t === "-";
    };

    function decorateRow(tr, col) {
      const cells = tr.cells;
      if (!cells.length) return;
      // 1行目の左: 地区があれば地区、無い（または空欄）なら種別
      const useDistrict = col.district != null && cells[col.district] && !isEmpty(cells[col.district]);
      const headIdx = useDistrict ? col.district : col.type;
      const metaKeys = (useDistrict ? ["type"] : []).concat(["period", "area", "plan", "year", "unit"]);
      Array.from(cells).forEach((td) => {
        td.classList.remove("tx-head", "tx-price", "tx-meta", "tx-meta-first");
        td.toggleAttribute("data-empty", isEmpty(td));
        td.style.order = "";
      });
      // 旧ビルドのページは間取りが全角（「２ＬＤＫ」）のままなので半角にそろえる
      const planTd = col.plan != null ? cells[col.plan] : null;
      if (planTd && /[\uFF01-\uFF5E]/.test(planTd.textContent)) {
        planTd.textContent = planTd.textContent.replace(/[\uFF01-\uFF5E]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xFEE0));
      }
      if (cells[headIdx]) cells[headIdx].classList.add("tx-head");
      if (cells[col.price]) cells[col.price].classList.add("tx-price");
      let first = true;
      metaKeys.forEach((key, i) => {
        const td = cells[col[key]];
        if (col[key] == null || !td) return;
        td.classList.add("tx-meta");
        td.style.order = String(4 + i);
        if (first && !isEmpty(td)) { td.classList.add("tx-meta-first"); first = false; }
      });
    }

    document.querySelectorAll("table").forEach((table) => {
      if (table.closest("#report-preview") || !table.tHead || !table.tBodies[0]) return;
      const heads = Array.from(table.tHead.rows[0]?.cells || []).map((th) => th.textContent.trim());
      const col = {};
      Object.entries(COLS).forEach(([key, names]) => {
        const i = heads.findIndex((h) => names.some((n) => h.startsWith(n)));
        if (i >= 0) col[key] = i;
      });
      if (col.price == null || col.type == null || col.period == null) return;
      table.classList.add("tx-list");
      const tbody = table.tBodies[0];
      const decorateAll = () => Array.from(tbody.rows).forEach((tr) => decorateRow(tr, col));
      decorateAll();
      // ページ送り・種別の絞り込みで行が描き直されたら付け直す
      new MutationObserver(decorateAll).observe(tbody, { childList: true });

      // 取引事例が多い表（地区ページは最大50件）は、最初の10件だけ出して「さらに表示」で足す
      // （ページ送りのある市区町村ページの表 #tx-table は対象外）
      if (table.id === "tx-table") return;
      const rows = Array.from(tbody.rows);
      const STEP = 20;
      let shown = 10;
      if (rows.length <= shown + 5) return;
      const wrap = table.closest(".overflow-x-auto") || table;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mt-3 w-full rounded-lg border border-slate-200 bg-white py-3 text-sm font-medium text-brand-700 hover:bg-slate-50 no-print";
      const apply = () => {
        rows.forEach((tr, i) => { tr.hidden = i >= shown; });
        const rest = rows.length - shown;
        btn.textContent = rest > 0 ? `さらに表示（残り${rest}件）` : "";
        btn.hidden = rest <= 0;
      };
      btn.addEventListener("click", () => { shown += STEP; apply(); });
      wrap.insertAdjacentElement("afterend", btn);
      apply();
    });
  })();

  // --- トップの地図: スマホでは「地方→都道府県」の選択に置き換える ---
  // 地図をそのまま縮小すると佐賀・香川などが十数pxになり押せないため。
  (function setupPrefPicker() {
    const map = document.getElementById("japan-map");
    const dataEl = document.getElementById("prefecture-map-data");
    const panel = map && map.closest(".hero-map-panel");
    if (!panel || !dataEl || panel.querySelector(".pref-picker")) return;
    let prefs;
    try { prefs = JSON.parse(dataEl.textContent); } catch (e) { return; }
    const REGIONS = [
      ["北海道", 1, 1], ["東北", 2, 7], ["関東", 8, 14], ["中部", 15, 23], ["近畿", 24, 30],
      ["中国", 31, 35], ["四国", 36, 39], ["九州・沖縄", 40, 47],
    ];
    const picker = document.createElement("div");
    picker.className = "pref-picker";
    picker.innerHTML = '<div class="pref-picker__label">地方から都道府県を選ぶ</div>';
    const tabs = document.createElement("div");
    tabs.className = "pref-picker__regions";
    const list = document.createElement("div");
    list.className = "pref-picker__list";
    list.id = "pref-picker-list";
    list.hidden = true;
    REGIONS.forEach(([name, from, to]) => {
      const items = prefs.filter((p) => { const c = parseInt(p.code, 10); return c >= from && c <= to; });
      if (!items.length) return;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = name;
      btn.setAttribute("aria-expanded", "false");
      btn.setAttribute("aria-controls", list.id);
      btn.addEventListener("click", () => {
        const open = btn.getAttribute("aria-expanded") === "true";
        tabs.querySelectorAll("button").forEach((b) => b.setAttribute("aria-expanded", "false"));
        if (open) { list.hidden = true; return; }
        btn.setAttribute("aria-expanded", "true");
        list.innerHTML = "";
        items.forEach((p) => {
          const a = document.createElement("a");
          a.href = `/price/${p.slug}/`;
          a.textContent = p.name_ja;
          if (!p.total_transactions) a.className = "is-empty";
          list.appendChild(a);
        });
        list.hidden = false;
      });
      tabs.appendChild(btn);
    });
    picker.appendChild(tabs);
    picker.appendChild(list);
    panel.appendChild(picker);
    panel.classList.add("has-pref-picker");
  })();

  // --- ランキング表: 行全体クリックは残しつつ、名前を本物のリンクにする ---
  // 旧ビルドのページは <tr onclick="location.href='…'"> のままなのでここで置き換える。
  (function setupRowLinks() {
    document.querySelectorAll("tr[onclick]").forEach((tr) => {
      const m = /location\.href\s*=\s*'([^']+)'/.exec(tr.getAttribute("onclick") || "");
      if (!m) return;
      tr.removeAttribute("onclick");
      tr.dataset.href = m[1];
      if (tr.querySelector("a[href]")) return;
      const nameEl = tr.querySelector("td span.font-medium") || tr.querySelector("td.font-medium");
      if (!nameEl) return;
      const a = document.createElement("a");
      a.href = m[1];
      a.textContent = nameEl.textContent.trim();
      if (nameEl.tagName === "SPAN") { a.className = nameEl.className; nameEl.replaceWith(a); }
      else { nameEl.textContent = ""; nameEl.appendChild(a); }
    });
    document.addEventListener("click", (e) => {
      const tr = e.target.closest && e.target.closest("tr[data-href]");
      if (!tr || e.target.closest("a,button,input,select,label")) return;
      if (window.getSelection && String(window.getSelection()).length) return; // 文字を選択中は遷移しない
      if (e.metaKey || e.ctrlKey) window.open(tr.dataset.href, "_blank");
      else location.href = tr.dataset.href;
    });
  })();

  // --- Tab navigation ---
  // 旧ページ（「詳細 ▼」のドロップダウン付き）: メニューが横スクロール枠に切り取られて
  // 開けなかったため、中のタブを取り出して横一列に並べ直す。
  const moreWrap = document.getElementById("muni-more-tabs");
  if (moreWrap) {
    moreWrap.querySelectorAll("#muni-more-tabs-menu [data-tab]").forEach((b) => {
      b.className = "tab-inactive shrink-0 px-4 py-3 text-sm whitespace-nowrap transition";
      moreWrap.parentNode.insertBefore(b, moreWrap);
    });
    moreWrap.remove();
  }

  // タブ列が横にスクロールできるとき、右端に「続きあり」の目印を出す
  document.querySelectorAll(".subnav-sticky .overflow-x-auto").forEach((bar) => {
    bar.classList.add("subnav-scroll");
    const update = () => bar.classList.toggle("has-more-right", bar.scrollLeft + bar.clientWidth < bar.scrollWidth - 4);
    bar.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();
  });

  const tabBtns = document.querySelectorAll("[data-tab]");
  const tabPanels = document.querySelectorAll("[data-tab-panel]");

  function setActiveTab(target) {
    tabBtns.forEach((b) => {
      const active = b.dataset.tab === target;
      b.classList.toggle("tab-active", active);
      b.classList.toggle("tab-inactive", !active);
      b.setAttribute("aria-selected", active ? "true" : "false");
      if (active) {
        // 横スクロールのタブ列で、選んだタブが見える位置までずらす（ページ自体は動かさない）
        const bar = b.parentElement;
        if (bar && bar.scrollWidth > bar.clientWidth) {
          const left = b.offsetLeft - (bar.clientWidth - b.offsetWidth) / 2;
          bar.scrollTo({ left: Math.max(0, left), behavior: "smooth" });
        }
      }
    });
    tabPanels.forEach((panel) => {
      panel.classList.toggle("hidden", panel.dataset.tabPanel !== target);
    });
    const activePanel = document.querySelector(`[data-tab-panel="${target}"]`);
    if (activePanel) {
      requestAnimationFrame(() => {
        if (typeof resizeChartsIn === "function") resizeChartsIn(activePanel);
      });
    }
    history.replaceState(null, "", `#${target}`);
  }

  if (tabBtns.length) {
    tabBtns.forEach((btn) => {
      btn.addEventListener("click", () => setActiveTab(btn.dataset.tab));
    });

    function activateFromHash() {
      const hash = location.hash.replace("#", "");
      if (!hash) return;
      const panel = document.querySelector(`[data-tab-panel="${hash}"]`);
      if (panel) setActiveTab(hash);
    }

    activateFromHash();
    window.addEventListener("hashchange", activateFromHash);
  }

  // --- レポート作成: 市区町村を選ぶとレポートページへ移動 ---
  const reportSearch = document.getElementById("report-search");
  const reportResults = document.getElementById("report-results");
  if (reportSearch && reportResults) {
    setupAutocomplete("report-search", "report-results", "report-search-wrap", (item) => {
      if (typeof gtag === "function") gtag("event", "report_area_select", { area: `${item.pref_slug}/${item.slug}` });
      location.href = `/report/${item.pref_slug}/${item.slug}`;
    }, { municipalitiesOnly: true, limit: 10 });
  }

  // --- 計測（GA4）: data-track を付けたリンク・ボタンのクリックと、市区町村ページのタブ切り替え ---
  function pageType() {
    const p = location.pathname;
    if (p === "/") return "home";
    if (/^\/price\/[^/]+\/[^/]+\/area\//.test(p)) return "district";
    if (/^\/price\/[^/]+\/[^/]+/.test(p)) return "municipality";
    if (/^\/price\/[^/]+/.test(p)) return "prefecture";
    return p.split("/")[1] || "other";
  }
  document.addEventListener("click", (e) => {
    const el = e.target.closest("[data-track]");
    if (!el || typeof gtag !== "function") return;
    gtag("event", el.dataset.track, { area: el.dataset.area || "", page_type: pageType() });
  });
  document.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (typeof gtag === "function") gtag("event", "area_tab_view", { tab: btn.dataset.tab, page_type: pageType() });
    });
  });

  // --- Collapsible yearly tables (accordion) ---
  // 「調査年」で始まる年次テーブル（地価公示の推移など）は、最新 VISIBLE 行のみ
  // 初期表示し、残りをトグルで開閉する。テンプレート側の変更を必要とせず、
  // 既に生成済みの表にもクライアント側で適用できる。
  function initYearlyAccordion() {
    const VISIBLE = 5;
    document.querySelectorAll("table").forEach((table) => {
      if (table.dataset.accordionReady) return;
      const headers = table.querySelectorAll("thead th");
      if (!headers.length) return;
      if (headers[0].textContent.trim() !== "調査年") return;
      const tbody = table.querySelector("tbody");
      if (!tbody) return;
      const rows = Array.from(tbody.children).filter((el) => el.tagName === "TR");
      if (rows.length <= VISIBLE) return;

      table.dataset.accordionReady = "1";
      const hiddenRows = rows.slice(VISIBLE);
      // display を直接操作（.hidden クラス／Tailwind の有無に依存しない）
      hiddenRows.forEach((r) => {
        r.style.display = "none";
      });

      const openLabel = "過去の調査年をすべて表示（" + hiddenRows.length + "年分）";
      const tfoot = document.createElement("tfoot");
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.className = "p-0";
      td.colSpan = headers.length;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className =
        "w-full px-4 py-3 text-sm font-medium text-brand-700 hover:bg-brand-50/50 transition flex items-center justify-center gap-1.5 border-t border-slate-100";
      btn.setAttribute("aria-expanded", "false");
      btn.innerHTML =
        '<span>' +
        openLabel +
        '</span><svg class="w-4 h-4 transition-transform" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7"/></svg>';

      let open = false;
      btn.addEventListener("click", () => {
        open = !open;
        hiddenRows.forEach((r) => {
          r.style.display = open ? "" : "none";
        });
        btn.setAttribute("aria-expanded", String(open));
        const span = btn.querySelector("span");
        const icon = btn.querySelector("svg");
        if (span) span.textContent = open ? "閉じる" : openLabel;
        if (icon) icon.style.transform = open ? "rotate(180deg)" : "";
      });

      td.appendChild(btn);
      tr.appendChild(td);
      tfoot.appendChild(tr);
      table.appendChild(tfoot);
    });
  }
  initYearlyAccordion();
})();
