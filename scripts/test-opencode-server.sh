#!/usr/bin/env bash
# Testa as funções de avaliação e normalização de caminhos do opencode/server.ts.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$script_dir/.." && pwd)"
server="$root/opencode/server.ts"

if ! command -v node >/dev/null 2>&1; then
  echo "test-opencode-server: node não encontrado" >&2
  exit 1
fi

# Variáveis herdadas não podem alterar o resultado: XDG_CONFIG_HOME absoluto
# desvia o destino esperado pelo hooksInstalled(), e o protect-worktree.sh libera
# escrita sob um TMPDIR ou FABRICA_TMP_DIR próprio, onde a fixture não pode nascer.
unset XDG_CONFIG_HOME TMPDIR FABRICA_TMP_DIR

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

mkdir -p "$tmp/node_modules/@opencode/plugin" "$tmp/home/.config/fabrica/githooks" "$tmp/repo"
cat >"$tmp/node_modules/@opencode/plugin/package.json" <<'EOF'
{"name":"@opencode/plugin","type":"module","exports":"./index.mjs"}
EOF
cat >"$tmp/node_modules/@opencode/plugin/index.mjs" <<'EOF'
export const Plugin = { define: (x) => x };
export const Skill = { ID: { make: (x) => x }, Name: { make: (x) => x } };
EOF

cp "$server" "$tmp/server.ts"
ln -s "$root/hooks" "$tmp/hooks"

export HOME="$tmp/home"
export GIT_CONFIG_GLOBAL="$tmp/home/.gitconfig"
git config --global user.name teste
git config --global user.email teste@exemplo.com
git config --global core.hooksPath "~/.config/fabrica/githooks/"

git init -q -b main "$tmp/repo"
git -C "$tmp/repo" commit -q --allow-empty -m base
git -C "$tmp/repo" worktree add -q "$tmp/repo/.worktrees/7" -b feat/7
mkdir -p "$tmp/repo/.worktrees/7/sub"

cat >"$tmp/run.mjs" <<'EOF'
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, symlinkSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.argv[2]).href);
const root = process.argv[3];
const home = process.env.HOME;
const wt7 = join(process.argv[4], ".worktrees", "7");
const mainRepo = process.argv[4];

// 1. evaluateEdit falha fechado quando resources está vazio, ausente ou inválido.
for (const bad of [[], undefined, null, "arquivo.ts", [""], ["   "], [null], [123], ["~outro/x"]]) {
  const res = mod.evaluateEdit(root, bad, wt7, true);
  assert.equal(res.deny, true, `esperava deny para resources=${JSON.stringify(bad)}`);
}

// 2. evaluateEdit falha fechado com cwd vazio ou inválido.
for (const badCwd of ["", "   ", null, undefined]) {
  const res = mod.evaluateEdit(root, ["sub/ok.ts"], badCwd, true);
  assert.equal(res.deny, true, `esperava deny para cwd=${JSON.stringify(badCwd)}`);
}

// 3. Operações legítimas dentro da worktree com recursos válidos são preservadas.
assert.equal(mod.evaluateEdit(root, ["sub/ok.ts"], wt7, true).deny, false);
assert.equal(mod.evaluateEdit(root, [join(wt7, "sub", "ok.ts")], wt7, true).deny, false);

// 4. Expansão de ~ e ~/... em claudeGuard e evaluateEdit (incluindo ~ sozinho).
assert.ok(mod.claudeGuard("edit", ["~/.claude/settings.json"], home, wt7));
assert.equal(mod.evaluateEdit(root, ["~/.claude/settings.json"], wt7, true).deny, true);
assert.equal(mod.evaluateEdit(root, ["~/.gitconfig"], wt7, true).deny, true);
assert.equal(mod.evaluateEdit(root, ["~"], wt7, true).deny, true);

// 5. Symlink dentro da worktree apontando para ~/.claude é negado.
symlinkSync(join(home, ".claude"), join(wt7, "lnk-claude"));
assert.equal(mod.evaluateEdit(root, [join(wt7, "lnk-claude", "x")], wt7, true).deny, true);

// 6. hooksInstalled normaliza ~/ e barra final em core.hooksPath.
assert.equal(mod.hooksInstalled(home), true);

// 7. XDG_CONFIG_HOME absoluto muda o destino esperado; relativo é ignorado.
const setHooksPath = (value) => execFileSync("git", ["config", "--global", "core.hooksPath", value]);
process.env.XDG_CONFIG_HOME = join(home, "xdg");
assert.equal(mod.hooksInstalled(home), false);
setHooksPath(join(home, "xdg", "fabrica", "githooks"));
assert.equal(mod.hooksInstalled(home), true);
process.env.XDG_CONFIG_HOME = "relativo";
assert.equal(mod.hooksInstalled(home), false);
setHooksPath("~/.config/fabrica/githooks/");
assert.equal(mod.hooksInstalled(home), true);

console.log("Todos os testes do opencode/server.ts passaram.");
EOF

mkdir -p "$tmp/home/.claude"
NODE_PATH="$tmp/node_modules" node "$tmp/run.mjs" "$tmp/server.ts" "$tmp" "$tmp/repo"
