"""Очередь ручного переобхода в Яндекс.Вебмастере (форма «Переобход страниц», лимит YA_MANUAL_LIMIT, по умолчанию 10 в сутки).

  python3 ya_reindex.py next                    — до 10 адресов на сегодня (с учётом уже отправленных сегодня)
  python3 ya_reindex.py next --sent-file F      — список отправленных брать из текста страницы переобхода (если API недоступно)

Только чтение (API Вебмастера, GET). Отправку делает человек/агент через форму в браузере.
Кандидаты: 1) страница ни разу не отправлялась или изменилась после отправки (статьи раздела PRIORITY_PREFIX первыми, новые выше);
2) отправлена ≥ 4 суток назад, но в поиске Яндекса её нет (не больше 3 отправок на адрес).
Не предлагаются адреса, содержащие любую из строк YA_SKIP_PATHS (юр-страницы, noindex-страницы и т. п.).
"""
import sys, os, re, datetime, argparse
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import requests
import common as C
from common import load_env
import push_index as P

MSK = datetime.timezone(datetime.timedelta(hours=3))


def parse_dt(s):
    d = datetime.datetime.fromisoformat(s if "T" in s else s + "T23:59:59+03:00")
    return d if d.tzinfo else d.replace(tzinfo=MSK)


def api():
    e = load_env()
    H = {"Authorization": "OAuth " + e["YANDEX_WEBMASTER_TOKEN"]}
    uid = requests.get(P.YA_BASE + "/user", headers=H, timeout=20).json()["user_id"]
    return H, "%s/user/%s/hosts/%s" % (P.YA_BASE, uid, C.yandex_host_id())


def sent_from_api(H, base):
    out, off = [], 0
    while True:
        r = requests.get(base + "/recrawl/queue", headers=H, params={"limit": 100, "offset": off}, timeout=40)
        if r.status_code != 200:
            raise RuntimeError("очередь переобхода HTTP %s" % r.status_code)
        j = r.json(); t = j.get("tasks", [])
        out += [(x["url"], parse_dt(x["added_time"])) for x in t if x.get("state") != "FAILED"]
        off += len(t)
        if not t or off >= j.get("count", 0):
            return out


def sent_from_file(path):
    txt = open(path, encoding="utf-8").read()
    out = []
    pat = r"(" + re.escape(C.site_url()) + r"/\S*?)\s+(?:\S.*?\s+)?(\d\d)\.(\d\d)\.(\d{4})\s+(\d{1,2}):(\d\d)"
    for m in re.finditer(pat, txt):
        u, dd, mm, yy, hh, mi = m.groups()
        out.append((u, datetime.datetime(int(yy), int(mm), int(dd), int(hh), int(mi), tzinfo=MSK)))
    return out


def in_search(H, base):
    r = requests.get(base + "/search-urls/in-search/samples", headers=H, params={"limit": 100}, timeout=40)
    if r.status_code != 200:
        return None
    return {x["url"] for x in r.json().get("samples", [])}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Список адресов на сегодня для ручной формы переобхода в Яндекс.Вебмастере (только чтение).")
    ap.add_argument("cmd", nargs="?", default="next", choices=["next"], help="next — список на сегодня")
    ap.add_argument("--sent-file", metavar="F", help="текст страницы «Переобход страниц», сохранённый в файл (если API недоступно)")
    return ap.parse_args(argv)


def main():
    a = parse_args()
    limit = C.cfg_int("YA_MANUAL_LIMIT", 10)
    skip = C.cfg_list("YA_SKIP_PATHS")
    cur = P.sitemap()
    now = datetime.datetime.now(MSK)
    H = base = None
    if C.cfg("YANDEX_WEBMASTER_TOKEN"):
        try:
            H, base = api()
        except Exception as ex:
            print("API Вебмастера недоступно:", str(ex)[:80])
    else:
        print("API Вебмастера: нет YANDEX_WEBMASTER_TOKEN")
    sent = []
    if a.sent_file:
        sent = sent_from_file(a.sent_file)
    elif H:
        try:
            sent = sent_from_api(H, base)
        except Exception as ex:
            print("очередь переобхода не прочитана:", str(ex)[:80])
            print("ПОВТОРИ с --sent-file: сохрани текст страницы переобхода в файл")
            return
    else:
        print("ПОВТОРИ с --sent-file: сохрани текст страницы переобхода в файл")
        return
    today = sum(1 for _, d in sent if d.astimezone(MSK).date() == now.date())
    left = max(limit - today, 0)
    last, cnt = {}, {}
    for u, d in sent:
        last[u] = max(last.get(u, d), d); cnt[u] = cnt.get(u, 0) + 1
    ins = in_search(H, base) if H else None
    print("ОТПРАВЛЕНО СЕГОДНЯ %d, КВОТА %d" % (today, left))
    if ins is None:
        print("в поиске: данных нет (отчёт недоступен), повторные отправки не предлагаются")
    art = re.escape(C.site_url() + C.cfg("PRIORITY_PREFIX", "/blog/")) + r"[^/]+/$"
    cand = []
    for u, lm in cur.items():
        if any(s in u for s in skip):
            continue
        is_art = bool(re.match(art, u))
        if u not in last or (lm and last[u] < parse_dt(lm)):
            cand.append((0, 0 if is_art else 1, -(parse_dt(lm).timestamp() if lm else 0), u, "новая или изменена после отправки"))
        elif ins is not None and u not in ins and (now - last[u]).days >= 4 and cnt[u] < 3:
            cand.append((1, 0 if is_art else 1, last[u].timestamp(), u, "отправлена %s, в поиске нет" % last[u].astimezone(MSK).strftime("%d.%m")))
    cand.sort()
    pick = cand[:left]
    if not pick:
        print("EMPTY" if left else "QUOTA 0: лимит на сегодня исчерпан")
        return
    for c in pick:
        print("%s | %s" % (c[3], c[4]))
    print("ВСЕГО кандидатов %d, к отправке %d" % (len(cand), len(pick)))


if __name__ == "__main__":
    main()
