#!/usr/bin/env bash
# Testa o scripts/issue-worktree.sh (SPEC-182) com um HOME temporário,
# repositórios locais com remote --bare, sem rede.
# Uso: bash scripts/test-issue-worktree.sh
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="$(cd "$script_dir/.." && pwd)"
sut="$script_dir/issue-worktree.sh"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

unset GIT_CONFIG_GLOBAL XDG_CONFIG_HOME GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE FABRICA_GH_BIN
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
    printf 'ok      %-5s %s\n' "$2" "$3"
  else
    failures=$((failures + 1))
    printf 'FALHOU  %-5s %s\n' "$2" "$3"
  fi
}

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
  echo "$r"
}

# ens <dir> <args...>: roda o ensure a partir de <dir>; saída em $out, código em $rc.
ens() {
  local d=$1; shift
  out="$(cd "$d" && bash "$sut" ensure "$@" 2>"$tmp/err")"; rc=$?
}

# ---------------------------------------------------------------------------
R="$(new_repo a)"
head_before="$(git -C "$R" rev-parse HEAD) $(git -C "$R" symbolic-ref HEAD)"
git -C "$R.git" update-ref refs/heads/main "$(git -C "$R" rev-parse HEAD)"

# CA1
ens "$R" 7 feat/7-x
[[ $rc -eq 0 && $(tail -n 1 <<<"$out") == "$R/.worktrees/7" && -d $R/.worktrees/7 \
  && $(git -C "$R/.worktrees/7" branch --show-current) == feat/7-x \
  && $(git -C "$R/.worktrees/7" rev-parse HEAD) == $(git -C "$R" rev-parse origin/main) \
  && "$(git -C "$R" rev-parse HEAD) $(git -C "$R" symbolic-ref HEAD)" == "$head_before" ]]
result $? CA1 "ensure cria .worktrees/7 em feat/7-x a partir de origin/main, sem mudar o HEAD do clone"
[[ -z $(git -C "$R/.worktrees/7" rev-parse --abbrev-ref '@{upstream}' 2>/dev/null) ]]
result $? CA1 "a branch nova não rastreia a origin/main"

# CA2
echo rascunho >"$R/.worktrees/7/nao-commitado.txt"
ens "$R" 7 feat/7-x
[[ $rc -eq 0 && $(tail -n 1 <<<"$out") == "$R/.worktrees/7" && $(cat "$R/.worktrees/7/nao-commitado.txt") == rascunho ]]
result $? CA2 "segundo ensure reusa a worktree sem perder o arquivo não commitado"

# CA3
ens "$R/.worktrees/7" 8 feat/8-y
[[ $rc -eq 0 && $(tail -n 1 <<<"$out") == "$R/.worktrees/8" && -d $R/.worktrees/8 && ! -e $R/.worktrees/7/.worktrees ]]
result $? CA3 "chamado de dentro da worktree 7, cria <clone>/.worktrees/8"

# CA4
git clone -q "$R.git" "$tmp/outro"
git -C "$tmp/outro" switch -q -c feat/9-z
git -C "$tmp/outro" commit -q --allow-empty -m remoto
git -C "$tmp/outro" push -q origin feat/9-z
remote_sha="$(git -C "$tmp/outro" rev-parse HEAD)"
ens "$R" 9 feat/9-z
[[ $rc -eq 0 && $(git -C "$R/.worktrees/9" rev-parse HEAD) == "$remote_sha" \
  && $(git -C "$R/.worktrees/9" rev-parse --abbrev-ref '@{upstream}') == origin/feat/9-z ]]
result $? CA4 "branch só em origin vira branch local rastreando origin/feat/9-z"

# CA6: 7, 8 e 9 ocupam as 3 vagas.
ens "$R" 10 feat/10-w
[[ $rc -eq 5 && ! -e $R/.worktrees/10 ]] && ! git -C "$R" show-ref -q --verify refs/heads/feat/10-w \
  && grep -q '#7' "$tmp/err"
result $? CA6 "4ª worktree: saída 5, sem criar pasta nem branch, citando as issues"
ens "$R" 8 feat/8-y
[[ $rc -eq 0 ]]
result $? CA6 "reusar uma das 3 continua com saída 0"

# CA5
git -C "$R" branch -q feat/11-v
git -C "$R" switch -q feat/11-v
R2="$(new_repo b)"
git -C "$R2" switch -q -c feat/7-x
ens "$R2" 7 feat/7-x
[[ $rc -eq 4 && ! -e $R2/.worktrees/7 ]] && grep -qF "$R2" "$tmp/err"
result $? CA5 "branch em uso no clone principal: saída 4, cita o clone, não cria pasta"
git -C "$R2" switch -q main
git -C "$R" switch -q main
ens "$R" 7 feat/outra
[[ $rc -eq 3 && $(git -C "$R/.worktrees/7" branch --show-current) == feat/7-x ]] && grep -q "feat/7-x" "$tmp/err"
result $? CA5 "worktree em outra branch: saída 3, sem mexer"

# CA7
for args in "abc feat/x" "0 feat/x" "-1 feat/x" "12" "1.5 feat/x" "12 feat/x extra"; do
  # shellcheck disable=SC2086
  ens "$R2" $args
  [[ $rc -eq 2 && ! -e $R2/.worktrees ]]
  result $? CA7 "ensure $args: saída 2, sem criar nada"
done

# CA8
ens "$R2" 20 feat/20-a
ens "$R2" 21 feat/21-b
[[ $(grep -cxF '/.worktrees/' "$R2/.git/info/exclude") -eq 1 && -z $(git -C "$R2" status --porcelain) ]]
result $? CA8 "/.worktrees/ uma vez no exclude e o git status do clone limpo"

# CA9
R3="$(new_repo c)"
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
result $? CA9 "copia os arquivos ignorados que casam com o .worktreeinclude, com o caminho relativo"
[[ $(cat "$wt/README.md") == base && ! -e $wt/x.log ]]
result $? CA9 "não copia arquivo rastreado nem ignorado fora do padrão"
echo 'SEGREDO=2' >"$wt/.env"
ens "$R3" 30 feat/30-e
[[ $rc -eq 0 && $(cat "$wt/.env") == 'SEGREDO=2' ]]
result $? CA9 "na reutilização, o .env alterado na worktree não é sobrescrito"
R4="$(new_repo d)"
echo 'SEGREDO=1' >"$R4/.env"
ens "$R4" 31 feat/31-f
[[ $rc -eq 0 && ! -e $R4/.worktrees/31/.env ]]
result $? CA9 "sem .worktreeinclude, nada é copiado"

# CA10
gitfile="$(cat "$R4/.worktrees/31/.git")"
gitdir_back="$(cat "$R4/.git/worktrees/31/gitdir")"
[[ $gitfile != *"$tmp"* && $gitdir_back != /* ]]
result $? CA10 "o .git da worktree e o gitdir usam caminhos relativos"
mv "$R4" "$tmp/movido"
git -C "$tmp/movido/.worktrees/31" status >/dev/null 2>&1 \
  && [[ $(git -C "$tmp/movido/.worktrees/31" branch --show-current) == feat/31-f ]]
result $? CA10 "depois de mover o clone, a worktree funciona sem git worktree repair"

# Fábrica Next: nem o ensure nem uma chamada antiga a clean descartam trabalho.
R5="$(new_repo e)"
ens "$R5" 40 feat/40-x
wt="$R5/.worktrees/40"
git -C "$wt" commit -q --allow-empty -m "trabalho fora de PR fechado"
local_head="$(git -C "$wt" rev-parse HEAD)"
printf 'mudança rastreada
' >>"$wt/README.md"
echo rascunho >"$wt/arquivo-novo"
echo local >"$wt/x.log"
ens "$R5" 40 feat/40-x
[[ $rc -eq 0 && "$out" == "$wt" && "$(git -C "$wt" rev-parse HEAD)" == "$local_head" &&
  $(cat "$wt/arquivo-novo") == rascunho && $(cat "$wt/x.log") == local ]] &&
  grep -q 'alterações locais' "$tmp/err" && grep -q 'Preserve os commits locais' "$tmp/err"
result $? Next "retomada sinaliza alterações, não rastreados, ignorados e commits locais"

# Se consultado, o PR simulado daria CLOSED com o head atual.
cat >"$tmp/gh" <<EOF
#!/usr/bin/env bash
touch "$tmp/gh-chamado"
echo '[{"number":1,"state":"CLOSED","headRefOid":"$local_head"}]'
EOF
chmod +x "$tmp/gh"
(cd "$R5" && FABRICA_GH_BIN="$tmp/gh" bash "$sut" clean >"$tmp/out" 2>"$tmp/err"); rc=$?
[[ $rc -eq 2 && ! -e "$tmp/gh-chamado" && "$(git -C "$wt" rev-parse HEAD)" == "$local_head" &&
  -f "$wt/arquivo-novo" && -f "$wt/x.log" ]]
result $? Next "chamada antiga a clean preserva a worktree e a branch de PR fechado"

list_out="$(cd "$wt" && bash "$sut" list)"; rc=$?
[[ $rc -eq 0 && ! -e "$tmp/gh-chamado" ]] && grep -qx "40 feat/40-x $wt" <<<"$list_out"
result $? CA13 "list imprime <nº> <branch> <caminho> sem chamar o gh"

git -C "$R5" update-ref -d refs/remotes/origin/main
ens "$R5" 40 feat/40-x
[[ $rc -eq 1 && "$(git -C "$wt" rev-parse HEAD)" == "$local_head" && -f "$wt/x.log" ]]
result $? Next "base não verificável para a retomada e deixa o trabalho intacto"

# CA17
bad="$(grep -nE 'git (switch|checkout)( |$)' "$repo_dir"/skills/{spec,implementar,revisar}/SKILL.md)"
[[ -z $bad ]]
result $? CA17 "spec, implementar e revisar não mandam git switch nem git checkout${bad:+: $bad}"

echo
if (( failures )); then
  echo "$failures de $total casos falharam."
  exit 1
fi
echo "Todos os $total casos passaram."
