<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# build morre com HTTP 403 da API do GitHub

- id: KB-0007
- data: 2026-11-10
- status: corrigido-no-patch
- tags: download, github, robustez
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Traceback urllib.error.HTTPError: HTTP Error 403: Forbidden em latest_asset().

## Causa
API sem token: 60 requisições/hora por IP (NAT/IP compartilhado estoura). Além disso o cache de release e de patches AMD nunca expirava.

## Correção
release_info(): tenta a API (com GITHUB_TOKEN se existir) e cai para /releases/latest (redirect) + /releases/expanded_assets/<tag>. Segue repositório renomeado (1Revenger1/ECEnabler -> averycblack/ECEnabler). TTL de 24 h; sem rede usa o cache com aviso.

## Resultado
Reproduzido e corrigido neste ambiente (IP com rate limit estourado).

## Fontes
- execução local 2026-11-10
