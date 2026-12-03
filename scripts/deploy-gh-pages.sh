#!/usr/bin/env bash
# ローカルビルド → gh-pages ブランチへデプロイ（GitHub Pages 本番）
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SITE_URL="${SITE_URL:-https://fudosan-database.jp}"
WORK="/tmp/fudosan-gh-pages-$$"
JOBS="${JOBS:-4}"
PREWARM_JOBS="${PREWARM_JOBS:-4}"

cd "$ROOT"

# 古いコードで本番を上書きしないよう、origin/main の変更をすべて取り込んでいるか確認する。
# （2026-07-20 の公開は AdSense 追加前のコードでビルドされていた）
# 意図して古いコードで公開する場合のみ ALLOW_STALE=1 を付けて実行する。
if [[ "${ALLOW_STALE:-0}" != "1" ]]; then
  git fetch -q origin main
  BEHIND="$(git rev-list --count HEAD..origin/main)"
  if [[ "$BEHIND" != "0" ]]; then
    echo "中止: origin/main より ${BEHIND} コミット古いです。git pull してから実行してください。" >&2
    exit 1
  fi
fi

echo "=== 購入参考データの事前計算 ==="
python3 tools/prewarm_purchase_insights.py --jobs "$PREWARM_JOBS"

echo "=== CSS 生成（テンプレートのクラスと CSS のずれを防ぐ） ==="
if command -v npx >/dev/null 2>&1; then
  bash tools/build_css.sh
else
  echo "警告: Node.js が無いため CSS を再生成しません（コミット済みの tailwind.css を使います）" >&2
fi

echo "=== 静的サイトビルド (${JOBS} workers) ==="
python3 tools/build_public_site.py --jobs "$JOBS" "$@"

echo "=== 公開前の検査（リンク切れ・サーバー処理への依存） ==="
# GitHub Pages にはサーバー処理が無い。/api への依存やリンク切れがあれば公開しない。
# 意図して公開する場合のみ SKIP_SITE_CHECK=1 を付ける。
if [[ "${SKIP_SITE_CHECK:-0}" != "1" ]]; then
  python3 tools/check_static_site.py public_site
fi

echo "=== gh-pages へ push ==="
rm -rf "$WORK"
cp -a "$ROOT/public_site" "$WORK"
if [[ ! -f "$WORK/CNAME" ]]; then
  echo "fudosan-database.jp" > "$WORK/CNAME"
fi
cd "$WORK"
git init -q
git checkout -q -b gh-pages
git add -A
git commit -q -m "Deploy static site $(date -u +%Y-%m-%dT%H:%MZ)"
git push -f "https://github.com/takkenshiken2026-sudo/fudosan-database.jp.git" gh-pages

rm -rf "$WORK"
echo "完了: https://fudosan-database.jp/ （反映まで1〜2分）"
