#!/usr/bin/env python3
"""Riga di comando per server/panel/ue4pkg.py (pacchetti UE 4.25 e pak v9).

    python3 tools/uasset.py dump  FILE.uasset
    python3 tools/uasset.py check FILE.uasset
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server", "panel"))
import ue4pkg  # noqa: E402

if __name__ == "__main__":
    ue4pkg.main(sys.argv[1:])
