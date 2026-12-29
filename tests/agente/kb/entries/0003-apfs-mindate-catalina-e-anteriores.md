<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# UEFI/APFS MinDate/MinVersion = 0 esconde o volume do Catalina (e anteriores) no picker

- id: KB-0003
- data: 2026-11-10
- status: corrigido-no-patch
- tags: apfs, catalina, uefi, bug-gerador
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Depois da 1ª fase da instalação do Catalina o volume 'macOS Installer'/APFS não aparece no OpenCore; só o recovery em FAT32.

## Causa
Com MinDate/MinVersion=0 o OpenCore só carrega driver APFS do Big Sur em diante (Dortania, seção UEFI>APFS). O SO padrão do gerador é o Catalina.

## Correção
APFS_MIN por versão: 10.13 -> 748077008000000/20180621; 10.14 -> 945275007000000/20190820; 10.15 -> 1412101001000000/20200306 (tabela da Dortania).

## Resultado
Valores gravados e aprovados pelo ocvalidate. Não testado em hardware.

## Fontes
- https://dortania.github.io/OpenCore-Install-Guide/AMD/zen.html#apfs
