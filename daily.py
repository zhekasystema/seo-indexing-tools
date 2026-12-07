"""Ежедневный мониторинг сайта: HTTP-проверки ключевых страниц, сводка Search Console, URL Inspection,
сводка Яндекс.Вебмастера и (если не указан --no-push) запуск push_index.py.

  python3 daily.py [--inspect 60] [--no-push]

Пишет STATE_DIR/runs/ГГГГ-ММ-ДД.md, добавляет строку в STATE_DIR/history.csv, копит STATE_DIR/inspection.json
(его читает indexing_queue.py). Печатает путь к отчёту и «ALERTS N».
Проверки, GSC и Вебмастер — только чтение. Шаг push_index (без --no-push) отправляет новые/изменённые
страницы в IndexNow, Google Indexing API и переобход Яндекса — это запись во внешние сервисы.

Настройки (см. .env.example):
  DAILY_CHECK_PATHS  — через запятую: «путь» или «путь|строка, которая должна быть в HTML» (ожидается код 200)
  DAILY_REDIRECTS    — через запятую: «откуда>куда» (ожидается 301)
  WATCH_PATHS        — страницы, которые инспектируются в Google каждый день
  MIN_SITEMAP_URLS   — тревога, если в sitemap меньше адресов (0 — не проверять)
"""
import sys, os, re, json, csv, time, datetime, argparse
from concurrent.futures import ThreadPoolExecutor
import requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
from common import load_env
import gsc_common

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = datetime.date.today().isoformat()


def key_pages():
    """[(путь, ожидаемый код, строка, которая должна быть в HTML)]"""
    out = []
    for item in C.cfg_list("DAILY_CHECK_PATHS", ["/", "/sitemap.xml|<loc>", "/robots.txt|Sitemap"]):
        p, _, mark = item.partition("|")
        out.append((p.strip(), 200, mark.strip()))
    return out


def redirects():
    out = []
    for item in C.cfg_list("DAILY_REDIRECTS"):
        src, _, dst = item.partition(">")
        if src.strip() and dst.strip():
            out.append((src.strip(), dst.strip()))
    return out


def get(url, **kw):
    t = time.time()
    try:
        r = requests.get(url, headers={"User-Agent": C.user_agent()}, timeout=30, **kw)
        return r, round(time.time() - t, 2)
    except Exception as e:
        return None, str(e)[:80]


def checks(alerts):
    D = C.site_url()
    rows = []
    for p, code, mark in key_pages():
        r, t = get(D + p, allow_redirects=False)
        ok = r is not None and r.status_code == code and (not mark or mark in r.text)
        rows.append((p, r.status_code if r is not None else "ERR", t, "ok" if ok else "FAIL"))
        if not ok:
            alerts.append(f"⚠ {p}: код {rows[-1][1]}, ожидали {code}" + (f", нет строки «{mark}»" if r is not None and r.status_code == code else ""))
    for src, dst in redirects():
        r, _ = get(D + src, allow_redirects=False)
        loc = r.headers.get("Location", "") if r is not None else ""
        ok = r is not None and r.status_code == 301 and loc.rstrip("/").endswith(dst.rstrip("/"))
        rows.append((src, r.status_code if r is not None else "ERR", "301→" + dst, "ok" if ok else "FAIL"))
        if not ok:
            alerts.append(f"⚠ редирект {src} не ведёт на {dst} (код {rows[-1][1]})")
    return rows


def sitemap_urls():
    """URL страниц из sitemap.xml; если там индекс (<sitemapindex>) — раскрывает дочерние карты."""
    r, _ = get(C.sitemap_url())
    if r is None:
        return []
    locs = re.findall(r"<loc>([^<]+)</loc>", r.text)
    if "<sitemapindex" not in r.text:
        return sorted(set(locs))
    out = set()
    for kid in locs:
        rk, _ = get(kid)
        if rk is not None:
            out.update(re.findall(r"<loc>([^<]+)</loc>", rk.text))
    return sorted(out)


def gsc(H):
    D = C.site_url()
    url = f"https://www.googleapis.com/webmasters/v3/sites/{gsc_common.site_enc()}/searchAnalytics/query"
    end = datetime.date.today() - datetime.timedelta(days=3)
    out = {}
    for name, days in (("7d", 7), ("28d", 28)):
        start = (end - datetime.timedelta(days=days - 1)).isoformat()
        r = requests.post(url, headers=H, json={"startDate": start, "endDate": end.isoformat(), "dataState": "all"}, timeout=120).json()
        row = (r.get("rows") or [{}])[0]
        out[name] = {"clicks": row.get("clicks", 0), "impr": row.get("impressions", 0), "pos": round(row.get("position", 0), 1)}
    r = requests.post(url, headers=H, json={"startDate": (end - datetime.timedelta(days=27)).isoformat(), "endDate": end.isoformat(),
                                            "dimensions": ["page"], "rowLimit": 1000}, timeout=120).json()
    rows = sorted(r.get("rows", []), key=lambda x: -x["impressions"])[:8]
    out["top"] = [(x["keys"][0].replace(D, "") or "/", x["impressions"], x["clicks"], round(x["position"], 1)) for x in rows]
    sm = requests.get(f"https://www.googleapis.com/webmasters/v3/sites/{gsc_common.site_enc()}/sitemaps", headers=H, timeout=60).json()
    out["sitemaps"] = [{"path": s["path"], "errors": s.get("errors"), "downloaded": (s.get("lastDownloaded") or "")[:10]} for s in sm.get("sitemap", [])]
    return out


def inspect(H, urls, n):
    D = C.site_url()
    INSP = C.state_path("inspection.json")
    db = json.load(open(INSP, encoding="utf-8")) if os.path.exists(INSP) else {}
    watch = [D + p for p in C.cfg_list("WATCH_PATHS", ["/"])]
    rest = sorted((u for u in urls if u not in watch), key=lambda u: db.get(u, {}).get("checked", ""))
    queue = watch + rest[:max(n - len(watch), 0)]
    EP = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
    site = gsc_common.site()

    def one(u):
        for a in range(3):
            try:
                r = requests.post(EP, headers=H, json={"inspectionUrl": u, "siteUrl": site}, timeout=30)
            except Exception:
                time.sleep(2); continue
            if r.status_code == 200:
                idx = r.json().get("inspectionResult", {}).get("indexStatusResult", {})
                return u, {"checked": TODAY, "coverage": idx.get("coverageState"), "verdict": idx.get("verdict"),
                           "lastCrawl": (idx.get("lastCrawlTime") or "")[:10], "googleCanonical": idx.get("googleCanonical")}
            if r.status_code == 429:
                return u, None
            time.sleep(3 + a * 4)
        return u, None

    done = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        for u, res in ex.map(one, queue):
            if res:
                db[u] = res; done += 1
    json.dump(db, open(INSP, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    cov = {}
    for u, v in db.items():
        if u in urls:
            cov[v.get("coverage")] = cov.get(v.get("coverage"), 0) + 1
    return {"inspected_today": done, "covered": sum(cov.values()), "total": len(urls), "coverage": cov,
            "watch": {u.replace(D, "") or "/": db.get(u, {}).get("coverage") for u in watch}}


def yandex(env):
    tok = env.get("YANDEX_WEBMASTER_TOKEN")
    if not tok:
        return None
    H = {"Authorization": "OAuth " + tok}
    try:
        uid = requests.get("https://api.webmaster.yandex.net/v4/user", headers=H, timeout=20).json()["user_id"]
        r = requests.get(f"https://api.webmaster.yandex.net/v4/user/{uid}/hosts/{C.yandex_host_id()}/summary", headers=H, timeout=30)
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}"}
        j = r.json()
        return {"sqi": j.get("sqi"), "searchable": j.get("searchable_pages_count"), "excluded": j.get("excluded_pages_count"),
                "problems": j.get("site_problems")}
    except Exception as e:
        return {"error": str(e)[:80]}


def main():
    ap = argparse.ArgumentParser(description="Ежедневный мониторинг сайта: проверки, Search Console, URL Inspection, Вебмастер.")
    ap.add_argument("--inspect", type=int, default=60, help="сколько URL инспектировать в GSC за запуск (по умолчанию 60)")
    ap.add_argument("--no-push", action="store_true", help="не запускать push_index.py")
    a = ap.parse_args()
    host = C.host()
    alerts = []
    env = load_env()
    rows = checks(alerts)
    urls = sitemap_urls()
    min_urls = C.cfg_int("MIN_SITEMAP_URLS", 0)
    if min_urls and len(urls) < min_urls:
        alerts.append(f"⚠ в sitemap только {len(urls)} URL (ожидается не меньше {min_urls})")
    g = ins = None
    try:
        H = gsc_common.session()
        g = gsc(H)
        ins = inspect(H, urls, a.inspect)
    except Exception as e:
        alerts.append(f"⚠ GSC: {str(e)[:120]}")
    ya = yandex(env)
    if a.no_push:
        push = "пропущено (--no-push)"
    else:
        try:  # новые/изменённые страницы из sitemap → IndexNow + Google Indexing API + переобход Яндекса
            import subprocess
            pr = subprocess.run([sys.executable, os.path.join(HERE, "push_index.py")], capture_output=True, text=True, timeout=180)
            push = (pr.stdout + pr.stderr).strip()[-600:]
            if pr.returncode != 0:
                alerts.append("⚠ push_index: " + push[-120:].replace("\n", " "))
        except Exception as e:
            push = f"ошибка запуска: {str(e)[:120]}"
            alerts.append("⚠ push_index: " + push)
    if ins:
        for p, cov in ins["watch"].items():
            if cov and ("not indexed" in cov or "unknown" in cov.lower()):
                alerts.append(f"ℹ Google: {p} — {cov}")
    L = [f"# Мониторинг {host} — {TODAY}", "", "## Проверки сайта (HTTP)", "", "| путь | код | сек/цель | итог |", "|---|---|---|---|"]
    L += [f"| {p} | {c} | {t} | {s} |" for p, c, t, s in rows]
    if g:
        L += ["", "## Google Search Console", f"- 7 дней: показы {g['7d']['impr']}, клики {g['7d']['clicks']}, позиция {g['7d']['pos']}",
              f"- 28 дней: показы {g['28d']['impr']}, клики {g['28d']['clicks']}, позиция {g['28d']['pos']}",
              "- sitemaps: " + ("; ".join(f"{s['path']} (ошибок {s['errors']}, скачан {s['downloaded']})" for s in g["sitemaps"]) or "нет"),
              "- топ страниц за 28 дней (показы/клики/позиция): " + "; ".join(f"{p} {i}/{c}/{pos}" for p, i, c, pos in g["top"])]
    if ins:
        L += ["", "## URL Inspection", f"- проверено сегодня {ins['inspected_today']}, покрыто {ins['covered']} из {ins['total']}",
              "- статусы: " + "; ".join(f"{k}: {v}" for k, v in ins["coverage"].items()),
              "- под наблюдением: " + "; ".join(f"{p} — {c}" for p, c in ins["watch"].items())]
    L += ["", "## Отправка в поисковики (IndexNow + Google + Яндекс)", "```", push, "```"]
    L += ["", "## Яндекс.Вебмастер", f"- {ya}" if ya else "- нет токена"]
    L += ["", f"## Тревоги ({len(alerts)})"] + ([f"- {x}" for x in alerts] or ["- нет"])
    runs = os.path.join(C.state_dir(), "runs")
    os.makedirs(runs, exist_ok=True)
    path = os.path.join(runs, f"{TODAY}.md")
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")
    HIST = C.state_path("history.csv")
    new = not os.path.exists(HIST)
    with open(HIST, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "impr7", "clicks7", "pos7", "inspected_covered", "alerts"])
        w.writerow([TODAY, g and g["7d"]["impr"], g and g["7d"]["clicks"], g and g["7d"]["pos"], ins and ins["covered"], len(alerts)])
    print(path); print(f"ALERTS {len(alerts)}")


if __name__ == "__main__":
    main()
