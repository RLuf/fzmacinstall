<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Proteger o NVMe interno (Linux/Windows do usuário) durante a instalação

- id: KB-0015
- data: 2026-11-10
- status: hipotese
- tags: seguranca, nvme, deviceproperties
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
No Utilitário de Disco do recovery o disco interno aparece ao lado do destino; apagar o disco errado é irreversível.

## Causa
IONVMeFamily assume qualquer controladora classe 0x010802.

## Correção
--hide-nvme: DeviceProperties class-code=FFFFFFFF no caminho do NVMe, calculado da cadeia PCI coletada (ex. inferido, a confirmar: PciRoot(0x0)/Pci(0x2,0x2)/Pci(0x0,0x0)).

## Resultado
Não testado em hardware; validar no recovery com 'diskutil list' ANTES de apagar qualquer coisa.

## Fontes
- https://www.tonymacx86.com/threads/disable-nvme-m-2-device.260480/
