<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# AGENTS.md

Instructions for AI agents working on this repository.

## The project

`fzmacinstall` builds a bootable external disk with macOS (Apple's recovery + OpenCore) and generates the OpenCore EFI for the target hardware. It serves any user and any hardware, not one specific machine.

- `fzmacinstall.sh` (bash, runs as root): menu (install, switch the OpenCore menu, build the issue bundle), disk checks, partitioning, writing with read-back and VM. Option 6 (`mode_free`) lists the destinations of a disk in use (free blocks and partitions not in use, even unformatted), lets the user pick where `MACOS` and `CATREC` go, and can write OpenCore into the EFI partition that disk already has (`esp_open`, `esp_plan`, `esp_write`, `register_oc_option`): only `EFI/OC` is written there, after the whole EFI partition is copied to the work folder and the copy is checked. The GPT layer (`gpt_tool`, `pt_rows`, `pt_free`, `pt_new`, `pt_del`, `pt_set`, `pt_verify`, `pt_backup`) reads the table with `sfdisk --json` and writes it with `sgdisk` when `sgdisk_works` passes, otherwise with `sfdisk`; `pt_backup` stops the installer when the copy of the table does not restore the same partitions.
- `fzmac_hw.py` (Python 3.7+, standard library only): `--identity-from`, `collect`, `plan`, `build`, `validate`, `menu`, `ai-review`.
- `fzmac_bootdiag.py` (Python 3.7+, stdlib): `logs` and `adjust` (`slide`, `ProvideMaxSlide`, `ForceExitBootServices`).
- `fzmac_video_exp.py` (Python 3.7+, stdlib): `make`, `arm`, `remove` for a GPU experiment in an isolated `EFI/OCX` instance.
- `fzmac_issue.py` (Python 3.7+, stdlib): `pack`, `stages`, `warning` for the diagnostic bundle and the optional GitHub issue URL.
- `mac/README.txt` goes to the `fzmac` folder of `CATREC`, and `catrec_readme` in the installer writes the `README.txt` at its root; both are plain ASCII. A new file in `mac/` gets its entry in `mac/README.txt`.
- `mac/fzmac-issue.command`, `mac/fzmac-first-boot.command` and `mac/fzmac-sequoia.command`: scripts to run on the installed macOS (report, first-boot setup of time zone/name/SSH, exact Sequoia version onto a partition). `mac/fzmac-ssh.command` holds the SSH functions, is sourced by the first-boot script and also works alone (`fzmacinstall sshd start|stop|status`). `first_boot_setup` in the installer writes the choices to `fzmac-first-boot.conf` on `CATREC` (`MODE=auto|ask`, `SSH=yes|no`, `TIMEZONE`, `NAME`); `NAME` comes from `--hostname` or from the question, whose default is `DEFAULT_HOSTNAME` (`rluf-macos`); the first-boot script turns SSH on without asking only when the file says `SSH=yes`.

## Working rules

- Everything the user or a contributor reads is in English: screens, file names, configuration keys, commands, comments, tests and workflows. `README.pt-BR.md` is the Portuguese README. The last version with Portuguese screens is v1.15 (branch `release/v1.15`).
- Read the code before changing it. Change only what is needed and check with tests.
- Do not use names or paths tied to a single machine.
- Explain decisions in the code with short comments (source: Dortania guide, OpenCore documentation or the specific kext).
- Never invent values (IDs, quirks, layouts). Cite the source or mark the value as unverified.
- Do not use or embed NootedRed or NootRX: their license forbids use with AI.
- Destructive disk actions require a confirmation typed by the user. A partition with a file system is used only after its path is typed.

## Tests

```bash
bash -n fzmacinstall.sh mac/fzmac-issue.command mac/fzmac-first-boot.command mac/fzmac-sequoia.command tests/first-boot.sh
python3 -m py_compile fzmac_hw.py fzmac_bootdiag.py fzmac_video_exp.py fzmac_issue.py
for p in tests/profiles/*.json; do python3 fzmac_hw.py plan --profile "$p"; done
python3 tests/amd-tahoe.py   # the two AMD Vanilla kernel patches that changed in macOS 26 Tahoe
sudo tests/option6.sh        # option 6 on a 3 GiB disk image, with a test firmware; touches no real disk
sudo FZ_GPT_TOOL=sfdisk tests/option6.sh   # the same cases with the table written by sfdisk
```

Any change to `mac/fzmac-first-boot.command` or `mac/fzmac-ssh.command` must keep `tests/first-boot.sh` passing (it changes the machine; `.github/workflows/first-boot.yml` runs it on `macos-15`).

Any change to `mode_free` or to the functions it calls must keep `tests/option6.sh` passing and add a check for the new behavior. In a container without a FAT driver, `FZ_TEST_NO_FAT=1` swaps FAT for ext4 inside the test only.

Build and validate a test EFI (reuses or downloads OpenCore and the kexts into the cache):

```bash
python3 fzmac_hw.py build \
  --profile tests/evidence/pop-real/profile-used.json \
  --acpi-dir tests/evidence/pop-real/acpi-linux \
  --os catalina --i2c-hid --hfs apple --max-slide 154 --xosi \
  --out /tmp/efi-test --cache /tmp/fzmac-cache
python3 fzmac_hw.py validate --efi /tmp/efi-test --sample /tmp/fzmac-cache/oc-*/Docs/Sample.plist
```

Real-hardware evidence lives in `tests/evidence/pop-real/`. The knowledge base of the specialist agent lives in `tests/agente/kb/`.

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
- A project that enters or leaves `CREDITS.md`, or a change of author or license, also changes `CITATION.cff` and `.zenodo.json`; Zenodo archives every release with the data of `.zenodo.json` and gives it a permanent DOI.
- Never version `lab/`, local history folders (`archived/`, `historico/`) or secrets.
