#!/usr/bin/env bash
# Confere o encadeamento editorial que os harnesses carregam na revisão Next.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
skill="$root/skills/revisar/SKILL.md"
publicar="$root/skills/revisar/publicar.md"
estados="$root/skills/status/estados.md"

if rg -n 'coordenacao[.]md|modo-gate[.]txt|review-(input|result|execution)[.]py' "$skill" "$publicar"; then
  exit 1
fi
rg -Fq 'issue-state.py pr <lista-pr.json>' "$skill"
rg -Fq 'Só rode o leitor se o `gh` tiver saído com 0.' "$skill"
rg -Fq 'Repita a consulta da associação antes de' "$skill"
rg -Fq 'No máximo **duas rodadas de correção**' "$skill"
rg -Fq 'publicar.md#6-ci-labels-e-resposta-no-pr' "$skill"
rg -Fq '### Conferir a base' "$publicar"
rg -Fq 'releia a aprovação e confirme que o head local, o head do PR, o parecer e a evidência de CI' "$publicar"
rg -Fq 'publish-screenshots.sh' "$publicar"
rg -Fiq 'esta skill **nunca faz merge**' "$skill"
rg -Fq 'O fechamento do PR mantém a worktree e a branch local disponíveis' "$estados"
rg -Fq '`pr-associacao-ambigua`:' "$estados"
rg -Fq '`pr-consulta-inconclusiva`:' "$estados"
printf '%s\n' 'ok: associação do PR, aprovação, parecer por head, CI, base, telas e portão humano'
