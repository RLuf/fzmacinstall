#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# package-ssh.sh — makes fzmac-ssh.zip, only with mac/fzmac-ssh.command and its permission to run
# usage: tools/package-ssh.sh OUTPUT_FOLDER
set -euo pipefail
OUT=${1:?usage: tools/package-ssh.sh OUTPUT_FOLDER}
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
cp "$ROOT/mac/fzmac-ssh.command" "$STAGE/"; chmod 755 "$STAGE/fzmac-ssh.command"
rm -f "$OUT/fzmac-ssh.zip"
(cd "$STAGE" && zip -q -X "$OUT/fzmac-ssh.zip" fzmac-ssh.command)
ls -l "$OUT/fzmac-ssh.zip"
