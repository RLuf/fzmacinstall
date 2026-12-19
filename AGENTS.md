<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# AGENTS.md

Instructions for AI agents working on this repository.

## The project

`fzmacinstall` builds a bootable external disk with macOS (Apple's recovery + OpenCore) and generates the OpenCore EFI for the target hardware. It serves any user and any hardware, not one specific machine.

- `fzmacinstall.sh` (bash, runs as root): menu (install, switch the OpenCore menu, build the issue bundle), disk checks, partitioning, writing with read-back and VM. Option 6 (`mode_free`) lists the destinations of a disk in use (free blocks and partitions not in use, even unformatted), lets the user pick where `MACOS` and `CATREC` go, and can write OpenCore into the EFI partition that disk already has (`esp_open`, `esp_plan`, `esp_write`, `register_oc_option`): only `EFI/OC` is written there, after the whole EFI partition is copied to the work folder and the copy is checked. The GPT layer (`gpt_tool`, `pt_rows`, `pt_free`, `pt_new`, `pt_del`, `pt_set`, `pt_verify`, `pt_backup`) reads the table with `sfdisk --json` and writes it with `sgdisk` when `sgdisk_works` passes, otherwise with `sfdisk`; `pt_backup` stops the installer when the copy of the table does not restore the same partitions.
- `fzmac_hw.py` (Python 3.7+, standard library only): `--identity-from`, `collect`, `plan`, `build`, `validate`, `menu`, `ai-review`.
- `fzmac_bootdiag.py` (Python 3.7+, stdlib): `logs` and `ajustar` (`slide`, `ProvideMaxSlide`, `ForceExitBootServices`).
- `fzmac_video_exp.py` (Python 3.7+, stdlib): `make`, `arm`, `remove` for a GPU experiment in an isolated `EFI/OCX` instance.
- `fzmac_issue.py` (Python 3.7+, stdlib): `pack`, `stages`, `warning` for the diagnostic bundle and the optional GitHub issue URL.
- `mac/fzmac-issue.command`, `mac/fzmac-primeiro-boot.command` and `mac/fzmac-sequoia.command`: scripts to run on the installed macOS (report, first-boot setup of time zone/name/SSH, exact Sequoia version onto a partition).

## Working rules

- Read the code before changing it. Change only what is needed and check with tests.
- Do not use names or paths tied to a single machine.
- Explain decisions in the code with short comments (source: Dortania guide, OpenCore documentation or the specific kext).
- Never invent values (IDs, quirks, layouts). Cite the source or mark the value as unverified.
- Do not use or embed NootedRed or NootRX: their license forbids use with AI.
- Destructive disk actions require a confirmation typed by the user. A partition with a file system is used only after its path is typed.

## Tests

```bash
bash -n fzmacinstall.sh mac/fzmac-issue.command mac/fzmac-primeiro-boot.command mac/fzmac-sequoia.command
python3 -m py_compile fzmac_hw.py fzmac_bootdiag.py fzmac_video_exp.py fzmac_issue.py
for p in tests/perfis/*.json; do python3 fzmac_hw.py plan --profile "$p"; done
sudo tests/opcao6.sh        # option 6 on a 3 GiB disk image, with a test firmware; touches no real disk
sudo FZ_GPT_TOOL=sfdisk tests/opcao6.sh   # the same cases with the table written by sfdisk
```

Any change to `mode_free` or to the functions it calls must keep `tests/opcao6.sh` passing and add a check for the new behavior. In a container without a FAT driver, `FZ_TEST_NO_FAT=1` swaps FAT for ext4 inside the test only.

Build and validate a test EFI (reuses or downloads OpenCore and the kexts into the cache):

```bash
python3 fzmac_hw.py build \
  --profile tests/evidencias/pop-real/perfil-usado.json \
  --acpi-dir tests/evidencias/pop-real/acpi-linux \
  --os catalina --i2c-hid --hfs apple --max-slide 154 --xosi \
  --out /tmp/efi-teste --cache /tmp/fzmac-cache
python3 fzmac_hw.py validate --efi /tmp/efi-teste --sample /tmp/fzmac-cache/oc-*/Docs/Sample.plist
```

Real-hardware evidence lives in `tests/evidencias/pop-real/`. The knowledge base of the specialist agent lives in `tests/agente/kb/`.

## Standing rules (Roger Luft, 2026-12-17)

- Inconsistent information (a file, a note, the changelog, the state file) is corrected the moment it is found, and the correction is recorded.
- Every release follows the same standard: documentation, changelog and a new version number; English as the main language; a coherent license notice naming Roger Luft wherever possible.
- Each folder that is not self-explanatory carries a `README.md` saying what it holds and how to use it.
- New files start with the notice `SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf>`.

## Git flow

- Conventional commit messages (`feat:`, `fix:`, `docs:`, `chore:`).
- Every relevant change updates `AGENTS.md`, `CHANGELOG.md`, `README.md` (English, the main one) and `README.pt-BR.md`; when one README changes, change the other.
- A stable version gets an annotated `vN.NN` tag, with the changelog updated and the tests run. `VERSION=` in `fzmacinstall.sh` must equal the tag (without the `v`); pushing the tag triggers `.github/workflows/release.yml`, which tests, packages with `tools/package.sh` and publishes the release with the notes taken from the changelog (the release fails without an entry for the version).
- The release can also be started by hand from the `Release` workflow (Actions → Release → Run workflow, field `tag` = `vN.NN`): GitHub creates the tag on the `main` commit and publishes.
- CI in `.github/workflows/ci.yml` (shell, Python, option 6 on a disk image, package); `dist/` is generated and is not versioned.
- Every release version has its own branch, `release/vN.NN` (the tag's number), kept as history, versioning and backup. Before any change, make sure the branch of the current release exists on GitHub and work on a branch for the next version. `main` changes only through a pull request.
- Never version `lab/`, local history folders (`archived/`, `historico/`) or secrets.
