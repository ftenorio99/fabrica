#!/usr/bin/env bash
# Testes da coordenação do /fabrica:revisar por modo (SPEC-262, etapa 262.3: CA20 e CA23).
# - o arquivo do modo (`skills/revisar/modo-gate.txt`, entregue em `sombra`) e o leitor estrito;
# - o texto da skill e da `coordenacao.md` (desligado não chama o núcleo; sombra sem efeito;
#   concordância na ordem de D18; cenário obrigatório de revogação);
# - a janela da label de D18 (`review-input.py janela`) com um `gh` falso que registra as
#   escritas: revalidação, aplicação, verificação e compensação, inclusive a revogação da
#   aprovação depois do julgamento e da persistência;
# - a decisão da base com sobreposição (CA23).
# Tudo offline: `gh` falso (FABRICA_GH_BIN), repositório e custódia temporários. A execução do
# julgador é sintética (`sintetica:teste-coordenacao`): nada aqui prova conformidade nativa.
# Uso: bash scripts/test-revisar-coordenacao.sh
set -uo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
script="$raiz/scripts/review-input.py"
nucleo="$raiz/scripts/review-result.py"
fx="$raiz/scripts/fixtures/review-result"
skill="$raiz/skills/revisar/SKILL.md"
coord="$raiz/skills/revisar/coordenacao.md"
tmp="$(mktemp -d)"
trap 'chmod -R u+w "$tmp" 2>/dev/null; rm -rf "$tmp"' EXIT
chmod 700 "$tmp"

export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_AUTHOR_NAME=teste GIT_AUTHOR_EMAIL=teste@exemplo.invalid
export GIT_COMMITTER_NAME=teste GIT_COMMITTER_EMAIL=teste@exemplo.invalid
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE FABRICA_BASE_DRIFT_BIN

total=0 failures=0
check() { # check <CA> <descrição> <esperado> <obtido>
  total=$((total + 1))
  if [[ "$4" == "$3" ]]; then printf 'ok      %-5s %s\n' "$1" "$2"
  else failures=$((failures + 1)); printf 'FALHOU  %-5s %s\n        esperado: %s\n        obtido:   %s\n' "$1" "$2" "$3" "$4"; fi
}
rr() { python3 -I "$nucleo" "$@"; }
ri() { python3 -I "$script" "$@"; }
rc() { "$@" >"$tmp/out" 2>"$tmp/err"; echo $?; }
tem() { local t="$1" p; shift; for p in "$@"; do grep -qF -- "$p" <<<"$t" || { echo "falta: $p"; return; }; done; echo sim; }

echo "== CA20: arquivo do modo e leitor estrito"
check CA20 "modo-gate.txt entregue em sombra" "sombra" "$(cat "$raiz/skills/revisar/modo-gate.txt")"
check CA20 "o leitor devolve o modo do plugin" "0 sombra" "$(rc ri modo) $(cat "$tmp/out")"
for v in desligado sombra concordancia; do
  printf '%s\n' "$v" >"$tmp/m"; check CA20 "modo $v aceito" "0 $v" "$(rc ri modo --arquivo "$tmp/m") $(cat "$tmp/out")"
done
for caso in 'Concordancia\n' 'concordância\n' 'sombra\nconcordancia\n' ' sombra\n' 'sombra \n' '' 'ligado\n'; do
  printf "$caso" >"$tmp/m"
  check CA20 "modo inválido ($(printf %q "$caso")) sai com 7, sem modo (a skill trata como desligado)" "7 0" \
    "$(rc ri modo --arquivo "$tmp/m") $(wc -c <"$tmp/out" | tr -d ' ')"
done
check CA20 "modo-gate.txt ausente sai com 7" 7 "$(rc ri modo --arquivo "$tmp/nao-existe")"

echo "== CA20: texto da skill e da coordenação"
ts="$(cat "$skill")"; tc="$(cat "$coord" 2>/dev/null)"
check CA20 "o SKILL.md remete à coordenacao.md e ao modo-gate.txt" sim "$(tem "$ts" 'coordenacao.md' 'modo-gate.txt')"
check CA20 "desligado: a skill não chama o review-result.py" sim "$(tem "$tc" '**`desligado`:**' 'não chame o `review-result.py`')"
check CA20 "sombra: o legado decide label, orçamento e escalonamento sem consultar o núcleo" sim \
  "$(tem "$tc" '**`sombra`:**' 'sem consultar o núcleo' '**Núcleo (sombra):** indisponível' '**Gate (sombra):**')"
check CA20 "concordância: revalidação, aplicação, verificação e compensação, nesta ordem, pelo janela" sim \
  "$(tem "$tc" '**`concordancia`:**' 'review-input.py janela' 'revalidação imediatamente anterior' 'verificação imediatamente posterior' 'compensação')"
check CA20 "a ordem de D18 no texto: revalidação antes da aplicação, verificação depois e compensação por último" sim \
  "$(awk '/revalidação imediatamente anterior/{a=NR} /aplicação de `pronto-revisao`/{b=NR} /verificação imediatamente posterior/{c=NR} /compensação \(remove/{d=NR} END{print (a&&b&&c&&d&&a<=b&&b<=c&&c<=d)?"sim":"não"}' "$coord")"
check CA20 "cenário obrigatório de revogação: a aprovação da construção inicial não substitui a releitura" sim \
  "$(tem "$tc" 'não substitui a releitura' 'revogação')"
check CA20 "a concordância falha fechada e o modo inválido vira desligado" sim "$(tem "$tc" 'falha fechada' 'trate como `desligado`')"
check CA20 "o comentário fabrica:revisar traz o ponteiro e as linhas Pedido processado (CA22, D36)" sim \
  "$(tem "$tc" '**Review Result:**' 'review-input.py processado')"
check CA20 "o SKILL.md continua com o passo de conferir a base e o limite de duas rodadas (#91, #137)" sim \
  "$(tem "$ts" '### Conferir a base' 'No máximo **duas rodadas de correção**')"

# --- projeto, gh falso com escrita registrada e a cadeia real até o gate ----------------------------------------
gd="$tmp/gh"; mkdir -p "$gd" "$tmp/bin"
cat >"$tmp/bin/gh" <<'GH'
#!/usr/bin/env bash
d="$FAKE_GH_DIR"
echo "$*" >>"$d/chamadas.log"
metodo=GET
for x in "$@"; do [[ "$prev" == --method ]] && metodo="$x"; prev="$x"; done
if [[ "${1:-}" == pr && "${2:-}" == view ]]; then f="$d/pr-view.json"
elif [[ "${1:-}" == api ]]; then
  shift; rota=""
  for x in "$@"; do [[ "$x" == -* ]] || { rota="$x"; break; }; done
  if [[ $metodo != GET ]]; then
    [[ -f "$d/falhar-$metodo" ]] && exit 1
    echo "$metodo $rota" >>"$d/escritas.log"
    [[ -x "$d/apos-$metodo.sh" ]] && "$d/apos-$metodo.sh"
    echo '[]'; exit 0
  fi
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

serie="feat/900-issue-state-json"
origem="$tmp/origem.git"; git init -q --bare -b main "$origem"
p="$tmp/projeto"; git init -q -b main "$p"
(
  cd "$p" || exit 1
  mkdir -p scripts specs .github/workflows .fabrica
  seq 1 50 >scripts/issue-state.py
  printf 'sbx\n' >.fabrica/isolamento.txt
  printf '# README\n' >README.md
  printf '# SPEC-900\n\n## Critérios de aceite\n| ID | Critério | Verificação |\n|---|---|---|\n| CA1 | primeiro | unitário |\n| CA2 | segundo | unitário |\n| CA3 | terceiro | unitário |\n' >specs/SPEC-900.md
  printf 'on:\n  pull_request:\njobs: {}\n' >.github/workflows/ci.yml
  git add -A && git commit -qm base && git remote add origin "$origem" && git push -q origin main
  git checkout -qb "$serie" && echo v1 >>scripts/issue-state.py && git commit -qam h1
) >/dev/null 2>&1
H1="$(git -C "$p" rev-parse main)"; H2="$(git -C "$p" rev-parse "$serie")"
SPEC_COMMIT="$H1"; SPEC_BLOB="$(git -C "$p" rev-parse "$H2:specs/SPEC-900.md")"
ambiente="$tmp/ambiente.json"; jq '.ambiente_atual' "$fx/entrada-r1.json" >"$ambiente"
corpo_spec="<!-- fabrica:spec -->
**Commit:** \`$SPEC_COMMIT\`
**Blob:** \`$SPEC_BLOB\`"
TL_OK='[{"event":"labeled","id":1001,"created_at":"2026-11-20T12:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}}]'
TL_REV='[{"event":"labeled","id":1001,"created_at":"2026-11-20T12:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}},{"event":"unlabeled","id":1002,"created_at":"2026-11-20T13:00:00Z","actor":{"login":"aprovador"},"label":{"name":"spec-aprovada"}}]'
base_gh() {
  rm -f "$gd"/*.json "$gd"/*.log "$gd"/apos-*.sh "$gd"/falhar-*
  gh_set "$R" '{"id":123456,"full_name":"exemplo/projeto","visibility":"private","private":true}'
  gh_set "$R/issues/900" '{"labels":[{"name":"spec-aprovada"}]}'
  gh_set "$R/issues/900/timeline" "$TL_OK"
  gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo_spec" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b}]')"
  gh_set "$R/collaborators/aprovador/permission" '{"permission":"admin","role_name":"admin"}'
  gh_set "$R/issues/77/comments" '[]'
  gh_set "$R/pulls/77/reviews" '[]'
  gh_set "$R/pulls/77/comments" '[]'
  printf '{"number":77,"headRefOid":"%s"}' "$H2" >"$gd/pr-view.json"
  gh_set "$R/actions/runs?head_sha=$H2&per_page=100" "$(jq -n --arg h "$H2" '{"workflow_runs":[{"html_url":"https://github.com/exemplo/projeto/actions/runs/1","head_sha":$h,"status":"completed","conclusion":"success"}]}')"
}
sed -e "s/2\{40\}/$H2/g" -e "s/1\{40\}/$H2/g" -e "s/a\{40\}/$H1/g" -e "s/b\{40\}/$H1/g" "$fx/adr-0024-r1.json" >"$tmp/r1.json"
julgado() { # julgado <entrada> <saída>: a R1 da fixture, aprovando, julgada sobre a entrada montada
  jq -s '.[0] as $e | .[1] | .validade=null | .gate=null | .pr=$e.pr | .head=$e.head | .base=$e.base | .arvore=$e.arvore
    | .spec=($e.spec + {aprovada: $e.spec_aprovada}) | .veredito="aprovar" | .cas|=map(.estado="atendido") | .achados=[]' "$1" "$tmp/r1.json" >"$2"
}
execucao_sintetica() { # <nonce> <bruto>: saída sintética do extract, com custódia e sessão (D15, D40)
  jq -n --arg n "$1" --arg b "$(sha256sum "$2" | cut -d' ' -f1)" --arg a "$(printf '7%.0s' {1..64})" \
    '{kind:"review_execucao",version:1,harness:"claude-code",suporte:"nao-comprovado",nonce:$n,status:null,
      entrada_execucao:{fonte:"sintetica:teste-coordenacao",id:"exec-1",status:"succeeded"},
      dimensoes:{custodia:{valor:{sha256_transcricao:$a,sha256_bruto:$b},fonte:"sha256-do-arquivo",natureza:"sintetica",versao:null,origem:null},
                 sessao:{valor:"5e55a110-0000-4000-8000-000000000001",fonte:"sintetica",natureza:"sintetica",versao:null,origem:null}}}'
}
rodada() { # rodada <rótulo>: aprovação, julgamento e persistência pelas interfaces reais; imprime o gate
  local d="$tmp/r-$1" c n e; mkdir -m 700 "$d"; c="$(mktemp -d "$tmp/custodia-XXXXXX")"; echo "$c" >"$d/custodia"
  ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$c" --ambiente "$ambiente" --saida "$d/i0.json" >/dev/null 2>"$d/err" || { echo build0; return 1; }
  rr store reserve --custodia "$c" --entrada "$d/i0.json" >"$d/res.json" 2>>"$d/err" || { echo reserve; return 1; }
  n="$(jq -r .nonce "$d/res.json")"
  rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n" --marcar lancada >/dev/null 2>>"$d/err"
  julgado "$d/i0.json" "$d/bruto.json"; execucao_sintetica "$n" "$d/bruto.json" >"$d/exec.json"
  ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$c" --reserva "$n" --execucao "$d/exec.json" --ambiente "$ambiente" --saida "$d/in.json" >/dev/null 2>>"$d/err" || { echo build; return 1; }
  mkdir -m 700 "$d/hist"; rr classify --entrada "$d/in.json" --historico "$d/hist" --repo "$p" >"$d/class.json" 2>>"$d/err"
  rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n" --marcar concluida --bruto "$d/bruto.json" \
    --execucao "$d/exec.json" --entrada "$d/in.json" --classificacao "$d/class.json" --repo "$p" >/dev/null 2>>"$d/err" || { echo concluida; return 1; }
  rr store put --custodia "$c" --reserva "$n" --entrada "$d/in.json" --bruto "$d/bruto.json" --repo "$p" >"$d/put.json" 2>>"$d/err" || { echo put; return 1; }
  rr store snapshot --custodia "$c" --issue 900 --serie "$serie" --saida "$d/snap" >/dev/null 2>>"$d/err"
  e="$(find "$d/snap" -name 'r001-t001-*.json' | head -1)"; echo "$e" >"$d/env"
  rr gate --snapshot "$d/snap" --custodia "$c" --repo "$p" --resultado "$e" --entrada "$d/in.json" >"$d/gate.json" 2>>"$d/err"
  jq -c '[.pronto_revisao,.bloqueios]' "$d/gate.json"
}
janela() { # janela <rótulo> <modo> [extras]: a janela de D18 sobre a rodada; saída em r-<rótulo>/janela.json
  local d="$tmp/r-$1" m="$2"; shift 2; rm -rf "$d/jan"
  ri janela --modo "$m" --entrada "$d/in.json" --wt "$p" --custodia "$(cat "$d/custodia")" --resultado "$(cat "$d/env")" \
    --dir "$d/jan" --regra-atual pronto --continuidade comprovada "$@" >"$d/janela.json" 2>"$d/jerr"; echo $?
}
jj() { jq -r "$2" "$tmp/r-$1/janela.json"; }
escritas() { cat "$gd/escritas.log" 2>/dev/null | paste -sd'|'; }

echo "== CA20: janela da label (D18) em concordância, com o gh falso"
base_gh
check CA20 "rodada real: aprovação válida, julgamento persistido e gate pronto" '[true,[]]' "$(rodada pos)"
check CA20 "controle: concordância revalida, aplica pronto-revisao, verifica e fica aplicado" \
  "0 aplicado $H2 POST $R/issues/900/labels" "$(janela pos concordancia) $(jj pos .acao) $(jj pos .head_autorizado) $(escritas)"
check CA20 "a revalidação usou gate e decide sobre a mesma entrada (identidade canônica no gate revalidado)" sim \
  "$([[ "$(jq -r .entrada_sha256 "$tmp/r-pos/jan/gate-revalidado.json")" == "$(python3 -I -c 'import json,sys,hashlib;o=json.load(open(sys.argv[1]));print(hashlib.sha256((json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()).hexdigest())' "$tmp/r-pos/jan/entrada-revalidada.json")" ]] && echo sim)"
check CA20 "o comentário registra o head autorizado e o instante (a janela devolve os dois)" sim \
  "$([[ $(jj pos .instante) =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T ]] && [[ $(jj pos .head_autorizado) == "$H2" ]] && echo sim)"

echo "== CA20: cenário obrigatório de revogação depois do julgamento e da persistência"
base_gh
check CA20 "revogação 1/6, aprovação: a entrada inicial lê a aprovação válida (revogada false)" false "$(rodada rev >/dev/null; jq -c .aprovacao.revogada "$tmp/r-rev/in.json")"
check CA20 "revogação 2-3/6, julgamento e persistência: o put é válido e o gate da entrada inicial fica pronto" 'valido [true,[]]' \
  "$(jq -r .estado "$tmp/r-rev/put.json") $(jq -c '[.pronto_revisao,.bloqueios]' "$tmp/r-rev/gate.json")"
ri decide --modo concordancia --gate "$tmp/r-rev/gate.json" --gate-saida 0 --entrada "$tmp/r-rev/in.json" --regra-atual pronto \
  --put-saida 0 --continuidade comprovada --snapshot-estado ok >"$tmp/dec-ini.json" 2>/dev/null
check CA20 "sem releitura, a decisão sobre a entrada inicial autorizaria (por isso a releitura é obrigatória)" permitir-pronto-revisao "$(jq -r .acao "$tmp/dec-ini.json")"
gh_set "$R/issues/900/timeline" "$TL_REV"; gh_set "$R/issues/900" '{"labels":[]}'
check CA20 "revogação 4-6/6, revogação, releitura e bloqueio: a janela relê a aprovação, o gate dá spec-nao-aprovada e nada é aplicado" \
  "0 bloqueado true sim ''" \
  "$(janela rev concordancia) $(jj rev .acao) $(jq -c .aprovacao.revogada "$tmp/r-rev/jan/entrada-revalidada.json") $(jq -r '.bloqueios|index("spec-nao-aprovada")!=null' "$tmp/r-rev/jan/gate-revalidado.json" | sed 's/true/sim/') '$(escritas)'"
check CA20 "a decisão da releitura escala, sem autorizar, e o efeito pronto-revisao não sai" \
  'escalonar false ["aplicar-label:escalonado","comentar"]' "$(jj rev '.decisao.acao') $(jj rev '.decisao.autoriza') $(jq -c .decisao.efeitos_legado "$tmp/r-rev/janela.json")"
check CA20 "a revogação não exige label nova nem muda o spec_aprovada do julgamento (D20)" sim \
  "$(cmp -s <(jq -cS .spec_aprovada "$tmp/r-rev/in.json") <(jq -cS .spec_aprovada "$tmp/r-rev/jan/entrada-revalidada.json") && echo sim)"

echo "== CA20: divergência depois da label e compensação"
base_gh; rodada div1 >/dev/null
printf '#!/usr/bin/env bash\nprintf %%s %q >%q\n' '{"labels":[{"name":"spec-aprovada"},{"name":"pronto-revisao"},{"name":"escalonado"}]}' "$gd/$(arq "$R/issues/900").json" >"$gd/apos-POST.sh"; chmod +x "$gd/apos-POST.sh"
check CA20 "label impeditiva logo depois da aplicação: remove pronto-revisao e devolve o comentário a publicar" \
  "0 compensado label-escalonado true POST $R/issues/900/labels|DELETE $R/issues/900/labels/pronto-revisao [\"remover-label:pronto-revisao\",\"comentar\"]" \
  "$(janela div1 concordancia) $(jj div1 .acao) $(jj div1 '.verificacao|join(",")') $(jj div1 .compensacao.label_removida) $(escritas) $(jq -c .compensacao.efeitos "$tmp/r-div1/janela.json")"
base_gh; rodada div2 >/dev/null
printf '#!/usr/bin/env bash\nprintf %%s %q >%q\n' "$TL_REV" "$gd/$(arq "$R/issues/900/timeline").json" >"$gd/apos-POST.sh"; chmod +x "$gd/apos-POST.sh"
check CA20 "revogação logo depois da aplicação: compensa" "compensado sim" \
  "$(janela div2 concordancia >/dev/null; jj div2 .acao) $(jj div2 '.verificacao|index("aprovacao-revogada-ou-substituida")!=null' | sed 's/true/sim/')"
base_gh; rodada div3 >/dev/null
printf '#!/usr/bin/env bash\nprintf %%s %q >%q\n' '[{"id":9101,"created_at":"2030-01-01T00:00:00Z","updated_at":"2030-01-01T00:00:00Z","user":{"login":"autor"},"body":"pode ajustar o nome?"}]' "$gd/$(arq "$R/issues/77/comments").json" >"$gd/apos-POST.sh"; chmod +x "$gd/apos-POST.sh"
check CA20 "pedido novo logo depois da aplicação: compensa" "compensado pedido-novo" "$(janela div3 concordancia >/dev/null; jj div3 .acao) $(jj div3 '.verificacao|join(",")')"
base_gh; rodada div4 >/dev/null
printf '#!/usr/bin/env bash\nprintf %%s %q >%q\n' "{\"number\":77,\"headRefOid\":\"$H1\"}" "$gd/pr-view.json" >"$gd/apos-POST.sh"; chmod +x "$gd/apos-POST.sh"
check CA20 "head novo logo depois da aplicação: compensa" "compensado head-mudou" "$(janela div4 concordancia >/dev/null; jj div4 .acao) $(jj div4 '.verificacao|join(",")')"
base_gh; rodada div5 >/dev/null
printf '#!/usr/bin/env bash\nprintf %%s %q >%q\n' '{"labels":[{"name":"spec-aprovada"},{"name":"precisa-info"}]}' "$gd/$(arq "$R/issues/900").json" >"$gd/apos-POST.sh"; chmod +x "$gd/apos-POST.sh"; : >"$gd/falhar-DELETE"
check CA20 "compensação que falha (DELETE recusado) fica registrada como compensacao-falhou" "compensacao-falhou false" \
  "$(janela div5 concordancia >/dev/null; jj div5 .acao) $(jj div5 .compensacao.label_removida)"

echo "== CA20: bloqueios antes da aplicação e modos sem janela"
base_gh; rodada h1 >/dev/null; printf '{"number":77,"headRefOid":"%s"}' "$H1" >"$gd/pr-view.json"
check CA20 "head do PR relido diferente do avaliado: não aplica" "bloqueado head-relido-diferente-do-avaliado ''" "$(janela h1 concordancia >/dev/null; jj h1 .acao) $(jj h1 .motivo) '$(escritas)'"
base_gh; rodada f1 >/dev/null; : >"$gd/falhar-POST"
check CA20 "aplicação recusada pelo GitHub: bloqueado, sem verificação" "bloqueado aplicacao-falhou" "$(janela f1 concordancia >/dev/null; jj f1 .acao) $(jj f1 .motivo)"
base_gh; rodada p1 >/dev/null
check CA20 "regra atual que não concorda: não aplica, sem escrita" "bloqueado regra-atual-nao-concorda ''" \
  "$(janela p1 concordancia --regra-atual nao >/dev/null; jj p1 .acao) $(jj p1 .motivo) '$(escritas)'"
base_gh; rodada c1 >/dev/null
check CA20 "continuidade incerta: não aplica (D30), sem escrita" "bloqueado continuidade-incerta ''" \
  "$(janela c1 concordancia --continuidade incerta >/dev/null; jj c1 .acao) $(jj c1 .motivo) '$(escritas)'"
base_gh; rodada o1 >/dev/null
check CA20 "snapshot com ok-sem-ancora-previa na revalidação não autoriza (D39)" "bloqueado continuidade-inicial-sem-prova ''" \
  "$(anc="$(find "$(cat "$tmp/r-o1/custodia")" -name 'ancora-*' | head -1)"; chmod u+w "$anc"; jq -c 'del(.inicio)' "$anc" >"$anc.n" && mv "$anc.n" "$anc"; chmod 600 "$anc"; janela o1 concordancia >/dev/null; jj o1 .acao) $(jj o1 .motivo) '$(escritas)'"
base_gh; rodada s1 >/dev/null
check CA20 "sombra: sem janela, nenhuma leitura de revalidação e nenhuma escrita no GitHub" "0 sem-janela modo-sombra '' 0" \
  "$(: >"$gd/chamadas.log"; janela s1 sombra) $(jj s1 .acao) $(jj s1 .motivo) '$(escritas)' $(wc -l <"$gd/chamadas.log" | tr -d ' ')"
check CA20 "desligado: sem janela e sem chamada ao gh" "0 sem-janela modo-desligado 0" \
  "$(: >"$gd/chamadas.log"; janela s1 desligado) $(jj s1 .acao) $(jj s1 .motivo) $(wc -l <"$gd/chamadas.log" | tr -d ' ')"
ri decide --modo desligado --gate /nao-existe --gate-saida 0 --regra-atual pronto --put-saida 0 >"$tmp/dd.json" 2>/dev/null
check CA20 "desligado: o decide não aciona o núcleo (nao-chamar-o-nucleo, sem efeitos)" 'nao-chamar-o-nucleo []' "$(jq -r .acao "$tmp/dd.json") $(jq -c .efeitos_legado "$tmp/dd.json")"

echo "== CA22: linha Review Result do comentário fabrica:revisar"
d="$tmp/r-pos"; cpos="$(cat "$d/custodia")"
sha_env="$(python3 -I -c 'import json,sys,hashlib;o=json.load(open(sys.argv[1]));print(hashlib.sha256((json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()).hexdigest())' "$(cat "$d/env")")"
linha22="$(ri ponteiro --put "$d/put.json" --custodia "$cpos" --issue 900 --serie "$serie" 2>"$tmp/err")"
check CA22 "ponteiro: caminho local, SHA-256 canônico do envelope relido da custódia e a marca local" \
  "**Review Result:** local/r001-t001-$H2.json (sha256 $sha_env, local)" "$linha22"
gh_set "$R/issues/900/comments" "$(jq -n --arg b "$corpo_spec" --arg r "<!-- fabrica:revisar -->
$linha22" '[{"id":5001,"created_at":"2026-11-20T11:00:00Z","updated_at":"2026-11-20T11:00:00Z","user":{"login":"autor"},"body":$b},{"id":5002,"created_at":"2026-11-21T11:00:00Z","updated_at":"2026-11-21T11:00:00Z","user":{"login":"autor"},"body":$r}]')"
ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$cpos" --motivo-rodada correcao --ambiente "$ambiente" --saida "$tmp/in22.json" >/dev/null 2>&1
check CA22 "o build lê a linha produzida como ponteiro publicado" "[{\"caminho\":\"local/r001-t001-$H2.json\",\"sha256\":\"$sha_env\"}]" "$(jq -c .ponteiros_publicados "$tmp/in22.json")"
jq '.local="local/r001-t002-'"$H2"'.json"' "$d/put.json" >"$tmp/put-x.json"
check CA22 "ponteiro de um envelope que não está na custódia: fonte indisponível (7), sem linha" "7 0" \
  "$(rc ri ponteiro --put "$tmp/put-x.json" --custodia "$cpos" --issue 900 --serie "$serie") $(wc -c <"$tmp/out" | tr -d ' ')"
jq 'del(.local)' "$d/put.json" >"$tmp/put-y.json"
check CA22 "saída de put sem o envelope local: uso incorreto (2)" 2 "$(rc ri ponteiro --put "$tmp/put-y.json" --custodia "$cpos" --issue 900 --serie "$serie")"
jq '.publicado=true|del(.caminho)' "$d/put.json" >"$tmp/put-z.json"
check CA22 "publicado sem o caminho publicado: uso incorreto (2)" 2 "$(rc ri ponteiro --put "$tmp/put-z.json" --custodia "$cpos" --issue 900 --serie "$serie")"
base_gh

echo "== CA21: segunda rodada completa com os mesmos IDs (fixture de duas rodadas, offline)"
# As duas rodadas da fixture do ADR 0024, como o julgador as devolve (campos da coordenação em null).
jq '.validade=null|.gate=null|.conta_como_correcao=null|.medicao=null' "$fx/adr-0024-r1.json" >"$tmp/j21-1.json"
jq '.validade=null|.gate=null|.conta_como_correcao=null|.medicao=null' "$fx/adr-0024-r2.json" >"$tmp/j21-2.json"
check CA21 "a rodada 2 traz cada achado da rodada 1 com o mesmo ID e o estado atual" '["A1","resolvido"] ["A2","resolvido"] ["A3","aberto"]' \
  "$(jq -r --slurpfile r1 "$tmp/j21-1.json" '[.achados[]|select(.id as $i|$r1[0].achados|map(.id)|index($i))|[.id,.estado]|tojson]|join(" ")' "$tmp/j21-2.json")"
check CA21 "o validate (fase julgador) aceita a rodada 2 contra a anterior" 0 "$(rc rr validate --fase julgador --anterior "$tmp/j21-1.json" "$tmp/j21-2.json")"
jq '(.achados[]|select(.id=="A3")|.id)="A9"' "$tmp/j21-2.json" >"$tmp/j21-x.json"
check CA21 "renumerar um achado: o validate recusa (achado-id-alterado)" sim \
  "$(rc rr validate --fase julgador --anterior "$tmp/j21-1.json" "$tmp/j21-x.json" >/dev/null; grep -q achado-id-alterado "$tmp/out" "$tmp/err" && echo sim)"
jq 'del(.achados[]|select(.id=="A2"))' "$tmp/j21-2.json" >"$tmp/j21-y.json"
check CA21 "apagar um achado da rodada anterior: o validate recusa (achado-sumiu)" sim \
  "$(rc rr validate --fase julgador --anterior "$tmp/j21-1.json" "$tmp/j21-y.json" >/dev/null; grep -q achado-sumiu "$tmp/out" "$tmp/err" && echo sim)"
check CA21 "a projeção do render mostra os achados com ID, estado e SHA" sim \
  "$(rr render "$fx/adr-0024-r2.json" >"$tmp/r21.md" 2>/dev/null; for x in 'A1 \| bloqueante \| correcao \| resolvido' 'A3 \|' 'A4 \| importante \| correcao \| aberto'; do grep -qE "$x" "$tmp/r21.md" || { echo "falta $x"; exit; }; done; grep -q '222222222222' "$tmp/r21.md" && echo sim)"
check CA21 "o julgador lê o resultado anterior só para manter os IDs (instrução nos dois arquivos do revisor)" sim \
  "$(for f in "$raiz/agents/revisor.md" "$raiz/agy-agents/revisor.md"; do grep -qF "mesmo \`id\`" "$f" || { echo "falta em $f"; exit; }; done; echo sim)"

echo "== CA23: base com sobreposição"
bd() { ri base --modo "$1" --drift "$2" | jq -c '[.acao,.motivo_rodada,.conta_como_correcao,(.registro|length)]'; }
check CA23 "concordância, sobreposição: merge e rodada completa nova (motivo base), que não conta como correção" '["merge-e-nova-rodada-completa","base",false,0]' "$(bd concordancia 'sobreposicao 2 scripts/a.py')"
check CA23 "concordância, conflito: merge e rodada completa nova (motivo base); a contagem segue os fatos do diff" '["merge-e-nova-rodada-completa","base",null,0]' "$(bd concordancia 'conflito 1 scripts/a.py')"
check CA23 "concordância, em dia ou atrás sem sobreposição: libera sem rodada nova" '["liberar",null,null,0] ["liberar",null,null,0]' "$(bd concordancia em-dia) $(bd concordancia 'atras-sem-sobreposicao 3')"
check CA23 "sombra, sobreposição: vale a regra atual (merge sem rodada nova do revisor), e a divergência fica registrada" '["merge-sem-nova-rodada-do-revisor",null,null,1]' "$(bd sombra 'sobreposicao 2 scripts/a.py')"
check CA23 "sombra, em dia: regra atual, sem registro de divergência" '["liberar",null,null,0]' "$(bd sombra em-dia)"
check CA23 "base indeterminada: não libera, em nenhum modo com núcleo" '["nao-liberar",null,null,1] ["nao-liberar",null,null,1]' "$(bd concordancia indisponivel) $(bd sombra '')"
check CA23 "desligado: fluxo legado" '["fluxo-legado",null,null,0]' "$(bd desligado 'sobreposicao 2 x')"

echo "== CA22 e CA24: estados, esquema do julgador, manual, inventário e paridade"
te="$(cat "$raiz/skills/status/estados.md")"
check CA22 "estados.md descreve as linhas do núcleo sem estado novo nem label nova" sim \
  "$(tem "$te" 'linhas do núcleo de revisão' '**Review Result:** <caminho> (sha256 <hash>, local|publicado)' 'não há label nova' '**Pedido processado:**' '**Gate (sombra):**')"
check CA22 "nenhuma label nova no setup-labels.sh nem na tabela de labels" "" \
  "$(grep -iE 'review.?result|gate-sombra|nucleo' "$raiz/scripts/setup-labels.sh"; sed -n '/^## Labels/,/^## Estados/p' "$raiz/skills/status/estados.md" | grep -iE 'review result|sombra')"
check CA24 "o esquema do julgador é a tabela literal do ADR 0024 e o exemplo é o primeiro bloco do ADR" "" \
  "$(python3 -I - "$raiz" <<'PY'
import re, sys
r = sys.argv[1]
adr = open(f"{r}/docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md", encoding="utf-8").read()
esq = adr.split("## Esquema do Review Result v1\n", 1)[1].split("\n## Exemplos", 1)[0]
tab = [l for l in esq.splitlines() if l.startswith("|")]
md = open(f"{r}/skills/revisar/review-result-v1.md", encoding="utf-8").read()
if [l for l in md.splitlines() if l.startswith("|")] != tab:
    print("tabela difere do ADR")
bloco = re.findall(r"```json\n(.*?)\n```", adr, re.S)[0]
if open(f"{r}/skills/revisar/review-result-v1-exemplo.json", encoding="utf-8").read() != bloco + "\n":
    print("exemplo difere do ADR")
PY
)"
check CA24 "o exemplo do esquema passa no validate (fase coordenação, como no ADR)" 0 "$(rc rr validate --fase coordenacao "$raiz/skills/revisar/review-result-v1-exemplo.json")"
check CA24 "o revisor e a coordenação apontam o esquema distribuído, não o ADR" sim \
  "$(r1="$(tem "$(cat "$raiz/agents/revisor.md")" 'review-result-v1.md')"; r2="$(tem "$tc" '<diretório base desta skill>/review-result-v1.md')"; r3="$(grep -c 'docs/adr/0024' "$raiz/agents/revisor.md" "$coord" | grep -v ':0$')"; [[ $r1 == sim && $r2 == sim && -z $r3 ]] && echo sim || echo "$r1 $r2 $r3")"
check CA24 "guia novo, índice do manual e guia de revisão remetem ao Review Result" sim \
  "$([[ -f "$raiz/docs/guias/review-result.md" ]] && grep -q 'guias/review-result.md' "$raiz/docs/README.md" && grep -q '(review-result.md)' "$raiz/docs/guias/revisar-pr.md" && echo sim)"
check CA24 "o guia novo descreve os três modos e o modo entregue" sim \
  "$(tem "$(cat "$raiz/docs/guias/review-result.md")" '`desligado`' '`sombra` (o modo entregue)' '`concordancia`' 'janela da label')"
check CA24 "AGENTS.md cita os scripts e os testes novos" sim \
  "$(tem "$(cat "$raiz/AGENTS.md")" 'review-input.py' 'test-review-input.sh' 'review-execution.py' 'test-review-execution.sh' 'test-revisar-coordenacao.sh' 'modo-gate.txt' 'test-review-gate-properties.py')"
check CA24 "o CI do repositório roda o teste novo (glob scripts/test-*.sh sem exclusão dele)" sim \
  "$(grep -q 'for f in scripts/test-\*.sh' "$raiz/.github/workflows/ci.yml" && ! grep -q 'test-revisar-coordenacao' "$raiz/.github/workflows/ci.yml" && echo sim)"
check CA24 "inventário do Codex: os arquivos novos do revisar e os três scripts do núcleo" "" \
  "$(for f in skills/revisar/coordenacao.md skills/revisar/modo-gate.txt skills/revisar/review-result-v1.md skills/revisar/review-result-v1-exemplo.json scripts/review-input.py scripts/review-result.py scripts/review-execution.py docs/guias/review-result.md; do jq -e --arg f "$f" '.files|index($f)' "$raiz/codex/resources.json" >/dev/null || echo "falta $f"; done)"
check CA24 "inventário do Codex: o review-input.py depende do núcleo e do modo-gate.txt" '["scripts/review-result.py","skills/revisar/modo-gate.txt"]' \
  "$(jq -c '.dependencies["scripts/review-input.py"]' "$raiz/codex/resources.json")"
check CA24 "paridade: os harnesses da coordenação são os do extract, e o Codex é recusado" sim \
  "$(python3 -I -c 'import re,sys;s=open(sys.argv[1]).read();print("sim" if re.search(r"HARNESSES = \(\"claude-code\", \"opencode\", \"antigravity\"\)",s) else "não")' "$raiz/scripts/review-execution.py" | grep -q sim && tem "$tc" '<claude-code|opencode|antigravity>' 'No Codex, o `extract` recusa o harness')"
check CA24 "paridade: o OpenCode lê o revisor e as skills do próprio repositório (sem cópia a manter)" sim \
  "$(grep -q 'join(root, "agents", "revisor.md")' "$raiz/opencode/server.ts" && grep -q 'join(root, "skills", folder, "SKILL.md")' "$raiz/opencode/server.ts" && echo sim)"
check CA24 "versão do plugin inalterada nesta etapa (reservada ao portão de publicação)" 0.70.0 "$(jq -r .version "$raiz/.claude-plugin/plugin.json")"

echo
echo "$((total - failures))/$total verificações passaram"
[[ $failures -eq 0 ]]
