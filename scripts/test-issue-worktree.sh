#!/usr/bin/env bash
# Testa o scripts/issue-worktree.sh com HOME temporário, repositórios locais
# com remote --bare e um gh falso no PATH, sem rede.
#
# Cobre as regressões da SPEC-182 (ensure, list, exclude, include e caminhos
# relativos) e os critérios da SPEC-275 (clean conservador, lote abortado,
# validação da resposta, limite e diagnóstico do ensure).
# Uso: bash scripts/test-issue-worktree.sh
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="$(cd "$script_dir/.." && pwd)"
sut="$script_dir/issue-worktree.sh"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

unset GIT_CONFIG_GLOBAL XDG_CONFIG_HOME GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE FABRICA_GH_BIN
unset FAKE_GH FAKE_GH_FAIL FAKE_GH_FAIL_FROM FAKE_GH_FAIL_JSON
export HOME="$tmp/home" GIT_CONFIG_NOSYSTEM=1
mkdir -p "$HOME"
git config --global user.name teste
git config --global user.email teste@exemplo.com
git config --global init.defaultBranch main

failures=0 total=0

# result <ok: 0|1> <CA> <descrição>
result() {
  total=$((total + 1))
  if (( $1 == 0 )); then
    printf 'ok      %-9s %s\n' "$2" "$3"
  else
    failures=$((failures + 1))
    printf 'FALHOU  %-9s %s\n' "$2" "$3"
  fi
}

# gh falso (cada new_repo cria a pasta $tmp/<nome>-gh):
# - responde com $FAKE_GH/<branch com / trocada por _>.json (ou []),
# - registra cada chamada em $FAKE_GH/calls,
# - FAKE_GH_FAIL=1 falha sempre,
# - FAKE_GH_FAIL_FROM=<n> falha a partir da n-ésima chamada,
# - FAKE_GH_FAIL_JSON=1 imprime o JSON no stdout antes de sair com 1.
mkdir -p "$tmp/bin"
cat >"$tmp/bin/gh" <<'EOF'
#!/usr/bin/env bash
mkdir -p "$FAKE_GH"
calls="$FAKE_GH/calls"
n=0
[[ -f $calls ]] && n=$(wc -l <"$calls")
n=$((n + 1))
echo "$*" >>"$calls"
head=""
prev=""
for a in "$@"; do
  [[ $prev == --head ]] && head=$a
  prev=$a
done
f="$FAKE_GH/${head//\//_}.json"
fail=0
[[ ${FAKE_GH_FAIL:-0} == 1 ]] && fail=1
if [[ -n ${FAKE_GH_FAIL_FROM:-} ]] && (( n >= FAKE_GH_FAIL_FROM )); then
  fail=1
fi
if (( fail )); then
  [[ ${FAKE_GH_FAIL_JSON:-0} == 1 && -f $f ]] && cat "$f"
  echo "gh: erro simulado" >&2
  exit 1
fi
if [[ -f $f ]]; then cat "$f"; else echo '[]'; fi
EOF
chmod +x "$tmp/bin/gh"
export FABRICA_GH_BIN="$tmp/bin/gh"

# new_repo <nome>: remote --bare com main e um clone dele em $tmp/<nome>.
new_repo() {
  local r="$tmp/$1"
  git init -q --bare "$r.git"
  git init -q "$r"
  git -C "$r" remote add origin "$r.git"
  echo base >"$r/README.md"
  printf '.env\n*.log\n' >"$r/.gitignore"
  git -C "$r" add . && git -C "$r" commit -q -m inicial
  git -C "$r" push -q -u origin main
  mkdir -p "$tmp/$1-gh"
  echo "$r"
}

# ens <dir> <args...>: roda o ensure a partir de <dir>; saída em $out, código em $rc.
ens() {
  local d=$1; shift
  out="$(cd "$d" && bash "$sut" ensure "$@" 2>"$tmp/err")"; rc=$?
}

# clean <dir>: roda o clean a partir de <dir>; saída em $out, stderr em $tmp/err.
clean() {
  out="$(cd "$1" && bash "$sut" clean 2>"$tmp/err")"; rc=$?
}

# clean_env <dir> <VAR=valor>...: clean com variáveis extras para o gh falso.
clean_env() {
  local d=$1; shift
  out="$(cd "$d" && env "$@" bash "$sut" clean 2>"$tmp/err")"; rc=$?
}

# json_for <branch> <json>: escreve a resposta do gh falso para a branch.
json_for() {
  printf '%s' "$2" >"$FAKE_GH/${1//\//_}.json"
}

# head_of <pasta>: SHA do HEAD da worktree.
head_of() {
  git -C "$1" rev-parse HEAD
}

# add_wt <repo> <n> <branch>: cria worktree numérica fora do limite, como nas
# fixtures que precisam passar de 3.
add_wt() {
  git -C "$1" worktree add -q --relative-paths -b "$3" "$1/.worktrees/$2" origin/main
}

# calls_validas: confere que toda consulta registrada pediu --limit 30 e
# exatamente --json number,state,headRefOid.
calls_validas() {
  local line ok=0
  [[ -f $FAKE_GH/calls ]] || return 0
  while IFS= read -r line; do
    [[ $line == *"--limit 30"* ]] || ok=1
    [[ $line == *"--json number,state,headRefOid" ]] || ok=1
  done <"$FAKE_GH/calls"
  return $ok
}

# ---------------------------------------------------------------------------
# SPEC-182: ensure, list, exclude, include e caminhos relativos.
# ---------------------------------------------------------------------------
R="$(new_repo a)"
export FAKE_GH="$tmp/a-gh"
head_before="$(git -C "$R" rev-parse HEAD) $(git -C "$R" symbolic-ref HEAD)"
git -C "$R.git" update-ref refs/heads/main "$(git -C "$R" rev-parse HEAD)"

# S182-CA1
ens "$R" 7 feat/7-x
[[ $rc -eq 0 && $(tail -n 1 <<<"$out") == "$R/.worktrees/7" && -d $R/.worktrees/7 \
  && $(git -C "$R/.worktrees/7" branch --show-current) == feat/7-x \
  && $(git -C "$R/.worktrees/7" rev-parse HEAD) == $(git -C "$R" rev-parse origin/main) \
  && "$(git -C "$R" rev-parse HEAD) $(git -C "$R" symbolic-ref HEAD)" == "$head_before" ]]
result $? S182-CA1 "ensure cria .worktrees/7 em feat/7-x a partir de origin/main, sem mudar o HEAD do clone"
[[ -z $(git -C "$R/.worktrees/7" rev-parse --abbrev-ref '@{upstream}' 2>/dev/null) ]]
result $? S182-CA1 "a branch nova não rastreia a origin/main"

# S182-CA2
echo rascunho >"$R/.worktrees/7/nao-commitado.txt"
ens "$R" 7 feat/7-x
[[ $rc -eq 0 && $(tail -n 1 <<<"$out") == "$R/.worktrees/7" && $(cat "$R/.worktrees/7/nao-commitado.txt") == rascunho ]]
result $? S182-CA2 "segundo ensure reusa a worktree sem perder o arquivo não commitado"

# S182-CA3
ens "$R/.worktrees/7" 8 feat/8-y
[[ $rc -eq 0 && $(tail -n 1 <<<"$out") == "$R/.worktrees/8" && -d $R/.worktrees/8 && ! -e $R/.worktrees/7/.worktrees ]]
result $? S182-CA3 "chamado de dentro da worktree 7, cria <clone>/.worktrees/8"

# S182-CA4
git clone -q "$R.git" "$tmp/outro"
git -C "$tmp/outro" switch -q -c feat/9-z
git -C "$tmp/outro" commit -q --allow-empty -m remoto
git -C "$tmp/outro" push -q origin feat/9-z
remote_sha="$(git -C "$tmp/outro" rev-parse HEAD)"
ens "$R" 9 feat/9-z
[[ $rc -eq 0 && $(git -C "$R/.worktrees/9" rev-parse HEAD) == "$remote_sha" \
  && $(git -C "$R/.worktrees/9" rev-parse --abbrev-ref '@{upstream}') == origin/feat/9-z ]]
result $? S182-CA4 "branch só em origin vira branch local rastreando origin/feat/9-z"

# S182-CA6: 7, 8 e 9 ocupam as 3 vagas.
ens "$R" 10 feat/10-w
[[ $rc -eq 5 && ! -e $R/.worktrees/10 ]] && ! git -C "$R" show-ref -q --verify refs/heads/feat/10-w \
  && grep -q '#7' "$tmp/err"
result $? S182-CA6 "4ª worktree: saída 5, sem criar pasta nem branch, citando as issues"
ens "$R" 8 feat/8-y
[[ $rc -eq 0 ]]
result $? S182-CA6 "reusar uma das 3 continua com saída 0"

# S182-CA5
git -C "$R" branch -q feat/11-v
git -C "$R" switch -q feat/11-v
R2="$(new_repo b)"
export FAKE_GH="$tmp/b-gh"
git -C "$R2" switch -q -c feat/7-x
ens "$R2" 7 feat/7-x
[[ $rc -eq 4 && ! -e $R2/.worktrees/7 ]] && grep -qF "$R2" "$tmp/err"
result $? S182-CA5 "branch em uso no clone principal: saída 4, cita o clone, não cria pasta"
git -C "$R2" switch -q main
git -C "$R" switch -q main
ens "$R" 7 feat/outra
[[ $rc -eq 3 && $(git -C "$R/.worktrees/7" branch --show-current) == feat/7-x ]] && grep -q "feat/7-x" "$tmp/err"
result $? S182-CA5 "worktree em outra branch: saída 3, sem mexer"

# S182-CA7
for args in "abc feat/x" "0 feat/x" "-1 feat/x" "12" "1.5 feat/x" "12 feat/x extra"; do
  # shellcheck disable=SC2086
  ens "$R2" $args
  [[ $rc -eq 2 && ! -e $R2/.worktrees ]]
  result $? S182-CA7 "ensure $args: saída 2, sem criar nada"
done

# S182-CA8
ens "$R2" 20 feat/20-a
ens "$R2" 21 feat/21-b
[[ $(grep -cxF '/.worktrees/' "$R2/.git/info/exclude") -eq 1 && -z $(git -C "$R2" status --porcelain) ]]
result $? S182-CA8 "/.worktrees/ uma vez no exclude e o git status do clone limpo"

# S182-CA9
R3="$(new_repo c)"
export FAKE_GH="$tmp/c-gh"
printf '.env\nconfig/*.local\nREADME.md\n' >"$R3/.worktreeinclude"
echo 'SEGREDO=1' >"$R3/.env"
mkdir -p "$R3/config"
echo local >"$R3/config/app.local"
printf 'config/*.local\n.worktreeinclude\n' >>"$R3/.git/info/exclude"
echo 'nao.log' >"$R3/x.log"
echo alterado >"$R3/README.md"
ens "$R3" 30 feat/30-e
wt="$R3/.worktrees/30"
[[ $rc -eq 0 && $(cat "$wt/.env") == 'SEGREDO=1' && $(cat "$wt/config/app.local") == local ]]
result $? S182-CA9 "copia os arquivos ignorados que casam com o .worktreeinclude, com o caminho relativo"
[[ $(cat "$wt/README.md") == base && ! -e $wt/x.log ]]
result $? S182-CA9 "não copia arquivo rastreado nem ignorado fora do padrão"
echo 'SEGREDO=2' >"$wt/.env"
ens "$R3" 30 feat/30-e
[[ $rc -eq 0 && $(cat "$wt/.env") == 'SEGREDO=2' ]]
result $? S182-CA9 "na reutilização, o .env alterado na worktree não é sobrescrito"
R4="$(new_repo d)"
export FAKE_GH="$tmp/d-gh"
echo 'SEGREDO=1' >"$R4/.env"
ens "$R4" 31 feat/31-f
[[ $rc -eq 0 && ! -e $R4/.worktrees/31/.env ]]
result $? S182-CA9 "sem .worktreeinclude, nada é copiado"

# S182-CA10
gitfile="$(cat "$R4/.worktrees/31/.git")"
gitdir_back="$(cat "$R4/.git/worktrees/31/gitdir")"
[[ $gitfile != *"$tmp"* && $gitdir_back != /* ]]
result $? S182-CA10 "o .git da worktree e o gitdir usam caminhos relativos"
mv "$R4" "$tmp/movido"
git -C "$tmp/movido/.worktrees/31" status >/dev/null 2>&1 \
  && [[ $(git -C "$tmp/movido/.worktrees/31" branch --show-current) == feat/31-f ]]
result $? S182-CA10 "depois de mover o clone, a worktree funciona sem git worktree repair"

# S182-CA11: o clean com as fixtures atualizadas pela SPEC-275.
R5="$(new_repo e)"
export FAKE_GH="$tmp/e-gh"
for n in 40 41 42; do ens "$R5" "$n" "feat/$n-x"; done
for n in 40 41 42; do
  git -C "$R5/.worktrees/$n" commit -q --allow-empty -m "trabalho $n"
done
sha() { git -C "$R5/.worktrees/$1" rev-parse HEAD; }
json_for feat/40-x "[{\"number\":3,\"state\":\"CLOSED\",\"headRefOid\":\"$(sha 40)\"},{\"number\":5,\"state\":\"MERGED\",\"headRefOid\":\"$(sha 40)\"}]"
json_for feat/41-x "[{\"number\":6,\"state\":\"MERGED\",\"headRefOid\":\"$(sha 41)\"}]"
echo sujo >"$R5/.worktrees/41/sujo.txt"
json_for feat/42-x "[{\"number\":7,\"state\":\"OPEN\",\"headRefOid\":\"$(sha 42)\"}]"
mkdir -p "$R5/.worktrees/lixo"
# 43: PR fechado, mas com commit local que não está no PR.
git -C "$R5" worktree add -q --relative-paths -b feat/43-x "$R5/.worktrees/43" origin/main
json_for feat/43-x "[{\"number\":8,\"state\":\"CLOSED\",\"headRefOid\":\"$(git -C "$R5/.worktrees/43" rev-parse HEAD)\"}]"
git -C "$R5/.worktrees/43" commit -q --allow-empty -m "fora do PR"
# 44: sem PR.
git -C "$R5" worktree add -q --relative-paths -b feat/44-x "$R5/.worktrees/44" origin/main
# 45: um único MERGED, limpo e contido: continua sendo removido.
git -C "$R5" worktree add -q --relative-paths -b feat/45-x "$R5/.worktrees/45" origin/main
json_for feat/45-x "[{\"number\":9,\"state\":\"MERGED\",\"headRefOid\":\"$(git -C "$R5/.worktrees/45" rev-parse HEAD)\"}]"
# Worktree registrada e apagada à mão: o prune limpa o registro.
git -C "$R5" worktree add -q --relative-paths -b feat/99-x "$tmp/fantasma" origin/main
rm -rf "$tmp/fantasma"
clean "$R5"
[[ $rc -eq 0 ]] && grep -qx 'mantida 40 feat/40-x pr-ambiguo' <<<"$out" && [[ -d $R5/.worktrees/40 ]]
result $? S182-CA11 "PR CLOSED + MERGED na mesma branch: pr-ambiguo, sem remover"
grep -qx 'mantida 41 feat/41-x trabalho-local' <<<"$out" && [[ -f $R5/.worktrees/41/sujo.txt ]]
result $? S182-CA11 "PR MERGED com arquivo não commitado: mantida trabalho-local"
grep -qx 'mantida 43 feat/43-x pr-fechado' <<<"$out" && [[ -d $R5/.worktrees/43 ]]
result $? S182-CA11 "PR CLOSED com commit fora do PR: mantida pr-fechado"
grep -qx 'mantida 42 feat/42-x em-andamento' <<<"$out" && grep -qx 'mantida 44 feat/44-x em-andamento' <<<"$out"
result $? S182-CA11 "PR OPEN e sem PR: mantida em-andamento"
grep -qx 'removida 45 feat/45-x' <<<"$out" && [[ ! -e $R5/.worktrees/45 ]] \
  && ! git -C "$R5" show-ref -q --verify refs/heads/feat/45-x
result $? S182-CA11 "um único MERGED, limpo e contido: remove a worktree e a branch"
grep -qx 'mantida lixo - desconhecida' <<<"$out" && [[ -d $R5/.worktrees/lixo ]]
result $? S182-CA11 "pasta que não é worktree: mantida desconhecida, intocada"
! git -C "$R5" worktree list | grep -q fantasma
result $? S182-CA11 "roda git worktree prune"

# S182-CA12
json_for feat/42-x "[{\"number\":9,\"state\":\"MERGED\",\"headRefOid\":\"$(sha 42)\"}]"
before="$(git -C "$R5" worktree list)"
clean_env "$R5" FAKE_GH_FAIL=1
[[ $rc -eq 1 && $(git -C "$R5" worktree list) == "$before" && -d $R5/.worktrees/42 ]]
result $? S182-CA12 "gh com erro: saída 1 e nenhuma worktree removida"

# S182-CA13
rm -f "$FAKE_GH/calls"
list_out="$(cd "$R5/.worktrees/42" && FAKE_GH_FAIL=1 bash "$sut" list)"; rc=$?
[[ $rc -eq 0 && ! -e $FAKE_GH/calls ]] && grep -qx "42 feat/42-x $R5/.worktrees/42" <<<"$list_out" \
  && grep -qx "41 feat/41-x $R5/.worktrees/41" <<<"$list_out" && ! grep -q lixo <<<"$list_out"
result $? S182-CA13 "list imprime <nº> <branch> <caminho> sem chamar o gh"

# S182-CA17
bad="$(grep -nE 'git (switch|checkout)( |$)' "$repo_dir"/skills/{spec,implementar,revisar}/SKILL.md)"
[[ -z $bad ]]
result $? S182-CA17 "spec, implementar e revisar não mandam git switch nem git checkout${bad:+: $bad}"

# ---------------------------------------------------------------------------
# SPEC-275: clean conservador.
# ---------------------------------------------------------------------------

# CA1: um único CLOSED, limpo, HEAD igual e branch publicada.
R="$(new_repo ca1)"
export FAKE_GH="$tmp/ca1-gh"
ens "$R" 1 feat/1-x
git -C "$R/.worktrees/1" push -q -u origin feat/1-x
sha1="$(head_of "$R/.worktrees/1")"
json_for feat/1-x "[{\"number\":11,\"state\":\"CLOSED\",\"headRefOid\":\"$sha1\"}]"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 1 feat/1-x pr-fechado' <<<"$out" \
  && [[ -d $R/.worktrees/1 ]] \
  && [[ $(git -C "$R" rev-parse refs/heads/feat/1-x) == "$sha1" ]] \
  && [[ -n $(git -C "$R" reflog show feat/1-x 2>/dev/null) ]]
result $? CA1 "PR CLOSED único: pr-fechado, pasta, branch e reflog intactos"

# CA2: um único CLOSED com 2 commits locais além do headRefOid.
R="$(new_repo ca2)"
export FAKE_GH="$tmp/ca2-gh"
ens "$R" 2 feat/2-x
base2="$(head_of "$R/.worktrees/2")"
git -C "$R/.worktrees/2" commit -q --allow-empty -m local1
git -C "$R/.worktrees/2" commit -q --allow-empty -m local2
c1="$(git -C "$R/.worktrees/2" rev-parse HEAD~1)"
c2="$(head_of "$R/.worktrees/2")"
json_for feat/2-x "[{\"number\":12,\"state\":\"CLOSED\",\"headRefOid\":\"$base2\"}]"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 2 feat/2-x pr-fechado' <<<"$out" \
  && git -C "$R" merge-base --is-ancestor "$c1" refs/heads/feat/2-x \
  && git -C "$R" merge-base --is-ancestor "$c2" refs/heads/feat/2-x
result $? CA2 "PR CLOSED com 2 commits locais: pr-fechado e commits alcançáveis pela branch"

# CA3: um único CLOSED, branch nunca publicada e sem outra ref com a ponta.
R="$(new_repo ca3)"
export FAKE_GH="$tmp/ca3-gh"
ens "$R" 3 feat/3-x
git -C "$R/.worktrees/3" commit -q --allow-empty -m so-local
tip3="$(head_of "$R/.worktrees/3")"
only_branch="$(git -C "$R" for-each-ref --contains "$tip3" --format='%(refname)')"
no_remote="$(git -C "$R" branch -r --contains "$tip3" 2>/dev/null)"
json_for feat/3-x "[{\"number\":13,\"state\":\"CLOSED\",\"headRefOid\":\"$tip3\"}]"
clean "$R"
[[ $rc -eq 0 ]] && [[ $only_branch == refs/heads/feat/3-x ]] && [[ -z $no_remote ]] \
  && grep -qx 'mantida 3 feat/3-x pr-fechado' <<<"$out" \
  && [[ $(git -C "$R" rev-parse refs/heads/feat/3-x) == "$tip3" ]] \
  && git -C "$R" cat-file -e "$tip3"
result $? CA3 "PR CLOSED sem outra ref: preservado e a ponta continua na branch, sem fsck"

# CA4: um único CLOSED cujos commits foram aplicados por cherry-pick na main.
R="$(new_repo ca4)"
export FAKE_GH="$tmp/ca4-gh"
ens "$R" 4 feat/4-x
echo nota >"$R/.worktrees/4/nota.txt"
git -C "$R/.worktrees/4" add nota.txt
git -C "$R/.worktrees/4" commit -q -m conteudo
tip4="$(head_of "$R/.worktrees/4")"
git -C "$R" cherry-pick "$tip4" >/dev/null 2>&1
GIT_COMMITTER_DATE="2020-01-01T00:00:00Z" git -C "$R" commit --amend --no-edit -q --date="2020-01-01T00:00:00Z"
git -C "$R" push -q origin main
json_for feat/4-x "[{\"number\":14,\"state\":\"CLOSED\",\"headRefOid\":\"$tip4\"}]"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 4 feat/4-x pr-fechado' <<<"$out" \
  && [[ -d $R/.worktrees/4 ]] && git -C "$R" show-ref -q --verify refs/heads/feat/4-x \
  && [[ $(git -C "$R" rev-parse HEAD) != "$tip4" ]]
result $? CA4 "PR CLOSED integrado por cherry-pick: pr-fechado, sem remoção"

# CA5: um único CLOSED com worktree suja.
R="$(new_repo ca5)"
export FAKE_GH="$tmp/ca5-gh"
ens "$R" 5 feat/5-x
echo sujo >"$R/.worktrees/5/sujo.txt"
json_for feat/5-x "[{\"number\":15,\"state\":\"CLOSED\",\"headRefOid\":\"$(head_of "$R/.worktrees/5")\"}]"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 5 feat/5-x pr-fechado' <<<"$out" && [[ -f $R/.worktrees/5/sujo.txt ]]
result $? CA5 "PR CLOSED com worktree suja: pr-fechado, arquivo não commitado intacto"

# CA6: OPEN, sem PR e CLOSED antigo com OPEN novo.
R="$(new_repo ca6)"
export FAKE_GH="$tmp/ca6-gh"
for n in 1 2 3; do ens "$R" "$n" "feat/$n-x"; done
json_for feat/1-x "[{\"number\":21,\"state\":\"OPEN\",\"headRefOid\":\"$(head_of "$R/.worktrees/1")\"}]"
json_for feat/2-x "[]"
json_for feat/3-x "[{\"number\":20,\"state\":\"CLOSED\",\"headRefOid\":\"$(head_of "$R/.worktrees/3")\"},{\"number\":22,\"state\":\"OPEN\",\"headRefOid\":\"$(head_of "$R/.worktrees/3")\"}]"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 1 feat/1-x em-andamento' <<<"$out" \
  && grep -qx 'mantida 2 feat/2-x em-andamento' <<<"$out" \
  && grep -qx 'mantida 3 feat/3-x em-andamento' <<<"$out" \
  && [[ -d $R/.worktrees/1 && -d $R/.worktrees/2 && -d $R/.worktrees/3 ]]
result $? CA6 "OPEN, sem PR e CLOSED+OPEN: em-andamento, nada removido"

# CA7: dois PRs, nenhum OPEN, com CLOSED+MERGED e MERGED+MERGED.
R="$(new_repo ca7)"
export FAKE_GH="$tmp/ca7-gh"
for n in 1 2; do ens "$R" "$n" "feat/$n-x"; done
json_for feat/1-x "[{\"number\":3,\"state\":\"CLOSED\",\"headRefOid\":\"$(head_of "$R/.worktrees/1")\"},{\"number\":5,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/1")\"}]"
json_for feat/2-x "[{\"number\":6,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/2")\"},{\"number\":7,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/2")\"}]"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 1 feat/1-x pr-ambiguo' <<<"$out" \
  && grep -qx 'mantida 2 feat/2-x pr-ambiguo' <<<"$out" \
  && [[ -d $R/.worktrees/1 && -d $R/.worktrees/2 ]]
result $? CA7 "dois PRs sem OPEN: pr-ambiguo nos dois casos, sem escolher o mais recente"

# CA8: um MERGED limpo e contido remove; trabalho local, pasta não registrada
# e worktree não numérica seguem a regra.
R="$(new_repo ca8)"
export FAKE_GH="$tmp/ca8-gh"
for n in 1 2 3; do ens "$R" "$n" "feat/$n-x"; done
add_wt "$R" 7-x feat/7-x
mkdir -p "$R/.worktrees/4"
json_for feat/1-x "[{\"number\":31,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/1")\"}]"
json_for feat/2-x "[{\"number\":32,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/2")\"}]"
echo sujo >"$R/.worktrees/2/sujo.txt"
json_for feat/3-x "[{\"number\":33,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/3")\"}]"
git -C "$R/.worktrees/3" commit -q --allow-empty -m fora-do-pr
json_for feat/7-x "[{\"number\":34,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/7-x")\"}]"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'removida 1 feat/1-x' <<<"$out" && [[ ! -e $R/.worktrees/1 ]] \
  && ! git -C "$R" show-ref -q --verify refs/heads/feat/1-x
result $? CA8 "um único MERGED, limpo e contido: removida, sem pasta e sem branch"
grep -qx 'mantida 2 feat/2-x trabalho-local' <<<"$out" && [[ -f $R/.worktrees/2/sujo.txt ]]
result $? CA8 "um único MERGED com arquivo não commitado: trabalho-local"
grep -qx 'mantida 3 feat/3-x trabalho-local' <<<"$out" && [[ -d $R/.worktrees/3 ]]
result $? CA8 "um único MERGED com commit fora do PR: trabalho-local"
grep -qx 'mantida 4 - desconhecida' <<<"$out" && [[ -d $R/.worktrees/4 ]]
result $? CA8 "pasta não registrada: desconhecida, intocada"
grep -qx 'removida 7-x feat/7-x' <<<"$out" && [[ ! -e $R/.worktrees/7-x ]]
result $? CA8 "worktree registrada não numérica com um MERGED limpo: removida, como hoje"

# CA9: git status falhando e headRefOid ausente do repositório local.
R="$(new_repo ca9)"
export FAKE_GH="$tmp/ca9-gh"
for n in 1 2; do ens "$R" "$n" "feat/$n-x"; done
json_for feat/1-x "[{\"number\":41,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/1")\"}]"
idx="$(git -C "$R/.worktrees/1" rev-parse --path-format=absolute --git-path index)"
printf 'lixo' >"$idx"
git -C "$R/.worktrees/1" status --porcelain >/dev/null 2>&1
st_rc=$?
if (( st_rc == 0 )); then
  result 1 CA9 "pré-condição do CA9 não ocorreu: o git status não falhou"
else
  result 0 CA9 "pré-condição do CA9: o git status falha com o índice inválido"
fi
json_for feat/2-x '[{"number":42,"state":"MERGED","headRefOid":"1111111111111111111111111111111111111111"}]'
! git -C "$R" cat-file -e 1111111111111111111111111111111111111111 2>/dev/null
result $? CA9 "pré-condição do CA9: o headRefOid válido não existe no repositório local"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 1 feat/1-x trabalho-local' <<<"$out" \
  && grep -qx 'mantida 2 feat/2-x trabalho-local' <<<"$out" \
  && [[ -d $R/.worktrees/1 && -d $R/.worktrees/2 ]]
result $? CA9 "git status falhando ou headRefOid ausente: trabalho-local, sem remoção"

# CA10: lote com a primeira elegível e falha só na segunda consulta.
R="$(new_repo ca10)"
export FAKE_GH="$tmp/ca10-gh"
for n in 1 2; do ens "$R" "$n" "feat/$n-x"; done
for n in 1 2; do
  json_for "feat/$n-x" "[{\"number\":5$n,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/$n")\"}]"
done
rm -f "$FAKE_GH/calls"
clean_env "$R" FAKE_GH_FAIL_FROM=2
[[ $rc -eq 1 ]] && ! grep -q '^removida ' <<<"$out" \
  && [[ -d $R/.worktrees/1 && -d $R/.worktrees/2 ]] \
  && git -C "$R" show-ref -q --verify refs/heads/feat/1-x \
  && git -C "$R" show-ref -q --verify refs/heads/feat/2-x \
  && grep -q 'feat/2-x' "$tmp/err"
result $? CA10 "gh falha na segunda consulta: saída 1, nenhuma remoção, stderr com a branch"
rm -f "$FAKE_GH/calls"
clean_env "$R" FAKE_GH_FAIL_FROM=2 FAKE_GH_FAIL_JSON=1
[[ $rc -eq 1 ]] && ! grep -q '^removida ' <<<"$out" \
  && [[ -d $R/.worktrees/1 && -d $R/.worktrees/2 ]] \
  && grep -q 'feat/2-x' "$tmp/err"
result $? CA10 "gh sai 1 imprimindo JSON válido: saída 1, nenhuma remoção"

# CA11: resposta inválida em qualquer worktree do lote, um caso por fixture.
R="$(new_repo ca11)"
export FAKE_GH="$tmp/ca11-gh"
for n in 1 2; do ens "$R" "$n" "feat/$n-x"; done
json_for feat/1-x "[{\"number\":51,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/1")\"}]"
oid="$(head_of "$R/.worktrees/2")"
valid="{\"number\":9,\"state\":\"OPEN\",\"headRefOid\":\"$oid\"}"
fixtures=(
  "parse|"
  "parse|texto que não é JSON"
  "parse|[] []"
  "semantica|{}"
  "semantica|[null]"
  "semantica|[12]"
  "semantica|[\"x\"]"
  "semantica|[[]]"
  "semantica|[{\"state\":\"OPEN\",\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":null,\"state\":\"OPEN\",\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":0,\"state\":\"OPEN\",\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":-3,\"state\":\"OPEN\",\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":1.5,\"state\":\"OPEN\",\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":\"12\",\"state\":\"OPEN\",\"headRefOid\":\"$oid\"}]"
  "semantica|[$valid,$valid]"
  "semantica|[{\"number\":7,\"state\":\"OPEN\",\"headRefOid\":\"$oid\"},{\"number\":7,\"state\":\"CLOSED\",\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":7,\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":7,\"state\":null,\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":7,\"state\":\"DRAFT\",\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":7,\"state\":\"merged\",\"headRefOid\":\"$oid\"}]"
  "semantica|[{\"number\":7,\"state\":\"OPEN\"}]"
  "semantica|[{\"number\":7,\"state\":\"OPEN\",\"headRefOid\":null}]"
  "semantica|[{\"number\":7,\"state\":\"OPEN\",\"headRefOid\":\"aaaa\"}]"
  "semantica|[{\"number\":7,\"state\":\"OPEN\",\"headRefOid\":\"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\"}]"
  "semantica|[{\"number\":7,\"state\":\"OPEN\",\"headRefOid\":\"$(printf 'a%.0s' {1..64})\"}]"
)
for fixture in "${fixtures[@]}"; do
  kind="${fixture%%|*}"
  body="${fixture#*|}"
  json_for feat/2-x "$body"
  clean "$R"
  if [[ $kind == parse ]]; then
    expected='JSON inválido'
  else
    expected='fora do contrato'
  fi
  [[ $rc -eq 1 ]] && ! grep -q '^removida ' <<<"$out" \
    && [[ -d $R/.worktrees/1 && -d $R/.worktrees/2 ]] \
    && git -C "$R" show-ref -q --verify refs/heads/feat/1-x \
    && grep -q 'feat/2-x' "$tmp/err" && grep -q "$expected" "$tmp/err"
  result $? CA11 "$kind: $body"
done
# Uma resposta válida com um campo a mais não é inválida (e remove a elegível).
json_for feat/2-x "[{\"number\":9,\"state\":\"OPEN\",\"headRefOid\":\"$oid\",\"title\":\"x\"}]"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 2 feat/2-x em-andamento' <<<"$out" \
  && grep -qx 'removida 1 feat/1-x' <<<"$out"
result $? CA11 "resposta válida com campo a mais não é inválida"

# CA12: contagem do limite e da saída 5.
R="$(new_repo ca12)"
export FAKE_GH="$tmp/ca12-gh"
for n in 1 2 3; do ens "$R" "$n" "feat/$n-x"; done
add_wt "$R" 7-x feat/7-x
mkdir -p "$R/.worktrees/8" "$R/.worktrees/notas"
json_for feat/1-x "[{\"number\":11,\"state\":\"CLOSED\",\"headRefOid\":\"$(head_of "$R/.worktrees/1")\"}]"
json_for feat/2-x "[{\"number\":12,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/2")\"}]"
json_for feat/3-x "[{\"number\":13,\"state\":\"OPEN\",\"headRefOid\":\"$(head_of "$R/.worktrees/3")\"}]"
ens "$R" 9 feat/9-z
line1="$(sed -n '1p' "$tmp/err")"
[[ $rc -eq 5 && ! -e $R/.worktrees/9 ]] && ! git -C "$R" show-ref -q --verify refs/heads/feat/9-z \
  && [[ $line1 == *"já há 3 worktrees de issue neste clone: #1 (feat/1-x), #2 (feat/2-x), #3 (feat/3-x). A fábrica aceita 3; termine uma antes."* ]] \
  && [[ $line1 != *7-x* && $line1 != *'#8'* && $line1 != *notas* ]]
result $? CA12 "3 numéricas registradas: quarta sai 5 e a primeira linha cita só as 3"
rm -f "$FAKE_GH/calls"
ens "$R" 8 feat/8-nova
[[ $rc -eq 3 && ! -e $FAKE_GH/calls && -d $R/.worktrees/8 ]] && grep -q 'existe e não é uma worktree' "$tmp/err"
result $? CA12 "pasta não registrada no caminho pedido: saída 3, sem gh, pasta intocada"
ens "$R" 1 feat/1-x
[[ $rc -eq 0 && $(tail -n 1 <<<"$out") == "$R/.worktrees/1" ]]
result $? CA12 "a worktree preservada é reusada com saída 0"
R="$(new_repo ca12b)"
export FAKE_GH="$tmp/ca12b-gh"
for n in 1 2; do ens "$R" "$n" "feat/$n-x"; done
add_wt "$R" 7-x feat/7-x
mkdir -p "$R/.worktrees/8" "$R/.worktrees/notas"
ens "$R" 9 feat/9-z
[[ $rc -eq 0 && -d $R/.worktrees/9 ]]
result $? CA12 "com 2 numéricas, a 7-x, a 8 e a notas, uma nova sai 0"

# CA13: diagnóstico da saída 5.
R="$(new_repo ca13)"
export FAKE_GH="$tmp/ca13-gh"
for n in 1 2 3; do ens "$R" "$n" "feat/$n-x"; done
json_for feat/1-x "[{\"number\":11,\"state\":\"CLOSED\",\"headRefOid\":\"$(head_of "$R/.worktrees/1")\"}]"
json_for feat/2-x "[{\"number\":12,\"state\":\"MERGED\",\"headRefOid\":\"$(head_of "$R/.worktrees/2")\"}]"
json_for feat/3-x "[{\"number\":13,\"state\":\"OPEN\",\"headRefOid\":\"$(head_of "$R/.worktrees/3")\"}]"
ens "$R" 9 feat/9-z
diag="$(tail -n +2 "$tmp/err")"
[[ $rc -eq 5 ]] && [[ $(grep -c '^issue-worktree: #' <<<"$diag") -eq 3 ]] \
  && grep -q '#1 (feat/1-x): preservada: o PR #11 foi fechado sem merge' <<<"$diag" \
  && grep -q 'A fábrica ainda não tem o descarte explícito' <<<"$diag"
result $? CA13 "saída 5: uma linha por worktree contada, com a classificação"
merged_line="$(grep '#2 (feat/2-x):' <<<"$diag")"
[[ $merged_line == *'elegível à remoção pela regra atual'* && $merged_line == *reavalia* \
  && $merged_line == *'#277'* && $merged_line != *'a remove'* ]]
result $? CA13 "a worktree removível aparece como elegível, com reavaliação e #277"
grep -q '#3 (feat/3-x): em andamento (PR #13 aberto)' <<<"$diag"
result $? CA13 "a worktree com PR aberto aparece como em andamento"
calls_validas
result $? CA17 "as consultas do diagnóstico pedem --limit 30 e --json number,state,headRefOid"
out="$(cd "$R" && env FAKE_GH_FAIL=1 bash "$sut" ensure 9 feat/9-z 2>"$tmp/err")"; rc=$?
diag="$(tail -n +2 "$tmp/err")"
[[ $rc -eq 5 && $(grep -c 'motivo desconhecido' <<<"$diag") -eq 3 ]]
result $? CA13 "com o gh falhando, cada linha diz motivo desconhecido e a saída continua 5"
R="$(new_repo ca13b)"
export FAKE_GH="$tmp/ca13b-gh"
ens "$R" 1 feat/1-x
rm -f "$FAKE_GH/calls"
ens "$R" 2 feat/2-b
[[ $rc -eq 0 && ! -e $FAKE_GH/calls ]]
result $? CA13 "o caminho de sucesso do ensure não chama o gh"
rm -f "$FAKE_GH/calls"
ens "$R" 1 feat/1-x
[[ $rc -eq 0 && ! -e $FAKE_GH/calls ]]
result $? CA13 "o reuso não chama o gh"
mkdir -p "$R/.worktrees/8"
rm -f "$FAKE_GH/calls"
ens "$R" 8 feat/8-b
[[ $rc -eq 3 && ! -e $FAKE_GH/calls ]]
result $? CA13 "a saída 3 não chama o gh"

# CA14: os consumidores acompanham o contrato.
avancar="$repo_dir/skills/avancar/SKILL.md"
status="$repo_dir/skills/status/SKILL.md"
grep -q 'pr-fechado' "$avancar" && grep -q 'pr-ambiguo' "$avancar"
result $? CA14 "o avancar cita pr-fechado e pr-ambiguo nos alertas"
! grep -q 'a próxima etapa ou o `/fabrica:avancar` a remove' "$status" \
  && grep -q 'foi fechado sem merge' "$status" && grep -q 'mais de um PR' "$status" \
  && grep -q 'pode ser elegível' "$status" && grep -q '#277' "$status"
result $? CA14 "o status traz os textos de CLOSED e de mais de um PR, e o MERGED com a #277"
! grep -Eq 'depois do PR fechado|de PRs já fechados' \
  "$repo_dir/skills/spec/SKILL.md" "$repo_dir/skills/implementar/SKILL.md" \
  "$repo_dir/skills/status/estados.md" \
  && grep -q 'depois do merge do PR' "$repo_dir/skills/status/estados.md" \
  && grep -q 'PRs já mergeados' "$repo_dir/skills/spec/SKILL.md" \
  && grep -q 'PRs já mergeados' "$repo_dir/skills/implementar/SKILL.md"
result $? CA14 "spec, implementar e estados.md não dizem mais que a remoção é depois do PR fechado"

# CA17: completude da consulta e respostas com 1, 30 e 31 itens.
R="$(new_repo ca17)"
export FAKE_GH="$tmp/ca17-gh"
ens "$R" 1 feat/1-x
sha17="$(head_of "$R/.worktrees/1")"
rm -f "$FAKE_GH/calls"
{
  printf '['
  for i in $(seq 1 29); do
    printf '{"number":%d,"state":"CLOSED","headRefOid":"%s"},' "$i" "$sha17"
  done
  printf '{"number":30,"state":"MERGED","headRefOid":"%s"}]' "$sha17"
} >"$FAKE_GH/feat_1-x.json"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 1 feat/1-x pr-ambiguo' <<<"$out" && [[ -d $R/.worktrees/1 ]]
result $? CA17 "30 itens sem OPEN com um MERGED contido: pr-ambiguo, sem remoção"
{
  printf '['
  for i in $(seq 1 29); do
    if (( i == 5 )); then
      printf '{"number":%d,"state":"OPEN","headRefOid":"%s"},' "$i" "$sha17"
    else
      printf '{"number":%d,"state":"CLOSED","headRefOid":"%s"},' "$i" "$sha17"
    fi
  done
  printf '{"number":30,"state":"MERGED","headRefOid":"%s"}]' "$sha17"
} >"$FAKE_GH/feat_1-x.json"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'mantida 1 feat/1-x em-andamento' <<<"$out"
result $? CA17 "30 itens com um OPEN: em-andamento"
{
  printf '['
  for i in $(seq 1 30); do
    printf '{"number":%d,"state":"CLOSED","headRefOid":"%s"},' "$i" "$sha17"
  done
  printf '{"number":31,"state":"MERGED","headRefOid":"%s"}]' "$sha17"
} >"$FAKE_GH/feat_1-x.json"
clean "$R"
[[ $rc -eq 1 ]] && ! grep -q '^removida ' <<<"$out" && [[ -d $R/.worktrees/1 ]] \
  && grep -q 'fora do contrato' "$tmp/err"
result $? CA17 "31 itens: saída 1, fora do contrato, nada removido"
json_for feat/1-x "[{\"number\":30,\"state\":\"MERGED\",\"headRefOid\":\"$sha17\"}]"
clean "$R"
[[ $rc -eq 0 ]] && grep -qx 'removida 1 feat/1-x' <<<"$out" && [[ ! -e $R/.worktrees/1 ]]
result $? CA17 "um único MERGED, limpo e contido: removida"
calls_validas
result $? CA17 "toda consulta pediu --limit 30 e --json number,state,headRefOid"

echo
if (( failures )); then
  echo "$failures de $total casos falharam."
  exit 1
fi
echo "Todos os $total casos passaram."
