<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# SecureBootModel=Default com SMBIOS sem T2 em 10.13-10.15

- id: KB-0004
- data: 2026-11-10
- status: corrigido-no-patch
- tags: securebootmodel, catalina, intel, bug-gerador
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Risco de 'OCB: LoadImage failed - Security Violation' em Intel (iMac13,1...iMac19,1) com High Sierra/Mojave/Catalina.

## Causa
Dortania (config.plist/security): em 10.13-10.15, se o SMBIOS não está na lista T2, usar Disabled. 14.4+: Disabled para conseguir atualizar.

## Correção
secure_boot_model(smbios, versão) com tabela T2_MIN. Para esta máquina (iMacPro1,1 + Catalina) continua Default.

## Resultado
Diferença confirmada em fixture Intel (orig Default -> patch Disabled). Não testado em hardware.

## Fontes
- https://dortania.github.io/OpenCore-Install-Guide/config.plist/security.html
