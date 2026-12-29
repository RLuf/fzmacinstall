<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Qual macOS para rodar sem aceleração neste hardware

- id: KB-0012
- data: 2026-11-10
- status: decisao
- tags: versao, catalina, framebuffer
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Escolha entre Catalina, Big Sur, Monterey e Ventura.

## Causa
CPU não limita (Zen 2 com AVX2; AMD Vanilla cobre 10.13 a 26). O gargalo é desenhar tudo na CPU.

## Correção
Catalina 10.15.7 primeiro: interface mais leve, AX88179 e RTL8153 nativos, HoRNDIS no seu território, iMacPro1,1 com SecureBootModel Default. Custo: sem atualizações de segurança desde 2022 e navegadores atuais abandonando o 10.15. Big Sur/Monterey só como segunda tentativa; Ventura não recomendado sem aceleração.

## Resultado
Decisão de projeto; revisar após medir o uso real.

## Fontes
- https://dortania.github.io/GPU-Buyers-Guide/
- https://forums.macrumors.com/threads/macos-13-ventura-on-unsupported-macs-thread.2346881/page-15
