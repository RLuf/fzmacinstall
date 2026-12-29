<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# alcid=1 não existe para o ALC257

- id: KB-0006
- data: 2026-11-10
- status: corrigido-no-patch
- tags: audio, applealc, alc257
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Sem áudio depois de instalado, mesmo com AppleALC carregado.

## Causa
Layouts do ALC257 no AppleALC 1.9.8: 11, 18, 86, 96, 97, 99, 100, 101 (lidos do HDAConfigDefault do Info.plist do kext e conferidos com a wiki). Layout 1 não existe.

## Correção
alc_layouts(): o build lê os layouts do kext baixado; se 1 não é válido, usa o menor (11) e grava a lista em fzmac-relatorio.json para testar um por vez.

## Resultado
Build gera alcid=11. Qual layout dá som nesta placa: desconhecido; microfone interno (DMIC via ACP 1022:15e2) provavelmente não funciona.

## Fontes
- https://github.com/acidanthera/AppleALC/wiki/Supported-codecs
