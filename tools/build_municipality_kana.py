"""市区町村の読み仮名表を作る（検索窓の「ひらがな」「ローマ字」検索用）。

漢字の機械変換（pykakasi）は「上京区→じょうきょうく」「檜原村→ひばらむら」のように
地名を誤読するため、日本郵便の郵便番号データにある公式の読みを使う。
郵便番号データは PyPI の posuto（MIT ライセンス）に同梱の SQLite を読む。

    pip download --no-deps posuto -d /tmp/posuto && unzip -o /tmp/posuto/*.whl -d /tmp/posuto
    python tools/build_municipality_kana.py /tmp/posuto/posuto/postaldata.db

出力: backend/app/web/municipality_kana.json
  {"by_code": {市区町村コード5桁: ひらがな}, "by_pref_name": {"都道府県コード2桁+市名": ひらがな}}
  by_pref_name は郵便番号データに行が無い政令市そのもの（例: "27大阪市"）の読み。
郵便番号データの市区町村名は「西多摩郡檜原村」「京都市上京区」のように郡・政令市を
含むので、その部分の読みを取り除いて市区町村名だけの読みにする。
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "backend" / "app" / "web" / "municipality_kana.json"


def kata_to_hira(s: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def common_prefix(items: list[str]) -> str:
    p = os.path.commonprefix(items)
    return p


def main(db_path: str) -> None:
    con = sqlite3.connect(db_path)
    cities: dict[str, tuple[str, str]] = {}
    for (data,) in con.execute("select data from postal_data"):
        d = json.loads(data)
        code = (d.get("jisx0402") or "").strip()
        if len(code) == 5 and code not in cities:
            cities[code] = (d["city"], d["city_kana"])

    # 政令市の区: 同じ市の区の読みに共通する先頭（例: キョウトシ）を市の読みとみなす
    wards: dict[str, list[str]] = defaultdict(list)
    for code, (city, kana) in cities.items():
        if "市" in city and city.endswith("区") and city.index("市") < len(city) - 1:
            wards[city[: city.index("市") + 1]].append(kana)
    city_prefix = {}
    for parent, kanas in wards.items():
        p = common_prefix(kanas)
        cut = p.rfind("シ")
        if len(kanas) >= 2 and cut >= 0:
            city_prefix[parent] = p[: cut + 1]

    out: dict[str, str] = {}
    skipped = []
    for code, (city, kana) in sorted(cities.items()):
        name_kana = kana
        if city.endswith(("町", "村")) and "郡" in city[:-1]:
            # 郡の読みは必ず「グン」で終わる
            i = kana.find("グン")
            if i < 0:
                skipped.append(city)
                continue
            name_kana = kana[i + 2 :]
        elif city.endswith("区") and "市" in city and city.index("市") < len(city) - 1:
            parent = city[: city.index("市") + 1]
            prefix = city_prefix.get(parent)
            if not prefix or not kana.startswith(prefix):
                skipped.append(city)
                continue
            name_kana = kana[len(prefix) :]
        out[code] = kata_to_hira(name_kana)

    parents = {}
    for parent, prefix in city_prefix.items():
        codes = [c for c, (city, _k) in cities.items() if city.startswith(parent)]
        parents[codes[0][:2] + parent] = kata_to_hira(prefix)
    OUT.write_text(
        json.dumps({"by_code": out, "by_pref_name": parents}, ensure_ascii=False, indent=0, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"{len(out)} 件 + 政令市 {len(parents)} 件を書き出し: {OUT}")
    if skipped:
        print("読みを切り出せず除外:", skipped)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1])
