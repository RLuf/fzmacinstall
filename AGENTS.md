# AGENTS.md

Instruções para agentes de IA que trabalham neste repositório.

## O projeto

`fzmacinstall` cria um disco externo bootável com macOS (recovery da Apple + OpenCore) e gera a EFI do OpenCore para o hardware de destino. Serve para qualquer usuário e qualquer hardware, não para uma máquina específica.

- `fzmacinstall.sh` (bash, roda como root): menu (instalar, alternar menu do OpenCore, gerar pacote de issue), checagens de disco, particionamento, gravação com releitura e VM.
- `fzmac_hw.py` (Python 3.7+, só biblioteca padrão): `--identity-from`, `collect`, `plan`, `build`, `validate`, `menu`, `ai-review`.
- `fzmac_bootdiag.py` (Python 3.7+, stdlib): `logs` e `ajustar` (`slide`, `ProvideMaxSlide`, `ForceExitBootServices`).
- `fzmac_video_exp.py` (Python 3.7+, stdlib): `make`, `arm`, `remove` para experimento de GPU em instância isolada `EFI/OCX`.
- `fzmac_issue.py` (Python 3.7+, stdlib): `pack`, `stages`, `warning` para pacote diagnóstico e URL opcional de issue no GitHub.
- `mac/fzmac-issue.command`, `mac/fzmac-primeiro-boot.command` e `mac/fzmac-sequoia.command`: scripts para executar no macOS (relato, configuração inicial de fuso/nome/SSH e instalação de uma versão exata do Sequoia numa partição).
- Wi-Fi e Bluetooth Realtek (`realtek_wireless`, `copy_realtek`, `realtek_config` no `fzmac_hw.py`): só no `build`, por ID detectado e versão do macOS (Wi-Fi do 14 em diante, Bluetooth do 12). O `Kernel/Block` do `IOSkywalkFamily` nunca entra sem o AirPort_RTW88 e a pilha antiga: sem eles o macOS fica sem rede. O `RealtekBluetoothFirmware` vem de uma cópia fixada por SHA-256 (o repositório original saiu do GitHub).
- Opção 6 (`mode_free`): só acrescenta partições no espaço livre de um disco GPT em uso; nunca altera as existentes. Teste com imagem: `FZ_ALLOW_VIRTUAL=1`, disco loop com GPT e `FZ_RECOVERY_DIR` apontando para um recovery de teste.

## Regras de trabalho

- Ler o código antes de alterar. Mudar só o necessário e conferir com testes.
- Não usar nomes ou caminhos presos a uma máquina só.
- Explicar decisões no código com comentários curtos (fonte: guia da Dortania, documentação do OpenCore ou kext específico).
- Nunca inventar valores (IDs, quirks, layouts). Citar a fonte ou marcar como não verificado.
- Não usar nem embutir NootedRed ou NootRX: a licença deles proíbe uso com IA.
- Ações destrutivas em disco exigem confirmação digitada pelo usuário.

## Testes

```bash
bash -n fzmacinstall.sh mac/fzmac-issue.command mac/fzmac-primeiro-boot.command mac/fzmac-sequoia.command
python3 -m py_compile fzmac_hw.py fzmac_bootdiag.py fzmac_video_exp.py fzmac_issue.py
for p in tests/perfis/*.json; do python3 fzmac_hw.py plan --profile "$p"; done
```

Gerar e validar uma EFI de teste (reutiliza ou baixa OpenCore e kexts no cache):

```bash
python3 fzmac_hw.py build \
  --profile tests/evidencias/pop-real/perfil-usado.json \
  --acpi-dir tests/evidencias/pop-real/acpi-linux \
  --os catalina --i2c-hid --hfs apple --max-slide 154 --xosi \
  --out /tmp/efi-teste --cache /tmp/fzmac-cache
python3 fzmac_hw.py validate --efi /tmp/efi-teste --sample /tmp/fzmac-cache/oc-*/Docs/Sample.plist
```

Evidências de hardware real ficam em `tests/evidencias/pop-real/`. A base de conhecimento do agente especialista fica em `tests/agente/kb/`.

## Fluxo de Git

- Mensagens de commit convencionais (`feat:`, `fix:`, `docs:`, `chore:`).
- Toda mudança relevante atualiza `AGENTS.md`, `CHANGELOG.md`, `README.md` (English) e `README.pt-BR.md`; mudou um README, mude o outro.
- Versão estável recebe tag anotada `vN.NN`, com o CHANGELOG atualizado e testes executados. `VERSION=` no `fzmacinstall.sh` tem de ser igual à tag (sem o `v`); o push da tag dispara o `.github/workflows/release.yml`, que testa, empacota com `tools/package.sh` e publica a release com as notas do CHANGELOG (a release falha sem entrada da versão).
- CI em `.github/workflows/ci.yml`; `dist/` é gerado e não se versiona.
- Ponto de recuperação (branch `backup/AAAA-MM-DD-contexto`, tag ou bundle) antes de qualquer operação destrutiva.
- Em pull requests, pedir revisão de Jules, GitHub Copilot e Gemini Code Assist.
- Nunca versionar `lab/`, pastas de histórico local (`archived/`, `historico/`) nem segredos.
- Release também por disparo manual do workflow `Release` (Actions → Release → Run workflow, campo `tag` = `vN.NN`): o GitHub cria a tag no commit da `main` e publica.
