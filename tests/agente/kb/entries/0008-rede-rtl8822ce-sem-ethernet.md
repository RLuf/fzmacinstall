<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# RTL8822CE sem driver estável e máquina sem Ethernet

- id: KB-0008
- data: 2026-11-10
- status: caminhos-definidos
- tags: rede, wifi, rtl8822ce, 10ec:c822, recovery, horndis, unplugged
- máquina: LENOVO 82X5 (IdeaPad 1 15AMN7), Ryzen 5 7520U

## Sintoma
Recovery sem internet: 'Reinstall macOS' não baixa nada.

## Causa
Sem driver Apple/Acidanthera para rtw88. Em 2026 surgiram ports experimentais (Airport_RTW88: 10EC:C822 listado mas só RTL8822BE testado, exige Ventura 13.7.7+; Feixiao: rtw88.kext + rtw88ctl, MinKernel 20.0.0; ambos sem binário pronto, compilam em macOS). Vários repositórios 'AirportRTW' idênticos em contas diferentes: não usar sem auditoria. Bluetooth da placa: sem suporte.

## Correção
A) USB-Ethernet RTL8153 (ECM nativo; no Catalina também AX88179). B) Android em USB tethering + HoRNDIS injetado (--tether android; fork TomHeaven rel9.3, mínimo 10.15, testado só em Intel). C) offline: UnPlugged + gibMacOS numa partição exFAT. Wi-Fi no dia a dia: adaptador USB ou os ports experimentais depois de instalado.

## Resultado
Nenhum caminho testado nesta máquina.

## Fontes
- https://github.com/xnoah222/Airport_RTW88
- https://github.com/thegwchr/Feixiao
- https://github.com/TomHeaven/HoRNDIS/releases
- https://github.com/corpnewt/UnPlugged
- https://www.hackintosh-forum.de/forum/thread/47964-ethernet-adapter-bei-recovery-stick-methode/?pageNo=2
- https://www.insanelymac.com/forum/topic/340786-solved-realtek-rtl8153-usb/
