#!/usr/bin/env bash
# PreToolUse (Bash): recusa comandos que citam um padrão de produção do
# repositório (ADR 0006). Os padrões ficam em .fabrica/producao.txt, uma
# regra por linha:
#   host <domínio>   (aceita o curinga *. no início)
#   texto <literal>  (mínimo de 4 caracteres)
# Vale a união da cópia de trabalho com a versão do branch padrão do origin,
# que só muda por merge do usuário: apagar a linha na branch não libera o
# comando. A comparação é por substring literal, sem diferenciar maiúsculas.
# Como o protect-main.sh, é uma checagem de texto: pega o erro inocente, e a
# barreira de rede, no modo sbx, é a política da VM (ADR 0010).
#
# Aceita dois contratos de entrada e responde no de quem chamou:
#   Claude Code:  .tool_input.command          -> hookSpecificOutput
#   Antigravity:  .toolCall.args.CommandLine   -> {decision, reason}
#
# Falha fechada (NAT-P0.1): sem jq, sem git, entrada vazia, JSON inválido ou
# ferramenta Bash/run_command sem o campo de comando esperado não autorizam.

block() {
  echo "protect-production: $1 Os padrões de produção não foram conferidos e a operação foi recusada." >&2
  exit 2
}

command -v jq >/dev/null 2>&1 || block "Falta o jq."
command -v git >/dev/null 2>&1 || block "Falta o git."

input=$(cat) || block "Não consegui ler a entrada do hook."
[[ -n ${input//[[:space:]]/} ]] || block "A entrada do hook está vazia."
jq -e 'type == "object"' <<<"$input" >/dev/null 2>&1 || block "A entrada do hook não é um objeto JSON."

eval "$(jq -r '
  def s: if type == "string" then . else "" end;
  def args: ((.toolCall.args? | objects) // (.tool_input? | objects) // {});
  @sh "agy=\(has("toolCall"))",
  @sh "tool=\(((.toolCall.name? // .tool_name? // "") | s))",
  @sh "has_cmd=\(args | ((.command? // .CommandLine?) | type == "string"))",
  @sh "cmd=\((args | (.command // .CommandLine // "") | s))",
  @sh "cwd=\(((.cwd? // .workspacePaths[0]? // "") | s))"
' <<<"$input")" || block "Não consegui ler os campos da entrada."

deny() {
  if [[ $agy == true ]]; then
    jq -n --arg r "$1" '{decision: "deny", reason: $r}'
  else
    jq -n --arg r "$1" '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: $r}}'
  fi
  exit 0
}

if [[ $has_cmd != true ]]; then
  case $tool in
    Bash | run_command | "")
      deny "O hook protect-production não reconheceu o campo de comando de ${tool:-entrada}; a operação foi recusada porque não foi possível avaliá-la." ;;
  esac
  exit 0
fi

[[ -n $cmd ]] || exit 0
# No Antigravity, o hook roda na pasta do plugin: sem o cwd na entrada, a
# pasta do projeto vem de workspacePaths, e não do $PWD.
[[ -n $cwd ]] || cwd=${CLAUDE_PROJECT_DIR:-$PWD}

root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null) || exit 0
file=.fabrica/producao.txt

rules=""
[[ -f $root/$file ]] && rules=$(<"$root/$file")

# Branch padrão do origin, ou main. Sem fetch: vale a última versão buscada.
ref=$(git -C "$root" symbolic-ref -q --short refs/remotes/origin/HEAD 2>/dev/null)
[[ -n $ref ]] || ref=origin/main
if remote=$(git -C "$root" show "$ref:$file" 2>/dev/null); then
  rules+=$'\n'"$remote"
fi
[[ -n ${rules//[[:space:]]/} ]] || exit 0

lower=${cmd,,}
while IFS= read -r line; do
  line=${line%$'\r'}
  read -r kind value <<<"$line"
  [[ -z $kind || $kind == \#* || -z $value ]] && continue
  case $kind in
    host) needle=${value#\*} ;;
    texto) (( ${#value} >= 4 )) || continue; needle=$value ;;
    *) continue ;;
  esac
  [[ -n $needle ]] || continue
  if [[ $lower == *"${needle,,}"* ]]; then
    deny "Este comando cita um padrão de produção (\`$value\`, de $file). As etapas de agente só usam dev ou homologação: o que é de produção vai para o runbook e é rodado por você."
  fi
done <<<"$rules"
exit 0
