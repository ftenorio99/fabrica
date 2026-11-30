#!/usr/bin/env bash
# Prova a resolução da CLI a partir das árvores de distribuição, sem iniciar agentes.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fixture="$root/scripts/fixtures/metrics-diagnostic/historico-253.json"
printf '[]\n' >"$tmp/comments.json"
mkdir -m 0700 "$tmp/packages"
python3 -I "$root/codex/build-plugin.py" --source "$root" --output "$tmp/packages/codex" >/dev/null

metrics=(costs.py diagnostic_input.py durations.py quality.py SKILL.md)
for harness in claude opencode antigravity; do
  mkdir -p "$tmp/packages/$harness/skills/metricas"
  for resource in "${metrics[@]}"; do
    cp "$root/skills/metricas/$resource" "$tmp/packages/$harness/skills/metricas/$resource"
  done
done
mkdir "$tmp/packages/claude/.claude-plugin" "$tmp/packages/opencode/opencode"
cp "$root/.claude-plugin/plugin.json" "$tmp/packages/claude/.claude-plugin/"
cp "$root/opencode/server.ts" "$tmp/packages/opencode/opencode/"
# O servidor procura skills/<nome>/SKILL.md na raiz, vizinha de opencode/.
grep -Eq 'join\(root, "skills", folder, "SKILL.md"\)' "$tmp/packages/opencode/opencode/server.ts"
# A fixture Antigravity reproduz a posição relativa dos auxiliares após conversão.
# O teste não executa o conversor nem uma sessão nativa.

cd "$tmp"
python3 -B "$root/skills/metricas/costs.py" "$tmp/comments.json" - >"$tmp/legacy"
for format in json text; do
  python3 -B "$root/skills/metricas/costs.py" --diagnostic "$fixture" --format "$format" >"$tmp/$format"
done
python3 -B "$root/skills/metricas/costs.py" --diagnostic "$fixture" --format text --summary >"$tmp/summary"
for path in "$tmp/packages/claude" "$tmp/packages/opencode" "$tmp/packages/antigravity" "$tmp/packages/codex/plugins/fabrica"; do
  entry="$path/skills/metricas/costs.py"
  python3 -B "$entry" "$tmp/comments.json" - | cmp - "$tmp/legacy"
  for format in json text; do
    python3 -B "$entry" --diagnostic "$fixture" --format "$format" | cmp - "$tmp/$format"
  done
  python3 -B "$entry" --diagnostic "$fixture" --format text --summary | cmp - "$tmp/summary"
  printf 'ok %s\n' "${path#"$tmp/packages/"}"
done
