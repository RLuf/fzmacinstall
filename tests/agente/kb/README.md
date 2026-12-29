<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Base de conhecimento fzmacinstall

Formato pensado para busca (RAG): uma entrada por problema, sempre com **sintoma, causa, correção, resultado, fontes**.

| Caminho | Conteúdo |
|---------|----------|
| `index.json` | Todas as entradas em JSON (id, título, status, tags, sintoma, causa, correção, resultado, fontes) |
| `entries/NNNN-slug.md` | A mesma entrada em Markdown |
| `machines/*.json` | Fatos, inferências a confirmar, incógnitas, decisões e tentativas por máquina |
| `playbooks/*.md` | Árvores sintoma -> próxima hipótese |
| `reports/*.md` | Relatórios de progresso datados |
| `sources.md` | Fontes consultadas e como foram lidas |

## Status usados

- `corrigido-no-patch`: bug do gerador reproduzido e corrigido em `fzmac_hw.patch` (validado por build + ocvalidate, não em hardware)
- `hipotese`: correção plausível ainda não testada na máquina
- `decisao` / `procedimento` / `restricao`: escolha de projeto, roteiro ou limite a respeitar
- `aberto-sem-solucao`: não há correção conhecida
- `caminhos-definidos`: há alternativas, nenhuma testada

## Como registrar uma tentativa

1. Acrescentar em `machines/<id>.json -> attempts`: data, build (flags), onde parou, evidência (foto/log), conclusão.
2. Se virou conhecimento reutilizável, criar `entries/NNNN-slug.md` e a entrada correspondente em `index.json`.
3. Atualizar o `status` da entrada antiga quando uma hipótese for confirmada ou descartada.
