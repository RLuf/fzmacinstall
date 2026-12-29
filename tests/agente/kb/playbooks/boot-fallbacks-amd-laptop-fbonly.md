<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Playbook: primeiro boot do recovery em notebook AMD sem aceleração (LENOVO 82X5)

- data: 2026-11-10
- status: não exercitado em hardware (nenhum boot feito ainda)
- regra: uma hipótese por boot. A cada tentativa, guardar foto/vídeo da última tela e o `opencore-*.txt` da raiz da ESP, e registrar o resultado em `/workspace/kb/entries`.
- base: Dortania `troubleshooting/extended/kernel-issues.md` e `AMD/zen.md` (lidos em 2026-11-10). O que não vem da Dortania está marcado como "comunidade".

## Build de partida (A)

```
python3 fzmac_hw.py build --profile profile-82X5-v2.json --os catalina --out ./efi-A --cache ./cache \
  --allow-fb-only --hide-nvme --oc-debug --lang pt-BR:128
```

`--lang pt-BR:128` só se o teclado for ABNT2 (`kbd_layout` = `br` no perfil). `--tether android` só no caminho do celular.

## Sintoma -> próxima hipótese

| # | Onde para | Hipótese | Ação (um boot cada) | Fonte |
|---|-----------|----------|---------------------|-------|
| F1 | Firmware não oferece o disco / volta para o SO interno | Secure Boot ligado, porta USB ou caminho de boot | Desligar Secure Boot; outra porta USB-A; conferir `EFI/BOOT/BOOTx64.efi` na partição 1 | Dortania (BIOS) |
| F2 | Picker abre mas não lista o recovery | ESP tipo EF00 não varrida para `com.apple.recovery.boot`, ou pasta fora da raiz | Conferir a pasta e os dois arquivos; depois `sgdisk -t 1:0700 /dev/sdX` (layout da Dortania para Linux) | Dortania (linux-install) |
| F3 | `OCB: LoadImage failed - Security Violation` | par dmg/chunklist inválido ou SecureBootModel | Baixar o recovery de novo (macrecovery valida a imagem); persistindo, `Misc/Security/SecureBootModel=Disabled` | Dortania |
| F4 | `[EB|#LOG:EXITBS:START]`, tela parada ou reinício logo após escolher a entrada | quirks de Booter | `--booter C` (SetupVirtualMap off: firmwares AMD 2020+); depois `--booter B` (combo antigo, caso o log diga `OCABC: MAT support is 0` ou o firmware OEM trave com RebuildAppleMemoryMap) | Dortania |
| F5 | Para perto do carregamento das tabelas ACPI, antes de kexts | CPUs como `Device(ACPI0007)` | Conferir que o perfil v2 gerou `SSDT-CPUR-FZ.aml` e que está em ACPI/Add | Dortania (B550/A520) + inferência |
| F6 | `PCI Configuration Begin`, `RTC`, `HPET`, `apfs_module_start`, `Waiting on IOResources` | alocação PCI / IRQ / EC | `--boot-arg npci=0x3000`; depois `npci=0x2000`; depois SSDT-HPET do SSDTTime (precisa do DSDT) | Dortania |
| F7 | `Still waiting for root device` / sinal de proibido | USB do disco de boot | Outra porta (de preferência USB 2.0), sem hub; ReleaseUsbOwnership já vem ligado | Dortania |
| F8 | Para em ou logo após `IOConsoleUsers: gIOScreenLockState 3` | passagem do console para a interface gráfica sem driver de GPU | Sem kext a ajustar em fb-only. Tirar HDMI; repetir com recovery do Big Sur como hipótese separada. Persistindo nas duas versões: parar | Dortania (seção gIOScreenLock) + inferência |
| F9 | Congela logo antes do login, relógio errático, lentidão extrema | TSC fora de sincronia entre núcleos | Dortania indica CpuTscSync, que não funciona em AMD. Equivalente citado pela comunidade: AmdTscSync (não verificado por mim; não automatizado) | Dortania + comunidade |
| F10 | Panic com `AppleIntelMCEReporter` | falta do AppleMCEReporterDisabler | Conferir a entrada em Kernel/Add | Dortania (ktext) |
| F11 | Teclado interno morto no instalador | PlugIns do VoodooPS2 fora do Kernel/Add ou teclado não é PS/2 | `fzmac_hw.py validate`; usar teclado USB | KB-0002 |
| F12 | Panic citando `IONVMeFamily` | NVMe interno | Garantir `--hide-nvme` | KB-0015 |

## Critério de parada

Parar e recomendar cancelamento (bare-metal) se, depois de A, C, B, npci e CPUR, o kernel não chegar à interface do instalador, ou se F8 se repetir em duas versões do macOS. Alternativa a oferecer: macOS em máquina virtual no Linux já instalado (é o que o fórum AMD-OSX recomenda para o 7520U).
