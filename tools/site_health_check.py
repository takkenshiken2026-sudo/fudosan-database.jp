#!/usr/bin/env python3
"""本番サイト（gh-pages）の公開・計測状態を点検し、問題を Markdown で出力する。

.github/workflows/site-health.yml から毎日実行する。2026年7〜12月に
「自動デプロイが4か月失敗し続け、GA4 タグが一度も公開されていなかった」ことに
誰も気づけなかった反省から、次の状態を検知する。

1. 本番 HTML に GA4 タグが無いページがある
2. 本番サイトが応答しない／GA4 タグや ads.txt が配信されていない
3. AdSense タグが本番に無い
4. main にあるサイトの変更が、一定日数以上本番に公開されていない
5. 直近の GitHub Actions に失敗がある

使い方:
    python3 tools/site_health_check.py --site-dir site --out report.md [--repaired N]
--issue を付けると、問題があれば Issue を作成・更新し、解消したら閉じる。
問題があれば GITHUB_OUTPUT に problems=true を書き出す（終了コードは常に 0）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tools"))

from app.config import settings  # noqa: E402
from inject_head_tags import GTAG_MARKER  # noqa: E402

SITE_URL = os.environ.get("SITE_URL", "https://fudosan-database.jp").rstrip("/")
REPO = os.environ.get("GITHUB_REPOSITORY", "takkenshiken2026-sudo/fudosan-database.jp")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
# main の変更がこの日数を超えて未公開なら警告する
STALE_DAYS = int(os.environ.get("STALE_DAYS", "7"))
# 直近この日数の Actions 失敗を報告する
FAILURE_LOOKBACK_DAYS = int(os.environ.get("FAILURE_LOOKBACK_DAYS", "3"))
# 本番の見た目に影響するパス（GA4 タグは差し込みで反映されるため除外）
SITE_PATHS = [
    "backend",
    "tools",
    "seo",
    ":(exclude)backend/app/web/templates/_ga4.html",
    ":(exclude)tools/inject_head_tags.py",
    ":(exclude)tools/site_health_check.py",
]
DEPLOY_PREFIX = "Deploy static site"
SELF_WORKFLOW = os.environ.get("GITHUB_WORKFLOW", "Site health check")
NOW = dt.datetime.now(dt.timezone.utc)
ISSUE_LABEL = "site-health"
ISSUE_TITLE = "【要対応】本番サイトの公開・計測に問題があります"
REMIND_DAYS = int(os.environ.get("REMIND_DAYS", "7"))

# (識別キー, 説明文)。識別キーは日々変わらない値にし、通知の重複判定に使う。
Problems = list[tuple[str, str]]


def github_api(path: str, method: str = "GET", data: dict | None = None):
    payload = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(f"https://api.github.com/{path}", data=payload, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=30) as res:
        raw = res.read()
        return json.loads(raw) if raw else None


def fetch(url: str) -> tuple[int, str]:
    # Pages の CDN キャッシュを避けるため、毎回異なるクエリを付ける
    sep = "&" if "?" in url else "?"
    req = urllib.request.Request(f"{url}{sep}health={int(time.time())}")
    req.add_header("User-Agent", "site-health-check")
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return res.status, res.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # noqa: BLE001
        return 0, str(e)


def parse_time(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def jst(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


# ---------------------------------------------------------------- 各点検


def check_ga_files(site: Path, problems: Problems, notes: list[str], repaired: int) -> None:
    if not settings.ga_measurement_id:
        notes.append("GA4 測定 ID が未設定のため、計測タグの点検は省略しました。")
        return
    missing = [p for p in site.rglob("*.html") if ".git" not in p.parts
               and GTAG_MARKER not in p.read_text(encoding="utf-8", errors="replace")]
    if missing:
        sample = "\n".join(f"  - `{p.relative_to(site)}`" for p in missing[:5])
        problems.append(("ga-files", f"**GA4 タグが無いページが {len(missing):,} 件あります**（自動修復に失敗）。\n{sample}"))
    if repaired:
        notes.append(f"GA4 タグが無いページが {repaired:,} 件あったため、自動で差し込んで公開しました。"
                     "古いコードで全ページを公開した可能性があります。")


def check_live(site: Path, problems: Problems, notes: list[str], repaired: int) -> None:
    ga_id = settings.ga_measurement_id
    targets = [f"{SITE_URL}/"]
    deep = sorted((site / "price").glob("*/index.html"))
    if deep:
        targets.append(f"{SITE_URL}/{deep[0].parent.relative_to(site).as_posix()}/")
    for url in targets:
        status, body = fetch(url)
        if status != 200:
            problems.append((f"live-down:{url}", f"**本番ページが正常に表示されません**: {url} → {status or body}"))
        elif ga_id and ga_id not in body:
            if repaired:
                notes.append(f"{url} はまだ GA4 タグ無しで配信されています（修復直後の反映待ち）。")
            else:
                problems.append((f"live-ga:{url}", f"**本番ページに GA4 タグが配信されていません**: {url}"))
    if settings.adsense_client:
        status, body = fetch(f"{SITE_URL}/ads.txt")
        pub = settings.adsense_client.replace("ca-", "")
        if status != 200 or pub not in body:
            problems.append(("ads-txt", f"**ads.txt が配信されていません**（{SITE_URL}/ads.txt → {status}）。"
                            "AdSense の審査・収益に影響します。"))


def check_adsense(site: Path, problems: Problems) -> None:
    if not settings.adsense_client:
        return
    top = (site / "index.html").read_text(encoding="utf-8", errors="replace")
    if settings.adsense_client not in top:
        problems.append(("adsense", "**本番のトップページに AdSense タグがありません**。"
                         "main の AdSense 対応が本番に公開されていません。"))


def last_full_deploy() -> tuple[str | None, dt.datetime | None]:
    """gh-pages 上の最後の全ページ公開（元の main のコミットと日時）。"""
    for c in github_api(f"repos/{REPO}/commits?sha=gh-pages&per_page=30"):
        msg = c["commit"]["message"]
        if msg.startswith(DEPLOY_PREFIX):
            m = re.search(r"main@([0-9a-f]{7,40})", msg)
            return (m.group(1) if m else None), parse_time(c["commit"]["committer"]["date"])
    return None, None


def check_stale(problems: Problems, notes: list[str]) -> None:
    sha, deployed_at = last_full_deploy()
    if deployed_at is None:
        problems.append(("no-deploy", "**gh-pages に全ページ公開の記録が見つかりません。**"))
        return
    fmt = "--format=%h%x09%cI%x09%s"
    if sha:
        try:
            log = git("log", fmt, f"{sha}..origin/main", "--", *SITE_PATHS)
        except subprocess.CalledProcessError:
            log = git("log", fmt, f"--since={deployed_at.isoformat()}", "origin/main", "--", *SITE_PATHS)
    else:
        # 公開元のコミットが記録されていない古い公開は日時で比較する（見逃しがあり得る）
        log = git("log", fmt, f"--since={deployed_at.isoformat()}", "origin/main", "--", *SITE_PATHS)
    pending = [line.split("\t", 2) for line in log.strip().splitlines() if line]
    age_days = (NOW - deployed_at).days
    notes.append(f"最後の全ページ公開: {jst(deployed_at)}（{age_days} 日前"
                 f"{'、元コミット ' + sha if sha else '、元コミットの記録なし'}）")
    if not pending:
        return
    oldest = min(parse_time(p[1]) for p in pending)
    waiting = (NOW - oldest).days
    if waiting < STALE_DAYS:
        notes.append(f"未公開の変更が {len(pending)} 件あります（最古 {waiting} 日前、{STALE_DAYS} 日で警告）。")
        return
    lines = "\n".join(f"  - `{h}` {jst(parse_time(t))} {s}" for h, t, s in pending[:15])
    more = f"\n  - ほか {len(pending) - 15} 件" if len(pending) > 15 else ""
    problems.append(("stale", 
        f"**main の変更 {len(pending)} 件が {waiting} 日間、本番に公開されていません。**"
        f"手元で `git checkout main && git pull && bash scripts/deploy-gh-pages.sh --full` を実行してください。\n"
        f"{lines}{more}"
    ))


def check_failures(problems: Problems) -> None:
    since = NOW - dt.timedelta(days=FAILURE_LOOKBACK_DAYS)
    created = urllib.parse.quote(f">={since.date().isoformat()}")
    runs = github_api(f"repos/{REPO}/actions/runs?per_page=50&created={created}")
    seen: set[str] = set()
    failed = []
    # 新しい順。ワークフローごとに最新の結果だけを見る（失敗後に成功していれば問題なし）
    for r in runs.get("workflow_runs", []):
        # この点検自身は問題があると失敗扱いで終わるため、対象から外す
        if r["status"] != "completed" or r["name"] in seen or r["name"] == SELF_WORKFLOW:
            continue
        seen.add(r["name"])
        if r["conclusion"] in ("failure", "timed_out", "startup_failure"):
            failed.append(r)
    for r in failed:
        problems.append((f"failure:{r['name']}",
                         f"**自動処理「{r['name']}」が失敗しています**（{jst(parse_time(r['created_at']))}）: "
                         f"{r['html_url']}"))


# ---------------------------------------------------------------- Issue 通知


def sync_issue(problems: Problems, report: str, run_url: str) -> None:
    """問題があれば Issue を作成・更新し、無くなれば閉じる。

    通知（所有者へのメンション・コメント）は、新規作成時・問題の種類が変わった時・
    未解決のまま REMIND_DAYS 日たった時だけ行い、毎日の通知はしない。
    """
    owner = REPO.split("/")[0]
    try:
        github_api(f"repos/{REPO}/labels/{ISSUE_LABEL}")
    except urllib.error.HTTPError:
        github_api(f"repos/{REPO}/labels", "POST", {
            "name": ISSUE_LABEL, "color": "d93f0b", "description": "本番サイトの自動点検で見つかった問題"})
    issues = github_api(f"repos/{REPO}/issues?labels={ISSUE_LABEL}&state=open&per_page=10")
    issue = next((i for i in issues if "pull_request" not in i), None)

    if not problems:
        if issue:
            github_api(f"repos/{REPO}/issues/{issue['number']}/comments", "POST", {
                "body": f"自動点検で問題が解消したことを確認したため、閉じます。\n\n{report}\n実行記録: {run_url}"})
            github_api(f"repos/{REPO}/issues/{issue['number']}", "PATCH", {"state": "closed"})
            print(f"Issue #{issue['number']} を閉じました。")
        return

    keys = ",".join(sorted(k for k, _ in problems))
    marker = f"<!-- site-health-keys: {keys} -->"
    body = (f"@{owner} 本番サイトの自動点検（毎日実行）で問題が見つかりました。\n"
            f"この Issue は問題が解消すると自動で閉じます。\n\n{report}\n"
            f"実行記録: {run_url}\n\n{marker}")
    if not issue:
        created = github_api(f"repos/{REPO}/issues", "POST", {
            "title": ISSUE_TITLE, "body": body, "labels": [ISSUE_LABEL]})
        print(f"Issue #{created['number']} を作成しました。")
        return

    num = issue["number"]
    changed = marker not in (issue.get("body") or "")
    github_api(f"repos/{REPO}/issues/{num}", "PATCH", {"body": body})
    comments = github_api(f"repos/{REPO}/issues/{num}/comments?per_page=100")
    last = parse_time(comments[-1]["created_at"] if comments else issue["created_at"])
    if changed:
        reason = "問題の内容が変わりました。"
    elif (NOW - last).days >= REMIND_DAYS:
        reason = f"問題が {(NOW - parse_time(issue['created_at'])).days} 日間解決していません。"
    else:
        print(f"Issue #{num} の本文を更新しました（通知なし）。")
        return
    github_api(f"repos/{REPO}/issues/{num}/comments", "POST", {
        "body": f"@{owner} {reason}\n\n{report}\n実行記録: {run_url}"})
    print(f"Issue #{num} にコメントしました（{reason}）。")


# ---------------------------------------------------------------- 本体


def main() -> int:
    parser = argparse.ArgumentParser(description="本番サイトの公開・計測状態の点検")
    parser.add_argument("--site-dir", type=Path, required=True, help="gh-pages のチェックアウト先")
    parser.add_argument("--out", type=Path, required=True, help="点検結果（Markdown）の出力先")
    parser.add_argument("--repaired", type=int, default=0, help="この実行で自動修復したページ数")
    parser.add_argument("--issue", action="store_true", help="結果を GitHub Issue に反映する")
    args = parser.parse_args()

    site = args.site_dir.resolve()
    problems: Problems = []
    notes: list[str] = []
    checks = [
        lambda: check_ga_files(site, problems, notes, args.repaired),
        lambda: check_live(site, problems, notes, args.repaired),
        lambda: check_adsense(site, problems),
        lambda: check_stale(problems, notes),
        lambda: check_failures(problems),
    ]
    for check in checks:
        try:
            check()
        except Exception as e:  # noqa: BLE001  点検自体の失敗も問題として報告する
            problems.append((f"error:{type(e).__name__}", f"**点検処理でエラーが発生しました**: `{type(e).__name__}: {e}`"))

    body = [f"点検日時: {jst(NOW)}（日本時間）", ""]
    if problems:
        body += ["## 対応が必要な問題", ""] + [f"- {text}" for _, text in problems] + [""]
    else:
        body += ["問題は見つかりませんでした。", ""]
    if notes:
        body += ["## 参考情報", ""] + [f"- {n}" for n in notes] + [""]
    text = "\n".join(body)
    args.out.write_text(text, encoding="utf-8")
    print(text)

    if args.issue:
        run_url = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{REPO}"
                   f"/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}")
        sync_issue(problems, text, run_url)

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"problems={'true' if problems else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
