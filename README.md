# 不動産相場ナビ（fudosan-database.jp）

国土交通省 [不動産情報ライブラリ](https://www.reinfolib.mlit.go.jp/) のデータに基づき、全国の不動産取引価格・地価公示・駅乗降客数を検索・閲覧できるサイトです。

## 仕組み（全体像）

```
 国土交通省 API ──(毎月: update-data.yml)──▶ DB（GitHub リリース「data-db」）
                                                     │
 main への push ──(deploy-pages.yml)──▶ DB を取り出す → 全ページ生成 → 検査 → gh-pages
                                                                                 │
                                                       https://fudosan-database.jp/（GitHub Pages）
```

- **サイト**: Python 3.11 + FastAPI + Jinja2 のページを、ビルド時にすべて静的 HTML にして GitHub Pages で配信
- **DB**: SQLite。本番 DB（約12GB）は git に入れず、サイトが読まない列を削って圧縮・分割し、
  GitHub リリース `data-db` に置く（`tools/db_release.py`）
- **公開**: `main` に push すると GitHub Actions（`Build & Deploy Site`）が自動でビルド・検査・公開する。
  手元での作業は不要
- **データ更新**: 毎月4日に `Update Data` が新しい取引・地価を取り込み、DB を差し替えて再公開する

## 最初に1回だけ必要な作業

1. 手元の本番 DB をリリースに置く（GitHub CLI `gh` でログイン済みであること）

   ```bash
   bash scripts/upload-db.sh
   ```

   圧縮・分割してアップロードし、そのまま最初の公開を始めます。通信が途中で切れたら
   `bash scripts/upload-db.sh --no-pack` で圧縮をやり直さずに再送できます。

2. 毎月のデータ更新を使うなら、API キーを Secrets に登録する

   ```bash
   gh secret set REINFOLIB_API_KEY --repo takkenshiken2026-sudo/fudosan-database.jp
   ```

## 公開の止め（本番を壊さないため）

`Build & Deploy Site` は次のどれかに当たると公開せずに失敗します。

| 止め | 内容 |
|------|------|
| データ量 | 取引データが 100 万件未満（空や途中の DB で上書きしない） |
| リンク検査 | `tools/check_static_site.py` がリンク切れ・`/api` への依存を見つけた |
| ページ数 | 前回公開の 90% 未満（意図した減少なら手動実行で `allow_shrink` を付ける） |

手動実行（Actions 画面 → Build & Deploy Site → Run workflow）で `dry_run` を付けると、
公開せずにビルドと検査だけ行えます。

## 開発

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env   # REINFOLIB_API_KEY を設定
bash scripts/run_ui.sh       # http://127.0.0.1:8001/
```

本番 DB が手元に無くても、合成データでビルドと検査を確認できます。

```bash
(cd backend && DATABASE_URL=sqlite:////tmp/sample.db python ../tools/make_sample_db.py)  # 15 市区町村の合成データ
python3 tools/build_public_site.py --full --db /tmp/sample.db
python3 tools/check_static_site.py public_site
git checkout -- seo/                                    # ビルドが seo/sitemap.xml を書き換えるため
```

本番 DB を手元に取ってくるには:

```bash
mkdir -p data/release && gh release download data-db --dir data/release
python3 tools/db_release.py restore    # data/reinfolib.db に展開
```

### 静的配信で動かすための決まりごと

公開サイトは GitHub Pages（サーバー処理なし）です。`/api/...` への通信や POST フォームは
公開サイトでは動きません（開発サーバーでは動くので気づきにくい）。

- 検索・地価地図・エリア比較のデータは、ビルド時に `public_site/data/` へ JSON で書き出します
  （中身は `backend/app/web/static_data.py`。開発サーバーでは同じ URL を `data_routes.py` が返します）
- エリア比較は、よく見られる 5 組だけ個別ページを生成し、それ以外は `/compare/?a=県/市区町村&b=…` を
  ブラウザ側で描きます（`static/compare.js`）
- 事前登録は `.env` の `BETA_SIGNUP_URL`（Google フォーム等）へ。未設定ならメールで受け付けます

### CSS

`backend/app/web/static/tailwind.css` は生成物です。テンプレートや JS のクラスを変えたら
`bash tools/build_css.sh` を実行してコミットしてください（公開時にも再生成されます）。

### 市区町村の読み仮名

検索窓のひらがな・ローマ字検索は `backend/app/web/municipality_kana.json`（日本郵便の公式の読み）を使います。
作り直し方は `tools/build_municipality_kana.py` の先頭に書いてあります。

## データ同期（手元で大きく取り直すとき）

```bash
cd backend
python -m app.sync_cli status
python -m app.sync_cli sync-transactions --prefecture 13 --from-year 2005 --to-year 2025
python -m app.sync_cli sync-transactions --from-year 2025 --to-year 2026 --retry-empty  # 未公開だった四半期を取り直す
python -m app.sync_cli rebuild-stats
bash ../scripts/upload-db.sh   # 取り直した DB を公開に使う
```

## 主要 URL

| パス | 内容 |
|------|------|
| `/` | トップ（全国統計・地価推移） |
| `/price/{都道府県}` | 都道府県別相場 |
| `/price/{都道府県}/{市区町村}` | 市区町村別相場 |
| `/price/{都道府県}/{市区町村}/area/{地区}` | 地区別相場 |
| `/station/{id}` | 駅別乗降客数 |
| `/sitemap.xml` | サイトマップ |

## Google Search Console

所有権確認の値は GitHub Secrets に登録すると公開時のビルドに渡されます。

| Secret | 内容 |
|--------|------|
| `GOOGLE_SITE_VERIFICATION` | HTMLタグ方式の content 値 |
| `GOOGLE_SITE_VERIFICATION_FILE` | HTMLファイル方式のファイル名（例: `google1234.html`） |

サイトマップは `https://fudosan-database.jp/sitemap.xml` を登録します。

## ライセンス・データ出典

取引価格・地価公示データは国土交通省不動産情報ライブラリに基づきます。利用条件は同サイトの利用規約に従ってください。
