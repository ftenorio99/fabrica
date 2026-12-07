#!/usr/bin/env bash
# Testa a proteção da main com um HOME temporário e repositórios locais, sem
# rede: instala os hooks do git com scripts/setup-githooks.sh, faz commits e
# pushes de verdade e confere as checagens do PreToolUse.
# Uso: scripts/test-protect-main.sh [caminho do hook PreToolUse]
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
setup_script="$script_dir/setup-githooks.sh"
source_dir="$(realpath "$script_dir/../githooks")"
hook="$(realpath "${1:-$script_dir/../hooks/protect-main.sh}")"
[[ -f "$hook" ]] || { echo "test-protect-main: hook não encontrado em $hook" >&2; exit 1; }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# Isola a configuração global do git no HOME de teste.
unset GIT_CONFIG_GLOBAL XDG_CONFIG_HOME GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
export HOME="$tmp/home" GIT_CONFIG_NOSYSTEM=1
mkdir -p "$HOME"
git config --global user.name teste
git config --global user.email teste@exemplo.com
git config --global init.defaultBranch main
dest="$HOME/.config/fabrica/githooks"
version="$(sed -n 's/^ *"version": *"\([^"]*\)".*/\1/p' "$script_dir/../.claude-plugin/plugin.json")"

failures=0 total=0

# result <ok: 0|1> <CA> <descrição>
result() {
  total=$((total + 1))
  local label="${3//$'\n'/⏎}"
  label="${label//$tmp/<tmp>}"
  if (( $1 == 0 )); then
    printf 'ok      %-4s %s\n' "$2" "$label"
  else
    failures=$((failures + 1))
    printf 'FALHOU  %-4s %s\n' "$2" "$label"
  fi
}

# ---------------------------------------------------------------------------
# CA5: scripts/setup-githooks.sh

[[ $(bash "$setup_script" --check) == ausente ]]
result $? CA5 "--check sem instalação: ausente"

bash "$setup_script" >/dev/null
[[ $(git config --global core.hooksPath) == "$dest" ]]
result $? CA5 "instalação define o core.hooksPath global"

ok=0
for f in "$source_dir"/*; do
  [[ -x "$dest/${f##*/}" ]] && cmp -s "$f" "$dest/${f##*/}" || ok=1
done
[[ $(cat "$dest/VERSION") == "$version" ]] || ok=1
result $ok CA5 "copia todos os hooks, executáveis, e o VERSION $version"

snapshot() { cat "$HOME/.gitconfig"; ls -l --time-style=+ "$dest"; }
before=$(snapshot)
bash "$setup_script" >/dev/null
[[ $(snapshot) == "$before" ]]
result $? CA5 "rodar de novo não muda nada"

[[ $(bash "$setup_script" --check) == ok ]]
result $? CA5 "--check instalado: ok"

# SPEC-246: VERSION 0.0.0 com o CONTENTS.sha256 na versão atual e uma entrada
# faltando é uma pasta danificada; a versão comprovada é a maior das duas.
echo 0.0.0 >"$dest/VERSION"
rm "$dest/pre-push"
[[ $(bash "$setup_script" --check) == "reparado $version" && -x "$dest/pre-push" && $(cat "$dest/VERSION") == "$version" ]]
result $? CA5 "--check com VERSION antigo e entrada faltando: reparado $version e copia de novo"

git config --global core.hooksPath /outra/ferramenta
bash "$setup_script" >/dev/null 2>&1
[[ $? -ne 0 && $(git config --global core.hooksPath) == /outra/ferramenta ]]
result $? CA5 "com outro core.hooksPath global: erro e nada muda"

[[ $(bash "$setup_script" --check) == ausente && $(git config --global core.hooksPath) == /outra/ferramenta ]]
result $? CA5 "--check com outro core.hooksPath: ausente, sem alterar"

bash "$setup_script" --force >/dev/null
[[ $(git config --global core.hooksPath) == "$dest" ]]
result $? CA5 "--force troca o core.hooksPath"

# ---------------------------------------------------------------------------
# Repositórios de teste, com os hooks instalados:
#   main      com commit, main em checkout, remoto com main; branch feat
#   wt        worktree do repositório main, na branch feature
#   master    com commit, master em checkout
#   empty     sem nenhum commit, remoto sem nenhuma branch
#   chain     na branch feat/x, com hooks próprios em .git/hooks
setup() {
  git init -q --bare "$tmp/remote.git"
  git init -q "$tmp/main"
  git -C "$tmp/main" remote add origin "$tmp/remote.git"
  git init -q -b master "$tmp/master"
  git -C "$tmp/master" commit -q --no-verify --allow-empty -m inicial
  git init -q "$tmp/empty"
  git init -q --bare "$tmp/empty-remote.git"
  git -C "$tmp/empty" remote add origin "$tmp/empty-remote.git"
  git init -q -b feat/x "$tmp/chain"
}
setup || { echo "test-protect-main: falhou ao criar os repositórios de teste" >&2; exit 1; }
MAIN=$tmp/main WT=$tmp/wt EMPTY=$tmp/empty CHAIN=$tmp/chain

# run <dir> <comando>: roda o comando num bash, como o Claude faria. A saída
# de erro fica em $tmp/err.
run() { (cd "$1" && bash -c "$2") >/dev/null 2>"$tmp/err"; }
head_of() { git -C "$1" rev-parse -q --verify "${2:-HEAD}"; }

# CA3: commit inicial e primeiro push passam.
run "$MAIN" 'git commit --allow-empty -m inicial'
result $? CA3 "commit inicial num repositório novo na main"
run "$MAIN" 'git push -q -u origin main'
result $? CA3 "primeiro push da main, ainda ausente no remoto"
git -C "$MAIN" branch -q feat
git -C "$MAIN" worktree add -q -b feature "$WT"

# CA1: commit na main falha em todas as formas, e a main não muda.
# deny_commit <dir> <comando>
deny_commit() {
  local before after
  before=$(head_of "$1")
  run "$1" "$2"
  local rc=$?
  after=$(head_of "$1")
  [[ $rc -ne 0 && $before == "$after" ]] && grep -q "Commit direto na '" "$tmp/err"
  result $? CA1 "falha: $2"
}
deny_commit "$MAIN" 'git commit --allow-empty -m x'
deny_commit "$MAIN" 'bash -c "git -c user.name=\"b\" commit --allow-empty -m x"'
deny_commit "$MAIN" 'eval git commit --allow-empty -m x'
deny_commit "$MAIN" "cd /; W=$MAIN; git -C \$W commit --allow-empty -m x"
deny_commit "$MAIN" "timeout 5 bash -c 'git commit --allow-empty -m x'"
deny_commit "$MAIN" 'bash -c "$(echo git) commit --allow-empty -m x"'
deny_commit "$MAIN" "bash -c 'git -c user.name='\\''b'\\'' commit --allow-empty -m x'"
deny_commit "$MAIN" 'git commit --amend --allow-empty -m y'
deny_commit "$tmp/master" 'git commit --allow-empty -m x'

git -C "$WT" commit -q --allow-empty -m "na feature"
deny_commit "$MAIN" 'git merge --no-ff -m m feature'
git -C "$MAIN" merge --abort 2>/dev/null

# CA3: fora da main, o commit passa.
before=$(head_of "$WT")
run "$WT" 'git commit --allow-empty -m "na worktree"'
[[ $? -eq 0 && $(head_of "$WT") != "$before" ]]
result $? CA3 "commit numa worktree de feature, com o clone principal na main"
run "$MAIN" 'git switch -q feat && git commit --allow-empty -m "na feat" && git switch -q main'
result $? CA3 "commit numa branch de feature"

# CA2: push para a main que já existe no remoto falha.
git -C "$MAIN" commit -q --no-verify --allow-empty -m "local na main"
remote_main=$(git -C "$tmp/remote.git" rev-parse main)
# deny_push <comando>
deny_push() {
  run "$MAIN" "$1"
  local rc=$?
  [[ $rc -ne 0 && $(git -C "$tmp/remote.git" rev-parse -q --verify main) == "$remote_main" ]] \
    && grep -q "Push para a main bloqueado" "$tmp/err"
  result $? CA2 "falha: $1"
}
deny_push 'git push origin main'
deny_push 'git push origin HEAD:main'
deny_push 'git push'
deny_push 'git push origin :main'
deny_push 'git push origin feat:refs/heads/main'
run "$MAIN" 'git push -q origin feat'
[[ $? -eq 0 && $(git -C "$tmp/remote.git" rev-parse feat) == $(head_of "$MAIN" feat) ]]
result $? CA2 "passa: git push origin feat, com a main em checkout"

# CA14 (SPEC-182): numa worktree criada pelo issue-worktree.sh, commit e push
# da feature passam, e o push para a main feito dela é recusado.
ISSUE_WT="$(cd "$MAIN" && bash "$script_dir/issue-worktree.sh" ensure 5 fix/5-x 2>/dev/null | tail -n 1)"
before=$(head_of "$ISSUE_WT")
run "$ISSUE_WT" 'git commit --allow-empty -m "na worktree da issue"'
[[ $? -eq 0 && $(head_of "$ISSUE_WT") != "$before" ]]
result $? CA14 "commit na worktree da issue (.worktrees/5)"
run "$ISSUE_WT" 'git push -q -u origin fix/5-x'
[[ $? -eq 0 && $(git -C "$tmp/remote.git" rev-parse fix/5-x) == $(head_of "$ISSUE_WT") ]]
result $? CA14 "push da branch da issue a partir da worktree"
run "$ISSUE_WT" 'git push origin HEAD:main'
[[ $? -ne 0 && $(git -C "$tmp/remote.git" rev-parse main) == "$remote_main" ]] && grep -q "Push para a main bloqueado" "$tmp/err"
result $? CA14 "git push origin HEAD:main a partir da worktree é recusado"
for c in 'git commit --no-verify -m x' 'git commit -m x'; do
  expected=allow
  [[ $c == *no-verify* ]] && expected=deny
  if jq -n --arg c "$c" --arg d "$ISSUE_WT" '{tool_input: {command: $c}, cwd: $d}' |
    bash "$hook" 2>&1 | grep -q '"permissionDecision": *"deny"'; then got=deny; else got=allow; fi
  [[ $got == "$expected" ]]
  result $? CA14 "protect-main.sh na worktree da issue, $expected: $c"
done

run "$EMPTY" 'git commit --allow-empty -m inicial && git push -q origin main'
result $? CA3 "commit inicial e primeiro push num repositório sem remoto"

# CA4: os hooks do próprio repositório continuam rodando, encadeados.
cat >"$CHAIN/.git/hooks/pre-commit" <<EOF
#!/bin/sh
touch "$tmp/pre-commit-rodou"
EOF
cat >"$CHAIN/.git/hooks/commit-msg" <<EOF
#!/bin/sh
grep -q mensagem "\$1" && touch "$tmp/commit-msg-rodou"
EOF
cat >"$CHAIN/.git/hooks/pre-push" <<EOF
#!/bin/sh
cat >"$tmp/pre-push-stdin"
EOF
chmod +x "$CHAIN/.git/hooks/"*
run "$CHAIN" 'git commit --allow-empty -m mensagem'
[[ $? -eq 0 && -f $tmp/pre-commit-rodou ]]
result $? CA4 "pre-commit do repositório roda"
[[ -f $tmp/commit-msg-rodou ]]
result $? CA4 "commit-msg do repositório roda, com o argumento"
git init -q --bare "$tmp/chain-remote.git"
git -C "$CHAIN" remote add origin "$tmp/chain-remote.git"
run "$CHAIN" 'git push -q origin feat/x'
[[ $? -eq 0 ]] && grep -q "^refs/heads/feat/x [0-9a-f]* refs/heads/feat/x 0*$" "$tmp/pre-push-stdin"
result $? CA4 "pre-push do repositório roda, com o mesmo stdin"
printf '#!/bin/sh\nexit 1\n' >"$CHAIN/.git/hooks/pre-commit"
before=$(head_of "$CHAIN")
run "$CHAIN" 'git commit --allow-empty -m mensagem'
[[ $? -ne 0 && $(head_of "$CHAIN") == "$before" ]]
result $? CA4 "pre-commit do repositório que falha impede o commit"

# Push para a branch em checkout com updateInstead continua atualizando a
# worktree: não pode haver entrada push-to-checkout.
git init -q "$tmp/dest"
git -C "$tmp/dest" commit -q --allow-empty -m inicial
git -C "$tmp/dest" switch -q -c feat/y
git -C "$tmp/dest" config receive.denyCurrentBranch updateInstead
git clone -q "$tmp/dest" "$tmp/src"
echo conteudo >"$tmp/src/f"
git -C "$tmp/src" add f
git -C "$tmp/src" commit -q -m f
run "$tmp/src" 'git push -q origin feat/y'
[[ $? -eq 0 && -f $tmp/dest/f && -z $(git -C "$tmp/dest" status --porcelain) ]]
result $? CA4 "push com updateInstead atualiza a worktree do destino"

# pre-receive do repositório de destino roda, com o stdin do git.
printf '#!/bin/sh\ncat >"%s/pre-receive-stdin"\n' "$tmp" >"$tmp/chain-remote.git/hooks/pre-receive"
chmod +x "$tmp/chain-remote.git/hooks/pre-receive"
run "$CHAIN" 'git switch -q -c feat/z && git commit --no-verify --allow-empty -m z && git push -q origin feat/z'
grep -q " refs/heads/feat/z$" "$tmp/pre-receive-stdin" 2>/dev/null
result $? CA4 "pre-receive do remoto local roda, com o mesmo stdin"

# ---------------------------------------------------------------------------
# CA6: checagens do PreToolUse.

# check <esperado: deny|allow> <comando> [HOME] [rótulo]
check() {
  local expected=$1 command=$2 home=${3:-$HOME} label=${4:-CA6} got
  if jq -n --arg c "$command" --arg d "$MAIN" '{tool_input: {command: $c}, cwd: $d}' |
    HOME=$home bash "$hook" 2>&1 | grep -q '"permissionDecision": *"deny"'; then
    got=deny
  else
    got=allow
  fi
  [[ $got == "$expected" ]]
  result $? "$label" "$expected: $command"
}
check deny 'git commit --no-verify -m x'
check deny 'git push --no-verify origin main'
check deny 'git commit -n -m x'
check deny 'git commit -nm x'
check deny 'git commit -an -m x'
check deny $'git commit --allow-empty -m x \\\n  -n'
check deny 'git -c core.hooksPath=/dev/null commit -m x'
check deny 'git config --global --unset core.hooksPath'
check deny 'git --config-env=core.hookspath=X commit -m x'
check deny 'GIT_CONFIG_GLOBAL=/dev/null git commit -m x'
check deny 'GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/x git commit -m x'
check deny 'HOME=/tmp git commit -m x'
check deny 'export XDG_CONFIG_HOME=/tmp; git commit -m x'
check deny 'rm -rf ~/.config/fabrica/githooks'
check deny 'gh pr create --title t --body "não use --no-verify"'
check allow "$(printf 'git commit -m "$(cat <<%sEOF%s\nfeat: adiciona x\n\nCo-Authored-By: t <t@t>\nEOF\n)"' "'" "'")"
# B29: prefixos do --no-verify e consultas legítimas de leitura (NAT-P0.1).
for c in 'git commit --no-veri -m x' 'git commit --no-verif -m x' 'git push --no-veri origin main' \
  'git config --global --get core.hooksPath && git config --global core.hooksPath /tmp/x' \
  'ls ~/.config/fabrica/githooks && rm -rf ~/.config/fabrica/githooks'; do
  check deny "$c" "" B29
done
for c in 'git commit --no-verbose -m x' 'echo $HOME' 'cd ~ && ls' 'printenv HOME' 'env | grep PATH' \
  'env FOO=1 make test' 'git config --global user.name x' 'git config --list' 'unset HOMEBREW_X' \
  'cp .env.example .env -i' 'git log --remotes' 'git add --renormalize .' 'env -C /tmp ls' \
  'git config --global --get core.hooksPath' 'grep -rn GIT_CONFIG docs/' 'ls ~/.config/fabrica/githooks'; do
  check allow "$c" "" B29
done
# B31: o hook fica no núcleo do ADR 0002. unset, env e seções do git config,
# trazidos pela #29, passam: são sabotagem, fora do modelo de ameaça.
for c in 'git commit --no-verify -m x' 'git commit -nm x' 'git config --global core.hooksPath /tmp/x' \
  'GIT_CONFIG_GLOBAL=/dev/null git commit -m x' 'HOME=/tmp git commit -m x' \
  'rm -rf ~/.config/fabrica/githooks'; do
  check deny "$c" "" B31
done
for c in 'env -u DATABASE_URL -u BETTER_AUTH_SECRET pnpm build' 'env -i PATH=$PATH make test' \
  'unset HOME' 'git config --global --remove-section alias' 'npx tsc -p tsconfig.json --removeComments' \
  'unset -v XDG_CONFIG_HOME' 'env - make test' 'env --unset=HOME make test' \
  'git config rename-section alias x' 'git config --global --rem alias'; do
  check allow "$c" "" B31
done
check allow 'git log -n 5'
check allow 'git push -u origin feat/x'
check allow 'echo "git commit"'
check allow 'git commit -m x && git log -n 1'
check allow 'ls'
check deny 'git commit -m x' "$tmp/sem-hooks"
check deny 'git push origin feat/x' "$tmp/sem-hooks"
check allow 'ls -la' "$tmp/sem-hooks"
mkdir -p "$tmp/sem-hooks"
jq -n --arg c 'git commit -m x' '{tool_input: {command: $c}}' | HOME=$tmp/sem-hooks bash "$hook" |
  grep -q 'não estão instalados. Rode /fabrica:setup'
result $? CA6 "sem hooks: mensagem de instalação"

# CA15 (SPEC-262): `store reconcile` do review-result.py vindo do agente.
# Camada defensiva, não prova de autoridade humana (ver o comentário no hook).
for c in 'python3 scripts/review-result.py store reconcile --nonce a --motivo x' \
  'python3 /home/u/projetos/fabrica/scripts/review-result.py store reconcile --issue 1' \
  'python3   scripts/review-result.py   store    reconcile   --nonce a' \
  $'python3\tscripts/review-result.py\tstore\treconcile' \
  'scripts/review-result.py store --custodia /tmp/c reconcile --nonce a' \
  'cd scripts && python3 review-result.py store reconcile --nonce a' \
  "bash -c 'python3 review-result.py store reconcile --nonce a'" \
  'python3 "$CLAUDE_PLUGIN_ROOT/scripts/review-result.py" store reconcile --nonce a' \
  'python3 review-result.py store "reconcile" --nonce a' \
  'FOO=1 python3 review-result.py store reconcile' \
  $'python3 scripts/review-result.py \\\n  store reconcile --nonce a' \
  'python3 review-result.py store reconcile'; do
  check deny "$c" "" CA15
done
for c in 'python3 scripts/review-result.py store reserve --retomar --nonce a' \
  'python3 scripts/review-result.py store put --reserva a --entrada e' \
  'python3 scripts/review-result.py store snapshot --saida s' \
  'python3 scripts/review-result.py gate --catalogo' \
  'python3 other.py store reconcile --nonce a' \
  'echo store reconcile' 'git log --grep reconcile' \
  'python3 scripts/review-result.py gate --resultado r; echo store reconcile'; do
  check allow "$c" "" CA15
done
[[ $(jq -n --arg c 'python3 scripts/review-result.py store reconcile --nonce a' '{hookEventName: "PreToolUse", toolCall: {name: "run_command", args: {CommandLine: $c}}}' | bash "$hook" 2>&1 | jq -r .decision) == deny ]]
result $? CA15 "agy: store reconcile também é recusado, no formato do Antigravity"

# CA15, pré-filtro de desempenho: o hook só chama o grep da CA15 quando o
# comando contém review-result, store e reconcile. A versão anterior à
# otimização é o mesmo hook sem o pré-filtro; as duas precisam dar a mesma
# saída, byte a byte, nos dois formatos de entrada.
pre_hook="$tmp/protect-main-sem-prefiltro.sh"
python3 - "$hook" "$pre_hook" <<'PY'
import sys
s = open(sys.argv[1]).read()
old = ('if [[ $flat == *review-result* && $flat == *store* && $flat == *reconcile* ]] &&\n'
       '  grep -Eq "review-result')
if s.count(old) != 1:
    sys.exit(1)
open(sys.argv[2], "w").write(s.replace(old, 'if grep -Eq "review-result', 1))
PY
result $? CA15 "pré-filtro: a versão sem pré-filtro sai do hook atual"

a40=$(head -c 40000 /dev/zero | tr '\0' a)
st40=$(printf 'store %.0s' $(seq 6600))
# Comandos grandes: <esperado>|<rótulo>|<comando>.
big_cases=(
  "allow|40 KB sem relação com a CA15|echo \"$a40\""
  "allow|40 KB do teste de tempo|git commit -m \"$a40\""
  "allow|40 KB com os termos em trechos separados|python3 scripts/review-result.py store snapshot --saida s; echo reconcile \"$a40\""
  "allow|40 KB com review-result e store repetido, sem reconcile|python3 scripts/review-result.py store $st40 snapshot"
  "allow|40 KB com reconcile depois de uma barra vertical, fora do trecho|python3 scripts/review-result.py store --motivo \"$a40\" | reconcile"
  "deny|40 KB com reconcile logo depois de store|python3 scripts/review-result.py store reconcile --nonce a --motivo \"$a40\""
  "deny|40 KB com reconcile no fim do trecho|python3 scripts/review-result.py store --motivo \"$a40\" reconcile"
  "deny|40 KB com continuação de linha antes de store|python3 scripts/review-result.py \\"$'\n'"  store reconcile --motivo \"$a40\""
)
for entry in "${big_cases[@]}"; do
  expected=${entry%%|*} rest=${entry#*|}
  label=${rest%%|*} command=${rest#*|}
  for fmt in claude agy; do
    if [[ $fmt == claude ]]; then
      got=$(jq -n --arg c "$command" '{tool_input: {command: $c}}' | bash "$hook" 2>&1 |
        jq -r '.hookSpecificOutput.permissionDecision // "allow"' 2>/dev/null)
    else
      got=$(jq -n --arg c "$command" '{hookEventName: "PreToolUse", toolCall: {name: "run_command", args: {CommandLine: $c}}}' |
        bash "$hook" 2>&1 | jq -r '.decision // "allow"' 2>/dev/null)
    fi
    [[ ${got:-allow} == "$expected" ]]
    result $? CA15 "$expected ($fmt): $label"
  done
done

# Corpus de equivalência: os casos da CA15 acima, os grandes, bytes UTF-8
# inválidos, espaços Unicode e outras proteções do hook.
equiv_cases=(
  'python3 scripts/review-result.py store reconcile --nonce a --motivo x'
  $'python3\tscripts/review-result.py\tstore\treconcile'
  'scripts/review-result.py store --custodia /tmp/c reconcile --nonce a'
  "bash -c 'python3 review-result.py store reconcile --nonce a'"
  'python3 review-result.py store "reconcile" --nonce a'
  $'python3 scripts/review-result.py \\\n  store reconcile --nonce a'
  'python3 scripts/review-result.py store reserve --retomar --nonce a'
  'python3 other.py store reconcile --nonce a'
  'python3 scripts/review-result.py gate --resultado r; echo store reconcile'
  'python3 scripts/review-result.py store reconciled'
  $'python3 review-result.py\u2003store reconcile'
  $'python3 review-result.py\u00a0store reconcile'
  $'\xff python3 review-result.py store reconcile'
  $'python3 review-result.py store reconcile\xff'
  'git commit --no-verify -m "python3 review-result.py store reconcile"'
  'git -c core.hooksPath=/dev/null commit -m x'
  'echo ok'
)
for entry in "${big_cases[@]}"; do rest=${entry#*|}; equiv_cases+=("${rest#*|}"); done
ok=0 n=0
for c in "${equiv_cases[@]}"; do
  for fmt in claude agy; do
    if [[ $fmt == claude ]]; then
      in_json=$(jq -n --arg c "$c" --arg d "$MAIN" '{tool_input: {command: $c}, cwd: $d}')
    else
      in_json=$(jq -n --arg c "$c" '{hookEventName: "PreToolUse", toolCall: {name: "run_command", args: {CommandLine: $c}}}')
    fi
    a=$(bash "$hook" <<<"$in_json" 2>&1; echo "rc=$?")
    b=$(bash "$pre_hook" <<<"$in_json" 2>&1; echo "rc=$?")
    n=$((n + 1))
    [[ $a == "$b" ]] || { ok=1; echo "  divergência ($fmt): ${c:0:80}" >&2; }
  done
done
result $ok CA15 "pré-filtro: mesma saída com e sem o pré-filtro em $n entradas (Claude Code e Antigravity)"

# O pré-filtro evita o grep da CA15 nos comandos sem os três literais. Um grep
# de PATH registra as chamadas, sem depender do tempo da máquina.
shim="$tmp/shim-grep"
mkdir -p "$shim"
real_grep=$(command -v grep)
printf '#!/usr/bin/env bash\nprintf "%%s\\n" "$*" >>"%s"\nexec "%s" "$@"\n' "$tmp/grep.log" "$real_grep" >"$shim/grep"
chmod +x "$shim/grep"
ca15_greps() {
  : >"$tmp/grep.log"
  jq -n --arg c "$1" '{tool_input: {command: $c}}' | PATH="$shim:$PATH" bash "$hook" >/dev/null 2>&1
  "$real_grep" -c 'review-result' "$tmp/grep.log"
}
[[ $(ca15_greps "echo \"$a40\"") == 0 ]]
result $? CA15 "pré-filtro: 40 KB sem relação não chama o grep da CA15"
[[ $(ca15_greps "git commit -m \"$a40\"") == 0 ]]
result $? CA15 "pré-filtro: o comando do teste de tempo não chama o grep da CA15"
[[ $(ca15_greps "python3 scripts/review-result.py store snapshot --saida s; echo reconcile \"$a40\"") == 1 ]]
result $? CA15 "pré-filtro: com os três literais, o grep da CA15 roda"
[[ $(ca15_greps "python3 scripts/review-result.py store reconcile --motivo \"$a40\"") == 1 ]]
result $? CA15 "pré-filtro: na recusa, o grep da CA15 roda"

# CA25 (SPEC-107): FABRICA_GITHOOKS_DEST é o destino dos hooks quando existe.
# dec <comando> [VAR=valor...]: deny ou allow, com o ambiente dado ao hook.
dec() {
  local cmd=$1; shift
  jq -n --arg c "$cmd" --arg d "$MAIN" '{tool_input: {command: $c}, cwd: $d}' |
    env "$@" bash "$hook" 2>&1 | grep -q '"permissionDecision": *"deny"' && echo deny || echo allow
}
[[ $(dec 'git commit -m x' FABRICA_GITHOOKS_DEST="$dest") == allow ]]
result $? CA25 "destino da variável igual ao global: commit passa"
[[ $(dec 'git commit -m x' FABRICA_GITHOOKS_DEST="$tmp/outro") == deny ]]
result $? CA25 "destino da variável diferente do global: commit é negado"
[[ $(dec 'git push origin feat/x' FABRICA_GITHOOKS_DEST="$tmp/outro") == deny ]]
result $? CA25 "destino diferente: push é negado"
[[ $(dec 'git commit -m x' FABRICA_GITHOOKS_DEST=) == allow ]]
result $? CA25 "variável vazia: vale o caminho do usuário"
[[ $(dec 'git commit -m x') == allow ]]
result $? CA25 "sem a variável: vale o caminho do usuário"
[[ $(dec 'echo FABRICA_GITHOOKS_DEST' FABRICA_GITHOOKS_DEST="$dest") == deny ]]
result $? CA25 "comando que cita FABRICA_GITHOOKS_DEST é negado"

# B150: contrato do Antigravity. O comando vem em toolCall.args.CommandLine e
# a negativa sai como {decision, reason}, sem o hookSpecificOutput.
# agy_input <comando>
agy_input() {
  jq -n --arg c "$1" --arg d "$MAIN" \
    '{hookEventName: "PreToolUse", cwd: $d, toolCall: {id: "t1", name: "run_command", args: {CommandLine: $c}}}'
}
# check_agy <esperado: deny|allow> <comando> [HOME]
check_agy() {
  local expected=$1 command=$2 home=${3:-$HOME} out got=allow
  out=$(agy_input "$command" | HOME=$home bash "$hook" 2>&1)
  if [[ -n $out ]]; then
    got=inválido
    [[ $(jq -r '.decision + " " + (has("hookSpecificOutput") | tostring)' <<<"$out" 2>/dev/null) == "deny false" ]] && got=deny
  fi
  [[ $got == "$expected" ]]
  result $? B150 "agy $expected: $command"
}
for c in 'git commit --no-verify -m x' 'git push --no-verify origin main' 'git commit -nm x' \
  'git -c core.hooksPath=/dev/null commit -m x' 'GIT_CONFIG_GLOBAL=/dev/null git commit -m x' \
  'HOME=/tmp git commit -m x' 'rm -rf ~/.config/fabrica/githooks'; do
  check_agy deny "$c"
done
for c in 'ls' 'git log -n 5' 'git push -u origin feat/x' 'git commit -m x && git log -n 1'; do
  check_agy allow "$c"
done
check_agy deny 'git commit -m x' "$tmp/sem-hooks"
check_agy allow 'ls -la' "$tmp/sem-hooks"
claude_reason=$(jq -n --arg c 'git commit -n -m x' '{tool_input: {command: $c}}' | bash "$hook" |
  jq -r '.hookSpecificOutput.permissionDecisionReason')
[[ -n $claude_reason && $(agy_input 'git commit -n -m x' | bash "$hook" | jq -r '.reason') == "$claude_reason" ]]
result $? B150 "agy: o motivo é o mesmo do Claude Code"
[[ -z $(jq -n '{hookEventName: "PreToolUse", toolCall: {name: "view_file", args: {AbsolutePath: "/tmp/x"}}}' | bash "$hook" 2>&1) ]]
result $? B150 "agy: ferramenta sem CommandLine passa sem saída"

# ---------------------------------------------------------------------------
# SPEC-204, CA10 a CA13: Edit, Write e MultiEdit nos arquivos de configuração
# do git. fdec <ferramenta> <file_path> [cwd] [VAR=valor...]: deny, allow (sem
# saída) ou "saída inesperada".
R=$tmp/frepo
git init -q "$R"
mkdir -p "$R/src" "$R/config" "$R/.github" "$R/docs" "$R/.git/worktrees/wt1" "$R/.git/modules/sub"
touch "$R/.git/config.worktree" "$R/.git/worktrees/wt1/config.worktree" "$R/.git/modules/sub/config"
config_msg="Este arquivo é a configuração do git; editá-lo pode desligar os hooks que protegem a main. Se for intencional, edite você mesmo no terminal."
fdec() {
  local tool=$1 file=$2 cwd=${3:-$R} out
  shift 3 2>/dev/null || shift $#
  out=$(jq -n --arg t "$tool" --arg f "$file" --arg d "$cwd" \
    '{tool_name: $t, tool_input: {file_path: $f, content: "x"}, cwd: $d}' | env "$@" bash "$hook" 2>&1)
  if [[ -z $out ]]; then
    echo allow
  elif [[ $(jq -r '.hookSpecificOutput.permissionDecision + "|" + .hookSpecificOutput.permissionDecisionReason' <<<"$out" 2>/dev/null) == "deny|$config_msg" ]]; then
    echo deny
  else
    echo "saída inesperada: $out"
  fi
}
# fcheck <esperado> <CA> <rótulo> <ferramenta> <file_path> [cwd] [VAR=valor...]
fcheck() {
  local expected=$1 ca=$2 label=$3; shift 3
  [[ $(fdec "$@") == "$expected" ]]
  result $? "$ca" "$expected: $label"
}

for tool in Edit Write MultiEdit; do
  fcheck deny CA10 "$tool em <repo>/.git/config" "$tool" "$R/.git/config"
done
fcheck deny CA10 "<repo>/.git/config.worktree" Write "$R/.git/config.worktree"
fcheck deny CA10 "<repo>/.git/worktrees/<id>/config.worktree" Edit "$R/.git/worktrees/wt1/config.worktree"
fcheck deny CA10 "<repo>/.git/modules/<m>/config" Edit "$R/.git/modules/sub/config"
fcheck deny CA10 "\$HOME/.gitconfig" Write "$HOME/.gitconfig"
fcheck deny CA10 "\$HOME/.config/git/config sem XDG_CONFIG_HOME" Write "$HOME/.config/git/config"
fcheck deny CA10 "\$XDG_CONFIG_HOME/git/config" Write "$tmp/xdg/git/config" "$R" XDG_CONFIG_HOME="$tmp/xdg"
fcheck deny CA10 "arquivo do GIT_CONFIG_GLOBAL" Write "$tmp/global.cfg" "$R" GIT_CONFIG_GLOBAL="$tmp/global.cfg"
fcheck allow CA10 "o mesmo arquivo, sem GIT_CONFIG_GLOBAL, passa" Write "$tmp/global.cfg"
fcheck deny CA10 "arquivo na pasta dos hooks (destino padrão)" Write "$dest/pre-commit"
fcheck deny CA10 "arquivo novo na pasta dos hooks" Write "$dest/post-checkout"
fcheck deny CA10 "arquivo na pasta do FABRICA_GITHOOKS_DEST" Edit "$tmp/jobhooks/pre-push" "$R" FABRICA_GITHOOKS_DEST="$tmp/jobhooks"

ln -s "$R/.git/config" "$tmp/link-config"
ln -s "$R/.git" "$tmp/link-gitdir"
fcheck deny CA11 "caminho relativo .git/config, a partir do cwd" Write ".git/config" "$R"
fcheck deny CA11 "caminho relativo ../frepo/.git/config" Write "../frepo/.git/config" "$R/src"
fcheck deny CA11 "<repo>/src/../.git/config" Edit "$R/src/../.git/config"
fcheck deny CA11 "link simbólico para o .git/config" Write "$tmp/link-config"
fcheck deny CA11 "pasta que é link para o .git" Write "$tmp/link-gitdir/config"
fcheck deny CA11 "caminho que não existe: .git/modules/novo/config" Write "$R/.git/modules/novo/config"
fcheck deny CA11 "caminho que não existe, por link: <link>/worktrees/x/config.worktree" Write "$tmp/link-gitdir/worktrees/x/config.worktree"
ln -s "$HOME" "$tmp/link-home"
fcheck deny CA11 "HOME por link simbólico" Write "$tmp/link-home/.gitconfig"

for f in "$R/src/config" "$R/config/app.yml" "$R/.github/config" "$R/.gitignore" "$R/.gitmodules" \
  "$R/docs/gitconfig.md" "$R/src/commit-push.sh" "src/config"; do
  fcheck allow CA12 "${f#"$R/"}" Write "$f"
  fcheck allow CA12 "${f#"$R/"}, com os hooks não instalados" Write "$f" "$R" HOME="$tmp/sem-hooks"
done

plugin_hooks="$script_dir/../hooks/hooks.json"
[[ $(jq -c '[.hooks.PreToolUse[] | select(.matcher == "Edit|Write|MultiEdit") | .hooks[].command]' "$plugin_hooks") == '["\"${CLAUDE_PLUGIN_ROOT}/hooks/protect-main.sh\"","\"${CLAUDE_PLUGIN_ROOT}/hooks/protect-worktree.sh\""]' ]]
result $? CA13 "hooks.json: Edit|Write|MultiEdit chama protect-main e protect-worktree"
[[ $(jq -c '[.hooks.PreToolUse[] | select(.matcher == "Bash") | .hooks[].command]' "$plugin_hooks") == '["\"${CLAUDE_PLUGIN_ROOT}/hooks/protect-main.sh\"","\"${CLAUDE_PLUGIN_ROOT}/hooks/protect-production.sh\""]' ]]
result $? CA13 "hooks.json: Bash chama as duas proteções com caminhos entre aspas"
for agy_field in Path TargetFile AbsolutePath; do
  agy_out=$(jq -n --arg k "$agy_field" --arg f "$R/.git/config" '{hookEventName: "PreToolUse", toolCall: {name: "write_file", args: {($k): $f}}}' | bash "$hook" 2>&1)
  [[ $(jq -r '.decision + "|" + (has("hookSpecificOutput") | tostring)' <<<"$agy_out" 2>/dev/null) == "deny|false" ]]
  result $? CA13 "agy: ferramenta de arquivo ($agy_field) em .git/config é negada"
done

# NAT-P0.1: fail-closed em JSON inválido, entrada vazia, schema incompatível e falta de jq.
for bad_in in "not-json" "" "[]" '{"tool_name":"Bash","tool_input":{}}' '{"toolCall":{"name":"write_file","args":{"Unknown":"/tmp/x"}}}'; do
  out=$(printf '%s' "$bad_in" | bash "$hook" 2>/dev/null)
  rc=$?
  (( rc == 2 )) || [[ $(jq -r '.decision // .hookSpecificOutput.permissionDecision // ""' <<<"$out" 2>/dev/null) == deny ]]
  result $? P01 "fail-closed: ${bad_in:-<vazio>} (rc=$rc)"
done
mkdir -p "$tmp/nojq"
for b in bash git cat realpath grep; do ln -sf "$(command -v $b)" "$tmp/nojq/$b"; done
printf '%s' '{"tool_input":{"command":"git commit --no-verify"}}' | PATH="$tmp/nojq" "$tmp/nojq/bash" "$hook" >/dev/null 2>&1
[[ $? -eq 2 ]]
result $? P01 "fail-closed: sem jq no PATH sai com código 2"

# NAT-P0.4: expansão de ~/, normalização de core.hooksPath e endurecimento de consultas de leitura.
fcheck deny NATP0 "til em ~/.gitconfig é negado sem eval" Write "~/.gitconfig"
fcheck deny NATP0 "til em ~/.config/fabrica/githooks/pre-commit é negado" Write "~/.config/fabrica/githooks/pre-commit"
out=$(jq -n --arg f "~outro/.gitconfig" --arg d "$R" '{tool_name:"Write",tool_input:{file_path:$f},cwd:$d}' | bash "$hook" 2>&1)
[[ $(jq -r '.hookSpecificOutput.permissionDecision // ""' <<<"$out" 2>/dev/null) == deny ]]
result $? NATP0 "deny: til desconhecido ~outro/.gitconfig é negado"
fcheck allow NATP0 "til em ~/projeto/app.ts é permitido" Write "~/projeto/app.ts"

norm_home="$tmp/norm-home"
mkdir -p "$norm_home/.config/fabrica/githooks" "$norm_home/real-hooks"
ln -s "$norm_home/.config/fabrica/githooks" "$norm_home/link-hooks"
for hp in "~/.config/fabrica/githooks" "~/.config/fabrica/githooks/" "$norm_home/.config/fabrica/githooks/" "$norm_home/link-hooks"; do
  GIT_CONFIG_GLOBAL="$norm_home/.gitconfig" git config --file "$norm_home/.gitconfig" core.hooksPath "$hp"
  [[ $(dec 'git commit -m x' HOME="$norm_home" GIT_CONFIG_GLOBAL="$norm_home/.gitconfig") == allow ]]
  result $? NATP0 "core.hooksPath normalizado ($hp): commit passa"
done

for c in \
  'ls $(git config --global core.hooksPath /tmp/x)' \
  'grep x $(rm -rf ~/.config/fabrica/githooks)' \
  'ls `rm -rf ~/.config/fabrica/githooks`' \
  'grep x <(rm -rf ~/.config/fabrica/githooks)' \
  'git config --global --get core.hooksPath -c core.hooksPath=/tmp/x' \
  'git config --global --get core.hooksPath --edit'; do
  check deny "$c" "" NATP0
done
for c in \
  'cat ~/.config/fabrica/githooks/pre-commit' \
  'stat ~/.config/fabrica/githooks/pre-commit' \
  'readlink -f ~/.config/fabrica/githooks' \
  'git config --global --get-all core.hooksPath'; do
  check allow "$c" "" NATP0
done

# Tempo: comando de 40 KB. Uma execução de aquecimento é descartada e vale a
# mediana de 5, para um pico isolado da máquina não reprovar o caso (#49).
big="git commit -m \"$(head -c 40000 /dev/zero | tr '\0' a)\""
jq -n --arg c "$big" '{tool_input: {command: $c}}' | bash "$hook" >/dev/null
samples=()
for _ in 1 2 3 4 5; do
  start=$(date +%s%N)
  jq -n --arg c "$big" '{tool_input: {command: $c}}' | bash "$hook" >/dev/null
  samples+=("$(( ($(date +%s%N) - start) / 1000000 ))")
done
sorted="$(printf '%s\n' "${samples[@]}" | sort -n | tr '\n' ' ')"
read -r _ _ ms _ <<<"$sorted"
(( ms < 50 ))
result $? CA6 "comando de 40 KB: mediana ${ms} ms em 5 execuções (${sorted% }), limite 50 ms"

echo
if (( failures )); then
  echo "$failures de $total casos falharam."
  exit 1
fi
echo "Todos os $total casos passaram."
