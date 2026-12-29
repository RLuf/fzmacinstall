<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Layout do SSD externo que é ao mesmo tempo boot, recovery e destino

- id: KB-0013
- data: 2026-11-10
- status: procedimento
- tags: disco, gpt, esp, destrutivo
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
O disco de 120 GB precisa carregar OpenCore + recovery e receber o macOS.

## Causa
Seguir o UnPlugged/Dortania ao pé da letra (apagar o DISPOSITIVO no Utilitário de Disco) destruiria a ESP do próprio disco.

## Correção
GPT: p1 FAT32 1 GiB tipo EF00 (EFI + com.apple.recovery.boot); p2 tipo AF00 'macOS' (destino); p3 opcional exFAT no fim (offline). No recovery apagar só o VOLUME: diskutil eraseVolume APFS macOS /dev/diskXs2. Antes: sgdisk --backup e confirmação por serial.

## Resultado
Comandos padrão, não testados aqui (sandbox sem sgdisk/mkfs). Confirmado na documentação do OpenCore (Docs/Configuration.tex): o recovery online vai em com.apple.recovery.boot numa partição FAT32 junto com o OpenCore, e ScanPolicy tem o bit 10 (OC_SCAN_ALLOW_FS_ESP) para a ESP; com ScanPolicy=0 nada é filtrado. Se o recovery não aparecer no picker com EF00, trocar o tipo de p1 para 0700 (layout da Dortania).

## Fontes
- https://dortania.github.io/OpenCore-Install-Guide/installer-guide/linux-install.html
- https://github.com/corpnewt/UnPlugged
