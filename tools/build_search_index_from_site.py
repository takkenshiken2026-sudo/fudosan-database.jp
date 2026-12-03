"""公開済みの静的サイト（gh-pages の HTML）から検索用データを作る（DB 不要）。

本来の検索データ（/data/search/...）は tools/build_public_site.py が DB から書き出す。
ただし全ページの再ビルドには約12GBの DB が必要なので、それを待たずに検索窓だけを
本番で動かすため、公開中のページに埋め込まれた値から同じ形式のファイルを作る。
次回ローカルで全ページを再ビルドすると、DB 由来の同じファイルに置き換わる。

読むもの:
- 市区町村ページ   price/{県}/{市区町村}/index.html の initMunicipalityCharts({...})
- 地区ページ       price/{県}/{市区町村}/area/{地区}/index.html の initDistrictCharts({...})
- 駅ページ         station/{id}/index.html の <meta name="description">

使い方:
    python tools/build_search_index_from_site.py <公開サイトのフォルダ>
    （<フォルダ>/data/search/ 以下に書き出す）
"""

from __future__ import annotations

import html
import json
import re
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.web.static_data import municipality_reading, reading, romaji, shard_key  # noqa: E402

MUNI_RE = re.compile(
    r'initMunicipalityCharts\(\{"code": "(\d+)", "name_ja": "((?:[^"\\]|\\.)*)", "slug": "([a-z0-9-]+)", '
    r'"prefecture_code": "(\d+)", "prefecture_name": "((?:[^"\\]|\\.)*)", "prefecture_slug": "([a-z0-9-]+)", '
    r'"total_transactions": (\d+)'
)
DISTRICT_RE = re.compile(
    r'initDistrictCharts\(\{"code": "([0-9A-Z]+)", "name": "((?:[^"\\]|\\.)*)", "slug": "([a-z0-9-]+)", '
    r'"municipality_code": "\d+", "municipality_name": "((?:[^"\\]|\\.)*)", "municipality_slug": "([a-z0-9-]+)", '
    r'"prefecture_code": "\d+", "prefecture_name": "((?:[^"\\]|\\.)*)", "prefecture_slug": "([a-z0-9-]+)"'
)
STATION_RE = re.compile(
    r'<meta name="description" content="(.+?)駅（(.*?)）の乗降客数推移。(.*?)の鉄道駅データ[^"]*?'
    r'最新\d+年: 約([\d,]+)人/日。"'
)


def _unjson(s: str) -> str:
    return json.loads(f'"{s}"')


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def parse_muni(path: Path):
    m = MUNI_RE.search(_read(path))
    if not m:
        return None
    code, name, slug, pref_code, pref_name, pref_slug, count = m.groups()
    return code, _unjson(name), slug, pref_code, _unjson(pref_name), pref_slug, int(count)


def parse_district(path: Path):
    m = DISTRICT_RE.search(_read(path))
    if not m:
        return None
    _code, name, slug, muni_name, muni_slug, pref_name, pref_slug = m.groups()
    return _unjson(name), _unjson(muni_name), _unjson(pref_name), pref_slug, muni_slug, slug


def parse_station(path: Path):
    m = STATION_RE.search(_read(path))
    if not m:
        return None
    name, line, pref, passengers = (html.unescape(g) for g in m.groups())
    return name, line, pref, int(path.parent.name), int(passengers.replace(",", ""))


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def build(site: Path) -> dict[str, int]:
    muni_files = sorted(p for p in site.glob("price/*/*/index.html"))
    district_files = sorted(site.glob("price/*/*/area/*/index.html"))
    station_files = sorted(p for p in site.glob("station/*/index.html") if p.parent.name.isdigit())

    with ProcessPoolExecutor() as ex:
        munis = [r for r in ex.map(parse_muni, muni_files, chunksize=32) if r]
        districts = [r for r in ex.map(parse_district, district_files, chunksize=256) if r]
        stations = [r for r in ex.map(parse_station, station_files, chunksize=256) if r]

    # 市区町村と都道府県（static_data.municipality_index と同じ形）
    munis.sort(key=lambda r: r[0])
    items = []
    for code, name, slug, _pc, pref_name, pref_slug, count in munis:
        kana = municipality_reading(code, name)
        items.append([name, pref_name, pref_slug, slug, count, kana, romaji(kana)])
    prefs: dict[str, tuple[str, str]] = {}
    for _code, _name, _slug, pref_code, pref_name, pref_slug, _count in munis:
        prefs.setdefault(pref_code, (pref_name, pref_slug))
    pref_items = [[n, s, reading(n), romaji(n)] for _c, (n, s) in sorted(prefs.items())]

    # 地区（static_data.district_shards と同じ形。市区町村の件数が多い順）
    muni_count = {(pref_slug, slug): count for _c, _n, slug, _pc, _pn, pref_slug, count in munis}
    district_shards: dict[str, list] = defaultdict(list)
    for name, muni_name, pref_name, pref_slug, muni_slug, area_slug in districts:
        district_shards[shard_key(name)].append(
            [name, muni_name, pref_name, pref_slug, muni_slug, area_slug, muni_count.get((pref_slug, muni_slug), 0)]
        )
    for rows in district_shards.values():
        rows.sort(key=lambda r: -r[6])

    # 駅（static_data.station_shards と同じ形。乗降客数が多い順）
    stations.sort(key=lambda r: -r[4])
    station_shards: dict[str, list] = defaultdict(list)
    for name, line, pref, sid, passengers in stations:
        station_shards[shard_key(name)].append([name, line, pref, sid, passengers])

    out = site / "data" / "search"
    _write(out / "municipalities.json", {
        "fields": ["name", "pref_name", "pref_slug", "slug", "count", "kana", "roman"],
        "municipalities": items,
        "prefectures": pref_items,
        "districts_keys": sorted(district_shards),
        "stations_keys": sorted(station_shards),
    })
    for key, rows in district_shards.items():
        _write(out / "districts" / f"{key}.json", rows)
    for key, rows in station_shards.items():
        _write(out / "stations" / f"{key}.json", rows)

    return {
        "municipality_pages": len(muni_files), "municipalities": len(items), "prefectures": len(pref_items),
        "district_pages": len(district_files), "districts": len(districts),
        "station_pages": len(station_files), "stations": len(stations),
    }


def main() -> None:
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    stats = build(Path(sys.argv[1]))
    for k, v in stats.items():
        print(f"{k}: {v:,}")


if __name__ == "__main__":
    main()
