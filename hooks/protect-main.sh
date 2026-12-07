#!/usr/bin/env bash
# PreToolUse (Bash, Edit, Write e MultiEdit): impede o agente de desligar os
# hooks do git da fábrica.
# Quem recusa commit e push na main/master são os hooks globais do git
# (githooks/, instalados por scripts/setup-githooks.sh). Este hook só faz
# checagens de texto sobre o comando inteiro, sem separar aspas, contra o
# que desligaria esses hooks, no núcleo do ADR 0002. Falsos positivos raros
# são aceitos (ex.: um corpo de PR que cita --no-verify); o contorno é
# escrever o texto num arquivo e passar --body-file ao gh.
# Nas ferramentas de arquivo, recusa os arquivos de configuração do git e a
# pasta dos hooks pelo caminho resolvido, nunca pelo conteúdo (SPEC-204).
#
# Aceita dois contratos de entrada e responde no de quem chamou:
#   Claude Code:  .tool_input.command          -> hookSpecificOutput
#                 .tool_input.file_path        -> hookSpecificOutput
#   Antigravity:  .toolCall.args.CommandLine   -> {decision, reason}
#                 .toolCall.args.Path | TargetFile | AbsolutePath -> {decision, reason}
#
# Falha fechada (NAT-P0.1): sem jq, sem git, entrada vazia, JSON inválido, ou
# ferramenta coberta sem o campo de comando/caminho esperado não autorizam.

block() {
  echo "protect-main: $1 A operação foi recusada porque não foi possível avaliá-la." >&2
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
  @sh "has_cmd=\(args | ((.command? // .CommandLine?) | type == "string"))",
  @sh "cmd=\((args | (.command // .CommandLine // "") | s))",
  @sh "cwd_in=\(((.cwd? // "") | s))"
' <<<"$input")" || block "Não consegui ler os campos da entrada."

deny() {
  if [[ $agy == true ]]; then
    jq -n --arg r "$1" '{decision: "deny", reason: $r}'
  else
    jq -n --arg r "$1" '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: $r}}'
  fi
  exit 0
}

# Ferramenta coberta sem o campo esperado (ex.: schema desconhecido) -> falha fechada.
if [[ $has_file != true && $has_cmd != true ]]; then
  case $tool in
    Edit | Write | MultiEdit | Bash | run_command | write_file | edit_file | write_to_file | replace_file_content | multi_replace_file_content)
      deny "O hook protect-main não reconheceu o campo de caminho ou de comando de $tool; a operação foi recusada porque não foi possível avaliá-la." ;;
    "")
      deny "O hook protect-main recebeu uma entrada sem ferramenta, caminho nem comando; a operação foi recusada porque não foi possível avaliá-la." ;;
  esac
  exit 0
fi

# Expande "~" e "~/..." para $HOME sem usar eval.
expand_tilde() {
  local p="$1"
  if [[ $p == "~" ]]; then
    printf '%s\n' "$HOME"
  elif [[ $p == "~/"* ]]; then
    printf '%s\n' "$HOME/${p#"~/"}"
  else
    printf '%s\n' "$p"
  fi
}

# Mesmo destino de scripts/setup-githooks.sh, ou o que o job grava em
# FABRICA_GITHOOKS_DEST (SPEC-107, CA25).
dest=$(expand_tilde "${FABRICA_GITHOOKS_DEST:-${XDG_CONFIG_HOME:-$HOME/.config}/fabrica/githooks}")
rdest=$(realpath -m -- "$dest" 2>/dev/null) || rdest=$dest

# Edit, Write, MultiEdit e ferramentas de arquivo do agy: o caminho é resolvido
# a partir do cwd da entrada (relativo, .. e links simbólicos; o trecho que não
# existe fica como está) e comparado com os arquivos que o git lê como
# configuração e com a pasta dos hooks.
if [[ $has_file == true ]]; then
  [[ -n $file ]] || deny "O hook protect-main recebeu um caminho vazio para $tool; a operação foi recusada."
  if [[ $file == "~"* && $file != "~" && $file != "~/"* ]]; then
    deny "O hook protect-main não conseguiu resolver o caminho '$file'; a operação foi recusada."
  fi
  file=$(expand_tilde "$file")
  [[ -n $cwd_in ]] && cwd_in=$(expand_tilde "$cwd_in")
  if [[ $file != /* ]]; then
    file="${cwd_in:-$PWD}/$file"
  fi
  path=$(realpath -m -- "$file" 2>/dev/null) || path=$file
  config_msg="Este arquivo é a configuração do git; editá-lo pode desligar os hooks que protegem a main. Se for intencional, edite você mesmo no terminal."
  case $path in
    */.git/config | */.git/config.worktree | */.git/worktrees/*/config.worktree | */.git/modules/*/config)
      deny "$config_msg" ;;
  esac
  protected=("$HOME/.gitconfig" "${XDG_CONFIG_HOME:-$HOME/.config}/git/config")
  [[ -n ${GIT_CONFIG_GLOBAL:-} ]] && protected+=("$(expand_tilde "$GIT_CONFIG_GLOBAL")")
  for p in "${protected[@]}"; do
    [[ $path == "$(realpath -m -- "$p" 2>/dev/null)" ]] && deny "$config_msg"
  done
  [[ $path == "$rdest" || $path == "$rdest"/* ]] && deny "$config_msg"
  exit 0
fi

[[ -n $cmd ]] || exit 0

disable() {
  deny "Este comando desligaria os hooks do git que protegem a main ($1). Se for intencional, rode você mesmo no terminal."
}

# Sem os hooks instalados, a main fica sem proteção: bloqueia na dúvida.
# Normaliza ~/, barras finais e symlinks de core.hooksPath antes de comparar.
hooks_path=$(git config --global --get core.hooksPath 2>/dev/null || true)
if [[ -n $hooks_path ]]; then
  hooks_path=$(expand_tilde "$hooks_path")
  hooks_path=$(realpath -m -- "$hooks_path" 2>/dev/null) || hooks_path=""
fi
if [[ $hooks_path != "$rdest" && $cmd =~ commit|push ]]; then
  deny "Os hooks do git que protegem a main não estão instalados. Rode /fabrica:setup e repita o comando."
fi

# Linhas continuadas com \ contam como uma só.
flat=${cmd//$'\\\n'/ }

# O git aceita prefixos de opção longa; abaixo de --no-veri, há ambiguidade
# com --no-verbose.
[[ $cmd == *--no-veri* ]] && disable "--no-verify"
# commit seguido de uma opção curta com n (-n, -nm, -an) no mesmo trecho,
# até ; & | ou o fim da linha.
grep -Eq 'commit[^;&|]*[[:space:]]-[[:alnum:]]*n' <<<"$flat" && disable "commit -n"

# Checa por trecho (separado por ; & | \n) para não bloquear consultas
# legítimas (ex.: git config --get, grep, ls), mantendo o bloqueio quando um
# trecho de escrita é encadeado.
# Limites da proteção textual (sem parser universal de shell):
# - Redirecionamentos (>), substituições de comando ($(...) e `...`) e
#   substituições de processo (<(...)) impedem tratar o trecho como somente
#   leitura, mesmo dentro de aspas, para evitar execução oculta.
# - O separador [;&|] pode quebrar expressões literais com "|" (ex.: grep -E).
segment_is_readonly_query() {
  local seg="$1"
  # Redirecionamento, substituição de comando ou de processo impede tratar como somente leitura.
  [[ $seg == *'>'* || $seg == *'$('* || $seg == *'`'* || $seg == *'<('* ]] && return 1
  # Remove espaços iniciais.
  seg="${seg#"${seg%%[![:space:]]*}"}"
  case $seg in
    "grep "* | "rg "* | "git grep "* | "ls "* | "stat "* | "readlink "* | "realpath "* | "cat "* | "head "* | "tail "* | "wc "* | "file "*)
      return 0 ;;
  esac
  # git config com --get / --get-all / --get-regexp / --get-urlmatch / --list / -l
  # e sem --unset / --replace-all / --add / --edit / -e / --set* / --*-section / = / -c.
  if [[ $seg =~ ^git[[:space:]]+config([[:space:]]|$) ]] &&
    [[ $seg =~ [[:space:]](--get|--get-all|--get-regexp|--get-urlmatch|--list|-l)([[:space:]]|$) ]] &&
    [[ $seg != *=* ]] &&
    ! [[ $seg =~ [[:space:]](--unset|--unset-all|--replace-all|--add|--edit|-e|--set|--set-all|--rename-section|--remove-section|-c)([[:space:]]|$) ]]; then
    return 0
  fi
  return 1
}

if [[ ${cmd,,} == *hookspath* ]]; then
  while IFS= read -r seg; do
    [[ ${seg,,} == *hookspath* ]] || continue
    segment_is_readonly_query "$seg" || disable "core.hooksPath"
  done < <(printf '%s\n' "${flat//[;&|]/$'\n'}")
fi

[[ $cmd =~ (^|[^[:alnum:]_])GIT_CONFIG[[:alnum:]_]*= ]] && disable "variável GIT_CONFIG*"
[[ $cmd =~ (^|[^[:alnum:]_])(HOME|XDG_CONFIG_HOME)= ]] && disable "troca do ${BASH_REMATCH[2]}"

if [[ $cmd == *fabrica/githooks* ]]; then
  while IFS= read -r seg; do
    [[ $seg == *fabrica/githooks* ]] || continue
    segment_is_readonly_query "$seg" || disable "mexe na pasta dos hooks"
  done < <(printf '%s\n' "${flat//[;&|]/$'\n'}")
fi

[[ $cmd == *FABRICA_GITHOOKS_DEST* ]] && disable "variável FABRICA_GITHOOKS_DEST"

# SPEC-262, CA15: o `store reconcile` do review-result.py abandona uma reserva
# aberta e é decisão do usuário. Ver comentário histórico: camada defensiva.
if [[ $flat == *review-result* && $flat == *store* && $flat == *reconcile* ]] &&
  grep -Eq "review-result[^;&|]*[[:space:]'\"]store[[:space:]'\"]([^;&|]*[[:space:]'\"])?reconcile([[:space:]'\"=]|$)" <<<"$flat"; then
  deny "O store reconcile abandona uma reserva e é decisão sua, não do agente. Rode você mesmo no terminal (com ! no Claude Code)."
fi
exit 0
