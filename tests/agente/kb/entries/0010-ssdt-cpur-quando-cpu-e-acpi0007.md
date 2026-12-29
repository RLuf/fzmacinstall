<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# CPUs declaradas como Device(ACPI0007)

- id: KB-0010
- data: 2026-11-10
- status: hipotese
- tags: acpi, ssdt, cpur, amd
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Boot para cedo (antes de qualquer kext de terceiros) em firmware AMD recente.

## Causa
macOS só enumera Processor(); firmwares AMD novos declaram Device(ACPI0007). Dortania indica SSDT-CPUR para B550/A520. O pré-compilado referencia \_SB.PLTF.C000-C00B sem CondRefOf (só protege de C00C em diante): com 8 threads pode não carregar.

## Correção
collect novo lê /sys/bus/acpi/devices (LNXCPU = Processor, ACPI0007 = Device). Se só houver ACPI0007, o gerador cria SSDT-CPUR-FZ sob medida (caminhos e _UID reais) e compila com iasl.

## Resultado
Geração e compilação testadas com fixture SINTÉTICO. Se esta máquina precisa: desconhecido até coletar.

## Fontes
- https://dortania.github.io/Getting-Started-With-ACPI/ssdt-platform.html
- https://github.com/dortania/Getting-Started-With-ACPI/blob/master/extra-files/decompiled/SSDT-CPUR.dsl
