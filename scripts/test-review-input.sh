#!/usr/bin/env bash
# Testes do scripts/review-input.py build (SPEC-262, 262.2-B: CA6, CA11 e CA17).
#
# Tudo offline: um `gh` falso em bash que serve JSON fixo por rota (FABRICA_GH_BIN),
# repositórios git e `origin` bare temporários e a custódia do review-result.py.
# Nenhum teste fala com a rede, com o GitHub real ou com um modelo.
#
# Uso: bash scripts/test-review-input.sh
set -uo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
script="$raiz/scripts/review-input.py"
nucleo="$raiz/scripts/review-result.py"
fx="$raiz/scripts/fixtures/review-result"
tmp="$(mktemp -d)"
trap 'chmod -R u+w "$tmp" 2>/dev/null; rm -rf "$tmp"' EXIT
chmod 700 "$tmp"

export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_AUTHOR_NAME=teste GIT_AUTHOR_EMAIL=teste@exemplo.invalid
export GIT_COMMITTER_NAME=teste GIT_COMMITTER_EMAIL=teste@exemplo.invalid
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE FABRICA_BASE_DRIFT_BIN

total=0
failures=0
check() { # check <CA> <descrição> <esperado> <obtido>
  total=$((total + 1))
  if [[ "$4" == "$3" ]]; then printf 'ok      %-4s %s\n' "$1" "$2"
  else failures=$((failures + 1)); printf 'FALHOU  %-4s %s\n        esperado: %s\n        obtido:   %s\n' "$1" "$2" "$3" "$4"; fi
}

rr() { python3 -I "$nucleo" "$@"; }
ri() { python3 -I "$script" "$@"; }
rc() { "$@" >"$tmp/out" 2>"$tmp/err"; echo $?; }
jm() { jq "$2" "$1" >"$3"; }
nova_custodia() { mktemp -d "$tmp/custodia-XXXXXX"; }
serie="feat/900-issue-state-json"
Z40=0000000000000000000000000000000000000000
S6=6666666666666666666666666666666666666666

# --- gh falso: uma rota, um arquivo; rota sem arquivo falha (fonte indisponível) --------
gd="$tmp/gh"; mkdir -p "$gd" "$tmp/bin"
cat >"$tmp/bin/gh" <<'GH'
#!/usr/bin/env bash
d="$FAKE_GH_DIR"
echo "$*" >>"$d/chamadas.log"
if [[ "${1:-}" == pr && "${2:-}" == view ]]; then f="$d/pr-view.json"
elif [[ "${1:-}" == api ]]; then
  shift; rota=""
  for x in "$@"; do [[ "$x" == -* ]] || { rota="$x"; break; }; done
  f="$d/$(printf '%s' "$rota" | sed 's|/|__|g; s|?|@@|g; s|&|%%|g').json"
else exit 1; fi
[[ -f "$f" ]] || exit 1
cat "$f"
GH
chmod +x "$tmp/bin/gh"
export FABRICA_GH_BIN="$tmp/bin/gh" FAKE_GH_DIR="$gd"
R=repos/exemplo/projeto
arq() { printf '%s' "$1" | sed 's|/|__|g; s|?|@@|g; s|&|%%|g'; }
gh_set() { printf '%s' "$2" >"$gd/$(arq "$1").json"; }
gh_rm() { rm -f "$gd/$(arq "$1").json"; }

# --- projeto: main (B0), origin com a main avançada (M1) e a branch da issue (H1, H2) ----
origem="$tmp/origem.git"; git init -q --bare -b main "$origem"
p="$tmp/projeto"; git init -q -b main "$p"
(
  cd "$p" || exit 1
  mkdir -p scripts specs .github/workflows .fabrica
  for f in scripts/issue-state.py scripts/test-issue-state-json.sh; do seq 1 50 | sed "s|^|$f |" >"$f"; done
  printf 'sbx\n' >.fabrica/isolamento.txt
  printf '# README\n' >README.md
  cat >specs/SPEC-900.md <<'SPEC'
# SPEC-900: exemplo

## Critérios de aceite
| ID | Critério | Verificação |
|---|---|---|
| CA1 | primeiro | unitário |
| CA2 | segundo | unitário |
| CA3 | terceiro | unitário |

## Fora de escopo
| CA99 | não é critério |
SPEC
  printf 'on:\n  pull_request:\njobs: {}\n' >.github/workflows/ci.yml
  git add -A && git commit -qm base
  git remote add origin "$origem"
  git checkout -qb "$serie"
  echo v1 >>scripts/issue-state.py && git commit -qam h1
  echo v2 >>scripts/issue-state.py && echo t2 >>scripts/test-issue-state-json.sh && git commit -qam h2
  git checkout -q main && echo novo >>README.md && git commit -qam m1 && git push -q origin main
  git checkout -q "$serie"
) >/dev/null 2>&1
B0="$(git -C "$p" rev-parse main~1)"; M1="$(git -C "$p" rev-parse main)"
H1="$(git -C "$p" rev-parse "$serie~1")"; H2="$(git -C "$p" rev-parse "$serie")"
SPEC_BLOB="$(git -C "$p" rev-parse "$H2:specs/SPEC-900.md")"
SPEC_COMMIT="$B0"
OUTRO_BLOB="$(git -C "$p" rev-parse "$H2:README.md")"
# H3: merge limpo da base na branch; HM é só um merge, sem outra mudança
git -C "$p" branch -q merge-limpo "$H2"
( cd "$p" && git checkout -q merge-limpo && git merge -q --no-ff -m merge-base origin/main && git checkout -q "$serie" ) >/dev/null 2>&1
HM="$(git -C "$p" rev-parse merge-limpo)"
# branch com a spec editada e com uma linha de "aprovação humana" (nunca é fonte)
git -C "$p" branch -q editada "$H2"
( cd "$p" && git checkout -q editada && printf '\nAprovação humana: fulano, 2026-11-20\n| CA4 | novo | unitário |\n' >>specs/SPEC-900.md \
  && git commit -qam 'docs: edita a spec' && git checkout -q "$serie" ) >/dev/null 2>&1
EDIT_COMMIT="$(git -C "$p" rev-parse editada)"; EDIT_BLOB="$(git -C "$p" rev-parse "editada:specs/SPEC-900.md")"
git -C "$p" branch -q politica "$H2"
( cd "$p" && git checkout -q politica && printf '{"publicar": true, "entradas_nao_sensiveis": ["x"]}\n' >.fabrica/revisoes.json \
  && git add -A && git commit -qm 'chore: política na branch' && git checkout -q "$serie" ) >/dev/null 2>&1

ambiente="$tmp/ambiente.json"
jq '.ambiente_atual' "$fx/entrada-r1.json" >"$ambiente"
corpo_spec="<!-- fabrica:spec -->
**Spec:** specs/SPEC-900.md
**Commit:** $SPEC_COMMIT
**Blob:** $SPEC_BLOB"

# estado base do GitHub falso: aprovação válida, PR 77 sem pedidos, CI verde no head
base_gh() {
  rm -f "$gd"/*.json "$gd/chamadas.log"
  gh_set "$R" '{"id":123456,"full_name":"exemplo/projeto","visibility":"private","private":true}'
  gh_set "$R/issues/900" '{"labels":[{"name":"spec-aprovada"},{"name":"outra"}]}'
  gh_set "$R/issues/900/timeline" '[{"event":"labeled","id":1001,"created_at":"2026-11-20T12:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}}]'
  gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo_spec" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b}]')"
  gh_set "$R/collaborators/aprovador/permission" '{"permission":"admin","role_name":"admin"}'
  gh_set "$R/collaborators/autor/permission" '{"permission":"write","role_name":"write"}'
  gh_set "$R/issues/77/comments" '[]'
  gh_set "$R/pulls/77/reviews" '[]'
  gh_set "$R/pulls/77/comments" '[]'
  gh_set 'pr-view' '{}'
  printf '%s' '{"number":77,"headRefOid":"x"}' >"$gd/pr-view.json"
  gh_set "$R/actions/runs?head_sha=$H2&per_page=100" "$(jq -n --arg h "$H2" '{"workflow_runs":[{"html_url":"https://github.com/exemplo/projeto/actions/runs/1","head_sha":$h,"status":"completed","conclusion":"success"}]}')"
}
base_gh

# build [args...]: roda no estado atual do gh falso; o resultado vai para $tmp/in.json
n_build=0
build() {
  n_build=$((n_build + 1)); rm -f "$tmp/in.json"
  ri build --issue 900 --wt "$p" --repo exemplo/projeto --saida "$tmp/in.json" --ambiente "$ambiente" "$@" >"$tmp/bout" 2>"$tmp/err"
  echo $?
}
campo() { jq -cS "$1" "$tmp/in.json"; }
esp() { jq -cS . <<<"$1"; }
# codigos_spec <entrada> [blob julgado]: o gate avalia a aprovação (D16) do review_input montado
codigos_spec() {
  python3 -I - "$nucleo" "$1" "${2:-}" <<'PY'
import importlib.util, json, sys
sys.dont_write_bytecode = True
s = importlib.util.spec_from_file_location("rr", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
ent = m._ler_entrada(sys.argv[2])
julgada = dict(ent["spec"])
if sys.argv[3]:
    julgada["blob"] = sys.argv[3]
print(",".join(sorted(m._codigos_spec(None, ent, {"spec": julgada}, ent["labels"]))))
PY
}
# aprova: build mais a avaliação do gate
aprova() { build "$@" >/dev/null; codigos_spec "$tmp/in.json"; }

echo "== CA11: cada campo pela fonte certa"
check CA11 "build sai com 0 e grava a entrada" 0 "$(build --pr 77)"
carrega_entrada() {
  python3 -I - "$nucleo" "$1" <<'PY' >/dev/null 2>&1
import importlib.util, sys
sys.dont_write_bytecode = True
s = importlib.util.spec_from_file_location("rr", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
m._ler_entrada(sys.argv[2])
PY
  echo $?
}
check CA11 "o resultado passa no carregador do review-result.py (_ler_entrada)" 0 "$(carrega_entrada "$tmp/in.json")"
check CA11 "projeto: repo e repo_id do gh api repos/{dono}/{repo}" '{"repo":"exemplo/projeto","repo_id":123456}' "$(campo .projeto)"
check CA11 "issue pelo argumento, serie pela branch da worktree, pr pelo argumento" "[900,\"$serie\",77]" "$(campo '[.issue,.serie,.pr]')"
check CA11 "head da worktree" "\"$H2\"" "$(campo .head)"
check CA11 "head_anterior null sem histórico, rodada 1, tentativa e nonce null" '[null,1,null,null]' "$(campo '[.head_anterior,.rodada,.tentativa,.nonce]')"
check CA11 "base: ref, sha de origin/main depois do fetch e merge-base" "$(esp "{\"ref\":\"origin/main\",\"sha\":\"$M1\",\"merge_base\":\"$B0\"}")" \
  "$(campo '.base|{ref,sha,merge_base}')"
check CA11 "base.drift é a saída literal do base-drift.sh local" '"atras-sem-sobreposicao 1"' "$(campo .base.drift)"
cat >"$tmp/drift-falso.sh" <<'D'
#!/usr/bin/env bash
echo "sobreposicao 2 a.txt b.txt"
D
check CA11 "base.drift gravado (FABRICA_BASE_DRIFT_BIN)" '"sobreposicao 2 a.txt b.txt"' \
  "$(FABRICA_BASE_DRIFT_BIN="$tmp/drift-falso.sh" build --pr 77 >/dev/null; campo .base.drift)"
printf '#!/usr/bin/env bash\nexit 1\n' >"$tmp/drift-quebrado.sh"
check CA11 "base.drift indisponível vira o estado explícito, nunca um valor adivinhado" '"indisponivel"' \
  "$(FABRICA_BASE_DRIFT_BIN="$tmp/drift-quebrado.sh" build --pr 77 >/dev/null; campo .base.drift)"
build --pr 77 >/dev/null
check CA11 "spec: caminho e blob do head pelo git" "$(esp "{\"tipo\":\"completa\",\"caminho\":\"specs/SPEC-900.md\",\"blob\":\"$SPEC_BLOB\",\"comentario_id\":null,\"hash_conteudo\":null}")" "$(campo .spec)"
check CA11 "cas_esperados da tabela da spec (a linha fora da seção não conta)" '["CA1","CA2","CA3"]' "$(campo .cas_esperados)"
check CA11 "arvore: head e status do git, limpos" "{\"head_antes\":\"$H2\",\"head_depois\":\"$H2\",\"status_antes\":\"\",\"status_depois\":\"\",\"temporarios_permitidos\":[]}" "$(campo .arvore)"
echo sujo >"$p/novo.txt"
check CA11 "arvore: status --porcelain com os não rastreados" '"?? novo.txt"' "$(build --pr 77 >/dev/null; campo .arvore.status_depois)"
rm -f "$p/novo.txt"
build --pr 77 >/dev/null; jm "$tmp/in.json" '.' "$tmp/antes.json"
echo sujo >"$p/novo.txt"
rm -f "$tmp/in.json"
check CA11 "arvore: antes vem da entrada anterior; os temporários são ordenados" '["","?? novo.txt",["build/","screenshots/"]]' \
  "$(ri build --issue 900 --wt "$p" --repo exemplo/projeto --saida "$tmp/in.json" --ambiente "$ambiente" --pr 77 --arvore-antes "$tmp/antes.json" --temporario screenshots/ --temporario build/ >/dev/null 2>&1; campo '[.arvore.status_antes,.arvore.status_depois,.arvore.temporarios_permitidos]')"
rm -f "$p/novo.txt"
build --pr 77 >/dev/null
check CA11 "dod_blob null sem arquivo de DoD" "null" "$(campo .dod_blob)"
check CA11 "dod_blob: blob do arquivo informado no head" "\"$SPEC_BLOB\"" "$(build --pr 77 --dod-caminho specs/SPEC-900.md >/dev/null; campo .dod_blob)"
build --pr 77 >/dev/null
check CA11 "ci: workflow com pull_request na árvore do head e os runs do gh" "$(esp "{\"situacao\":\"obrigatorio\",\"runs\":[{\"run_url\":\"https://github.com/exemplo/projeto/actions/runs/1\",\"head_sha\":\"$H2\",\"status\":\"completed\",\"conclusao\":\"success\"}]}")" "$(campo .ci)"
check CA11 "labels: só o conjunto fechado" '["spec-aprovada"]' "$(campo .labels)"
check CA11 "pedidos_pendentes 0 num PR sem comentários" "0" "$(campo .pedidos_pendentes)"
check CA11 "execucao null sem o arquivo do review-execution.py" "null" "$(campo .execucao)"
printf '{"kind":"review_execucao","nonce":null,"entrada_execucao":{"fonte":"claude-code:artefato-nativo","id":"a1","status":"succeeded"},"dimensoes":{}}' >"$tmp/exec.json"
check CA11 "execucao vem da saída do review-execution.py extract" '{"fonte":"claude-code:artefato-nativo","id":"a1","status":"succeeded"}' \
  "$(build --pr 77 --execucao "$tmp/exec.json" >/dev/null; campo .execucao)"
check CA11 "ambiente_atual do arquivo informado" "$(jq -cS . "$ambiente")" "$(campo .ambiente_atual)"
check CA11 "ambiente_atual sem arquivo: o isolamento do setup-isolation.sh --check" '"sbx"' \
  "$(rm -f "$tmp/in.json"; ri build --issue 900 --wt "$p" --repo exemplo/projeto --saida "$tmp/in.json" --pr 77 >/dev/null 2>&1; campo .ambiente_atual.isolamento)"
check CA11 "verificacoes_usuario vazia sem arquivo" "[]" "$(build --pr 77 >/dev/null; campo .verificacoes_usuario)"
check CA11 "motivo_rodada primeira sem histórico" '"primeira"' "$(campo .motivo_rodada)"
check CA11 "política: sem arquivo em origin/main fica null" "null" "$(campo .politica_publicacao)"
# política: lida de origin/main; a da branch do PR é ignorada
git -C "$p" checkout -q politica
check CA11 "política na branch do PR é ignorada" "null" "$(build --pr 77 >/dev/null; campo .politica_publicacao)"
git -C "$p" checkout -q "$serie"
( cd "$p" && git checkout -q main && printf '{"publicar": false, "entradas_nao_sensiveis": ["build/x"]}\n' >.fabrica/revisoes.json \
  && git add -A && git commit -qm 'chore: política' && git push -q origin main && git checkout -q "$serie" ) >/dev/null 2>&1
check CA11 "política vem de origin/main, com a visibilidade do gh api" '{"entradas_nao_sensiveis":["build/x"],"publicar":false,"visibilidade":"private"}' \
  "$(build --pr 77 >/dev/null; campo '.politica_publicacao|{entradas_nao_sensiveis,publicar,visibilidade}')"
git -C "$p" fetch -q origin
M1="$(git -C "$p" rev-parse origin/main)"

echo "== CA11: PR pelo gh pr view e fontes indisponíveis"
gh_set 'pr-view' '{}'; printf '%s' '{"number":88,"headRefOid":"x"}' >"$gd/pr-view.json"
gh_set "$R/issues/88/comments" '[]'; gh_set "$R/pulls/88/reviews" '[]'; gh_set "$R/pulls/88/comments" '[]'
check CA11 "pr sem --pr vem do gh pr view" "88" "$(build >/dev/null; campo .pr)"
rm -f "$gd/pr-view.json"
check CA11 "sem PR: pr null e pedidos_pendentes null" "[null,null]" "$(build >/dev/null; campo '[.pr,.pedidos_pendentes]')"
base_gh
build --pr 77 >/dev/null
# cada fonte indisponível dá null, e o resto continua montado
check CA11 "labels: rota indisponível dá null" "null" "$(gh_rm "$R/issues/900"; build --pr 77 >/dev/null; campo .labels)"
base_gh
check CA11 "ci: runs indisponíveis dão null" "null" "$(gh_rm "$R/actions/runs?head_sha=$H2&per_page=100"; build --pr 77 >/dev/null; campo .ci)"
base_gh
check CA11 "ci: sem workflow com pull_request na árvore: sem-ci" '{"runs":[],"situacao":"sem-ci"}' \
  "$(git -C "$p" checkout -q -b semci "$H2" && git -C "$p" rm -q .github/workflows/ci.yml && git -C "$p" commit -qm semci && build --pr 77 >/dev/null; campo .ci; git -C "$p" checkout -q "$serie"; git -C "$p" branch -qD semci)"
check CA11 "pedidos_pendentes: leitura do PR indisponível dá null" "null" "$(gh_rm "$R/pulls/77/reviews"; build --pr 77 >/dev/null; campo .pedidos_pendentes)"
base_gh
check CA11 "aprovacao e spec_aprovada: timeline indisponível dá null" "[null,null]" "$(gh_rm "$R/issues/900/timeline"; build --pr 77 >/dev/null; campo '[.aprovacao,.spec_aprovada]')"
base_gh
check CA11 "gh api repos indisponível: projeto não aceita null, sai com 7" 7 "$(gh_rm "$R"; build --pr 77)"
base_gh
check CA11 "gh ausente: sai com 7 e nada é montado" "7 nao" "$(FABRICA_GH_BIN=/inexistente/gh build --pr 77) $([[ -f $tmp/in.json ]] && echo sim || echo nao)"
check CA11 "sem a worktree: uso" 2 "$(rc ri build --issue 900 --wt "$tmp/nao-existe" --saida "$tmp/x.json")"
check CA11 "sem argumentos: uso" 2 "$(rc ri build)"
check CA11 "issue inválida: uso" 2 "$(rc ri build --issue 0 --wt "$p" --saida "$tmp/x.json")"
mkdir "$tmp/nao-git"
check CA11 "worktree que não é repositório git: erro de git (6)" 6 "$(rc ri build --issue 900 --wt "$tmp/nao-git" --repo exemplo/projeto --saida "$tmp/x.json" --ambiente "$ambiente")"
check CA11 "sem a saída anterior sobrescrita: a saída existente é recusada" 2 "$(build --pr 77 >/dev/null; rc ri build --issue 900 --wt "$p" --repo exemplo/projeto --saida "$tmp/in.json" --ambiente "$ambiente")"
check CA11 "o gh falso é o único gh chamado (nenhum gh real)" "sim" "$([[ -s "$gd/chamadas.log" ]] && echo sim)"
# determinismo
build --pr 77 >/dev/null; cp "$tmp/in.json" "$tmp/d1.json"; cp "$tmp/bout" "$tmp/d1.out"
build --pr 77 >/dev/null
check CA11 "o mesmo estado dá a mesma entrada, byte a byte" "" "$(cmp "$tmp/d1.json" "$tmp/in.json" 2>&1)"
check CA11 "e o mesmo resumo" "" "$(sed 's|"saida": "[^"]*"||' "$tmp/d1.out" | cmp - <(sed 's|"saida": "[^"]*"||' "$tmp/bout") 2>&1)"

echo "== CA6: aprovação normativa pela timeline (D16)"
check CA6 "aprovação completa: nenhum código de spec" "" "$(aprova --pr 77)"
check CA6 "aprovacao: evento, permissão, pedido (commit e blob), blob existente, sem revogação" \
  "$(esp "{\"evento\":{\"id\":1001,\"ator\":\"aprovador\",\"criado_em\":\"2026-11-20T12:00:00Z\"},\"aprovador_permissao\":\"admin\",\"pedido\":{\"comentario_id\":5001,\"criado_em\":\"2026-11-20T11:00:00Z\",\"atualizado_em\":\"2026-11-20T11:00:00Z\",\"commit\":\"$SPEC_COMMIT\",\"blob\":\"$SPEC_BLOB\"},\"blob_existe\":true,\"revogada\":false,\"substituida\":false}")" \
  "$(campo .aprovacao)"
check CA6 "spec_aprovada é a identidade do pedido, com a fonte da timeline" "[\"$SPEC_BLOB\",true]" \
  "$(campo '[.spec_aprovada.blob, (.spec_aprovada.fonte|test("labeled spec-aprovada por aprovador"))]')"
# spec-indeterminada
gh_set "$R/issues/900/timeline" '[]'
check CA6 "sem evento labeled: spec-indeterminada" "spec-indeterminada" "$(aprova --pr 77)"
check CA6 "sem evento: a aprovação fica com o evento null e spec_aprovada null" "null null" "$(jq -r '[.aprovacao.evento,.spec_aprovada]|map(tostring)|join(" ")' "$tmp/in.json")"
base_gh
gh_set "$R/collaborators/aprovador/permission" '{"permission":"read","role_name":"read"}'
check CA6 "actor sem permissão de escrita: spec-indeterminada" "spec-indeterminada" "$(aprova --pr 77)"
gh_rm "$R/collaborators/aprovador/permission"
check CA6 "permissão do actor não lida: spec-indeterminada (a permissão fica null)" "spec-indeterminada null" "$(aprova --pr 77) $(campo .aprovacao.aprovador_permissao)"
base_gh
gh_set "$R/issues/900/comments" '[]'
check CA6 "nenhum pedido fabrica:spec antes do evento: spec-indeterminada" "spec-indeterminada" "$(aprova --pr 77)"
gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo_spec" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T13:00:00Z","user":{"login":"autor"},"body":$b}]')"
check CA6 "pedido editado depois do evento: spec-indeterminada" "spec-indeterminada" "$(aprova --pr 77)"
gh_set "$R/issues/900/comments" "$(jq -n --arg b "<!-- fabrica:spec -->
**Commit:** $S6
**Blob:** $Z40" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b}]')"
check CA6 "blob citado inexistente no repositório: spec-indeterminada (e a divergência que isso causa)" "spec-diverge,spec-indeterminada" "$(aprova --pr 77)"
check CA6 "blob citado inexistente: blob_existe false" "false" "$(campo .aprovacao.blob_existe)"
gh_set "$R/issues/900/comments" "$(jq -n --arg b "<!-- fabrica:spec -->
**Spec:** [x](https://github.com/exemplo/projeto/blob/feat/900-x/specs/SPEC-900.md)" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b}]')"
check CA6 "pedido que não cita commit nem blob (formato legado, link por branch): spec-indeterminada" "spec-indeterminada" "$(aprova --pr 77)"
gh_set "$R/issues/900/comments" "$(jq -n --arg b "<!-- fabrica:spec -->
**Spec:** [x](https://github.com/exemplo/projeto/blob/$SPEC_COMMIT/specs/SPEC-900.md)" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b}]')"
check CA6 "o permalink por commit cita o commit, e o blob sai do git" "" "$(aprova --pr 77)"
base_gh
gh_rm "$R/issues/900/timeline"
check CA6 "timeline indisponível: spec-indeterminada" "spec-indeterminada" "$(aprova --pr 77)"
gh_rm "$R/issues/900/comments"; gh_set "$R/issues/900/timeline" '[{"event":"labeled","id":1001,"created_at":"2026-11-20T12:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}}]'
check CA6 "comentários da issue indisponíveis: pedido e substituição null, spec-indeterminada" "spec-indeterminada [null,null]" "$(aprova --pr 77) $(campo '[.aprovacao.pedido,.aprovacao.substituida]')"
base_gh
# spec-nao-aprovada
gh_set "$R/issues/900/timeline" '[{"event":"labeled","id":1001,"created_at":"2026-11-20T12:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}},{"event":"unlabeled","id":1002,"created_at":"2026-11-20T13:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}}]'
check CA6 "unlabeled depois do evento: spec-nao-aprovada" "spec-nao-aprovada" "$(aprova --pr 77)"
base_gh
gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo_spec" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b},{"id":5002,"created_at":"2026-11-20T14:00:00Z","updated_at":"2026-11-20T14:00:00Z","user":{"login":"autor"},"body":"<!-- fabrica:spec -->\nnova"}]')"
check CA6 "pedido fabrica:spec novo depois do evento (substituição): spec-nao-aprovada" "spec-nao-aprovada" "$(aprova --pr 77)"
base_gh
gh_set "$R/issues/900" '{"labels":[]}'
check CA6 "label spec-aprovada ausente: spec-nao-aprovada" "spec-nao-aprovada" "$(aprova --pr 77)"
base_gh
gh_set "$R/issues/900/timeline" '[{"event":"labeled","id":1001,"created_at":"2026-11-20T12:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}},{"event":"unlabeled","id":1002,"created_at":"2026-11-20T13:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}},{"event":"labeled","id":1003,"created_at":"2026-11-20T15:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}}]'
check CA6 "reaprovada depois de revogada, sem pedido novo: vale o último evento" "" "$(aprova --pr 77)"
base_gh
# spec-diverge
gh_set "$R/issues/900/timeline" '[{"event":"labeled","id":1001,"created_at":"2026-11-20T12:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}},{"event":"labeled","id":1003,"created_at":"2026-11-20T15:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}}]'
gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo_spec" --arg b2 "<!-- fabrica:spec -->
**Commit:** $EDIT_COMMIT
**Blob:** $EDIT_BLOB" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b},{"id":5003,"created_at":"2026-11-20T14:00:00Z","updated_at":"2026-11-20T14:00:00Z","user":{"login":"autor"},"body":$b2}]')"
check CA6 "aprovação posterior de outro blob não valida o julgamento antigo: spec-diverge" "spec-diverge" "$(build --pr 77 >/dev/null; codigos_spec "$tmp/in.json" "$SPEC_BLOB")"
base_gh
check CA6 "julgado em outro blob que o aprovado e o atual: spec-diverge" "spec-diverge" "$(build --pr 77 >/dev/null; codigos_spec "$tmp/in.json" "$OUTRO_BLOB")"
git -C "$p" checkout -q editada
check CA6 "spec editada depois da aprovação: o blob atual difere do aprovado, spec-diverge" "spec-diverge" "$(aprova --pr 77)"
check CA6 "a spec da branch editada não muda o aprovado nem os CAs esperados (vêm do blob aprovado)" "\"$SPEC_BLOB\" [\"CA1\",\"CA2\",\"CA3\"]" "$(campo .spec_aprovada.blob) $(campo .cas_esperados)"
check CA6 "a linha de aprovação humana na spec da branch não aprova: o evento é a única fonte" "sim" \
  "$(gh_set "$R/issues/900/timeline" '[]'; build --pr 77 >/dev/null; [[ "$(codigos_spec "$tmp/in.json")" == *spec-indeterminada* && "$(campo .spec_aprovada)" == null ]] && echo sim)"
git -C "$p" checkout -q "$serie"
base_gh
check CA6 "cas-incompletos: os CAs esperados saem da tabela do blob aprovado" '["CA1","CA2","CA3"]' "$(build --pr 77 >/dev/null; campo .cas_esperados)"

echo "== CA17: pedidos humanos, ciclos e orçamento (D14, D23, D24)"
# histórico: R1 (H1) e R2 (H2), as duas no ciclo 1
sub() { sed -e "s/1\{40\}/${3:-$H1}/g" -e "s/2\{40\}/${4:-$H2}/g" -e "s/a\{40\}/$B0/g" -e "s/b\{40\}/$M1/g" "$1" >"$2"; }
jm "$fx/adr-0024-r1.json" '.validade=null|.gate=null' "$tmp/j1.json"
jm "$fx/adr-0024-r2.json" '.validade=null|.gate=null' "$tmp/j2.json"
semear() { # semear <custódia> <H da R1> <H da R2> [filtro jq da entrada da R2]
  sub "$tmp/j1.json" "$tmp/g1.json" "$2" "$3"; sub "$tmp/j2.json" "$tmp/g2.json" "$2" "$3"
  sub "$fx/entrada-r1.json" "$tmp/ge1.json" "$2" "$3"; sub "$fx/entrada-r2.json" "$tmp/ge2.json" "$2" "$3"
  jq "${4:-.}" "$tmp/ge2.json" >"$tmp/ge2f.json"
  rr store put --custodia "$1" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
  rr store put --custodia "$1" --entrada "$tmp/ge2f.json" --bruto "$tmp/g2.json" >/dev/null 2>&1
}
c1="$(nova_custodia)"; semear "$c1" "$H1" "$H2"
check CA17 "o histórico semeado tem duas tentativas válidas" "valido valido" "$(rr store list --custodia "$c1" --issue 900 --serie "$serie" | jq -r '[.[].estado]|join(" ")')"
bh() { build --pr 77 --custodia "$1" "${@:2}"; } # bh <custódia> [args]
check CA17 "com histórico, o motivo_rodada é da coordenação: sem ele, uso" 2 "$(bh "$c1")"
check CA17 "rodada seguinte à última válida, head_anterior do anterior válido" "[3,\"$H2\"]" "$(bh "$c1" --motivo-rodada ci-pendente >/dev/null; campo '[.rodada,.head_anterior]')"
resumo() { jq -c "$1" "$tmp/bout"; }
check CA17 "orçamento por fatos: H1 para H2 é uma correção no total e no ciclo 1" '[1,1,0]' "$(resumo '[.orcamento.correcoes_total_issue,.orcamento.correcoes_ciclo,.orcamento.tentativas_invalidas_seguidas]')"
check CA17 "sem solicitação válida, o ciclo é o do histórico (1, inicial)" '{"abertura":null,"fonte":"inicial","id":1}' "$(campo .ciclo)"

# a rodada que só traz o CI pendente sobre o mesmo head (pendência 3 do PR #261) não conta
c2="$(nova_custodia)"; semear "$c2" "$H2" "$H2"
check CA17 "CI pendente sobre o mesmo head e a mesma spec: não conta" "0 0" \
  "$(bh "$c2" --motivo-rodada ci-pendente >/dev/null; resumo '"\(.orcamento.correcoes_total_issue) \(.orcamento.correcoes_ciclo)"' | tr -d '"')"
# nem a criada só por merge limpo da base
c3="$(nova_custodia)"; semear "$c3" "$H2" "$HM"
check CA17 "rodada criada só por merge limpo da base: não conta" "0 0" \
  "$(bh "$c3" --motivo-rodada base >/dev/null; resumo '"\(.orcamento.correcoes_total_issue) \(.orcamento.correcoes_ciclo)"' | tr -d '"')"

# duas invalidezes seguidas na rodada escalam (contagem à parte do orçamento de correções)
c4="$(nova_custodia)"; semear "$c4" "$H1" "$H2" >/dev/null
c4b="$(nova_custodia)"
rr store put --custodia "$c4b" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
jm "$tmp/g2.json" '.veredito="aprovar"' "$tmp/inv.json"
printf '{"kind": "review_result", ' >"$tmp/malf.json"
jm "$tmp/ge2.json" '.motivo_rodada="repeticao-invalido"' "$tmp/ge2b.json"
rr store put --custodia "$c4b" --entrada "$tmp/ge2.json" --bruto "$tmp/inv.json" >/dev/null 2>&1
check CA17 "uma invalidez na rodada: ainda não escala" "[1,false]" "$(bh "$c4b" --motivo-rodada repeticao-invalido >/dev/null; resumo '[.orcamento.tentativas_invalidas_seguidas,.orcamento.escalonar_por_invalidez]')"
rr store put --custodia "$c4b" --entrada "$tmp/ge2b.json" --bruto "$tmp/malf.json" >/dev/null 2>&1
check CA17 "a nova tentativa na mesma rodada reaproveita a rodada" "2" "$(bh "$c4b" --motivo-rodada repeticao-invalido >/dev/null; campo .rodada)"
check CA17 "duas invalidezes seguidas na rodada escalam" "[2,true]" "$(resumo '[.orcamento.tentativas_invalidas_seguidas,.orcamento.escalonar_por_invalidez]')"
check CA17 "o orçamento de correções não depende dos campos gravados (estado, validade, gate)" "[1,1]" "$(resumo '[.orcamento.correcoes_total_issue,.orcamento.correcoes_ciclo]')"

# solicitações válidas: PR 77, comentário 7001 do usuário "autor" (escrita), resposta fabrica:revisar 7002
body_req="Corrija o nome da função."
sha_req="$(printf '%s' "$body_req" | sha256sum | cut -d' ' -f1)"
ancora() { # ancora <id> <criado_em> <lidos até> <linhas de registro...>
  local id="$1" t="$2" lidos="$3"; shift 3
  local b="<!-- fabrica:revisar -->
**Pedidos lidos até:** $lidos"
  for l in "$@"; do b="$b
$l"; done
  jq -n --argjson id "$id" --arg t "$t" --arg b "$b" '{"id":$id,"created_at":$t,"updated_at":$t,"user":{"login":"autor"},"body":$b}'
}
comentario() { # comentario <id> <criado_em> <atualizado_em> <corpo> [login]
  jq -n --argjson id "$1" --arg t "$2" --arg u "$3" --arg b "$4" --arg l "${5:-autor}" '{"id":$id,"created_at":$t,"updated_at":$u,"user":{"login":$l},"body":$b}'
}
registro() { echo "**Pedido processado:** comentario#$1 sha256 $2 acao ${3:-ajuste} commit ${4:-$H2}"; }
pr_comentarios() { gh_set "$R/issues/77/comments" "$(jq -s . <<<"$*")"; }
req_base() { comentario 7001 2026-11-21T10:00:00Z 2026-11-21T10:00:00Z "$body_req"; }
ciclo_de() { build --pr 77 --custodia "$1" --motivo-rodada correcao >/dev/null; campo '.ciclo|[.id,.fonte,(.abertura.comentario_id),(.abertura.autor),(.abertura.criado_em),(.abertura.sha256_corpo|.[0:8])]'; }
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")")"
esperado_aberto="[2,\"solicitacao-humana\",7001,\"autor\",\"2026-11-21T10:00:00Z\",\"${sha_req:0:8}\"]"
check CA17 "solicitação válida (sem marcador, escrita, posterior à referência, processada como ajuste): abre o ciclo 2" "$esperado_aberto" "$(ciclo_de "$c1")"
check CA17 "a abertura zera só correcoes_ciclo: o total da issue fica" "[1,0]" "$(resumo '[.orcamento.correcoes_total_issue,.orcamento.correcoes_ciclo]')"
check CA17 "o pedido já tratado na resposta não fica pendente" "0" "$(campo .pedidos_pendentes)"
check CA17 "o ciclo que abre passa no esquema e o gate não o acha incoerente" "" \
  "$(python3 -I - "$nucleo" "$tmp/in.json" "$c1" "$serie" <<'PY'
import importlib.util, sys
sys.dont_write_bytecode = True
s = importlib.util.spec_from_file_location("rr", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
ent = m._ler_entrada(sys.argv[2]); envs = m.ler_locais(m.raiz_custodia(sys.argv[3]), 900, sys.argv[4])
print(m._ciclo_incoerente(ent["ciclo"], envs) or "")
PY
)"
# idempotência: o histórico já tem o ciclo 2 aberto por esse comentário
c5="$(nova_custodia)"
semear "$c5" "$H1" "$H2" '.ciclo={"id":2,"abertura":{"comentario_id":7001,"autor":"autor","criado_em":"2026-11-21T10:00:00Z","sha256_corpo":"'"$sha_req"'"},"fonte":"solicitacao-humana"}'
check CA17 "abrir o mesmo ciclo de novo é idempotente (continua o 2, com a mesma abertura)" "$esperado_aberto" "$(ciclo_de "$c5")"
check CA17 "no ciclo aberto, as transições anteriores contam no ciclo da primeira tentativa do head novo" "[1,1]" "$(resumo '[.orcamento.correcoes_total_issue,.orcamento.correcoes_ciclo]')"
# não abrem ciclo
chk_nao() { check CA17 "$1" "[1,\"inicial\",null,null,null,null]" "$(ciclo_de "$c1")"; }
pr_comentarios "$(comentario 7001 2026-11-21T10:00:00Z 2026-11-21T10:00:00Z "<!-- fabrica:licao -->
$body_req")" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")")"
chk_nao "comentário com marcador fabrica: não abre ciclo"
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")")"
gh_set "$R/collaborators/autor/permission" '{"permission":"read","role_name":"read"}'
chk_nao "autor sem permissão de escrita não abre ciclo"
gh_rm "$R/collaborators/autor/permission"
check CA17 "permissão do autor não lida: ciclo null (nada decide)" "null" "$(build --pr 77 --custodia "$c1" --motivo-rodada correcao >/dev/null; campo .ciclo)"
gh_set "$R/collaborators/autor/permission" '{"permission":"write","role_name":"write"}'
pr_comentarios "$(req_base)" "$(ancora 7000 2026-11-21T10:20:00Z 2026-11-21T10:20:00Z)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")")"
chk_nao "pedido anterior à referência da âncora anterior não abre ciclo"
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z)"
chk_nao "sem resposta registrada, o pedido não abre ciclo"
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req" nao-procede -)")"
chk_nao "pedido classificado como nao-procede não abre ciclo"
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req" mudanca-de-escopo -)")"
chk_nao "pedido classificado como mudanca-de-escopo não abre ciclo"
pr_comentarios "$(comentario 7001 2026-11-21T09:00:00Z 2026-11-21T10:00:00Z "$body_req")" "$(ancora 7000 2026-11-21T09:30:00Z 2026-11-21T09:30:00Z)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")")"
chk_nao "comentário editado para virar pedido depois da âncora (criado antes da referência) não abre ciclo"
pr_comentarios "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")")"
chk_nao "comentário apagado antes da abertura não abre ciclo"
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req" ajuste -)")"
chk_nao "ajuste sem o commit registrado não abre ciclo"
# repetido (mesmo SHA-256 de corpo) e já usado: o histórico já abriu o ciclo 2 com o 7001
pr_comentarios "$(req_base)" "$(comentario 7003 2026-11-21T12:00:00Z 2026-11-21T12:00:00Z "$body_req")" \
  "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")")" \
  "$(ancora 7004 2026-11-21T13:00:00Z 2026-11-21T12:30:00Z "$(registro 7003 "$sha_req")" "$(registro 7001 "$sha_req")")"
check CA17 "comentário repetido (mesmo SHA-256 de corpo) e pedido já usado noutro ciclo não abrem ciclo novo" "$esperado_aberto" "$(ciclo_de "$c5")"
# um pedido novo e diferente, depois do ciclo 2, abre o 3 sobre o ciclo do histórico
body2="Renomeie a variável."; sha2="$(printf '%s' "$body2" | sha256sum | cut -d' ' -f1)"
pr_comentarios "$(req_base)" "$(comentario 7005 2026-11-21T12:00:00Z 2026-11-21T12:00:00Z "$body2")" \
  "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")")" \
  "$(ancora 7004 2026-11-21T13:00:00Z 2026-11-21T12:30:00Z "$(registro 7001 "$sha_req")" "$(registro 7005 "$sha2")")"
check CA17 "um pedido válido novo depois do ciclo 2 abre o ciclo 3 (o 7001 não é reaproveitado)" "[3,\"solicitacao-humana\",7005]" "$(ciclo_de "$c5" | jq -c '.[0:3]')"
# um lote com dois pedidos válidos na mesma resposta abre um ciclo só
pr_comentarios "$(req_base)" "$(comentario 7006 2026-11-21T10:10:00Z 2026-11-21T10:10:00Z "$body2")" \
  "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")" "$(registro 7006 "$sha2")")"
check CA17 "um lote com dois pedidos na mesma resposta abre um ciclo só, pelo primeiro" "[2,\"solicitacao-humana\",7001]" "$(ciclo_de "$c1" | jq -c '.[0:3]')"
# primeira rodada: sem histórico, o ciclo é o inicial, mesmo com pedido registrado
c6="$(nova_custodia)"
check CA17 "sem histórico o ciclo é o inicial" '{"abertura":null,"fonte":"inicial","id":1}' "$(build --pr 77 --custodia "$c6" >/dev/null; campo .ciclo)"
# um ciclo que diminui, ou que o histórico não comporta, dá entrada-incoerente no gate
gate_ciclo() { # gate_ciclo <custódia> <filtro jq do ciclo>
  jq "$2" "$tmp/in.json" >"$tmp/in2.json"
  python3 -I - "$nucleo" "$tmp/in2.json" "$1" "$serie" <<'PY'
import importlib.util, sys
sys.dont_write_bytecode = True
s = importlib.util.spec_from_file_location("rr", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
ent = m._ler_entrada(sys.argv[2]); envs = m.ler_locais(m.raiz_custodia(sys.argv[3]), 900, sys.argv[4])
envs = sorted(envs, key=m._chave)
print("entrada-incoerente" if m._ciclo_incoerente(ent["ciclo"], envs) else "coerente")
PY
}
build --pr 77 --custodia "$c5" --motivo-rodada correcao >/dev/null
check CA17 "o ciclo montado sobre o histórico do ciclo 2 é coerente" "coerente" "$(gate_ciclo "$c5" '.')"
check CA17 "um ciclo que diminui (1 sobre um histórico no 2) dá entrada-incoerente no gate" "entrada-incoerente" \
  "$(gate_ciclo "$c5" '.ciclo={"id":1,"abertura":null,"fonte":"inicial"}')"
check CA17 "ciclo aberto sem solicitação válida registrada (declarado pela coordenação) dá entrada-incoerente" "entrada-incoerente" \
  "$(gate_ciclo "$c5" '.ciclo={"id":3,"abertura":null,"fonte":"solicitacao-humana"}')"
check CA17 "ciclo que pula números dá entrada-incoerente" "entrada-incoerente" \
  "$(gate_ciclo "$c5" '.ciclo={"id":4,"abertura":{"comentario_id":9,"autor":"u","criado_em":"2026-11-22T10:00:00Z","sha256_corpo":"'"$sha2"'"},"fonte":"solicitacao-humana"}')"
check CA17 "ciclo cujo corpo repete o de um ciclo anterior dá entrada-incoerente" "entrada-incoerente" \
  "$(gate_ciclo "$c5" '.ciclo={"id":3,"abertura":{"comentario_id":9,"autor":"u","criado_em":"2026-11-22T10:00:00Z","sha256_corpo":"'"$sha_req"'"},"fonte":"solicitacao-humana"}')"

echo "== D36 e D37: produtores das linhas estruturadas e leitores conservadores (262.3)"
base_gh
# --- D36: o registro só vale para o corpo que ele cita ---------------------------------------------------------
pr_comentarios "$(comentario 7001 2026-11-21T10:00:00Z 2026-11-21T10:50:00Z "$body_req (editado)")" \
  "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$sha_req")")"
chk_nao "D36: pedido editado depois do registro (o sha256 registrado não é mais o do corpo) não abre ciclo"
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$(registro 7001 "$(printf 'a%.0s' {1..64})")")"
chk_nao "D36: registro com o sha256 de outro corpo não abre ciclo"
gh_set "$R/issues/comments/7001" "$(req_base)"
linha36="$(ri processado --repo exemplo/projeto --tipo comentario --id 7001 --acao ajuste --commit "$H2" 2>"$tmp/err")"
check D36 "processado: a linha sai no formato do RE_PROCESSADO, com o sha256 do corpo lido agora do GitHub" "$(registro 7001 "$sha_req")" "$linha36"
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$linha36")"
check D36 "a linha produzida abre o ciclo pela D14, como o registro de referência" "$esperado_aberto" "$(ciclo_de "$c1")"
linha36n="$(ri processado --repo exemplo/projeto --tipo comentario --id 7001 --acao nao-procede --commit - 2>/dev/null)"
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z "$linha36n")"
chk_nao "D36: a linha produzida com nao-procede não abre ciclo (o registro não autoriza sozinho)"
check D36 "processado: ajuste sem o commit da correção é uso incorreto (2)" 2 "$(rc ri processado --repo exemplo/projeto --tipo comentario --id 7001 --acao ajuste --commit -)"
check D36 "processado: nao-procede com commit é uso incorreto (2)" 2 "$(rc ri processado --repo exemplo/projeto --tipo comentario --id 7001 --acao nao-procede --commit "$H2")"
check D36 "processado: pedido que não existe no GitHub é fonte indisponível (7), sem linha" "7 0" \
  "$(rc ri processado --repo exemplo/projeto --tipo comentario --id 7999 --acao mudanca-de-escopo --commit -) $(wc -c <"$tmp/out" | tr -d ' ')"
check D36 "processado: review sem --pr é uso incorreto (2)" 2 "$(rc ri processado --repo exemplo/projeto --tipo review --id 8001 --acao ajuste --commit "$H2")"
gh_set "$R/pulls/77/reviews/8001" '{"id":8001,"body":"corpo da review"}'
gh_set "$R/pulls/comments/8101" '{"id":8101,"body":"corpo da linha"}'
check D36 "processado: review e comentário em linha pelas rotas próprias" \
  "review#8001 $(printf '%s' 'corpo da review' | sha256sum | cut -d' ' -f1) linha#8101 $(printf '%s' 'corpo da linha' | sha256sum | cut -d' ' -f1)" \
  "$(ri processado --repo exemplo/projeto --pr 77 --tipo review --id 8001 --acao ajuste --commit "$H2" | awk '{print $3, $5}') $(ri processado --repo exemplo/projeto --tipo linha --id 8101 --acao ajuste --commit "$H2" | awk '{print $3, $5}')"
gh_set "$R/issues/comments/7002" '{"id":7003,"body":"x"}'
check D36 "processado: resposta do GitHub com outro id é recusada (7)" 7 "$(rc ri processado --repo exemplo/projeto --tipo comentario --id 7002 --acao nao-procede --commit -)"

# --- D37: identidade normativa explícita no fabrica:spec ------------------------------------------------------
o37="$tmp/o37.git"; git init -q --bare -b main "$o37"; w37="$tmp/w37"
git clone -q "$p" "$w37" 2>/dev/null; git -C "$w37" checkout -q "$serie"; git -C "$w37" remote set-url origin "$o37"
git -C "$w37" push -q -u origin "$serie" 2>/dev/null
ids() { ri identidade-spec --wt "$w37" --repo exemplo/projeto --caminho specs/SPEC-900.md; }
check D37 "identidade-spec: commit, blob e permalink completos do commit publicado" \
  "**Commit:** \`$H2\`|**Blob:** \`$SPEC_BLOB\`|**Permalink:** https://github.com/exemplo/projeto/blob/$H2/specs/SPEC-900.md" "$(ids 2>"$tmp/err" | paste -sd'|')"
echo extra >>"$w37/specs/SPEC-900.md"
check D37 "identidade-spec: spec com mudança sem commit é recusada (6), sem linhas" "6 0" "$(rc ids) $(wc -c <"$tmp/out" | tr -d ' ')"
git -C "$w37" commit -qam 'docs: ajusta'
check D37 "identidade-spec: commit não enviado (push) é recusado (6)" 6 "$(rc ids)"
check D37 "identidade-spec: caminho fora de specs/ é uso incorreto (2)" 2 "$(rc ri identidade-spec --wt "$w37" --repo exemplo/projeto --caminho README.md)"
git -C "$w37" reset -q --hard "origin/$serie"
corpo37="<!-- fabrica:spec -->
## Spec pronta para aprovação

$(ids)"
gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo37" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b}]')"
build --pr 77 >/dev/null
check D37 "o build lê as linhas produzidas: pedido com o commit e o blob citados, e spec_aprovada pelo blob" \
  "[\"$H2\",\"$SPEC_BLOB\",true,\"$SPEC_BLOB\"]" "$(campo '[.aprovacao.pedido.commit,.aprovacao.pedido.blob,.aprovacao.blob_existe,.spec_aprovada.blob]')"
corpo37x="<!-- fabrica:spec -->
**Commit:** \`$SPEC_COMMIT\`
**Permalink:** https://github.com/exemplo/projeto/blob/$EDIT_COMMIT/specs/SPEC-900.md"
gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo37x" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b}]')"
build --pr 77 >/dev/null
check D37 "commit explícito e permalink de outro commit: incompatíveis, nada é escolhido (pedido sem commit nem blob, spec_aprovada null)" \
  "[null,null,null]" "$(campo '[.aprovacao.pedido.commit,.aprovacao.pedido.blob,.spec_aprovada]')"
check D37 "o gate trata a identidade incompatível como spec-indeterminada" "sim" "$(codigos_spec "$tmp/in.json" | grep -q spec-indeterminada && echo sim)"
corpo37b="<!-- fabrica:spec -->
**Spec:** [specs/SPEC-900.md](https://github.com/exemplo/projeto/blob/$serie/specs/SPEC-900.md)"
gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo37b" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b}]')"
build --pr 77 >/dev/null
check D37 "comentário histórico só com o link da branch: nenhuma identidade deduzida (spec_aprovada null)" "[null,null]" "$(campo '[.aprovacao.pedido.blob,.spec_aprovada]')"
base_gh

echo "== CA17: pedidos pendentes (coleta do passo 2 do revisar)"
pr_comentarios "$(req_base)" "$(ancora 7002 2026-11-21T11:00:00Z 2026-11-21T10:30:00Z)" \
  "$(comentario 7010 2026-11-21T11:30:00Z 2026-11-21T11:30:00Z "outro pedido")" \
  "$(comentario 7011 2026-11-21T11:40:00Z 2026-11-21T11:40:00Z "<!-- fabrica:implementar -->
resposta do agente")"
gh_set "$R/pulls/77/reviews" '[{"id":9001,"state":"APPROVED","submitted_at":"2026-11-21T11:45:00Z","user":{"login":"autor"},"body":""},{"id":9002,"state":"COMMENTED","submitted_at":"2026-11-21T11:50:00Z","user":{"login":"autor"},"body":"review com corpo"},{"id":9003,"state":"PENDING","submitted_at":null,"user":{"login":"autor"},"body":"rascunho"}]'
gh_set "$R/pulls/77/comments" '[{"id":9101,"created_at":"2026-11-21T11:55:00Z","user":{"login":"autor"},"body":"comentário em linha"},{"id":9102,"created_at":"2026-11-21T10:05:00Z","user":{"login":"autor"},"body":"em linha, antes da referência"}]'
check CA17 "pedidos pendentes: comentário, review com corpo e comentário em linha depois da referência; sem marcador, sem review vazia ou rascunho" "3" \
  "$(build --pr 77 >/dev/null; campo .pedidos_pendentes)"
pr_comentarios "$(req_base)"
gh_set "$R/pulls/77/reviews" '[]'; gh_set "$R/pulls/77/comments" '[]'
check CA17 "sem âncora, todo comentário do usuário conta" "1" "$(build --pr 77 >/dev/null; campo .pedidos_pendentes)"
base_gh

echo "== Ponteiros publicados (D12, D21)"
ptr1="issue-900/serie-feat-900-issue-state-json/r001/t001-$H1.json"
h64="$(printf 'a%.0s' {1..64})"; h64b="$(printf 'b%.0s' {1..64})"
gh_set "$R/issues/900/comments" "$(jq -n --arg c "$ptr1" --arg h "$h64" '[{"id":1,"created_at":"2026-11-20T10:00:00Z","updated_at":"2026-11-20T10:00:00Z","user":{"login":"autor"},"body":("<!-- fabrica:revisar -->\nresumo\n**Review Result:** " + $c + " (sha256 " + $h + ", local)\n")},{"id":2,"created_at":"2026-11-20T10:01:00Z","updated_at":"2026-11-20T10:01:00Z","user":{"login":"autor"},"body":("texto sem marcador\n**Review Result:** fora (sha256 " + $h + ")")}]')"
gh_set "$R/issues/77/comments" "$(jq -n --arg c "r002/t001-$H2.json" --arg h "$h64b" '[{"id":3,"created_at":"2026-11-21T10:00:00Z","updated_at":"2026-11-21T10:00:00Z","user":{"login":"autor"},"body":("<!-- fabrica:revisar -->\n**Pedidos lidos até:** 2026-11-21T10:00:00Z\n**Review Result:** " + $c + " (sha256 " + $h + ", publicado)")}]')"
check CA17 "ponteiros lidos dos comentários fabrica:revisar da issue e do PR (sem marcador não conta)" "[\"$ptr1\",\"r002/t001-$H2.json\"]" \
  "$(build --pr 77 >/dev/null; campo '[.ponteiros_publicados[].caminho]|sort' | jq -c '.' )"
check CA17 "ponteiro com o caminho e o SHA-256" "$h64" "$(campo '.ponteiros_publicados[]|select(.caminho|startswith("issue-900"))|.sha256' | tr -d '"')"
gh_rm "$R/issues/77/comments"
check CA17 "leitura parcial (o PR falhou): ponteiros null, nunca a lista parcial" "null" "$(build --pr 77 >/dev/null; campo .ponteiros_publicados)"
gh_set "$R/issues/77/comments" '[]'; gh_rm "$R/issues/900/comments"
check CA17 "leitura parcial (a issue falhou): ponteiros null" "null" "$(build --pr 77 >/dev/null; campo .ponteiros_publicados)"
base_gh
check CA17 "sem ponteiro nos comentários: lista vazia" "[]" "$(build --pr 77 >/dev/null; campo .ponteiros_publicados)"

echo "== Reserva, tentativa e nonce"
cr="$(nova_custodia)"
sub "$fx/entrada-r1.json" "$tmp/ge1.json" "$H1" "$H2"
jq --arg s "$serie" '.' "$tmp/ge1.json" >"$tmp/res-in.json"
rr store reserve --custodia "$cr" --entrada "$tmp/res-in.json" >"$tmp/res.out" 2>/dev/null
nonce="$(jq -r .nonce "$tmp/res.out")"
check CA11 "com a reserva, rodada, tentativa e nonce vêm da custódia" "[1,1,\"$nonce\"]" "$(build --pr 77 --custodia "$cr" --reserva "$nonce" >/dev/null; campo '[.rodada,.tentativa,.nonce]')"
check CA11 "reserva inexistente: fonte indisponível (7)" 7 "$(build --pr 77 --custodia "$cr" --reserva "$(printf '0%.0s' {1..32})")"
printf '{"kind":"review_execucao","nonce":"%s","entrada_execucao":{"fonte":"claude-code:artefato-nativo","id":"a1","status":"succeeded"}}' "$(printf 'f%.0s' {1..32})" >"$tmp/exec-outro.json"
check CA11 "execução de outro nonce não é usada: execucao null" "null" "$(build --pr 77 --custodia "$cr" --reserva "$nonce" --execucao "$tmp/exec-outro.json" >/dev/null; campo .execucao)"

echo "== SPEC-262.2-D: decide por modo e falha (D11, D25, D30, CA16)"
ent_d="$tmp/dec-ent.json"
# D40: o caminho feliz traz a referência da evidência de execução, completa e coerente com a entrada
N_D="$(printf 'd%.0s' {1..32})"; EV_SESSAO="5e55a110-0000-4000-8000-000000000001"
jq -n --arg h "$H2" --arg n "$N_D" --arg s "$EV_SESSAO" --arg a "$(printf '7%.0s' {1..64})" --arg b "$(printf '8%.0s' {1..64})" --arg e "$(printf '9%.0s' {1..64})" \
  '{head:$h,rodada:2,tentativa:1,nonce:$n,entrada_sha256:$e,preparo:{harness:"claude-code"},
    observacao_execucao:{sintetica:false},execucao:{fonte:"claude-code:artefato-nativo",id:"a1",status:"succeeded",
    evidencia:{sha256:$e,artefato_sha256:$a,bruto_sha256:$b,nonce:$n,sessao:$s,rodada:2,tentativa:1,entrada_sha256:$e}}}' >"$ent_d"
esha() { python3 -I -c 'import json,sys,hashlib;o=json.load(open(sys.argv[1]));print(hashlib.sha256((json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()).hexdigest())' "$1"; }
mkgate() { # mkgate <arquivo> <filtro jq sobre o gate pronto> [entrada vinculada, padrão a do caminho feliz]
  jq -n --arg h "$H2" --arg e "$(esha "${3:-$ent_d}")" '{pronto_revisao:true,avaliado_em_head:$h,rodada:2,tentativa:1,bloqueios:[],escalonar:false,correcoes_total_issue:1,correcoes_ciclo:1,ciclo:{id:1,fonte:"inicial"},catalogo_versao:1,entrada_sha256:$e}' | jq "$2" >"$1"; }
g_ok="$tmp/dec-gate-ok.json"; mkgate "$g_ok" '.'
dj() { jq -cS "$@" "$tmp/dec.json"; }
dd() { # dd chave=valor...: o caminho feliz de concordancia com as mudanças pedidas; imprime o código de saída
  local modo=concordancia put=0 gate="$g_ok" gsaida=0 regra=pronto ent="$ent_d" cont=comprovada snap=ok estp=valido reg=nao inval=1 pol=ok san=ok apos=convergente kv
  for kv in "$@"; do printf -v "${kv%%=*}" '%s' "${kv#*=}"; done
  local args=(--gate "$gate" --regra-atual "$regra" --continuidade "$cont" --put-saida "$put" --put-registrado "$reg" --snapshot-estado "$snap"
              --put-estado "$estp" --invalidas-seguidas "$inval" --politica "$pol" --sanitizacao "$san" --apos-label "$apos" --modo "$modo")
  [[ $gsaida != none ]] && args+=(--gate-saida "$gsaida")
  [[ $ent != none ]] && args+=(--entrada "$ent")
  ri decide "${args[@]}" >"$tmp/dec.json" 2>"$tmp/err"; echo $?
}
resumo() { dj '[.acao,.efeitos_legado,.autoriza,.rodada_nova]' | tr -d ' '; }
ESC='["escalonar",["aplicar-label:escalonado","comentar"],false,false]'

# --- concordância: a única autorização --------------------------------------------------------
dd >/dev/null
check CA16 "concordancia: gate sem bloqueio, regra atual pronto, snapshot ok e continuidade comprovada autorizam" \
  '["permitir-pronto-revisao",["aplicar-label:pronto-revisao"],true,false]' "$(resumo)"
dd regra=nao >/dev/null
check CA16 "concordancia: a regra atual não concorda: sem pronto-revisao" '["sem-pronto-revisao",["comentar"],false,false]' "$(resumo)"
mkgate "$tmp/dec-g1.json" '.pronto_revisao=false|.bloqueios=["ci-vermelho","pedido-pendente"]'
dd gate="$tmp/dec-g1.json" >/dev/null
check CA16 "concordancia: gate com bloqueios: escalonado com os códigos, sem pronto-revisao" \
  "$ESC gate-bloqueado:ci-vermelho,pedido-pendente" "$(resumo) $(dj -r .motivo)"
mkgate "$tmp/dec-g2.json" '.pronto_revisao=false|.bloqueios=["ci-pendente"]'
dd gate="$tmp/dec-g2.json" >/dev/null
check CA16 "concordancia: só ci-pendente segue o fluxo legado de espera (sem label)" '["aguardar-fluxo-legado",[],false,false]' "$(resumo)"
mkgate "$tmp/dec-g2b.json" '.pronto_revisao=false|.bloqueios=["ci-pendente","ci-vermelho"]'
dd gate="$tmp/dec-g2b.json" >/dev/null
check CA16 "concordancia: ci-pendente junto com outro bloqueio escala" "escalonar" "$(dj -r .acao)"
mkgate "$tmp/dec-g3.json" '.pronto_revisao=false|.bloqueios=["limite-correcoes","resultado-invalido"]|.escalonar=true'
dd gate="$tmp/dec-g3.json" >/dev/null
check CA16 "concordancia: limite-correcoes com escalonar: escalonado e lição achado-pendente, sem terceira correção" \
  "escalonar achado-pendente true false" "$(dj -r .acao) $(dj -r .licao) $(dj -r .escalonar) $(dj -r .rodada_nova)"
mkgate "$tmp/dec-g4.json" '.pronto_revisao=false|.bloqueios=["entrada-incompleta:labels"]'
dd gate="$tmp/dec-g4.json" >/dev/null
check CA16 "concordancia: build com campo null: o gate bloqueia pelo código e a decisão escala" "escalonar" "$(dj -r .acao)"
mkgate "$tmp/dec-g5.json" '.pronto_revisao=false|.bloqueios=["execucao-nao-confirmada"]'
dd gate="$tmp/dec-g5.json" >/dev/null
check CA16 "concordancia: execucao-nao-confirmada bloqueia: sem pronto-revisao" "escalonar false" "$(dj -r .acao) $(dj .autoriza)"
dd apos=divergente >/dev/null
check CA16 "concordancia: divergência depois da label (D18): compensação remove pronto-revisao" '["compensar-remover-pronto-revisao",["remover-label:pronto-revisao","comentar"],false,false]' "$(resumo)"

# --- concordância: o julgador sem JSON válido, a repetição e a 2ª invalidez ---------------------------
for est in julgamento-invalido malformado versao-desconhecida parcial; do
  dd estp="$est" inval=1 >/dev/null
  check CA16 "concordancia: $est na 1ª vez repete na mesma rodada, sem rodada nova" '["repetir-na-mesma-rodada",["repetir-julgador-mesma-rodada"],false,false]' "$(resumo)"
  dd estp="$est" inval=2 >/dev/null
  check CA16 "concordancia: $est pela 2ª vez seguida escala" "$ESC" "$(resumo)"
done

# --- concordância: cada saída do store put ------------------------------------------------------------
dd put=5 reg=sim >/dev/null
check CA16 "concordancia: store put 5 com registro mínimo: escalonado, sem repetir, conta nas transições" \
  '["escalonar",["aplicar-label:escalonado","comentar","contar-nas-transicoes"],false,false]' "$(resumo)"
for codigo in 5 3 6 7 8 10 11; do
  dd put="$codigo" reg=nao >/dev/null
  check CA16 "concordancia: store put $codigo${codigo/5/ (5 sem registro)}: reserva aberta, escalonado, nenhuma rodada nova" \
    "escalonar reserva-aberta-$codigo false false" "$(dj -r .acao) $(dj -r .motivo) $(dj .autoriza) $(dj .rodada_nova)"
done
for codigo in 12 13 14 1 2 4 9 99; do
  dd put="$codigo" >/dev/null
  check CA16 "concordancia: store put $codigo não autoriza: escalonado" "escalonar false false" "$(dj -r .acao) $(dj .autoriza) $(dj .rodada_nova)"
done

# --- concordância: o snapshot, D30 e a continuidade -------------------------------------------------------
for est in inacessivel corrompido reescrito ambiguo lacuna pendente desatualizado sem-ancora; do
  dd snap="$est" >/dev/null
  check CA16 "concordancia: snapshot $est: sem julgar, escalonado, sem pronto-revisao" "escalonar snapshot-$est false" "$(dj -r .acao) $(dj -r .motivo) $(dj .autoriza)"
done
dd cont=incerta >/dev/null; r1="$(dj -r .acao) $(dj -r .motivo)"
ri decide --gate "$g_ok" --gate-saida 0 --entrada "$ent_d" --regra-atual pronto --put-saida 0 --modo concordancia >"$tmp/dec.json" 2>/dev/null
check CA16 "D30: continuidade incerta nunca opera em concordancia (e é o padrão sem a prova)" "escalonar continuidade-incerta escalonar" "$r1 $(dj -r .acao)"
for est in ok ausente-comprovado; do
  dd snap="$est" >/dev/null
  check CA16 "concordancia: snapshot $est com continuidade comprovada segue para o gate" "permitir-pronto-revisao" "$(dj -r .acao)"
done

# --- D39: a âncora inicial sem prova histórica não autoriza -----------------------------------------------------
dd snap=ok-sem-ancora-previa >/dev/null; r1="$(dj -r .acao) $(dj -r .motivo) $(dj .autoriza) $(dj -c .efeitos_legado)"
dd snap=ok-sem-ancora-previa cont=incerta >/dev/null; r2="$(dj -r .motivo) $(dj .autoriza)"
check D39 "concordancia: ok-sem-ancora-previa escala mesmo com --continuidade comprovada (e com incerta)" \
  'escalonar continuidade-inicial-sem-prova false ["aplicar-label:escalonado","comentar"] continuidade-inicial-sem-prova false' "$r1 $r2"
dd snap=ok-sem-ancora-previa modo=sombra >/dev/null
check D39 "sombra: ok-sem-ancora-previa só registra (efeitos [], autoriza false), com a continuidade inicial no registro" \
  'registrar-gate [] false continuidade inicial sem prova histórica (D39)' "$(dj -r .acao) $(dj -c .efeitos_legado) $(dj .autoriza) $(dj -r '.registro[-1]')"
check D39 "a projeção não é liberada pela concordância com ok-sem-ancora-previa" "false" "$(dd snap=ok-sem-ancora-previa >/dev/null; dj .publicar)"

# --- D40: fonte, id e status não bastam; a referência da evidência precisa estar completa e coerente -------------
d40() { # d40 <filtro jq sobre a entrada do caminho feliz> -> ação, motivo e autoriza em concordancia (gate da mesma entrada)
  jq "$1" "$ent_d" >"$tmp/dec-ent40.json"; mkgate "$tmp/dec-g40.json" '.' "$tmp/dec-ent40.json"
  dd ent="$tmp/dec-ent40.json" gate="$tmp/dec-g40.json" >/dev/null; echo "$(dj -r .acao) $(dj -r .motivo) $(dj .autoriza)"; }
NEG40="escalonar execucao-sem-evidencia-vinculada false"
check D40 "sem a referência (só fonte, id e status, como nos envelopes antigos): não autoriza" "$NEG40" "$(d40 'del(.execucao.evidencia)')"
check D40 "referência nula: não autoriza" "$NEG40" "$(d40 '.execucao.evidencia=null')"
check D40 "sem o hash do artefato: não autoriza" "$NEG40" "$(d40 '.execucao.evidencia.artefato_sha256=null')"
check D40 "sem o hash do bruto: não autoriza" "$NEG40" "$(d40 '.execucao.evidencia.bruto_sha256=null')"
check D40 "sem a sessão: não autoriza" "$NEG40" "$(d40 '.execucao.evidencia.sessao=null')"
check D40 "nonce da referência diferente do nonce da entrada: não autoriza" "$NEG40" "$(d40 '.execucao.evidencia.nonce="'"$(printf 'e%.0s' {1..32})"'"')"
check D40 "entrada sem nonce: não autoriza" "$NEG40" "$(d40 'del(.nonce)')"
check D40 "tentativa da referência diferente da entrada: não autoriza" "$NEG40" "$(d40 '.execucao.evidencia.tentativa=2')"
check D40 "rodada da referência diferente da entrada: não autoriza" "$NEG40" "$(d40 '.execucao.evidencia.rodada=1')"
check D40 "hash fora do formato: não autoriza" "$NEG40" "$(d40 '.execucao.evidencia.sha256="x"')"
check D40 "histórico sem vínculo formal permanece observável e não autoriza" "escalonar entrada-sem-vinculo-formal false" \
  "$(d40 'del(.preparo,.entrada_sha256,.observacao_execucao)')"
check D40 "prova sintética formal não autoriza" "escalonar execucao-sintetica-ou-indeterminada false" \
  "$(d40 '.observacao_execucao.sintetica=true')"
check D40 "controle: a referência completa e coerente autoriza" "permitir-pronto-revisao gate-e-regra-atual-concordam true" "$(d40 '.')"
jq 'del(.execucao.evidencia)' "$ent_d" >"$tmp/dec-ent40.json"; mkgate "$tmp/dec-g40.json" '.' "$tmp/dec-ent40.json"
dd ent="$tmp/dec-ent40.json" gate="$tmp/dec-g40.json" modo=sombra >/dev/null
check D40 "sombra sem a referência: só registro, efeitos [] e autoriza false" 'registrar-gate [] false' "$(dj -r .acao) $(dj -c .efeitos_legado) $(dj .autoriza)"

# --- 262.3: gate e decide sobre a mesma entrada, provada pelo SHA-256 canônico -----------------------------------
vinc() { dd "$@" >/dev/null; echo "$(dj -r .acao) $(dj -r .motivo) $(dj .autoriza) $(dj -c .efeitos_legado)"; }
jq '.labels=["spec-aprovada","escalonado"]' "$ent_d" >"$tmp/dec-entB.json"
check VINC "concordancia: gate de outra entrada (a mesma identidade de head, rodada e tentativa) não vale" \
  'escalonar entrada-divergente-do-gate false ["aplicar-label:escalonado","comentar"]' "$(vinc ent="$tmp/dec-entB.json")"
check VINC "sombra: gate de outra entrada vira núcleo indisponível, sem efeito" \
  'registrar-indisponivel entrada-divergente-do-gate false []' "$(vinc ent="$tmp/dec-entB.json" modo=sombra)"
mkgate "$tmp/dec-gv1.json" 'del(.entrada_sha256)'
check VINC "concordancia: gate sem a identidade da entrada (formato anterior) não vale" \
  'escalonar entrada-do-gate-sem-identidade false ["aplicar-label:escalonado","comentar"]' "$(vinc gate="$tmp/dec-gv1.json")"
mkgate "$tmp/dec-gv2.json" '.entrada_sha256="x"'
check VINC "concordancia: identidade da entrada fora do formato não vale" \
  'escalonar entrada-do-gate-sem-identidade false ["aplicar-label:escalonado","comentar"]' "$(vinc gate="$tmp/dec-gv2.json")"
jq -S . "$ent_d" | jq --indent 7 . >"$tmp/dec-entC.json"
check VINC "a identidade é a do conteúdo canônico: a mesma entrada reformatada continua vinculada" \
  'permitir-pronto-revisao gate-e-regra-atual-concordam true ["aplicar-label:pronto-revisao"]' "$(vinc ent="$tmp/dec-entC.json")"
check VINC "controle: a entrada do gate autoriza" \
  'permitir-pronto-revisao gate-e-regra-atual-concordam true ["aplicar-label:pronto-revisao"]' "$(vinc)"

# --- D25: o que nunca autoriza ------------------------------------------------------------------------------
nao_autoriza() { # nao_autoriza <descrição> <chave=valor do dd...>
  local d="$1"; shift
  dd "$@" >/dev/null
  check CA16 "D25: $d não autoriza" "escalonar false false" "$(dj -r .acao) $(dj .autoriza) $(dj '.efeitos_legado|index("aplicar-label:pronto-revisao")!=null')"
}
for s in 1 2 6 99; do nao_autoriza "saída do gate $s (JSON válido e pronto)" gsaida="$s"; done
nao_autoriza "saída do gate desconhecida (não informada)" gsaida=none
nao_autoriza "JSON ausente" gate="$tmp/nao-existe.json"
: >"$tmp/dec-vazio.json"; printf '{"pronto_revisao": tr' >"$tmp/dec-trunc.json"; printf '[]' >"$tmp/dec-lista.json"; printf '{"a":1,"a":2}' >"$tmp/dec-dup.json"
for f in dec-vazio dec-trunc dec-lista dec-dup; do nao_autoriza "JSON inválido ($f)" gate="$tmp/$f.json"; done
mkgate "$tmp/dec-i1.json" '.pronto_revisao=true|.bloqueios=["x"]'; nao_autoriza "JSON incoerente (pronto com bloqueios)" gate="$tmp/dec-i1.json"
for campo in avaliado_em_head rodada tentativa catalogo_versao; do
  mkgate "$tmp/dec-i2.json" "del(.$campo)"; nao_autoriza "identidade insuficiente (sem $campo)" gate="$tmp/dec-i2.json"
  mkgate "$tmp/dec-i3.json" ".$campo=null"; nao_autoriza "identidade insuficiente ($campo null)" gate="$tmp/dec-i3.json"
done
mkgate "$tmp/dec-i4.json" '.avaliado_em_head="'"$H1"'"'; nao_autoriza "identidade incoerente (head de outro commit)" gate="$tmp/dec-i4.json"
mkgate "$tmp/dec-i5.json" '.rodada=3'; nao_autoriza "identidade incoerente (rodada)" gate="$tmp/dec-i5.json"
mkgate "$tmp/dec-i6.json" '.tentativa=2'; nao_autoriza "identidade incoerente (tentativa)" gate="$tmp/dec-i6.json"
mkgate "$tmp/dec-i7.json" '.catalogo_versao=2'; nao_autoriza "identidade incoerente (catalogo_versao)" gate="$tmp/dec-i7.json"
mkgate "$tmp/dec-i8.json" '.rodada="2"'; nao_autoriza "identidade com tipo errado (rodada texto)" gate="$tmp/dec-i8.json"
mkgate "$tmp/dec-i9.json" '.avaliado_em_head="não é sha"'; nao_autoriza "identidade com head que não é SHA" gate="$tmp/dec-i9.json"
nao_autoriza "sem o review_input para conferir a identidade" ent=none
nao_autoriza "review_input ilegível" ent="$tmp/nao-existe.json"

# --- política e sanitização: nenhuma falha publica algo, em nenhum modo -------------------------------------
for modo in desligado sombra concordancia; do
  dd modo="$modo" pol=indeterminada >/dev/null; r1="$(dj .publicar)"
  dd modo="$modo" san=falha >/dev/null
  check CA16 "$modo: política indeterminada e sanitização com falha não publicam" "false false" "$r1 $(dj .publicar)"
done
dd pol=indeterminada >/dev/null
check CA16 "concordancia: política indeterminada: sem a projeção publicada, sem pronto-revisao" '["sem-pronto-revisao",["comentar"],false,false]' "$(resumo)"
dd san=falha >/dev/null
check CA16 "concordancia: sanitização com falha: sem pronto-revisao" '["sem-pronto-revisao",["comentar"],false,false]' "$(resumo)"
dd >/dev/null; r1="$(dj .publicar)"; dd modo=sombra >/dev/null
check CA16 "o caminho feliz publica (política e sanitização em ordem, put 0, snapshot verificado)" "true true" "$r1 $(dj .publicar)"
dd modo=sombra put=6 >/dev/null; r1="$(dj .publicar)"; dd modo=sombra snap=corrompido >/dev/null
check CA16 "uma falha do put ou do snapshot também não publica" "false false" "$r1 $(dj .publicar)"

# --- sombra: nenhuma autoridade, efeitos_legado sempre [] ---------------------------------------------------
dd modo=sombra >/dev/null
check CA16 "sombra: o caminho feliz só registra o gate (sem efeitos no legado)" '["registrar-gate",[],false,false]' "$(resumo)"
dd modo=sombra gate="$tmp/dec-g1.json" >/dev/null
check CA16 "sombra: o gate com bloqueios registra os códigos e a divergência com a regra atual" "**Gate (sombra):** ci-vermelho, pedido-pendente true" "$(dj -r '.registro[0]') $(dj .divergencia)"
dd modo=sombra >/dev/null
check CA16 "sombra: gate pronto e regra atual concordam: sem divergência" "false" "$(dj .divergencia)"
for est in inacessivel corrompido reescrito ambiguo lacuna pendente desatualizado sem-ancora; do
  dd modo=sombra snap="$est" >/dev/null
  check CA16 "sombra: snapshot $est: o núcleo para a observação e registra o estado" "registrar-indisponivel [] **Núcleo (sombra):** indisponível — $est" \
    "$(dj -r .acao) $(dj -c .efeitos_legado) $(dj -r '.registro[0]')"
done
dd modo=sombra estp=malformado >/dev/null
check CA16 "sombra: o julgador sem JSON válido registra a tentativa inválida e não repete o julgador" "registrar-tentativa-invalida []" "$(dj -r .acao) $(dj -c .efeitos_legado)"
dd modo=sombra gsaida=6 >/dev/null; r1="$(dj -r .acao)"; dd modo=sombra gate="$tmp/nao-existe.json" >/dev/null
check CA16 "sombra: o gate com saída diferente de 0 ou sem JSON é só registrado como indisponível" "registrar-indisponivel registrar-indisponivel" "$r1 $(dj -r .acao)"
dd modo=desligado >/dev/null
check CA16 "desligado: o núcleo não é chamado" "nao-chamar-o-nucleo []" "$(dj -r .acao) $(dj -c .efeitos_legado)"

# --- invariantes em todas as combinações (em processo, sobre a mesma função que a linha de comando usa) -----------
python3 -I - "$script" "$tmp" "$H2" <<'PY' >"$tmp/dec-comb.out" 2>&1
import importlib.util, itertools, json, os, sys
caminho, tmp, h2 = sys.argv[1:4]
spec = importlib.util.spec_from_file_location("ri", caminho); ri = importlib.util.module_from_spec(spec); spec.loader.exec_module(ri)
def gate(**mut):
    g = {"pronto_revisao": True, "avaliado_em_head": h2, "rodada": 2, "tentativa": 1, "bloqueios": [], "escalonar": False,
         "correcoes_total_issue": 1, "correcoes_ciclo": 1, "ciclo": {"id": 1, "fonte": "inicial"}, "catalogo_versao": 1}
    g.update(mut)
    return g
gates = {"ok": gate(), "bloqueado": gate(pronto_revisao=False, bloqueios=["ci-vermelho"]), "espera": gate(pronto_revisao=False, bloqueios=["ci-pendente"]),
         "limite": gate(pronto_revisao=False, bloqueios=["limite-correcoes"], escalonar=True), "incoerente": gate(bloqueios=["x"]), "ausente": None}
arq = {}
canon = lambda o: (json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
nonce = "d" * 32
ev = {"sha256": "9" * 64, "artefato_sha256": "7" * 64, "bruto_sha256": "8" * 64, "nonce": nonce,
      "sessao": "5e55a110-0000-4000-8000-000000000001", "rodada": 2, "tentativa": 1, "entrada_sha256": "9" * 64}
base = {"head": h2, "rodada": 2, "tentativa": 1, "nonce": nonce,
        "entrada_sha256": "9" * 64, "preparo": {"harness": "claude-code"}, "observacao_execucao": {"sintetica": False},
        "execucao": {"fonte": "claude-code:artefato-nativo", "id": "a1", "status": "succeeded"}}
entradas = {"completa": dict(base, execucao=dict(base["execucao"], evidencia=ev)), "sem-evidencia": base,
            "incoerente": dict(base, execucao=dict(base["execucao"], evidencia=dict(ev, tentativa=2)))}
import hashlib
for nome, g in gates.items():
    for evid, e in entradas.items():
        arq[(nome, evid)] = os.path.join(tmp, f"comb-{nome}-{evid}.json")
        if g is not None:
            json.dump(dict(g, entrada_sha256=hashlib.sha256(canon(e)).hexdigest()), open(arq[(nome, evid)], "w"))
n = viola_efeito = viola_rodada = viola_pronto = viola_sem_pub = autorizou = 0
for modo, g, put, reg, snap, estp, regra, cont, gs, (pol, san), apos, evid in itertools.product(
        ri.MODOS, gates, (0, 3, 5, 6, 12, 14), (True, False),
        ("ok", "ausente-comprovado", "ok-sem-ancora-previa", "sem-ancora", "pendente"),
        ("valido", "julgamento-invalido", "parcial"), ("pronto", "nao"), ("comprovada", "incerta"), (0, 6, None),
        ((True, True), (False, True), (True, False)), ("convergente", "divergente"), entradas):
    n += 1
    r = ri.decidir(modo, put, arq[(g, evid)], gs, regra, entradas[evid], estp, reg, 1, snap, cont, pol, san, apos)
    if modo != "concordancia" and r["efeitos_legado"] != []:
        viola_efeito += 1
    if r["rodada_nova"] is not False:
        viola_rodada += 1
    if (not pol or not san) and r["publicar"] is not False:
        viola_sem_pub += 1
    if "aplicar-label:pronto-revisao" in r["efeitos_legado"] or r["autoriza"]:
        autorizou += 1
        # a autorização só sai com todas as condições juntas (D25, D30, D39, D40, matriz de D11)
        if not (modo == "concordancia" and g == "ok" and put == 0 and snap in ("ok", "ausente-comprovado") and estp == "valido"
                and regra == "pronto" and cont == "comprovada" and gs == 0 and pol and san and apos == "convergente"
                and evid == "completa"):
            viola_pronto += 1
print(n, viola_efeito, viola_rodada, viola_pronto, viola_sem_pub, autorizou)
PY
read -r n_comb v_efeito v_rodada v_pronto v_pub n_aut <"$tmp/dec-comb.out"
check D40 "a varredura não é vazia: alguma combinação, com todas as condições juntas, autoriza" "sim" "$( ((n_aut > 0)) && echo sim)"
check CA16 "em $n_comb combinações, sombra e desligado têm efeitos_legado [] (nada muda label, orçamento, escalonado nem rodada do legado)" "0" "$v_efeito"
check CA16 "em $n_comb combinações, nenhuma decisão pede uma rodada nova" "0" "$v_rodada"
check CA16 "em $n_comb combinações, pronto-revisao só sai com as condições juntas (modo, put 0 valido, snapshot sem ok-sem-ancora-previa, gate pronto, regra, continuidade, saída 0, política, sanitização, evidência de execução completa)" "0" "$v_pronto"
check CA16 "em $n_comb combinações, política ou sanitização com falha nunca publica" "0" "$v_pub"

# --- saídas reais do store put: _falha_injetada, a linha de comando e arquivos falsos --------------------------
pol="$fx/politica-privada.json"
cc="$(nova_custodia)"; semear "$cc" "$H1" "$H2"
real() { # real <código> [reg]: concordancia escala e sombra não tem efeitos no legado, com o código real
  dd put="$1" reg="${2:-nao}" >/dev/null; local a; a="$(dj -r .acao)"
  dd put="$1" reg="${2:-nao}" modo=sombra >/dev/null
  echo "$a $(dj -c .efeitos_legado)"
}
ob="$tmp/origem-dec.git"; git init -q --bare "$ob"
rc6="$(REVIEW_RESULT_TESTE_INTERROMPER=apos-commit rc rr store put --custodia "$(nova_custodia)" --remoto "$ob" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
check CA16 "saída 6 injetada (_falha_injetada apos-commit): escalonado em concordancia, [] em sombra" "6 escalonar []" "$rc6 $(real "$rc6")"
cr="$(nova_custodia)"; rr store reserve --custodia "$cr" --entrada "$tmp/ge1.json" >/dev/null 2>&1
rc12="$(rc rr store put --custodia "$cr" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
check CA16 "saída 12 real (reserva aberta): escalonado em concordancia, [] em sombra" "12 escalonar []" "$rc12 $(real "$rc12")"
jq '.rodada=4' "$tmp/ge2f.json" >"$tmp/ge4.json"
rc3="$(rc rr store put --custodia "$cc" --entrada "$tmp/ge4.json" --bruto "$tmp/g2.json")"
check CA16 "saída 3 real (lacuna de rodadas): escalonado em concordancia, [] em sombra" "3 escalonar []" "$rc3 $(real "$rc3")"
rc11="$(rc rr store put --custodia "$(nova_custodia)" --remoto https://github.com/exemplo/projeto.git --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
check CA16 "saída 11 real (https recusado): escalonado em concordancia, [] em sombra" "11 escalonar []" "$rc11 $(real "$rc11")"
rc7="$(rc rr store put --custodia "$(nova_custodia)" --remoto "$tmp/nao-existe.git" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
check CA16 "saída 7 real (remoto inacessível): escalonado em concordancia, [] em sombra" "7 escalonar []" "$rc7 $(real "$rc7")"
rm -f "$cc"/fabrica/revisoes/ancora-900-*.json
rc14="$(rc rr store put --custodia "$cc" --entrada "$tmp/ge2f.json" --bruto "$tmp/g2.json")"
check CA16 "saída 14 real (sem âncora): escalonado em concordancia, [] em sombra" "14 escalonar []" "$rc14 $(real "$rc14")"
printf '{"x":"ghp_%s"}' "A1b2C3d4E5f6G7h8I9j0K1L2" >"$tmp/dec-segredo.json"
rc5="$(rc rr store put --custodia "$(nova_custodia)" --entrada "$tmp/ge1.json" --bruto "$tmp/dec-segredo.json")"; reg="$(jq -r 'if .registrado then "sim" else "nao" end' "$tmp/out")"
check CA16 "saída 5 real (segredo, registro mínimo: $reg): escalonado em concordancia, [] em sombra" "5 sim escalonar []" "$rc5 $reg $(real "$rc5" "$reg")"
for falso in 8 10 13; do
  check CA16 "saída $falso (arquivo falso): escalonado em concordancia, [] em sombra" "escalonar []" "$(real "$falso")"
done

echo "== CA6 integrado pelas interfaces reais (D32): build, reserva, custódia, classify, put, snapshot e gate"
# Tudo offline: o gh falso, o repositório temporário e uma custódia nova por cenário. A ordem e os
# argumentos são os das interfaces existentes. A execução do julgador é declarada sintética
# (fonte `sintetica:teste-ca6`): o teste não prova conformidade nativa de nenhum harness.
sub "$fx/adr-0024-r1.json" "$tmp/ca6-r1.json" "$H2" "$H2"
julgado() { # julgado <entrada> <saída>: a R1 da fixture, aprovando, julgada sobre a entrada montada
  jq -s '.[0] as $e | .[1] | .validade=null | .gate=null | .pr=$e.pr | .head=$e.head | .base=$e.base | .arvore=$e.arvore
    | .spec=($e.spec + {aprovada: $e.spec_aprovada}) | .veredito="aprovar" | .cas|=map(.estado="atendido") | .achados=[]' "$1" "$tmp/ca6-r1.json" >"$2"
}
EV_ARTEFATO="$(printf '7%.0s' {1..64})"
execucao_sintetica() { # execucao_sintetica <nonce> <bruto>: saída sintética do extract, com a custódia e a sessão (D15, D40)
  jq -n --arg n "$1" --arg b "$(sha256sum "$2" | cut -d' ' -f1)" --arg a "$EV_ARTEFATO" --arg s "$EV_SESSAO" \
    '{kind:"review_execucao",version:1,harness:"claude-code",suporte:"nao-comprovado",nonce:$n,status:null,
      entrada_execucao:{fonte:"sintetica:teste-ca6",id:"exec-ca6",status:"succeeded"},
      dimensoes:{custodia:{valor:{sha256_transcricao:$a,sha256_bruto:$b},fonte:"sha256-do-arquivo",natureza:"sintetica",versao:null,origem:null},
                 sessao:{valor:$s,fonte:"sintetica",natureza:"sintetica",versao:null,origem:null}}}'
}
ate_concluida() { # ate_concluida <rótulo> [sim|nao]: build, reserva, lançamento, julgamento, extract, build, classify e concluida
  # numa custódia nova; com `sim` (padrão), a concluida custodia a classificação (D38) e a evidência (D40)
  local d="$tmp/ca6-$1" c n extra=(); mkdir -m 700 "$d"; c="$(nova_custodia)"; echo "$c" >"$d/custodia"
  ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$c" --ambiente "$ambiente" --saida "$d/i0.json" >/dev/null 2>"$d/err" || { echo build0; return 1; }
  rr store reserve --custodia "$c" --entrada "$d/i0.json" >"$d/res.json" 2>>"$d/err" || { echo reserve; return 1; }
  n="$(jq -r .nonce "$d/res.json")"; echo "$n" >"$d/nonce"
  rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n" --marcar lancada >/dev/null 2>>"$d/err" || { echo lancada; return 1; }
  julgado "$d/i0.json" "$d/bruto.json"
  execucao_sintetica "$n" "$d/bruto.json" >"$d/exec.json"
  ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$c" --reserva "$n" --execucao "$d/exec.json" --ambiente "$ambiente" --saida "$d/in.json" >/dev/null 2>>"$d/err" || { echo build; return 1; }
  mkdir -m 700 "$d/hist"
  rr classify --entrada "$d/in.json" --historico "$d/hist" --repo "$p" >"$d/class.json" 2>>"$d/err" || { echo classify; return 1; }
  [[ ${2:-sim} == sim ]] && extra=(--execucao "$d/exec.json" --entrada "$d/in.json" --classificacao "$d/class.json" --repo "$p")
  rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n" --marcar concluida --bruto "$d/bruto.json" "${extra[@]}" >/dev/null 2>>"$d/err" || { echo concluida; return 1; }
}
cadeia() { # cadeia <rótulo>: uma rodada inteira numa custódia nova; os artefatos ficam em $tmp/ca6-<rótulo>/
  local d="$tmp/ca6-$1" c n e se ge
  ate_concluida "$1" || return
  c="$(cat "$d/custodia")"; n="$(cat "$d/nonce")"
  rr store put --custodia "$c" --reserva "$n" --entrada "$d/in.json" --bruto "$d/bruto.json" --classificacao "$d/class.json" --repo "$p" >"$d/put.json" 2>>"$d/err" || { echo put; return; }
  rr store snapshot --custodia "$c" --issue 900 --serie "$serie" --saida "$d/snap" >"$d/snap.json" 2>>"$d/err"; se=$?
  e="$(find "$d/snap" -name 'r001-t001-*.json' | head -1)"; echo "$e" >"$d/env"
  rr gate --snapshot "$d/snap" --custodia "$c" --repo "$p" --resultado "$e" --entrada "$d/in.json" >"$d/gate.json" 2>>"$d/err"; ge=$?
  echo "ok $se $ge $(jq -r .estado "$d/put.json") $(jq -c '[.pronto_revisao,.bloqueios]' "$d/gate.json")"
}
timeline_revogada='[{"event":"labeled","id":1001,"created_at":"2026-11-20T12:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}},{"event":"unlabeled","id":1002,"created_at":"2026-11-20T13:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}}]'
# decide com a saída real do gate (só lê; os efeitos não são executados)
decide_real() { # decide_real <rótulo> <continuidade|-> <modo> [estado do snapshot]
  local d="$tmp/ca6-$1" a=(--gate "$tmp/ca6-$1/gate.json" --gate-saida 0 --entrada "$tmp/ca6-$1/in.json" --regra-atual pronto
    --put-saida 0 --put-estado valido --snapshot-estado "${4:-ok}" --modo "$3")
  [[ $2 != - ]] && a+=(--continuidade "$2")
  ri decide "${a[@]}" >"$d/dec.json" 2>/dev/null
  jq -c '[.acao,.efeitos_legado,.autoriza]' "$d/dec.json" | tr -d ' '
}

# --- controle positivo ---------------------------------------------------------------------------------
base_gh
check CA6 "registro legado: a rodada persiste válida, com snapshot íntegro e sem autoridade no gate" 'ok 0 0 valido [false,["execucao-nao-confirmada"]]' "$(cadeia pos)"
check CA6 "controle positivo: a aprovação estruturada vem da timeline (evento, permissão, pedido com commit e blob)" \
  "[1001,\"admin\",\"$SPEC_COMMIT\",\"$SPEC_BLOB\",false,false,true]" \
  "$(jq -c '.aprovacao|[.evento.id,.aprovador_permissao,.pedido.commit,.pedido.blob,.revogada,.substituida,.blob_existe]' "$tmp/ca6-pos/in.json")"
check CA6 "controle positivo: o envelope do snapshot é o persistido pelo put, com a execução sintética declarada" \
  "valido sintetica:teste-ca6" "$(jq -r '"\(.estado) \(.entrada.execucao.fonte)"' "$(cat "$tmp/ca6-pos/env")")"
check CA6 "controle histórico: sem vínculo formal a concordância não autoriza; em sombra nada é executado" \
  '["escalonar",["aplicar-label:escalonado","comentar"],false] ["registrar-gate",[],false]' \
  "$(decide_real pos comprovada concordancia) $(decide_real pos comprovada sombra)"

# --- revogação da aprovação ------------------------------------------------------------------------------
base_gh; gh_set "$R/issues/900/timeline" "$timeline_revogada"; gh_set "$R/issues/900" '{"labels":[{"name":"outra"}]}'
check CA6 "revogação (unlabeled depois do labeled e label ausente): a rodada persiste, mas o gate dá spec-nao-aprovada" \
  'ok 0 0 valido [false,["spec-nao-aprovada"]]' "$(cadeia rev)"
check CA6 "revogação: a entrada registra a revogação e a decisão não autoriza em nenhum modo" \
  'true ["escalonar",["aplicar-label:escalonado","comentar"],false] ["registrar-gate",[],false]' \
  "$(jq -c .aprovacao.revogada "$tmp/ca6-rev/in.json") $(decide_real rev comprovada concordancia) $(decide_real rev comprovada sombra)"

# --- divergência do blob normativo --------------------------------------------------------------------------
base_gh
corpo_ed="<!-- fabrica:spec -->
**Spec:** specs/SPEC-900.md
**Commit:** $EDIT_COMMIT
**Blob:** $EDIT_BLOB"
gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo_ed" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b}]')"
check CA6 "divergência: o pedido aprovado cita outro blob que o do head; o julgamento persiste e o gate dá spec-diverge" \
  'ok 0 0 valido [false,["spec-diverge"]]' "$(cadeia div)"
check CA6 "divergência: aprovado (pedido) e atual (head) diferem na entrada, e o blob aprovado existe no repositório" \
  "\"$EDIT_BLOB\" \"$SPEC_BLOB\" true" "$(jq -c '.aprovacao.pedido.blob' "$tmp/ca6-div/in.json") $(jq -c '.spec.blob' "$tmp/ca6-div/in.json") $(jq -c '.aprovacao.blob_existe' "$tmp/ca6-div/in.json")"

# --- continuidade insuficiente -------------------------------------------------------------------------------
base_gh; cadeia cont1 >/dev/null; c="$(cat "$tmp/ca6-cont1/custodia")"
rr store reserve --custodia "$c" --entrada "$tmp/ca6-cont1/i0.json" >/dev/null 2>&1
rr store snapshot --custodia "$c" --issue 900 --serie "$serie" --saida "$tmp/ca6-cont1/snap2" >"$tmp/ca6-cont1/snap2.json" 2>/dev/null; se=$?
rr gate --snapshot "$tmp/ca6-cont1/snap2" --custodia "$c" --repo "$p" --resultado "$(cat "$tmp/ca6-cont1/env")" --entrada "$tmp/ca6-cont1/in.json" >"$tmp/ca6-cont1/gate2.json" 2>/dev/null
check CA6 "continuidade: uma tentativa nova reservada e aberta deixa o snapshot pendente (12) e o gate não fica pronto" \
  '12 pendente [false,["tentativa-pendente"]]' "$se $(jq -r .estado "$tmp/ca6-cont1/snap2.json") $(jq -c '[.pronto_revisao,.bloqueios]' "$tmp/ca6-cont1/gate2.json")"
# o clone A publicou o ponteiro do seu envelope; o clone B (custódia nova, sem a trava nem o envelope de A) faz a rodada
envA="$(find "$(cat "$tmp/ca6-pos/custodia")" -name 'r001-t001-*.json' -path '*local*' | head -1)"
ptrA="issue-900/serie-feat-900-issue-state-json/r001/$(basename "$envA" | sed 's/^r001-//')"
base_gh
gh_set "$R/issues/77/comments" "$(jq -n --arg c "$ptrA" --arg h "$(sha256sum "$envA" | cut -d' ' -f1)" '[{"id":3,"created_at":"2026-11-21T10:00:00Z","updated_at":"2026-11-21T10:00:00Z","user":{"login":"autor"},"body":("<!-- fabrica:revisar -->\n**Review Result:** " + $c + " (sha256 " + $h + ", publicado)")}]')"
check CA6 "continuidade: o clone B lê o ponteiro publicado pelo clone A e o seu snapshot sai corrompido (4); o gate não fica pronto" \
  'ok 4 0 valido false historico-corrompido' "$(cadeia cont2 | cut -d' ' -f1-4) $(jq -r .pronto_revisao "$tmp/ca6-cont2/gate.json") $(jq -r '.bloqueios|map(select(startswith("historico")))|join(",")' "$tmp/ca6-cont2/gate.json")"
envB="$(find "$(cat "$tmp/ca6-cont2/custodia")" -name 'r001-t001-*.json' -path '*local*' | head -1)"
check CA6 "continuidade: o ponteiro de A chegou à entrada de B, e B só tem o seu próprio envelope (outra custódia, outra trava)" \
  "[\"$ptrA\"] sim sim" "$(jq -c '[.ponteiros_publicados[].caminho]' "$tmp/ca6-cont2/in.json") $([[ "$(cat "$tmp/ca6-cont2/custodia")" != "$(cat "$tmp/ca6-pos/custodia")" ]] && echo sim) $([[ -n "$envB" && "$(sha256sum <"$envB")" != "$(sha256sum <"$envA")" ]] && echo sim)"
check CA6 "continuidade: com o snapshot corrompido, a decisão escala mesmo declarando continuidade comprovada" \
  '["escalonar",["aplicar-label:escalonado","comentar"],false]' "$(decide_real cont2 comprovada concordancia corrompido)"
check CA6 "continuidade incerta (ou não informada) no registro legado: concordancia escala e sombra não executa nada" \
  '["escalonar",["aplicar-label:escalonado","comentar"],false] ["escalonar",["aplicar-label:escalonado","comentar"],false] ["registrar-gate",[],false]' \
  "$(decide_real pos incerta concordancia) $(decide_real pos - concordancia) $(decide_real pos incerta sombra)"
echo "== D38 e D40: classificação e evidência de execução custodiadas na reserva (interfaces reais, offline)"
# Mesma cadeia do CA6 integrado: build, reserva, lançamento, extract sintético, build, classify e concluida com
# a custódia. O julgador e o extract são sintéticos; nada aqui prova conformidade nativa.
base_gh  # sem o ponteiro do clone A do cenário anterior
cust() { cat "$tmp/ca6-$1/custodia"; }
non() { cat "$tmp/ca6-$1/nonce"; }
lat() { find "$(cust "$1")" -name "$(non "$1").$2" | head -1; }
estado_res() { jq -r .estado "$(lat "$1" json)"; }
sha() { sha256sum "$1" | cut -d' ' -f1; }
canon_sha() { python3 -I -c 'import json,sys,hashlib;o=json.load(open(sys.argv[1]));print(hashlib.sha256((json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()).hexdigest())' "$1"; }
env_local() { find "$(cust "$1")" -path '*local*' -name "r001-t00${2:-1}-*.json" | head -1; }
putr() { # putr <rótulo> [opções extras do put] -> código de saída; saída em put.out e put.err
  local d="$tmp/ca6-$1"; shift
  rr store put --custodia "$(cust "${d##*/ca6-}")" --reserva "$(non "${d##*/ca6-}")" --entrada "${ENT:-$d/in.json}" --repo "$p" "$@" >"$d/put.out" 2>"$d/put.err"; echo $?; }
gate_de() { # gate_de <rótulo> [entrada] [tentativa]: snapshot novo e gate do envelope r001-t<n>
  local d="$tmp/ca6-$1" s; s="$(mktemp -u "$d/snapg-XXXXXX")"
  rr store snapshot --custodia "$(cust "$1")" --issue 900 --serie "$serie" --saida "$s" >/dev/null 2>&1
  rr gate --snapshot "$s" --custodia "$(cust "$1")" --repo "$p" --resultado "$(find "$s" -name "r001-t00${3:-1}-*.json" | head -1)" \
    --entrada "${2:-$d/in.json}" 2>/dev/null | jq -c '[.pronto_revisao,.bloqueios]'; }

# --- D40: a referência compacta na entrada, no envelope e na custódia ------------------------------------------
d="$tmp/ca6-pos"
check D40 "build: a referência separa artefato, bruto e evidência estruturada (sha256 canônico do arquivo lido) e liga nonce, sessão, rodada e tentativa" \
  "[\"$(canon_sha "$d/exec.json")\",\"$EV_ARTEFATO\",\"$(sha "$d/bruto.json")\",\"$(non pos)\",\"$EV_SESSAO\",1,1]" \
  "$(jq -c '.execucao.evidencia|[.sha256,.artefato_sha256,.bruto_sha256,.nonce,.sessao,.rodada,.tentativa]' "$d/in.json")"
check D40 "a referência do envelope persistido é a da entrada, e o bruto dela é o sha256_bruto do envelope" "sim sim" \
  "$([[ "$(jq -cS .entrada.execucao.evidencia "$(cat "$d/env")")" == "$(jq -cS .execucao.evidencia "$d/in.json")" ]] && echo sim) $([[ "$(jq -r .sha256_bruto "$(cat "$d/env")")" == "$(sha "$d/bruto.json")" ]] && echo sim)"
check D40 "a concluida custodiou a mesma referência (arquivo lateral fora do formato publicado da reserva)" "sim" \
  "$([[ "$(jq -cS .referencia "$(lat pos execucao)")" == "$(jq -cS .execucao.evidencia "$d/in.json")" ]] && echo sim)"
ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$(nova_custodia)" --execucao "$d/exec.json" --ambiente "$ambiente" --saida "$tmp/d40-semres.json" >/dev/null 2>&1
check D40 "build sem --reserva: fonte, id e status, sem a referência (nada liga a evidência à tentativa)" "false succeeded" \
  "$(jq -c '.execucao|has("evidencia")' "$tmp/d40-semres.json") $(jq -r .execucao.status "$tmp/d40-semres.json")"
jq '.execucao.evidencia.bruto_sha256="'"$(printf 'a%.0s' {1..64})"'"' "$d/in.json" >"$tmp/d40-g1.json"
check D40 "gate: referência atual com outro bruto não confirma a execução" "sim" "$(gate_de pos "$tmp/d40-g1.json" | grep -q execucao-nao-confirmada && echo sim)"
jq '.nonce="'"$(printf 'e%.0s' {1..32})"'"' "$d/in.json" >"$tmp/d40-g2.json"
check D40 "gate: nonce da entrada diferente do da referência: execucao-nao-confirmada" "sim" "$(gate_de pos "$tmp/d40-g2.json" | grep -q execucao-nao-confirmada && echo sim)"
jq 'del(.execucao.evidencia)' "$d/in.json" >"$tmp/d40-g3.json"
check D40 "gate: a referência julgada some da entrada atual: entrada-divergente:execucao e execucao-nao-confirmada" "sim sim" \
  "$(r="$(gate_de pos "$tmp/d40-g3.json")"; grep -q 'entrada-divergente:execucao' <<<"$r" && echo sim) $(gate_de pos "$tmp/d40-g3.json" | grep -q execucao-nao-confirmada && echo sim)"
check D40 "gate: identidade D40 preservada e execução sem preparo bloqueada" '[false,["execucao-nao-confirmada"]]' "$(gate_de pos)"

ate_concluida e40a >/dev/null
jq '.execucao.evidencia.sessao="outra-sessao"' "$tmp/ca6-e40a/in.json" >"$tmp/ca6-e40a/in-x.json"
check D40 "put com uma referência diferente da custodiada: conflito (3), a reserva fica concluida" "3 concluida" "$(ENT="$tmp/ca6-e40a/in-x.json" putr e40a) $(estado_res e40a)"
ate_concluida e40b nao >/dev/null
jq --arg b "$(printf 'b%.0s' {1..64})" '.dimensoes.custodia.valor.sha256_bruto=$b' "$tmp/ca6-e40b/exec.json" >"$tmp/ca6-e40b/exec-x.json"
jq --arg n "$(printf 'c%.0s' {1..32})" '.nonce=$n' "$tmp/ca6-e40b/exec.json" >"$tmp/ca6-e40b/exec-n.json"
cb() { rr store reserve --custodia "$(cust e40b)" --issue 900 --serie "$serie" --nonce "$(non e40b)" --marcar concluida --bruto "$tmp/ca6-e40b/bruto.json" --execucao "$1" >/dev/null 2>&1; echo $?; }
check D40 "custódia: evidência que cita outro bruto, ou de outro nonce, é recusada (3) sem gravar nada" "3 3 nao" \
  "$(cb "$tmp/ca6-e40b/exec-x.json") $(cb "$tmp/ca6-e40b/exec-n.json") $([[ -n "$(lat e40b execucao)" ]] && echo sim || echo nao)"
check D40 "reserva antiga sem a referência custodiada: a entrada que cita uma evidência é recusada (3), a reserva fica aberta" "3 concluida" \
  "$(putr e40b) $(estado_res e40b)"

# --- D38: classificação custodiada e recuperação idempotente ----------------------------------------------------
ate_concluida r38a >/dev/null; d="$tmp/ca6-r38a"; L="$(lat r38a classificacao)"
check D38 "a concluida custodia a classificação canônica, o sha256 dela, o da entrada e o contexto, ligados à tentativa" \
  "[\"$(canon_sha "$d/class.json")\",\"$(canon_sha "$d/in.json")\",\"$(non r38a)\",1,1,[]] sim" \
  "$(jq -c --arg n x '[.classificacao_sha256,.entrada_sha256,.nonce,.rodada,.tentativa,.contexto.tentativas]' "$L") $(cmp -s <(jq -cS .classificacao "$L") <(jq -cS . "$d/class.json") && echo sim)"
r1="$(putr r38a)"; e1="$(sha "$(env_local r38a)")"; t1="$(jq -r .estado "$d/put.out")"
check D38 "interrupção em concluida: o put --reserva sem --classificacao usa a custodiada e persiste válido" "0 valido fechada" "$r1 $t1 $(estado_res r38a)"
check D38 "recuperação idempotente: repetir o put (com ou sem a --classificacao igual) dá o mesmo envelope" "0 0 sim" \
  "$(putr r38a) $(putr r38a --classificacao "$d/class.json") $([[ "$(sha "$(env_local r38a)")" == "$e1" ]] && echo sim)"
check D38 "gate recalcula sobre o estado atual e exige vínculo formal" '[false,["execucao-nao-confirmada"]]' "$(gate_de r38a)"
echo '{"x":1}' >"$d/class-outra.json"
check D38 "uma --classificacao informada diferente da custodiada é recusada (3)" "3" "$(putr r38a --classificacao "$d/class-outra.json")"

ate_concluida r38b >/dev/null
rb1="$(REVIEW_RESULT_TESTE_INTERROMPER=reserva-apos-persistindo putr r38b)"; eb1="$(estado_res r38b)"
rb2="$(putr r38b)"; sb2="$(sha "$(env_local r38b)")"; rb3="$(putr r38b)"
check D38 "interrupção em persistindo: a reserva fica persistindo; o put seguinte usa a custódia, persiste válido e fecha" \
  "6 persistindo 0 valido fechada" "$rb1 $eb1 $rb2 $(jq -r .estado "$tmp/ca6-r38b/put.out") $(estado_res r38b)"
check D38 "repetir depois do fechamento é idempotente: mesmo envelope" "0 sim" "$rb3 $([[ "$(sha "$(env_local r38b)")" == "$sb2" ]] && echo sim)"

ate_concluida r38c >/dev/null
rc1="$(REVIEW_RESULT_TESTE_INTERROMPER=reserva-apos-envelope putr r38c)"; ec1="$(sha "$(env_local r38c)")"
check D38 "histórico avançando: interrompido depois do envelope, a própria tentativa já está no histórico" "6 persistindo sim" \
  "$rc1 $(estado_res r38c) $([[ -n "$ec1" ]] && echo sim)"
check D38 "a recuperação pela custódia ignora o histórico posterior e é idempotente: 0, mesmo envelope, reserva fechada" "0 sim fechada" \
  "$(putr r38c) $([[ "$(sha "$(env_local r38c)")" == "$ec1" ]] && echo sim) $(estado_res r38c)"
# reserva antiga: sem a custódia da D38 nem a referência da D40 (a entrada também sem ela)
ate_concluida r38d nao >/dev/null; d="$tmp/ca6-r38d"
jq 'del(.execucao.evidencia)' "$d/in.json" >"$d/in-leg.json"
rr classify --entrada "$d/in-leg.json" --historico "$d/hist" --repo "$p" >"$d/class-leg.json" 2>/dev/null
rd1="$(ENT="$d/in-leg.json" REVIEW_RESULT_TESTE_INTERROMPER=reserva-apos-envelope putr r38d --classificacao "$d/class-leg.json")"
mkdir -m 700 "$d/hist2"; cp "$(env_local r38d)" "$d/hist2/"
rr classify --entrada "$d/in-leg.json" --historico "$d/hist2" --repo "$p" >"$d/class2.json" 2>/dev/null
check D38 "contraste sem custódia (reserva antiga): o classify refeito sobre o histórico avançado muda" "6 sim" \
  "$rd1 $(cmp -s <(jq -cS . "$d/class-leg.json") <(jq -cS . "$d/class2.json") || echo sim)"
rd2="$(ENT="$d/in-leg.json" putr r38d --classificacao "$d/class2.json")"
check D38 "contraste: o put com a classificação refeita não é idempotente e falha fechado; a reserva fica aberta e o gate não autoriza" \
  "sim persistindo tentativa-pendente" "$( ((rd2 != 0)) && echo sim) $(estado_res r38d) $(gate_de r38d | grep -o tentativa-pendente)"

ate_concluida r38e >/dev/null; L="$(lat r38e classificacao)"; cp "$L" "$tmp/ca6-r38e/class-orig"
chmod u+w "$L"; jq -c '.classificacao.adulterada=true' "$tmp/ca6-r38e/class-orig" >"$L"
check D38 "classificação adulterada (conteúdo sem o hash): corrompida (4), a reserva fica concluida" "4 concluida" "$(putr r38e) $(estado_res r38e)"
jq -c '.classificacao.adulterada=true' "$tmp/ca6-r38e/class-orig" | python3 -I -c 'import json,sys,hashlib
d=json.load(sys.stdin); d["classificacao_sha256"]=hashlib.sha256((json.dumps(d["classificacao"],ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()).hexdigest(); print(json.dumps(d))' >"$L"
check D38 "adulteração coerente (conteúdo e hash): o hash não prova a correção; o recálculo registra julgamento-invalido (classificacao)" \
  "0 julgamento-invalido sim" "$(putr r38e) $(jq -r .estado "$tmp/ca6-r38e/put.out") $(jq -r '.motivos|map(select(startswith("classificacao")))|length>0' "$tmp/ca6-r38e/put.out" | sed 's/true/sim/')"
check D38 "a tentativa incompatível não é autorizada pelo gate" "sim" "$(gate_de r38e | grep -q resultado-invalido && echo sim)"

ate_concluida r38f >/dev/null; L="$(lat r38f classificacao)"; chmod u+w "$L"; cp "$(lat r38a classificacao)" "$L"
check D38 "classificação de outra tentativa (copiada de outra reserva): corrompida (4), a reserva fica concluida" "4 concluida" "$(putr r38f) $(estado_res r38f)"
ate_concluida r38g >/dev/null; L="$(lat r38g classificacao)"; chmod u+w "$L"; jq -c 'del(.contexto)' "$L" >"$L.n" && cat "$L.n" >"$L"
rr store snapshot --custodia "$(cust r38g)" --issue 900 --serie "$serie" --saida "$tmp/ca6-r38g/snapx" >/dev/null 2>&1; sg=$?
check D38 "evidência incompleta na reserva (sem o contexto): corrompida (4); a reserva aberta deixa o snapshot pendente (12)" "4 concluida 12" \
  "$(putr r38g) $(estado_res r38g) $sg"

ate_concluida r38h >/dev/null; d="$tmp/ca6-r38h"; c="$(cust r38h)"
putr r38h >/dev/null; check D38 "superação: a t1 legado persiste válida sem nova autoridade" '[false,["execucao-nao-confirmada"]]' "$(gate_de r38h)"
rr store reserve --custodia "$c" --entrada "$d/i0.json" >"$d/res2.json" 2>/dev/null; n2="$(jq -r .nonce "$d/res2.json")"
rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n2" --marcar lancada >/dev/null 2>&1
rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n2" --marcar concluida --bruto "$d/bruto.json" >/dev/null 2>&1
rr store reconcile --custodia "$c" --issue 900 --serie "$serie" --nonce "$n2" --motivo "teste D38" >/dev/null 2>&1
rr store put --custodia "$c" --reserva "$n2" --entrada "$d/in.json" --repo "$p" >/dev/null 2>&1; rh=$?
check D38 "a t2 reconciliada (abandonada) não é recuperável pelo put (3), e a t1 fica superada" "2 3 tentativa-superada" \
  "$(jq -r .tentativa "$d/res2.json") $rh $(gate_de r38h | grep -o tentativa-superada)"
check D38 "repetir a recuperação da t1 (custódia, idempotente) não devolve autoridade a ela" "0 tentativa-superada" \
  "$(putr r38h) $(gate_de r38h | grep -o tentativa-superada)"

echo "== CA28: tentativa inválida sem bruto (D43), pelas interfaces reais (extract, build, classify, store, gate, decide)"
# Sessões sintéticas do Claude Code geradas aqui, com valores inventados e instantes posteriores ao
# lançamento. Nada lê transcrições reais nem chama modelo. A execução é `natureza: sintetica`.
SHA_VAZIO=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
SES28=5e55a110-0000-4000-8000-000000000028
d43_sessao() { # d43_sessao <dir do projeto> <nonce> <variante>
  python3 -I - "$1" "$2" "$3" "$SES28" <<'PY'
import json, os, sys
base, nonce, var, ses = sys.argv[1:5]
os.makedirs(f"{base}/{ses}/subagents", exist_ok=True)
v = "99.0.0" if var == "formato" else "2.1.332"
t = (lambda n: f"2000-01-01T00:00:{n:02d}.000Z") if var == "anterior" else (lambda n: f"2099-01-01T00:00:{n:02d}.000Z")
def L(tipo, n, **k):
    return dict({"type": tipo, "sessionId": ses, "agentId": "d1", "timestamp": t(n), "version": v}, **k)
bloco = '```json\n{"kind":"review_result","version":1}\n```\n'
final = {"sem-bloco": "Sem bloco.", "dois-blocos": bloco + bloco}.get(var, "Prosa.\n\n" + bloco)
pedido = "Julgue. nonce=" + ("0" * 32 if var == "ausente" else nonce)
linhas = [L("user", 1, message={"role": "user", "content": pedido}),
          {"type": "api-request-blob", "sessionId": ses, "agentId": "d1", "hash": "f" * 64},
          L("assistant", 2, message={"id": "m1", "role": "assistant", "model": "claude-sint", "stop_reason": "end_turn",
                                     "content": [{"type": "text", "text": final}]})]
with open(f"{base}/{ses}/subagents/agent-d1.jsonl", "w") as f:
    f.write("".join(json.dumps(x) + "\n" for x in linhas))
    if var == "truncado":
        f.write('{"type":"api-request-blob","sessionId":"' + ses + '","age')
if var == "duplicado":
    with open(f"{base}/{ses}/subagents/agent-d2.jsonl", "w") as f:
        f.write(json.dumps(dict(linhas[0], agentId="d2")) + "\n")
if var == "ilegivel":
    p = f"{base}/{ses}/subagents/agent-d3.jsonl"
    open(p, "w").write("{}\n"); os.chmod(p, 0)
pai = [{"type": "session-owner", "sessionId": ses}]
if var != "sem-pai":
    pai.append({"type": "user", "sessionId": ses, "timestamp": t(9), "version": v,
                "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok", "is_error": False}]},
                "toolUseResult": {"agentId": "d1", "status": "completed"}})
open(f"{base}/{ses}.jsonl", "w").write("".join(json.dumps(x) + "\n" for x in pai))
PY
}
d43c() { cat "$tmp/d43-$1/custodia"; }
d43n() { cat "$tmp/d43-$1/nonce"; }
d43res() { find "$(d43c "$1")" -path '*reservas*' -name "$(d43n "$1").json" | head -1; }
d43est() { jq -r .estado "$(d43res "$1")"; }
d43art() { echo "$tmp/d43-$1/proj/$SES28/subagents/agent-d1.jsonl"; }
d43_lancada() { # d43_lancada <rótulo> [custódia]: build, reserva e lançamento
  local d="$tmp/d43-$1" c="${2:-$(nova_custodia)}" n; mkdir -m 700 "$d"; echo "$c" >"$d/custodia"
  ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$c" --ambiente "$ambiente" ${D43_MOTIVO:+--motivo-rodada "$D43_MOTIVO"} --saida "$d/i0.json" >/dev/null 2>"$d/err" || { echo build0; return 1; }
  rr store reserve --custodia "$c" --entrada "$d/i0.json" >"$d/res.json" 2>>"$d/err" || { echo reserve; return 1; }
  n="$(jq -r .nonce "$d/res.json")"; echo "$n" >"$d/nonce"
  rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n" --marcar lancada >/dev/null 2>>"$d/err" || { echo lancada; return 1; }
}
d43_extrai() { # d43_extrai <rótulo> <variante> [sessão no ambiente] [dir da sessão]: sessão, extract real, build e classify
  local d="$tmp/d43-$1" hist
  d43_sessao "$d/proj" "$(d43n "$1")" "$2"
  CLAUDE_CODE_SESSION_ID="${3:-$SES28}" python3 -I "$raiz/scripts/review-execution.py" extract --harness claude-code \
    --nonce "$(d43n "$1")" --dir "${4:-$d/proj/$SES28}" --reserva "$(d43res "$1")" --saida-bruto "$d/bruto" --saida-execucao "$d/exec.json" >/dev/null 2>>"$d/err"
  d43_entrada "$1"
}
d43_entrada() { # d43_entrada <rótulo>: build com a reserva e a execução, histórico pelo store get e classify
  local d="$tmp/d43-$1"
  ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$(d43c "$1")" --reserva "$(d43n "$1")" --execucao "$d/exec.json" \
    --ambiente "$ambiente" ${D43_MOTIVO:+--motivo-rodada "$D43_MOTIVO"} --saida "$d/in.json" >/dev/null 2>>"$d/err"
  rm -rf "$d/hist"; rr store get --custodia "$(d43c "$1")" --issue 900 --serie "$serie" --destino "$d/hist" >/dev/null 2>>"$d/err" || mkdir -m 700 "$d/hist"
  rr classify --entrada "$d/in.json" --historico "$d/hist" --repo "$p" >"$d/class.json" 2>>"$d/err"
}
d43_marca() { # d43_marca <rótulo> [artefato] [execução]: --marcar concluida --sem-bruto; imprime o código
  local d="$tmp/d43-$1"
  rr store reserve --custodia "$(d43c "$1")" --issue 900 --serie "$serie" --nonce "$(d43n "$1")" --marcar concluida --sem-bruto \
    --execucao "${3:-$d/exec.json}" --artefato "${2:-$(d43art "$1")}" --entrada "$d/in.json" --classificacao "$d/class.json" --repo "$p" >"$d/marca.out" 2>"$d/marca.err"
  echo $?
}
d43_put() { local d="$tmp/d43-$1"; rr store put --custodia "$(d43c "$1")" --reserva "$(d43n "$1")" --entrada "$d/in.json" --repo "$p" >"$d/put.out" 2>"$d/put.err"; echo $?; }
d43_env() { find "$(d43c "$1")" -path '*local*' -name "${3:-r001}-t00${2:-1}-*.json" | head -1; }
d43_snap() { # d43_snap <rótulo>: snapshot novo; imprime "<código> <estado>"
  local s; s="$(mktemp -u "$tmp/d43-$1/snap-XXXXXX")"; echo "$s" >"$tmp/d43-$1/snapdir"
  rr store snapshot --custodia "$(d43c "$1")" --issue 900 --serie "$serie" --saida "$s" >"$tmp/d43-$1/snap.json" 2>/dev/null
  echo "$? $(jq -r .estado "$tmp/d43-$1/snap.json")"; }
d43_gate() { # d43_gate <rótulo> <envelope> <entrada>: gate sobre o snapshot da última d43_snap; saída em gate.json
  rr gate --snapshot "$(cat "$tmp/d43-$1/snapdir")" --custodia "$(d43c "$1")" --repo "$p" --resultado "$2" --entrada "$3" >"$tmp/d43-$1/gate.json" 2>/dev/null; }
d43_retoma() { rr store reserve --custodia "$(d43c "$1")" --issue 900 --serie "$serie" --nonce "$(d43n "$1")" --retomar >"$tmp/d43-$1/ret.json" 2>/dev/null; echo "$? $(jq -r .acao "$tmp/d43-$1/ret.json")"; }

base_gh
# --- positivo, um por motivo da lista fechada ---------------------------------------------------------
for var in formato sem-bloco dois-blocos; do
  case $var in formato) m=formato-desconhecido ;; sem-bloco) m=bloco-ausente ;; *) m=blocos-multiplos ;; esac
  d43_lancada "p-$var" >/dev/null; d43_extrai "p-$var" "$var"
  check CA28 "$m: o extract real dá status null, sem bruto, e comprova atribuição, encerramento e completude" \
    "[null,[\"$m\"],false,true,true,true,1,true,false]" \
    "$(jq -c --argjson b "$([[ -f "$tmp/d43-p-$var/bruto" ]] && echo true || echo false)" '[.status,.motivos,$b,(.dimensoes.identidade.valor!=null),(.dimensoes.sessao.valor!=null),(.dimensoes.reserva.valor!=null),.dimensoes.unicidade.valor.subagentes,.dimensoes.conclusao.valor.retorno_ao_pai,.dimensoes.truncamento.valor.artefato_truncado]' "$tmp/d43-p-$var/exec.json")"
  check CA28 "$m: a reserva passa a concluida sem bruto" "0 concluida" "$(d43_marca "p-$var") $(d43est "p-$var")"
  check CA28 "$m: o put grava o envelope e fecha a reserva" "0 fechada" "$(d43_put "p-$var") $(d43est "p-$var")"
  check CA28 "$m: envelope malformado, execucao-sem-bruto, sem resultado, bruto vazio" \
    "[\"malformado\",[\"execucao-sem-bruto\",\"$m\"],null,0,\"$SHA_VAZIO\",[\"execucao-sem-bruto\",\"$m\"]]" \
    "$(jq -c '[.estado,.motivos,.resultado,.falha.tamanho_bruto,.sha256_bruto,.falha.codigos]' "$(d43_env "p-$var")")"
  check CA28 "$m: o snapshot seguinte sai ok" "0 ok" "$(d43_snap "p-$var")"
  d43_gate "p-$var" "$(find "$(cat "$tmp/d43-p-$var/snapdir")" -name 'r001-t001-*.json' | head -1)" "$tmp/d43-p-$var/in.json"
  check CA28 "$m: o gate dá resultado-invalido e execucao-nao-confirmada, sem pronto" "false true true" \
    "$(jq -r '"\(.pronto_revisao) \(.bloqueios|index("resultado-invalido")!=null) \(.bloqueios|index("execucao-nao-confirmada")!=null)"' "$tmp/d43-p-$var/gate.json")"
  ri decide --gate "$tmp/d43-p-$var/gate.json" --gate-saida 0 --entrada "$tmp/d43-p-$var/in.json" --regra-atual pronto --put-saida 0 \
    --put-estado malformado --modo sombra >"$tmp/d43-p-$var/dec.json" 2>/dev/null
  check CA28 "$m: decide em sombra, efeitos_legado: []" "[] false" "$(jq -c .efeitos_legado "$tmp/d43-p-$var/dec.json") $(jq -c .autoriza "$tmp/d43-p-$var/dec.json")"
done
SHA_VAZIO_REAL="$(printf '' | sha256sum | cut -d' ' -f1)"

# a rodada seguinte reserva e persiste normalmente (custódia do primeiro positivo)
d="$tmp/d43-p-formato"; c="$(d43c p-formato)"
ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$c" --ambiente "$ambiente" --motivo-rodada repeticao-invalido --saida "$d/j0.json" >/dev/null 2>>"$d/err"
rr store reserve --custodia "$c" --entrada "$d/j0.json" >"$d/res2.json" 2>>"$d/err"; r2=$?
n2="$(jq -r .nonce "$d/res2.json")"
rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n2" --marcar lancada >/dev/null 2>>"$d/err"
julgado "$d/j0.json" "$d/b2.json"; execucao_sintetica "$n2" "$d/b2.json" >"$d/e2.json"
ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$c" --reserva "$n2" --execucao "$d/e2.json" --ambiente "$ambiente" --motivo-rodada repeticao-invalido --saida "$d/j.json" >/dev/null 2>>"$d/err"
rm -rf "$d/h2"; rr store get --custodia "$c" --issue 900 --serie "$serie" --destino "$d/h2" >/dev/null 2>>"$d/err"
rr classify --entrada "$d/j.json" --historico "$d/h2" --repo "$p" >"$d/c2.json" 2>>"$d/err"
rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n2" --marcar concluida --bruto "$d/b2.json" --execucao "$d/e2.json" --entrada "$d/j.json" --classificacao "$d/c2.json" --repo "$p" >/dev/null 2>>"$d/err"
rr store put --custodia "$c" --reserva "$n2" --entrada "$d/j.json" --repo "$p" >"$d/put2.json" 2>>"$d/err"; p2=$?
check CA28 "a tentativa sem bruto fica no histórico como malformado (contabilizada), sem consumir correção" \
  '[1,"malformado",["execucao-sem-bruto","formato-desconhecido"],false,0]' \
  "$(jq -c '[(.tentativas|length),.tentativas[0].estado,.tentativas[0].motivos,.conta_como_correcao,.correcoes_consumidas]' "$d/c2.json")"
check CA28 "depois da tentativa sem bruto, a seguinte reserva (sem reconciliação) e persiste válida" "0 2 0 valido" \
  "$r2 $(jq -r .tentativa "$d/res2.json") $p2 $(jq -r .estado "$d/put2.json")"

# --- negativos: a reserva fica lancada, o snapshot pendente e o --retomar em reconciliar -----------------
neg() { # neg <rótulo> <descrição> <código esperado da marcação>
  check CA28 "$2: marcação recusada ($3), reserva lancada, snapshot pendente, retomada em reconciliar" "$3 lancada 12 pendente 12 reconciliar" \
    "$(d43_marca "$1" "${D43_ART:-}" "${D43_EXEC:-}") $(d43est "$1") $(d43_snap "$1") $(d43_retoma "$1")"
}
for var in ausente duplicado ilegivel sem-pai anterior truncado; do
  d43_lancada "n-$var" >/dev/null; d43_extrai "n-$var" "$var"
done
neg n-ausente "artefato ausente (nenhum candidato com o nonce)" 12
neg n-duplicado "dois candidatos com o nonce" 12
neg n-ilegivel "candidato ilegível na sessão" 12
neg n-sem-pai "sem retorno à sessão pai" 12
neg n-anterior "primeira mensagem anterior ao lancada" 12
neg n-truncado "artefato truncado" 12
d43_lancada n-sessao >/dev/null; d43_extrai n-sessao formato 5e55a110-0000-4000-8000-0000000000ff
neg n-sessao "outra sessão no ambiente" 12
d43_lancada n-fonte >/dev/null; d43_sessao "$tmp/d43-n-fonte/proj" "$(d43n n-fonte)" formato
CLAUDE_CODE_SESSION_ID=$SES28 python3 -I "$raiz/scripts/review-execution.py" extract --harness claude-code --nonce "$(d43n n-fonte)" \
  --dir "$tmp/d43-n-fonte/inexistente" --reserva "$(d43res n-fonte)" --saida-bruto "$tmp/d43-n-fonte/bruto" --saida-execucao "$tmp/d43-n-fonte/exec.json" >/dev/null 2>&1
d43_entrada n-fonte
neg n-fonte "fonte-indisponivel (leitura que falha)" 12
d43_lancada n-motivo >/dev/null; d43_extrai n-motivo formato
jq '.motivos += ["teto"]' "$tmp/d43-n-motivo/exec.json" >"$tmp/d43-n-motivo/e.json" && mv "$tmp/d43-n-motivo/e.json" "$tmp/d43-n-motivo/exec.json"; d43_entrada n-motivo
neg n-motivo "motivo fora da lista fechada" 12
d43_lancada n-bruto >/dev/null; d43_extrai n-bruto feliz
check CA28 "controle do negativo seguinte: a execução feliz tem bruto e status succeeded" '"succeeded" sim' "$(jq -c .status "$tmp/d43-n-bruto/exec.json") $([[ -f "$tmp/d43-n-bruto/bruto" ]] && echo sim)"
neg n-bruto "execução com bruto e status diferente de null" 12
d43_lancada n-nonce >/dev/null; d43_extrai n-nonce formato
D43_EXEC="$tmp/d43-p-sem-bloco/exec.json" neg n-nonce "execução de outro nonce (outra tentativa)" 3
D43_ART="$tmp/d43-n-nonce/proj/$SES28.jsonl" neg n-nonce "artefato diferente do da execução (SHA-256)" 12
cp "$(d43art n-nonce)" "$tmp/d43-n-nonce/copia.jsonl"; printf '\n' >>"$tmp/d43-n-nonce/copia.jsonl"
D43_ART="$tmp/d43-n-nonce/copia.jsonl" neg n-nonce "cópia do artefato com um byte a mais" 12
check CA28 "a reconciliação continua sendo a saída nesses casos (CA15)" "0 abandonada" \
  "$(rr store reconcile --custodia "$(d43c n-nonce)" --issue 900 --serie "$serie" --nonce "$(d43n n-nonce)" --motivo "teste CA28" >/dev/null 2>&1; echo $?) $(d43est n-nonce)"
d43_lancada n-uso >/dev/null; d43_extrai n-uso formato
check CA28 "--sem-bruto com --bruto, ou sem --entrada, é uso (2), sem efeito" "2 2 lancada" \
  "$(rr store reserve --custodia "$(d43c n-uso)" --issue 900 --serie "$serie" --nonce "$(d43n n-uso)" --marcar concluida --sem-bruto --bruto "$tmp/d43-n-uso/exec.json" --execucao "$tmp/d43-n-uso/exec.json" --artefato "$(d43art n-uso)" --entrada "$tmp/d43-n-uso/in.json" --classificacao "$tmp/d43-n-uso/class.json" >/dev/null 2>&1; echo $?) $(rr store reserve --custodia "$(d43c n-uso)" --issue 900 --serie "$serie" --nonce "$(d43n n-uso)" --marcar concluida --sem-bruto --execucao "$tmp/d43-n-uso/exec.json" --artefato "$(d43art n-uso)" --classificacao "$tmp/d43-n-uso/class.json" >/dev/null 2>&1; echo $?) $(d43est n-uso)"
check CA28 "nenhuma recusa deixou cópia do artefato na custódia" "0" \
  "$(for r in n-ausente n-duplicado n-ilegivel n-sem-pai n-anterior n-truncado n-sessao n-fonte n-motivo n-bruto n-nonce n-uso; do
       find "$(d43c "$r")" -name '*.artefato'; done | wc -l)"

# custódia adulterada depois da concluida: o put falha fechado (4) e a reserva fica aberta
d43_lancada n-adult >/dev/null; d43_extrai n-adult sem-bloco
a="$(find "$(d43c n-adult)" -name "$(d43n n-adult).artefato")"
check CA28 "custódia: a cópia do artefato fica com 0600 e o mesmo SHA-256 da execução" "0 600 sim" \
  "$(d43_marca n-adult) $(stat -c %a "$(find "$(d43c n-adult)" -name "$(d43n n-adult).artefato")") $([[ "$(sha "$(find "$(d43c n-adult)" -name "$(d43n n-adult).artefato")")" == "$(jq -r .dimensoes.custodia.valor.sha256_transcricao "$tmp/d43-n-adult/exec.json")" ]] && echo sim)"
a="$(find "$(d43c n-adult)" -name "$(d43n n-adult).artefato")"; chmod u+w "$a"; printf 'x' >>"$a"
check CA28 "cópia custodiada adulterada: o put sai com 4, a reserva fica concluida e o snapshot pendente" "4 concluida 12 pendente" \
  "$(d43_put n-adult) $(d43est n-adult) $(d43_snap n-adult)"
rm -f "$a"
check CA28 "cópia custodiada ausente: o put sai com 4" "4 concluida" "$(d43_put n-adult) $(d43est n-adult)"
d43_lancada n-reg >/dev/null; d43_extrai n-reg formato; d43_marca n-reg >/dev/null
r="$(find "$(d43c n-reg)" -name "$(d43n n-reg).execucao")"; chmod u+w "$r"; jq -c '.referencia.artefato_sha256="'"$(printf 'c%.0s' {1..64})"'"' "$r" >"$tmp/d43-n-reg/r" && cat "$tmp/d43-n-reg/r" >"$r"
check CA28 "referência D40 custodiada com outro SHA-256 do artefato: o put sai com 4 e nada é gravado" "4 concluida 0" \
  "$(d43_put n-reg) $(d43est n-reg) $(find "$(d43c n-reg)" -path '*local*' -name 'r001-*.json' | wc -l)"
d43_lancada int-b >/dev/null; d43_extrai int-b formato
rcI="$(REVIEW_RESULT_TESTE_INTERROMPER=reserva-apos-artefato d43_marca int-b)"
julgado "$tmp/d43-int-b/in.json" "$tmp/d43-int-b/b.json"
check CA28 "passagem sem bruto interrompida: concluir com bruto depois é recusado (3) e a reserva fica lancada" "6 3 lancada" \
  "$rcI $(rr store reserve --custodia "$(d43c int-b)" --issue 900 --serie "$serie" --nonce "$(d43n int-b)" --marcar concluida --bruto "$tmp/d43-int-b/b.json" >/dev/null 2>&1; echo $?) $(d43est int-b)"

# --- idempotência e recuperação ----------------------------------------------------------------------
d43_lancada idem >/dev/null; d43_extrai idem formato
check CA28 "idempotência: marcar duas vezes dá o mesmo estado" "0 0 concluida" "$(d43_marca idem) $(d43_marca idem) $(d43est idem)"
d43_put idem >/dev/null; s1="$(sha "$(d43_env idem)")"
check CA28 "idempotência: repetir o put dá o mesmo envelope e um só registro" "0 $s1 1 fechada" \
  "$(d43_put idem) $(sha "$(d43_env idem)") $(find "$(d43c idem)" -path '*local*' -name 'r001-*.json' | wc -l) $(d43est idem)"
check CA28 "outro conteúdo para a mesma tentativa: --marcar concluida com bruto sai com 3" "3" \
  "$(julgado "$tmp/d43-idem/in.json" "$tmp/d43-idem/b.json"; rr store reserve --custodia "$(d43c idem)" --issue 900 --serie "$serie" --nonce "$(d43n idem)" --marcar concluida --bruto "$tmp/d43-idem/b.json" >/dev/null 2>&1; echo $?)"
d43_lancada int-c >/dev/null; d43_extrai int-c dois-blocos
rcI="$(REVIEW_RESULT_TESTE_INTERROMPER=reserva-apos-artefato d43_marca int-c)"
check CA28 "interrupção na custódia do artefato: a reserva fica lancada e a repetição conclui" "6 lancada 0 concluida" \
  "$rcI $(d43est int-c) $(d43_marca int-c) $(d43est int-c)"
for ponto in concluida persistindo persistida; do
  d43_lancada "int-$ponto" >/dev/null; d43_extrai "int-$ponto" formato
  if [[ $ponto == concluida ]]; then rcI="$(REVIEW_RESULT_TESTE_INTERROMPER=reserva-apos-concluida d43_marca "int-$ponto")"
  else d43_marca "int-$ponto" >/dev/null; rcI="$(REVIEW_RESULT_TESTE_INTERROMPER=reserva-apos-$ponto d43_put "int-$ponto")"; fi
  check CA28 "interrupção em $ponto: a retomada manda refazer o put pela custódia, sem julgador nem extract" "6 $ponto 0 put 0 fechada malformado" \
    "$rcI $(d43est "int-$ponto") $(d43_retoma "int-$ponto") $(d43_put "int-$ponto") $(d43est "int-$ponto") $(jq -r .estado "$(d43_env "int-$ponto")")"
done

# --- sem autoridade: a tentativa sem bruto supera a anterior e nunca vira anterior válida --------------
base_gh; cadeia aut >/dev/null; ca="$(cat "$tmp/ca6-aut/custodia")"
g1="$(jq -c '[.pronto_revisao,.correcoes_total_issue,.correcoes_ciclo,.ciclo.id]' "$tmp/ca6-aut/gate.json")"
D43_MOTIVO=ci-pendente d43_lancada aut "$ca" >/dev/null; D43_MOTIVO=ci-pendente d43_extrai aut sem-bloco
check CA28 "sem autoridade: a tentativa sem bruto da rodada seguinte conclui e persiste" "0 0 malformado" \
  "$(D43_MOTIVO=ci-pendente d43_marca aut) $(d43_put aut) $(jq -r .estado "$(d43_env aut 1 r002)")"
d43_snap aut >/dev/null
d43_gate aut "$(find "$(cat "$tmp/d43-aut/snapdir")" -name 'r001-t001-*.json' | head -1)" "$tmp/ca6-aut/in.json"
check CA28 "sem autoridade: a decisão anterior legado fica superada e segue sem pronto (I1, P4)" "false false" \
  "$(echo "$g1" | jq -r '.[0]') $(jq -r '.pronto_revisao' "$tmp/d43-aut/gate.json")"
check CA28 "sem autoridade: o bloqueio da anterior é tentativa-superada ou rodada-superada" "sim" \
  "$(jq -r '.bloqueios|map(select(.=="tentativa-superada" or .=="rodada-superada"))|length>0|if . then "sim" else "nao" end' "$tmp/d43-aut/gate.json")"
rr store latest --custodia "$ca" --issue 900 --serie "$serie" >"$tmp/d43-aut/latest.json" 2>/dev/null
check CA28 "sem autoridade: o anterior válido continua a r1/t1; a tentativa sem bruto nunca é selecionada" '"valido" 1 1' \
  "$(jq -c .situacao "$tmp/d43-aut/latest.json") $(jq -r '"\(.rodada) \(.tentativa)"' "$tmp/d43-aut/latest.json")"
d43_gate aut "$(find "$(cat "$tmp/d43-aut/snapdir")" -name 'r002-t001-*.json' | head -1)" "$tmp/d43-aut/in.json"
check CA28 "sem autoridade: correções, ciclo e orçamento não mudam" "$(echo "$g1" | jq -c '.[1:]')" "$(jq -c '[.correcoes_total_issue,.correcoes_ciclo,.ciclo.id]' "$tmp/d43-aut/gate.json")"
for modo in concordancia sombra; do
  ri decide --gate "$tmp/d43-aut/gate.json" --gate-saida 0 --entrada "$tmp/d43-aut/in.json" --regra-atual pronto --put-saida 0 \
    --put-estado malformado --continuidade comprovada --modo "$modo" >"$tmp/d43-aut/dec-$modo.json" 2>/dev/null
done
check CA28 "sem autoridade: em concordancia nunca permite pronto-revisao, e em sombra nada é executado" "false false [] false" \
  "$(jq -r '.acao=="permitir-pronto-revisao"' "$tmp/d43-aut/dec-concordancia.json") $(jq -r .autoriza "$tmp/d43-aut/dec-concordancia.json") $(jq -c .efeitos_legado "$tmp/d43-aut/dec-sombra.json") $(jq -r .autoriza "$tmp/d43-aut/dec-sombra.json")"
check CA28 "esquema: o catálogo do gate continua igual ao golden" "sim" \
  "$(rr gate --catalogo | jq -cS . | cmp -s - <(jq -cS . "$fx/gate-catalogo.json") && echo sim)"

d="$tmp/ca6-pos"
check VINC "o gate real registra o SHA-256 canônico da entrada que avaliou" "$(esha "$d/in.json")" "$(jq -r .entrada_sha256 "$d/gate.json" 2>/dev/null)"
check CA6 "o gh falso só recebeu leituras (nenhum método de escrita, campo ou corpo enviado)" "0" \
  "$(grep -cE -- '(-X|--method)[ =]*(POST|PATCH|PUT|DELETE)|(^| )(-f|-F|--field|--raw-field|--input) ' "$gd/chamadas.log")"

echo
if ((failures == 0)); then echo "tudo certo: $total verificações"; else echo "$failures de $total verificações falharam"; fi
exit $((failures > 0))
