"""政令指定都市の区名に市名を付ける。

不動産情報ライブラリの市区町村マスタは、政令指定都市の区を「中区」「南区」のように
市名なしで返す。そのままでは「神奈川県中区」のような実在しない表記になり、
同じ県に「南区」が 2 つ（横浜市・相模原市）並ぶなど区別もつかない。
検索語（「横浜市中区 相場」）とも一致しないため、表示名を「横浜市中区」に揃える。

注意: URL（slug）は変えない。slug を名前から作り直す処理では ward_base_name() で
市名を外した名前を使うこと（scripts/update_municipality_slugs.py 参照）。
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

# 政令指定都市コード（5桁）→ 市名
DESIGNATED_CITIES: dict[int, str] = {
    1100: "札幌市",
    4100: "仙台市",
    11100: "さいたま市",
    12100: "千葉市",
    14100: "横浜市",
    14130: "川崎市",
    14150: "相模原市",
    15100: "新潟市",
    22100: "静岡市",
    22130: "浜松市",
    23100: "名古屋市",
    26100: "京都市",
    27100: "大阪市",
    27140: "堺市",
    28100: "神戸市",
    33100: "岡山市",
    34100: "広島市",
    40100: "北九州市",
    40130: "福岡市",
    43100: "熊本市",
}


def designated_city_of(code: str) -> Optional[str]:
    """区のコードなら属する政令指定都市名を返す（市そのもの・特別区・一般市町村は None）。"""
    try:
        n = int(str(code)[:5])
    except ValueError:
        return None
    best: Optional[int] = None
    for base in DESIGNATED_CITIES:
        if base < n <= base + 29 and base // 1000 == n // 1000:
            if best is None or base > best:
                best = base
    return DESIGNATED_CITIES[best] if best is not None else None


def full_municipality_name(code: str, name: str) -> str:
    city = designated_city_of(code)
    if city and name and not name.startswith(city):
        return f"{city}{name}"
    return name


def ward_base_name(code: str, name: str) -> str:
    """full_municipality_name の逆。slug 生成など、市名なしの区名が必要な処理用。"""
    city = designated_city_of(code)
    if city and name.startswith(city) and len(name) > len(city):
        return name[len(city):]
    return name


def apply_designated_city_names(db: Session) -> int:
    """DB の市区町村名を「横浜市中区」形式に揃える（何度実行しても同じ結果）。"""
    from app.db import Municipality

    updated = 0
    for muni in db.scalars(select(Municipality)).all():
        full = full_municipality_name(muni.code, muni.name_ja)
        if full != muni.name_ja:
            muni.name_ja = full
            updated += 1
    if updated:
        db.commit()
    return updated
