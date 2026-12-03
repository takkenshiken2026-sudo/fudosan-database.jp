"""検索意図に地の文で答えるための本文・FAQ 生成ヘルパー。

市区町村・都道府県ページの冒頭要約テキストと FAQ（可視セクション兼
FAQPage 構造化データ）を、DB 由来の数値から動的に組み立てる。
「相場」「土地価格」「地価」といったクエリ語を自然に含めることで、
タイトル・本文・構造化データの語一致を高めることを狙う。
"""

from __future__ import annotations

from typing import Any, Optional

from app.web.formatters import (
    format_man_yen,
    format_percent,
    format_yen_per_sqm,
)


def _trend_word(yoy: Optional[float]) -> str:
    """前年比(%)からざっくりした傾向語を返す。"""
    if yoy is None:
        return ""
    if yoy >= 1.5:
        return "上昇傾向"
    if yoy <= -1.5:
        return "下落傾向"
    return "横ばい"


def _market_sentence(area: str, ts: Any) -> str:
    """種別ごとの中央値で「いくらか」を答える 1 文（種別混在の平均は使わない）。"""
    if not ts:
        return ""
    bits: list[str] = []
    if ts.mansion:
        bits.append(f"中古マンションが約{format_man_yen(ts.mansion.median_price)}")
    if ts.land and ts.land.median_tsubo_price:
        bits.append(f"土地が坪約{format_man_yen(ts.land.median_tsubo_price)}")
    if ts.house:
        bits.append(f"戸建が約{format_man_yen(ts.house.median_price)}")
    if not bits:
        return ""
    return f"{area}の取引価格の中央値は、{'、'.join(bits)}です（{ts.period_label}）。"


def _trend_sentence(area: str, ts: Any) -> str:
    from app.reinfolib.market_summary import representative

    rep = representative(ts)
    if not rep:
        return ""
    trend = _trend_word(rep.yoy_pct)
    if not trend:
        return ""
    return (
        f"{area}の{rep.label}の{rep.yoy_basis}は、直近1年で前年比"
        f"{format_percent(rep.yoy_pct)}と{trend}です。"
    )


def build_municipality_intro(detail: Any) -> str:
    """市区町村ページ冒頭に置く 2〜3 文の要約テキスト。

    検索意図（相場・土地価格・推移）に対して、ページを開いてすぐ
    地の文で答えることで、検索結果スニペットと本文の語一致を高める。
    """
    area = f"{detail.prefecture_name}{detail.name_ja}"
    year = detail.latest_year
    parts: list[str] = []

    market = _market_sentence(area, getattr(detail, "type_summary", None))
    parts.append(market or f"{area}の不動産取引価格・相場データをまとめています。")

    total = detail.total_transactions
    if total:
        parts.append(
            f"国土交通省の実際の取引データ累計{total:,}件をもとに、"
            "中古マンション・土地・戸建の相場と価格推移を掲載しています。"
        )

    land = detail.land_prices
    if land and land.avg_unit_price:
        sentence = f"{area}の地価公示（土地価格）の平均は{format_yen_per_sqm(land.avg_unit_price)}"
        if land.yoy_change_avg is not None:
            sentence += f"（前年比{format_percent(land.yoy_change_avg)}）"
        sentence += "です。"
        parts.append(sentence)

    return "".join(parts)


def build_municipality_faq(detail: Any) -> list[tuple[str, str]]:
    """市区町村ページの FAQ（質問・回答）を数値から生成。

    可視 FAQ セクションと FAQPage 構造化データの両方で使う。
    データが無い項目はスキップし、事実に基づく回答のみを返す。
    """
    area = f"{detail.prefecture_name}{detail.name_ja}"
    year = detail.latest_year
    year_text = f"{year}年時点で" if year else ""
    faq: list[tuple[str, str]] = []

    ts = getattr(detail, "type_summary", None)
    market = _market_sentence(area, ts)
    if market:
        answer = market + (
            "国土交通省の取引価格情報に基づく参考値で、広さ・築年数・立地により価格は異なります。"
        )
        faq.append((f"{area}の不動産相場（取引価格）はいくらですか？", answer))

    land = detail.land_prices
    if land and land.avg_unit_price:
        answer = f"{area}の地価公示の平均は{format_yen_per_sqm(land.avg_unit_price)}"
        if land.yoy_change_avg is not None:
            answer += f"、前年比{format_percent(land.yoy_change_avg)}"
        land_year = land.latest_year or year
        year_part = f"{land_year}年・" if land_year else ""
        answer += f"です（{year_part}{land.point_count:,}地点の平均）。"
        faq.append((f"{area}の土地価格・地価はどのくらいですか？", answer))

    trend_text = _trend_sentence(area, ts)
    if trend_text:
        faq.append(
            (
                f"{area}の不動産価格は上がっていますか？下がっていますか？",
                trend_text + "ページ内の価格推移グラフで年ごとの変化を確認できます。",
            )
        )

    return faq


def build_prefecture_intro(
    prefecture_name: str,
    municipality_count: int,
    chart_data: Optional[dict[str, Any]] = None,
    *,
    type_summary: Any = None,
) -> str:
    """都道府県ページ冒頭の要約テキスト。"""
    parts = [
        f"{prefecture_name}の{municipality_count:,}市区町村の不動産取引価格・相場を"
        "一覧で比較できます。"
    ]
    market = _market_sentence(f"{prefecture_name}全体", type_summary)
    if market:
        parts.append(market)
    parts.append(
        "国土交通省 不動産情報ライブラリのデータに基づき、市区町村別の"
        "取引価格・地価公示・価格推移を掲載しています。"
    )
    return "".join(parts)


def build_prefecture_faq(
    prefecture_name: str,
    municipality_count: int,
    chart_data: Optional[dict[str, Any]] = None,
    *,
    type_summary: Any = None,
) -> list[tuple[str, str]]:
    """都道府県ページの FAQ を生成。"""
    faq: list[tuple[str, str]] = []
    market = _market_sentence(f"{prefecture_name}全体", type_summary)
    if market:
        faq.append(
            (
                f"{prefecture_name}の不動産相場はいくらですか？",
                market
                + f"市区町村ごとの相場は{prefecture_name}内{municipality_count:,}"
                "市区町村の一覧・ランキングで比較できます。",
            )
        )

    tops = (chart_data or {}).get("top_municipalities") or []
    top_names = [m.get("name_ja") for m in tops[:3] if m.get("name_ja")]
    if top_names:
        faq.append(
            (
                f"{prefecture_name}で取引が多いエリアはどこですか？",
                f"{prefecture_name}で不動産取引件数が多いのは"
                f"{'、'.join(top_names)}などです。各エリアの相場・価格推移は"
                "市区町村ページで確認できます。",
            )
        )

    return faq
