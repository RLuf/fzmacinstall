<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# build fazia rmtree de --out sem checar e gerava EFI mesmo com veredito INVIAVEL

- id: KB-0011
- data: 2026-11-10
- status: corrigido-no-patch
- tags: seguranca, bug-gerador
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Risco: --out apontado para uma ESP montada apaga outros bootloaders.

## Causa
shutil.rmtree(out) incondicional; build() não consultava plan['verdict'].

## Correção
Marcador .fzmac-build: só apaga pasta criada pelo gerador e nunca um ponto de montagem. build() recusa plano INVIAVEL.

## Resultado
Testado (pasta alheia preservada).

## Fontes
- execução local 2026-11-10
