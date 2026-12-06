"""静的サイト（GitHub Pages）用のデータファイル。

GitHub Pages には /api/... の受け口が無いため、検索・地価地図・エリア比較で使う
データを、あらかじめ JSON ファイルとして書き出す。開発サーバーでも同じ URL
（/data/...）で同じ内容を返すので、ブラウザ側の処理は 1 通りで済む。

ファイル一覧:
- /data/search/municipalities.json       市区町村と都道府県（検索窓で最初に読む。約 2 千件）
- /data/search/districts/{key}.json      地区（名前の 1 文字目ごとに分割。前方一致で探す）
- /data/search/stations/{key}.json       鉄道駅（同上）
- /data/land/{pref}/{muni}.json          地価公示地点（地図用）
- /data/compare/{pref}/{muni}.json       エリア比較用の要約
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator, Optional

from pykakasi import kakasi
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import services
from app.db import Municipality, MunicipalityPageMeta, Prefecture, StationPassenger

_kks = kakasi()
_kks.setMode("J", "H")
_kks.setMode("K", "H")
_to_hira = _kks.getConverter()

_kks_r = kakasi()
_kks_r.setMode("H", "a")
_kks_r.setMode("K", "a")
_kks_r.setMode("J", "a")
_to_roman = _kks_r.getConverter()


def reading(text: str) -> str:
    """ひらがな読み（検索用。漢字の読みは機械変換なので完全ではない）。"""
    return _to_hira.do(text or "")


@lru_cache(maxsize=1)
def _official_kana() -> dict:
    """日本郵便の郵便番号データ由来の市区町村の読み（tools/build_municipality_kana.py で生成）。"""
    path = Path(__file__).with_name("municipality_kana.json")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"by_code": {}, "by_pref_name": {}}


def municipality_reading(code: str, name: str) -> str:
    """市区町村のひらがな読み。公式の読みが無いものだけ機械変換にする。"""
    kana = _official_kana()
    return (
        kana["by_code"].get(code)
        or kana["by_pref_name"].get((code or "")[:2] + name)
        or reading(name)
    )


def romaji(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _to_roman.do(text or "").lower())


def shard_key(name: str) -> str:
    """名前の 1 文字目からファイル名を作る（例: 自 → 81ea）。"""
    if not name:
        return "0"
    return format(ord(name[0]), "x")


def municipality_index(db: Session) -> dict[str, Any]:
    rows = db.execute(
        select(
            Municipality.code,
            Municipality.name_ja,
            Municipality.slug,
            Prefecture.name_ja,
            Prefecture.slug,
            MunicipalityPageMeta.total_transactions,
        )
        .join(Prefecture, Prefecture.code == Municipality.prefecture_code)
        .outerjoin(
            MunicipalityPageMeta,
            MunicipalityPageMeta.municipality_code == Municipality.code,
        )
        .order_by(Municipality.code)
    ).all()
    items = []
    for code, name, slug, pref_name, pref_slug, count in rows:
        if not slug or not pref_slug:
            continue
        # [名前, 都道府県名, 都道府県slug, slug, 累計件数, 読み, ローマ字]
        kana = municipality_reading(code, name)
        items.append(
            [name, pref_name, pref_slug, slug, int(count or 0), kana, romaji(kana)]
        )
    prefs = [
        [p.name_ja, p.slug, reading(p.name_ja), romaji(p.name_ja)]
        for p in db.scalars(select(Prefecture).order_by(Prefecture.code)).all()
        if p.slug
    ]
    return {
        "fields": ["name", "pref_name", "pref_slug", "slug", "count", "kana", "roman"],
        "municipalities": items,
        "prefectures": prefs,
    }


def district_shards(db: Session) -> dict[str, list[list[Any]]]:
    """地区の検索データ（名前の 1 文字目で分割）。"""
    from app.reinfolib.district_pages import list_publishable_district_rows

    munis = {
        (pref_slug, muni_slug): (name, count)
        for name, pref_slug, muni_slug, count in db.execute(
            select(
                Municipality.name_ja,
                Prefecture.slug,
                Municipality.slug,
                MunicipalityPageMeta.total_transactions,
            )
            .join(Prefecture, Prefecture.code == Municipality.prefecture_code)
            .outerjoin(
                MunicipalityPageMeta,
                MunicipalityPageMeta.municipality_code == Municipality.code,
            )
        ).all()
    }
    pref_names = {p.slug: p.name_ja for p in db.scalars(select(Prefecture)).all()}
    shards: dict[str, list[list[Any]]] = defaultdict(list)
    for pref_slug, muni_slug, area_slug, _code, name in list_publishable_district_rows(db):
        muni_name, muni_count = munis.get((pref_slug, muni_slug), ("", 0))
        # [地区名, 市区町村名, 都道府県名, 都道府県slug, 市区町村slug, 地区slug, 市区町村の件数]
        shards[shard_key(name)].append(
            [name, muni_name, pref_names.get(pref_slug, ""), pref_slug, muni_slug, area_slug, int(muni_count or 0)]
        )
    for items in shards.values():
        items.sort(key=lambda r: -r[6])
    return shards


def station_shards(db: Session) -> dict[str, list[list[Any]]]:
    prefs = {p.code: p.name_ja for p in db.scalars(select(Prefecture)).all()}
    shards: dict[str, list[list[Any]]] = defaultdict(list)
    rows = db.scalars(
        select(StationPassenger)
        .where(StationPassenger.latest_passengers > 0)
        .order_by(StationPassenger.latest_passengers.desc(), StationPassenger.id)
    ).all()
    for s in rows:
        if not s.station_name:
            continue
        # [駅名, 路線名, 都道府県名, 駅ID, 乗降客数]
        shards[shard_key(s.station_name)].append(
            [s.station_name, s.line_name or "", prefs.get(s.prefecture_code or "", ""), s.id, int(s.latest_passengers or 0)]
        )
    return shards


def land_points(db: Session, municipality_code: str) -> list[dict[str, Any]]:
    return [
        p.model_dump()
        for p in services.list_land_price_points(db, municipality_code, limit=300)
    ]


def compare_side(db: Session, prefecture: Prefecture, municipality: Municipality) -> dict[str, Any]:
    return services._municipality_to_compare_side(db, prefecture, municipality).model_dump()


def iter_municipalities(db: Session) -> Iterator[tuple[Prefecture, Municipality]]:
    prefs = {p.code: p for p in db.scalars(select(Prefecture)).all()}
    for m in db.scalars(select(Municipality).order_by(Municipality.code)).all():
        p = prefs.get(m.prefecture_code)
        if p and p.slug and m.slug:
            yield p, m


def resolve(db: Session, pref_slug: str, muni_slug: str) -> Optional[tuple[Prefecture, Municipality]]:
    pref, muni = services.resolve_municipality(db, pref_slug, muni_slug)
    if not pref or not muni:
        return None
    return pref, muni
