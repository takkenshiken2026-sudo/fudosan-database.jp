(function () {
  "use strict";

  window.initLandPriceMap = function (prefSlug, muniSlug, year) {
    const mapEl = document.getElementById("land-map");
    if (!mapEl || typeof L === "undefined") return;
    const tbody = document.getElementById("land-points-body");

    // 地点データが無いとき（読み込み失敗を含む）は、空の地図と空の表を出さない
    function hideEmpty() {
      const tableWrap = tbody && tbody.closest(".overflow-x-auto");
      [mapEl, tableWrap].forEach((el) => {
        if (!el) return;
        el.classList.add("hidden");
        const h = el.previousElementSibling;
        if (h && h.tagName === "H3") h.classList.add("hidden");
      });
    }

    // 最新の調査年の地点（静的ファイル。GitHub Pages には /api が無い）
    fetch(`/data/land/${prefSlug}/${muniSlug}.json`)
      .then((r) => (r.ok ? r.json() : []))
      .then((points) => {
        const located = points.filter((p) => p.latitude && p.longitude);
        if (!located.length) {
          hideEmpty();
          return;
        }
        const map = L.map("land-map", { scrollWheelZoom: false }).setView([35.68, 139.76], 13);
        L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
          attribution: "© OpenStreetMap",
          maxZoom: 18,
        }).addTo(map);
        const bounds = [];
        points.forEach((p) => {
          if (!p.latitude || !p.longitude) return;
          const latlng = [p.latitude, p.longitude];
          bounds.push(latlng);
          const price = p.unit_price
            ? `${Math.round(p.unit_price).toLocaleString()}円/㎡`
            : "—";
          const yoy =
            p.year_on_year_change_rate != null
              ? `<br>前年比: ${p.year_on_year_change_rate >= 0 ? "+" : ""}${p.year_on_year_change_rate.toFixed(1)}%`
              : "";
          L.circleMarker(latlng, {
            radius: 6,
            color: "#0284c7",
            fillColor: "#0ea5e9",
            fillOpacity: 0.75,
            weight: 2,
          })
            .addTo(map)
            .bindPopup(
              `<strong>${p.location || "地価公示地点"}</strong><br>${price}${yoy}`
            );
        });
        if (bounds.length) map.fitBounds(bounds, { padding: [24, 24] });
        renderLandTable(points);
      })
      .catch(hideEmpty);

    function renderLandTable(points) {
      if (!tbody) return;
      tbody.innerHTML = points
        .slice(0, 50)
        .map(
          (p) => `
        <tr>
          <td class="px-3 py-2">${p.location || "—"}</td>
          <td class="px-3 py-2 text-right tabular-nums">${p.unit_price ? p.unit_price.toLocaleString() + "円" : "—"}</td>
          <td class="px-3 py-2 text-right tabular-nums hidden sm:table-cell">${p.year_on_year_change_rate != null ? (p.year_on_year_change_rate >= 0 ? "+" : "") + p.year_on_year_change_rate.toFixed(1) + "%" : "—"}</td>
          <td class="px-3 py-2 hidden md:table-cell">${p.nearest_station || "—"}</td>
        </tr>`
        )
        .join("");
    }
  };
})();
