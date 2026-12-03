#!/usr/bin/env bash
# Testes da coordenação do /fabrica:revisar por modo (SPEC-262, etapa 262.3: CA20 e CA23; C262-03).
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
  printf 'test:\n\t@true\n' >Makefile
  printf '# SPEC-900\n\n## Critérios de aceite\n| ID | Critério | Verificação |\n|---|---|---|\n| CA1 | primeiro | unitário |\n| CA2 | segundo | unitário |\n| CA3 | terceiro | leitura |\n' >specs/SPEC-900.md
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
  gh_set "$R/pulls/77" "$(jq -n --arg sha "$H2" --arg ref "$serie" '{number:77,state:"open",head:{sha:$sha,ref:$ref,repo:{id:123456}},base:{ref:"main",repo:{id:123456}}}')"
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
SESD=5e55a110-0000-4000-8000-0000000000dc
export CLAUDE_CONFIG_DIR="$tmp/claude-cfg" CLAUDE_CODE_SESSION_ID="$SESD" FABRICA_HARNESS=claude-code
mkdir -p "$CLAUDE_CONFIG_DIR/projects/-proj-doc/$SESD/subagents"
printf '%s\n' "{\"type\":\"session-owner\",\"sessionId\":\"$SESD\"}" >"$CLAUDE_CONFIG_DIR/projects/-proj-doc/$SESD.jsonl"
julgado_seguinte() { # julgado_seguinte <entrada> <envelope anterior> <julgamento anterior> <classify> <saída>: a rodada
  # completa seguinte, sobre o mesmo head: evidências novas e as anteriores como o classify as classifica. As
  # evidências do julgamento novo ganham IDs depois do maior ID da rodada anterior (na 3ª rodada em diante, os IDs
  # frescos da fixture não estão entre os da anterior, que já foram renumerados)
  jq --slurpfile e "$1" --slurpfile a "$2" --slurpfile c "$4" '($a[0].resultado) as $r | $e[0] as $e
    | ($r.evidencias|map(.id|ltrimstr("E")|tonumber)|max) as $n | (.evidencias|map(.id)) as $novos
    | (reduce range(0; $novos|length) as $i ({}; .[$novos[$i]] = "E\($i + 1 + $n)")) as $m
    | .rodada=$e.rodada | .head_anterior=$e.head_anterior | .resultado_anterior={rodada:$r.rodada, head:$r.head}
    | .intervalo="\($r.head)..\($e.head)" | .evidencias|=map(.id=$m[.id] | .reaproveitada_de=null) | .cas|=map(.evidencias|=map($m[.]))
    | .evidencias_invalidadas=[$c[0].evidencias[]|select(.classe=="invalidada")|{id,regras}]
    | .evidencias_nao_reutilizadas=[$c[0].evidencias[]|select(.classe=="reutilizavel")|{id,motivo:"rodada-completa"}]' "$3" >"$5"
}
revisor_sintetico() { # revisor_sintetico <nonce> <agente> <variante: feliz|sem-bloco|sem-pai>: grava a chamada do revisor na sessão
  julgado "$T/entrada-julgador.json" "$T/julgado-original.json"
  jq --slurpfile fontes "$T/fontes.json" '(.evidencias[] | select(.id=="E1").exit_code)=0 |
      (.evidencias[] | select(.id=="E5").local)="README.md:1" |
      (.evidencias[] | select(.id=="E5").trecho)="# README" |
      if ($fontes[0].CA1[0].evidencia // null) != null
        then .evidencias += [$fontes[0].CA1[0].evidencia]
        | .cas[0].verificacao="manual" | .cas[0].evidencias=["E7"]
        else . end' \
      "$T/julgado-original.json" >"$T/julgado.json"
  if [[ -n "$ANTERIOR" ]]; then
    python3 -I "$nucleo" store get --issue "$ISSUE" --serie "$SERIE" --custodia "$CUSTODIA" ${REMOTO:+--remoto "$REMOTO"} --destino "$T/hist-revisor" >/dev/null
    python3 -I "$nucleo" classify --entrada "$T/entrada-julgador.json" --historico "$T/hist-revisor" --repo "$PWD" >"$T/class-revisor.json"
    julgado_seguinte "$T/entrada-julgador.json" "$ANTERIOR" "$T/julgado.json" "$T/class-revisor.json" "$T/julgado2.json" && mv "$T/julgado2.json" "$T/julgado.json"
  fi
  if [[ -n "${MUTACAO_RESULTADO:-}" ]]; then
    jq "$MUTACAO_RESULTADO" "$T/julgado.json" >"$T/julgado-mutacao.json"
    mv "$T/julgado-mutacao.json" "$T/julgado.json"
  fi
  python3 -I - "$CLAUDE_CONFIG_DIR/projects/-proj-doc" "$SESD" "$1" "$2" "$3" "$T/julgado.json" "$INPUT_SHA" \
    "${CAMINHO_ENTREGUE:-$T/entrada-julgador.json}" "$T/fontes.json" "${BASH_IS_ERROR:-false}" <<'PY'
import json, sys
base, ses, nonce, ag, var, jul, entrada_sha, entrada_path, fontes_path, is_error = sys.argv[1:11]
retorno_bash = {"type": "tool_result", "tool_use_id": "cmd-" + ag, "content": "ok"}
if is_error != "ausente":
    retorno_bash["is_error"] = json.loads(is_error)
t = lambda n: f"2099-01-01T00:00:{n:02d}.000Z"
def L(tipo, n, **k):
    return dict({"type": tipo, "sessionId": ses, "agentId": ag, "timestamp": t(n), "version": "2.1.332"}, **k)
bloco = "```json\n" + json.dumps(json.load(open(jul)), ensure_ascii=False) + "\n```\n"
final = "Sem bloco." if var != "feliz" else "Resumo.\n\n" + bloco
linhas = [L("user", 1, message={"role": "user", "content": ("Revise. nonce=" + nonce + "\nreview_input_sha256=" + entrada_sha
                                              + "\nreview_input_path=" + entrada_path + "\nreview_sources_path=" + fontes_path)}),
          {"type": "data-flow-records", "sessionId": ses, "agentId": ag},
          L("assistant", 2, message={"id": "tool-" + ag, "content": [
              {"type": "tool_use", "name": "Bash", "id": "cmd-" + ag, "input": {"command": "make test"}}],
              "stop_reason": "tool_use", "model": "claude-sint"}),
          L("user", 3, message={"content": [retorno_bash]}),
          L("assistant", 4, message={"id": "m-" + ag, "role": "assistant", "model": "claude-sint", "stop_reason": "end_turn",
                                     "content": [{"type": "text", "text": final}]})]
open(f"{base}/{ses}/subagents/agent-{ag}.jsonl", "w").write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in linhas))
if var != "sem-pai":
    with open(f"{base}/{ses}.jsonl", "a") as f:
        f.write(json.dumps({"type": "user", "sessionId": ses, "timestamp": t(9), "version": "2.1.332",
                            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t-" + ag, "content": "ok"}]},
                            "toolUseResult": {"agentId": ag, "status": "completed"}}) + "\n")
PY
}
escrever_fontes() {
  printf '%s\n' '{"CA1":[{"tipo":"executar","argv":["make","test"],"caminhos":["Makefile"]}],"CA2":[{"tipo":"executar","argv":["make","test"],"caminhos":["Makefile"]}],"CA3":[{"tipo":"leitura","caminho":"README.md"}]}' >"$1"
}
rodada() { # Com prova de formato nativo em fixture; só o gh falso recebe ações de label.
  local d="$tmp/r-$1" c n e INPUT_SHA ANTERIOR="" T agente
  mkdir -m 700 "$d"; c="$(mktemp -d "$tmp/custodia-XXXXXX")"; echo "$c" >"$d/custodia"
  T="$d"; agente="jan-$1"
  escrever_fontes "$d/fontes.json"
  (
    set -e
    ri build --issue 900 --wt "$p" --repo exemplo/projeto --pr 77 --custodia "$c" --ambiente "$ambiente" --saida "$d/i0.json" >/dev/null
    ri preflight --entrada "$d/i0.json" --fontes "$d/fontes.json" --wt "$p" --harness claude-code --saida "$d/preparado.json" >/dev/null
    rr store reserve --custodia "$c" --entrada "$d/preparado.json" --repo "$p" >"$d/res.json"
    n="$(jq -r .nonce "$d/res.json")"
    ri vincular --entrada "$d/preparado.json" --wt "$p" --fontes "$d/fontes.json" --reserva "$n" --custodia "$c" \
      --saida "$d/entrada-julgador.json" >"$d/vinculo.json"
    INPUT_SHA="$(jq -r .entrada_sha256 "$d/vinculo.json")"
    rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n" --marcar lancada --repo "$p" \
      --entrada "$d/entrada-julgador.json" >/dev/null
    revisor_sintetico "$n" "$agente" feliz
    python3 -I "$raiz/scripts/review-execution.py" extract --harness claude-code --nonce "$n" --dir "$CLAUDE_CONFIG_DIR/projects/-proj-doc/$SESD" \
      --reserva "$(jq -r .arquivo "$d/res.json")" --entrada "$d/entrada-julgador.json" --fontes "$d/fontes.json" \
      --natureza nativa-observada --saida-bruto "$d/bruto.json" --saida-execucao "$d/exec.json"
    ri finalizar --entrada "$d/entrada-julgador.json" --wt "$p" --reserva "$n" --custodia "$c" --execucao "$d/exec.json" --saida "$d/in.json"
    mkdir -m 700 "$d/hist"; rr classify --entrada "$d/in.json" --historico "$d/hist" --repo "$p" >"$d/class.json"
    rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n" --marcar concluida --bruto "$d/bruto.json" \
      --execucao "$d/exec.json" --entrada "$d/in.json" --classificacao "$d/class.json" --repo "$p" >/dev/null
    if [[ ${TESTA_TRANSICAO_INVALIDA:-0} == 1 ]]; then
      previa="$(find "$c" -name "$n.entrada-previa")"
      mv "$previa" "$d/previa-original"
      find "$c" -type f -print0 | sort -z | xargs -0 sha256sum >"$d/custodia-antes"
      rc=0
      rr store reserve --custodia "$c" --issue 900 --serie "$serie" --nonce "$n" --marcar lancada \
        --repo "$p" --entrada "$d/entrada-julgador.json" 2>"$d/invalid.stderr" || rc=$?
      find "$c" -type f -print0 | sort -z | xargs -0 sha256sum >"$d/custodia-depois"
      printf '%s %s %s\n' "$rc" "$(jq -r .estado "$(jq -r .arquivo "$d/res.json")")" \
        "$(cmp -s "$d/custodia-antes" "$d/custodia-depois" && echo intacta || echo mudou)" >"$d/transicao"
      mv "$d/previa-original" "$previa"
    fi
    rr store put --custodia "$c" --reserva "$n" --entrada "$d/in.json" --repo "$p" >"$d/put.json"
    rr store snapshot --custodia "$c" --issue 900 --serie "$serie" --saida "$d/snap" >/dev/null
    e="$d/snap/$(basename "$(jq -r .local "$d/put.json")")"; echo "$e" >"$d/env"
    rr gate --snapshot "$d/snap" --custodia "$c" --repo "$p" --resultado "$e" --entrada "$d/in.json" >"$d/gate.json"
    jq -c '[.pronto_revisao,.bloqueios]' "$d/gate.json"
  ) 2>"$d/err"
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
check CA20 "rodada real: aprovação válida, julgamento persistido e gate pronto" '[true,[]]' "$(TESTA_TRANSICAO_INVALIDA=1 rodada pos)"
check CA4 "RR-4 concluida → lancada recusa antes de qualquer escrita na custódia" '3 concluida intacta' \
  "$(cat "$tmp/r-pos/transicao")"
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

echo "== C262-03: os comandos do próprio coordenacao.md, executados em R1, R2, na tentativa sem bruto e num negativo da D43"
# Os blocos `bash` do "Fluxo de uma rodada" saem do documento como estão; só o primeiro (os valores a
# preencher) é trocado pelos valores do teste. O revisor é sintético: grava uma sessão no formato do
# Claude Code (valores inventados) com o julgamento da fixture. Nada aqui prova conformidade nativa.
blocos="$tmp/blocos"; mkdir -m 700 "$blocos"
python3 -I - "$coord" "$blocos" <<'PY'
import re, sys
s = open(sys.argv[1], encoding="utf-8").read()
partes = {"fluxo": s.split("## Fluxo de uma rodada com o núcleo", 1)[1].split("\n## ", 1)[0],
          "janela": s.split("## Janela da label", 1)[1].split("\n## ", 1)[0]}
for nome, texto in partes.items():
    for i, m in enumerate(re.finditer(r"^( *)```bash\n(.*?)^\1```", texto, re.M | re.S)):
        ind = len(m.group(1))
        corpo = "".join(l[ind:] if l[:ind].strip() == "" else l for l in m.group(2).splitlines(True))
        open(f"{sys.argv[2]}/{nome}-{i:02d}.sh", "w", encoding="utf-8").write(corpo)
# comandos em código inline fora dos blocos: a tabela de falhas, o ponteiro e o render
inline = re.findall(r"`(python3 <diretório base desta skill>/\.\./\.\./scripts/review-(?:input|result)\.py (?:decide|ponteiro|render)[^`]*)`", s)
open(f"{sys.argv[2]}/inline.txt", "w", encoding="utf-8").write("\n".join(inline) + "\n")
PY
nb="$(ls "$blocos"/fluxo-*.sh | wc -l | tr -d ' ')"
check C262-03 "o fluxo tem os 9 blocos (valores, preparação e os passos 1, 2, 3, 5, 6, 7 e 8) e a janela, 1" "9 1" "$nb $(ls "$blocos"/janela-*.sh | wc -l | tr -d ' ')"
check C262-03 "nenhum comando com reticências ou marcador a preencher fora do bloco de valores (salvo o diretório base)" "" \
  "$(sed 's|<diretório base desta skill>||g' "$blocos"/fluxo-0[1-9].sh | grep -nE '…|\.\.\.|<[a-zà-ú]')"
check C262-03 "todo python3 chama o script do núcleo pelo caminho literal do diretório base (formato do gerador do Codex)" "" \
  "$(grep -hoE 'python3 (<diretório base desta skill>[^ ]*|[^ ]+)' "$blocos"/*.sh "$blocos/inline.txt" | grep -vE '^python3 <diretório base desta skill>/\.\./\.\./scripts/review-(input|result|execution)\.py$' | sort -u)"
check C262-03 "os blocos são shell válido (bash -n)" 0 "$(cat "$blocos"/fluxo-0[1-9].sh "$blocos"/janela-*.sh | sed 's/<comprovada|incerta>/comprovada/' | bash -n 2>&1; echo $?)"
check C262-03 "toda variável usada é definida antes (valores, preparação ou passo anterior) ou é do ambiente" "" \
  "$(python3 -I - "$blocos" <<'PY'
import glob, re, sys
definidas = {"HOME", "PWD", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR"}
falta = []
for f in sorted(glob.glob(f"{sys.argv[1]}/fluxo-*.sh")) + sorted(glob.glob(f"{sys.argv[1]}/janela-*.sh")):
    t = open(f, encoding="utf-8").read()
    for v in re.findall(r"\$\{?([A-Z_][A-Z0-9_]*)", t):
        if v not in definidas and not re.search(rf"(^|[\s;]){v}=", t):
            falta.append(f"{f.rsplit('/', 1)[1]}:{v}")
    definidas |= set(re.findall(r"(?:^|[\s;])([A-Z_][A-Z0-9_]*)=", t))
print(" ".join(sorted(set(falta))))
PY
)"
check C262-03 "toda marcação da reserva traz --issue, --serie, --nonce e --custodia" "" \
  "$(tr -d '\\\n' <"$blocos/fluxo-04.sh" | cat - "$blocos/fluxo-05.sh" | tr -d '\\\n' | grep -oE 'store reserve --marcar[^>]*' | while read -r l; do for o in --issue --serie --nonce --custodia; do grep -q -- "$o" <<<"$l" || echo "falta $o"; done; done)"
check C262-03 "o gate traz --snapshot, --custodia, --resultado, --entrada e --repo" "" \
  "$(tr -d '\\\n' <"$blocos/fluxo-07.sh" | grep -oE ' gate .*' | { read -r l; for o in --snapshot --custodia --resultado --entrada --repo; do grep -q -- "$o" <<<"$l" || echo "falta $o"; done; })"
check C262-03 "o classify lê o histórico exportado pelo store get (não a pasta do snapshot)" sim \
  "$(grep -q 'store get .*--destino "$T/hist"' "$blocos/fluxo-05.sh" && grep -q 'classify --entrada "$T/in.json" --historico "$T/hist"' "$blocos/fluxo-05.sh" && echo sim)"
check C262-03 "a tabela de falhas: cada decide traz --modo, --gate, --regra-atual e --put-saida" "6 0" \
  "$(grep -c ' decide ' "$blocos/inline.txt") $(grep ' decide ' "$blocos/inline.txt" | while read -r l; do for o in --modo --gate --regra-atual --put-saida; do grep -q -- "$o" <<<"$l" || echo "falta $o"; done; done | wc -l | tr -d ' ')"

# --- execução dos blocos ---------------------------------------------------------------------------------
roda_doc() { # roda_doc <rótulo> <MOTIVO> <agente> <variante>: os blocos do documento em sequência; imprime o código
  # (TROCA_04 e TROCA_06, opcionais: uma expressão do sed aplicada ao bloco do passo 3 ou do passo 6)
  local d="$tmp/doc-$1" b; mkdir -m 700 "$d"
  escrever_fontes "$d/fontes.json"
  if [[ ${FONTE_MANUAL:-0} == 1 ]]; then
    jq --arg h "${HEAD_ORIGEM_MANUAL:-$H2}" --arg b "$H1" '.CA1=[{tipo:"observacao",evidencia:{
      id:"E7",tipo:"usuario",natureza:"comportamento",head:$h,base_sha:$b,escopo:["scripts/issue-state.py"],
      escopo_completo:true,motivo_escopo:"verificação manual de fixture",produzida_por:"usuario",
      reaproveitada_de:null,comando:"verifica-exemplo",saida:"observação do caso"}}]' \
      "$d/fontes.json" >"$d/fontes-manual.json" && mv "$d/fontes-manual.json" "$d/fontes.json"
  fi
  if [[ ${SEM_FONTE:-0} == 1 ]]; then
    jq 'del(.CA1)' "$d/fontes.json" >"$d/fontes-ausente.json" && mv "$d/fontes-ausente.json" "$d/fontes.json"
  fi
  {
    printf 'set -e; export TMPDIR=%q\n' "$tmp"
    printf 'trap %q EXIT\n' "declare -p T NONCE RESERVA SERIE CUSTODIA MODO PAI ISSUE PR REPO REGRA ANTERIOR REMOTO ORIGEM POLITICA PUBLICACAO INPUT_SHA 2>/dev/null >$d/vars || :"
    printf 'cd %q || exit 90\n' "$p"
    printf 'ISSUE=900; PR=77; REPO=exemplo/projeto; MOTIVO=%q; REGRA=pronto; FONTES_ORIGEM=%q\n' "$2" "$d/fontes.json"
    for b in "$blocos"/fluxo-0[1-9].sh; do
      grep -q 'extract --harness' "$b" && printf '%s\nrevisor_sintetico "$NONCE" %q %q || exit 91\n' "${GANCHO_REVISOR:-:}" "$3" "$4"
      if [[ "$b" == */fluxo-04.sh && -n "${TROCA_04:-}" ]]; then base_real "$b" | sed "$TROCA_04"
      elif [[ "$b" == */fluxo-05.sh && -n "${TROCA_05:-}" ]]; then base_real "$b" | sed "$TROCA_05"
      elif [[ "$b" == */fluxo-06.sh && -n "${TROCA_06:-}" ]]; then base_real "$b" | sed "$TROCA_06"
      else base_real "$b"; fi
    done
  } >"$d/run.sh"
  ( source "$d/run.sh" ) >"$d/out" 2>"$d/err"; echo $?
}
base_real() { sed "s|<diretório base desta skill>|$raiz/skills/revisar|g" "$@"; }
dv() { ( cd "$p" && source "$tmp/doc-$1/vars" && eval "$(base_real <<<"$2")" ) 2>/dev/null; }  # dv <rótulo> <expressão>: na worktree, com as variáveis da rodada
base_gh
check C262-03 "R1 (primeira rodada): todos os blocos do documento saem com 0" 0 "$(roda_doc r1 '' a1 feliz)"
check C262-03 "R1: extract real succeeded, put válido na r1/t1, snapshot ok e gate pronto, decide em sombra só registra" \
  '"succeeded" valido 1 1 ok [true,[]] [] false' \
  "$(dv r1 'echo "$(jq -c .status "$T/exec.json") $(jq -r .estado "$T/put.json") $(jq -r "[.rodada,.tentativa]|map(tostring)|join(\" \")" "$T/res.json") $(jq -r .estado "$T/snap1.json") $(jq -c "[.pronto_revisao,.bloqueios]" "$T/gate.json") $(jq -c .efeitos_legado "$T/dec.json") $(jq -c .autoriza "$T/dec.json")"')"
check CA18 "L2: R1, sem configuração de publicação em origin/main: REMOTO vazio, put local e nada na fabrica-revisoes do origin" "'' false 0" \
  "'$(dv r1 'echo "$REMOTO"')' $(dv r1 'jq -r .publicado "$T/put.json"') $(git --git-dir "$origem" rev-list --count fabrica-revisoes 2>/dev/null || echo 0)"
check C262-03 "R1: o arquivo da saída do reserve é a reserva na custódia do clone, e ANTERIOR fica vazio" "sim ''" \
  "$(dv r1 '[[ "$RESERVA" == "$CUSTODIA"/fabrica/revisoes/issue-900/*/reservas/"$NONCE".json && -f "$RESERVA" ]] && echo sim') '$(dv r1 'echo "$ANTERIOR"')'"
check C262-03 "R2 (segunda rodada, ci-pendente): todos os blocos saem com 0" 0 "$(roda_doc r2 ci-pendente a2 feliz)"
check C262-03 "R2: put válido na r2/t1, o classify viu a R1 pelo store get, snapshot ok e gate pronto" \
  'valido 2 1 1 ok [true,[]]' \
  "$(dv r2 'echo "$(jq -r .estado "$T/put.json") $(jq -r "[.rodada,.tentativa]|map(tostring)|join(\" \")" "$T/res.json") $(jq ".tentativas|length" "$T/class.json") $(jq -r .estado "$T/snap1.json") $(jq -c "[.pronto_revisao,.bloqueios]" "$T/gate.json")"')"
check C262-03 "R2: ANTERIOR é o envelope válido da R1 no snapshot do passo 1" "sim" \
  "$(dv r2 '[[ -f "$ANTERIOR" && "$(jq -r "[.rodada,.estado]|map(tostring)|join(\" \")" "$ANTERIOR")" == "1 valido" ]] && echo sim')"
check C262-03 "R2: com duas chamadas na sessão, o extract escolhe a do nonce (unicidade 1)" '1' "$(dv r2 'jq -c .dimensoes.unicidade.valor.subagentes "$T/exec.json"')"
pont="$(grep ' ponteiro ' "$blocos/inline.txt")"; rend="$(grep ' render ' "$blocos/inline.txt" | head -1)"
check C262-03 "R2: o comando do ponteiro do documento imprime a linha Review Result da r2" sim \
  "$(dv r2 "$pont" | grep -qE '^\*\*Review Result:\*\* local/r002-t001-[0-9a-f]{40}\.json \(sha256 [0-9a-f]{64}, local\)$' && echo sim)"
check C262-03 "R2: o comando do render do documento sai com 0 e projeta a rodada" sim "$(dv r2 "$rend" | grep -q 'r002\|Rodada\|rodada' && echo sim)"
jan="$(sed 's/<comprovada|incerta>/comprovada/' "$blocos/janela-00.sh")"; : >"$gd/escritas.log"
check C262-03 "R2: o comando da janela do documento (concordancia) aplica pronto-revisao sobre a mesma entrada" "aplicado POST $R/issues/900/labels" \
  "$(dv r2 "$jan; jq -r .acao \"\$T/janela.json\"") $(escritas)"
base_gh
check C262-03 "R3 (sem bloco, D43): todos os blocos saem com 0 pelo ramo --sem-bruto" 0 "$(roda_doc r3 ci-pendente a3 sem-bloco)"
check CA28 "R3: sem bruto, envelope malformado com execucao-sem-bruto, gate sem pronto, sombra sem efeitos" \
  'nao malformado ["execucao-sem-bruto","bloco-ausente"] false true []' \
  "$(dv r3 'echo "$([[ -f "$T/bruto" ]] && echo sim || echo nao) $(jq -r .estado "$T/put.json") $(jq -c .motivos "$T/snap1/$(basename "$(jq -r .local "$T/put.json")")") $(jq -r .pronto_revisao "$T/gate.json") $(jq -r "(.bloqueios|index(\"resultado-invalido\"))!=null" "$T/gate.json") $(jq -c .efeitos_legado "$T/dec.json")"')"
check C262-03 "R4 (sem bloco e sem retorno ao pai): a conclusão sai com 12 e para os passos seguintes" 12 "$(roda_doc r4 repeticao-invalido a4 sem-pai)"
lin2="$(grep -- '--put-saida <código do passo>' "$blocos/inline.txt" | sed 's/<código do passo>/12/')"
check C262-03 "R4: a linha da tabela de falhas (código 12) só registra em sombra, e a reserva fica lancada" "registrar-codigo [] lancada" \
  "$(dv r4 "$lin2 | jq -r '\"\(.acao) \(.efeitos_legado|tojson)\"'") $(dv r4 'jq -r .estado "$RESERVA"')"
lin1="$(grep -- 'snap0.json' "$blocos/inline.txt")"
dv r4 'rm -rf "$T/snap0"; python3 <diretório base desta skill>/../../scripts/review-result.py store snapshot --issue "$ISSUE" --serie "$SERIE" --custodia "$CUSTODIA" --saida "$T/snap0" >"$T/snap0.json"' >/dev/null
check C262-03 "R4: a rodada seguinte vê o snapshot pendente, e a linha do snapshot da tabela registra indisponível" \
  'pendente registrar-indisponivel []' "$(dv r4 'jq -r .estado "$T/snap0.json"') $(dv r4 "$lin1 | jq -r '\"\(.acao) \(.efeitos_legado|tojson)\"'")"
echo "== L1 (D13, CA15): a reconciliação da R4 chega à projeção e ao corpo do PR, pelos comandos do coordenacao.md"
# A reconciliação é a do usuário, simulada aqui pelo comando real numa custódia descartável.
N4="$(dv r4 'echo "$NONCE"')"
dv r4 'python3 <diretório base desta skill>/../../scripts/review-result.py store reconcile --issue "$ISSUE" --serie "$SERIE" --nonce "$NONCE" --custodia "$CUSTODIA" --motivo "julgador sem retorno; ver ops@exemplo.invalid em /home/u/log"' >/dev/null 2>&1
check CA15 "L1: a reserva da R4 fica abandonada pela reconciliação" "abandonada" "$(dv r4 'jq -r .estado "$RESERVA"')"
check C262-03 "R5 (depois da reconciliação, repeticao-invalido): todos os blocos saem com 0, na tentativa seguinte à queimada" "0 3 3" \
  "$(roda_doc r5 repeticao-invalido a5 feliz) $(dv r5 'jq -r "[.rodada,.tentativa]|map(tostring)|join(\" \")" "$T/res.json"')"
proj="$(grep ' render .*--snapshot' "$blocos/inline.txt" | grep -v -- '--corpo' | head -1)"
corpo_cmd="$(grep ' render .*--corpo' "$blocos/inline.txt" | head -1)"
check CA15 "L1: o documento tem o render com --snapshot no comentário e o --corpo no corpo do PR" "sim sim" \
  "$([[ -n "$proj" ]] && echo sim) $([[ -n "$corpo_cmd" ]] && echo sim)"
check CA15 "L1: o comando de projeção do documento traz 'reconciliada: <nonce da R4>, <motivo redigido>' em Para a sua revisão" "sim 1 nao" \
  "$(dv r5 "$proj" >"$tmp/l1-r5.md"; grep -qx "\- reconciliada: \` $N4 \`, julgador sem retorno; ver &lt;email-redigido&gt; em &lt;caminho-externo&gt;" "$tmp/l1-r5.md" && grep -qx '\*\*Para a sua revisão:\*\*' "$tmp/l1-r5.md" && echo sim) $(grep -c '^- reconciliada: ' "$tmp/l1-r5.md" | tr -d ' ') $(grep -qF 'ops@exemplo.invalid' "$tmp/l1-r5.md" && echo sim || echo nao)"
printf '%s\n' '## Resumo' 'Resumo.' '' '## Revisão automática' 'Rodadas.' '' '## Para a sua revisão' 'Olhe scripts/issue-state.py.' '' 'Fixes #900' >"$tmp/l1-corpo-pr.md"
check CA15 "L1: o comando do corpo do documento põe a reconciliação no bloco gerado da seção 'Para a sua revisão' e reconstruir não duplica" "1 sim igual" \
  "$(dv r5 "cp '$tmp/l1-corpo-pr.md' \"\$T/corpo.md\" && $corpo_cmd && cat \"\$T/corpo-final.md\"" >"$tmp/l1-corpo-r5.md"; grep -c '^- reconciliada: ' "$tmp/l1-corpo-r5.md" | tr -d ' ') $(sed -n '/^## Para a sua revisão$/,/^Fixes #900$/p' "$tmp/l1-corpo-r5.md" | grep -q "^- reconciliada: \` $N4 \`" && echo sim) $(dv r5 "cp \"\$T/corpo-final.md\" \"\$T/corpo.md\" && $corpo_cmd && cmp -s \"\$T/corpo.md\" \"\$T/corpo-final.md\" && echo igual")"
check CA15 "L1: a reconciliação não muda o gate nem dá efeito em sombra (R5 só registra)" "[] false" \
  "$(dv r5 'echo "$(jq -c .efeitos_legado "$T/dec.json") $(jq -c .autoriza "$T/dec.json")"')"
check C262-03 "nenhuma rodada do documento usou --custodia diferente da do clone (custódia única da série)" "1" \
  "$(for r in r1 r2 r3 r4 r5; do dv "$r" 'echo "$CUSTODIA"'; done | sort -u | wc -l | tr -d ' ')"

echo "== L2 (D11, D17, CA18): o registro local não depende da publicação; o destino sai da política resolvida, pelos blocos do coordenacao.md"
# Um projeto e um origin bare local descartáveis por cenário, com a configuração de publicação em origin/main
# (ou sem ela) e o gh falso. Nenhum https real: o origin https é só a URL configurada, e o fetch dele é
# reescrito (insteadOf) para o bare local do cenário; nada é publicado fora dos bares locais.
p_doc="$p"; H1_doc="$H1"; H2_doc="$H2"; SPEC_BLOB_doc="$SPEC_BLOB"; corpo_spec_doc="$corpo_spec"
projeto_l2() { # projeto_l2 <nome> <conteúdo do .fabrica/revisoes.json, ou vazio>: projeto, origin e gh falso do cenário
  local nome="$1" pol="$2" ca1="${3:-unitário}"
  oL="$tmp/$nome-origem.git"; git init -q --bare -b main "$oL"
  p="$tmp/$nome"; git init -q -b main "$p"
  (
    cd "$p" || exit 1
    mkdir -p scripts specs .github/workflows .fabrica
    seq 1 50 >scripts/issue-state.py
    printf 'sbx\n' >.fabrica/isolamento.txt
    [[ -n "$pol" ]] && printf '%s\n' "$pol" >.fabrica/revisoes.json
    printf '# README\n' >README.md
  printf 'test:\n\t@true\n' >Makefile
    printf '# SPEC-900\n\n## Critérios de aceite\n| ID | Critério | Verificação |\n|---|---|---|\n| CA1 | primeiro | unitário |\n| CA2 | segundo | unitário |\n| CA3 | terceiro | leitura |\n' >specs/SPEC-900.md
    sed -i "s/CA1 | primeiro | unitário/CA1 | primeiro | $ca1/" specs/SPEC-900.md
    printf 'on:\n  pull_request:\njobs: {}\n' >.github/workflows/ci.yml
    git add -A && git commit -qm "base $nome" && git remote add origin "$oL" && git push -q origin main
    git checkout -qb "$serie" && echo v1 >>scripts/issue-state.py && git commit -qam h1
  ) >/dev/null 2>&1
  H1="$(git -C "$p" rev-parse main)"; H2="$(git -C "$p" rev-parse "$serie")"
  SPEC_BLOB="$(git -C "$p" rev-parse "$H2:specs/SPEC-900.md")"
  corpo_spec="<!-- fabrica:spec -->
**Commit:** \`$H1\`
**Blob:** \`$SPEC_BLOB\`"
  r1_do_projeto
  base_gh
}
r1_do_projeto() { sed -e "s/2\{40\}/$H2/g" -e "s/1\{40\}/$H2/g" -e "s/a\{40\}/$H1/g" -e "s/b\{40\}/$H1/g" "$fx/adr-0024-r1.json" >"$tmp/r1.json"; }
mudar_politica() { # mudar_politica <origin> <conteúdo do .fabrica/revisoes.json, ou vazio para remover>: outro clone muda a main efetiva
  local c; c="$(mktemp -d "$tmp/mp-XXXXXX")"
  ( git clone -q "$1" "$c/w" && cd "$c/w" && { if [[ -n "$2" ]]; then printf '%s\n' "$2" >.fabrica/revisoes.json && git add .fabrica/revisoes.json; \
    else git rm -q .fabrica/revisoes.json; fi; } && git commit -qm politica && git push -q origin main ) >/dev/null 2>&1
}
nrevs() { git --git-dir "$1" rev-list --count fabrica-revisoes 2>/dev/null || echo 0; }
nres() { find "$p/.git/fabrica/revisoes" -path '*/reservas/*.json' 2>/dev/null | wc -l | tr -d ' '; }
nloc() { find "$p/.git/fabrica/revisoes" -path '*/local/r*.json' 2>/dev/null | wc -l | tr -d ' '; }
nesp() { find "$p/.git/fabrica/revisoes" -path '*/origem-*/r*.json' 2>/dev/null | wc -l | tr -d ' '; }
diag() { dv "$1" 'if [ -f "$T/publicacao.txt" ]; then sed -E "s/^\*\*Núcleo \(sombra\):\*\* não publicado — ([a-z-]+); ficou só o registro local$/\1/" "$T/publicacao.txt"; else echo -; fi'; }
# registro <rótulo>: código da rodada, registros locais (registro local | espelho do remoto), estado da reserva,
# commits na fabrica-revisoes do origin do cenário, diagnóstico e política do passo 3
registro() { printf '%s %s|%s %s %s %s %s' "$2" "$(nloc)" "$(nesp)" "$(dv "$1" 'jq -r .estado "$RESERVA" 2>/dev/null || echo -')" "$(nrevs "$oL")" "$(diag "$1")" "$(dv "$1" 'echo "$POLITICA"')"; }
# autoridade <rótulo>: o decide do passo 8 em sombra (efeitos, autoriza, publicar) e o mesmo decide em concordância
autoridade() { printf '%s %s' "$(dv "$1" 'jq -c "[.efeitos_legado,.autoriza,.publicar]" "$T/dec.json"')" \
  "$(dv "$1" "MODO=concordancia; $(sed 's|"\$T/dec.json"|"$T/dec-conc.json"|' "$blocos/fluxo-08.sh"); jq -c '[.acao,.autoriza]' \"\$T/dec-conc.json\"")"; }
janela_conc() { # janela_conc <rótulo>: a janela da concordância com a continuidade pela regra do documento
  local a; : >"$gd/escritas.log"
  a="$(dv "$1" "CONT=comprovada; if [ -f \"\$T/publicacao.txt\" ]; then CONT=incerta; fi; $(sed 's/<comprovada|incerta>/"$CONT"/' "$blocos/janela-00.sh"); jq -r .acao \"\$T/janela.json\"")"
  printf '%s %s' "$a" "$([[ -s "$gd/escritas.log" ]] && echo com-escrita || echo sem-escrita)"
}
lin11="$(grep -- '--put-saida 11 --politica indeterminada' "$blocos/inline.txt")"
POL_SIM='{"publicar": true, "entradas_nao_sensiveis": []}'; POL_NAO='{"publicar": false, "entradas_nao_sensiveis": []}'
check CA18 "L2: a preparação não lê .fabrica/revisoes.json (a política vem do build) e lê a URL configurada do origin" "0 sim" \
  "$(grep -c 'revisoes.json' "$blocos/fluxo-01.sh") $(grep -q 'git config --get remote.origin.url' "$blocos/fluxo-01.sh" && echo sim)"

projeto_l2 l2s1 ""
check CA18 "L2 sem configuração: registro local, reserva fechada, nada publicado e sem diagnóstico" "0 1|0 fechada 0 - ok" "$(registro l2s1 "$(roda_doc l2s1 '' b1 feliz)")"
check CA18 "L2 sem configuração: sem autoridade nova (sombra sem efeitos; a concordância sem continuidade comprovada escala, como antes)" '[[],false,true] ["escalonar",false]' "$(autoridade l2s1)"

projeto_l2 l2s2 "$POL_NAO"
check CA18 "L2 publicar false: registro local, reserva fechada, nada publicado e sem diagnóstico" "0 1|0 fechada 0 - ok" "$(registro l2s2 "$(roda_doc l2s2 '' b2 feliz)")"

projeto_l2 l2s3 '{publicar: true'
check CA18 "L2 configuração ilegível: registro local, reserva fechada, nada publicado, diagnóstico e política indeterminada (D11)" "0 1|0 fechada 0 configuracao-ilegivel indeterminada" \
  "$(registro l2s3 "$(roda_doc l2s3 '' b3 feliz)")"
check CA18 "L2 configuração ilegível: o decide não publica nada do núcleo e não dá autoridade em nenhum modo" '[[],false,false] ["sem-pronto-revisao",false]' "$(autoridade l2s3)"
check CA18 "L2 configuração ilegível: o decide registra o núcleo indisponível por política" "registrar-indisponivel politica-indeterminada" \
  "$(dv l2s3 'jq -r "[.acao,.motivo]|join(\" \")" "$T/dec.json"')"
projeto_l2 l2s3b '{"publicar": true, "entradas_nao_sensiveis": [1]}'
check CA18 "L2 configuração fora do formato (entradas não sensíveis inválidas): igual à ilegível" "0 1|0 fechada 0 configuracao-ilegivel indeterminada" \
  "$(registro l2s3b "$(roda_doc l2s3b '' b3 feliz)")"

projeto_l2 l2s4 "$POL_SIM"; gh_set "$R" '{"id":123456,"full_name":"exemplo/projeto","visibility":"public","private":false}'
check CA18 "L2 visibilidade pública: registro local, reserva fechada, nada publicado e diagnóstico" "0 1|0 fechada 0 visibilidade-incompativel ok" \
  "$(registro l2s4 "$(roda_doc l2s4 '' b4 feliz)")"
projeto_l2 l2s4b "$POL_SIM"; gh_set "$R" '{"id":123456,"full_name":"exemplo/projeto"}'
check CA18 "L2 visibilidade desconhecida: registro local, nada publicado, diagnóstico e política indeterminada" "0 1|0 fechada 0 visibilidade-desconhecida indeterminada" \
  "$(registro l2s4b "$(roda_doc l2s4b '' b4 feliz)")"
check CA18 "L2 visibilidade desconhecida: sem autoridade em nenhum modo" '[[],false,false] ["sem-pronto-revisao",false]' "$(autoridade l2s4b)"

projeto_l2 l2s5 "$POL_SIM"
git -C "$p" remote set-url origin https://github.com/exemplo/projeto.git; git -C "$p" config url."file://$oL".insteadOf https://github.com/exemplo/projeto.git
check CA18 "L2 https pedido e indisponível: registro local, reserva fechada, nada publicado e a obrigação não cumprida registrada" "0 1|0 fechada 0 transporte-indisponivel ok" \
  "$(registro l2s5 "$(roda_doc l2s5 '' b5 feliz)")"
check CA18 "L2 https: o ponteiro diz local, e a janela da concordância bloqueia (continuidade incerta), sem escrita" "local bloqueado sem-escrita" \
  "$(dv l2s5 'jq -r "if .publicado then \"publicado\" else \"local\" end" "$T/put.json"') $(janela_conc l2s5)"

projeto_l2 l2s6 "$POL_SIM"
check CA18 "L2 bare local autorizado: publica, grava o espelho e fecha a reserva, sem diagnóstico" "0 0|1 fechada 1 - ok" "$(registro l2s6 "$(roda_doc l2s6 '' b6 feliz)")"
check CA18 "L2 bare local autorizado: o put recebe a política da própria entrada, e o gate fica pronto" "igual true [true,[]]" \
  "$(dv l2s6 'cmp -s <(jq -S . "$T/politica.json") <(jq -S .politica_publicacao "$T/in.json") && echo igual') $(dv l2s6 'jq -r .publicado "$T/put.json"') $(dv l2s6 'jq -c "[.pronto_revisao,.bloqueios]" "$T/gate.json"')"
check CA18 "L2 bare local autorizado: o remoto recebe só o envelope (sem reserva, motivo nem bruto); sombra sem efeitos" '1 sim nao [[],false,true]' \
  "$(git --git-dir "$oL" ls-tree -r --name-only fabrica-revisoes | wc -l | tr -d ' ') $(git --git-dir "$oL" ls-tree -r --name-only fabrica-revisoes | grep -qE '^issue-900/serie-[^/]+/r001/t001-[0-9a-f]{40}\.json$' && echo sim) $(dv l2s6 'git --git-dir "$ORIGEM" cat-file -e "$(git hash-object "$T/bruto")" 2>/dev/null && echo sim || echo nao') $(dv l2s6 'jq -c "[.efeitos_legado,.autoriza,.publicar]" "$T/dec.json"')"

projeto_l2 l2s7 "$POL_SIM"; mudar_politica "$oL" ""
check CA18 "L2 configuração removida na main efetiva (o origin/main local ainda a tem): registro local, nada publicado, sem diagnóstico" "sim 0 1|0 fechada 0 - ok nao" \
  "$(git -C "$p" cat-file -e origin/main:.fabrica/revisoes.json && echo sim) $(registro l2s7 "$(roda_doc l2s7 '' b7 feliz)") $(git -C "$p" cat-file -e origin/main:.fabrica/revisoes.json 2>/dev/null && echo sim || echo nao)"

projeto_l2 l2s8 ""; mudar_politica "$oL" "$POL_SIM"
check CA18 "L2 origin/main inicialmente desatualizada (sem a configuração; a main efetiva autoriza): a política resolvida publica" "nao 0 0|1 fechada 1 - ok" \
  "$(git -C "$p" cat-file -e origin/main:.fabrica/revisoes.json 2>/dev/null && echo sim || echo nao) $(registro l2s8 "$(roda_doc l2s8 '' b8 feliz)")"

projeto_l2 l2s9 "$POL_NAO"
check CA18 "L2 false para true entre rodadas: a R1 fica local" "0 1|0 fechada 0 - ok" "$(registro l2s9 "$(roda_doc l2s9 '' b9 feliz)")"
mudar_politica "$oL" "$POL_SIM"
check CA18 "L2 false para true entre rodadas: a R2 continua no registro local (a série nasceu nele) e registra a obrigação não cumprida" "0 2|0 fechada 0 serie-iniciada-no-registro-local ok" \
  "$(registro l2s9r2 "$(roda_doc l2s9r2 ci-pendente c1 feliz)")"
projeto_l2 l2s10 "$POL_NAO"
check CA18 "L2 false para true durante a rodada (depois do passo 3): a tentativa fica local, nada publicado, e o diagnóstico diz por quê" "0 1|0 fechada 0 politica-autorizada-na-rodada ok" \
  "$(GANCHO_REVISOR="mudar_politica '$oL' '$POL_SIM'"; registro l2s10 "$(roda_doc l2s10 '' c2 feliz)")"

projeto_l2 l2s10b "$POL_NAO"
check CA18 "L2 configuração que ficou ilegível durante a rodada: registro local, nada publicado, e a política indeterminada vale para o resto da rodada" "0 1|0 fechada 0 configuracao-ilegivel indeterminada" \
  "$(GANCHO_REVISOR="mudar_politica '$oL' '{publicar: true'"; registro l2s10b "$(roda_doc l2s10b '' c2 feliz)")"
check CA18 "L2 configuração que ficou ilegível durante a rodada: o decide não publica nada do núcleo e não dá autoridade" '[[],false,false] ["sem-pronto-revisao",false]' "$(autoridade l2s10b)"

projeto_l2 l2s11 "$POL_SIM"
check CA18 "L2 true para false entre rodadas: a R1 é publicada" "0 0|1 fechada 1 - ok" "$(registro l2s11 "$(roda_doc l2s11 '' c3 feliz)")"
mudar_politica "$oL" "$POL_NAO"
check CA18 "L2 true para false entre rodadas: a série nasceu no remoto, o passo 3 sai com 11, sem reserva nova, sem publicação e sem registro local novo" "11 0|1 1 1 sim" \
  "$(c="$(roda_doc l2s11r2 ci-pendente c4 feliz)"; printf '%s %s|%s %s %s' "$c" "$(nloc)" "$(nesp)" "$(nres)" "$(nrevs "$oL")") $(grep -q 'não autoriza publicar' "$tmp/doc-l2s11r2/err" && echo sim)"
check CA18 "L2 true para false entre rodadas: a linha da tabela (11) registra indisponível, sem efeito em sombra e sem autoridade" "registrar-indisponivel [] false" \
  "$(dv l2s11r2 "$lin11 | jq -r '\"\(.acao) \(.efeitos_legado|tojson) \(.autoriza)\"'")"
projeto_l2 l2s12 "$POL_SIM"
check CA18 "L2 true para false durante a rodada: nunca publica com a autorização velha; a série nova fica no registro local, com diagnóstico" "0 1|0 fechada 0 politica-revogada-na-rodada ok" \
  "$(GANCHO_REVISOR="mudar_politica '$oL' '$POL_NAO'"; registro l2s12 "$(roda_doc l2s12 '' c5 feliz)")"

# o git decodifica o %41 (busca do l2s13-oA.git), e o núcleo recusa o destino que o git decodificaria
projeto_l2 l2s13 "$POL_SIM"; cp -r "$oL" "$tmp/l2s13-o%41.git"; cp -r "$oL" "$tmp/l2s13-oA.git"; git -C "$p" remote set-url origin "file://$tmp/l2s13-o%41.git"
check CA18 "L2 destino recusado pelo núcleo (origin com %): registro local, nada publicado em nenhum dos bares, diagnóstico" "0 1|0 fechada 0 destino-recusado ok 0" \
  "$(registro l2s13 "$(roda_doc l2s13 '' c6 feliz)") $(( $(nrevs "$tmp/l2s13-o%41.git") + $(nrevs "$tmp/l2s13-oA.git") ))"

projeto_l2 l2s14 "$POL_SIM"
printf '#!/bin/sh\nwhile read o n r; do [ "$r" = refs/heads/fabrica-revisoes ] && { echo recusado >&2; exit 1; }; done\nexit 0\n' >"$oL/hooks/pre-receive"; chmod +x "$oL/hooks/pre-receive"
check CA14 "L2 falha do push depois da publicação autorizada: o passo 6 sai com 6, a reserva fica persistindo, nada local nem remoto" "6 0|0 persistindo 0 - ok" \
  "$(registro l2s14 "$(roda_doc l2s14 '' c7 feliz)")"
check CA14 "L2 falha do push: o snapshot seguinte sai pendente, e a linha da tabela (6) só registra em sombra" "pendente registrar-codigo []" \
  "$(dv l2s14 'python3 <diretório base desta skill>/../../scripts/review-result.py store snapshot --issue "$ISSUE" --serie "$SERIE" --custodia "$CUSTODIA" --remoto "$REMOTO" --saida "$T/snap-pend" | jq -r .estado') $(dv l2s14 "$(grep -- '--put-saida <código>' "$blocos/inline.txt" | sed 's/<código>/6/') | jq -r '\"\(.acao) \(.efeitos_legado|tojson)\"'")"
rm -f "$oL/hooks/pre-receive"
check CA14 "L2 recuperação: o mesmo bloco do passo 6, repetido, publica e fecha a reserva; o passo 7 volta a ok" "0 true 0|1 fechada 1 0 ok" \
  "$(dv l2s14 "$(cat "$blocos/fluxo-06.sh"); echo \$?" | tail -1) $(dv l2s14 'jq -r .publicado "$T/put.json"') $(nloc)|$(nesp) $(dv l2s14 'jq -r .estado "$RESERVA"') $(nrevs "$oL") $(dv l2s14 "$(cat "$blocos/fluxo-07.sh"); echo \$?" | tail -1) $(dv l2s14 'jq -r .estado "$T/snap1.json"')"
echo "== L2: destino da série (store destino) pelos blocos do coordenacao.md: série local, série sem envelope, remoto inacessível, conflito e custódia"
# O origin inacessível é a URL configurada apontando para um caminho que não existe; o insteadOf mantém o fetch
# do build (a main efetiva) no bare do cenário. O núcleo usa a URL configurada e não consegue ler o remoto.
origin_inacessivel() { git -C "$p" remote set-url origin "file://$tmp/$1-sumiu.git"; git -C "$p" config url."file://$oL".insteadOf "file://$tmp/$1-sumiu.git"; }
origem_de() { dv "$1" 'jq -r "[.origem,.fatos.remoto.situacao]|join(\" \")" "$T/destino0.json"'; }
linD="$(grep -- '.decisao.estado <saída do passo>' "$blocos/inline.txt" | sed 's|<saída do passo>|"$T/destino0.json"|')"
linD3="$(grep -- '.decisao.estado <saída do passo>' "$blocos/inline.txt" | sed 's|<saída do passo>|"$T/destino.json"|')"
check CA18 "L2 destino: a preparação, o passo 3 e o passo 6 decidem pelo store destino, sem decisão de destino montada no shell" "1 1 1 0" \
  "$(grep -c 'store destino --issue' "$blocos/fluxo-01.sh") $(grep -c 'store destino --fatos "\$T/destino0.json"' "$blocos/fluxo-04.sh") $(grep -c 'store destino --fatos "\$T/destino.json"' "$blocos/fluxo-06.sh") $(cat "$blocos"/fluxo-0[1-9].sh | grep -cE 'NASCEU|AUTORIZA|politica\.jq|cat-file -e origin/main')"

projeto_l2 d1 "$POL_NAO"
check CA18 "L2 série local com remoto inacessível: a R1 fica no registro local" "0 1|0 fechada 0 - ok" "$(registro d1 "$(roda_doc d1 '' d1 feliz)")"
origin_inacessivel d1
check CA18 "L2 série local com remoto inacessível: a R2 continua no registro local, sem depender do remoto e sem diagnóstico de política" "0 2|0 fechada 0 - ok local inacessivel" \
  "$(registro d1r2 "$(roda_doc d1r2 ci-pendente d2 feliz)") $(origem_de d1r2)"
mudar_politica "$oL" "$POL_SIM"
check CA18 "L2 série local com remoto inacessível e a política que passou a pedir publicação: continua local e registra a obrigação não cumprida" "0 3|0 fechada 0 serie-iniciada-no-registro-local ok local inacessivel" \
  "$(registro d1r3 "$(roda_doc d1r3 ci-pendente d3 feliz)") $(origem_de d1r3)"
check CA18 "L2 série local com remoto inacessível: a R3 chega à persistência e ao gate pelo registro local, com o ponteiro local e sombra sem efeitos" "local ok [[],false,true]" \
  "$(dv d1r3 'jq -r "if .publicado then \"publicado\" else \"local\" end" "$T/put.json"') $(dv d1r3 'jq -r .estado "$T/snap1.json"') $(dv d1r3 'jq -c "[.efeitos_legado,.autoriza,.publicar]" "$T/dec.json"')"
check CA18 "L2 B1 R3 (série local, política que passou a pedir): envelope válido, reserva fechada, snapshot coerente, gate em sombra coerente com o julgamento e nada no origin" \
  "valido r003-t001 fechada ok 3 [true,[]] [] 0 serie-iniciada-no-registro-local" \
  "$(dv d1r3 'jq -r .estado "$T/put.json"') $(dv d1r3 'basename "$(jq -r .local "$T/put.json")" | cut -c1-9') $(dv d1r3 'jq -r .estado "$RESERVA"') $(dv d1r3 'jq -r "[.estado,(.envelopes|tostring)]|join(\" \")" "$T/snap1.json"') $(dv d1r3 'jq -c "[.pronto_revisao,.bloqueios]" "$T/gate.json"') $(dv d1r3 'jq -c .efeitos_legado "$T/dec.json"') $(nrevs "$oL") $(diag d1r3)"

projeto_l2 d2 "$POL_NAO"
check CA18 "L2 série local sem envelope: a R1 reserva r1/t1 no registro local e para sem envelope (12)" "12 0|0 lancada 0" \
  "$(c="$(roda_doc d2 '' d4 sem-pai)"; printf '%s %s|%s %s %s' "$c" "$(nloc)" "$(nesp)" "$(dv d2 'jq -r .estado "$RESERVA"')" "$(nrevs "$oL")")"
N2="$(dv d2 'echo "$NONCE"')"
dv d2 'python3 <diretório base desta skill>/../../scripts/review-result.py store reconcile --issue "$ISSUE" --serie "$SERIE" --nonce "$NONCE" --custodia "$CUSTODIA" --motivo "tentativa sem retorno"' >/dev/null 2>&1
mudar_politica "$oL" "$POL_SIM"
check CA18 "L2 série local sem envelope (reserva abandonada, política true, bare vazio): a R2 continua no registro local, na r1/t2, sem publicar" "0 1|0 fechada 0 serie-iniciada-no-registro-local ok 1 2 local-sem-envelope ausente 0" \
  "$(registro d2r2 "$(roda_doc d2r2 '' d5 feliz)") $(dv d2r2 'jq -r "[.rodada,.tentativa]|map(tostring)|join(\" \")" "$T/res.json"') $(origem_de d2r2) $(git --git-dir "$oL" ls-tree -r --name-only fabrica-revisoes 2>/dev/null | wc -l | tr -d ' ')"
check CA15 "L2 série local sem envelope: a tentativa local depois da reconciliação projeta a linha 'reconciliada' da L1" "sim 1" \
  "$(dv d2r2 "$proj" >"$tmp/d2-proj.md"; grep -qx "\- reconciliada: \` $N2 \`, tentativa sem retorno" "$tmp/d2-proj.md" && echo sim) $(grep -c '^- reconciliada: ' "$tmp/d2-proj.md" | tr -d ' ')"

projeto_l2 d3 "$POL_NAO"
check CA18 "L2 série só com reserva aberta: a R1 para sem envelope e deixa a reserva lancada" "12 lancada" "$(roda_doc d3 '' d6 sem-pai) $(dv d3 'jq -r .estado "$RESERVA"')"
check CA18 "L2 série só com reserva aberta: a R2 para na preparação (12), sem reserva nova nem registro, e a linha da tabela só registra" "12 1 0|0 0 pendente reserva-aberta registrar-indisponivel []" \
  "$(c="$(roda_doc d3r2 ci-pendente d7 feliz)"; printf '%s %s %s|%s %s' "$c" "$(nres)" "$(nloc)" "$(nesp)" "$(nrevs "$oL")") $(dv d3r2 'jq -r "[.origem,.decisao.diagnostico]|join(\" \")" "$T/destino0.json"') $(dv d3r2 "$linD | jq -r '\"\(.acao) \(.efeitos_legado|tojson)\"'")"
dv d3 'python3 <diretório base desta skill>/../../scripts/review-result.py store reconcile --issue "$ISSUE" --serie "$SERIE" --nonce "$NONCE" --custodia "$CUSTODIA" --motivo "sem retorno"' >/dev/null 2>&1
check CA18 "L2 série só com reserva aberta: depois da reconciliação (a recuperação existente), a R3 continua local na r1/t2" "0 1|0 fechada 0 - ok 1 2" \
  "$(registro d3r3 "$(roda_doc d3r3 '' d8 feliz)") $(dv d3r3 'jq -r "[.rodada,.tentativa]|map(tostring)|join(\" \")" "$T/res.json"')"

projeto_l2 d4 "$POL_NAO"; origin_inacessivel d4
check CA18 "L2 série nova explicitamente local (publicar false) com remoto inacessível: começa local, com o diagnóstico do remoto e sem política indeterminada" "0 1|0 fechada 0 remoto-inacessivel ok indeterminada inacessivel" \
  "$(registro d4 "$(roda_doc d4 '' d9 feliz)") $(origem_de d4)"
check CA18 "L2 série nova local com remoto inacessível: sem autoridade nova, e a janela da concordância bloqueia sem escrita (continuidade incerta)" '[[],false,true] ["escalonar",false] bloqueado sem-escrita' \
  "$(autoridade d4) $(janela_conc d4)"
projeto_l2 d4b ""; origin_inacessivel d4b
check CA18 "L2 série nova sem configuração com remoto inacessível: também começa local" "0 1|0 fechada 0 remoto-inacessivel ok" "$(registro d4b "$(roda_doc d4b '' e1 feliz)")"

projeto_l2 d5 "$POL_NAO"
check CA18 "L2 série local cuja política passa a pedir publicação durante a rodada: a R1 fica local" "0 1|0 fechada 0 - ok" "$(registro d5 "$(roda_doc d5 '' e2 feliz)")"
check CA18 "L2 série local cuja política passa a pedir publicação durante a rodada: a R2 continua local, e o diagnóstico registra a obrigação não cumprida" "0 2|0 fechada 0 serie-iniciada-no-registro-local ok" \
  "$(GANCHO_REVISOR="mudar_politica '$oL' '$POL_SIM'"; registro d5r2 "$(roda_doc d5r2 ci-pendente e3 feliz)")"

projeto_l2 d6 "$POL_SIM"
check CA18 "L2 série remota espelhada: a R1 é publicada" "0 0|1 fechada 1 - ok" "$(registro d6 "$(roda_doc d6 '' e4 feliz)")"
check CA18 "L2 série remota espelhada: a R2 continua no remoto (pelo espelho e pelo origin), sem registro local" "0 0|2 fechada 2 - ok remoto presente 1" \
  "$(registro d6r2 "$(roda_doc d6r2 ci-pendente e5 feliz)") $(origem_de d6r2) $(dv d6r2 'jq -r .fatos.espelho.atual "$T/destino0.json"')"
mv "$oL" "$oL.fora"
check CA18 "L2 série remota com o origin inacessível: não migra para o registro local; o snapshot do passo 1 sai inacessível (7), sem reserva" "7 0|2 2 remoto inacessivel" \
  "$(c="$(roda_doc d6r3 ci-pendente e6 feliz)"; printf '%s %s|%s %s' "$c" "$(nloc)" "$(nesp)" "$(nres)") $(origem_de d6r3)"
mv "$oL.fora" "$oL"
origin_inacessivel d6x
check CA18 "L2 série remota e o origin trocado por outra URL: destino incompatível (10), sem reserva nem registro, e nada é publicado" "10 0|2 2 2 destino-incompativel" \
  "$(c="$(roda_doc d6r4 ci-pendente e7 feliz)"; printf '%s %s|%s %s %s' "$c" "$(nloc)" "$(nesp)" "$(nres)" "$(nrevs "$oL")") $(dv d6r4 'jq -r .decisao.diagnostico "$T/destino0.json"')"

projeto_l2 d7 "$POL_SIM"; origin_inacessivel d7
check CA18 "L2 sem prova de origem local e remoto inacessível com a política que autoriza: o passo 3 sai com 7, sem reserva nem publicação, e não diz política indeterminada" "7 0 0|0 0 remoto-inacessivel inacessivel ok" \
  "$(c="$(roda_doc d7 '' e8 feliz)"; printf '%s %s %s|%s %s' "$c" "$(nres)" "$(nloc)" "$(nesp)" "$(nrevs "$oL")") $(dv d7 'jq -r "[.decisao.diagnostico,.decisao.estado,.decisao.politica]|join(\" \")" "$T/destino.json"')"
check CA18 "L2 sem prova de origem local: a linha da tabela (store destino) registra o estado inacessível, sem efeito em sombra" "registrar-indisponivel [] false" \
  "$(dv d7 "$linD3 | jq -r '\"\(.acao) \(.efeitos_legado|tojson) \(.autoriza)\"'")"
projeto_l2 d7b "$POL_NAO"
roda_doc d7b '' e9 sem-pai >/dev/null
dv d7b 'python3 <diretório base desta skill>/../../scripts/review-result.py store reconcile --issue "$ISSUE" --serie "$SERIE" --nonce "$NONCE" --custodia "$CUSTODIA" --motivo "sem retorno"' >/dev/null 2>&1
mudar_politica "$oL" "$POL_SIM"; origin_inacessivel d7b
check CA18 "L2 só reserva fechada e remoto inacessível com a política que autoriza: a reserva não prova a origem; sai com 7, sem reserva nova" "7 1 0|0 indeterminada inacessivel" \
  "$(c="$(roda_doc d7br2 '' f1 feliz)"; printf '%s %s %s|%s' "$c" "$(nres)" "$(nloc)" "$(nesp)") $(origem_de d7br2)"

projeto_l2 d8 "$POL_NAO"
check CA18 "L2 históricos conflitantes: a R1 fica no registro local deste clone" "0 1|0 fechada 0 - ok" "$(registro d8 "$(roda_doc d8 '' f2 feliz)")"
p1="$p"; p="$tmp/d8-outro"
git clone -q "$oL" "$p" 2>/dev/null; git -C "$p" fetch -q "$p1" "$serie:$serie" 2>/dev/null; git -C "$p" checkout -q "$serie" 2>/dev/null
mudar_politica "$oL" "$POL_SIM"
check CA18 "L2 históricos conflitantes: outro clone publica a mesma série no origin" "0 0|1 fechada 1 - ok" "$(registro d8o "$(roda_doc d8o '' f3 feliz)")"
p="$p1"
check CA18 "L2 históricos conflitantes: a R2 deste clone para (10) sem escolher destino; os dois registros ficam como estão" "10 1 1|0 1 conflito presente conflito-de-historico" \
  "$(c="$(roda_doc d8r2 ci-pendente f4 feliz)"; printf '%s %s %s|%s %s' "$c" "$(nres)" "$(nloc)" "$(nesp)" "$(nrevs "$oL")") $(origem_de d8r2) $(dv d8r2 'jq -r .decisao.diagnostico "$T/destino0.json"')"

projeto_l2 d9 "$POL_NAO"
check CA18 "L2 custódia inválida: a R1 fica local" "0 1|0 fechada 0 - ok" "$(registro d9 "$(roda_doc d9 '' f5 feliz)")"
rm -f "$p"/.git/fabrica/revisoes/ancora-900-*.json
check CA18 "L2 custódia inválida (âncora local apagada): a R2 para na preparação com sem-ancora (14), sem reserva nova" "14 1 1 invalida custodia-invalida sem-ancora" \
  "$(c="$(roda_doc d9r2 ci-pendente f6 feliz)"; printf '%s %s %s' "$c" "$(nres)" "$(nloc)") $(dv d9r2 'jq -r "[.origem,.decisao.diagnostico,.decisao.estado]|join(\" \")" "$T/destino0.json"')"
echo "== A1: reprodução pela coordenação: os blocos do coordenacao.md com a saída do store destino de outra fase ou operação"
# Os mesmos blocos, com uma troca só no argumento --fatos do passo 3 ou do passo 6 (TROCA_04, TROCA_06). Cada troca é
# conferida no run.sh, para o cenário não passar sem ter trocado nada. Nada é reconciliado automaticamente.
trocou() { grep -qF -- "$2" "$tmp/doc-$1/run.sh" && echo trocou || echo nao-trocou; }
projeto_l2 a1p "$POL_NAO"
check A1 "fase histórica na persistência: com a política que passou a autorizar na rodada, o passo 6 recusa (2): nada publicado, nenhum envelope, a reserva fica concluida" \
  "2 0|0 concluida 0 - ok 1 trocou" \
  "$(GANCHO_REVISOR="mudar_politica '$oL' '$POL_SIM'"; TROCA_06='s|--fatos "$T/destino.json"|--fatos "$T/destino0.json"|'; registro a1p "$(roda_doc a1p '' g1 feliz)") $(nres) $(trocou a1p '--fatos "$T/destino0.json" --politica "$T/politica.json"')"
check A1 "fase histórica na persistência: a reserva legítima fica para o mesmo bloco do passo 6, sem troca, que a fecha local (a política só restringe)" "0 1|0 fechada 0 politica-autorizada-na-rodada" \
  "$(dv a1p "$(cat "$blocos/fluxo-06.sh")"' >/dev/null 2>&1; echo $?' | tail -1) $(nloc)|$(nesp) $(dv a1p 'jq -r .estado "$RESERVA"') $(nrevs "$oL") $(diag a1p)"

projeto_l2 a1q "$POL_NAO"
check A1 "outra operação: a R1 fica local" "0 1|0 fechada 0 - ok" "$(registro a1q "$(roda_doc a1q '' g2 feliz)")"
TQ="$(dv a1q 'echo "$T"')"
check A1 "fase de reserva da R1 como fato histórico no passo 3 da R2: recusada (2), sem reserva nova nem envelope" "2 1 1 trocou" \
  "$(c="$(TROCA_04="s|--fatos \"\$T/destino0.json\"|--fatos \"$TQ/destino.json\"|"; roda_doc a1qr2 ci-pendente g3 feliz)"; printf '%s %s %s' "$c" "$(nres)" "$(nloc)") $(trocou a1qr2 "--fatos \"$TQ/destino.json\"")"
check A1 "fatos de outra operação (a preparação da R1) no passo 3 da R2: recusados pelas reservas (2), sem reserva nova nem envelope" "2 1 1 trocou" \
  "$(c="$(TROCA_04="s|--fatos \"\$T/destino0.json\"|--fatos \"$TQ/destino0.json\"|"; roda_doc a1qr3 ci-pendente g4 feliz)"; printf '%s %s %s' "$c" "$(nres)" "$(nloc)") $(trocou a1qr3 "--fatos \"$TQ/destino0.json\"")"
check A1 "fatos de outra operação (o passo 3 da R1) na persistência da R2: recusados (2); a reserva da R2 fica concluida, sem envelope novo" "2 2 1 concluida trocou" \
  "$(c="$(TROCA_06="s|--fatos \"\$T/destino.json\"|--fatos \"$TQ/destino.json\"|"; roda_doc a1qr4 ci-pendente g5 feliz)"; printf '%s %s %s' "$c" "$(nres)" "$(nloc)") $(dv a1qr4 'jq -r .estado "$RESERVA"') $(trocou a1qr4 "--fatos \"$TQ/destino.json\"")"
check A1 "outra operação: o mesmo bloco do passo 6, sem troca, persiste a reserva legítima da R2 (nenhuma reconciliação automática)" "0 2 fechada 0" \
  "$(dv a1qr4 "$(cat "$blocos/fluxo-06.sh")"' >/dev/null 2>&1; echo $?' | tail -1) $(nloc) $(dv a1qr4 'jq -r .estado "$RESERVA"') $(nrevs "$oL")"
p="$p_doc"; H1="$H1_doc"; H2="$H2_doc"; SPEC_BLOB="$SPEC_BLOB_doc"; corpo_spec="$corpo_spec_doc"; r1_do_projeto; base_gh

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
check CA24 "o esquema mantém a tabela do ADR e o exemplo define a saída bruta" "" \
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
import json
exemplo = json.load(open(f"{r}/skills/revisar/review-result-v1-exemplo.json", encoding="utf-8"))
adr = json.loads(bloco)
for campo in ("validade", "gate", "julgador"):
    adr.pop(campo)
if {k: v for k, v in exemplo.items() if k not in ("validade", "gate", "julgador")} != adr:
    print("o julgamento do exemplo difere do ADR")
if any(exemplo[campo] is not None for campo in ("validade", "gate")):
    print("sentinela do julgador preenchida")
PY
)"
check CA24 "o exemplo do esquema passa na fase julgador" 0 "$(rc rr validate --fase julgador "$raiz/skills/revisar/review-result-v1-exemplo.json")"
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
  "$(python3 -I -c 'import re,sys;s=open(sys.argv[1]).read();print("sim" if re.search(r"HARNESSES = \(\"claude-code\", \"opencode\", \"antigravity\"\)",s) else "não")' "$raiz/scripts/review-execution.py" | grep -q sim && tem "$tc" '--harness claude-code' 'O preflight formal de OpenCode e Antigravity informa a falta de um leitor nativo atribuível' 'Os leitores sintéticos continuam cobertos por fixtures')"
check CA24 "paridade: o OpenCode lê o revisor e as skills do próprio repositório (sem cópia a manter)" sim \
  "$(grep -q 'join(root, "agents", "revisor.md")' "$raiz/opencode/server.ts" && grep -q 'join(root, "skills", folder, "SKILL.md")' "$raiz/opencode/server.ts" && echo sim)"

# CA24: a `version` só sobe no portão de publicação, um minor acima da `main` efetiva, com o mesmo valor nos
# manifestos do Claude e do Codex. Três camadas, cada uma com a sua garantia:
# - regressão padrão (sem FABRICA_CA24_*): paridade e semver dos manifestos, sem ler refs locais, que podem
#   estar desatualizadas ou faltar (o clone raso do CI). Passar aqui não comprova o CA24 de publicação;
# - validação contextual (FABRICA_CA24_BASELINE=<sha de 40 hex | refs/...> e FABRICA_CA24_POLITICA=same|bump):
#   a baseline resolve para um commit disponível e ancestral do HEAD, e a versão é lida dela, nunca de um
#   merge-base; `same` exige a mesma versão (candidato) e `bump` exatamente um minor acima (head de publicação).
#   Pedido incompleto ou inválido falha, em vez de cair na regressão padrão;
# - portão de publicação: que a baseline é a `main` vigente, que o head é filho direto do candidato revisado e
#   que o delta só troca os campos `version`, com os modos preservados, fica com o `publication-check.py
#   preflight` (SPEC-270) ou conferência equivalente, e a autorização é humana. Esta suíte não confere isso.
versao_ca24() { # versao_ca24 <repo> [<baseline> <política>]
  local r="$1" sv='^[0-9]+\.[0-9]+\.[0-9]+$' c x ref pol base v rc ma mi
  c="$(jq -r .version "$r/.claude-plugin/plugin.json")"; x="$(jq -r .version "$r/codex/plugin.json")"
  [[ $c =~ $sv && $x =~ $sv ]] || { echo "invalida $c $x"; return; }
  [[ "$c" == "$x" ]] || { echo "divergente $c $x"; return; }
  (($# == 1)) && { echo "sem-contexto $c"; return; }
  ref="$2" pol="$3"
  [[ $pol == same || $pol == bump ]] || { echo "politica-invalida ${pol:-vazia}"; return; }
  [[ -n $ref ]] || { echo baseline-ausente; return; }
  if [[ $ref =~ ^refs/[A-Za-z0-9._/-]+$ ]]; then
    git -C "$r" show-ref --verify --quiet "$ref" || { echo "baseline-indisponivel $ref"; return; }
  elif [[ ! $ref =~ ^[0-9a-f]{40}$ ]]; then
    echo "baseline-nao-inequivoca $ref"; return
  fi
  base="$(git -C "$r" rev-parse --verify --quiet "$ref^{commit}")" || { echo "baseline-indisponivel $ref"; return; }
  git -C "$r" merge-base --is-ancestor "$base" HEAD 2>/dev/null; rc=$?
  ((rc == 1)) && { echo "base-nao-integrada $base"; return; }
  ((rc == 0)) || { echo "baseline-indisponivel $ref"; return; }
  v="$(git -C "$r" show "$base:.claude-plugin/plugin.json" 2>/dev/null | jq -r .version 2>/dev/null)"
  [[ $v =~ $sv ]] || { echo "baseline-sem-versao $base"; return; }
  if [[ $pol == same ]]; then [[ $c == "$v" ]] && echo "igual $c" || echo "incremento $v $c"; return; fi
  IFS=. read -r ma mi _ <<<"$v"
  [[ $c == "$ma.$((10#$mi + 1)).0" ]] && echo "um-minor $v $c" || echo "bump-invalido $v $c $ma.$((10#$mi + 1)).0"
}
ca24() { # ca24 <repo>: aplica o pedido de FABRICA_CA24_*; qualquer uma das duas definida (mesmo vazia) é pedido explícito
  if [[ -z ${FABRICA_CA24_BASELINE+x} && -z ${FABRICA_CA24_POLITICA+x} ]]; then versao_ca24 "$1"
  else versao_ca24 "$1" "${FABRICA_CA24_BASELINE-}" "${FABRICA_CA24_POLITICA-}"; fi
}

c24="$(jq -r .version "$raiz/.claude-plugin/plugin.json")" vb="$(ca24 "$raiz")"
if [[ -z ${FABRICA_CA24_BASELINE+x} && -z ${FABRICA_CA24_POLITICA+x} ]]; then
  check CA24 "regressão: manifestos em paridade e semver válido (sem validação contextual, não comprova o CA24 de publicação)" \
    "sem-contexto $c24" "$vb"
  ca24_info="validação contextual não solicitada (FABRICA_CA24_BASELINE e FABRICA_CA24_POLITICA no AGENTS.md)"
elif [[ ${FABRICA_CA24_POLITICA-} == bump ]]; then
  check CA24 "contextual bump: um minor acima da baseline integrada (pai, delta e modos ficam com o portão)" \
    um-minor "$([[ ${vb%% *} == um-minor ]] && echo um-minor || echo "$vb")"
  ca24_info="validação contextual bump contra ${FABRICA_CA24_BASELINE-}: $vb"
else
  check CA24 "contextual same: versão igual à da baseline integrada, nos dois manifestos" "igual $c24" "$vb"
  ca24_info="validação contextual ${FABRICA_CA24_POLITICA:-sem política} contra ${FABRICA_CA24_BASELINE-}: $vb"
fi

# A mesma lógica sobre repositório sintético, com versões fictícias (desacopladas da versão real da Fábrica).
vr="$tmp/versao"; git init -q -b main "$vr"; mkdir -p "$vr/.claude-plugin" "$vr/codex"
manifestos() { # manifestos <claude> [codex]
  printf '{"name":"fabrica","version":"%s"}\n' "$1" >"$vr/.claude-plugin/plugin.json"
  printf '{"name":"fabrica","version":"%s"}\n' "${2:-$1}" >"$vr/codex/plugin.json"
}
commit_vr() { git -C "$vr" add -A && git -C "$vr" commit -qm "$1"; }
manifestos 2.9.9; commit_vr base; b0="$(git -C "$vr" rev-parse HEAD)"
git -C "$vr" switch -qc feat/1-x; echo x >"$vr/x"; commit_vr feat
check CA24 "fixture: regressão padrão sem refs nem baseline" "sem-contexto 2.9.9" "$(versao_ca24 "$vr")"
check CA24 "fixture: same com baseline integrada (SHA)" "igual 2.9.9" "$(versao_ca24 "$vr" "$b0" same)"
check CA24 "fixture: same com baseline integrada (ref qualificada)" "igual 2.9.9" "$(versao_ca24 "$vr" refs/heads/main same)"
manifestos 2.10.0
check CA24 "fixture: incremento prematuro é recusado em same" "incremento 2.9.9 2.10.0" "$(versao_ca24 "$vr" "$b0" same)"
manifestos 2.9.9 2.10.0
check CA24 "fixture: manifestos divergentes são recusados sem baseline" "divergente 2.9.9 2.10.0" "$(versao_ca24 "$vr")"
check CA24 "fixture: manifestos divergentes são recusados com baseline" "divergente 2.9.9 2.10.0" "$(versao_ca24 "$vr" "$b0" bump)"
git -C "$vr" checkout -q -- .
git -C "$vr" switch -q main; manifestos 2.10.0; commit_vr "main 2.10.0"; git -C "$vr" switch -q feat/1-x
nova="$(git -C "$vr" rev-parse main)"
check CA24 "fixture: main avançada sem integração é recusada em same, sem cair no merge-base" "base-nao-integrada $nova" "$(versao_ca24 "$vr" "$nova" same)"
manifestos 2.10.0; commit_vr "bump antes de integrar"
check CA24 "fixture: main avançada sem integração é recusada em bump, sem cair no merge-base" "base-nao-integrada $nova" "$(versao_ca24 "$vr" refs/heads/main bump)"
git -C "$vr" reset -q --hard HEAD~1
git -C "$vr" merge -q --no-edit main
check CA24 "fixture: main avançada e integrada herda a versão dela" "igual 2.10.0" "$(versao_ca24 "$vr" "$nova" same)"
git -C "$vr" update-ref refs/heads/main "$b0"
check CA24 "fixture: ref local desatualizada não afeta a regressão padrão" "sem-contexto 2.10.0" "$(versao_ca24 "$vr")"
check CA24 "fixture: ref local desatualizada não afeta a baseline dada por SHA" "igual 2.10.0" "$(versao_ca24 "$vr" "$nova" same)"
check CA24 "fixture: limite: baseline desatualizada informada é usada como dada (a vigência é do portão)" "incremento 2.9.9 2.10.0" "$(versao_ca24 "$vr" refs/heads/main same)"
git -C "$vr" update-ref refs/heads/main "$nova"
cand="$(git -C "$vr" rev-parse HEAD)"
manifestos 2.11.0; commit_vr "chore: bump 2.11.0"
check CA24 "fixture: bump legítimo de um minor" "um-minor 2.10.0 2.11.0" "$(versao_ca24 "$vr" "$nova" bump)"
check CA24 "fixture: depois do bump, a regressão padrão continua verde" "sem-contexto 2.11.0" "$(versao_ca24 "$vr")"
check CA24 "fixture: depois do bump, same é recusado" "incremento 2.10.0 2.11.0" "$(versao_ca24 "$vr" "$nova" same)"
for v in 2.10.1:"patch" 2.12.0:"mais de um minor" 3.0.0:major; do
  git -C "$vr" reset -q --hard "$cand"; manifestos "${v%%:*}"; commit_vr "bump ${v#*:}"
  check CA24 "fixture: bump ${v#*:} (${v%%:*}) é recusado" "bump-invalido 2.10.0 ${v%%:*} 2.11.0" "$(versao_ca24 "$vr" "$nova" bump)"
done
# Limites da camada contextual: delta, modos e filiação são do portão (publication-check.py, delta_publicacao_divergente).
git -C "$vr" reset -q --hard "$cand"; echo extra >"$vr/extra"; manifestos 2.11.0; commit_vr "bump com arquivo extra"
check CA24 "fixture: limite: arquivo extra no commit do bump não é visto aqui" "um-minor 2.10.0 2.11.0" "$(versao_ca24 "$vr" "$nova" bump)"
git -C "$vr" reset -q --hard "$cand"; manifestos 2.11.0; chmod +x "$vr/codex/plugin.json"; commit_vr "bump com modo"
check CA24 "fixture: limite: modo alterado no commit do bump não é visto aqui" "um-minor 2.10.0 2.11.0" "$(versao_ca24 "$vr" "$nova" bump)"
git -C "$vr" reset -q --hard "$cand"; echo y >"$vr/y"; commit_vr "não revisado"; manifestos 2.11.0; commit_vr "bump"
check CA24 "fixture: limite: commit intermediário antes do bump não é visto aqui" "um-minor 2.10.0 2.11.0" "$(versao_ca24 "$vr" "$nova" bump)"
git -C "$vr" reset -q --hard "$cand"
# Pedidos inválidos falham com motivo, em vez de virar a regressão padrão.
git -C "$vr" tag main "$b0"
pedido() { (unset FABRICA_CA24_BASELINE FABRICA_CA24_POLITICA; for a in "$@"; do export "$a"; done; ca24 "$vr"); }
check CA24 "fixture: pedido: bump sem baseline" baseline-ausente "$(pedido FABRICA_CA24_POLITICA=bump)"
check CA24 "fixture: pedido: baseline sem política" "politica-invalida vazia" "$(pedido FABRICA_CA24_BASELINE="$nova")"
check CA24 "fixture: pedido: as duas variáveis vazias" "politica-invalida vazia" "$(pedido FABRICA_CA24_BASELINE= FABRICA_CA24_POLITICA=)"
check CA24 "fixture: pedido: política desconhecida" "politica-invalida minor" "$(pedido FABRICA_CA24_BASELINE="$nova" FABRICA_CA24_POLITICA=minor)"
check CA24 "fixture: pedido: same válido" "igual 2.10.0" "$(pedido FABRICA_CA24_BASELINE="$nova" FABRICA_CA24_POLITICA=same)"
check CA24 "fixture: baseline por nome curto ambíguo (branch e tag main)" "baseline-nao-inequivoca main" "$(versao_ca24 "$vr" main same)"
check CA24 "fixture: baseline por SHA abreviado" "baseline-nao-inequivoca ${nova:0:12}" "$(versao_ca24 "$vr" "${nova:0:12}" same)"
check CA24 "fixture: baseline com expressão de revisão" "baseline-nao-inequivoca refs/heads/main~1" "$(versao_ca24 "$vr" 'refs/heads/main~1' same)"
check CA24 "fixture: baseline em ref inexistente" "baseline-indisponivel refs/heads/nada" "$(versao_ca24 "$vr" refs/heads/nada same)"
check CA24 "fixture: baseline por SHA inexistente" "baseline-indisponivel $(printf 'f%.0s' {1..40})" "$(versao_ca24 "$vr" "$(printf 'f%.0s' {1..40})" same)"
arv="$(git -C "$vr" rev-parse 'HEAD^{tree}')"
check CA24 "fixture: baseline que não é commit" "baseline-indisponivel $arv" "$(versao_ca24 "$vr" "$arv" same)"
# Clone raso equivalente ao do CI: sem a main e sem o histórico.
git clone -q --depth 1 --branch feat/1-x "file://$vr" "$tmp/raso" 2>/dev/null
check CA24 "fixture: clone raso sem pedido contextual fica na regressão padrão" "sem-contexto 2.10.0" "$(versao_ca24 "$tmp/raso")"
check CA24 "fixture: clone raso com baseline indisponível falha fechado" "baseline-indisponivel $b0" "$(versao_ca24 "$tmp/raso" "$b0" same)"
manifestos 2.10.0 2.10.1
check CA24 "fixture: divergência dos manifestos é recusada antes do pedido" "divergente 2.10.0 2.10.1" "$(pedido FABRICA_CA24_POLITICA=bump)"

printf 'info    CA24  %s\n' "$ca24_info"
echo
echo "== SPEC-284: prontidão, identidade e suficiência pelas interfaces reais"
projeto_l2 f284-positiva "" manual
check CA6 "manual com prova individual no head atende e calcula gate pronto em sombra"   '0 valido true []' "$(FONTE_MANUAL=1 roda_doc f284-pos '' pos284 feliz) $(dv f284-pos 'jq -r .estado "$T/put.json"; jq -c .pronto_revisao "$T/gate.json"; jq -c .efeitos_legado "$T/dec.json"' | tr '\n' ' ' | sed 's/ $//')"
check CA1 "a validação final detecta alteração das referências do julgamento independente" '1 sim' \
  "$(dv f284-pos 'jq ".resultado + .coordenacao | .cas[0].evidencias += [\"E2\"]" "$T/snap1/$(basename "$(jq -r .local "$T/put.json")")" >"$T/complemento-alterado.json";
    python3 -I "'"$nucleo"'" validate "$T/complemento-alterado.json" --fase coordenacao --bruto "$T/bruto" \
      --entrada "$T/in.json" --classificacao "$T/class.json" --diagnostico-json >"$T/complemento-validacao.json"; rc=$?;
    jq -e "any(.diagnosticos[]; .codigo == \"julgamento-alterado\" and .campo_ou_ca == \"resultado.cas\")" "$T/complemento-validacao.json" >/dev/null && echo "$rc sim"')"
check CA1 "ACH-3 gate programático revalida bruto e todos os campos da coordenação" 'ok' \
  "$(python3 -I - "$nucleo" "$p" "$(dv f284-pos 'echo "$T"')" <<'PYTEST'
import copy
import json
from pathlib import Path
import runpy
import sys

modulo, repo, pasta = sys.argv[1:]
rr = runpy.run_path(modulo)
d = Path(pasta)
entrada = json.loads((d / "in.json").read_bytes())
put = json.loads((d / "put.json").read_bytes())
env = json.loads((d / "snap1" / Path(put["local"]).name).read_bytes())
bruto = (d / "bruto").read_bytes()
verificacao = {"codigos": set(), "abandonadas": []}

def gate(envelope, julgamento=bruto):
    return rr["avaliar_gate"](envelope, entrada, [envelope], repo, verificacao, julgamento)

assert gate(env)["pronto_revisao"]
mudancas = (
    ("julgador", "runtime_observado", "valor"),
    ("julgador", "modelo_configurado", "valor"),
    ("julgador", "modelo_observado", "valor"),
    ("julgador", "modelo_observado", "fonte"),
    ("julgador", "isolamento", "mecanismo"),
    ("medicao",), ("conta_como_correcao",),
    ("validade", "execucao"), ("gate",),
)
for caminho in mudancas:
    adulterado = copy.deepcopy(env)
    alvo = adulterado["coordenacao"]
    for campo in caminho[:-1]:
        alvo = alvo[campo]
    alvo[caminho[-1]] = "adulterado"
    assert "resultado-invalido" in gate(adulterado)["bloqueios"], caminho
adulterado = copy.deepcopy(env)
adulterado["resultado"]["nao_encontrado"].append("alteração na projeção independente")
assert "resultado-invalido" in gate(adulterado)["bloqueios"]
assert "resultado-invalido" in gate(env, bruto + b" ")["bloqueios"]
assert "resultado-invalido" in gate(env, None)["bloqueios"]
print("ok")
PYTEST
)"

# Repete RR-1 com a mesma SPEC manual e uma custódia independente da rodada formal.
d_pos="$(dv f284-pos 'echo "$T"')"
c_legado="$(mktemp -d "$tmp/legado-XXXXXX")"
jq 'del(.preparo,.entrada_sha256,.observacao_execucao,.execucao.evidencia) | .nonce=null' \
  "$d_pos/in.json" >"$c_legado/entrada.json"
jq 'del(.evidencias[] | select(.id=="E7")) | .cas[0] |= (.verificacao="leitura" | .evidencias=["E5"])' \
  "$d_pos/bruto" >"$c_legado/bruto.json"
val_legado="$(rc rr validate --repo "$p" --entrada "$c_legado/entrada.json" "$c_legado/bruto.json")"
rr store reserve --custodia "$c_legado" --entrada "$c_legado/entrada.json" >"$c_legado/reserva.json"
n_legado="$(jq -r .nonce "$c_legado/reserva.json")"
rr store reserve --custodia "$c_legado" --issue 900 --serie "$serie" --nonce "$n_legado" --marcar lancada >/dev/null
rr store reserve --custodia "$c_legado" --issue 900 --serie "$serie" --nonce "$n_legado" \
  --marcar concluida --bruto "$c_legado/bruto.json" >/dev/null
rr store put --custodia "$c_legado" --reserva "$n_legado" --entrada "$c_legado/entrada.json" --repo "$p" >"$c_legado/put.json"
rr store snapshot --custodia "$c_legado" --issue 900 --serie "$serie" --saida "$c_legado/snap" >"$c_legado/snapshot.json"
env_legado="$(jq -r .local "$c_legado/put.json")"
rr gate --custodia "$c_legado" --snapshot "$c_legado/snap" --repo "$p" --entrada "$c_legado/entrada.json" \
  --resultado "$c_legado/snap/$(basename "$env_legado")" >"$c_legado/gate.json"
check CA7 "RR-1 nova tentativa V1 sem preparo conserva o julgamento e não adquire prontidão" \
  '0 valido ok [false,["execucao-nao-confirmada"]]' \
  "$val_legado $(jq -r .estado "$c_legado/put.json") $(jq -r .estado "$c_legado/snapshot.json") $(jq -c '[.pronto_revisao,.bloqueios]' "$c_legado/gate.json")"

projeto_l2 f284-mista "" "leitura e integração"
rc_mista="$(roda_doc f284-mista '' mista284 feliz)"
d_mista="$(dv f284-mista 'echo "$T"')"
check CA5 "ACH-1 modalidade composta bloqueia o preflight sem reservar nem julgar" '7 0 modalidade-indeterminada' \
  "$rc_mista $(nres) $(jq -r '.falhas[] | select(.ca=="CA1") | .codigo' "$d_mista/preflight.json")"
jq '.preparo={harness:"claude-code",fontes_sha256:("a"*64),
    cas:{"CA1":{verificacao:"leitura",fontes:[{tipo:"leitura",sha256:("a"*64)}]},
    "CA2":{verificacao:"automatizada",fontes:[{tipo:"executar",sha256:("a"*64)}]},
    "CA3":{verificacao:"leitura",fontes:[{tipo:"leitura",sha256:("a"*64)}]}}}' "$d_mista/i0.json" >"$d_mista/prep-forjado.json"
check CA3 "ACH-1 reserva recusa pacote que disfarça a modalidade mista como leitura" '3 0' \
  "$(rc rr store reserve --entrada "$d_mista/prep-forjado.json" --custodia "$p/.git" --repo "$p") $(nres)"

for valor in ausente true 0; do
  projeto_l2 "f284-bash-$valor" ""
  rc_bash="$(BASH_IS_ERROR=$valor roda_doc "f284-bash-$valor" '' "bash-$valor" feliz)"
  d_bash="$(dv "f284-bash-$valor" 'echo "$T"')"
  check CA6 "ACH-2 retorno Bash $valor não comprova comportamento na cadeia formal" '0 julgamento-invalido false' \
    "$rc_bash $(jq -r .estado "$d_bash/put.json") $(jq -r .pronto_revisao "$d_bash/gate.json")"
done
for caso in modalidade referencia faixa-invertida linha-inexistente arquivo-ausente comportamento bug ci agregado; do
  projeto_l2 "f284-$caso" "" manual
  case "$caso" in
    modalidade) mut='.cas[0].verificacao="leitura" | .cas[0].evidencias=[]' ;;
    referencia) mut='.cas[2].evidencias=[]' ;;
    faixa-invertida) mut='(.evidencias[] | select(.id=="E5")).local="README.md:10-5"' ;;
    linha-inexistente) mut='(.evidencias[] | select(.id=="E5")).local="README.md:1-20"' ;;
    arquivo-ausente) mut='(.evidencias[] | select(.id=="E5")).local="inexistente.md:1"' ;;
    comportamento) mut='.cas[0].evidencias=["E2"]' ;;
    bug) mut='.cas[0].prova_do_bug=true | (.evidencias[] | select(.id=="E7")) |=
        (del(.comando,.saida) | .tipo="anotacao-implementar" | .teste="teste" | .erro="falha" | .reproduzida=false)' ;;
    ci|agregado)
      ci_head="$H2"; [[ "$caso" == ci ]] && ci_head="$H1"
      mut='(.evidencias[] | select(.id=="E7")) |= (del(.comando,.saida) | .tipo="ci" |
        .head_sha="'$ci_head'" | .run_url="https://github.com/exemplo/projeto/actions/runs/1" |
        .conclusao="success" | .ambiente="AMB1")'
      [[ "$caso" == ci ]] && mut+=' | (.evidencias[] | select(.id=="E7")) |= (.ca="CA1" | .caso="teste" | .observado="ok")'
      ;;
  esac
  check CA6 "nega $caso no julgamento, persiste inválido e bloqueia o gate" '0 julgamento-invalido false'     "$(FONTE_MANUAL=1 MUTACAO_RESULTADO="$mut" roda_doc "f284-$caso" '' "ag-$caso" feliz) $(dv "f284-$caso" 'echo "$(jq -r .estado "$T/put.json") $(jq -r .pronto_revisao "$T/gate.json")"')"
done
projeto_l2 f284-sem-fonte "" manual
check CA5 "lacuna de CA1 no preflight sem reserva nem resultado" '7 0 true'   "$(SEM_FONTE=1 roda_doc f284-sem-fonte '' noss284 feliz) $(nres) $(dv f284-sem-fonte 'jq -c "any(.falhas[]; .ca == \"CA1\")" "$T/preflight.json"')"
projeto_l2 f284-entrada "" manual
check CA3 "alterar bytes entregues impede o extract e preserva a tentativa pendente" '2 lancada 0'   "$(FONTE_MANUAL=1 GANCHO_REVISOR='chmod u+w "$T/entrada-julgador.json"; printf " " >>"$T/entrada-julgador.json"' roda_doc f284-entrada '' ent284 feliz) $(dv f284-entrada 'jq -r .estado "$RESERVA"') $(nloc)"
projeto_l2 f284-caminho "" manual
check CA3 "chamada com caminho de entrada diferente e hash correto não é atribuída" '3 lancada 0' \
  "$(FONTE_MANUAL=1 GANCHO_REVISOR='CAMINHO_ENTREGUE="$T/i0.json"' roda_doc f284-caminho '' caminho284 feliz) $(dv f284-caminho 'jq -r .estado "$RESERVA"') $(nloc)"
projeto_l2 f284-head "" manual
check CA3 "alterar head depois de lançar registra julgamento inválido e impede refresh" '6 julgamento-invalido fechada'   "$(FONTE_MANUAL=1 GANCHO_REVISOR='git commit -qm altera-head --allow-empty' roda_doc f284-head '' hd284 feliz) $(dv f284-head 'jq -r .estado "$T/put.json"; jq -r .estado "$RESERVA"' | tr '\n' ' ' | sed 's/ $//')"

projeto_l2 f284-exec "" manual
check CA3 "status de execução inconsistente bloqueia a finalização e mantém a reserva lançada" '3 lancada 0' \
  "$(FONTE_MANUAL=1 TROCA_05='/review-input.py finalizar/i jq \x27.status=null\x27 \"$T/exec.json\" >"$T/exec-ruim.json"; mv "$T/exec-ruim.json" "$T/exec.json"' \
    roda_doc f284-exec '' exec284 feliz) $(dv f284-exec 'jq -r .estado "$RESERVA"') $(nloc)"
projeto_l2 f284-norma "" manual
check CA3 "adulteração de modalidade no preparo é recusada antes da reserva" '3 0' \
  "$(FONTE_MANUAL=1 TROCA_04='/store reserve --entrada/i jq \x27.preparo.cas.CA1.verificacao="leitura"\x27 "$T/preparado.json" >"$T/prep-ruim.json"; mv "$T/prep-ruim.json" "$T/preparado.json"' \
    roda_doc f284-norma '' norma284 feliz) $(nres)"
projeto_l2 f284-versao "" manual
mkdir -p "$p/.claude-plugin" "$p/codex"
printf '%s\n' '{"version":"0.1.0"}' >"$p/.claude-plugin/plugin.json"
cp "$p/.claude-plugin/plugin.json" "$p/codex/plugin.json"
git -C "$p" add .claude-plugin/plugin.json codex/plugin.json
git -C "$p" commit -qm 'adiciona manifestos de fixture'
head_origem_manual="$(git -C "$p" rev-parse HEAD)"
sed -i 's/0.1.0/0.1.1/' "$p/.claude-plugin/plugin.json" "$p/codex/plugin.json"
git -C "$p" commit -qam 'muda somente as versões'
H2="$(git -C "$p" rev-parse HEAD)"
r1_do_projeto
base_gh
check CA7 "delta exclusivo de versão exige evidência de comportamento no head final" '7 0' \
  "$(HEAD_ORIGEM_MANUAL="$head_origem_manual" FONTE_MANUAL=1 roda_doc f284-versao '' version284 feliz) $(nres)"

echo "$((total - failures))/$total verificações passaram"
[[ $failures -eq 0 ]]
