#!/usr/bin/env python3
"""画面確認用の小さな合成データ DB を作る。

本番 DB（約12GB）が無い環境でも、FastAPI のページ描画・静的ビルド・画面確認が
できるようにするための道具。数値は乱数で作った架空のもので、実データではない。

使い方:
    cd backend && source .venv/bin/activate
    DATABASE_URL=sqlite:////tmp/sample.db python ../tools/make_sample_db.py
    DATABASE_URL=sqlite:////tmp/sample.db bash scripts/run_ui.sh

本番データに似せた点:
- 中古マンション・土地・戸建・林地が混ざる（種別の混在による平均の歪みを再現）
- 最新四半期（2025年第4四半期）は件数が少ない（集計途中を再現）
- 一関市に大型取引の外れ値を 1 件入れる（総額平均の急騰を再現）
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.db import (  # noqa: E402
    Base,
    District,
    LandPricePoint,
    Municipality,
    SessionLocal,
    StationPassenger,
    TradeTransaction,
    engine,
    init_db,
)
from app.reinfolib.stats import rebuild_page_meta, rebuild_trade_stats  # noqa: E402
from app.reinfolib.sync import seed_prefectures  # noqa: E402

# (市区町村コード, 都道府県コード, 名称, slug, 中古マンション㎡単価(2025年・円), 年間件数の目安)
MUNICIPALITIES = [
    ("13112", "13", "世田谷区", "setagaya-ku", 1_050_000, 120),
    ("13113", "13", "渋谷区", "shibuya-ku", 1_900_000, 60),
    ("13103", "13", "港区", "minato-ku", 2_100_000, 70),
    ("13101", "13", "千代田区", "chiyoda-ku", 2_300_000, 30),
    ("13104", "13", "新宿区", "shinjuku-ku", 1_500_000, 70),
    ("13111", "13", "大田区", "oota-ku", 850_000, 100),
    ("13106", "13", "台東区", "taitou-ku", 1_100_000, 50),
    ("14104", "14", "中区", "naka-ku", 700_000, 50),
    ("14103", "14", "西区", "nishi-ku", 750_000, 40),
    ("27127", "27", "北区", "kita-ku", 900_000, 60),
    ("23106", "23", "中区", "naka-ku", 650_000, 40),
    ("40133", "40", "中央区", "chuuou-ku", 600_000, 50),
    ("40130", "40", "福岡市", "fukuoka-shi", 450_000, 80),
    ("03209", "03", "一関市", "ichinoseki-shi", 120_000, 25),
    ("22138", "22", "中央区", "chuuou-ku", 220_000, 40),
]

DISTRICTS = {
    "13112": ["三軒茶屋", "太子堂", "池尻", "経堂", "成城", "用賀", "北沢", "奥沢"],
    "13113": ["恵比寿", "代々木", "神宮前", "広尾"],
    "13103": ["六本木", "芝浦", "白金", "南青山"],
    "27127": ["梅田", "天満", "中崎"],
}

PLANS = ["１Ｋ", "１ＬＤＫ", "２ＬＤＫ", "３ＬＤＫ", "４ＬＤＫ"]
ZONES = ["第１種低層住居専用地域", "第１種住居地域", "近隣商業地域", "商業地域"]

# 地価指数（2005年=1.0）。リーマン後に下落し、2013年以降回復する形。
INDEX = {
    2005: 0.78, 2006: 0.84, 2007: 0.95, 2008: 0.98, 2009: 0.86, 2010: 0.80,
    2011: 0.78, 2012: 0.77, 2013: 0.79, 2014: 0.82, 2015: 0.85, 2016: 0.88,
    2017: 0.91, 2018: 0.95, 2019: 0.99, 2020: 1.00, 2021: 1.01, 2022: 1.05,
    2023: 1.10, 2024: 1.17, 2025: 1.25,
}


def _hash(*parts: object) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()


def main() -> None:
    rnd = random.Random(20261203)
    Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    seed_prefectures(db)

    for code, pref, name, slug, unit, per_year in MUNICIPALITIES:
        db.add(Municipality(code=code, prefecture_code=pref, name_ja=name, slug=slug))
        districts = DISTRICTS.get(code) or ["本町", "栄町", "緑町"]
        for i, dname in enumerate(districts):
            db.add(District(code=f"{code}{i:04d}", municipality_code=code, name=dname))
    db.commit()

    seq = 0
    for code, pref, name, slug, unit, per_year in MUNICIPALITIES:
        districts = DISTRICTS.get(code) or ["本町", "栄町", "緑町"]
        lat0, lon0 = 35.6 + rnd.uniform(-1, 1), 139.6 + rnd.uniform(-3, 1)
        for year in range(2005, 2026):
            idx = INDEX[year] / INDEX[2025]
            for quarter in range(1, 5):
                n = max(1, int(per_year / 4 * rnd.uniform(0.7, 1.3)))
                if year == 2025 and quarter == 4:
                    n = max(1, n // 7)  # 集計途中
                for _ in range(n):
                    seq += 1
                    r = rnd.random()
                    d_i = rnd.randrange(len(districts))
                    if r < 0.47:
                        ptype = "中古マンション等"
                        area = rnd.choice([20, 25, 30, 40, 55, 65, 70, 75, 85, 100])
                        built = rnd.randint(max(1975, year - 45), year)
                        age_factor = max(0.45, 1 - (year - built) * 0.012)
                        price = unit * idx * area * age_factor * rnd.uniform(0.8, 1.2)
                        unit_price = None
                        plan = PLANS[min(4, area // 25)]
                    elif r < 0.77:
                        ptype = "宅地(土地)"
                        area = rnd.choice([80, 100, 120, 150, 200, 300])
                        unit_price = int(unit * 0.75 * idx * rnd.uniform(0.7, 1.3))
                        price = unit_price * area
                        built = None
                        plan = None
                    elif r < 0.98:
                        ptype = "宅地(土地と建物)"
                        area = rnd.choice([90, 110, 130, 165])
                        built = rnd.randint(max(1970, year - 50), year)
                        price = unit * 0.75 * idx * area * rnd.uniform(0.9, 1.3) + 15_000_000 * max(0.1, 1 - (year - built) / 25)
                        unit_price = None
                        plan = None
                    else:
                        ptype = "林地"
                        area = rnd.choice([1000, 3000, 8000])
                        unit_price = rnd.randint(300, 3000)
                        price = unit_price * area
                        built = None
                        plan = None
                    classification = "01" if rnd.random() < 0.7 else "02"
                    db.add(
                        TradeTransaction(
                            record_hash=_hash(code, year, quarter, seq),
                            price_category="不動産取引価格情報" if classification == "01" else "成約価格情報",
                            price_classification=classification,
                            trade_year=year,
                            trade_quarter=quarter,
                            property_type=ptype,
                            region="住宅地",
                            municipality_code=code,
                            prefecture_name=None,
                            municipality_name=name,
                            district_code=f"{code}{d_i:04d}",
                            district_name=districts[d_i],
                            trade_price=int(round(price, -5)),
                            price_per_unit=None,
                            unit_price=unit_price,
                            area=float(area),
                            floor_plan=plan,
                            building_year=f"{built}年" if built else None,
                            structure="ＲＣ" if ptype == "中古マンション等" else None,
                            city_planning=rnd.choice(ZONES),
                            period_label=f"{year}年第{quarter}四半期",
                        )
                    )
        # 地価公示（市区町村あたり 8 地点）
        for p in range(8):
            base = unit * 0.7 * rnd.uniform(0.6, 1.4)
            prev = None
            for year in range(2005, 2026):
                price = int(base * INDEX[year] / INDEX[2025])
                yoy = round((price - prev) / prev * 100, 1) if prev else None
                db.add(
                    LandPricePoint(
                        point_id=int(code) * 100 + p,
                        survey_year=year,
                        land_price_type=0,
                        prefecture_code=pref,
                        municipality_code=code,
                        use_category_name="住宅地",
                        standard_lot_number=f"{name}-{p + 1}",
                        location=f"{name}{districts[p % len(districts)]}{p + 1}丁目",
                        place_name=districts[p % len(districts)],
                        unit_price=price,
                        last_years_price=prev,
                        year_on_year_change_rate=yoy,
                        area_sqm=150.0,
                        latitude=lat0 + rnd.uniform(-0.03, 0.03),
                        longitude=lon0 + rnd.uniform(-0.03, 0.03),
                        nearest_station=f"{districts[0]}駅",
                    )
                )
                prev = price
        db.commit()

    # 一関市：大型取引の外れ値（総額平均が数倍に跳ねる現象の再現）
    db.add(
        TradeTransaction(
            record_hash=_hash("outlier"),
            price_category="不動産取引価格情報",
            price_classification="01",
            trade_year=2025,
            trade_quarter=2,
            property_type="宅地(土地と建物)",
            municipality_code="03209",
            municipality_name="一関市",
            district_code="032090000",
            district_name="本町",
            trade_price=5_000_000_000,
            area=50000.0,
            period_label="2025年第2四半期",
        )
    )
    for i, (sname, pref, lat, lon) in enumerate(
        [("三軒茶屋", "13", 35.643, 139.670), ("渋谷", "13", 35.658, 139.701), ("梅田", "27", 34.702, 135.495)]
    ):
        db.add(
            StationPassenger(
                station_code=str(1000 + i),
                group_code=str(1000 + i),
                station_name=sname,
                operator_name="東急電鉄",
                line_name="田園都市線",
                prefecture_code=pref,
                latitude=lat,
                longitude=lon,
                passengers_json=json.dumps({str(y): 100000 + y for y in range(2015, 2024)}),
                latest_year=2023,
                latest_passengers=150000,
            )
        )
    db.commit()
    print(rebuild_trade_stats(db))
    print(rebuild_page_meta(db))
    db.close()


if __name__ == "__main__":
    main()
