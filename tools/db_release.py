"""本番 DB を GitHub リリースに置ける形にする（pack）／リリースから戻す（restore）。

本番 DB（data/reinfolib.db、約12GB）は git に入れられないため、GitHub リリース
「data-db」に分割して置き、GitHub Actions はそこから DB を取り出してビルド・公開する。

pack:
  - サイトが読まない列を削って複製する
      trade_transactions.raw_json → 「Renovation（改装）」だけ残す（サイトが読むのはこれだけ）
      land_price_points.raw_json  → 削除（どこからも読まれない）
    元の DB は書き換えない（読み取り専用で開く）
  - 索引を作り直し、ANALYZE で検索計画用の統計を付ける
  - gzip で圧縮し、1.9GB ごとに分割（リリース添付は1ファイル2GBまで）
  - manifest.json（各部分の sha256・件数）を書く

restore:
  - manifest.json と部分ファイルを照合し、展開して data/ に置く
  - --delete-parts を付けると読み終えた部分ファイルから消す（CI の空き容量対策）

使い方:
    python3 tools/db_release.py pack    [--out data/release]
    python3 tools/db_release.py restore [--src data/release] [--dest data] [--delete-parts]
    python3 tools/db_release.py signature   # 取り込みで中身が変わったかを見るための件数の要約
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PART_SIZE = 1_900_000_000
CHUNK = 8 * 1024 * 1024
COMPRESS_LEVEL = 6

# サイトが読むのは raw_json の Renovation だけ（purchase_insights.renovation_from_raw と
# _renovation_stats）。空文字は「改装情報なし」と同じ扱いなので落とす。
SLIM_COLUMNS = {
    "trade_transactions": {
        "raw_json": (
            "CASE WHEN json_valid(raw_json) "
            "AND COALESCE(json_extract(raw_json, '$.Renovation'), '') <> '' "
            "THEN json_object('Renovation', json_extract(raw_json, '$.Renovation')) END"
        ),
    },
    "land_price_points": {"raw_json": "NULL"},
}


# ---------------------------------------------------------------- 共通


def _db_path() -> Path:
    """.env の DATABASE_URL（backend/ からの相対）を解決する。"""
    env: dict[str, str] = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    url = os.environ.get("DATABASE_URL") or env.get("DATABASE_URL") or "sqlite:///../data/reinfolib.db"
    if not url.startswith("sqlite:///"):
        sys.exit(f"DATABASE_URL が SQLite ではありません: {url}")
    p = Path(url[len("sqlite:///"):])
    return p if p.is_absolute() else (ROOT / "backend" / p).resolve()


def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.1f}{unit}"
        n /= 1024
    return f"{n}"


def _counts(db: Path) -> dict[str, int]:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        return {n: con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}
    finally:
        con.close()


# ---------------------------------------------------------------- pack


def slim_copy(src: Path, dst: Path) -> None:
    """src を読み取り専用で開き、不要な列を削った複製を dst に作る。"""
    if dst.exists():
        dst.unlink()
    con = sqlite3.connect(f"file:{dst}", uri=True)
    con.execute("PRAGMA journal_mode = OFF")
    con.execute("PRAGMA synchronous = OFF")
    con.execute("PRAGMA cache_size = -512000")
    con.execute("ATTACH DATABASE ? AS src", (f"file:{src}?mode=ro",))
    objects = con.execute(
        "SELECT type, name, sql FROM src.sqlite_master "
        "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
    ).fetchall()
    tables = [(n, s) for t, n, s in objects if t == "table"]
    for name, sql in tables:
        t0 = time.time()
        con.execute(sql)
        cols = [r[1] for r in con.execute(f'PRAGMA src.table_info("{name}")')]
        slim = SLIM_COLUMNS.get(name, {})
        select = ", ".join(slim.get(c, f'"{c}"') for c in cols)
        col_list = ", ".join(f'"{c}"' for c in cols)
        con.execute(f'INSERT INTO main."{name}" ({col_list}) SELECT {select} FROM src."{name}"')
        con.commit()
        print(f"  {name}: {time.time() - t0:.0f}秒", flush=True)
    # 索引・ビュー・トリガーは行を入れた後に作る（そのほうが速い）
    for t, name, sql in objects:
        if t != "table":
            con.execute(sql)
    con.commit()
    con.execute("DETACH DATABASE src")
    con.execute("ANALYZE")
    con.commit()
    con.close()


class _SplitWriter:
    """書き込みを PART_SIZE ごとの部分ファイルに分け、それぞれの sha256 を記録する。"""

    def __init__(self, out_dir: Path, base: str, part_size: int | None = None):
        self.out_dir, self.base, self.part_size = out_dir, base, part_size or PART_SIZE
        self.parts: list[dict] = []
        self._f = None
        self._h = None
        self._n = 0

    def _open(self) -> None:
        name = f"{self.base}.{len(self.parts):03d}"
        self._f = open(self.out_dir / name, "wb")
        self._h = hashlib.sha256()
        self._n = 0
        self.parts.append({"name": name})

    def _close(self) -> None:
        if self._f:
            self._f.close()
            self.parts[-1].update(size=self._n, sha256=self._h.hexdigest())
            self._f = None

    def write(self, data) -> int:
        view = memoryview(data)
        while view:
            if self._f is None or self._n >= self.part_size:
                self._close()
                self._open()
            take = min(len(view), self.part_size - self._n)
            self._f.write(view[:take])
            self._h.update(view[:take])
            self._n += take
            view = view[take:]
        return len(data)

    def flush(self) -> None:
        if self._f:
            self._f.flush()

    def close(self) -> None:
        self._close()


def _compress(src: Path, out_dir: Path, base: str) -> dict:
    raw_hash = hashlib.sha256()
    writer = _SplitWriter(out_dir, base)
    with open(src, "rb") as f, gzip.GzipFile(filename=src.name, mode="wb", fileobj=writer,
                                             compresslevel=COMPRESS_LEVEL, mtime=0) as gz:
        while chunk := f.read(CHUNK):
            raw_hash.update(chunk)
            gz.write(chunk)
    writer.close()
    return {"size": src.stat().st_size, "sha256": raw_hash.hexdigest(), "parts": writer.parts}


def pack(out_dir: Path, sources: dict[str, Path]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.iterdir():
        if old.is_file():
            old.unlink()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
    manifest: dict = {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "files": {}}
    for name, src in sources.items():
        if not src.exists():
            sys.exit(f"DB がありません: {src}")
        print(f"{name}: {src}（{_human(src.stat().st_size)}）", flush=True)
        work = out_dir / f"{name}.work"
        print("  不要な列を削って複製しています", flush=True)
        slim_copy(src, work)
        print(f"  複製: {_human(work.stat().st_size)}、圧縮しています", flush=True)
        entry = _compress(work, out_dir, f"{name.removesuffix('.db')}-{stamp}.db.gz")
        entry["counts"] = _counts(work)
        work.unlink()
        manifest["files"][name] = entry
        total = sum(p["size"] for p in entry["parts"])
        print(f"  圧縮後: {_human(total)}（{len(entry['parts'])} 分割）", flush=True)
    path = out_dir / "manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------- restore


class _PartsReader:
    """部分ファイルを順に読み、sha256 を確かめる。delete=True なら読み終えた部分を消す。"""

    def __init__(self, src_dir: Path, parts: list[dict], delete: bool):
        self.src_dir, self.parts, self.delete = src_dir, list(parts), delete
        self._f = None
        self._h = None
        self._cur: dict | None = None

    def _next(self) -> bool:
        if self._f:
            self._f.close()
            if self._h.hexdigest() != self._cur["sha256"]:
                raise ValueError(f"{self._cur['name']} の sha256 が一致しません（ダウンロードが壊れています）")
            if self.delete:
                (self.src_dir / self._cur["name"]).unlink()
            self._f = None
        if not self.parts:
            return False
        self._cur = self.parts.pop(0)
        path = self.src_dir / self._cur["name"]
        if not path.exists():
            raise FileNotFoundError(f"{path} がありません")
        if path.stat().st_size != self._cur["size"]:
            raise ValueError(f"{path.name} の大きさが一致しません")
        self._f = open(path, "rb")
        self._h = hashlib.sha256()
        return True

    def readable(self) -> bool:
        return True

    def read(self, n: int = -1) -> bytes:
        while True:
            if self._f is None and not self._next():
                return b""
            data = self._f.read(n if n and n > 0 else CHUNK)
            if data:
                self._h.update(data)
                return data
            if not self._next():
                return b""

    def close(self) -> None:
        while self._f is not None or self.parts:
            if self._f is None:
                if not self._next():
                    break
                continue
            while self.read(CHUNK):
                pass


def restore(src_dir: Path, dest: dict[str, Path], delete_parts: bool) -> None:
    manifest = json.loads((src_dir / "manifest.json").read_text(encoding="utf-8"))
    print(f"manifest: {manifest['created_at']} 作成")
    for name, entry in manifest["files"].items():
        target = dest.get(name)
        if target is None:
            print(f"{name}: 置き場所が決まっていないため飛ばします")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".restoring")
        reader = _PartsReader(src_dir, entry["parts"], delete_parts)
        raw_hash = hashlib.sha256()
        with gzip.GzipFile(fileobj=reader, mode="rb") as gz, open(tmp, "wb") as out:
            while chunk := gz.read(CHUNK):
                raw_hash.update(chunk)
                out.write(chunk)
        reader.close()
        if raw_hash.hexdigest() != entry["sha256"]:
            tmp.unlink()
            sys.exit(f"{name}: 展開後の sha256 が一致しません")
        for suffix in ("-wal", "-shm"):
            Path(str(target) + suffix).unlink(missing_ok=True)
        tmp.replace(target)
        counts = entry.get("counts", {})
        print(f"{name}: {target}（{_human(target.stat().st_size)}、取引 {counts.get('trade_transactions', '-'):,}件）"
              if "trade_transactions" in counts else f"{name}: {target}（{_human(target.stat().st_size)}）")


# ---------------------------------------------------------------- signature


def signature(db: Path) -> str:
    """データ取り込みの前後比較用。取引・地価・駅の件数と最大 ID をまとめた文字列。"""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        parts = []
        for table in ("trade_transactions", "land_price_points", "station_passengers"):
            n, top = con.execute(f'SELECT COUNT(*), COALESCE(MAX(rowid), 0) FROM "{table}"').fetchone()
            parts.append(f"{table}={n}/{top}")
        return " ".join(parts)
    finally:
        con.close()


# ---------------------------------------------------------------- main


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack", help="DB を圧縮・分割して manifest.json を作る")
    p.add_argument("--out", type=Path, default=ROOT / "data" / "release")
    p.add_argument("--db", type=Path, help="reinfolib.db の場所（省略時は .env の DATABASE_URL）")
    r = sub.add_parser("restore", help="manifest.json と部分ファイルから DB を戻す")
    r.add_argument("--src", type=Path, default=ROOT / "data" / "release")
    r.add_argument("--dest", type=Path, default=ROOT / "data")
    r.add_argument("--delete-parts", action="store_true", help="読み終えた部分ファイルを消す")
    g = sub.add_parser("signature", help="取引・地価・駅の件数の要約を表示する")
    g.add_argument("--db", type=Path, help="省略時は .env の DATABASE_URL")
    args = parser.parse_args()

    if args.cmd == "signature":
        print(signature(args.db.resolve() if args.db else _db_path()))
        return

    if args.cmd == "pack":
        sources = {"reinfolib.db": args.db.resolve() if args.db else _db_path()}
        t0 = time.time()
        path = pack(args.out.resolve(), sources)
        print(f"完了（{(time.time() - t0) / 60:.1f}分）: {path}")
    else:
        dest = {"reinfolib.db": args.dest / "reinfolib.db"}
        restore(args.src, dest, args.delete_parts)


if __name__ == "__main__":
    main()
