"""物件種別ごとの相場（中央値）と、同じ種別どうしの前年比を求める。

従来の「平均取引価格」「前年比」は、土地・戸建・マンション・山林などを混ぜた
取引総額の平均だった。大型取引 1 件で数倍に跳ね（例: 一関市 +323%）、
種別の構成比が変わるだけでも上下するため、相場の目安として使えなかった。

ここでは次の方針で集計する。

- 種別を分ける（中古マンション / 土地 / 戸建）
- 平均ではなく中央値を使う（外れ値に強い）
- 集計途中の四半期は使わない（全国件数が直前 4 四半期平均の 6 割未満の四半期を
  「集計途中」とみなし、相場・前年比の計算から外す）
- 相場は確定済みの直近 12 四半期、前年比は直近 4 四半期と、その前の 4 四半期の比較
- 前年比は両期間とも MIN_YOY_SAMPLES 件以上ある場合だけ出す
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass
from statistics import median
from typing import Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas import MarketTypeStat, TypeMarketSummary
from app.db import MunicipalityTradeStat, TradeTransaction

TSUBO_PER_SQM = 3.305785  # 1坪 = 3.305785㎡
WINDOW_QUARTERS = 12
YOY_QUARTERS = 4
MIN_SAMPLES = 5
MIN_YOY_SAMPLES = 20
INCOMPLETE_RATIO = 0.6

TYPE_KEYS = ("mansion", "land", "house")
TYPE_LABELS = {"mansion": "中古マンション", "land": "土地", "house": "戸建"}


def classify(property_type: Optional[str]) -> Optional[str]:
    if not property_type:
        return None
    if "マンション" in property_type:
        return "mansion"
    if property_type == "宅地(土地)":
        return "land"
    if property_type == "宅地(土地と建物)":
        return "house"
    return None  # 林地・農地などは相場の対象外


def quarter_index(year: int, quarter: int) -> int:
    return year * 4 + (quarter - 1)


def quarter_from_index(idx: int) -> tuple[int, int]:
    return idx // 4, idx % 4 + 1


def quarter_label(idx: int) -> str:
    y, q = quarter_from_index(idx)
    return f"{y}年第{q}四半期"


def period_label(start_idx: int, end_idx: int) -> str:
    sy, sq = quarter_from_index(start_idx)
    ey, eq = quarter_from_index(end_idx)
    return f"{sy}年{(sq - 1) * 3 + 1}月〜{ey}年{eq * 3}月"


_complete_cache: dict[str, tuple[float, Optional[tuple[int, int]]]] = {}


def complete_through(db: Session) -> Optional[tuple[int, int]]:
    """集計が確定しているとみなせる最新の四半期（全国の件数で判定）。"""
    cached = _complete_cache.get("v")
    if cached and time.time() - cached[0] < 3600:
        return cached[1]
    rows = db.execute(
        select(
            MunicipalityTradeStat.trade_year,
            MunicipalityTradeStat.trade_quarter,
            func.sum(MunicipalityTradeStat.transaction_count),
        )
        .where(MunicipalityTradeStat.price_classification == "01")
        .group_by(MunicipalityTradeStat.trade_year, MunicipalityTradeStat.trade_quarter)
    ).all()
    counts = {quarter_index(int(y), int(q)): int(c or 0) for y, q, c in rows if y and q}
    result = latest_complete_quarter(counts)
    _complete_cache["v"] = (time.time(), result)
    return result


def complete_index(db: Session) -> Optional[int]:
    ct = complete_through(db)
    return quarter_index(*ct) if ct else None


def complete_filter(db: Session, year_col, quarter_col):
    """集計途中の四半期を除く SQL 条件（判定できない場合は常に真）。"""
    idx = complete_index(db)
    if idx is None:
        return year_col.isnot(None)
    return (year_col * 4 + quarter_col - 1) <= idx


def mark_partial_year(db: Session, yearly: list) -> list:
    """最新年が集計途中なら、確定済み四半期数を記録し、件数の前年比を消す。"""
    ct = complete_through(db)
    if not ct or not yearly:
        return yearly
    year, quarter = ct
    last = yearly[-1]
    if last.trade_year == year and quarter < 4:
        last.quarters = quarter
        last.yoy_transaction_pct = None
    return yearly


def latest_complete_quarter(counts: dict[int, int]) -> Optional[tuple[int, int]]:
    if not counts:
        return None
    ordered = sorted(counts)
    latest = ordered[-1]
    # 最新から遡り、直前 4 四半期平均の INCOMPLETE_RATIO 以上ある四半期を確定とみなす
    for idx in reversed(ordered):
        prev = [counts.get(idx - k, 0) for k in range(1, 5)]
        prev = [c for c in prev if c > 0]
        if not prev:
            return quarter_from_index(idx)
        if counts[idx] >= INCOMPLETE_RATIO * (sum(prev) / len(prev)):
            return quarter_from_index(idx)
        if latest - idx >= 4:  # 1 年以上遡っても見つからなければ最新を採用
            break
    return quarter_from_index(latest)


@dataclass(slots=True)  # 全国分（約140万件）を持つので、1 件あたりのメモリを抑える
class _Row:
    kind: str
    qidx: int
    price: float
    unit: Optional[float]  # 円/㎡


def _unit_price(kind: str, price: float, area: Optional[float], unit_price: Optional[int]) -> Optional[float]:
    if kind == "land":
        if unit_price:
            return float(unit_price)
        if area:
            return price / area
        return None
    if kind == "mansion" and area:
        return price / area
    return None


def summarize(rows: Iterable[_Row], end_idx: int) -> TypeMarketSummary:
    start_idx = end_idx - WINDOW_QUARTERS + 1
    cur_start = end_idx - YOY_QUARTERS + 1
    prev_start = cur_start - YOY_QUARTERS
    first = min(start_idx, prev_start)
    window: dict[str, list[_Row]] = defaultdict(list)
    for r in rows:
        if first <= r.qidx <= end_idx:
            window[r.kind].append(r)

    stats: dict[str, Optional[MarketTypeStat]] = {}
    for kind in TYPE_KEYS:
        items = [r for r in window.get(kind, []) if start_idx <= r.qidx <= end_idx]
        if len(items) < MIN_SAMPLES:
            stats[kind] = None
            continue
        prices = [r.price for r in items]
        units = [r.unit for r in items if r.unit]
        metric = (lambda rs: [r.unit for r in rs if r.unit]) if kind in ("mansion", "land") else (
            lambda rs: [r.price for r in rs]
        )
        cur = metric([r for r in window[kind] if cur_start <= r.qidx <= end_idx])
        prev = metric([r for r in window[kind] if prev_start <= r.qidx < cur_start])
        yoy = None
        if len(cur) >= MIN_YOY_SAMPLES and len(prev) >= MIN_YOY_SAMPLES:
            pm = median(prev)
            if pm:
                yoy = (median(cur) - pm) / pm * 100
        unit_med = median(units) if len(units) >= MIN_SAMPLES else None
        stats[kind] = MarketTypeStat(
            kind=kind,
            label=TYPE_LABELS[kind],
            count=len(items),
            median_price=median(prices),
            median_unit_price=unit_med,
            median_tsubo_price=unit_med * TSUBO_PER_SQM if unit_med else None,
            yoy_pct=yoy,
            yoy_basis="㎡単価の中央値" if kind in ("mansion", "land") else "取引価格の中央値",
        )
    return TypeMarketSummary(
        period_label=period_label(start_idx, end_idx),
        yoy_label=f"{period_label(cur_start, end_idx)}と前年同期の比較",
        complete_through=quarter_label(end_idx),
        mansion=stats["mansion"],
        land=stats["land"],
        house=stats["house"],
    )


def _query_rows(
    db: Session,
    end_idx: int,
    municipality_code: Optional[str] = None,
    district_code: Optional[str] = None,
):
    start_idx = end_idx - max(WINDOW_QUARTERS, YOY_QUARTERS * 2) + 1
    sy, _ = quarter_from_index(start_idx)
    ey, _ = quarter_from_index(end_idx)
    q = select(
        TradeTransaction.municipality_code,
        TradeTransaction.property_type,
        TradeTransaction.trade_year,
        TradeTransaction.trade_quarter,
        TradeTransaction.trade_price,
        TradeTransaction.area,
        TradeTransaction.unit_price,
    ).where(
        TradeTransaction.price_classification == "01",
        TradeTransaction.trade_year >= sy,
        TradeTransaction.trade_year <= ey,
        TradeTransaction.trade_price > 0,
    )
    if municipality_code:
        q = q.where(TradeTransaction.municipality_code == municipality_code)
    if district_code:
        q = q.where(TradeTransaction.district_code == district_code)
    # 全国分は 100 万件を超えるので、まとめて読み込まず少しずつ受け取る（メモリ節約）
    for code, ptype, y, qq, price, area, unit in db.execute(q.execution_options(yield_per=20_000)):
        kind = classify(ptype)
        if not kind or not y or not qq:
            continue
        idx = quarter_index(int(y), int(qq))
        if idx < start_idx or idx > end_idx:
            continue
        yield code, _Row(kind, idx, float(price), _unit_price(kind, float(price), area, unit))


def representative(summary: Optional[TypeMarketSummary]) -> Optional[MarketTypeStat]:
    """前年比を代表させる種別（中古マンション→土地→戸建の順で前年比があるもの）。"""
    if not summary:
        return None
    for stat in (summary.mansion, summary.land, summary.house):
        if stat and stat.yoy_pct is not None:
            return stat
    return None


def get_type_summary(db: Session, municipality_code: str) -> Optional[TypeMarketSummary]:
    cached = _all_cache.get("v")
    if cached and municipality_code in cached[1]:
        return cached[1][municipality_code]
    ct = complete_through(db)
    if not ct:
        return None
    end_idx = quarter_index(*ct)
    rows = [r for _, r in _query_rows(db, end_idx, municipality_code)]
    if not rows:
        return None
    return summarize(rows, end_idx)


def get_district_type_summary(
    db: Session, municipality_code: str, district_code: str
) -> Optional[TypeMarketSummary]:
    ct = complete_through(db)
    if not ct:
        return None
    end_idx = quarter_index(*ct)
    rows = [r for _, r in _query_rows(db, end_idx, municipality_code, district_code)]
    if not rows:
        return None
    return summarize(rows, end_idx)


_all_cache: dict[str, tuple[float, dict[str, TypeMarketSummary], dict[str, TypeMarketSummary]]] = {}


def get_all_type_summaries(
    db: Session,
) -> tuple[dict[str, TypeMarketSummary], dict[str, TypeMarketSummary]]:
    """全市区町村と全都道府県の相場をまとめて求める（ランキング用）。

    戻り値: (市区町村コード→相場, 都道府県コード→相場)
    """
    cached = _all_cache.get("v")
    if cached and time.time() - cached[0] < 3600:
        return cached[1], cached[2]
    ct = complete_through(db)
    if not ct:
        return {}, {}
    end_idx = quarter_index(*ct)
    by_muni: dict[str, list[_Row]] = defaultdict(list)
    by_pref: dict[str, list[_Row]] = defaultdict(list)
    for code, row in _query_rows(db, end_idx):
        by_muni[code].append(row)
        by_pref[code[:2]].append(row)
    munis = {code: summarize(rows, end_idx) for code, rows in by_muni.items()}
    prefs = {code: summarize(rows, end_idx) for code, rows in by_pref.items()}
    _all_cache["v"] = (time.time(), munis, prefs)
    return munis, prefs


def mansion_median_map(db: Session) -> dict[str, float]:
    """市区町村コード → 中古マンション取引価格の中央値（一覧表示用）。"""
    munis, _ = get_all_type_summaries(db)
    return {code: ts.mansion.median_price for code, ts in munis.items() if ts.mansion}


def fill_median_prices(db: Session, items: list) -> list:
    """一覧の各要素（code を持つ）に median_price を入れる。"""
    medians = mansion_median_map(db)
    for item in items:
        item.median_price = medians.get(item.code)
    return items


# --- 種別ごとの㎡単価の推移（グラフ用） ---------------------------------------------
# 集計表（municipality_trade_stats）は種別ごとの合計しか持たないため中央値は出せない。
# 推移グラフは「種別を混ぜた平均価格」をやめ、種別ごとの㎡単価（加重平均）を使う。
#   中古マンション: 取引価格の合計 ÷ 面積の合計
#   土地: ㎡単価の件数加重平均


def _acc_type_units(parts):
    """parts: (year, quarter, property_type, count, price_sum, unit_wsum, area_wsum) の列。

    戻り値: {(year, quarter): {"mansion": [price, area], "land": [unit_wsum, n]}}
    """
    acc: dict = {}
    for y, q, ptype, count, price_sum, unit_wsum, area_wsum in parts:
        kind = classify(ptype)
        if kind not in ("mansion", "land") or not count:
            continue
        b = acc.setdefault((int(y), int(q)), {"mansion": [0.0, 0.0], "land": [0.0, 0]})
        if kind == "mansion" and price_sum and area_wsum:
            b["mansion"][0] += float(price_sum)
            b["mansion"][1] += float(area_wsum)
        elif kind == "land" and unit_wsum:
            b["land"][0] += float(unit_wsum)
            b["land"][1] += int(count)
    return acc


def _ratio(pair):
    return pair[0] / pair[1] if pair[1] else None


def attach_type_unit_prices(parts, yearly: list, quarterly: Optional[list] = None) -> None:
    acc = _acc_type_units(parts)
    if quarterly:
        for row in quarterly:
            b = acc.get((row.trade_year, row.trade_quarter))
            if b:
                row.mansion_unit_price = _ratio(b["mansion"])
                row.land_unit_price = _ratio(b["land"])
    by_year: dict = {}
    for (y, _q), b in acc.items():
        yb = by_year.setdefault(y, {"mansion": [0.0, 0.0], "land": [0.0, 0]})
        for k in ("mansion", "land"):
            yb[k][0] += b[k][0]
            yb[k][1] += b[k][1]
    for row in yearly:
        b = by_year.get(row.trade_year)
        if b:
            row.mansion_unit_price = _ratio(b["mansion"])
            row.land_unit_price = _ratio(b["land"])


def stat_row_parts(rows):
    """MunicipalityTradeStat の行を attach_type_unit_prices 用に変換する。"""
    for r in rows:
        count = r.transaction_count or 0
        price_sum = r.trade_price_sum or ((r.trade_price_avg or 0) * count)
        yield (
            r.trade_year,
            r.trade_quarter,
            r.property_type,
            count,
            price_sum,
            (r.unit_price_avg or 0) * count,
            (r.area_avg or 0) * count,
        )
