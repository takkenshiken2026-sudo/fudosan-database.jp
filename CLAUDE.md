# このリポジトリでの作業ルール（Claude 向け）

## 任されている範囲

サイト所有者から「判断して全部進めてよい」と任されている（2026-12-07）。次は確認なしで行ってよい:

- 改善の実装、`main` へのマージと push（push すると GitHub Actions が自動で本番公開する）
- Actions の手動実行・再実行、結果の確認と失敗の修正

確認が必要なのは: 公開の止め（データ量・リンク検査・ページ数）を外す・緩めること、
リリース `data-db` の削除、gh-pages の履歴を手で書き換えること、有料サービスの追加。

## 公開の流れ

1. 作業ブランチで変更する
2. 合成データでビルドと検査を通す（本番 DB はこの環境に無い）

   ```bash
   (cd backend && DATABASE_URL=sqlite:////tmp/sample.db .venv/bin/python ../tools/make_sample_db.py)
   backend/.venv/bin/python tools/build_public_site.py --full --db /tmp/sample.db
   backend/.venv/bin/python tools/check_static_site.py public_site
   git checkout -- seo/
   ```

3. `main` にマージして push → `Build & Deploy Site` が本番 DB でビルド・検査・公開する
4. 結果を確認する（`gh pr` などの GraphQL 系は使えないので REST で見る）

   ```bash
   gh api 'repos/takkenshiken2026-sudo/fudosan-database.jp/actions/runs?per_page=5' \
     --jq '.workflow_runs[] | [.name, .status, .conclusion, .html_url] | @tsv'
   ```

## 決まりごと

- 公開サイトは GitHub Pages（サーバー処理なし）。`/api/...` を呼ぶ処理や POST フォームは本番で動かない。
  データは `backend/app/web/static_data.py` でビルド時に JSON へ書き出す
- テンプレートや JS のクラスを変えたら `bash tools/build_css.sh` を実行してコミットする
- `raw_json` 列は公開用 DB では Renovation（改装）以外を削っている（`tools/db_release.py`）。
  raw_json の別の項目を使うときは、先に `SLIM_COLUMNS` を直してから DB を作り直す
- 並べ替えは件数が同じ行の順序が実行計画で変わるため、`ORDER BY` には必ず同点時の並び（コードなど）を付ける
- ユーザーへの報告は日本語。英語・カタカナはなるべく使わない
