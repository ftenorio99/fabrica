#!/usr/bin/env bash
# Testa o hook hooks/protect-worktree.sh com repositórios descartáveis.
# Uso: scripts/test-protect-worktree.sh [caminho do hook]
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
hook="$(realpath "${1:-$script_dir/../hooks/protect-worktree.sh}")"
[[ -f "$hook" ]] || { echo "test-protect-worktree: hook não encontrado em $hook" >&2; exit 1; }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

unset GIT_CONFIG_GLOBAL XDG_CONFIG_HOME GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE CLAUDE_PROJECT_DIR FABRICA_TMP_DIR TMPDIR
export HOME="$tmp/home" GIT_CONFIG_NOSYSTEM=1
mkdir -p "$HOME"
git config --global user.name teste
git config --global user.email teste@exemplo.com
git config --global init.defaultBranch main

failures=0 total=0
result() {
  total=$((total + 1))
  if (( $1 == 0 )); then
    printf 'ok      %-6s %s\n' "$2" "$3"
  else
    failures=$((failures + 1))
    printf 'FALHOU  %-6s %s\n' "$2" "$3"
  fi
}

R="$tmp/repo"
git init -q -b main "$R"
git -C "$R" commit -q --allow-empty -m base
git -C "$R" worktree add -q "$R/.worktrees/7" -b feat/7
git -C "$R" worktree add -q "$R/.worktrees/8" -b feat/8
WT7="$R/.worktrees/7"
WT8="$R/.worktrees/8"
mkdir -p "$WT7/sub" "$R/sub"

# cdec <tool> <file> <cwd> [env...]
cdec() {
  local tool=$1 file=$2 cwd=$3 out rc
  shift 3 2>/dev/null || shift $#
  out=$(jq -n --arg t "$tool" --arg f "$file" --arg c "$cwd" \
    '{tool_name: $t, tool_input: {file_path: $f}, cwd: $c}' | env "$@" bash "$hook" 2>"$tmp/stderr")
  rc=$?
  if (( rc == 0 )) && [[ -z $out ]]; then
    echo allow
  elif (( rc == 0 )) && [[ $(jq -r '.hookSpecificOutput.permissionDecision // ""' <<<"$out" 2>/dev/null) == deny ]]; then
    echo deny
  elif (( rc == 2 )); then
    echo block
  else
    echo "unexpected(rc=$rc):$out"
  fi
}

check() {
  local exp=$1 ca=$2 label=$3; shift 3
  [[ $(cdec "$@") == "$exp" ]]
  result $? "$ca" "$exp: $label"
}

# Dentro da worktree da sessão (wt7)
check allow WT7 "arquivo novo na wt7 (absoluto)" Write "$WT7/novo.txt" "$WT7"
check allow WT7 "arquivo novo aninhado inexistente" Write "$WT7/a/b/c.ts" "$WT7"
check allow WT7 "caminho relativo na wt7" Edit "sub/app.ts" "$WT7"
check allow WT7 "caminho relativo com .. dentro da wt7" Edit "../novo.txt" "$WT7/sub"

# Fora da worktree da sessão (wt7)
check deny WT7 "checkout principal (absoluto)" Write "$R/app.txt" "$WT7"
check deny WT7 "worktree de outra issue (wt8)" Write "$WT8/app.txt" "$WT7"
check deny WT7 "relativo ../../app.txt escapa para o principal" Write "../../app.txt" "$WT7"
check deny WT7 "relativo ../8/app.txt escapa para outra worktree" Write "../8/app.txt" "$WT7"
check deny WT7 "/tmp irrestrito é negado" Write "/tmp/escape-$$.txt" "$WT7"
check deny WT7 "TMPDIR=/tmp não libera /tmp" Write "/tmp/escape-$$.txt" "$WT7" TMPDIR=/tmp

# Links simbólicos
ln -s "$R/app.txt" "$WT7/lnk-main"
ln -s "$WT8/app.txt" "$WT7/lnk-wt8"
ln -s "$R/.git/config" "$WT7/lnk-gitcfg"
ln -s "$WT7/sub" "$WT7/lnk-inside"
check deny WT7 "symlink para checkout principal" Write "$WT7/lnk-main" "$WT7"
check deny WT7 "symlink para outra worktree" Write "$WT7/lnk-wt8" "$WT7"
check deny WT7 "symlink para .git/config" Write "$WT7/lnk-gitcfg" "$WT7"
check allow WT7 "symlink para pasta dentro da própria wt7" Write "$WT7/lnk-inside/ok.txt" "$WT7"

# Caminhos Git protegidos
check deny WT7 "arquivo .git da worktree" Write "$WT7/.git" "$WT7"
check deny WT7 ".git/config do checkout principal" Edit "$R/.git/config" "$WT7"
check deny WT7 ".git/worktrees/7/config.worktree" Edit "$R/.git/worktrees/7/config.worktree" "$WT7"

# Âncora de sessão contra cwd mutável
check deny CWD "CLAUDE_PROJECT_DIR=wt7 impede escrita no principal mesmo com cwd=principal" Write "$R/app.txt" "$R" CLAUDE_PROJECT_DIR="$WT7"
check allow CWD "CLAUDE_PROJECT_DIR=wt7 permite escrita na wt7 mesmo com cwd=principal" Write "$WT7/ok.txt" "$R" CLAUDE_PROJECT_DIR="$WT7"

# Diretórios temporários explicitamente autorizados
sess_tmp="$tmp/sess-tmp"
mkdir -p "$sess_tmp"
check allow TMP "FABRICA_TMP_DIR autorizado" Write "$sess_tmp/body.md" "$WT7" FABRICA_TMP_DIR="$sess_tmp"
check allow TMP "TMPDIR dedicado autorizado" Write "$sess_tmp/body.md" "$WT7" TMPDIR="$sess_tmp"

# Sessão no checkout principal (planejamento / manutenção) com múltiplas worktrees existentes
check allow MAIN "sessão no checkout principal escreve no principal mesmo com wt7 e wt8" Write "$R/docs.md" "$R"

# Contrato Antigravity (Path, TargetFile, AbsolutePath, workspacePaths, artifactDirectoryPath)
agy_art="$tmp/agy-art"
mkdir -p "$agy_art"
agy_dec() {
  local field=$1 file=$2 ws=$3 cwd=$4 out rc
  out=$(jq -n --arg k "$field" --arg f "$file" --arg w "$ws" --arg c "$cwd" --arg a "$agy_art" \
    '{hookEventName:"PreToolUse",cwd:$c,workspacePaths:[$w],artifactDirectoryPath:$a,toolCall:{name:"write_file",args:{($k):$f}}}' |
    bash "$hook" 2>"$tmp/stderr")
  rc=$?
  if (( rc == 0 )) && [[ -z $out ]]; then echo allow
  elif (( rc == 0 )) && [[ $(jq -r '.decision + "|" + (has("hookSpecificOutput")|tostring)' <<<"$out" 2>/dev/null) == "deny|false" ]]; then echo deny
  else echo "unexpected(rc=$rc):$out"
  fi
}
[[ $(agy_dec Path "$R/app.txt" "$WT7" "$R") == deny ]]
result $? AGY "deny: Path fora de workspacePaths=wt7 mesmo com cwd=principal"
[[ $(agy_dec TargetFile "$WT8/app.txt" "$WT7" "$WT7") == deny ]]
result $? AGY "deny: TargetFile na wt8"
[[ $(agy_dec AbsolutePath "$WT7/ok.txt" "$WT7" "$WT7") == allow ]]
result $? AGY "allow: AbsolutePath dentro da wt7"
[[ $(agy_dec Path "$agy_art/nota.md" "$WT7" "$WT7") == allow ]]
result $? AGY "allow: artifactDirectoryPath autorizado no agy"

# Fail-closed: JSON inválido, vazio, sem jq, campo ausente
fail_closed_check() {
  local label=$1 payload=$2; shift 2
  local out rc
  out=$(printf '%s' "$payload" | env "$@" bash "$hook" 2>"$tmp/stderr")
  rc=$?
  (( rc == 2 )) || [[ $(jq -r '.decision // .hookSpecificOutput.permissionDecision // ""' <<<"$out" 2>/dev/null) == deny ]]
  result $? FAIL "$label (rc=$rc)"
}
fail_closed_check "JSON inválido" "not-json"
fail_closed_check "entrada vazia" ""
fail_closed_check "JSON não objeto" "[]"
fail_closed_check "ferramenta Write sem file_path" '{"tool_name":"Write","tool_input":{}}'
fail_closed_check "ferramenta agy write_file com campo desconhecido" '{"toolCall":{"name":"write_file","args":{"Unknown":"/tmp/x"}}}'

mkdir -p "$tmp/nojq"
for b in bash git cat realpath; do ln -sf "$(command -v $b)" "$tmp/nojq/$b"; done
out=$(printf '%s' '{"tool_name":"Write","tool_input":{"file_path":"/tmp/x"}}' | PATH="$tmp/nojq" "$tmp/nojq/bash" "$hook" 2>/dev/null)
rc=$?
(( rc == 2 ))
result $? FAIL "sem jq bloqueia (rc=$rc)"

# NAT-P0.4: expansão de ~/ sem eval e fallback de workspacePaths.
mkdir -p "$HOME/wt-link-parent"
ln -s "$WT7" "$HOME/wt7-tilde"
check allow TILDE "~/wt7-tilde/novo.txt dentro da wt7 via ~/" Write "~/wt7-tilde/novo.txt" "$WT7"
check deny TILDE "~/fora.txt fora da wt7 via ~/" Write "~/fora.txt" "$WT7"
check deny TILDE "~outro/fora.txt é negado (usuário desconhecido)" Write "~outro/fora.txt" "$WT7"

# workspacePaths com primeiro item vazio ou inexistente cai para o próximo válido (ou cwd).
out=$(jq -n --arg f "$R/app.txt" --arg w "$WT7" --arg c "$R" \
  '{hookEventName:"PreToolUse",cwd:$c,workspacePaths:["",$w],toolCall:{name:"write_file",args:{Path:$f}}}' |
  bash "$hook" 2>"$tmp/stderr")
[[ $(jq -r '.decision // ""' <<<"$out" 2>/dev/null) == deny ]]
result $? TILDE "workspacePaths: pula entrada vazia e usa wt7 válida (nega principal)"

out=$(jq -n --arg f "$R/app.txt" --arg c "$WT7" \
  '{hookEventName:"PreToolUse",cwd:$c,workspacePaths:["/caminho/inexistente/123"],toolCall:{name:"write_file",args:{Path:$f}}}' |
  bash "$hook" 2>"$tmp/stderr")
[[ $(jq -r '.decision // ""' <<<"$out" 2>/dev/null) == deny ]]
result $? TILDE "workspacePaths inexistente cai para cwd=wt7 e nega escrita no principal"

out=$(jq -n --arg f "$WT7/ok.txt" --arg c "/caminho/inexistente/cwd" \
  '{hookEventName:"PreToolUse",cwd:$c,workspacePaths:["/caminho/inexistente/ws"],toolCall:{name:"write_file",args:{Path:$f}}}' |
  cd "$tmp/nojq" && bash "$hook" 2>"$tmp/stderr")
# Note: $PWD exists ($tmp/nojq, not a git repo), so test fail-closed when cwd & ws are invalid and PWD is also unavailable? Wait: PWD always exists in bash, so test with CLAUDE_PROJECT_DIR=~/wt7-tilde
out=$(jq -n --arg f "$R/app.txt" --arg c "$R" \
  '{tool_name:"Write",tool_input:{file_path:$f},cwd:$c}' |
  CLAUDE_PROJECT_DIR="~/wt7-tilde" bash "$hook" 2>"$tmp/stderr")
[[ $(jq -r '.hookSpecificOutput.permissionDecision // ""' <<<"$out" 2>/dev/null) == deny ]]
result $? TILDE "CLAUDE_PROJECT_DIR com ~/ é expandido e nega escrita no principal"

# Latência < 50ms (mediana de 5 execuções)
p=$(jq -n --arg f "$WT7/src/app.ts" --arg c "$WT7" '{tool_name:"Write",tool_input:{file_path:$f},cwd:$c}')
printf '%s' "$p" | bash "$hook" >/dev/null
samples=()
for _ in 1 2 3 4 5; do
  s=$(date +%s%N)
  printf '%s' "$p" | bash "$hook" >/dev/null
  samples+=("$(( ($(date +%s%N) - s) / 1000000 ))")
done
sorted="$(printf '%s\n' "${samples[@]}" | sort -n | tr '\n' ' ')"
read -r _ _ ms _ <<<"$sorted"
(( ms < 50 ))
result $? PERF "mediana ${ms} ms em 5 execuções (${sorted% }) < 50 ms"

echo
if (( failures )); then
  echo "$failures de $total casos falharam."
  exit 1
fi
echo "Todos os $total casos passaram."
