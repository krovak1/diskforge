"""Vypíše všechny české literály volané přes tr() (pro kontrolu anglického překladu)."""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def literals():
    found = {}
    files = [os.path.join(ROOT, "diskforge.py")]
    for d, _s, fs in os.walk(os.path.join(ROOT, "diskforge_app")):
        files += [os.path.join(d, f) for f in fs if f.endswith(".py") and f != "i18n_en.py"]
    for path in sorted(files):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr" and n.args:
                a = n.args[0]
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    found.setdefault(a.value, os.path.relpath(path, ROOT))
    return found


if __name__ == "__main__":
    for k in literals():
        print(k)
