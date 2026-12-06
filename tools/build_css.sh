#!/usr/bin/env bash
# サイトの CSS を生成する（テンプレート・JS のクラスを変えたら実行してコミットする）。
#   出力: backend/app/web/static/tailwind.css（圧縮済み）
# 必要: Node.js（npx）
set -euo pipefail
cd "$(dirname "$0")/tailwind"
[[ -d node_modules ]] || npm install --no-audit --no-fund --silent
npx tailwindcss -c tailwind.config.js -i input.css -o ../../backend/app/web/static/tailwind.css --minify
echo "生成: backend/app/web/static/tailwind.css ($(wc -c < ../../backend/app/web/static/tailwind.css) bytes)"
