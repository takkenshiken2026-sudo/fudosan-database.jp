// エリア比較: /data/compare/{県}/{市区町村}.json を 2 つ読み込んで並べる。
// 公開サイトは静的配信なので、任意の組み合わせのページは用意できない。URL は
// /compare/?a=tokyo/setagaya-ku&b=tokyo/shibuya-ku の形で、結果はブラウザ側で描く。
(function () {
  "use strict";

  const root = document.getElementById("compare-result");
  if (!root) return;

  const SLUG = /^[a-z0-9-]+\/[a-z0-9-]+$/;
  const params = new URLSearchParams(location.search);
  const a = params.get("a") || root.dataset.a || "";
  const b = params.get("b") || root.dataset.b || "";
  if (!SLUG.test(a) || !SLUG.test(b)) return;

  const esc = (s) =>
    String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function man(v) {
    if (v == null) return null;
    const m = v / 10000;
    if (m >= 10000) return `${(m / 10000).toFixed(2)}億円`;
    return `${Math.round(m).toLocaleString()}万円`;
  }
  function perSqm(v) {
    return v == null ? null : `${(v / 10000).toFixed(1)}万円/㎡`;
  }
  function perTsubo(v) {
    return v == null ? null : `${Math.round(v / 10000).toLocaleString()}万円/坪`;
  }
  function yen(v) {
    return v == null ? null : `${Math.round(v).toLocaleString()}円/㎡`;
  }
  // 上昇は赤▲・下落は青▼（不動産・株価の国内慣行）
  function change(v) {
    if (v == null) return null;
    const up = v >= 0;
    return `<span class="${up ? "text-rose-600" : "text-sky-700"} font-semibold">${up ? "▲" : "▼"}${Math.abs(v).toFixed(1)}%</span>`;
  }

  const ROWS = [
    { group: "中古マンション", label: "価格（中央値）", get: (s) => man(s.type_summary?.mansion?.median_price) },
    { group: "中古マンション", label: "㎡単価（中央値）", get: (s) => perSqm(s.type_summary?.mansion?.median_unit_price) },
    { group: "中古マンション", label: "前年比（㎡単価）", get: (s) => change(s.type_summary?.mansion?.yoy_pct), html: true },
    { group: "土地", label: "坪単価（中央値）", get: (s) => perTsubo(s.type_summary?.land?.median_tsubo_price) },
    { group: "土地", label: "前年比（㎡単価）", get: (s) => change(s.type_summary?.land?.yoy_pct), html: true },
    { group: "戸建", label: "価格（中央値）", get: (s) => man(s.type_summary?.house?.median_price) },
    { group: "戸建", label: "前年比（価格）", get: (s) => change(s.type_summary?.house?.yoy_pct), html: true },
    { group: "地価公示", label: "平均地価", get: (s) => yen(s.land_prices?.point_count ? s.land_prices.avg_unit_price : null) },
    { group: "地価公示", label: "前年比（平均）", get: (s) => change(s.land_prices?.point_count ? s.land_prices.yoy_change_avg : null), html: true },
    {
      group: "取引件数",
      label: "集計期間の合計",
      get: (s) => {
        const t = s.type_summary || {};
        const n = ["mansion", "land", "house"].reduce((acc, k) => acc + (t[k]?.count || 0), 0);
        return n ? `${n.toLocaleString()}件` : null;
      },
    },
  ];

  function render(L, R) {
    const nameL = `${L.prefecture_name}${L.name_ja}`;
    const nameR = `${R.prefecture_name}${R.name_ja}`;
    const period = (L.type_summary || R.type_summary || {}).period_label;
    let lastGroup = "";
    const body = ROWS.map((row) => {
      const l = row.get(L);
      const r = row.get(R);
      if (l == null && r == null) return "";
      const g = row.group !== lastGroup ? row.group : "";
      lastGroup = row.group;
      const cell = (v) => (v == null ? '<span class="text-slate-400">—</span>' : row.html ? v : esc(v));
      return `<tr class="${g ? "border-t border-slate-200" : ""}">
        <th scope="row" class="px-3 py-2.5 text-left font-normal text-slate-600 align-top">
          ${g ? `<span class="block text-xs font-bold text-slate-500">${esc(g)}</span>` : ""}${esc(row.label)}
        </th>
        <td class="px-3 py-2.5 text-right tabular-nums font-medium">${cell(l)}</td>
        <td class="px-3 py-2.5 text-right tabular-nums font-medium">${cell(r)}</td>
      </tr>`;
    }).join("");

    root.innerHTML = `
      <h2 class="text-xl font-bold mb-1">${esc(nameL)} と ${esc(nameR)} の相場比較</h2>
      <p class="text-xs text-slate-500 mb-4">${period ? `集計期間: ${esc(period)}（国土交通省 不動産情報ライブラリの取引価格）。` : ""}中央値は外れ値の影響を受けにくい「真ん中の値」です。件数が少ない項目は「—」と表示します。</p>
      <div class="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm mb-8">
        <table class="w-full text-sm">
          <thead class="bg-slate-50 text-slate-600">
            <tr>
              <th class="px-3 py-2.5 text-left w-2/5"></th>
              <th class="px-3 py-2.5 text-right"><a class="text-brand-700 hover:underline" href="/price/${esc(L.prefecture_slug)}/${esc(L.slug)}">${esc(L.name_ja)}</a></th>
              <th class="px-3 py-2.5 text-right"><a class="text-amber-700 hover:underline" href="/price/${esc(R.prefecture_slug)}/${esc(R.slug)}">${esc(R.name_ja)}</a></th>
            </tr>
          </thead>
          <tbody>${body}</tbody>
        </table>
      </div>
      <div class="grid md:grid-cols-2 gap-6 mb-8">
        <div class="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"><div class="chart-card chart-card--tall"><canvas id="chart-compare-yearly"></canvas></div></div>
        <div class="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"><div class="chart-card chart-card--tall"><canvas id="chart-compare-land-yearly"></canvas></div></div>
      </div>
      <div class="grid sm:grid-cols-2 gap-3">
        <a href="/price/${esc(L.prefecture_slug)}/${esc(L.slug)}" class="compare-teaser"><span class="font-medium">${esc(nameL)}の相場を詳しく見る</span></a>
        <a href="/price/${esc(R.prefecture_slug)}/${esc(R.slug)}" class="compare-teaser"><span class="font-medium">${esc(nameR)}の相場を詳しく見る</span></a>
      </div>`;

    const inA = document.getElementById("compare-search-a");
    const inB = document.getElementById("compare-search-b");
    if (inA && !inA.value) inA.value = nameL;
    if (inB && !inB.value) inB.value = nameR;
    const hA = document.getElementById("compare-a");
    const hB = document.getElementById("compare-b");
    if (hA) hA.value = a;
    if (hB) hB.value = b;
    document.title = `${L.name_ja}と${R.name_ja}の不動産相場比較｜${document.title.split("｜").pop()}`;
    if (typeof gtag === "function") gtag("event", "compare_view", { area_a: a, area_b: b });

    const draw = () => typeof initCompareCharts === "function" && initCompareCharts({ left: L, right: R });
    if (document.readyState === "complete") draw();
    else window.addEventListener("load", draw);
  }

  document.getElementById("compare-empty")?.classList.add("hidden");
  root.innerHTML = '<p class="text-sm text-slate-500">比較データを読み込んでいます…</p>';
  Promise.all(
    [a, b].map((p) =>
      fetch(`/data/compare/${p}.json`).then((r) => {
        if (!r.ok) throw new Error(p);
        return r.json();
      })
    )
  )
    .then(([L, R]) => render(L, R))
    .catch(() => {
      root.innerHTML = '<p class="text-sm text-rose-700">比較データを読み込めませんでした。市区町村を選び直してください。</p>';
      document.getElementById("compare-empty")?.classList.remove("hidden");
    });
})();
