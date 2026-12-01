#!/usr/bin/env bash
# ローカルビルド → gh-pages ブランチへデプロイ（GitHub Pages 本番）
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SITE_URL="${SITE_URL:-https://fudosan-database.jp}"
WORK="/tmp/fudosan-gh-pages-$$"
JOBS="${JOBS:-4}"
PREWARM_JOBS="${PREWARM_JOBS:-4}"

cd "$ROOT"

# 本番が main と食い違わないよう、origin/main と同じコードからだけ公開する。
# （2026-07-20 の公開は AdSense 追加前の古いコードでビルドされていた）
# 意図して別のコードで公開する場合のみ ALLOW_STALE=1 を付けて実行する。
git fetch -q origin main
SRC_SHA="$(git rev-parse --short=12 HEAD)"
if [[ "${ALLOW_STALE:-0}" != "1" ]]; then
  if [[ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]]; then
    echo "中止: 手元のコード（${SRC_SHA}）が origin/main と一致しません。" >&2
    echo "      git checkout main && git pull してから実行してください。" >&2
    exit 1
  fi
  if [[ -n "$(git status --porcelain -- backend tools seo)" ]]; then
    echo "中止: backend / tools / seo に未コミットの変更があります。" >&2
    git status --short -- backend tools seo >&2
    exit 1
  fi
fi

echo "=== 購入参考データの事前計算 ==="
python3 tools/prewarm_purchase_insights.py --jobs "$PREWARM_JOBS"

echo "=== 静的サイトビルド (${JOBS} workers) ==="
python3 tools/build_public_site.py --jobs "$JOBS" "$@"

echo "=== 公開前の確認 ==="
# GA4 計測タグが全ページに入っているか（1件でも無ければ公開しない）
python3 tools/inject_head_tags.py public_site --check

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
# 公開元のコミットを記録する（毎日の点検で未公開の変更を判定するのに使う）
git commit -q -m "Deploy static site $(date -u +%Y-%m-%dT%H:%MZ) (main@${SRC_SHA})"
git push -f "https://github.com/takkenshiken2026-sudo/fudosan-database.jp.git" gh-pages

rm -rf "$WORK"
echo "完了: https://fudosan-database.jp/ （反映まで1〜2分）"
