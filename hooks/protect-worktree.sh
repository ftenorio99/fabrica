#!/usr/bin/env bash
# PreToolUse (Edit, Write, MultiEdit e equivalentes do Antigravity):
# confina ferramentas de arquivo à worktree da sessão quando a sessão está
# numa worktree vinculada (<clone>/.worktrees/<nº>, ADR 0014).
#
# Defesa complementar (NAT-P0.2): não substitui o sandbox de OS do harness
# nem confina comandos shell; impede escrita acidental no checkout principal,
# em worktrees de outras issues, em .git e fora da fronteira da worktree.
#
# Aceita dois contratos de entrada e responde no de quem chamou:
#   Claude Code:  .tool_input.file_path        -> hookSpecificOutput
#   Antigravity:  .toolCall.args.Path | TargetFile | AbsolutePath -> {decision, reason}
#
# Falha fechada: sem jq, sem git, entrada vazia, JSON inválido ou ferramenta
# de arquivo sem campo de caminho não autorizam.

block() {
  echo "protect-worktree: $1 A operação foi recusada porque não foi possível avaliar a fronteira da worktree." >&2
  exit 2
}

command -v jq >/dev/null 2>&1 || block "O jq não está instalado."
command -v git >/dev/null 2>&1 || block "O git não está instalado."

input=$(cat) || block "Não consegui ler a entrada do hook."
[[ -n ${input//[[:space:]]/} ]] || block "A entrada do hook está vazia."
jq -e 'type == "object"' <<<"$input" >/dev/null 2>&1 || block "A entrada do hook não é um objeto JSON."

eval "$(jq -r '
  def s: if type == "string" then . else "" end;
  def args: ((.toolCall.args? | objects) // (.tool_input? | objects) // {});
  @sh "agy=\(has("toolCall"))",
  @sh "tool=\(((.toolCall.name? // .tool_name? // "") | s))",
  @sh "has_file=\(args | ((.file_path? // .Path? // .TargetFile? // .AbsolutePath?) | type == "string"))",
  @sh "file=\((args | (.file_path // .Path // .TargetFile // .AbsolutePath // "") | s))",
  @sh "cwd_in=\(((.cwd? // "") | s))",
  @sh "ws_in=\(((.workspacePaths[0]? // "") | s))",
  @sh "art_in=\(((.artifactDirectoryPath? // "") | s))"
' <<<"$input")" || block "Não consegui ler os campos da entrada."

deny() {
  if [[ $agy == true ]]; then
    jq -n --arg r "$1" '{decision: "deny", reason: $r}'
  else
    jq -n --arg r "$1" '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: $r}}'
  fi
  exit 0
}

if [[ $has_file != true ]]; then
  case $tool in
    Edit | Write | MultiEdit | write_file | edit_file | write_to_file | replace_file_content | multi_replace_file_content | "")
      deny "O hook protect-worktree não reconheceu o campo de caminho de ${tool:-entrada}; a operação foi recusada." ;;
  esac
  exit 0
fi

[[ -n $file ]] || deny "O hook protect-worktree recebeu um caminho vazio para ${tool:-entrada}; a operação foi recusada."

# Raiz da sessão: prioriza âncoras de sessão (CLAUDE_PROJECT_DIR,
# workspacePaths[0]) sobre o cwd mutável da ferramenta.
session_dir="${CLAUDE_PROJECT_DIR:-${ws_in:-${cwd_in:-$PWD}}}"

# Resolve o caminho alvo a partir do cwd da ferramenta (ou da sessão).
target="$file"
if [[ $target != /* ]]; then
  target="${cwd_in:-$session_dir}/$target"
fi
real_target=$(realpath -m -- "$target" 2>/dev/null) || deny "Não consegui resolver o caminho '$file'."

# Diretórios temporários explicitamente autorizados (nunca /tmp integral).
is_allowed_temp() {
  local p="$1" d rd
  for d in "${FABRICA_TMP_DIR:-}" "$art_in" "${TMPDIR:-}"; do
    [[ -n $d ]] || continue
    rd=$(realpath -m -- "$d" 2>/dev/null) || continue
    case $rd in
      "" | "/" | "/tmp" | "/var/tmp") continue ;;
    esac
    [[ $p == "$rd" || $p == "$rd"/* ]] && return 0
  done
  return 1
}

# Fora de um repositório git: não há fronteira de worktree a impor.
wt_top=$(git -C "$session_dir" rev-parse --show-toplevel 2>/dev/null) || exit 0
git_dir=$(git -C "$session_dir" rev-parse --path-format=absolute --git-dir 2>/dev/null) || exit 0
git_common=$(git -C "$session_dir" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || exit 0

# Sessão no checkout principal (planejamento / manutenção): git_dir == git_common.
# Não bloqueia apenas porque existem outras worktrees no projeto.
[[ $git_dir != "$git_common" ]] || exit 0

real_wt=$(realpath -m -- "$wt_top" 2>/dev/null) || deny "Não consegui resolver a worktree da sessão."

# Nunca permite escrever no ponteiro .git da worktree nem em caminhos .git/.
case $real_target in
  "$real_wt/.git" | "$real_wt/.git"/* | */.git | */.git/*)
    deny "Escrita em caminho Git protegido ($file) é recusada na worktree da issue." ;;
esac

if [[ $real_target == "$real_wt"/* ]]; then
  exit 0
fi

if is_allowed_temp "$real_target"; then
  exit 0
fi

deny "Escrita fora da worktree autorizada da sessão ($real_wt): '$file' resolve para '$real_target'."
