<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
<div align="center">

# fzmacinstall

**Disco externo bootável com macOS (recovery oficial da Apple + OpenCore) e EFI do OpenCore gerada para o hardware da própria máquina de destino**

[![macOS Catalina 10.15.7 verificado](https://img.shields.io/badge/Verificado-macOS%20Catalina%2010.15.7-000000?style=flat-square&logo=apple&logoColor=white)](https://github.com/RLuf/fzmacinstall)
[![macOS Sequoia 15.8.5 verificado](https://img.shields.io/badge/Verificado-macOS%20Sequoia%2015.8.5-000000?style=flat-square&logo=apple&logoColor=white)](https://github.com/RLuf/fzmacinstall)
[![OpenCore 1.0.8](https://img.shields.io/badge/OpenCore-1.0.8-4c1?style=flat-square)](https://github.com/RLuf/fzmacinstall)
[![ocvalidate No issues found](https://img.shields.io/badge/ocvalidate-No%20issues%20found-2ea043?style=flat-square)](https://github.com/RLuf/fzmacinstall)
[![Host Linux bash + Python 3.7+](https://img.shields.io/badge/Host-Linux%20%C2%B7%20bash%20%C2%B7%20Python%203.7%2B%20stdlib-0969da?style=flat-square&logo=linux&logoColor=white)](https://github.com/RLuf/fzmacinstall)
[![Intel + AMD](https://img.shields.io/badge/CPU-Intel%20%2B%20AMD%20(AMD%20Vanilla)-ED1C24?style=flat-square)](https://github.com/RLuf/fzmacinstall)
[![License GPL-2.0](https://img.shields.io/badge/License-GPL--2.0-0969da?style=flat-square)](LICENSE)
[![DOI 10.5281/zenodo.25739039](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25739039-0969da?style=flat-square)](https://doi.org/10.5281/zenodo.25739039)

🌐 [English](README.md) · **Português (Brasil)**

> O instalador, os programas do macOS e os nomes dos arquivos estão em inglês. A última versão com as telas em português é a [v1.15](https://github.com/RLuf/fzmacinstall/releases/tag/v1.15).

<!-- Coloque o print ou GIF principal aqui antes do anúncio, ex.: ![Menu do OpenCore do fzmacinstall](tests/evidence/01-picker.png) -->

</div>

---

## Visão Geral

O `fzmacinstall` prepara um disco externo bootável com macOS — o **recovery oficial da Apple** mais o **OpenCore** — e gera uma EFI do OpenCore **sob medida para o hardware da máquina de destino**. O objetivo é dar uma chance real de rodar macOS a quem não pode comprar um Mac, em qualquer hardware onde isso seja possível.

Tudo parte do Linux: coleta-se o perfil de hardware na máquina de destino, o planejador decide componente por componente, a EFI nativa do OpenCore é montada e validada a partir do `Sample.plist` da release, e o disco GPT (`EFI`, `CATREC`, `MACOS`) é gravado e relido para confirmar o que foi escrito. Dali em diante segue o caminho normal da Apple: bootar o recovery, formatar no Utilitário de Disco e Reinstalar macOS.

As regras seguem o [OpenCore Install Guide da Dortania](https://dortania.github.io/OpenCore-Install-Guide/). Valores que as ferramentas não têm como comprovar (IDs, quirks, layouts) não são inventados: ficam citados no código ou marcados como não verificados.

### Destaques Verificados

| Verificação | Resultado |
|---|---|
| **Base no hardware real (13/11/2026)** | Lenovo IdeaPad 1 `82X5`, Ryzen 5 7520U, Radeon 610M: **macOS Catalina 10.15.7** instalado e rodando a partir de SSD USB, com vídeo em framebuffer, som, microfone, rede por adaptador USB, iCloud e Apple ID |
| **Disco interno ao lado do Linux (22/12/2026)** | Mesmo IdeaPad 1 `82X5`, NVMe interno que já tinha o Deepin, preparado pela **opção 6** da v1.15 (`CATREC` + `MACOS` no espaço livre, OpenCore na partição EFI que o disco já tinha, tabela escrita pelo `sfdisk`): **macOS Sequoia 15.8.5 (24H350)** instalado pelo recovery da Apple e rodando, com som e rede USB. EFI gerada: OpenCore 1.0.8, 14 kexts, 2 SSDTs, `ocvalidate` sem erros. Para a instalação, o `ProvideMaxSlide` foi posto em `154` e as entradas do Wi-Fi Realtek interno foram desligadas no `config.plist`; o recovery chegou à rede por um adaptador de rede USB (RTL8153) ligado em um hub USB |
| **Build de Intel real (27/11/2026)** | `walker02-real.json` (i3-9100F, H310) para Catalina: **OpenCore 1.0.8**, **5 kexts**, **4 SSDTs**, validação interna limpa, `ocvalidate`: **`No issues found`**, `fzmac_hw.py validate`: nenhum problema |
| **Cobertura do planejador** | `fzmac_hw.py plan` retorna `0` nos **6 perfis** de [`tests/profiles/`](tests/profiles/) |
| **Diagnóstico de boot** | `fzmac_bootdiag.py logs` leu os **12 logs reais do OpenCore** em [`tests/evidence/pop-real/`](tests/evidence/pop-real/) |
| **Experimento de GPU isolado** | `fzmac_video_exp.py make` criou uma instância isolada `EFI/OCX` |
| **Checagens estáticas** | `bash -n` (instalador e `mac/*.command`), `py_compile` das 4 ferramentas em Python e `shellcheck -S warning`: passaram |

---

## Recursos

| Verificado | Estado | Onde |
|---|---|---|
| Instalação e boot do Catalina 10.15.7 a partir de SSD USB (IdeaPad 1 `82X5`) | ✅ | Hardware real, 13/11 |
| Vídeo em framebuffer (sem aceleração), som, microfone, rede USB, iCloud, Apple ID | ✅ | Hardware real, 13/11 |
| Instalação e boot do Sequoia 15.8.5 (24H350) no NVMe interno, ao lado do Linux, pela opção 6 (IdeaPad 1 `82X5`); som e rede USB | ✅ | Hardware real, 22/12 |
| Plano por componente sem recusa por hardware (6 perfis de teste, incluindo `pv01-real.json` com `--platform comet`) | ✅ | Offline |
| Build da EFI + `fzmac_hw.py validate` + `ocvalidate` (OpenCore 1.0.8) | ✅ | Offline (`walker02-real.json`; perfil `pop-real` com tabelas ACPI) |
| Geração de `SSDT-CPUR-FZ`, `SSDT-I2CSTA-FZ` e `SSDT-XOSI` a partir das tabelas ACPI do destino | ✅ | Offline (build do `pop-real`) |
| Modos de menu `staged` e `manual`, `fzmac_issue.py pack`, `--identity-from` (serial/MLB/UUID/ROM mantidos) | ✅ | Offline (testes locais, 15/11) |
| Opção 6 num disco de imagem: espaço livre, partições criadas antes (até sem formato) ou divididas, tabela escrita pelo `sgdisk` ou pelo `sfdisk`, cópia da GPT conferida, OpenCore gravado na partição EFI existente, opção de boot no fim da ordem (`tests/option6.sh`, 14 casos, 83 verificações) | ✅ | CI (dispositivo de loop, FAT32) |

| Também incluído |
|---|
| Correção da trava de boot: `ProvideMaxSlide=154` + `HfsPlus.efi` da Apple |
| Menu por etapas do OpenCore (entrada `EFI` duplicada oculta por `.contentVisibility`) |
| Trackpad I2C (`ELAN06FA`) via `SSDT-I2CSTA-FZ` + `_STA -> XSTA` |
| Adaptadores USB de Wi-Fi / Bluetooth |
| Wi-Fi Realtek interno (RTL8822CE/8822BE/8821CE, AirPort_RTW88 + pilha antiga) e Bluetooth Realtek USB no macOS 14/15 |
| Experimento isolado da Radeon 610M em `EFI/OCX` |
| `mac/fzmac-ssh.command`: só o SSH, `fzmacinstall sshd start` / `stop` / `status` no macOS |
| `README.txt` na raiz da `CATREC` (o que é o disco e por onde começar) e na pasta `fzmac` (cada arquivo, quando usar e o comando), nas opções 1, 2 e 6 |
| `mac/fzmac-first-boot.command` (fuso, nome do Mac e SSH escolhidos uma vez no instalador; no macOS ele pede só a senha de administrador) |

> **Versões do macOS:** o instalador oferece do High Sierra ao Sequoia (board-IDs do `recovery_urls.txt` do OpenCorePkg 1.0.8). **Instalados de ponta a ponta em hardware real: Catalina 10.15.7 (13/11/2026) e Sequoia 15.8.5 (22/12/2026).** Os problemas vistos na instalação do Sequoia, e o que fazer, estão no guia [Hackintosh troubleshooting](https://github.com/RLuf/hackintosh-radeon-610m/blob/main/docs/TROUBLESHOOTING.md) (em inglês).

---

## Detalhes Técnicos

### 1. Decisão por componente em vez de "INVIÁVEL"

Versões anteriores podiam terminar num veredito único `INVIAVEL`. Esse veredito foi retirado:

- `fzmac_hw.py plan` mostra a situação **por componente** (processador, vídeo, segunda GPU, áudio, rede cabeada, Wi-Fi, teclado, trackpad) e sempre retorna `0`.
- Um **perfil mínimo** fica sempre disponível, com o vídeo básico UEFI/GOP como rede de segurança automática em vez de bloqueio (`--allow-fb-only` fica só por compatibilidade).
- CPUs que as regras não reconhecem podem tentar com as regras de uma plataforma conhecida via `--platform` (`ivy`, `haswell`, `broadwell`, `skylake`, `kaby`, `coffee`, `comet`, `amd`).
- CPUs AMD usam os patches de kernel do [AMD Vanilla](https://github.com/AMD-OSX/AMD_Vanilla) (famílias `15h`, `16h`, `17h`, `19h`), com `--amd-pat algrey|shaneee` para teste A/B e conjuntos de quirks de Booter `--booter A|B|C`. Para o macOS 26 Tahoe, o `build` acrescenta a forma do Tahoe de dois deles (`probeBusGated` do IOPCIFamily e o pânico de tempo não monotônico de `thread_invoke`/`thread_dispatch`) e limita a forma antiga aos kernels que ela atende: no Tahoe os bytes antigos casam com outras funções. No `82X5` com o Tahoe 26.7.5 isso levou a partida de cerca de 23 s para 1,27 s até o disco do sistema, e a máquina, que tinha reiniciado no começo do boot em 11 de 15 partidas, chegou à mesa na primeira tentativa.
- Bloqueios restam só onde os dados do usuário correm risco (`plan["refuse"]`) ou quando o `build` precisa de um `--platform` explícito.

### 2. Vídeo seguro e experimento de GPU isolado

Tela preta não pode prender o usuário:

- `--video auto|driver|try|basic` define quais entradas de vídeo o menu do OpenCore oferece.
- Uma entrada de **uso único** roda o `OpenShell.efi` que já vai na EFI, com `setvar`, para trocar os `boot-args` **só no boot seguinte**. Na partida seguinte o OpenCore apaga e regrava os `boot-args` do `config.plist` (`NVRAM` `Delete`/`Add`), então a volta ao vídeo básico não exige editar arquivo e não fica gravada.
- Propriedades de GPU arriscadas vão para o [`fzmac_video_exp.py`](fzmac_video_exp.py), que nunca mexe na configuração que já funciona:

```text
fzmac_video_exp.py
 ├─ make    copia EFI/OC → EFI/OCX com as propriedades do experimento
 │          (--gpu-path, --device-id, --model, --rom → ATY,bin_image, --weg só dentro do experimento)
 ├─ arm     grava a entrada "Video EXPERIMENT": cria uma opção de boot do firmware para
 │          EFI\OCX\OpenCore.efi, marca BootNext (vale para UM boot) e reinicia
 │            └─ travou / tela preta → desligar e ligar: o firmware já apagou o BootNext → volta para EFI/OC
 └─ remove  apaga EFI/OCX e a entrada de menu
```

### 3. Menu do OpenCore por etapas

Alternável a qualquer momento com `./fzmacinstall.sh --menu DISPOSITIVO [staged|manual]` ou `fzmac_hw.py menu`:

- **`staged` (padrão em discos novos):** `HideAuxiliary=True`, espera de 10 s e `ScanPolicy` travado no barramento do boot (`usb` por padrão, também `sata`/`nvme`) com `OC_SCAN_DEVICE_LOCK`, para que a entrada padrão não venha de outro disco. Segurar `ESPAÇO` para a contagem e mostra todas as entradas.
- `EFI/BOOT/.contentVisibility` com `Disabled` oculta a entrada `EFI` duplicada; o `validate` reprova um menu por etapas sem ele, porque o OpenCore chamaria a si mesmo em laço.
- **`manual`:** mostra tudo e espera a escolha, como era até a versão 1.0.

### 4. SSDT do trackpad I2C gerado das tabelas ACPI da própria máquina

Com `sudo ./fzmacinstall.sh --collect` (ou `--acpi-dir`), os `DSDT.aml`/`SSDT*.aml` do destino entram no perfil. O gerador então:

1. Localiza o dispositivo I2C HID e o seu `_STA` nas tabelas da própria máquina.
2. Acrescenta um rename ACPI `_STA -> XSTA` **limitado a esse dispositivo**.
3. Gera o `SSDT-I2CSTA-FZ.aml`, que devolve `0x0F` no Darwin e o `XSTA` original nos outros sistemas.

`--i2c-hid` inclui o VoodooI2C mais o kext satélite correspondente; `--i2c-mode polling|polling-gpio|auto` escolhe a estratégia de interrupção. O `iasl` (`acpica-tools`) é opcional e usado nos SSDTs gerados (`SSDT-CPUR-FZ`, `SSDT-I2CSTA-FZ`).

### 5. Diagnóstico de trava no boot: `slide`, `ProvideMaxSlide` e `HfsPlus.efi`

O [`fzmac_bootdiag.py`](fzmac_bootdiag.py) separa leitura lenta do recovery de trava de verdade:

- `logs --oc PASTA [--macos-log system.log]` classifica cada boot do OpenCore e procura relação com o `slide` do kernel, casando o `EXITBS:START` com o `BOOT_TIME` do macOS.
- `adjust --config config.plist` muda `slide`, `ProvideMaxSlide`, `ForceExitBootServices`, quirks de Booter ou um driver UEFI; sem `--write`, só mostra o que mudaria.
- `build --max-slide 0-254` limita o sorteio do slide (`ProvideMaxSlide`); `--force-exit-bs` serve só para logs que mostram `Boot failed - Aborted` logo após `EXITBS:START`.
- `--hfs apple` troca o `OpenHfsPlus.efi` pelo `HfsPlus.efi` da Apple, do OcBinaryData da acidanthera, conferido contra um SHA-256 fixo.

> **Medição (13/11/2026, recovery do Catalina):** a leitura do kernel levou **3 s** com o `HfsPlus.efi` da Apple em máquina virtual e **212 s** no hardware real com o `OpenHfsPlus.efi` (fonte: comentário acima de `HFSPLUS_URL` no [`fzmac_hw.py`](fzmac_hw.py)). Os dois números vêm de ambientes diferentes.

### 6. Tabela de rede e preservação da identidade

- As tabelas abertas `NET_TABLE`, `ETH_KEXTS`, `RTWLANU` (Wi-Fi USB) e `USB_BT` mapeiam Ethernet, Wi-Fi e Bluetooth USB; IDs novos podem entrar sem mexer no código, num `fzmac_ids.json` ao lado do `fzmac_hw.py`.
- Wi-Fi Realtek interno `10ec:c822`/`c82f`/`b822`/`c821`/`b821`: no Sonoma e no Sequoia o build inclui o AirPort_RTW88 2.0.1 e a pilha antiga (`IOSkywalkFamily`, `IO80211FamilyLegacy`, `AMFIPass`) da release do [Realtek AirPort Family](https://github.com/xnoah222/Realtek-AirPort-Family), bloqueia o `IOSkywalkFamily` do sistema e põe `SecureBootModel` em `Disabled`, como pede o README do driver.
- Bluetooth Realtek USB (IDs listados pelo kext, ex.: `0bda:c123`): do macOS 12 em diante o build inclui o `RealtekBluetoothFirmware` 1.0.2 (fixado por SHA-256 a partir do repositório do HarveyYasuo, porque o original saiu do ar), o `BlueToolFixup` e as três variáveis `bluetooth*` de NVRAM.
- `--tether android` inclui o HoRNDIS para o recovery usar a rede de um celular por ancoragem USB.
- `--identity-from CONFIG.plist` mantém serial, MLB, UUID e ROM do `config.plist` de uma EFI já em uso, para que a EFI regerada conserve a mesma identidade SMBIOS.

---

## Fluxo de Instalação

```text
Máquina de destino (qualquer Linux)
 └─ sudo ./fzmacinstall.sh --collect > destino.json       perfil v3 (+ tabelas ACPI com root)
     │
Máquina que grava (Linux, root)
 └─ sudo ./fzmacinstall.sh  →  1) disco físico  →  perfil 1 (esta máquina) ou 2 (JSON do destino)
     ├─ plan      situação por componente, versão do macOS, rede do recovery, vídeo, menu, partições
     ├─ build     EFI do OpenCore a partir do Sample.plist  →  validação interna  →  ocvalidate
     ├─ recovery  recovery da Apple via macrecovery.py, com verificação
     └─ gravação  GPT: EFI · CATREC · MACOS  →  confirmação digitando o caminho  →  releitura
         │
A máquina de destino boota pelo disco externo
 └─ menu do OpenCore  →  CATREC (recovery da Apple)
     └─ Utilitário de Disco: formatar a partição do macOS em APFS
         └─ Reinstalar macOS  →  boots seguintes: escolher o volume do macOS instalado
             └─ opcional: mac/fzmac-first-boot.command · mac/fzmac-issue.command
```

---

## Uso

Na **máquina de destino**, com qualquer Linux (use `sudo` para incluir as tabelas ACPI do SSDT sob medida do trackpad I2C):

```bash
sudo ./fzmacinstall.sh --collect > destino.json
```

Na **máquina que vai gravar o disco**, como root:

```bash
sudo ./fzmacinstall.sh
sudo ./fzmacinstall.sh --hostname NOME   # o mesmo, com o nome do computador no macOS já informado
```

As opções 1, 2 e 6 (quando a `CATREC` é gravada) perguntam o nome do computador (hostname) do novo macOS junto com os ajustes do primeiro boot; Enter usa `rluf-macos`. Com `--hostname` o nome não é perguntado, e é preparado mesmo que você pule os outros ajustes. O `fzmac-first-boot.command` aplica o nome quando você o executa no macOS.

Menu principal: `1)` disco físico ou externo bootável, `2)` arquivo de imagem `.img`, `3)` gravar imagem pronta em um disco, `4)` testar o boot de um disco ou imagem numa VM, `5)` montar o pacote opcional para abrir uma issue, `6)` disco que já tem outro sistema (você escolhe o espaço livre ou a partição, até sem formato, para o macOS; o OpenCore pode ir para a partição EFI que o disco já tem). Na opção 1, escolha o perfil `1` (esta máquina) ou `2` (JSON do destino). O instalador analisa o hardware, pergunta a versão do macOS, a rede do recovery, o modo de vídeo, o menu e o particionamento, pede a confirmação **digitando o caminho do disco**, grava e relê o que gravou.

**Opção 6, ao lado de um Linux/Windows existente (ex.: o NVMe interno):** num disco GPT, o instalador lista todos os lugares onde o macOS pode ir: cada trecho livre de 1 GiB ou mais e cada partição que não está em uso, com tamanho, nome e conteúdo, inclusive a partição criada antes no cfdisk ou no gparted e deixada sem formato. Você escolhe pelo número onde fica a `MACOS` (sem formato; o macOS formata em APFS) e onde fica a `CATREC` (FAT32, recovery da Apple, ferramentas de `mac/`): no início do mesmo destino (Enter) ou noutro item da lista. A partição EFI, as reservadas e as montadas aparecem à parte e nunca são tocadas; partição com sistema de arquivos só é usada depois de você digitar o caminho dela. A `CATREC` nasce com o dobro do tamanho do recovery mais 1 GiB reservado para o SystemRescue. O caminho indicado, Enter em cada pergunta, cria `CATREC` + `MACOS` e põe o OpenCore na partição EFI que o disco já tem: o disco passa a instalar e iniciar o macOS sozinho. Só `MACOS` é a escolha de quem já tem o instalador do macOS em outro disco. O OpenCore vai para a pasta própria `EFI/OC`, com uma opção de boot do firmware para `\EFI\OC\OpenCore.efi` no fim da ordem de boot, e o sistema já instalado continua iniciando primeiro. Do que já está na partição EFI nada é alterado (`EFI/BOOT` e a pasta do sistema instalado ficam como estão); antes de qualquer gravação, a partição EFI inteira é copiada para a pasta de trabalho e a cópia é conferida; uma entrada que esconde o disco interno do macOS (`class-code` `FFFFFFFF`) é oferecida para retirada na cópia. A tabela GPT é escrita pelo `sgdisk` quando ele funciona no sistema (testado antes num disco de teste) e, senão, pelo `sfdisk`; a cópia da tabela é conferida restaurando-a num disco de teste, e o instalador para se ela não bater. Ele pede que você digite o caminho do disco, confere no fim que as outras partições não mudaram e que o kernel vê as novas, e mostra como voltar (`sgdisk --load-backup=ARQUIVO DISCO` ou `sfdisk --no-reread DISCO < ARQUIVO`). Sem OpenCore no disco, o boot continua sendo pelo disco ou pendrive que você já usa; o `config.plist` dele não pode esconder o disco de destino.

**Versão exata do macOS (ex.: Sequoia 15.8.3):** o recovery da Apple instala a versão mais recente que ela entrega. Num macOS que já roda, `bash mac/fzmac-sequoia.command 15.8.3` confere se a Apple oferece a versão, baixa o instalador completo (`softwareupdate --fetch-full-installer`), formata só a partição que você digitar (APFS, nome `Apple`) e abre o instalador; a escolha do disco e a licença da Apple ficam com você, na janela do instalador.

Depois de bootar pelo disco: no menu do OpenCore escolha o recovery (`CATREC`), formate a partição do macOS em APFS no Utilitário de Disco e use Reinstalar macOS. Nos boots seguintes, escolha o volume do macOS instalado. No modo por etapas, segure `ESPAÇO` para ver todas as entradas.

Outros pontos de entrada:

```bash
sudo ./fzmacinstall.sh --menu DISPOSITIVO [staged|manual]  # mostra ou troca o menu do OpenCore de um disco pronto
sudo ./fzmacinstall.sh --check-target DISPOSITIVO          # só informa se pode ser destino; não grava nada
sudo ./fzmacinstall.sh --issue [DISPOSITIVO]               # pacote de diagnóstico + link de issue (opcional; só lê)
python3 fzmac_hw.py plan --profile destino.json            # relatório por componente, sem tocar em disco
python3 fzmac_bootdiag.py logs --oc /caminho/raiz-da-EFI   # classifica os logs de boot do OpenCore
```

> [!WARNING]
> **Esta ferramenta apaga um disco inteiro.** A opção 1 reparticiona o dispositivo escolhido (GPT: `EFI`, `CATREC`, `MACOS`). Discos montados, partições e discos em uso por LVM, RAID, LUKS, ZFS ou bcache são recusados, assim como dispositivos loop/LVM sem `FZ_ALLOW_VIRTUAL=1`, e a gravação só começa depois que você **digita o caminho do dispositivo**. Mesmo assim, confira o dispositivo duas vezes, mantenha backup do que houver no disco de destino e nos discos internos da máquina, e tenha à mão uma opção de boot que funcione. `--hide-nvme` esconde o NVMe interno do macOS durante a instalação para proteger um Linux/Windows já instalado.

---

## Framework de Desenvolvimento

- **Um ramo por versão de release**: `release/vN.NN`, criado a partir da tag e guardado como histórico, versionamento e backup. A `main` só muda por pull request.
- **Testes que rodam o instalador de verdade**: o `tests/option6.sh` conduz a opção 6 num disco de imagem com um firmware de teste (14 casos, 83 verificações) e não toca em disco real; o planejador é conferido em seis perfis de hardware.
- **CI em todo pull request**: shell (`bash -n`, `shellcheck`), Python 3.9, 3.12 e 3.13, opção 6 em FAT32 com a tabela escrita pelo `sgdisk` e pelo `sfdisk`, o pacote da release, e o programa do primeiro boot num macOS 15 de verdade quando ele muda.
- **Release por tag**: enviar `vN.NN` testa, empacota e publica, com as notas tiradas do [`CHANGELOG.md`](CHANGELOG.md).
- **Documentação como parte da mudança**: um `README.md` em cada pasta, o aviso de licença em cada arquivo e o [`AGENTS.md`](AGENTS.md) com as regras para pessoas e agentes de IA que mexem no código.

---

## Mapa do Repositório

| Caminho | Conteúdo |
|---|---|
| [`fzmacinstall.sh`](fzmacinstall.sh) | Instalador interativo (root): proteção de disco, particionamento, gravação com releitura, alternância de menu, relato de issue, teste de boot em VM |
| [`fzmac_hw.py`](fzmac_hw.py) | `collect` (v3), `plan`, `build`, `validate`, `menu`, `ai-review`; `--identity-from` |
| [`fzmac_bootdiag.py`](fzmac_bootdiag.py) | `logs` e `adjust` (`slide`, `ProvideMaxSlide`, `ForceExitBootServices`) |
| [`fzmac_video_exp.py`](fzmac_video_exp.py) | `make`, `arm`, `remove` do experimento de GPU isolado em `EFI/OCX` |
| [`fzmac_issue.py`](fzmac_issue.py) | `pack`, `stages`, `warning`: pacote de diagnóstico e issue opcional já preenchida no GitHub (seriais mantidos por padrão, `--mask` para trocá-los) |
| [`mac/`](mac/) | `README.txt` (o que cada programa faz; vai para a pasta `fzmac` da `CATREC`), `fzmac-issue.command`, `fzmac-first-boot.command`, `fzmac-ssh.command` e `fzmac-sequoia.command` (versão exata do Sequoia numa partição), para rodar no macOS instalado (bash 3.2, sem Python nem internet) |
| [`tests/first-boot.sh`](tests/first-boot.sh) | Teste do programa do primeiro boot num macOS descartável (GitHub Actions `macos-15`): SSH ligado e desligado, entrada com a chave, fuso, nome |
| [`tests/option6.sh`](tests/option6.sh) | Teste da opção 6 num disco de imagem: espaço livre ou partições existentes, `sgdisk` ou `sfdisk`, OpenCore na partição EFI existente, opção de boot do firmware (rodar como root; também roda no CI) |
| [`tests/profiles/`](tests/profiles/) | Perfis de teste: `pop-real`, `walker02-real`, `pv01-real` e os sintéticos `papaimach-b360`, `ryzen-rx580`, `z390-rx580` |
| [`tests/evidence/pop-real/`](tests/evidence/pop-real/) | Evidências do hardware real: 12 logs do OpenCore, tabelas ACPI, perfil, plano e `config.plist` usados |
| [`tests/evidence/`](tests/evidence/) | Capturas do menu, do recovery, do Utilitário de Disco e das etapas da instalação |
| [`CHANGELOG.md`](CHANGELOG.md) | Histórico de mudanças (formato Keep a Changelog) |
| [`AGENTS.md`](AGENTS.md) | Regras e comandos de teste para agentes de IA no repositório |
| [`AUTHORS.md`](AUTHORS.md) | Autoria e direitos autorais, e o que uma redistribuição tem de manter |
| [`CREDITS.md`](CREDITS.md) | Componentes de terceiros, origens e licenças |
| [`CITATION.cff`](CITATION.cff) · [`.zenodo.json`](.zenodo.json) | Como citar o projeto: autor, ORCID, licença e origens; dados do registro no Zenodo. DOI de todas as versões: [10.5281/zenodo.25739039](https://doi.org/10.5281/zenodo.25739039) |

---

## Requisitos

- **Máquina que grava:** Linux com `bash`, `python3` (3.7+, só biblioteca padrão), `sgdisk`, `mkfs.vfat`, `losetup`, `wipefs`, `blockdev`, `udevadm`, `lsblk`, `findmnt`, `sha256sum` e `curl`; acesso de root; acesso à rede para baixar o recovery da Apple, o OpenCore e os kexts (guardados em cache na pasta de trabalho).
- **Opcional:** `iasl` (`acpica-tools`) para SSDTs sob medida (`SSDT-CPUR-FZ`, `SSDT-I2CSTA-FZ`); `qemu-system-x86_64` para o teste de boot em VM; o SDK `anthropic` do Python e uma credencial para o `ai-review` opcional.
- **Disco de destino:** o instalador avisa abaixo de 40 GiB para a partição do macOS, o menor tamanho que o projeto testou.

---

## Créditos e Licenças

- **OpenCore**, `ocvalidate`, `macserial`, `macrecovery.py`, `HfsPlus.efi` (OcBinaryData) e os kexts **Lilu**, **VirtualSMC**, **WhateverGreen**, **AppleALC**, **IntelMausi**, **NVMeFix**, **VoodooPS2**, **AppleMCEReporterDisabler**: [acidanthera](https://github.com/acidanthera).
- Guias da **Dortania**: [OpenCore Install Guide](https://dortania.github.io/OpenCore-Install-Guide/) e [Getting Started With ACPI](https://github.com/dortania/Getting-Started-With-ACPI) (SSDTs prontos).
- Patches de kernel do **AMD Vanilla**: [AMD-OSX/AMD_Vanilla](https://github.com/AMD-OSX/AMD_Vanilla). Forma do Tahoe de dois deles: bytes do `probeBusGated` de ExtremeXT com Penguin766 ([#212](https://github.com/AMD-OSX/AMD_Vanilla/pull/212), patch de CaseySJ) e bytes de `thread_invoke`/`thread_dispatch` de laobamac ([#215](https://github.com/AMD-OSX/AMD_Vanilla/pull/215), patch de Visual).
- **VoodooI2C** e satélites: [VoodooI2C/VoodooI2C](https://github.com/VoodooI2C/VoodooI2C) · **ECEnabler**: [1Revenger1/ECEnabler](https://github.com/1Revenger1/ECEnabler) · **HoRNDIS**: [TomHeaven/HoRNDIS](https://github.com/TomHeaven/HoRNDIS).
- **RealtekRTL8111**, **LucyRTL8125Ethernet**, **AtherosE2200Ethernet**: [Mieze](https://github.com/Mieze).
- **AirPort_RTW88** e o pacote da pilha Wi-Fi antiga do Sonoma em diante: [xnoah222/Realtek-AirPort-Family](https://github.com/xnoah222/Realtek-AirPort-Family) · **AMFIPass**: dhinakg · **BlueToolFixup**: [acidanthera/BrcmPatchRAM](https://github.com/acidanthera/BrcmPatchRAM) · **RealtekBluetoothFirmware** (thegwchr), cópia do [HarveyYasuo/hp-14-em0021la-sequoia](https://github.com/HarveyYasuo/hp-14-em0021la-sequoia).
- **KVM-Opencore** (perfil de teste em VM): [thenickdude/KVM-Opencore](https://github.com/thenickdude/KVM-Opencore).
- Cada componente mantém a sua própria licença; todos são baixados das releases originais na hora do build.

**Licença deste projeto:** [GPL-2.0](LICENSE), como declaram os cabeçalhos dos arquivos-fonte. Autoria e o que uma redistribuição tem de manter: [`AUTHORS.md`](AUTHORS.md). Terceiros: [`CREDITS.md`](CREDITS.md).

---

## Repositórios Relacionados

- [**RLuf/hackintosh-radeon-610m**](https://github.com/RLuf/hackintosh-radeon-610m): Metal 3D e composição de tela pela GPU na Radeon 610M no macOS Sequoia, no mesmo Lenovo IdeaPad 1 `82X5` que este instalador preparou primeiro. O driver v0044 roda com Metal no Sequoia 15.8.5 instalado por esta ferramenta (23/12/2026). Esse driver fica no repositório dele; o `fzmacinstall` em si continua gerando a 610M com vídeo básico em framebuffer.
- [**RLuf/fzmacscript**](https://github.com/RLuf/fzmacscript): Mac OS X 10.6 legado em máquinas virtuais no Proxmox VE.

---

fzmacinstall, de **Roger Luft** ([@RLuf](https://github.com/RLuf)) · [GPL-2.0](LICENSE) · autoria em [AUTHORS.md](AUTHORS.md) · créditos em [CREDITS.md](CREDITS.md) · fonte: <https://github.com/RLuf/fzmacinstall>

---

RECOMMENDATION: To make research, lookups and fast switching between models, programs and agents easier — try building incredible automations with proactive, reactive agents — I use and recommend, as an extension developer and contributor, RAYCAST for Windows/Mac: https://raycast.com/?via=rlufree
