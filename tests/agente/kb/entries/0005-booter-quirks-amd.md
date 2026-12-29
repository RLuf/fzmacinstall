<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Booter/Quirks de AMD diferentes da tabela Dortania Zen

- id: KB-0005
- data: 2026-11-10
- status: corrigido-no-patch
- tags: amd, booter, quirks
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Gerador usava EnableWriteUnprotector=true, RebuildAppleMemoryMap=false, SyncRuntimePermissions=false para AMD.

## Causa
Ramo AMD caía no padrão genérico. Dortania AMD/zen: EnableWriteUnprotector=NO, RebuildAppleMemoryMap=YES, SyncRuntimePermissions=YES, SetupVirtualMap=YES (pode precisar NO em firmware AMD recente), DevirtualiseMmio=NO.

## Correção
BOOTER_AMD com três conjuntos selecionáveis por --booter: A (tabela), B (alternativa da própria página para firmware OEM sem MAT: EWU=YES, RAMM=NO, SRP=NO), C (A com SetupVirtualMap=NO).

## Resultado
ocvalidate ok nas três. Qual delas esta máquina aceita: desconhecido até o primeiro boot.

## Fontes
- https://dortania.github.io/OpenCore-Install-Guide/AMD/zen.html#booter
