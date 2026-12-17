#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
"""Espera a VM de teste mostrar o menu de texto do OpenCore (ou mudar de estado).

Uso: VM_LOCAL=1 VM_DIR=... watch_picker.py ARQUIVO.png MAX_SEGUNDOS
Sai com a classificação da tela: menu, apple, grafico, preto ou tempo esgotado.
"""
import importlib.util
import os
import sys
import time

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("vmctl", os.path.join(here, "vmctl.py"))
vmctl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vmctl)


def classify(data):
    parts, pos = [], 0
    while len(parts) < 4:
        end = pos
        while data[end] not in b" \n\t\r":
            end += 1
        parts.append(data[pos:end])
        pos = end + 1
    width, height = int(parts[1]), int(parts[2])
    raw = data[pos:]

    def lit(x0, y0, x1, y1):
        hits = total = 0
        for y in range(y0, y1, 3):
            row = y * width * 3
            for x in range(x0, x1, 3):
                total += 1
                if raw[row + x * 3] > 40:
                    hits += 1
        return hits / float(total)

    scale = width / 1920.0
    box = lambda a, b, c, d: (int(a * scale), int(b * height / 1080.0), int(c * scale), int(d * height / 1080.0))
    corner = lit(*box(0, 0, 320, 40))
    center = lit(*box(900, 480, 1020, 600))
    whole = lit(*box(0, 200, 1920, 1000))
    if whole > 0.2:
        return "grafico"
    if center > 0.05:
        return "apple"
    if corner > 0.02:
        return "menu"
    return "preto"


def main():
    path, limit = sys.argv[1], int(sys.argv[2])
    vm = vmctl.Vm(os.environ["VM_DIR"])
    start = time.time()
    state = None
    time.sleep(60)
    while time.time() - start < limit:
        try:
            vm.shot(path)
            data = vm.read_file("/tmp/fzmac-shot.ppm")
        except Exception as error:
            print("erro:", error, flush=True)
            time.sleep(30)
            continue
        state = classify(data)
        if state in ("menu", "grafico"):
            print("ESTADO %s em %ds" % (state, time.time() - start))
            return
        time.sleep(30)
    print("TEMPO ESGOTADO, ultimo estado: %s" % state)


if __name__ == "__main__":
    main()
