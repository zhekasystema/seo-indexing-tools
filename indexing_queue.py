"""Очередь «Запросить индексирование» в Google Search Console — INDEXING_PER_DAY (по умолчанию 12) URL в день.
Кнопка в интерфейсе GSC (в браузере), не API: скрипт только ведёт список и журнал.

  python3 indexing_queue.py next              — список на сегодня (создаёт, если ещё нет)
  python3 indexing_queue.py mark URL RESULT   — RESULT: ok | no_button | error | quota
  python3 indexing_queue.py status            — сводка

Кандидаты — из STATE_DIR/inspection.json (копит daily.py): сначала страницы из PRIORITY_PATHS,
потом «URL is unknown to Google», «Discovered», «Crawled - currently not indexed». Проиндексированные не берутся.
URL с результатом ok повторно не берутся 30 дней; error — не берутся, пока человек не разберёт.
Журнал: STATE_DIR/indexing.json.
"""
import sys, os, json, datetime, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C

TODAY = datetime.date.today().isoformat()
PRIORITY = {"URL is unknown to Google": 1, "Discovered - currently not indexed": 2, "Crawled - currently not indexed": 3}


def LOG():
    return C.state_path("indexing.json")


def load():
    return json.load(open(LOG(), encoding="utf-8")) if os.path.exists(LOG()) else {"days": {}, "urls": {}}


def save(db):
    json.dump(db, open(LOG(), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def pick(db):
    INSP = C.state_path("inspection.json")
    D = C.site_url()
    PRIORITY_PATHS = C.cfg_list("PRIORITY_PATHS")
    per_day = C.cfg_int("INDEXING_PER_DAY", 12)
    insp = json.load(open(INSP, encoding="utf-8")) if os.path.exists(INSP) else {}
    cutoff = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    cand = []
    for u, v in insp.items():
        cov = v.get("coverage")
        if cov not in PRIORITY and u.replace(D, "") not in PRIORITY_PATHS:
            continue
        if cov == "Submitted and indexed" and u.replace(D, "") not in PRIORITY_PATHS:
            continue
        h = db["urls"].get(u, {})
        if h.get("result") == "error" or (h.get("result") == "ok" and h.get("date", "") > cutoff):
            continue
        p = u.replace(D, "")
        rank = -1 if p in PRIORITY_PATHS and (cov or "") != "Submitted and indexed" else PRIORITY.get(cov, 9)
        cand.append((rank, PRIORITY_PATHS.index(p) if p in PRIORITY_PATHS else 99, v.get("lastCrawl") or "", u))
    return [c[-1] for c in sorted(cand)[:per_day]]


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Очередь ручного «Запросить индексирование» в Google Search Console.")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("next", help="список на сегодня (создаёт, если ещё нет)")
    m = sub.add_parser("mark", help="отметить результат по адресу")
    m.add_argument("url")
    m.add_argument("result", choices=["ok", "no_button", "error", "quota"])
    sub.add_parser("status", help="сводка")
    a = ap.parse_args(argv)
    a.cmd = a.cmd or "next"
    return a


def main():
    a = parse_args()
    cmd = a.cmd
    db = load()
    if cmd == "next":
        day = db["days"].get(TODAY)
        if day is None:
            day = db["days"][TODAY] = {u: None for u in pick(db)}
            save(db)
        if any(r == "quota" for r in day.values()):
            print("QUOTA: квота на сегодня исчерпана — больше не отправлять"); return
        todo = [u for u, r in day.items() if r is None]
        print(f"Сегодня {TODAY}: в списке {len(day)}, осталось {len(todo)}")
        for u in todo:
            print(u)
        if not day:
            print("EMPTY: кандидатов нет")
    elif cmd == "mark":
        u, res = a.url, a.result
        day = db["days"].setdefault(TODAY, {})
        day[u] = res
        if res != "quota":
            db["urls"][u] = {"date": TODAY, "result": res}
        save(db); print("marked", u, res)
    elif cmd == "status":
        done = sum(1 for v in db["urls"].values() if v["result"] == "ok")
        print(f"Всего принято: {done}; сегодня: {db['days'].get(TODAY)}")
        print(f"Ждут разбора (error): {[u for u, v in db['urls'].items() if v['result'] == 'error']}")


if __name__ == "__main__":
    main()
