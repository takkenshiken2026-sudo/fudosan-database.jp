from __future__ import annotations

from typing import Optional


def format_man_yen(value: Optional[float | int]) -> str:
    if value is None:
        return "—"
    man = float(value) / 10_000
    if man >= 10_000:
        return f"{man / 10_000:.1f}億円"
    if man >= 1:
        return f"{man:,.0f}万円"
    return f"{value:,.0f}円"


def format_yen_per_sqm(value: Optional[float | int]) -> str:
    if value is None:
        return "—"
    return f"{int(value):,}円/㎡"


def format_man_per_sqm(value: Optional[float | int]) -> str:
    """㎡単価を「67.0万円/㎡」形式で（一般の利用者が読みやすい単位）。"""
    if value is None:
        return "—"
    return f"{float(value) / 10_000:,.1f}万円/㎡"


def format_man_per_tsubo(value: Optional[float | int]) -> str:
    if value is None:
        return "—"
    return f"{float(value) / 10_000:,.0f}万円/坪"


def format_count(value: Optional[int]) -> str:
    if value is None:
        return "0"
    return f"{value:,}"


def format_passengers_daily(value: Optional[int]) -> str:
    if value is None:
        return "—"
    if value >= 10_000:
        return f"{value / 10_000:.1f}万人/日"
    return f"{value:,}人/日"


def format_percent(value: Optional[float]) -> str:
    if value is None:
        return "—"
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.1f}%"


def quarter_label(year: int, quarter: int) -> str:
    return f"{year}年 第{quarter}四半期"


def format_news_datetime(value: Optional[str]) -> str:
    if not value:
        return ""
    try:
        from datetime import datetime

        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%Y/%m/%d %H:%M")
    except (TypeError, ValueError):
        return str(value)[:16]


# 全角の英数字・記号（！〜～）と全角スペースを半角にする。間取りの「２ＬＤＫ」を「2LDK」と表示するため。
# NFKC 正規化は「㎡」まで「m2」に変えてしまうので、この範囲だけを置き換える。
_HALFWIDTH = {cp: cp - 0xFEE0 for cp in range(0xFF01, 0xFF5F)}
_HALFWIDTH[0x3000] = 0x20


def to_halfwidth(value: Optional[str]) -> str:
    if not value:
        return value or ""
    return str(value).translate(_HALFWIDTH)
