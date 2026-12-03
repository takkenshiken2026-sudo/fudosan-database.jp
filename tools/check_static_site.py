#!/usr/bin/env python3
"""静的サイト（public_site/ や gh-pages の中身）を公開前に検査する。

GitHub Pages にはサーバー処理（/api/... や POST の受け口）が無い。動的サイトの前提で
書かれたリンクや処理は、静的配信では黙って壊れる。このスクリプトはそれを機械的に見つける。

検査内容:
1. サイト内リンク（href / src / action）の参照先ファイルが存在するか
2. HTML・JS の中に /api/ への fetch など、サーバー前提の処理が残っていないか

使い方:
    python tools/check_static_site.py public_site
    python tools/check_static_site.py public_site --max-broken 0   # 1件でもあれば失敗扱い

終了コード: 問題が上限を超えたら 1。
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

LINK_RE = re.compile(r'''(?:href|src|action)\s*=\s*["']([^"'#]+)''', re.I)
API_RE = re.compile(r'''fetch\(\s*[`'"][^`'"]*?/api/[^`'"]*''')
POST_FORM_RE = re.compile(r'<form[^>]*method\s*=\s*["\']post["\'][^>]*>', re.I)
SITE_HOSTS = {"fudosan-database.jp", "www.fudosan-database.jp"}


@lru_cache(maxsize=None)
def _target_exists(root: Path, url_path: str) -> bool:
    # 8 万ページ規模でも同じ参照先を何度も調べないよう結果を覚えておく
    rel = unquote(url_path).lstrip("/")
    if rel == "":
        return (root / "index.html").exists()
    p = root / rel
    if p.is_file():
        return True
    if (p / "index.html").is_file():
        return True
    return (root / f"{rel.rstrip('/')}.html").is_file()


def check(root: Path) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    broken: dict[str, list[str]] = defaultdict(list)
    api_uses: dict[str, list[str]] = defaultdict(list)
    files = list(root.rglob("*.html")) + list(root.rglob("*.js"))
    for f in files:
        text = f.read_text(encoding="utf-8", errors="ignore")
        rel_src = str(f.relative_to(root))
        for m in API_RE.finditer(text):
            api_uses[m.group(0)[:120]].append(rel_src)
        for m in POST_FORM_RE.finditer(text):
            api_uses[m.group(0)[:120]].append(rel_src)
        if f.suffix != ".html":
            continue
        for raw in LINK_RE.findall(text):
            raw = raw.strip()
            if raw.startswith(("mailto:", "tel:", "javascript:", "data:", "{", "$")):
                continue
            parts = urlsplit(raw)
            if parts.scheme in ("http", "https") and parts.netloc not in SITE_HOSTS:
                continue
            if parts.scheme in ("http", "https"):
                path = parts.path or "/"
            elif raw.startswith("/"):
                path = parts.path
            else:
                continue  # 相対リンクは使っていないので対象外
            if "${" in path:
                continue
            if not _target_exists(root, path):
                broken[path].append(rel_src)
    return broken, api_uses


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path)
    parser.add_argument("--max-broken", type=int, default=0, help="許容するリンク切れの参照先数")
    parser.add_argument("--allow-api", action="store_true", help="/api/ 依存を失敗扱いにしない")
    args = parser.parse_args()

    broken, api_uses = check(args.root)
    refs = Counter({k: len(v) for k, v in broken.items()})
    print(f"リンク切れの参照先: {len(broken)} 件（参照元 {sum(refs.values())} か所）")
    for path, n in refs.most_common(30):
        print(f"  {n:6d}  {path}   例: {broken[path][0]}")
    print(f"サーバー前提の処理: {len(api_uses)} 種類")
    for snippet, srcs in sorted(api_uses.items()):
        print(f"  {snippet}   ({len(srcs)} ファイル, 例: {srcs[0]})")

    failed = len(broken) > args.max_broken or (api_uses and not args.allow_api)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
