#!/usr/bin/env bash
# GitHub Actions 用: リリース「data-db」から DB を取り出して data/reinfolib.db に置く。
# リリースがまだ無い（scripts/upload-db.sh を一度も実行していない）ときは
# GITHUB_OUTPUT に found=false を書いて正常終了する（後続の処理を飛ばすため）。
set -euo pipefail

REPO="${GITHUB_REPOSITORY:-takkenshiken2026-sudo/fudosan-database.jp}"
TAG="data-db"
SRC="data/release"
OUT="${GITHUB_OUTPUT:-/dev/null}"

rm -rf "$SRC"
mkdir -p "$SRC"
if ! gh release download "$TAG" --repo "$REPO" --pattern manifest.json --dir "$SRC" 2>/dev/null; then
  echo "::warning::リリース「$TAG」がありません。手元で scripts/upload-db.sh を一度実行すると、以降は自動で公開されます。"
  echo "found=false" >> "$OUT"
  exit 0
fi

python3 - "$SRC/manifest.json" > "$SRC/parts.txt" <<'PY'
import json, sys
m = json.load(open(sys.argv[1]))
for f in m["files"].values():
    for p in f["parts"]:
        print(p["name"])
PY
while IFS= read -r name; do
  gh release download "$TAG" --repo "$REPO" --pattern "$name" --dir "$SRC"
done < "$SRC/parts.txt"

python3 tools/db_release.py restore --src "$SRC" --dest data --delete-parts
rm -rf "$SRC"
echo "found=true" >> "$OUT"
