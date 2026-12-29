<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Roteiro de execução: LENOVO 82X5 (Ryzen 5 7520U), macOS Catalina só com framebuffer, em SSD USB

Data: 2026-11-10. Nada aqui foi testado em hardware. Os comandos de disco são padrão, mas não rodaram neste ambiente (sem `sgdisk`/`mkfs`).
Regra: uma hipótese por boot; registrar cada tentativa em `/workspace/kb/machines/lenovo-82x5-ideapad1-15amn7.json`.

## 0. Antes de tudo: o que o usuário precisa aceitar

- Não há aceleração gráfica para a Radeon 610M em nenhum macOS. O OpenCore não muda isso.
- O melhor resultado possível é um macOS desenhado pela CPU: lento, sem brilho, sem HDMI, sem sleep, sem Wi-Fi/Bluetooth internos.
- Não encontrei relato de Mendocino bootando macOS bare-metal. Pode não passar do kernel.
- Critério de parada: ver `kb/playbooks/boot-fallbacks-amd-laptop-fbonly.md`.

## 1. Trocar o gerador e recolher o perfil

```sh
cp fzmac_hw.py fzmac_hw.py.bak
patch fzmac_hw.py < fzmac_hw.patch          # ou substituir pelo fzmac_hw.py entregue
python3 -m py_compile fzmac_hw.py && echo ok

sudo python3 fzmac_hw.py collect --acpi-dir ./acpi-82X5 > profile-82X5-v2.json
python3 fzmac_hw.py plan --profile profile-82X5-v2.json --allow-fb-only --json plan.json
```

Evidências extras para me enviar junto com `profile-82X5-v2.json`, `plan.json` e a pasta `acpi-82X5/`:

```sh
lsblk -o NAME,SIZE,MODEL,SERIAL,TRAN,RM,FSTYPE,MOUNTPOINTS
lsusb; lsusb -t
sudo dmesg | grep -i -E "i2c_hid|hid-multitouch|elan|syna|i8042|psmouse|ACPI: EC|battery"
```

## 2. Firmware

- Desligar Secure Boot (o perfil v2 mostra `secure_boot`). Desligar Fast Boot se existir. Anotar o estado original.
- Se existirem: IOMMU desligado, Above 4G ligado. Se não existirem, não mexer; `npci=0x3000` fica como hipótese F6.

## 3. Escolher o caminho de rede (perguntar ao usuário o que ele tem)

| Caminho | Requisito | O que vai no disco | Flag do build |
|---------|-----------|--------------------|---------------|
| A | Adaptador USB-Ethernet. Conferir o chip com `lsusb` no Linux: `0bda:8153` (RTL8153), `0b95:1790` (AX88179, nativo só até o Catalina), `05ac:1402` (Apple) | p1 com EFI + `com.apple.recovery.boot` | nenhuma |
| B | Android com "USB tethering" | idem A, mais `HoRNDIS.kext` (o gerador baixa) | `--tether android` |
| C | Nada disso | idem A, mais p3 exFAT com os arquivos do gibMacOS e o `UnPlugged.command` | nenhuma |

## 4. Gerar a EFI

```sh
python3 fzmac_hw.py build --profile profile-82X5-v2.json --os catalina \
  --out ./efi-82X5-A --cache ./cache \
  --allow-fb-only --hide-nvme --oc-debug --lang pt-BR:128      # + --tether android no caminho B
python3 fzmac_hw.py validate --efi ./efi-82X5-A --sample ./cache/oc-*-DEBUG/Docs/Sample.plist
```

- `--lang pt-BR:128` só se `kbd_layout` for `br` (ABNT2); senão omitir.
- Se o plano disser que gerou `SSDT-CPUR-FZ`, instalar o `iasl` antes (`acpica-tools`).
- Conferir em `efi-82X5-A/fzmac-relatorio.json`: `props` com o caminho do NVMe, `alc_layouts`, versões.

## 5. Baixar o recovery (com verificação)

```sh
cd ./cache/oc-*-DEBUG/Utilities/macrecovery
python3 macrecovery.py -b Mac-00BE6ED71E35EB86 -m 00000000000000000 download
ls -l com.apple.recovery.boot/      # BaseSystem.dmg + BaseSystem.chunklist
```

A saída precisa terminar com `Image verification complete!`. Se não, apagar e repetir.

Só no caminho C (offline), em outra pasta:

```sh
git clone https://github.com/corpnewt/gibMacOS && git clone https://github.com/corpnewt/UnPlugged
python3 gibMacOS/gibMacOS.py -v 10.15 -o ./gib-catalina     # conferir as opções com --help; baixar o instalador completo, não "recovery"
```

## 6. Preparar o SSD externo (DESTRUTIVO: só depois de backup e validação)

Validação obrigatória, abortar se qualquer item falhar:

```sh
DISK=/dev/sda
lsblk -dno NAME,SIZE,MODEL,SERIAL,TRAN,RM $DISK      # tem que ser usb, Goline, ~111.8G
findmnt -rno SOURCE / /boot /boot/efi | grep -q "^$DISK" && echo "ABORTAR: disco do sistema"
lsblk -no NAME,FSTYPE,LABEL,MOUNTPOINTS $DISK        # mostrar ao usuário o que será apagado
```

- O usuário confirma digitando o número de série do disco e declara que não há dado sem backup.
- Guardar a tabela atual: `sudo sgdisk --backup=./sda-gpt-antes.bin $DISK && sudo sgdisk -p $DISK > ./sda-layout-antes.txt`
- Desmontar tudo do disco: `sudo umount ${DISK}?* 2>/dev/null`

Particionar e formatar:

```sh
sudo sgdisk --zap-all $DISK
sudo sgdisk -n 1:0:+1G  -t 1:ef00 -c 1:OPENCORE $DISK
# caminho C apenas:  sudo sgdisk -n 3:-16G:0 -t 3:0700 -c 3:UNPLUGGED $DISK
sudo sgdisk -n 2:0:0    -t 2:af00 -c 2:macOS $DISK
sudo partprobe $DISK && lsblk $DISK
sudo mkfs.vfat -F 32 -n OPENCORE ${DISK}1
sudo mkfs.hfsplus -v macOS ${DISK}2            # pacote hfsprogs; se não houver, deixar sem formatar
# caminho C apenas:  sudo mkfs.exfat -L UNPLUGGED ${DISK}3   (exfat-utils usa -n; cluster <= 1024 KB)
```

Copiar e conferir:

```sh
sudo mkdir -p /mnt/fz && sudo mount ${DISK}1 /mnt/fz
sudo cp -r ./efi-82X5-A/EFI /mnt/fz/
sudo cp -r ./cache/oc-*-DEBUG/Utilities/macrecovery/com.apple.recovery.boot /mnt/fz/
(cd ./efi-82X5-A && find EFI -type f -exec sha256sum {} + | sort -k2) > /tmp/src.sha
(cd /mnt/fz && find EFI -type f -exec sha256sum {} + | sort -k2) > /tmp/dst.sha
diff /tmp/src.sha /tmp/dst.sha && echo "EFI conferida"
sync && sudo umount /mnt/fz
```

Caminho C: montar `${DISK}3`, copiar todos os arquivos do gibMacOS e o `UnPlugged.command` para a raiz, `sync`, desmontar.

## 7. Primeiro boot

- Ligar no SSD externo: mouse USB, teclado USB de reserva, e o adaptador/celular do caminho escolhido.
- Menu de boot da Lenovo (F12 ou botão Novo) -> disco USB -> no OpenCore, entrada do recovery (`.dmg`).
- Se parar: fotografar a última tela, voltar ao Linux, copiar `opencore-*.txt` da partição 1 e me enviar. Seguir o playbook, uma mudança por boot:
  `--booter C`, depois `--booter B`, depois `--boot-arg npci=0x3000`.

## 8. Dentro do recovery

```sh
diskutil list                      # o NVMe interno NÃO pode aparecer; achar o disco externo de ~120 GB (diskX)
ifconfig | grep "inet "            # caminhos A/B: precisa de um IP
diskutil eraseVolume APFS macOS /dev/diskXs2     # só a partição 2 do disco externo; nunca o disco inteiro
```

- Se o NVMe interno aparecer no `diskutil list`, parar e me avisar antes de apagar qualquer coisa.
- Caminhos A/B: "Reinstalar macOS" -> volume `macOS`.
- Caminho C: `cd /Volumes/UNPLUGGED && bash UnPlugged.command` -> destino `macOS`. Não seguir a instrução do UnPlugged de apagar o dispositivo inteiro: aqui o instalador e o destino estão no mesmo disco.
- A instalação reinicia algumas vezes. A cada reinício escolher no OpenCore a entrada `macOS Installer`; no fim, `macOS`.

## 9. Pós-instalação mínima

```sh
sudo pmset -a sleep 0 displaysleep 0 hibernatemode 0 disablesleep 1
```

- Preferências do Sistema > Acessibilidade > Tela: "Reduzir transparência" e "Reduzir movimento".
- Depois, um item por vez, sempre gerando nova EFI: áudio (`--boot-arg alcid=N` com os valores de `alc_layouts`), trackpad (`--i2c-hid`), SMBIOS (`--smbios MacBookPro16,3`), remover `-v` e `--oc-debug`.
- Opcional, quando sobrar espaço a recuperar no caminho C: apagar p3 e crescer o contêiner APFS.

## 10. Registro

A cada passo: acrescentar a tentativa em `kb/machines/...json -> attempts` e, se houver aprendizado novo, uma entrada em `kb/entries/` + `kb/index.json`.
