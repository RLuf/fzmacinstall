<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# VoodooPS2Controller entra no Kernel/Add sem os PlugIns: teclado e trackpad PS/2 mortos

- id: KB-0002
- data: 2026-11-10
- status: corrigido-no-patch
- tags: laptop, teclado, voodoops2, kernel-add, bug-gerador
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
EFI gerada lista só VoodooPS2Controller.kext. No instalador do macOS o teclado interno não responde.

## Causa
kext_entry() criava uma entrada por kext de topo. O OpenCore só injeta o que está em Kernel/Add; VoodooPS2Keyboard, VoodooPS2Mouse, VoodooPS2Trackpad e VoodooInput ficam em Contents/PlugIns e precisam de entrada própria.

## Correção
kext_entries(): enumera PlugIns, elimina CFBundleIdentifier duplicado (VoodooInput vem no PS2 e no I2C) e ordena por OSBundleLibraries. validate() acusa 'PlugIn fora do Kernel/Add' e dependência fora de ordem.

## Resultado
Reproduzido com build real do gerador original (OpenCore 1.0.8, VoodooPS2 2.3.7). Patch validado por ocvalidate; não testado em hardware.

## Fontes
- build local em /workspace/out-orig
- https://dortania.github.io/OpenCore-Install-Guide/ktext.html
