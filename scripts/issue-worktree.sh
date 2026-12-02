#!/usr/bin/env bash
# Uma worktree por issue em <clone>/.worktrees/<nº> (SPEC-182, ADR 0014).
#
# Uso:
#   issue-worktree.sh ensure <nº> <branch>  -> cria ou reusa; caminho na última linha
#   issue-worktree.sh clean                 -> remove as de um único PR mergeado,
#                                             limpas e contidas no PR (ADR 0029)
#   issue-worktree.sh list                  -> "<nº> <branch> <caminho>", sem gh
#
# <clone> é a worktree principal do repositório, a mesma rodando no clone ou
# dentro de uma worktree. Variável FABRICA_GH_BIN (padrão gh) troca o gh nos
# testes.
#
# Saídas do ensure: 0 pronto; 1 erro do git; 2 uso inválido; 3 a pasta da
# issue está em outra branch; 4 a branch está em uso noutra pasta; 5 limite
# de 3 worktrees de issue. Saídas do clean: 0 feito; 1 o gh falhou ou
# respondeu fora do contrato, e nada foi removido.
set -uo pipefail
export LC_ALL=C.UTF-8

gh_bin="${FABRICA_GH_BIN:-gh}"
max_worktrees=3
limit_prs=30

say() { echo "issue-worktree: $*" >&2; }

usage() {
  say "uso: issue-worktree.sh ensure <nº> <branch> | clean | list"
  exit 2
}

# Linhas "<caminho>\t<branch curta ou ->" de cada worktree registrada; a
# primeira é a worktree principal.
worktree_rows() {
  git worktree list --porcelain | awk '
    /^worktree / { if (p != "") print p "\t" b; p = substr($0, 10); b = "-" }
    /^branch refs\/heads\// { b = substr($0, 19) }
    END { if (p != "") print p "\t" b }
  '
}

clone="$(worktree_rows 2>/dev/null | head -n 1 | cut -f 1)"
[[ -n $clone ]] || { say "não estou dentro de um repositório git."; exit 1; }
base="$clone/.worktrees"

# Branch registrada na pasta, ou vazio se a pasta não é worktree.
branch_of() {
  worktree_rows | awk -F'\t' -v p="$1" '$1 == p { print $2; found = 1 } END { exit !found }'
}

# Linhas "<nome>\t<branch>\t<caminho>" das worktrees registradas em <clone>/.worktrees/.
issue_rows() {
  worktree_rows | awk -F'\t' -v b="$base/" '
    index($1, b) == 1 { name = substr($1, length(b) + 1); if (name !~ /\//) print name "\t" $2 "\t" $1 }
  '
}

# classify <stdout do gh> -> uma linha "<classe>\t<dados>":
#   sem-pr | em-andamento <n> | pr-ambiguo <k> <números> | pr-fechado <n> |
#   merged <n> <oid> | parse | invalida <regra>
# A validação é a do contrato da SPEC-275: lista de até 30 objetos, number
# inteiro >= 1 e distinto, state conhecido e headRefOid com 40 hex minúsculos.
classify() {
  local raw=$1 count first dup
  if [[ -z ${raw//[[:space:]]/} ]]; then
    printf 'parse\t\n'
    return
  fi
  if ! count="$(jq -s 'length' <<<"$raw" 2>/dev/null)"; then
    printf 'parse\t\n'
    return
  fi
  if [[ $count -ne 1 ]]; then
    printf 'parse\t\n'
    return
  fi
  if ! jq -e 'type == "array"' >/dev/null 2>&1 <<<"$raw"; then
    printf 'invalida\tnão é lista\n'
    return
  fi
  count="$(jq -r 'length' <<<"$raw")"
  if (( count > limit_prs )); then
    printf 'invalida\tmais de %d PRs\n' "$limit_prs"
    return
  fi
  first="$(jq -r '[to_entries[] | select((.value | type) != "object") | .key + 1][0] // empty' <<<"$raw")"
  if [[ -n $first ]]; then
    printf 'invalida\titem %s não é objeto\n' "$first"
    return
  fi
  first="$(jq -r '[to_entries[] | . as $e
    | if (($e.value.number | type) != "number") then $e.key + 1
      elif (($e.value.number | floor) != $e.value.number) then $e.key + 1
      elif ($e.value.number < 1) then $e.key + 1
      else empty end][0] // empty' <<<"$raw")"
  if [[ -n $first ]]; then
    printf 'invalida\titem %s: number inválido\n' "$first"
    return
  fi
  dup="$(jq -r 'group_by(.number) | map(select(length > 1)) | .[0][0].number // empty' <<<"$raw")"
  if [[ -n $dup ]]; then
    printf 'invalida\tnumber %s repetido\n' "$dup"
    return
  fi
  first="$(jq -r '[to_entries[] | . as $e
    | if ($e.value.state == "OPEN" or $e.value.state == "CLOSED" or $e.value.state == "MERGED") then empty
      else $e.key + 1 end][0] // empty' <<<"$raw")"
  if [[ -n $first ]]; then
    printf 'invalida\titem %s: state inválido\n' "$first"
    return
  fi
  first="$(jq -r '[to_entries[] | . as $e
    | if (($e.value.headRefOid | type) != "string") then $e.key + 1
      elif (($e.value.headRefOid | test("^[0-9a-f]{40}$")) | not) then $e.key + 1
      else empty end][0] // empty' <<<"$raw")"
  if [[ -n $first ]]; then
    printf 'invalida\titem %s: headRefOid inválido\n' "$first"
    return
  fi
  jq -r 'if length == 0 then "sem-pr\t"
    elif any(.[]; .state == "OPEN") then
      "em-andamento\t" + (([.[] | select(.state == "OPEN") | .number][0]) | tostring)
    elif length >= 2 then
      "pr-ambiguo\t" + (length | tostring) + "\t" + ([.[].number] | map(tostring) | join(", #"))
    elif .[0].state == "CLOSED" then
      "pr-fechado\t" + (.[0].number | tostring)
    else
      "merged\t" + (.[0].number | tostring) + "\t" + .[0].headRefOid
    end' <<<"$raw"
}

# classify_query <branch>: consulta o gh e imprime o resultado de classify.
classify_query() {
  local branch=$1 json
  json="$(cd "$clone" && "$gh_bin" pr list --head "$branch" --state all --limit "$limit_prs" --json number,state,headRefOid)" || return 1
  classify "$json"
}

# Local de trabalho fora do PR? Código do git status diferente de 0 também
# conta como trabalho local (BUG: o stdout vazio escondia a falha).
local_work() {
  local path=$1 oid=$2 out rc
  out="$(git -C "$path" status --porcelain 2>/dev/null)"
  rc=$?
  (( rc != 0 )) && return 0
  [[ -n $out ]] && return 0
  ! git -C "$path" merge-base --is-ancestor HEAD "$oid" 2>/dev/null
}

# diagnose <nome> <branch> <caminho>: linha da saída 5 do ensure, por melhor
# esforço, sem remover nada. A classificação vale para o momento da consulta.
diagnose() {
  local name=$1 branch=$2 path=$3 result classe info k nb prn oid
  if [[ ! -d $path ]] || [[ $branch == - ]]; then
    say "#$name ($branch): motivo desconhecido (worktree sem branch ou sem pasta)."
    return
  fi
  if ! result="$(classify_query "$branch")"; then
    say "#$name ($branch): motivo desconhecido (o gh falhou ou respondeu fora do esperado)."
    return
  fi
  classe="${result%%$'\t'*}"
  info=""
  [[ $result == *$'\t'* ]] && info="${result#*$'\t'}"
  case $classe in
    parse|invalida)
      say "#$name ($branch): motivo desconhecido (o gh falhou ou respondeu fora do esperado)."
      ;;
    sem-pr)
      say "#$name ($branch): em andamento (sem PR)."
      ;;
    em-andamento)
      say "#$name ($branch): em andamento (PR #$info aberto)."
      ;;
    pr-ambiguo)
      k="${info%%$'\t'*}"
      nb="#${info#*$'\t'}"
      if (( k >= limit_prs )); then
        say "#$name ($branch): preservada: a branch tem $limit_prs ou mais PRs ($nb) e nenhum aberto; a fábrica não escolhe um deles. Decida você (docs/solucao-de-problemas.md)."
      else
        say "#$name ($branch): preservada: a branch tem $k PRs ($nb) e nenhum aberto; a fábrica não escolhe um deles. Decida você (docs/solucao-de-problemas.md)."
      fi
      ;;
    pr-fechado)
      say "#$name ($branch): preservada: o PR #$info foi fechado sem merge, e fechar o PR não autoriza o descarte. A fábrica ainda não tem o descarte explícito; decida você (docs/solucao-de-problemas.md)."
      ;;
    merged)
      prn="${info%%$'\t'*}"
      oid="${info#*$'\t'}"
      if local_work "$path" "$oid"; then
        say "#$name ($branch): preservada: o PR #$prn foi mergeado, mas há trabalho fora dele. Envie o trabalho ou decida você (docs/solucao-de-problemas.md)."
      else
        say "#$name ($branch): elegível à remoção pela regra atual (PR #$prn mergeado, worktree limpa e contida nele). A próxima etapa ou o /fabrica:avancar reavalia antes de remover, e o resultado pode mudar. Até a #277, a remoção não guarda ref de recuperação: num squash, os commits originais ficam sem ref local."
      fi
      ;;
  esac
}

ensure_exclude() {
  local exclude
  exclude="$(git -C "$clone" rev-parse --path-format=absolute --git-common-dir)/info/exclude"
  mkdir -p "${exclude%/*}"
  grep -qxF '/.worktrees/' "$exclude" 2>/dev/null || echo '/.worktrees/' >>"$exclude"
}

# Copia do clone os arquivos ignorados que casam com o .worktreeinclude.
copy_included() {
  local wt=$1 file
  [[ -f $clone/.worktreeinclude ]] || return 0
  while IFS= read -r -d '' file; do
    [[ $file == .worktrees/* ]] && continue
    mkdir -p "$wt/$(dirname "$file")"
    cp -p "$clone/$file" "$wt/$file" || say "não consegui copiar $file."
  done < <(git -C "$clone" ls-files -z --others --ignored --exclude-from=.worktreeinclude |
    git -C "$clone" check-ignore -z --stdin)
}

cmd_ensure() {
  local n=${1:-} branch=${2:-}
  [[ $# -eq 2 && $n =~ ^[1-9][0-9]*$ && -n $branch ]] || usage
  git check-ref-format --branch "$branch" >/dev/null 2>&1 || usage
  local wt="$base/$n" current other count busy

  if current="$(branch_of "$wt")"; then
    if [[ $current == "$branch" ]]; then
      echo "$wt"
      return 0
    fi
    say "a worktree $wt está na branch '$current', e não em '$branch'. Confira a issue e a branch."
    return 3
  fi
  if [[ -e $wt ]]; then
    say "a pasta $wt existe e não é uma worktree do git. Remova-a ou mova-a e repita."
    return 3
  fi

  other="$(worktree_rows | awk -F'\t' -v b="$branch" '$2 == b { print $1; exit }')"
  if [[ -n $other ]]; then
    say "a branch '$branch' está em uso em $other. Troque essa pasta de branch (ex.: git -C $other switch main) e repita."
    return 4
  fi

  count="$(issue_rows | awk -F'\t' '$1 ~ /^[0-9]+$/' | wc -l)"
  if (( count >= max_worktrees )); then
    busy="$(issue_rows | awk -F'\t' '$1 ~ /^[0-9]+$/ { printf "%s#%s (%s)", sep, $1, $2; sep = ", " }')"
    say "já há $count worktrees de issue neste clone: $busy. A fábrica aceita $max_worktrees; termine uma antes."
    while IFS=$'\t' read -r name row_branch row_path; do
      diagnose "$name" "$row_branch" "$row_path"
    done < <(issue_rows | awk -F'\t' '$1 ~ /^[0-9]+$/')
    return 5
  fi

  ensure_exclude
  mkdir -p "$base"
  if git -C "$clone" show-ref -q --verify "refs/heads/$branch"; then
    git -C "$clone" worktree add -q --relative-paths "$wt" "$branch" >&2 || return 1
  else
    git -C "$clone" fetch -q origin >&2 || say "o git fetch falhou; sigo com as referências locais."
    if git -C "$clone" show-ref -q --verify "refs/remotes/origin/$branch"; then
      git -C "$clone" worktree add -q --relative-paths --track -b "$branch" "$wt" "origin/$branch" >&2 || return 1
    else
      git -C "$clone" worktree add -q --relative-paths --no-track -b "$branch" "$wt" origin/main >&2 || return 1
    fi
  fi
  copy_included "$wt"
  echo "$wt"
}

cmd_clean() {
  [[ $# -eq 0 ]] || usage
  local entry name branch path result classe info
  local -a names=() branches=() paths=() classes=() infos=()

  # Primeiro lê e valida o PR de todas; se uma consulta obrigatória falhar,
  # nada é removido, nem as worktrees já consultadas e elegíveis.
  if [[ -d $base ]]; then
    for entry in "$base"/*/ "$base"/.[!.]*/; do
      [[ -d $entry ]] || continue
      path="${entry%/}"
      name="${path##*/}"
      if ! branch="$(branch_of "$path")" || [[ $branch == - ]]; then
        echo "mantida $name - desconhecida"
        continue
      fi
      if ! result="$(classify_query "$branch")"; then
        say "o gh falhou ao ler o PR da branch '$branch'; nenhuma worktree foi removida."
        return 1
      fi
      classe="${result%%$'\t'*}"
      info=""
      [[ $result == *$'\t'* ]] && info="${result#*$'\t'}"
      case $classe in
        parse)
          say "resposta inesperada do gh para a branch '$branch' (JSON inválido); nenhuma worktree foi removida."
          return 1
          ;;
        invalida)
          say "resposta inesperada do gh para a branch '$branch' (fora do contrato: $info); nenhuma worktree foi removida."
          return 1
          ;;
      esac
      names+=("$name") branches+=("$branch") paths+=("$path") classes+=("$classe") infos+=("$info")
    done
  fi

  local i oid
  for i in "${!names[@]}"; do
    name=${names[i]} branch=${branches[i]} path=${paths[i]} classe=${classes[i]} info=${infos[i]}
    case $classe in
      sem-pr|em-andamento)
        echo "mantida $name $branch em-andamento"
        ;;
      pr-ambiguo)
        echo "mantida $name $branch pr-ambiguo"
        ;;
      pr-fechado)
        echo "mantida $name $branch pr-fechado"
        ;;
      merged)
        oid="${info#*$'\t'}"
        if local_work "$path" "$oid"; then
          echo "mantida $name $branch trabalho-local"
          continue
        fi
        if git -C "$clone" worktree remove "$path" >&2 && git -C "$clone" branch -q -D "$branch" >&2; then
          echo "removida $name $branch"
        else
          echo "mantida $name $branch erro"
        fi
        ;;
    esac
  done
  git -C "$clone" worktree prune
  return 0
}

cmd_list() {
  [[ $# -eq 0 ]] || usage
  issue_rows | awk -F'\t' '{ print $1 " " $2 " " $3 }'
}

sub=${1:-}
shift || true
case $sub in
  ensure) cmd_ensure "$@" ;;
  clean) cmd_clean "$@" ;;
  list) cmd_list "$@" ;;
  *) usage ;;
esac
