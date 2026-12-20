"""Lokalizace DiskForge (čeština / angličtina).

Zdrojové texty v kódu jsou české; tr() je pro angličtinu přeloží podle katalogu i18n_en.py.
Jazyk se určí jednou při spuštění:
  1. proměnná DISKFORGE_LANG (cs/en),
  2. volba "language" v nastavení (auto/cs/en),
  3. jazyk systému (LANGUAGE, LC_ALL, LC_MESSAGES, LANG) – čeština a slovenština => cs, jinak en.
Změna jazyka se projeví po restartu aplikace.
"""
import json
import os

LANGUAGES = {"auto": None, "cs": "Čeština", "en": "English"}


def system_language():
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(var, "").split(":")[0].strip()
        if v and v not in ("C", "POSIX") and not v.startswith("C."):
            return "cs" if v.lower().startswith(("cs", "sk")) else "en"
    return "en"


def _config_language():
    home = os.path.expanduser("~")
    path = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.join(home, ".config")),
                        "diskforge", "nastaveni.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("language", "auto")
    except (OSError, ValueError, AttributeError):
        return "auto"


def detect():
    env = os.environ.get("DISKFORGE_LANG", "").strip().lower()
    if env in ("cs", "en"):
        return env
    conf = _config_language()
    if conf in ("cs", "en"):
        return conf
    return system_language()


LANG = detect()
_MESSAGES = {}


def set_language(code):
    """Přepne jazyk (používají testy; UI vytvořené dříve se nepřeloží)."""
    global LANG, _MESSAGES
    LANG = code if code in ("cs", "en") else system_language()
    if LANG == "en":
        from .i18n_en import MESSAGES
        _MESSAGES = MESSAGES
    else:
        _MESSAGES = {}


def tr(text):
    """Přeloží český zdrojový text do aktuálního jazyka (chybějící překlad = původní text)."""
    if not _MESSAGES:
        return text
    return _MESSAGES.get(text, text)


def plural_word(n, one, few, many):
    """cs: 1 chyba / 2 chyby / 5 chyb; en: 1 error / 2 errors (parametr 'few' se ignoruje)."""
    n = abs(int(n))
    if LANG == "en":
        return one if n == 1 else many
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def number(n):
    return f"{n:,}".replace(",", "\u00a0") if LANG == "cs" else f"{n:,}"


set_language(LANG)
