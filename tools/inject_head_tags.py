#!/usr/bin/env python3
"""公開済みの静的 HTML に GA4 計測タグを差し込む（DB 不要）。

全ページの再ビルドには約12GBの DB が必要で、GitHub Actions 上では実行できない。
そのため、テンプレート（base.html）に追加した計測タグが本番に反映されないことがあった。
このツールは gh-pages の HTML を直接書き換えて、計測タグだけを先に反映させる。

- タグの中身は backend/app/web/templates/_ga4.html（base.html と同じ部品）から生成する
- すでに gtag.js を読み込んでいるページは変更しない（何度実行しても同じ結果になる）
- 次回ローカルで全ページを再ビルドすると、テンプレート由来の同じタグに置き換わる

使い方:
    python3 tools/inject_head_tags.py <公開ディレクトリ> [--check]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TEMPLATES = BACKEND / "app" / "web" / "templates"

GTAG_MARKER = "googletagmanager.com/gtag/js"
HEAD_OPEN = re.compile(r"<head(?:\s[^>]*)?>", re.IGNORECASE)
# 文字コード指定より前に置かないよう、viewport（無ければ charset）の直後に差し込む
ANCHORS = (
    re.compile(r"<meta\s+name=[\"']viewport[\"'][^>]*>", re.IGNORECASE),
    re.compile(r"<meta\s+charset=[^>]*>", re.IGNORECASE),
)


def render_ga_snippet() -> str:
    sys.path.insert(0, str(BACKEND))
    from jinja2 import Environment, FileSystemLoader

    from app.config import settings

    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
    html = env.get_template("_ga4.html").render(ga_measurement_id=settings.ga_measurement_id)
    return html.strip()


def inject(html: str, snippet: str) -> str | None:
    """差し込んだ HTML を返す。対象外（差し込み済み・head なし）は None。"""
    if GTAG_MARKER in html:
        return None
    head = HEAD_OPEN.search(html)
    if not head:
        return None
    pos = head.end()
    for pattern in ANCHORS:
        m = pattern.search(html, head.end())
        if m:
            pos = m.end()
            break
    return html[:pos] + "\n  " + snippet + "\n" + html[pos:]


def main() -> int:
    parser = argparse.ArgumentParser(description="公開済み HTML に GA4 計測タグを差し込む")
    parser.add_argument("site_dir", type=Path, help="公開ディレクトリ（gh-pages のチェックアウト先）")
    parser.add_argument("--check", action="store_true",
                        help="書き換えず未設置ページ数を表示し、1件でもあれば終了コード 1 を返す")
    args = parser.parse_args()

    site = args.site_dir.resolve()
    if not (site / "index.html").is_file():
        print(f"ERROR: {site}/index.html がありません", file=sys.stderr)
        return 1

    snippet = render_ga_snippet()
    if not snippet:
        print("GA_MEASUREMENT_ID が空のため何もしません。")
        return 0

    changed = already = no_head = 0
    for path in site.rglob("*.html"):
        if ".git" in path.parts:
            continue
        html = path.read_text(encoding="utf-8")
        new = inject(html, snippet)
        if new is None:
            if GTAG_MARKER in html:
                already += 1
            else:
                no_head += 1
            continue
        changed += 1
        if not args.check:
            path.write_text(new, encoding="utf-8")

    verb = "未設置（差し込み対象）" if args.check else "差し込み"
    print(f"{verb}: {changed:,} / 設置済み: {already:,} / head なし（対象外）: {no_head:,}")
    if args.check:
        # 公開前の確認用。未設置のページが1件でもあれば失敗にする
        return 1 if changed else 0
    if not args.check and "id=G-" not in (site / "index.html").read_text(encoding="utf-8"):
        print("ERROR: トップページに計測タグがありません", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
