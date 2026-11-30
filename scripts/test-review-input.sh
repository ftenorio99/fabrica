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

echo
if ((failures == 0)); then echo "tudo certo: $total verificações"; else echo "$failures de $total verificações falharam"; fi
exit $((failures > 0))
