#!/usr/bin/env python3
"""Každý český text volaný přes tr() musí mít anglický překlad se stejnými {zástupnými} znaky."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from extract_tr import literals  # noqa: E402
from diskforge_app.i18n_en import MESSAGES  # noqa: E402

ph = lambda s: sorted(re.findall(r"\{\w+\}", s))  # noqa: E731
bad = 0
lit = literals()
for k in lit:
    if k not in MESSAGES:
        print("CHYBÍ překlad:", k, "(", lit[k], ")")
        bad += 1
    elif ph(k) != ph(MESSAGES[k]):
        print("ZÁSTUPNÉ ZNAKY nesedí:", k, "->", MESSAGES[k])
        bad += 1
for k in ("Tmavý", "Světlý", "Mušle"):
    if k not in MESSAGES:
        print("CHYBÍ", k)
        bad += 1
unused = [k for k in MESSAGES if k not in lit and k not in ("Tmavý", "Světlý", "Mušle")]
print(f"přeloženo {len(lit)} textů, nepoužitých v katalogu: {len(unused)}")
for k in unused:
    print("  nepoužito:", k)
print("i18n OK" if not bad else f"i18n CHYBY: {bad}")
sys.exit(1 if bad else 0)
