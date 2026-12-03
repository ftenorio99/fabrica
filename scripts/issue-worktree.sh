#!/usr/bin/env bash
# Uma worktree por issue em <clone>/.worktrees/<nº> (SPEC-182, ADR 0014).
#
# Uso:
#   issue-worktree.sh ensure <nº> <branch>  -> cria ou reusa; caminho na última linha
#   issue-worktree.sh list                  -> "<nº> <branch> <caminho>", sem gh
#
# <clone> é a worktree principal do repositório, a mesma rodando no clone ou
# dentro de uma worktree.
#
# Saídas do ensure: 0 pronto; 1 erro do git; 2 uso inválido; 3 a pasta da
# issue está em outra branch; 4 a branch está em uso noutra pasta; 5 limite
# de 3 worktrees de issue.
set -uo pipefail
export LC_ALL=C.UTF-8

max_worktrees=3

say() { echo "issue-worktree: $*" >&2; }

usage() {
  say "uso: issue-worktree.sh ensure <nº> <branch> | list"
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

report_worktree() {
  local wt=$1 branch=$2 changes
  if [[ $(git -C "$wt" rev-parse --show-toplevel 2>/dev/null) != "$wt" ||
        $(git -C "$wt" symbolic-ref --quiet HEAD 2>/dev/null) != "refs/heads/$branch" ]]; then
    say "o diretório da issue não corresponde ao registro Git ou à branch esperada."
    return 3
  fi
  if ! git -C "$wt" merge-base HEAD refs/remotes/origin/main >/dev/null; then
    say "não consegui confirmar uma base comum com origin/main."
    return 1
  fi
  changes="$(git -C "$wt" status --porcelain=v1 --untracked-files=normal --ignored=matching)" || return 1
  if [[ -n $changes ]]; then
    say "a worktree contém alterações locais, arquivos não rastreados ou ignorados. Preserve-os e confira o estado antes de prosseguir."
  fi
  if ! git -C "$wt" merge-base --is-ancestor HEAD "refs/remotes/origin/$branch" 2>/dev/null; then
    say "o HEAD ainda não consta na referência local de origin/$branch. Preserve os commits locais."
  fi
  echo "$wt"
}

cmd_ensure() {
  local n=${1:-} branch=${2:-}
  [[ $# -eq 2 && $n =~ ^[1-9][0-9]*$ && -n $branch ]] || usage
  case "$branch" in main|master|-*) usage ;; esac
  git check-ref-format "refs/heads/$branch" >/dev/null 2>&1 || usage
  local wt="$base/$n" current other count busy

  if current="$(branch_of "$wt")"; then
    if [[ $current == "$branch" ]]; then
      report_worktree "$wt" "$branch"
      return $?
    fi
    say "a worktree $wt está na branch '$current', e não em '$branch'. Confira a issue e a branch."
    return 3
  fi
  if [[ -e $wt || -L $wt ]]; then
    say "a pasta $wt existe e não é uma worktree do git. Remova-a ou mova-a e repita."
    return 3
  fi

  other="$(worktree_rows | awk -F'\t' -v b="$branch" '$2 == b { print $1; exit }')"
  if [[ -n $other ]]; then
    say "a branch '$branch' está em uso em $other. Retome o trabalho nessa pasta ou reconcilie o registro antes de tentar de novo."
    return 4
  fi

  count="$(issue_rows | awk -F'\t' '$1 ~ /^[0-9]+$/' | wc -l)"
  if (( count >= max_worktrees )); then
    busy="$(issue_rows | awk -F'\t' '$1 ~ /^[0-9]+$/ { printf "%s#%s (%s)", sep, $1, $2; sep = ", " }')"
    say "já há $count worktrees de issue neste clone: $busy. A fábrica aceita $max_worktrees; termine uma antes."
    return 5
  fi

  if git -C "$clone" show-ref -q --verify "refs/heads/$branch"; then
    git -C "$clone" merge-base "refs/heads/$branch" refs/remotes/origin/main >/dev/null || return 1
    ensure_exclude && mkdir -p "$base" || return 1
    git -C "$clone" worktree add -q --relative-paths "$wt" "$branch" >&2 || return 1
  else
    git -C "$clone" fetch -q origin >&2 || return 1
    git -C "$clone" show-ref -q --verify refs/remotes/origin/main || return 1
    ensure_exclude && mkdir -p "$base" || return 1
    if git -C "$clone" show-ref -q --verify "refs/remotes/origin/$branch"; then
      git -C "$clone" merge-base "refs/remotes/origin/$branch" refs/remotes/origin/main >/dev/null || return 1
      git -C "$clone" worktree add -q --relative-paths --track -b "$branch" "$wt" "origin/$branch" >&2 || return 1
    else
      git -C "$clone" worktree add -q --relative-paths --no-track -b "$branch" "$wt" origin/main >&2 || return 1
    fi
  fi
  copy_included "$wt"
  report_worktree "$wt" "$branch"
}

cmd_list() {
  [[ $# -eq 0 ]] || usage
  issue_rows | awk -F'\t' '{ print $1 " " $2 " " $3 }'
}

sub=${1:-}
shift || true
case $sub in
  ensure) cmd_ensure "$@" ;;
  clean) say "a limpeza foi retirada. Confira a integração e preserve o trabalho local antes de qualquer remoção."; exit 2 ;;
  list) cmd_list "$@" ;;
  *) usage ;;
esac
