"""Отправка новых и изменённых страниц сайта в поисковики.

IndexNow (Яндекс, Bing и др.) + Google Indexing API (сервисный аккаунт из .env, GSC_*)
+ переобход в Яндекс.Вебмастере через API (если задан YANDEX_WEBMASTER_TOKEN).
Источник списка — sitemap.xml (или индекс sitemapindex): страница новая или у неё сменился lastmod
относительно состояния в STATE_DIR/pushed.json.

  python3 push_index.py             — отправить новые/изменённые
  python3 push_index.py --dry       — показать, что ушло бы, ничего не отправлять
  python3 push_index.py --baseline  — записать текущее состояние sitemap как «уже отправлено» (без отправки)
  python3 push_index.py --url URL…  — отправить указанные адреса принудительно

Ключ IndexNow публичный: INDEXNOW_KEY (или файл INDEXNOW_KEY_FILE), на сайте должен лежать файл
https://<сайт>/<ключ>.txt с этим ключом (другой адрес — INDEXNOW_KEY_LOCATION).
Google: официально Indexing API предназначен для вакансий (JobPosting) и трансляций (BroadcastEvent);
для обычных страниц работает неофициально и без гарантий. Лимит по умолчанию 200 в сутки.
"""
import sys, os, re, json, datetime, argparse
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C
from common import load_env

YA_BASE = "https://api.webmaster.yandex.net/v4"


def STATE():
    return C.state_path("pushed.json")


def _get(url):
    r = requests.get(url, headers={"User-Agent": C.user_agent()}, timeout=30)
    r.raise_for_status()
    return r.text


def sitemap():
    """URL из sitemap.xml (если там индекс sitemapindex — раскрывает дочерние карты)."""
    txt = _get(C.sitemap_url())
    kids = re.findall(r"<loc>([^<]+)</loc>", txt) if "<sitemapindex" in txt else []
    res = dict(re.findall(r"<loc>([^<]+)</loc>(?:\s*<lastmod>([^<]*)</lastmod>)?", txt)) if not kids else {}
    for k in kids:
        res.update(dict(re.findall(r"<loc>([^<]+)</loc>(?:\s*<lastmod>([^<]*)</lastmod>)?", _get(k))))
    return res


def load_state():
    if os.path.exists(STATE()):
        return json.load(open(STATE(), encoding="utf-8"))
    return {"urls": {}, "google": {}}


def save_state(st):
    json.dump(st, open(STATE(), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)


def indexnow_key():
    key = C.cfg("INDEXNOW_KEY")
    if not key:
        kf = C.cfg("INDEXNOW_KEY_FILE")
        if kf and os.path.exists(os.path.expanduser(kf)):
            key = open(os.path.expanduser(kf)).read().strip()
    if not key:
        raise SystemExit("Не задан ключ IndexNow: INDEXNOW_KEY или INDEXNOW_KEY_FILE (см. .env.example)")
    return key


def _indexnow_body(urls):
    key = indexnow_key()
    loc = C.cfg("INDEXNOW_KEY_LOCATION", "%s/%s.txt" % (C.site_url(), key))
    return {"host": C.host(), "key": key, "keyLocation": loc, "urlList": urls}


def indexnow(urls):
    body = _indexnow_body(urls)
    r = requests.post("https://api.indexnow.org/IndexNow", json=body, headers={"User-Agent": C.user_agent()}, timeout=30)
    return r.status_code  # 200/202 — принято; 422/403 — ключ не подтверждён


def is_priority(u):
    """Статьи раздела PRIORITY_PREFIX (по умолчанию /blog/) идут первыми; сама страница раздела — нет."""
    pref = C.cfg("PRIORITY_PREFIX", "/blog/")
    sec = C.site_url() + pref
    return u.startswith(sec) and u.rstrip("/") != sec.rstrip("/")


def yandex_recrawl(cur, forced=None, dry=False, direct_done=None):
    """Принудительный переобход в Яндекс.Вебмастере по API (квота на хост — из API, обычно порядка сотни в сутки).
    Берёт очередь переобхода из API: страница считается отправленной, если задача добавлена после её lastmod.
    Всё остальное из sitemap (приоритетный раздел первым) уходит в очередь, пока есть квота.
    Возвращает (отправлено, не отправлено, причина)."""
    e = load_env()
    tok = e.get("YANDEX_WEBMASTER_TOKEN")
    if not tok:
        return [], [], "нет YANDEX_WEBMASTER_TOKEN"
    H = {"Authorization": "OAuth " + tok}
    margin = C.cfg_int("YANDEX_MARGIN", 10)  # запас квоты под ручные запросы
    try:
        uid = requests.get(YA_BASE + "/user", headers=H, timeout=20).json()["user_id"]
        base = "%s/user/%s/hosts/%s/recrawl" % (YA_BASE, uid, C.yandex_host_id())
        left = requests.get(base + "/quota", headers=H, timeout=20).json()["quota_remainder"]
        if forced:
            todo = list(forced)
        else:
            qr = requests.get(base + "/queue", headers=H, params={"limit": 100}, timeout=30)
            if qr.status_code != 200:
                return [], [], "очередь переобхода: HTTP %s %s" % (qr.status_code, qr.text[:80])
            q = qr.json().get("tasks", [])
            last = {}
            for t in q:
                if t.get("state") in ("DONE", "IN_PROGRESS", "ADDED"):
                    last[t["url"]] = max(last.get(t["url"], ""), t["added_time"])
            def covered(u, lm):
                a = last.get(u)
                if not a:
                    return False
                if not lm:
                    return True
                try:  # lastmod без времени (YYYY-MM-DD) = конец того дня по МСК
                    lmd = datetime.datetime.fromisoformat(lm if "T" in lm else lm + "T23:59:59+03:00")
                    return datetime.datetime.fromisoformat(a) >= lmd
                except ValueError:
                    return True
            direct_done = direct_done or {}
            todo = [u for u, lm in cur.items() if not covered(u, lm) and direct_done.get(u) != lm]
            todo.sort(key=lambda u: (0 if is_priority(u) else 1, cur[u]))
        sent, skipped, api_down = [], [], 0
        for u in todo:
            if left <= margin and not forced:
                skipped.append(u)
                continue
            if api_down:
                skipped.append(u)
                continue
            r = type("R", (), {"status_code": 202})() if dry else requests.post(base + "/queue", headers=H, json={"url": u}, timeout=60)
            if r.status_code in (200, 202):
                sent.append(u)
                left -= 1
            else:
                skipped.append(u)
                if r.status_code in (429, 500, 502, 503, 504):
                    api_down = r.status_code  # API Вебмастера бывает недоступно подолгу: остальные не мучаем
        return sent, skipped, ("API Вебмастера отвечает %s" % api_down) if api_down else ""
    except Exception as ex:
        return [], [], "ошибка: " + str(ex)[:100]


def yandex_direct(urls):
    """IndexNow напрямую в Яндекс (api.indexnow.org пересылает не всегда). 200/202 — принято."""
    body = _indexnow_body(urls)
    r = requests.post("https://yandex.com/indexnow", json=body, headers={"User-Agent": C.user_agent()}, timeout=30)
    return r.status_code


def google_token():
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
    e = load_env()
    info = {"type": "service_account", "client_email": e["GSC_CLIENT_EMAIL"], "client_id": e["GSC_CLIENT_ID"],
            "project_id": e["GSC_PROJECT_ID"], "private_key": e["GSC_PRIVATE_KEY"].replace("\\n", "\n"),
            "token_uri": "https://oauth2.googleapis.com/token"}
    c = service_account.Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/indexing"])
    c.refresh(Request())
    return {"Authorization": "Bearer " + c.token}


def google(urls, st):
    cap = C.cfg_int("GOOGLE_DAILY_CAP", 150)  # из 200: запас под ручные запросы
    today = datetime.date.today().isoformat()
    used = st["google"].get(today, 0)
    h = google_token()
    res = {}
    for u in urls:
        if used >= cap:
            res[u] = "лимит"
            continue
        r = requests.post("https://indexing.googleapis.com/v3/urlNotifications:publish",
                          json={"url": u, "type": "URL_UPDATED"}, headers=h, timeout=30)
        res[u] = r.status_code
        if r.status_code == 200:
            used += 1
        elif r.status_code == 429:
            break
    st["google"] = {today: used}
    return res


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Отправка новых/изменённых страниц из sitemap в IndexNow, Google Indexing API и Яндекс.Вебмастер.")
    ap.add_argument("--dry", action="store_true", help="показать, что ушло бы, ничего не отправлять")
    ap.add_argument("--baseline", action="store_true", help="записать текущий sitemap как «уже отправлено» (без отправки)")
    ap.add_argument("--url", nargs="+", metavar="URL", help="отправить указанные адреса принудительно")
    return ap.parse_args(argv)


def main():
    a = parse_args()
    dry, base = a.dry, a.baseline
    st = load_state()
    cur = sitemap()
    if base:
        st["urls"] = cur
        save_state(st)
        print("baseline: записано %d URL" % len(cur))
        return
    if a.url:
        urls = [x for x in a.url if x.startswith("http")]
    else:
        urls = [u for u, lm in cur.items() if st["urls"].get(u) != lm]
    if not urls:
        print("нечего отправлять в IndexNow/Google")
        if not a.url:
            yandex_step(dry)
        return
    print("к отправке (%d):" % len(urls))
    for u in urls:
        print("  ", u)
    if dry:
        yandex_step(True)
        return
    try:
        code = indexnow(urls)
        print("IndexNow:", code)
        g = google(urls, st)
        ok = [u for u, c in g.items() if c == 200]
        print("Google: %d из %d принято; не принято: %s" % (len(ok), len(urls), {u: c for u, c in g.items() if c != 200} or "—"))
        if code in (200, 202):
            for u in urls:
                if u in cur:
                    st["urls"][u] = cur[u]
        save_state(st)
    finally:
        yandex_step(forced=urls if a.url else None)


def yandex_step(dry=False, forced=None):
    cur = sitemap()
    st = load_state()
    dd = st.setdefault("yandex_direct", {})
    sent, skipped, why = yandex_recrawl(cur, forced, dry, dd)
    print("Яндекс переобход (API Вебмастера): отправлено %d; не отправлено %d%s" % (len(sent), len(skipped), (" (%s)" % why) if why else ""))
    for u in sent:
        print("   +", u)
    if skipped and not dry:  # запасной путь: IndexNow напрямую в Яндекс
        for i in range(0, len(skipped), 100):
            chunk = skipped[i:i + 100]
            code = yandex_direct(chunk)
            print("Яндекс IndexNow напрямую: %d URL -> %s" % (len(chunk), code))
            if code in (200, 202):
                for u in chunk:
                    if u in cur:
                        dd[u] = cur[u]
        save_state(st)
    elif skipped:
        print("Яндекс: сухой прогон, ушло бы напрямую:", len(skipped))


if __name__ == "__main__":
    main()
