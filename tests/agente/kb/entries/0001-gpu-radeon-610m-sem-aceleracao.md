<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Radeon 610M (1002:1506, Mendocino) não tem aceleração em nenhum macOS

- id: KB-0001
- data: 2026-11-10
- status: aberto-sem-solucao
- tags: gpu, amd, mendocino, 1002:1506, nootedred, framebuffer
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Gerador classifica INVIAVEL: 'APU Radeon 1506: iGPU AMD sem driver no macOS'. Usuário pede para 'resolver no OpenCore'.

## Causa
Não existe driver. NootedRed cobre só Raven/Renoir (GCN5). Issue ChefKissInc/NootedRed#92 (RDNA 1/2 iGPU) aberta, prioridade baixa, esforço alto, marcada como bloqueada em 2026-08-10; o pedido da 610M (#409) foi fechado como duplicata. NootRX é só para dGPU RDNA2. Forks: weachy (exclui RDNA), OscarrWu (README: acrescenta suporte de display DCN 3.1.4 para Phoenix/780M; não cita Mendocino). Mendocino usa outro display core (DCN 3.1.6/dcn316 no amdgpu do Linux; dado de memória, não reconferido). OpenCore injeta kexts e propriedades; não cria driver de GPU.

## Correção
Sem correção. Único modo de subir: framebuffer do firmware (GOP) sem aceleração. Config: NÃO injetar WhateverGreen, NÃO fazer spoof de device-id, DeviceProperties vazio para a GPU, UEFI/Output/ProvideConsoleGop=true, Resolution=Max. Gerador: flag --allow-fb-only (veredito LIMITADO, lista 'degraded').

## Resultado
Não testado em hardware. Não há relato público de Mendocino bootando macOS bare-metal (busca em 2026-11-10 sem resultado). Fórum AMD-OSX recomenda VM para o 7520U.

## Fontes
- https://github.com/ChefKissInc/NootedRed/issues/92
- https://chefkiss.dev/guides/hackintosh/compatibility/
- https://forum.amd-osx.com/threads/help-ryzen-5-7520u.6112/
- https://github.com/weachy/NootedRed/releases
- https://github.com/OscarrWu/NootedRed
- https://dortania.github.io/GPU-Buyers-Guide/
