<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# tools/ — release packaging

| Item | What it is |
|---|---|
| `package.sh` | Builds the distribution package in `dist/`: `fzmacinstall-<version>.tar.gz` (installer, Python tools, the macOS utilities under `mac/`, the READMEs, the changelog, `LICENSE`, `AUTHORS.md` and `CREDITS.md`) and `SHA256SUMS`. |

## How to use

```bash
tools/package.sh 1.13     # version without the leading "v"
```

The release workflow (`.github/workflows/release.yml`) calls it when a `vN.NN` tag is pushed. `dist/` is generated and is not versioned.
