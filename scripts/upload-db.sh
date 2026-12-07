#!/usr/bin/env bash
# 手元の本番 DB を GitHub リリース「data-db」に置く（最初の1回だけ必要）。
#
# これ以降は GitHub Actions がこの DB を取り出して、ビルド・検査・公開と毎月のデータ更新を行う。
# 手元で DB を大きく作り直したとき（全期間の再同期など）だけ、もう一度実行する。
#
#   bash scripts/upload-db.sh            # 圧縮・分割してアップロード
#   bash scripts/upload-db.sh --no-pack  # 前回作った data/release/ をそのままアップロード（通信が切れたとき）
#
# 必要なもの: Python 3.9 以上、GitHub CLI（gh）でログイン済みであること（gh auth login）
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPO="takkenshiken2026-sudo/fudosan-database.jp"
TAG="data-db"
OUT="$ROOT/data/release"
cd "$ROOT"

command -v gh >/dev/null 2>&1 || { echo "中止: GitHub CLI（gh）がありません。https://cli.github.com/ から入れてください。" >&2; exit 1; }
gh auth status >/dev/null 2>&1 || { echo "中止: gh にログインしていません。gh auth login を実行してください。" >&2; exit 1; }

PY=python3
[[ -x "$ROOT/backend/.venv/bin/python" ]] && PY="$ROOT/backend/.venv/bin/python"

if [[ "${1:-}" != "--no-pack" ]]; then
  echo "=== DB を圧縮・分割（12GB で数十分かかります） ==="
  "$PY" tools/db_release.py pack --out "$OUT"
fi
[[ -f "$OUT/manifest.json" ]] || { echo "中止: $OUT/manifest.json がありません" >&2; exit 1; }

# macOS 標準の bash 3.2 には mapfile が無いので while で読む
PARTS=()
while IFS= read -r line; do PARTS+=("$line"); done < <(
  "$PY" -c 'import json,sys; m=json.load(open(sys.argv[1])); [print(p["name"]) for f in m["files"].values() for p in f["parts"]]' "$OUT/manifest.json")

if ! gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
  echo "=== リリース $TAG を作成 ==="
  gh release create "$TAG" --repo "$REPO" --title "公開用データベース" --latest=false \
    --notes "GitHub Actions がサイトのビルドに使う DB です（tools/db_release.py で作成）。手で編集しないでください。"
fi

echo "=== アップロード（${#PARTS[@]} ファイル） ==="
for name in "${PARTS[@]}"; do
  echo "  $name"
  gh release upload "$TAG" "$OUT/$name" --repo "$REPO" --clobber
done
# 部分ファイルがそろってから manifest を差し替える（途中で切れても前回の DB が壊れない）
gh release upload "$TAG" "$OUT/manifest.json" --repo "$REPO" --clobber

echo "=== 古いファイルを削除 ==="
KEEP=" manifest.json ${PARTS[*]} "
gh release view "$TAG" --repo "$REPO" --json assets -q '.assets[].name' | while read -r asset; do
  if [[ "$KEEP" != *" $asset "* ]]; then
    echo "  $asset"
    gh release delete-asset "$TAG" "$asset" --repo "$REPO" --yes
  fi
done

echo "=== 公開を開始 ==="
gh workflow run deploy-pages.yml --repo "$REPO" --ref main || echo "（自動開始に失敗しました。GitHub の Actions 画面から Build & Deploy Site を実行してください）"
echo "完了。進み具合: https://github.com/$REPO/actions"
echo "data/release/ は消して構いません。"
