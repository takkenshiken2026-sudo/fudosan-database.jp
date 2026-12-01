# 不動産相場ナビ（fudosan-database.jp）

国土交通省 [不動産情報ライブラリ](https://www.reinfolib.mlit.go.jp/) のデータに基づき、全国の不動産取引価格・地価公示・駅乗降客数を検索・閲覧できるサイトです。

## 構成

- **Backend**: Python 3.11 + FastAPI + Jinja2 SSR
- **DB**: SQLite（`data/reinfolib.db`）
- **デプロイ**: Fly.io（東京リージョン `nrt`）

## ローカル開発

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env   # REINFOLIB_API_KEY を設定

python -m app.sync_cli init-db
python -m app.sync_cli seed-prefectures
bash scripts/run_ui.sh       # http://127.0.0.1:8001/
```

## Fly.io デプロイ（オプション）

動的 API や大規模 DB をそのまま使う場合は Fly.io も利用できます（課金登録が必要）。

```bash
bash scripts/setup-fly-production.sh
```

## GitHub Pages デプロイ（本番）

ドメイン `fudosan-database.jp` は GitHub Pages（`gh-pages` ブランチ）で配信します。

本番 DB は約12GBあり GitHub Actions に載せられないため、**全ページの公開はローカルで行います**。
`main` にマージしただけでは本番に反映されません。

```bash
git checkout main && git pull          # 最新でないとスクリプトが中止します
bash scripts/deploy-gh-pages.sh --full # ビルドして gh-pages へ push
```

GA4 計測タグ（`backend/app/web/templates/_ga4.html`）だけは、`main` への push 時に
`Inject GA4 tag into gh-pages` ワークフローが DB なしで公開済み HTML に差し込みます。

`deploy-gh-pages.sh` は次の場合に公開を中止します（意図的に公開する場合のみ `ALLOW_STALE=1`）。

- 手元のコードが `origin/main` と一致しない／`backend` `tools` `seo` に未コミットの変更がある
- ビルド結果に GA4 計測タグの無いページが1件でもある

### 本番サイトの自動点検（毎日 07:17 JST）

`Site health check` ワークフローが毎日次を点検します。問題があれば `site-health` ラベルの
Issue を作成して所有者に通知し（内容が変わった時と7日ごとに再通知）、解消すると自動で閉じます。

| 点検内容 | 問題時の動き |
|----------|--------------|
| gh-pages の全ページに GA4 タグがあるか | 自動で差し込んで公開（自動修復） |
| 本番のトップ・下層ページが表示され GA4 タグが配信されているか | Issue で通知 |
| `ads.txt` と AdSense タグが本番にあるか | Issue で通知 |
| `main` のサイト変更が7日以上本番に未公開になっていないか | Issue で通知（未公開のコミット一覧付き） |
| 直近3日の自動処理（Actions）に失敗が無いか | Issue で通知 |

公開リポジトリの定期実行は60日間コミットが無いと GitHub に無効化されるため、点検のたびに自身を有効化し直します。

```bash
# ローカルで全ページ生成（約2〜3時間、DB必須）
python3 tools/build_public_site.py --full

# クイックビルド（都道府県＋主要ページのみ、CI と同じ）
python3 tools/build_public_site.py
```

### GSC 用 GitHub Secrets

リポジトリ Settings → Secrets → Actions に登録:

| Secret | 内容 |
|--------|------|
| `GOOGLE_SITE_VERIFICATION` | HTMLタグ方式の content 値 |
| `GOOGLE_SITE_VERIFICATION_FILE` または `GOOGLE_SITE_VERIFICATION_HTML` | ファイル名（例: `google1234.html`） |

## Fly.io デプロイ（レガシー手順）

### 1. 初回セットアップ

```bash
# Fly CLI（未インストール時）
curl -L https://fly.io/install.sh | sh

# アプリ作成（初回のみ）
flyctl apps create fudosan-database-jp --org personal
flyctl volumes create reinfolib_data --size 20 --region nrt -a fudosan-database-jp

# シークレット
flyctl secrets set REINFOLIB_API_KEY=xxx -a fudosan-database-jp

# デプロイ
flyctl deploy -a fudosan-database-jp
```

### 2. カスタムドメイン

```bash
flyctl certs add fudosan-database.jp -a fudosan-database-jp
flyctl certs add www.fudosan-database.jp -a fudosan-database-jp
```

DNS で `A` / `AAAA` または CNAME を Fly の指示に従って設定します。

### 3. DB アップロード（初回のみ）

ローカルで同期済みの SQLite（約12GB）をボリュームへ転送します。

```bash
bash scripts/upload-db-to-fly.sh
```

### 4. GitHub Actions 自動デプロイ

リポジトリシークレット `FLY_API_TOKEN` を設定すると、`main` への push で自動デプロイされます。

```bash
flyctl tokens create deploy -a fudosan-database-jp
# → GitHub: Settings → Secrets → FLY_API_TOKEN
```

## データ同期

```bash
cd backend
python -m app.sync_cli status
python -m app.sync_cli sync-transactions --prefecture 13 --from-year 2005 --to-year 2025
bash scripts/sync_stations_parallel.sh
```

## 主要 URL

| パス | 内容 |
|------|------|
| `/` | トップ（全国統計・地価推移） |
| `/price/{都道府県}` | 都道府県別相場 |
| `/price/{都道府県}/{市区町村}` | 市区町村別相場 |
| `/station/{id}` | 駅別乗降客数 |
| `/news/area/{都道府県}` | 地域ニュース |
| `/sitemap.xml` | サイトマップ |
| `/api/health` | ヘルスチェック |

## ライセンス・データ出典

取引価格・地価公示データは国土交通省不動産情報ライブラリに基づきます。利用条件は同サイトの利用規約に従ってください。

## Google Search Console（GSC）登録手順

本番公開後（`https://fudosan-database.jp` が応答している状態）に以下を実施してください。

### 1. 所有権の確認

[Google Search Console](https://search.google.com/search-console) でプロパティ `https://fudosan-database.jp` を追加し、確認方法を選びます。

**HTMLタグ方式（推奨）**

1. GSC が表示する `content="..."` の値をコピー
2. GitHub Secrets（`GOOGLE_SITE_VERIFICATION`）または `.env` に設定:

```env
GOOGLE_SITE_VERIFICATION=（contentの値のみ）
```

GitHub Actions デプロイでは Secrets が自動でビルドに渡されます。

```bash
gh secret set GOOGLE_SITE_VERIFICATION --repo takkenshiken2026-sudo/fudosan-database.jp
```

**HTMLファイル方式**

```env
GOOGLE_SITE_VERIFICATION_FILE=google1234abcd.html
```

GSC 指定のファイル名と一致すると `https://fudosan-database.jp/google1234abcd.html` で確認できます。

### 2. サイトマップの送信

GSC の「サイトマップ」に以下を登録:

```
https://fudosan-database.jp/sitemap.xml
```

含まれる URL（約 1 万ページ規模）:

| 種別 | 例 |
|------|-----|
| 都道府県相場 | `/price/tokyo` |
| 市区町村相場 | `/price/tokyo/shibuya` |
| 地域ニュース | `/news/area/tokyo` |
| 駅乗降客数 | `/station/123` |
| 静的ページ | `/`, `/rankings`, `/news` |

### 3. 確認チェックリスト

- [ ] `SITE_URL=https://fudosan-database.jp` が本番で設定されている
- [ ] `https://fudosan-database.jp/robots.txt` に Sitemap 行がある
- [ ] `https://fudosan-database.jp/sitemap.xml` が XML で開ける
- [ ] GSC で所有権確認が完了している
- [ ] サイトマップを送信済み
