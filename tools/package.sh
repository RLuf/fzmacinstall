#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# package.sh — builds the distribution package in dist/
#   fzmacinstall-<version>.tar.gz   (installer, Python tools and macOS utilities)
#   SHA256SUMS
# usage: tools/package.sh <version>
set -euo pipefail

VER=${1:?usage: tools/package.sh <version>}
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="$ROOT/dist"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
rm -rf "$DIST"; mkdir -p "$DIST"

# the installer looks for the tools and the mac/ folder next to itself (dirname of fzmacinstall.sh)
FILES=(fzmacinstall.sh fzmac_hw.py fzmac_bootdiag.py fzmac_video_exp.py fzmac_issue.py mac
       README.md README.pt-BR.md CHANGELOG.md AUTHORS.md CREDITS.md CITATION.cff .zenodo.json LICENSE)

P="$STAGE/fzmacinstall-$VER"
mkdir -p "$P"
(cd "$ROOT" && cp -r --parents "${FILES[@]}" "$P/")
chmod +x "$P"/fzmacinstall.sh "$P"/fzmac_*.py "$P"/mac/*.command
tar -C "$STAGE" -czf "$DIST/fzmacinstall-$VER.tar.gz" "fzmacinstall-$VER"

(cd "$DIST" && sha256sum ./*.tar.gz > SHA256SUMS)
ls -l "$DIST"; cat "$DIST/SHA256SUMS"
