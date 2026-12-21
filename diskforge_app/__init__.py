"""DiskForge – virtuální mechanika a vypalování obrazů disků pro Linux."""


def _merge_extra_translations():
    """Doplní anglický katalog o texty z verze 2.1 (existující překlady se nepřepisují)."""
    from . import i18n_en
    from .i18n_en_21 import EXTRA
    for k, v in EXTRA.items():
        i18n_en.MESSAGES.setdefault(k, v)


_merge_extra_translations()
