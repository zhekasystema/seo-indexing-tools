<div align="center">

# SEO Indexing Tools

**Отправка страниц сайта в поисковики: IndexNow, Google Indexing API, очереди переобхода Яндекса и Search Console.**<br>
**Push your site's pages to search engines: IndexNow, Google Indexing API, Yandex and Search Console recrawl queues.**

![Python 3](https://img.shields.io/badge/Python-3-blue?logo=python)
![IndexNow](https://img.shields.io/badge/IndexNow-Yandex%20%7C%20Bing-green)
![Google](https://img.shields.io/badge/Google-Indexing%20API%20%2B%20Search%20Console-4285F4?logo=google)
![Yandex](https://img.shields.io/badge/Yandex-Webmaster%20API-red)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

[Русский](#русский) · [English](#english)

</div>

---

## Русский

Небольшие Python-скрипты для владельца сайта: следят за `sitemap.xml` и отправляют в поисковики только новые и изменённые страницы. Без фреймворков и баз данных: состояние хранится в JSON-файлах в папке `state/`. Запускаются вручную или по cron.

### Что умеет

| Скрипт | Что делает | Пишет во внешние сервисы? |
|---|---|---|
| `push_index.py` | Сравнивает `sitemap.xml` (и `sitemapindex`) с прошлым запуском по `lastmod`. Новые и изменённые адреса отправляет в **IndexNow** (Яндекс, Bing и др.) и **Google Indexing API**, затем ставит их в очередь **переобхода Яндекс.Вебмастера через API** (с запасом квоты). Что не влезло в квоту Яндекса, уходит в Яндекс напрямую по IndexNow. | Да |
| `ya_reindex.py` | Готовит список на сегодня для **ручной формы «Переобход страниц»** в Яндекс.Вебмастере (10 адресов в сутки). Учитывает уже отправленное, предлагает повтор для страниц, которых через 4 суток нет в поиске (не больше 3 раз). | Нет, только GET к API Вебмастера |
| `indexing_queue.py` | Ведёт очередь кнопки **«Запросить индексирование»** в Google Search Console (12 адресов в день): `next` — список, `mark` — отметить результат, `status` — сводка. Кандидатов берёт из `inspection.json`, который копит `daily.py`. | Нет, кнопку нажимает человек |
| `daily.py` | Ежедневная сводка: HTTP-проверки ключевых страниц и редиректов, клики и показы из Search Console за 7 и 28 дней, **URL Inspection** по страницам из sitemap, сводка Яндекс.Вебмастера. Пишет отчёт `state/runs/ГГГГ-ММ-ДД.md` и строку в `state/history.csv`. По умолчанию в конце запускает `push_index.py`; `--no-push` отключает. | Только через `push_index.py` |

Режим `push_index.py --dry` показывает, что ушло бы, и ничего не отправляет. `--baseline` помечает текущий sitemap как «уже отправленный»; это полезно при первом запуске на большом сайте.

### Установка

```bash
git clone https://github.com/zhekasystema/seo-indexing-tools.git
cd seo-indexing-tools
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # и заполнить
```

Зависимости: `requests` и `google-auth`. Проверено на Python 3.14.

### Настройка

Все настройки лежат в `.env` рядом со скриптами (другой путь задаёт `ENV_FILE`). Переменные окружения важнее `.env`. Полный список с комментариями смотрите в [`.env.example`](.env.example). Главное:

- `SITE_URL=https://example.com` — адрес сайта. Из него по умолчанию выводятся sitemap (`/sitemap.xml`), хост для IndexNow, идентификатор хоста Вебмастера (`https:example.com:443`) и ресурс Search Console (`https://example.com/`; для доменного ресурса задайте `GSC_SITE_URL=sc-domain:example.com`).
- `STATE_DIR` — папка для файлов состояния, по умолчанию `state/`. Она в `.gitignore`.
- **IndexNow:** `INDEXNOW_KEY` (или `INDEXNOW_KEY_FILE`). Сгенерируйте ключ, например `openssl rand -hex 16`, и выложите на сайт файл `https://example.com/<ключ>.txt`, внутри которого записан этот же ключ.
- **Google:** сервисный аккаунт Google Cloud с включёнными Indexing API и Search Console API, добавленный в Search Console как владелец ресурса. В `.env` нужны поля из его JSON: `GSC_CLIENT_EMAIL`, `GSC_CLIENT_ID`, `GSC_PROJECT_ID`, `GSC_PRIVATE_KEY` (переносы строк как `\n`).
- **Яндекс:** `YANDEX_WEBMASTER_TOKEN` — OAuth-токен с доступом к API Вебмастера.
- Приоритеты: `PRIORITY_PREFIX` (раздел, статьи которого идут первыми в очередях Яндекса, по умолчанию `/blog/`), `PRIORITY_PATHS` (первые кандидаты для «Запросить индексирование»), `YA_SKIP_PATHS` (что не предлагать в ручной переобход).
- Лимиты: `GOOGLE_DAILY_CAP=150`, `YANDEX_MARGIN=10`, `YA_MANUAL_LIMIT=10`, `INDEXING_PER_DAY=12`.

Если какой-то сервис не настроен, его шаг пропускается или выдаёт понятную ошибку. Остальное работает.

### Запуск

```bash
.venv/bin/python push_index.py --dry        # что ушло бы
.venv/bin/python push_index.py --baseline   # первый запуск на большом сайте
.venv/bin/python push_index.py              # отправить новые/изменённые
.venv/bin/python push_index.py --url https://example.com/page/   # принудительно

.venv/bin/python ya_reindex.py next         # список для ручной формы Яндекса
.venv/bin/python ya_reindex.py next --sent-file sent.txt   # если API Вебмастера недоступно:
                                            # текст страницы «Переобход страниц», сохранённый в файл

.venv/bin/python daily.py --inspect 60      # сводка + URL Inspection + push_index
.venv/bin/python indexing_queue.py next     # 12 адресов для кнопки в GSC
.venv/bin/python indexing_queue.py mark https://example.com/page/ ok   # ok | no_button | error | quota
```

### Cron

```cron
# каждый день в 7:10: сводка, URL Inspection и отправка изменённых страниц
10 7 * * * cd ~/seo-indexing-tools && .venv/bin/python daily.py >> state/cron.log 2>&1
# или только отправка, каждые 3 часа
0 */3 * * * cd ~/seo-indexing-tools && .venv/bin/python push_index.py >> state/cron.log 2>&1
```

### Ограничения и честные оговорки

- **Google Indexing API официально предназначен только для страниц с вакансиями (`JobPosting`) и трансляциями (`BroadcastEvent`).** Для обычных страниц он принимает запросы, но Google ничего не обещает: ни индексации, ни сохранения такого поведения в будущем. Квота по умолчанию 200 запросов в сутки; скрипт тратит не больше `GOOGLE_DAILY_CAP`, остаток оставлен под ручные запросы.
- **«Запросить индексирование» в Search Console не имеет API.** `indexing_queue.py` только готовит список, нажимать кнопку нужно в браузере. У Google есть суточный лимит на эту кнопку, отсюда 12 адресов в день.
- **Ручная форма переобхода в Яндексе** ограничена 10 адресами в сутки. `ya_reindex.py` только читает API и печатает список. Отправка через API (`push_index.py`) расходует отдельную квоту, её остаток берётся из API.
- IndexNow — это уведомление, а не гарантия обхода. Ключ IndexNow публичный по природе протокола: он лежит файлом на сайте.
- Время `lastmod` без часового пояса считается московским (UTC+3).
- Сайт должен отдавать корректный `sitemap.xml` с `lastmod`. Без `lastmod` изменения страниц не отслеживаются.

### Лицензия

[MIT](LICENSE)

---

## English

Small Python scripts for site owners. They watch `sitemap.xml` and push only new and changed pages to search engines. No frameworks or databases: state is kept in JSON files in `state/`. Run them by hand or from cron. Script output and comments are in Russian.

### What it does

| Script | What it does | Writes to external services? |
|---|---|---|
| `push_index.py` | Diffs `sitemap.xml` (and `sitemapindex`) against the previous run by `lastmod`. Sends new and changed URLs to **IndexNow** (Yandex, Bing, etc.) and the **Google Indexing API**, then queues them for **Yandex Webmaster recrawl via API**, keeping a quota margin. URLs that do not fit into the Yandex quota go to Yandex directly via IndexNow. | Yes |
| `ya_reindex.py` | Builds today's list for the **manual "Page recrawl" form** in Yandex Webmaster (10 URLs/day). Accounts for what was already sent and re-suggests pages that are still not in search after 4 days (max 3 times). | No, GET requests to the Webmaster API only |
| `indexing_queue.py` | Keeps a queue for the **"Request indexing"** button in Google Search Console (12 URLs/day): `next`, `mark`, `status`. Candidates come from `inspection.json`, which `daily.py` builds up. | No, a human clicks the button |
| `daily.py` | Daily report: HTTP checks of key pages and redirects, Search Console clicks and impressions for 7 and 28 days, **URL Inspection** of sitemap pages, Yandex Webmaster summary. Writes `state/runs/YYYY-MM-DD.md` and a row to `state/history.csv`. Runs `push_index.py` at the end unless `--no-push` is given. | Only via `push_index.py` |

`push_index.py --dry` shows what would be sent and sends nothing. `--baseline` marks the current sitemap as already sent, which helps on the first run on a large site.

### Install

```bash
git clone https://github.com/zhekasystema/seo-indexing-tools.git
cd seo-indexing-tools
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # then fill it in
```

Dependencies: `requests` and `google-auth`. Tested on Python 3.14.

### Configuration

All settings live in `.env` next to the scripts (`ENV_FILE` points to another path). Environment variables override `.env`. See [`.env.example`](.env.example) for the full commented list. Key settings:

- `SITE_URL=https://example.com`. The sitemap URL, IndexNow host, Yandex Webmaster host id (`https:example.com:443`) and Search Console property (`https://example.com/`, or set `GSC_SITE_URL=sc-domain:example.com`) are derived from it by default.
- `STATE_DIR`: folder for state files, `state/` by default (git-ignored).
- **IndexNow:** `INDEXNOW_KEY` (or `INDEXNOW_KEY_FILE`). Generate a key, e.g. `openssl rand -hex 16`, and publish it as `https://example.com/<key>.txt`.
- **Google:** a Google Cloud service account with the Indexing API and Search Console API enabled, added as an owner of the Search Console property. Put the fields from its JSON into `.env`: `GSC_CLIENT_EMAIL`, `GSC_CLIENT_ID`, `GSC_PROJECT_ID`, `GSC_PRIVATE_KEY` (newlines as `\n`).
- **Yandex:** `YANDEX_WEBMASTER_TOKEN`, an OAuth token with Webmaster API access.
- Priorities: `PRIORITY_PREFIX`, `PRIORITY_PATHS`, `YA_SKIP_PATHS`. Limits: `GOOGLE_DAILY_CAP=150`, `YANDEX_MARGIN=10`, `YA_MANUAL_LIMIT=10`, `INDEXING_PER_DAY=12`.

If a service is not configured, its step is skipped or fails with a clear message. Everything else keeps working.

### Usage and cron

See the commands and the cron example in the Russian section above. They are the same.

### Limitations

- **The Google Indexing API is officially only for job posting (`JobPosting`) and livestream (`BroadcastEvent`) pages.** It accepts other URLs, but Google promises nothing: neither indexing nor that this behaviour will continue. The default quota is 200 requests/day; the script uses at most `GOOGLE_DAILY_CAP` and leaves the rest for manual requests.
- **"Request indexing" in Search Console has no API.** `indexing_queue.py` only prepares the list.
- **The manual Yandex recrawl form** is limited to 10 URLs/day. `ya_reindex.py` is read-only. Recrawl via API in `push_index.py` uses a separate quota, read from the API.
- IndexNow is a notification, not a crawl guarantee. The IndexNow key is public by design.
- `lastmod` dates without a timezone are treated as Moscow time (UTC+3).
- Change detection relies on `lastmod` in the sitemap.

### License

[MIT](LICENSE)
