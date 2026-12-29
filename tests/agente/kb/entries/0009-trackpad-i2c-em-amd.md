<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Trackpad I2C em plataforma AMD

- id: KB-0009
- data: 2026-11-10
- status: hipotese
- tags: laptop, trackpad, i2c, voodooi2c, amdi0010
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Trackpad não funciona com VoodooPS2 apenas.

## Causa
Trackpad I2C-HID atrás de controladora AMD (AMDI0010). Até 2.8 o VoodooI2C só tinha controladoras Intel.

## Correção
VoodooI2C 2.9+ tem personalidades AMD0010/AMDI0010/AMDI0510 e o VoodooGPIO tem AMD0030/AMDI0030/AMDI0031 (Info.plist do master). Usar VoodooI2C + VoodooI2CHID (--i2c-hid), em polling primeiro. Confirmar no Linux: modalias com PNP0C50 e dmesg i2c_hid_acpi. Pode exigir SSDT-XOSI; decidir com o DSDT.

## Resultado
Não testado. Para a instalação: mouse USB.

## Fontes
- https://github.com/VoodooI2C/VoodooI2C/blob/master/VoodooI2C/VoodooI2C/Info.plist
- https://forum.amd-osx.com/threads/hello-hellooo.6385/
