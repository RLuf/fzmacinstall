# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Não lançado]

Wi-Fi e Bluetooth Realtek internos no Sonoma e no Sequoia (branch `claude/wifi-bt-realtek-ideapad`, sem release).

*English:* the EFI builder now detects Realtek RTL8822CE/8822BE/8821CE Wi-Fi and Realtek USB Bluetooth and, from macOS 14 (Wi-Fi) or 12 (Bluetooth) on, adds AirPort_RTW88 with its legacy Wi-Fi stack and RealtekBluetoothFirmware + BlueToolFixup.

### Added
- Wi-Fi Realtek RTL8822CE/8822BE/8821CE (`10ec:c822`, `c82f`, `b822`, `c821`, `b821`): no Sonoma e no Sequoia, o `build` baixa a release do [xnoah222/Realtek-AirPort-Family](https://github.com/xnoah222/Realtek-AirPort-Family) (1.0.1, AirPort_RTW88 2.0.1) e copia da pasta "Sonoma - Tahoe" o `AirPort_RTW88.kext` e a pilha antiga (`IOSkywalkFamily`, `IO80211FamilyLegacy` sem o PlugIn Broadcom, `AMFIPass`), com `MinKernel 23.0.0`, `Kernel/Block` do `com.apple.iokit.IOSkywalkFamily` do sistema (Exclude, `MinKernel 23.0.0`, como nas imagens do README do driver) e `SecureBootModel Disabled` (`OPENCORE_GUIDE.txt` do driver).
- Bluetooth Realtek USB (84 IDs do `Info.plist` do kext, entre eles `0bda:c123` do IdeaPad 1 `82X5`): do macOS 12 em diante, `RealtekBluetoothFirmware.kext` 1.0.2 (cópia fixada por SHA-256 no commit `5a4cae7` do [HarveyYasuo/hp-14-em0021la-sequoia](https://github.com/HarveyYasuo/hp-14-em0021la-sequoia), porque o repositório de origem saiu do GitHub), `BlueToolFixup.kext` (acidanthera/BrcmPatchRAM) e as variáveis `bluetoothExternalDongleFailed`, `bluetoothInternalControllerInfo` e `bluetoothHostControllerSwitchBehavior` em `NVRAM/Add` e `NVRAM/Delete`.

### Changed
- Tabela de rede: a linha do RTL8822CE/8822BE/8821CE passa de "experimental" para "com kext do Sonoma 14.4 em diante"; RTL8812AE/8814AE continuam experimentais. O texto do Bluetooth Realtek (`0bda`) fica para IDs fora da lista do kext.

### Verified
- `build` com o perfil real do IdeaPad 1 `82X5` (`tests/evidencias/pop-real/perfil-usado.json`): no Sequoia, 14 kexts e `ocvalidate` 1.0.8 sem problemas; no Catalina, os mesmos 8 kexts de antes. Ainda sem boot no hardware.

## [1.11] - 2026-12-13

Instalação ao lado de outro sistema, no espaço livre do disco, e versão exata do Sequoia.

*English:* option 6 adds `CATREC` + `MACOS` in the free space of a GPT disk that already holds another system, without touching existing partitions (GPT backed up first, old entries checked afterwards); `mac/fzmac-sequoia.command` installs an exact Sequoia version (default 15.8.3) from a running macOS.

### Added
- Opção 6 do menu (`mode_free`): cria só partições novas (`CATREC` FAT32 com o recovery do Sequoia e `MACOS` sem formato) no maior trecho livre de um disco GPT em uso, sem apagar, mover ou alterar as partições existentes nem a partição EFI; cópia da GPT com `sgdisk --backup` antes de gravar, confirmação digitando o caminho, conferência de que as entradas antigas não mudaram, `sgdisk -v` e releitura do `BaseSystem.dmg`.
- `mac/fzmac-sequoia.command`: num macOS que já roda, confere se a Apple oferece a versão (`softwareupdate --list-full-installers`), baixa o instalador completo (`--fetch-full-installer --full-installer-version`, padrão `15.8.3`), formata só a partição digitada em APFS `Apple` e abre o instalador.
- `SEQUOIA_BOARD` (`Mac-7BA5B2D9E42DDD94`, guia da Dortania) como board-ID padrão do recovery na opção 6.

## [1.10] - 2026-11-28

Instalador e gerador com os ajustes de trava de boot, vídeo seguro, menu por etapas, trackpad I2C e rede; CI, release e licença.

*English:* installer and EFI generator with boot-hang tuning, safe video fallback and isolated GPU experiment, staged OpenCore picker, custom I2C trackpad SSDT and network table; plus CI, releases by tag or manual dispatch, GPL-2.0 license and English + pt-BR README.

### Added
- Release estável por tag ou disparo manual (`workflow_dispatch` com a tag `vN.NN`, criada pelo próprio GitHub): `.github/workflows/release.yml` (testes, versão do script igual à tag, pacote `fzmacinstall-vN.NN.tar.gz` + `SHA256SUMS` e notas tiradas deste CHANGELOG) e `tools/package.sh`.
- CI (`.github/workflows/ci.yml`): `bash -n`, `shellcheck`, `py_compile -W error` em Python 3.9/3.12/3.13, `plan` em todos os perfis de `tests/perfis` e empacotamento.
- `LICENSE` (GPL-2.0), a licença que os cabeçalhos dos fontes já declaravam.
- README em inglês (`README.md`) e em pt-BR (`README.pt-BR.md`), no padrão do repositório [hackintosh-radeon-610m-sequoia](https://github.com/RLuf/hackintosh-radeon-610m-sequoia), com resultados verificados e repositórios relacionados.
- **Trava de boot e diagnóstico (`foco-1`):** `fzmac_bootdiag.py` (análise cruzada OpenCore + `system.log` e ajuste seguro de `slide`/`ProvideMaxSlide`/`ForceExitBootServices`), opções `--max-slide`, `--force-exit-bs` e `--hfs open|apple` (`HfsPlus.efi` da Apple com verificação SHA-256) e avisos no instalador sobre tempo de leitura vs trava real.
- **Vídeo seguro e experimento separado (`foco-2`):** `fzmac_video_exp.py` (instância isolada `EFI/OCX` de um único boot), seleção `--video auto|driver|tentativa|basico` com entrada de fallback no menu do OpenCore via `OpenShell.efi` sem prender em tela preta, e escolha `--amd-pat algrey|shaneee` para AMD Vanilla.
- **Menu por etapas, relato e pós-instalação (`foco-3`):** subcomando `fzmac_hw.py menu` (`etapas`/`manual`, `--bus`, `--timeout`, `--label`), arquivo `.contentVisibility` ocultando a entrada duplicada "EFI", remoção completa do veredito `INVIAVEL` com mapa por componente + perfil mínimo + `--platform` para CPUs desconhecidas, `fzmac_issue.py` e `mac/fzmac-issue.command` (pacote diagnóstico e URL de issue opcionais mantendo seriais por padrão), e `mac/fzmac-primeiro-boot.command` (fuso, nome do Mac e SSH opcional).
- **Hardware geral e trackpad I2C (`foco-4`):** geração automática de `SSDT-I2CSTA-FZ.aml` e patch `_STA -> XSTA` a partir das tabelas ACPI (`--acpi-dir` / `acpi_raw`), `--i2c-mode polling|polling-gpio|auto`, `--xosi`, tabela aberta de rede (`ETH_KEXTS`, `NET_TABLE`, `RTWLANU`, `USB_BT`, `fzmac_ids.json`, `net_verify`), coleta v3 (`timezone`, `rtc_local`, hubs USB, alertas RAID/VMD/CSM e `acpi_raw`), tabelas informativas `INTEL_OTHER` e AMD `15h/16h` (`FX/Jaguar`), `--release-usb auto|on|off`, reutilização do `macrecovery.py` do cache em `obtain_recovery` e `--identity-from CONFIG.plist` preservando serial/MLB/UUID/ROM.

### Changed
- O vídeo básico UEFI/GOP passou a ser rede de segurança automática em vez de bloqueio; `--allow-fb-only` permanece apenas por compatibilidade.
- `fzmac_hw.py plan` retorna código `0` em qualquer hardware (bloqueios ficam restritos a proteção de dados em `plan["refuse"]` ou ausência de `--platform` explícito ao rodar `build`).
- Menu do OpenCore no instalador agora suporta modo por etapas (padrão em discos novos com `HideAuxiliary=True`, `ScanPolicy` travado por barramento e saída com `ESPAÇO`) ou manual.

### Fixed
- `fzmac_hw.py`: docstring de `aml_locate` virou string crua (`r"""`); o `\_SB_` gerava `SyntaxWarning: invalid escape sequence` no Python 3.12+.

### Removed
- Nenhuma funcionalidade removida; arquivos originais de pré-integração foram preservados no branch de backup `backup/2026-11-15-antes-merge-patches`.

## [1.0] - 2026-11-10

### Added
- `fzmacinstall.sh`: menu interativo (disco físico, imagem, gravação de imagem pronta, teste de boot em VM), proteção contra disco errado, particionamento GPT (EFI, CATREC, MACOS), download do recovery da Apple com verificação, gravação com releitura.
- `fzmac_hw.py`: coleta de hardware no Linux, regras por plataforma, montagem da EFI do OpenCore a partir do `Sample.plist`, validação interna, `ocvalidate` e `macserial`.
- Revisão do agente especialista aplicada ao gerador: PlugIns do VoodooPS2, datas mínimas do APFS, `SecureBootModel` por SMBIOS, quirks de Booter para AMD, layout de áudio lido do AppleALC, ECEnabler, SSDT-CPUR via `iasl`, modo framebuffer (`--allow-fb-only`), `--hide-nvme`, `--tether android`, `--lang`, `--oc-debug`, `--booter`, `--smbios`, `--boot-arg`.
- Perguntas no instalador para rede do recovery, esconder o disco interno, teclado ABNT2, trackpad I2C e OpenCore DEBUG.

### Changed
- A entrada de boot registrada no firmware passa a ir para o fim da ordem, mantendo o sistema atual em primeiro.

### Fixed
- `build` não apaga mais uma pasta de saída que não seja do próprio gerador.
