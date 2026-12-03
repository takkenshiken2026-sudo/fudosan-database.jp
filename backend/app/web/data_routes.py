"""/data/... — 静的サイトと同じデータを開発サーバーでも返す（中身は static_data.py）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.web import static_data

router = APIRouter(prefix="/data")


@router.get("/search/municipalities.json")
def search_municipalities(db: Session = Depends(get_db)) -> dict:
    index = static_data.municipality_index(db)
    index["districts_keys"] = sorted(static_data.district_shards(db))
    index["stations_keys"] = sorted(static_data.station_shards(db))
    return index


@router.get("/search/districts/{key}.json")
def search_districts(key: str, db: Session = Depends(get_db)) -> list:
    items = static_data.district_shards(db).get(key)
    if items is None:
        raise HTTPException(status_code=404)
    return items


@router.get("/search/stations/{key}.json")
def search_stations(key: str, db: Session = Depends(get_db)) -> list:
    items = static_data.station_shards(db).get(key)
    if items is None:
        raise HTTPException(status_code=404)
    return items


@router.get("/land/{pref_slug}/{muni_slug}.json")
def land(pref_slug: str, muni_slug: str, db: Session = Depends(get_db)) -> list:
    found = static_data.resolve(db, pref_slug, muni_slug)
    if not found:
        raise HTTPException(status_code=404)
    return static_data.land_points(db, found[1].code)


@router.get("/compare/{pref_slug}/{muni_slug}.json")
def compare(pref_slug: str, muni_slug: str, db: Session = Depends(get_db)) -> dict:
    found = static_data.resolve(db, pref_slug, muni_slug)
    if not found:
        raise HTTPException(status_code=404)
    return static_data.compare_side(db, *found)
