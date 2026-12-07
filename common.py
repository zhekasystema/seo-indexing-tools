"""Общие настройки: .env + переменные окружения (окружение важнее .env).

Файл .env ищется рядом со скриптами; другой путь — переменная ENV_FILE.
Если .env нет, используются только переменные окружения.
"""
import os
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))


def _env_path():
    return os.environ.get("ENV_FILE") or os.path.join(HERE, ".env")


def load_env():
    env = {}
    path = _env_path()
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    env.update(os.environ)
    return env


def cfg(name, default=""):
    """Значение настройки; пустая строка считается «не задано»."""
    v = load_env().get(name, "")
    return v if v != "" else default


def cfg_int(name, default):
    return int(cfg(name, str(default)))


def cfg_list(name, default=()):
    """Список через запятую."""
    v = cfg(name, "")
    return [x.strip() for x in v.split(",") if x.strip()] if v else list(default)


def site_url():
    """Адрес сайта без слеша на конце, например https://example.com."""
    u = cfg("SITE_URL")
    if not u:
        raise SystemExit("Не задан SITE_URL (см. .env.example)")
    return u.rstrip("/")


def host():
    return urllib.parse.urlsplit(site_url()).hostname


def sitemap_url():
    return cfg("SITEMAP_URL", site_url() + "/sitemap.xml")


def state_dir():
    """Папка для файлов состояния (по умолчанию state/ рядом со скриптами). Создаётся при необходимости."""
    d = cfg("STATE_DIR", os.path.join(HERE, "state"))
    d = os.path.abspath(os.path.expanduser(d))
    os.makedirs(d, exist_ok=True)
    return d


def state_path(name):
    return os.path.join(state_dir(), name)


def user_agent():
    return cfg("USER_AGENT", "Mozilla/5.0 (compatible; seo-indexing-tools/1.0)")


def yandex_host_id():
    """Идентификатор хоста в API Вебмастера: https:example.com:443 (или http:example.com:80)."""
    v = cfg("YANDEX_HOST_ID")
    if v:
        return v
    p = urllib.parse.urlsplit(site_url())
    port = p.port or (443 if p.scheme == "https" else 80)
    return "%s:%s:%d" % (p.scheme, p.hostname, port)


def gsc_site():
    """Ресурс в Search Console: https://example.com/ или sc-domain:example.com."""
    return cfg("GSC_SITE_URL", site_url() + "/")
