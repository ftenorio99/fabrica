#!/usr/bin/env bash
# Testes do scripts/review-execution.py (SPEC-262, CA12, CA13, C262-01 e D43/CA28).
#
# Tudo offline, sobre fixtures sintéticas de scripts/fixtures/review-execution/.
# Nenhum teste fala com a rede, chama modelo ou lê transcrições reais.
#
# Uso: bash scripts/test-review-execution.sh
set -uo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
script="$raiz/scripts/review-execution.py"
fx="$raiz/scripts/fixtures/review-execution"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
chmod 700 "$tmp"

SES=5e55a110-0000-4000-8000-000000000001
NONCE=0123456789abcdef0123456789abcdef
export CLAUDE_CODE_SESSION_ID="$SES"

total=0
failures=0
check() { # check <CA> <descrição> <esperado> <obtido>
  total=$((total + 1))
  if [[ "$4" == "$3" ]]; then printf 'ok      %-4s %s\n' "$1" "$2"
  else failures=$((failures + 1)); printf 'FALHOU  %-4s %s\n        esperado: %s\n        obtido:   %s\n' "$1" "$2" "$3" "$4"; fi
}

# ext <caso> [args extras]: roda no diretório do caso (Claude Code), imprime o código
ext() {
  local caso="$1"; shift
  rm -f "$tmp/b" "$tmp/e"
  local res=()
  [[ -f "$fx/$caso/reserva.json" ]] && res=(--reserva "$fx/$caso/reserva.json")
  python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$fx/$caso/$SES" "${res[@]}" \
    --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" "$@" 2>"$tmp/err"
  echo $?
}
j() { jq -c "$1" "$tmp/e"; }
tem_bruto() { [[ -f "$tmp/b" ]] && echo sim || echo nao; }

# --- caso feliz -------------------------------------------------------------
check CA12 "feliz: sai com 0" 0 "$(ext feliz)"
check CA12 "feliz: succeeded" '"succeeded"' "$(j .status)"
check CA12 "feliz: sem motivos" '[]' "$(j .motivos)"
check CA12 "feliz: suporte não comprovado" '"nao-comprovado"' "$(j .suporte)"
check CA12 "feliz: identidade é o agentId" '"a1"' "$(j .dimensoes.identidade.valor)"
check CA12 "feliz: entrada_execucao para o gate" '{"fonte":"claude-code:artefato-nativo","id":"a1","status":"succeeded"}' "$(j .entrada_execucao)"
check CA12 "feliz: conclusão com os dois sinais" '{"fim_de_turno":true,"retorno_ao_pai":true}' "$(j .dimensoes.conclusao.valor)"
check CA12 "feliz: unicidade 1 subagente e 1 bloco" '{"blocos":1,"subagentes":1}' "$(j .dimensoes.unicidade.valor)"
check CA12 "feliz: modelo observado é lista" '["claude-opus-sint"]' "$(j .dimensoes.modelo_observado.valor)"
check CA12 "feliz: sem truncamento nem teto" '{"artefato_truncado":false,"teto":false}' "$(j .dimensoes.truncamento.valor)"
check CA12 "feliz: validade do bruto" 'true' "$(j .dimensoes.validade.valor)"

# --- bruto e custódia -------------------------------------------------------
check CA12 "bruto: só o bloco json, sem a prosa do julgador" '{"kind":"review_result","version":1,"veredito":"aprovado"}' "$(cat "$tmp/b")"
check CA12 "bruto: a prosa livre não sai em nenhuma saída" 'nao' "$(grep -q 'Prosa livre' "$tmp/b" "$tmp/e" && echo sim || echo nao)"
check CA12 "custódia: hash do bruto confere" "$(sha256sum "$tmp/b" | cut -d' ' -f1)" "$(jq -r .dimensoes.custodia.valor.sha256_bruto "$tmp/e")"
check CA12 "custódia: hash da transcrição confere" "$(sha256sum "$fx/feliz/$SES/subagents/agent-a1.jsonl" | cut -d' ' -f1)" "$(jq -r .dimensoes.custodia.valor.sha256_transcricao "$tmp/e")"
check CA12 "custódia: saídas com modo 0600" "600 600" "$(stat -c %a "$tmp/b") $(stat -c %a "$tmp/e")"

# --- proveniência em todas as evidências -----------------------------------
check CA12 "proveniência: toda evidência tem as cinco chaves" 'true' "$(jq '[.dimensoes[] | keys == ["fonte","natureza","origem","valor","versao"]] | all' "$tmp/e")"
check CA12 "proveniência: valor não nulo vindo do artefato tem fonte, natureza e versão" 'true' \
  "$(jq '[.dimensoes | to_entries[] | select(.value.valor != null and (.key | IN("runtime_configurado","modelo_configurado") | not)) | .value | (.fonte != null and .natureza != null and .versao != null and .origem != null)] | all' "$tmp/e")"
check CA12 "proveniência: natureza sintética por padrão" '["sintetica"]' "$(jq -c '[.dimensoes[] | select(.valor != null and .natureza != "declarada") | .natureza] | unique' "$tmp/e")"
check CA12 "proveniência: versão é a do Claude Code lida da transcrição" '"2.1.0"' "$(j .dimensoes.identidade.versao)"
check CA12 "proveniência: origem tem caminho e hash" 'true' "$(jq '.dimensoes.identidade.origem | (.caminho | endswith("agent-a1.jsonl")) and (.sha256 | length == 64)' "$tmp/e")"
check CA12 "natureza nativa-observada só quando pedida" '["nativa-observada"]' "$(ext feliz --natureza nativa-observada >/dev/null; jq -c '[.dimensoes[] | select(.valor != null and .natureza != "declarada") | .natureza] | unique' "$tmp/e")"

# --- configurado × observado ------------------------------------------------
ext feliz --configurado-modelo claude-opus-sint >/dev/null
check CA12 "modelo: configurado igual ao observado, sem divergência" 'false' "$(j .modelo_divergente)"
check CA12 "modelo: configurado é declarado" '"declarada"' "$(j .dimensoes.modelo_configurado.natureza)"
ext feliz --configurado-modelo claude-sonnet-sint >/dev/null
check CA12 "modelo: configurado diferente do observado diverge" 'true' "$(j .modelo_divergente)"
check CA12 "modelo: divergência registrada sem mudar o status" '"succeeded"' "$(j .status)"
check CA12 "modelo: divergência vira motivo" '["modelo-divergente"]' "$(j .motivos)"
ext feliz >/dev/null
check CA12 "modelo: sem configurado, divergência desconhecida" 'null' "$(j .modelo_divergente)"
check CA12 "modelo: configurado ausente é evidência nula" '{"fonte":null,"natureza":null,"origem":null,"valor":null,"versao":null}' "$(jq -cS .dimensoes.modelo_configurado "$tmp/e")"
check CA12 "runtime: configurado é o --harness (declarado)" '"claude-code"' "$(j .dimensoes.runtime_configurado.valor)"
check CA12 "runtime: observado vem da transcrição" '"transcricao:version"' "$(j .dimensoes.runtime_observado.fonte)"

# --- um caso por linha da tabela de D15 ------------------------------------
caso() { # caso <nome> <status esperado> <motivos esperados> <bruto esperado> <CA>
  local rc; rc="$(ext "$1")"
  check "$5" "$1: sai com 0" 0 "$rc"
  check "$5" "$1: status" "$2" "$(j .status)"
  check "$5" "$1: motivos" "$3" "$(j .motivos)"
  check "$5" "$1: bruto" "$4" "$(tem_bruto)"
}
caso sessao-divergente        null              '["sessao-divergente"]' nao CA12
caso nonce-ausente            null              '["nonce-ausente"]' nao CA12
caso nonce-duplicado          null              '["nonce-duplicado"]' nao CA12
caso anterior-ao-lancamento   null              '["anterior-ao-lancamento"]' nao CA12
caso dois-blocos              null              '["blocos-multiplos"]' nao CA12
caso sem-bloco                null              '["bloco-ausente"]' nao CA12
caso formato-desconhecido     null              '["formato-desconhecido"]' nao CA12
caso sem-fim-de-turno         '"desconhecido"'  '["sem-fim-de-turno"]' sim CA12
caso sem-retorno-ao-pai       '"desconhecido"'  '["sem-retorno-ao-pai"]' sim CA12
caso retorno-com-erro         '"desconhecido"'  '["sem-retorno-ao-pai"]' sim CA12
caso truncado                 '"desconhecido"'  '["artefato-truncado","bloco-ausente","sem-fim-de-turno"]' nao CA12
caso parcial-teto-de-saida    '"parcial"'       '["bloco-ausente","sem-fim-de-turno","teto"]' nao CA12
caso parcial-teto-de-turnos   '"parcial"'       '["bloco-ausente","sem-fim-de-turno","sem-retorno-ao-pai","teto"]' nao CA12
caso modelo-nao-observavel    '"succeeded"'     '["modelo-nao-observavel"]' sim CA12
caso modelo-multiplo          '"succeeded"'     '["modelo-multiplo"]' sim CA12
caso bruto-nao-json           '"succeeded"'     '["bruto-nao-json"]' sim CA12

ext sem-bloco >/dev/null
check CA12 "sem-bloco: a mensagem final presente não basta" 'null' "$(j .status)"
ext sem-fim-de-turno >/dev/null
check CA12 "sem-fim-de-turno: com a última mensagem presente, nunca succeeded" '"desconhecido"' "$(j .status)"
check CA12 "sem-fim-de-turno: o gate não recebe identidade nula" '"a1"' "$(j .entrada_execucao.id)"
ext modelo-multiplo >/dev/null
check CA12 "modelo-multiplo: lista os dois, sem escolher" '["claude-opus-sint","claude-sonnet-sint"]' "$(j .dimensoes.modelo_observado.valor)"
ext modelo-nao-observavel >/dev/null
check CA12 "modelo-nao-observavel: {valor: null, fonte: null}" 'null null' "$(jq -r '.dimensoes.modelo_observado | "\(.valor) \(.fonte)"' "$tmp/e")"
ext bruto-nao-json >/dev/null
check CA12 "bruto-nao-json: validade falsa" 'false' "$(j .dimensoes.validade.valor)"
ext truncado >/dev/null
check CA12 "truncado: o truncamento do artefato fica registrado" 'true' "$(j .dimensoes.truncamento.valor.artefato_truncado)"
ext parcial-teto-de-saida >/dev/null
check CA12 "parcial: o teto fica registrado" 'true' "$(j .dimensoes.truncamento.valor.teto)"

# status nulo: o gate não recebe fonte nem id
ext sessao-divergente >/dev/null
check CA12 "status nulo: entrada_execucao sem fonte e sem id" '{"fonte":null,"id":null,"status":null}' "$(j .entrada_execucao)"

# sem reserva, sem sessão, fonte indisponível
ext feliz >/dev/null
rm -f "$tmp/b" "$tmp/e"
check CA12 "sem --reserva: status null" 'null' "$(python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$fx/feliz/$SES" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" >/dev/null 2>&1; j .status)"
check CA12 "sem --reserva: motivo reserva-ausente" '["reserva-ausente"]' "$(j .motivos)"
check CA12 "sem CLAUDE_CODE_SESSION_ID: status null e motivo" '[null,true]' \
  "$(env -u CLAUDE_CODE_SESSION_ID python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$fx/feliz/$SES" --reserva "$fx/feliz/reserva.json" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" >/dev/null 2>&1; jq -c '[.status,(.motivos | index("sessao-nao-informada") != null)]' "$tmp/e")"
check CA12 "outra sessão no ambiente: status null e motivo" '[null,true]' \
  "$(CLAUDE_CODE_SESSION_ID=outra python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$fx/feliz/$SES" --reserva "$fx/feliz/reserva.json" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" >/dev/null 2>&1; jq -c '[.status,(.motivos | index("sessao-divergente") != null)]' "$tmp/e")"
rm -f "$tmp/b" "$tmp/e"
rc="$(python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$tmp/inexistente" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
check CA12 "fonte indisponível: sai com 7" 7 "$rc"
check CA12 "fonte indisponível: status null e motivo" '[null,["fonte-indisponivel"]]' "$(jq -c '[.status,.motivos]' "$tmp/e")"
check CA12 "fonte indisponível: nenhuma evidência inventada" 'true' "$(jq '[.dimensoes | to_entries[] | select(.key | IN("runtime_configurado") | not) | .value.valor == null] | all' "$tmp/e")"
rc="$(python3 "$script" extract --harness claude-code --nonce "$NONCE" --transcricao "$tmp/nao-existe.jsonl" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
check CA12 "transcrição inexistente: sai com 7" 7 "$rc"

# --transcricao isolada: sem o diretório da sessão, a unicidade não se verifica
rc="$(python3 "$script" extract --harness claude-code --nonce "$NONCE" --transcricao "$fx/feliz/$SES/subagents/agent-a1.jsonl" --reserva "$fx/feliz/reserva.json" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
check CA12 "--transcricao no layout da sessão: succeeded" '0 "succeeded"' "$rc $(j .status)"
cp "$fx/feliz/$SES/subagents/agent-a1.jsonl" "$tmp/solta.jsonl"
python3 "$script" extract --harness claude-code --nonce "$NONCE" --transcricao "$tmp/solta.jsonl" --reserva "$fx/feliz/reserva.json" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null
check CA12 "--transcricao solta: sessão fora do caminho e unicidade não verificável, status null" 'null' "$(j .status)"
check CA12 "--transcricao solta: motivo unicidade-nao-verificavel" 'sim' "$(jq -r '.motivos | index("unicidade-nao-verificavel") != null | if . then "sim" else "nao" end' "$tmp/e")"

# --- OpenCode e Antigravity (CA13) -----------------------------------------
for h in opencode antigravity; do
  rm -f "$tmp/b" "$tmp/e"
  rc="$(python3 "$script" extract --harness $h --nonce "$NONCE" --transcricao "$fx/$h-feliz/sessao.json" --reserva "$fx/$h-feliz/reserva.json" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
  check CA13 "$h: sai com 0" 0 "$rc"
  check CA13 "$h: o leitor concluiria succeeded, mas o status oficial é null" '[null,"succeeded"]' "$(jq -c '[.status,.status_leitor]' "$tmp/e")"
  check CA13 "$h: suporte nao-comprovado" '"nao-comprovado"' "$(j .suporte)"
  check CA13 "$h: motivo suporte-nao-comprovado" 'true' "$(jq '.motivos | index("suporte-nao-comprovado") != null' "$tmp/e")"
  check CA13 "$h: toda evidência é sintética" '["sintetica"]' "$(jq -c '[.dimensoes[] | select(.valor != null and .natureza != "declarada") | .natureza] | unique' "$tmp/e")"
  check CA13 "$h: proveniência completa" 'true' "$(jq '[.dimensoes | to_entries[] | select(.value.valor != null and (.key | IN("runtime_configurado") | not)) | .value | (.fonte != null and .natureza != null and .versao != null and .origem != null)] | all' "$tmp/e")"
  check CA13 "$h: bruto só o bloco json" '{"kind":"review_result","version":1,"veredito":"aprovado"}' "$(cat "$tmp/b")"
  check CA13 "$h: sem gate (entrada_execucao sem id)" '{"fonte":null,"id":null,"status":null}' "$(j .entrada_execucao)"
  rc="$(python3 "$script" extract --harness $h --nonce "$NONCE" --transcricao "$fx/$h-feliz/sessao.json" --natureza nativa-observada --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
  check CA13 "$h: natureza nativa-observada é recusada (uso)" 2 "$rc"
  rc="$(python3 "$script" extract --harness $h --nonce "$NONCE" --dir "$fx" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
  check CA13 "$h: --dir é recusado (uso)" 2 "$rc"
  python3 "$script" extract --harness $h --nonce "$NONCE" --transcricao "$fx/$h-feliz/sessao.json" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null
  check CA13 "$h: sem reserva, o leitor não conclui" '[null,null]' "$(jq -c '[.status,.status_leitor]' "$tmp/e")"
done
rc="$(python3 "$script" extract --harness opencode --nonce "$NONCE" --transcricao "$fx/opencode-formato-desconhecido/sessao.json" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
check CA13 "opencode: formato desconhecido, sai com 0 e status null" '0 [null,["formato-desconhecido","suporte-nao-comprovado"]]' "$rc $(jq -c '[.status,.motivos]' "$tmp/e")"
rc="$(python3 "$script" extract --harness antigravity --nonce "$NONCE" --transcricao "$fx/opencode-feliz/sessao.json" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
check CA13 "antigravity lendo o formato do opencode: formato desconhecido" '0 null' "$rc $(j .status)"

# --- uso, Codex, determinismo ----------------------------------------------
rc="$(python3 "$script" extract --harness codex --nonce "$NONCE" --transcricao "$fx/feliz/$SES/subagents/agent-a1.jsonl" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>"$tmp/err"; echo $?)"
check CA13 "codex: recusado com 2" 2 "$rc"
check CA13 "codex: erro diz que o executor está bloqueado" 'sim' "$(grep -q 'bloqueado' "$tmp/err" && echo sim || echo nao)"
rc="$(python3 "$script" extract --harness claude-code --nonce curto --dir "$fx/feliz/$SES" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
check CA12 "nonce malformado: uso (2)" 2 "$rc"
rc="$(python3 "$script" extract --harness claude-code --nonce "$NONCE" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
check CA12 "sem --transcricao nem --dir: uso (2)" 2 "$rc"
rc="$(python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$fx/feliz/$SES" --transcricao x --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
check CA12 "--transcricao e --dir juntos: uso (2)" 2 "$rc"
rc="$(python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$fx/feliz/$SES" 2>/dev/null; echo $?)"
check CA12 "sem as saídas: uso (2)" 2 "$rc"
rc="$(python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$fx/feliz/$SES" --saida-bruto "$tmp/sem/b" --saida-execucao "$tmp/sem/e" 2>/dev/null; echo $?)"
check CA12 "diretório de saída inexistente: uso (2)" 2 "$rc"
rc="$(python3 "$script" 2>/dev/null; echo $?)"
check CA12 "sem subcomando: uso (2)" 2 "$rc"

for caso in feliz truncado modelo-multiplo; do
  ext "$caso" --configurado-modelo claude-opus-sint >/dev/null; cp "$tmp/e" "$tmp/e1"; [[ -f "$tmp/b" ]] && cp "$tmp/b" "$tmp/b1" || rm -f "$tmp/b1"
  ext "$caso" --configurado-modelo claude-opus-sint >/dev/null
  check CA12 "determinismo ($caso): duas execuções, saída idêntica" 'sim' "$(cmp -s "$tmp/e" "$tmp/e1" && { [[ ! -f "$tmp/b1" ]] || cmp -s "$tmp/b" "$tmp/b1"; } && echo sim || echo nao)"
done

# bruto antigo não sobrevive a uma extração sem bruto
ext feliz >/dev/null
rc="$(python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$fx/sem-bloco/$SES" --reserva "$fx/sem-bloco/reserva.json" --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>/dev/null; echo $?)"
check CA12 "bruto de uma extração anterior é apagado quando não há bruto" 'nao' "$(tem_bruto)"

# --- C262-01: transcrição do Claude Code 2.1.332 (registros auxiliares) -----
# A fixture cc-2.1.332 é sintética: reproduz só a estrutura observada (tipos de registro e
# presença de campos), com valores inventados. As variantes saem de cópias em $tmp.
cc="$fx/cc-2.1.332"; sub="$SES/subagents/agent-a7.jsonl"
variante() { # variante <nome> <filtro jq -s que recebe as linhas e devolve as linhas>
  rm -rf "$tmp/v-$1"; cp -r "$cc" "$tmp/v-$1"
  jq -s -c "$2 | .[]" "$cc/$sub" >"$tmp/v-$1/$sub"
}
extv() { # extv <dir da variante>: extrai e imprime o código
  rm -f "$tmp/b" "$tmp/e"
  python3 "$script" extract --harness claude-code --nonce "$NONCE" --dir "$1/$SES" --reserva "$1/reserva.json" \
    --saida-bruto "$tmp/b" --saida-execucao "$tmp/e" 2>"$tmp/err"; echo $?
}
check C262-01 "2.1.332: sai com 0" 0 "$(extv "$cc")"
check C262-01 "2.1.332: succeeded só pelos sinais positivos" '["succeeded",[],{"fim_de_turno":true,"retorno_ao_pai":true},{"blocos":1,"subagentes":1}]' \
  "$(jq -c '[.status,.motivos,.dimensoes.conclusao.valor,.dimensoes.unicidade.valor]' "$tmp/e")"
check C262-01 "2.1.332: versão lida da transcrição" '"2.1.332"' "$(j .dimensoes.runtime_observado.versao)"
check C262-01 "2.1.332: hash da transcrição sobre o arquivo inteiro, com os auxiliares" \
  "$(sha256sum "$cc/$sub" | cut -d' ' -f1)" "$(jq -r .dimensoes.custodia.valor.sha256_transcricao "$tmp/e")"
check C262-01 "2.1.332: a fixture tem registros auxiliares sem timestamp nem version" 'true' \
  "$(jq -s '[.[] | select(.type == "data-flow-records" or .type == "api-request-blob") | (has("timestamp") or has("version"))] | (length > 0 and (any | not))' "$cc/$sub")"
cp "$tmp/b" "$tmp/b-cc"; sha_cc="$(jq -r .dimensoes.custodia.valor.sha256_bruto "$tmp/e")"

variante sem-aux 'map(select(.type != "data-flow-records" and .type != "api-request-blob"))'
check C262-01 "sem os auxiliares: mesmo status e mesmo bruto" "succeeded $sha_cc" "$(extv "$tmp/v-sem-aux" >/dev/null; jq -r '"\(.status) \(.dimensoes.custodia.valor.sha256_bruto)"' "$tmp/e")"
check C262-01 "sem os auxiliares: bruto byte a byte igual" 'sim' "$(cmp -s "$tmp/b" "$tmp/b-cc" && echo sim || echo nao)"
variante aux-inicio '[{"type":"api-request-blob","sessionId":"'"$SES"'","agentId":"a7","hash":"5"}] + .'
check C262-01 "auxiliar antes da primeira mensagem: succeeded, mesmo bruto" "succeeded $sha_cc" "$(extv "$tmp/v-aux-inicio" >/dev/null; jq -r '"\(.status) \(.dimensoes.custodia.valor.sha256_bruto)"' "$tmp/e")"
variante aux-fim '. + [{"type":"api-request-blob","sessionId":"'"$SES"'","agentId":"a7","hash":"6"},{"type":"data-flow-records","sessionId":"'"$SES"'","agentId":"a7","records":[],"v":1}]'
check C262-01 "auxiliares depois da mensagem final: succeeded, mesmo bruto" "succeeded $sha_cc" "$(extv "$tmp/v-aux-fim" >/dev/null; jq -r '"\(.status) \(.dimensoes.custodia.valor.sha256_bruto)"' "$tmp/e")"
variante aux-com-versao '. + [{"type":"api-request-blob","sessionId":"'"$SES"'","agentId":"a7","version":"2.1.332","timestamp":"2026-01-01T10:00:21.000Z","hash":"7"}]'
check C262-01 "auxiliar com timestamp e version iguais: succeeded" '"succeeded"' "$(extv "$tmp/v-aux-com-versao" >/dev/null; j .status)"
check C262-01 "mensagem final em dois pedaços, bloco no último: succeeded" 'true' \
  "$(jq -s '[.[] | select(.type == "assistant") | .message.id] | .[-1] == .[-2]' "$cc/$sub")"
check C262-01 "sessão pai com tipos novos sem timestamp: retorno ao pai encontrado" 'true' \
  "$(extv "$cc" >/dev/null; jq '.dimensoes.conclusao.valor.retorno_ao_pai' "$tmp/e")"

# negativos: falham fechados
variante tipo-novo '. + [{"type":"tipo-novo","sessionId":"'"$SES"'","agentId":"a7"}]'
check C262-01 "tipo desconhecido sem timestamp: formato-desconhecido" '[null,["formato-desconhecido"],"nao"]' \
  "$(extv "$tmp/v-tipo-novo" >/dev/null; jq -c --arg b "$(tem_bruto)" '[.status,.motivos,$b]' "$tmp/e")"
variante aux-outra-sessao '. + [{"type":"api-request-blob","sessionId":"5e55a110-0000-4000-8000-000000000099","agentId":"a7","hash":"8"}]'
check C262-01 "auxiliar de outra sessão: sessao-divergente" '[null,true]' \
  "$(extv "$tmp/v-aux-outra-sessao" >/dev/null; jq -c '[.status,(.motivos | index("sessao-divergente") != null)]' "$tmp/e")"
variante aux-outro-agente '. + [{"type":"data-flow-records","sessionId":"'"$SES"'","agentId":"a8","records":[],"v":1}]'
check C262-01 "auxiliar de outro agente: agentes-multiplos-no-arquivo" '[null,["agentes-multiplos-no-arquivo"]]' \
  "$(extv "$tmp/v-aux-outro-agente" >/dev/null; jq -c '[.status,.motivos]' "$tmp/e")"
variante aux-outra-versao '. + [{"type":"api-request-blob","sessionId":"'"$SES"'","agentId":"a7","version":"2.1.400","hash":"9"}]'
check C262-01 "auxiliar com version diferente: formato-desconhecido" '[null,["formato-desconhecido"]]' \
  "$(extv "$tmp/v-aux-outra-versao" >/dev/null; jq -c '[.status,.motivos]' "$tmp/e")"
variante aux-ts-invalido '. + [{"type":"api-request-blob","sessionId":"'"$SES"'","agentId":"a7","timestamp":"ontem","hash":"a"}]'
check C262-01 "auxiliar com timestamp inválido: formato-desconhecido" '[null,["formato-desconhecido"]]' \
  "$(extv "$tmp/v-aux-ts-invalido" >/dev/null; jq -c '[.status,.motivos]' "$tmp/e")"
variante aux-sem-sessao '. + [{"type":"api-request-blob","agentId":"a7","hash":"b"}]'
check C262-01 "auxiliar sem sessionId: formato-desconhecido" '[null,["formato-desconhecido"]]' \
  "$(extv "$tmp/v-aux-sem-sessao" >/dev/null; jq -c '[.status,.motivos]' "$tmp/e")"
check C262-01 "arquivo só com auxiliares: formato não reconhecido" 'None' \
  "$(python3 - "$script" "$SES" <<'PY'
import importlib.util, sys
s = importlib.util.spec_from_file_location("rx", sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
aux = [{"type": "api-request-blob", "sessionId": sys.argv[2], "agentId": "a7", "hash": "c"},
       {"type": "data-flow-records", "sessionId": sys.argv[2], "agentId": "a7", "records": [], "v": 1}]
print(m.validar_formato(aux))
PY
)"
variante bloco-no-pedaco-anterior '(map(select(.type == "assistant" and .message.stop_reason == "end_turn")) | .[0].message.content[0].text) as $t
  | map(if .type == "assistant" and .message.id == "msg_2" then
      (if .message.stop_reason == "end_turn" then .message.content = [{"type":"text","text":"fim"}] else .message.content = [{"type":"text","text":$t}] end)
    else . end)'
check C262-01 "bloco só no pedaço anterior da mensagem final: bloco-ausente" '[null,["bloco-ausente"],"nao"]' \
  "$(extv "$tmp/v-bloco-no-pedaco-anterior" >/dev/null; jq -c --arg b "$(tem_bruto)" '[.status,.motivos,$b]' "$tmp/e")"
rm -rf "$tmp/v-trunc"; cp -r "$cc" "$tmp/v-trunc"; printf '{"type":"api-request-blob","sessionId":"%s","agentId":"a7","ha' "$SES" >>"$tmp/v-trunc/$sub"
check C262-01 "auxiliar final truncado: artefato-truncado, nunca succeeded, sem bruto" '["desconhecido",true,"nao"]' \
  "$(extv "$tmp/v-trunc" >/dev/null; jq -c --arg b "$(tem_bruto)" '[.status,(.motivos | index("artefato-truncado") != null),$b]' "$tmp/e")"

# --- D43 (CA28): atribuição comprovada com a extração falhando --------------------------------
# Com o formato não reconhecido, o extract comprova agente, sessão, reserva, retorno ao pai e
# completude pelas linhas que trazem os campos; o status continua null e os motivos não mudam.
dims43='[.status,.motivos,(.dimensoes.identidade.valor!=null),(.dimensoes.sessao.valor!=null),(.dimensoes.reserva.valor!=null),.dimensoes.conclusao.valor.retorno_ao_pai,.dimensoes.unicidade.valor.subagentes,.dimensoes.truncamento.valor.artefato_truncado,.dimensoes.runtime_observado.versao]'
variante d43-tipo 'map(if .type=="attachment" then del(.timestamp) else . end)'
check CA28 "formato-desconhecido: status null, a atribuição, o retorno ao pai e a completude comprovados, versão nula" \
  '[null,["formato-desconhecido"],true,true,true,true,1,false,null]' "$(extv "$tmp/v-d43-tipo" >/dev/null; jq -c "$dims43" "$tmp/e")"
check CA28 "formato-desconhecido: sem bruto" 'nao' "$(tem_bruto)"
check CA28 "a releitura dos bytes pelo mesmo leitor reproduz o agente e o motivo" '["a7","formato-desconhecido"]' \
  "$(python3 -I - "$script" "$tmp/v-d43-tipo/$sub" "$NONCE" <<'PY2'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("m", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
at = m.atribuicao_do_artefato(open(sys.argv[2], "rb").read(), sys.argv[3])
print(json.dumps([at["agente"], at["motivo"]], separators=(",", ":")))
PY2
)"
variante d43-agentes 'map(if .type=="attachment" then del(.timestamp) else . end) | (.[1].agentId="outro")'
check CA28 "formato-desconhecido com dois agentes no arquivo: nada de atribuição" '[null,false,false,false]' \
  "$(extv "$tmp/v-d43-agentes" >/dev/null; jq -c '[.status,(.dimensoes.identidade.valor!=null),(.dimensoes.reserva.valor!=null),(.dimensoes.conclusao.valor!=null)]' "$tmp/e")"
variante d43-sessao 'map(if .type=="attachment" then del(.timestamp) else . end) | (.[2].sessionId="outra")'
check CA28 "formato-desconhecido com duas sessões no arquivo: nada de atribuição" '[false,false]' \
  "$(extv "$tmp/v-d43-sessao" >/dev/null; jq -c '[(.dimensoes.sessao.valor!=null),(.dimensoes.conclusao.valor!=null)]' "$tmp/e")"
variante d43-trunc 'map(if .type=="attachment" then del(.timestamp) else . end)'; printf '{"type":"api-request-blob","se' >>"$tmp/v-d43-trunc/$sub"
check CA28 "formato-desconhecido com linha truncada: completude não comprovada, nada de atribuição" '[false,null]' \
  "$(extv "$tmp/v-d43-trunc" >/dev/null; jq -c '[(.dimensoes.identidade.valor!=null),.dimensoes.truncamento.valor]' "$tmp/e")"
variante d43-nonce 'map(if .type=="attachment" then del(.timestamp) else . end) | (.[0].message.content |= (if type=="string" then sub("'"$NONCE"'";"x") else map(if .type=="text" then .text|=sub("'"$NONCE"'";"x") else . end) end))'
check CA28 "formato-desconhecido sem o nonce na primeira mensagem: nada de atribuição" 'false' \
  "$(extv "$tmp/v-d43-nonce" >/dev/null; jq -c '(.dimensoes.reserva.valor!=null) or (.dimensoes.identidade.valor!=null)' "$tmp/e")"
variante d43-pai 'map(if .type=="attachment" then del(.timestamp) else . end)'
jq -c 'select((.toolUseResult.agentId? // "") != "a7")' "$tmp/v-d43-pai/$SES.jsonl" >"$tmp/pai" && mv "$tmp/pai" "$tmp/v-d43-pai/$SES.jsonl"
check CA28 "formato-desconhecido sem retorno à sessão pai: retorno_ao_pai false" 'false' \
  "$(extv "$tmp/v-d43-pai" >/dev/null; jq -c '.dimensoes.conclusao.valor.retorno_ao_pai' "$tmp/e")"
CLAUDE_CODE_SESSION_ID=outra-sessao extv "$tmp/v-d43-tipo" >/dev/null
check CA28 "formato-desconhecido com outra sessão no ambiente: sessão e retorno não comprovados" '[false,false]' \
  "$(jq -c '[(.dimensoes.sessao.valor!=null),.dimensoes.conclusao.valor.retorno_ao_pai]' "$tmp/e")"

check CA9 "consumo distingue cache, cobertura, zero conhecido e informação indisponível" "72173 10112 parcial 10" \
  "$(python3 -I - "$script" <<'PYTEST'
import runpy
import sys

consumo = runpy.run_path(sys.argv[1])["resumir_consumo"]
usage = dict(input_tokens=6, cache_creation_input_tokens=35733,
             cache_read_input_tokens=26328, output_tokens=10106)
linha = {"type": "assistant", "message": {"id": "msg-fixture", "usage": usage}}
resumo = consumo([linha, linha], None, None)
assert resumo["entrada_sem_cache"] == 6 and resumo["criacao_cache"] == 35733
assert resumo["leitura_cache"] == 26328 and resumo["saida"] == 10106
assert resumo["custo_usd_informado"] is None and resumo["cota_plano"] is None
parcial = consumo([{"type": "assistant", "message": {"id": "z", "usage":
                  {"input_tokens": 0, "output_tokens": 10}}}], None, None)
assert parcial["entrada_sem_cache"] == 0 and parcial["leitura_cache"] is None
assert parcial["total_derivado"] is None and parcial["subtotal_sem_cache"] == 10
assert resumo["total_derivado"] - 40000 == 32173
print(resumo["total_derivado"], resumo["subtotal_sem_cache"], parcial["cobertura"], parcial["subtotal_sem_cache"])
PYTEST
)"

check R1 "Bash: somente false booleano e atribuição inequívoca dão crédito" "ok" \
  "$(python3 -I - "$script" <<'PYTEST'
import runpy
import sys

observados = runpy.run_path(sys.argv[1])["comandos_observados"]
cmd = {"type": "assistant", "message": {"role": "assistant", "content": [
    {"type": "tool_use", "id": "u1", "name": "Bash", "input": {"command": "make test"}}]}}
outro = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "id": "u1", "name": "Read", "input": {}}]}}

def retorno(**campos):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "u1", "content": "ok", **campos}]}}

sucesso = retorno(is_error=False)
assert len(observados([cmd, sucesso])) == 1
for valor in (True, None, 0, 1, 0.0, "false", "", [], {}):
    assert observados([cmd, retorno(is_error=valor)]) == [], valor
assert observados([cmd, retorno()]) == []
assert observados([sucesso, cmd]) == []
assert observados([cmd, outro, sucesso]) == []
assert observados([cmd, sucesso, sucesso]) == []
assert observados([cmd, {**sucesso, "type": "assistant"}]) == []
print("ok")
PYTEST
)"

echo
echo "$((total - failures))/$total ok"
[[ "$failures" -eq 0 ]]
