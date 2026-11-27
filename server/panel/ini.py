"""Scrittura dei file ini di Unreal (Game.ini, Engine.ini) generati dal pannello."""
from __future__ import annotations

import os

HEADER = "; Generato dal pannello SandLAN a ogni avvio del server: le modifiche a mano vanno perse.\n"


def render(sections: dict[str, dict[str, object]]) -> str:
    out = [HEADER]
    for name, keys in sections.items():
        if not keys:
            continue
        out.append(f"\n[{name}]\n")
        for k, v in keys.items():
            if isinstance(v, (list, tuple)):        # array: +Chiave=valore per elemento
                for item in v:
                    out.append(f"+{k}={item}\n")
            else:
                out.append(f"{k}={v}\n")
    return "".join(out)


def write(path: str, sections: dict[str, dict[str, object]]):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(render(sections))
    os.replace(tmp, path)
