#!/usr/bin/env bash
# Testes do scripts/review-result.py (SPEC-134, CA1 a CA15).
#
# Tudo roda em diretórios temporários: repositórios de projeto montados aqui,
# custódias locais e `origin` bare temporários. Nenhum teste fala com um
# remoto real nem com a rede, e nenhum chama modelo.
#
# Uso: bash scripts/test-review-result.sh
set -uo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
script="$raiz/scripts/review-result.py"
fx="$raiz/scripts/fixtures/review-result"
tmp="$(mktemp -d)"
trap 'chmod -R u+w "$tmp" 2>/dev/null; rm -rf "$tmp"' EXIT
chmod 700 "$tmp"

# git dos próprios testes: sem configuração do usuário
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_AUTHOR_NAME=teste GIT_AUTHOR_EMAIL=teste@exemplo.invalid
export GIT_COMMITTER_NAME=teste GIT_COMMITTER_EMAIL=teste@exemplo.invalid
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE

total=0
failures=0
check() { # check <CA> <descrição> <esperado> <obtido>
  total=$((total + 1))
  if [[ "$4" == "$3" ]]; then printf 'ok      %-4s %s\n' "$1" "$2"
  else failures=$((failures + 1)); printf 'FALHOU  %-4s %s\n        esperado: %s\n        obtido:   %s\n' "$1" "$2" "$3" "$4"; fi
}

rr() { python3 "$script" "$@"; }
# rc <comando...>: roda, guarda stdout em $tmp/out e stderr em $tmp/err, imprime o código
rc() { "$@" >"$tmp/out" 2>"$tmp/err"; echo $?; }
# codigos: os códigos de "invalido: <código>" do último validate, únicos e ordenados
codigos() { grep -o '^invalido: [a-z-]*' "$tmp/out" | cut -d' ' -f2 | sort -u | paste -sd, -; }
tem() { grep -qF -- "$1" "$2" && echo sim || echo nao; }
# jm <entrada> <filtro jq> <saída>
jm() { jq "$2" "$1" >"$3"; }
nova_custodia() { mktemp -d "$tmp/custodia-XXXXXX"; }
exportar() { # exportar <custódia> [<remoto>] -> imprime a pasta do histórico
  local d; d="$(mktemp -u "$tmp/hist-XXXXXX")"
  if [[ -n "${2:-}" ]]; then rr store get --custodia "$1" --remoto "$2" --issue 900 --serie "$serie" --destino "$d" >/dev/null 2>"$tmp/err-exp"
  else rr store get --custodia "$1" --issue 900 --serie "$serie" --destino "$d" >/dev/null 2>"$tmp/err-exp"; fi
  mkdir -p "$d"; echo "$d"
}
serie="feat/900-issue-state-json"
Z40=0000000000000000000000000000000000000000
S6=6666666666666666666666666666666666666666

# Os exemplos do ADR, como o julgador os devolve (campos da coordenação nulos)
jm "$fx/adr-0024-r1.json" '.validade=null|.gate=null' "$tmp/j1.json"
jm "$fx/adr-0024-r2.json" '.validade=null|.gate=null' "$tmp/j2.json"
e1="$fx/entrada-r1.json"
e2="$fx/entrada-r2.json"
pol="$fx/politica-privada.json"

echo "== CA1: estrutura e limites"
check CA1 "exemplo da rodada 1 do ADR 0024 é válido" 0 "$(rc rr validate --fase coordenacao "$fx/adr-0024-r1.json")"
check CA1 "exemplo da rodada 2 do ADR 0024 é válido com a rodada 1 como anterior" 0 \
  "$(rc rr validate --fase coordenacao --anterior "$fx/adr-0024-r1.json" "$fx/adr-0024-r2.json")"
check CA1 "rodada 2 sem o anterior não é válida" "1" "$(rc rr validate --fase coordenacao "$fx/adr-0024-r2.json")"

printf '{"kind":"review_result","kind":"review_result"}' >"$tmp/dup.json"
check CA1 "chave duplicada" "1 chave-duplicada" "$(rc rr validate "$tmp/dup.json") $(codigos)"
sed 's/"rodada": 1,/"rodada": NaN,/' "$tmp/j1.json" >"$tmp/nan.json"
check CA1 "NaN" "1 numero" "$(rc rr validate "$tmp/nan.json") $(codigos)"
sed 's/"rodada": 1,/"rodada": Infinity,/' "$tmp/j1.json" >"$tmp/inf.json"
check CA1 "Infinity" "1 numero" "$(rc rr validate "$tmp/inf.json") $(codigos)"
python3 -c 'import json;print("["*65+"]"*65)' >"$tmp/prof.json"
check CA1 "profundidade acima de 64" "1 limite-profundidade" "$(rc rr validate "$tmp/prof.json") $(codigos)"
python3 -c 'print("["+",".join(["0"]*100001)+"]")' >"$tmp/elem.json"
check CA1 "mais de 100.000 elementos" "1 limite-elementos" "$(rc rr validate "$tmp/elem.json") $(codigos)"
python3 -c 'import sys;sys.stdout.write(" "*(4*1024*1024)+"{}")' >"$tmp/grande.json"
check CA1 "acima de 4 MiB" "1 limite-tamanho" "$(rc rr validate "$tmp/grande.json") $(codigos)"
jm "$tmp/j1.json" '.evidencias[0].resumo="x"*2001' "$tmp/t.json"
check CA1 "texto livre acima de 2.000 caracteres" "1 limite-texto" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.evidencias[0].resumo="x"*2000' "$tmp/t.json"
check CA1 "texto livre com 2.000 caracteres passa" 0 "$(rc rr validate --entrada "$e1" "$tmp/t.json")"
python3 -c 'print("["*64+"]"*64)' >"$tmp/prof64.json"
check CA1 "profundidade 64 não estoura o limite" nao "$(rc rr validate "$tmp/prof64.json" >/dev/null; tem limite-profundidade "$tmp/out")"
python3 -c 'print("["+",".join(["0"]*99999)+"]")' >"$tmp/elem100k.json"
check CA1 "100.000 elementos não estouram o limite" nao "$(rc rr validate "$tmp/elem100k.json" >/dev/null; tem limite-elementos "$tmp/out")"
jm "$tmp/j1.json" '.evidencias[0].resumo="linha 1\nlinha 2\tcom tab"' "$tmp/t.json"
check CA1 "texto livre aceita \\n e \\t" 0 "$(rc rr validate --entrada "$e1" "$tmp/t.json")"
jm "$tmp/j1.json" '.evidencias[0].resumo="sino \u0007"' "$tmp/t.json"
check CA1 "caractere de controle em texto livre" "1 controle" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.evidencias[1].escopo=["scripts/a\nb.sh"]' "$tmp/t.json"
check CA1 "quebra de linha em caminho" "1 controle" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.head="1111111111111111111111111111111111111111\n"' "$tmp/t.json"
check CA1 "controle em SHA" "1" "$(rc rr validate "$tmp/t.json")"
jm "$tmp/j1.json" '.evidencias[0].escopo_completo=1' "$tmp/t.json"
check CA1 "booleano estrito (1 não é true)" "1 tipo" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.rodada=true' "$tmp/t.json"
check CA1 "inteiro estrito (true não é 1)" "1 tipo" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.rodada=0' "$tmp/t.json"
check CA1 "rodada 0 fora do intervalo" "1 intervalo" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.rodada=1000' "$tmp/t.json"
check CA1 "rodada 1000 fora do intervalo" "1 intervalo" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.evidencias[0].exit_code=256' "$tmp/t.json"
check CA1 "exit_code 256 fora do intervalo" "1 intervalo" "$(rc rr validate "$tmp/t.json") $(codigos)"
sed 's/"suíte inteira"/"\\ud800"/' "$tmp/j1.json" >"$tmp/t.json"
check CA1 "surrogate isolado" "1 unicode" "$(rc rr validate "$tmp/t.json") $(codigos)"
printf '{"kind":"review_result","x":"\xff"}' >"$tmp/t.json"
check CA1 "bytes que não são UTF-8" "1 unicode" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.extra=1' "$tmp/t.json"
check CA1 "campo desconhecido" "1 esquema" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.version=2' "$tmp/t.json"
check CA1 "version 2" "1 versao" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.version=true' "$tmp/t.json"
check CA1 "version true não é 1" "1 versao" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.evidencias[1].natureza="comportamento"' "$tmp/t.json"
check CA1 "natureza incompatível com o tipo" "1 esquema" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$e1" '.motivo_rodada="outro"' "$tmp/t.json"
check CA1 "review_input fora do esquema" 1 "$(rc rr validate --entrada "$tmp/t.json" "$tmp/j1.json")"
check CA1 "argumento inválido é erro de uso" 2 "$(rc rr validate)"

echo "== CA2: coerência com o review_input e com o anterior"
check CA2 "rodada 1 do julgador coerente com a entrada" 0 "$(rc rr validate --entrada "$e1" "$tmp/j1.json")"
check CA2 "rodada 2 do julgador coerente com a entrada e o anterior" 0 \
  "$(rc rr validate --entrada "$e2" --anterior "$tmp/j1.json" "$tmp/j2.json")"
check CA2 "campos da coordenação preenchidos pelo julgador" "1 campo-da-coordenacao" \
  "$(rc rr validate "$fx/adr-0024-r1.json") $(codigos)"
jm "$tmp/j1.json" '.conta_como_correcao=false' "$tmp/t.json"
check CA2 "conta_como_correcao preenchido pelo julgador" "1 campo-da-coordenacao" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$e1" '.cas_esperados+=["CA4"]' "$tmp/t.json"
check CA2 "cas diferente dos CAs esperados" "1 cas-incompletos" "$(rc rr validate --entrada "$tmp/t.json" "$tmp/j1.json") $(codigos)"
jm "$e1" '.execucao.status="failed"' "$tmp/t.json"
check CA2 "execução que não terminou succeeded (C18)" "1 execucao" "$(rc rr validate --entrada "$tmp/t.json" "$tmp/j1.json") $(codigos)"
jm "$e1" '.execucao=null' "$tmp/t.json"
check CA2 "execução ausente nunca vale como succeeded" "1 execucao" "$(rc rr validate --entrada "$tmp/t.json" "$tmp/j1.json") $(codigos)"
jm "$e1" ".head=\"$S6\"" "$tmp/t.json"
check CA2 "head diferente do fixado" sim "$(rc rr validate --entrada "$tmp/t.json" "$tmp/j1.json" >/dev/null; tem 'invalido: head ' "$tmp/out")"
jm "$tmp/j1.json" '.arvore.status_depois="?? scripts/tmp_fix.py"' "$tmp/t.json"
check CA2 "escrita na árvore durante a rodada (C9)" sim "$(rc rr validate "$tmp/t.json" >/dev/null; tem 'invalido: arvore' "$tmp/out")"
jm "$e1" '.spec.blob="6666666666666666666666666666666666666666"' "$tmp/t.json"
check CA2 "spec julgada diferente da entrada" "1 spec" "$(rc rr validate --entrada "$tmp/t.json" "$tmp/j1.json") $(codigos)"
jm "$tmp/j1.json" '.cas[0].evidencias=["E1","E99"]' "$tmp/t.json"
check CA2 "referência a evidência inexistente" "1 ref-evidencia" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.evidencias[1].id="E1"' "$tmp/t.json"
check CA2 "ID de evidência duplicado" sim "$(rc rr validate "$tmp/t.json" >/dev/null; tem id-duplicado "$tmp/out")"
jm "$tmp/j1.json" '.veredito="aprovar"' "$tmp/t.json"
check CA2 "veredito diferente do recalculado" "1 veredito-incoerente" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.cas[0].evidencias=["E2"]' "$tmp/t.json"
check CA2 "CA automatizado atendido só com leitura (C6)" "1 ca-incoerente" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.evidencias+=[{"id":"E7","tipo":"anotacao-implementar","natureza":"comportamento","teste":"t","erro":"e","reproduzida":false,"head":.head,"base_sha":.base.sha,"escopo":["**"],"escopo_completo":true,"motivo_escopo":"m","produzida_por":"julgador","reaproveitada_de":null}] | .cas[0].evidencias+=["E7"]' "$tmp/t.json"
check CA2 "anotacao-implementar fora da prova do bug (I1)" "1 ca-incoerente" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j2.json" 'del(.achados[1])' "$tmp/t.json"
check CA2 "achado da rodada anterior some (C19)" sim "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json" >/dev/null; tem achado-sumiu "$tmp/out")"
jm "$tmp/j2.json" '.achados[1].id="A9"' "$tmp/t.json"
check CA2 "achado muda de ID" sim "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json" >/dev/null; tem achado-id-alterado "$tmp/out")"
jm "$tmp/j2.json" '.achados[0].historico[0].motivo="outro"' "$tmp/t.json"
check CA2 "histórico anterior alterado" "1 historico-alterado" "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json") $(codigos)"
jm "$tmp/j2.json" '.evidencias_invalidadas+=[{"id":"E99","regras":["I5"]}]' "$tmp/t.json"
check CA2 "invalidada que não existe no anterior (C21)" "1 ref-invalidada" "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json") $(codigos)"
jm "$tmp/j2.json" '.evidencias_invalidadas|=map(select(.id!="E6"))' "$tmp/t.json"
check CA2 "evidência anterior sem destino" "1 ref-invalidada" "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json") $(codigos)"
jm "$tmp/j2.json" '.evidencias[0].trecho="outro"' "$tmp/t.json"
check CA2 "reaproveitada diferente da original" "1 ref-reaproveitada" "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json") $(codigos)"
jm "$tmp/j2.json" '.achados[3].expansao=null' "$tmp/t.json"
check CA2 "achado novo fora do intervalo sem expansão (C16)" "1 expansao" "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json") $(codigos)"
jm "$tmp/j2.json" '.resultado_anterior.rodada=7' "$tmp/t.json"
check CA2 "resultado_anterior que não é o anterior" sim "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json" >/dev/null; tem ref-invalidada "$tmp/out")"

c2i="$(nova_custodia)"
rr store put --custodia "$c2i" --entrada "$e1" --bruto "$tmp/j1.json" >/dev/null 2>&1
env2i="$(ls "$(exportar "$c2i")"/r001-*.json)"
check CA2 "anterior em envelope válido" 0 "$(rc rr validate --entrada "$e2" --anterior "$env2i" "$tmp/j2.json")"
jm "$env2i" '.estado="julgamento-invalido"' "$tmp/ant-inv.json"
check CA2 "anterior marcado julgamento-invalido" "1 ref-reaproveitada" "$(rc rr validate --entrada "$e2" --anterior "$tmp/ant-inv.json" "$tmp/j2.json") $(codigos)"
jm "$env2i" '.resultado.veredito="aprovar"' "$tmp/ant-inv.json"
check CA2 "anterior adulterado e incoerente" "1 ref-reaproveitada" "$(rc rr validate --entrada "$e2" --anterior "$tmp/ant-inv.json" "$tmp/j2.json") $(codigos)"
jm "$tmp/j1.json" '.veredito="aprovar"' "$tmp/ant-inv.json"
check CA2 "anterior bruto incoerente" "1 ref-reaproveitada" "$(rc rr validate --entrada "$e2" --anterior "$tmp/ant-inv.json" "$tmp/j2.json") $(codigos)"

echo "== CA3: achados protegidos"
jm "$tmp/j2.json" 'del(.achados[0].historico[1].evidencias)' "$tmp/t.json"
check CA3 "resolvido sem evidências" sim "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json" >/dev/null; tem resolucao-sem-evidencia "$tmp/out")"
jm "$tmp/j2.json" '.achados[0].historico[1].evidencias=["E5"]' "$tmp/t.json"
check CA3 "protegido resolvido só com evidência reaproveitada" "1 protegido" "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json") $(codigos)"
jm "$tmp/j2.json" '.achados[2].estado="retirado" | .achados[2].historico+=[{"rodada":2,"head":.head,"evento":"retirado","motivo":"não existe","acao_coordenacao":null}]' "$tmp/t.json"
check CA3 "retirado sem evidências" "1 resolucao-sem-evidencia" "$(rc rr validate --anterior "$tmp/j1.json" "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.achados[0].severidade="importante" | .achados[0].historico+=[{"rodada":1,"head":.head,"evento":"severidade","severidade_de":"bloqueante","severidade_para":"importante","motivo":"diff grande","acao_coordenacao":null}]' "$tmp/t.json"
check CA3 "protegido rebaixado sem evidências (C29)" "1 protegido" "$(rc rr validate "$tmp/t.json") $(codigos)"
jm "$tmp/j1.json" '.achados[0].severidade="importante" | .achados[0].historico+=[{"rodada":1,"head":.head,"evento":"severidade","severidade_de":"bloqueante","severidade_para":"importante","evidencias":["E3"],"motivo":"o efeito é limitado ao caso sem labels","acao_coordenacao":null}]' "$tmp/t.json"
check CA3 "rebaixado com evidência continua aberto e veredito corrigir (C3)" "0 corrigir" \
  "$(rc rr validate "$tmp/t.json") $(jq -r .veredito "$tmp/t.json")"
jm "$tmp/j1.json" '.achados[0].categoria="regra-do-projeto" | .achados[0].severidade="sugestao" | .achados[0].historico+=[{"rodada":1,"head":.head,"evento":"severidade","severidade_de":"bloqueante","severidade_para":"sugestao","evidencias":["E3"],"categoria_de":"correcao","categoria_para":"regra-do-projeto","motivo":"m","acao_coordenacao":null}] | .veredito="corrigir"' "$tmp/t.json"
check CA3 "protegido reclassificado e rebaixado a sugestão (C22)" sim "$(rc rr validate "$tmp/t.json" >/dev/null; tem 'invalido: protegido' "$tmp/out")"
jm "$tmp/j1.json" '.achados[0].severidade="sugestao" | .achados[0].historico[0].severidade_para="sugestao"' "$tmp/t.json"
check CA3 "protegido aberto como sugestão" sim "$(rc rr validate "$tmp/t.json" >/dev/null; tem 'invalido: protegido' "$tmp/out")"

echo "== CA4: intervalo com nomes lidos com -z"
r4="$tmp/repo-intervalo"
git init -q -b main "$r4"
(
  cd "$r4" || exit 1
  seq 1 200 >a.txt; echo b >b.txt; echo n >"$(printf 'nome\nquebrado.txt')"; echo u >"$(printf 'nao-utf8-\xff.txt')"
  echo t >tipo.txt; seq 1 300 >orig.txt; echo e >'com espaço e "aspas".txt'
  git add -A && git commit -qm base
  git update-index --add --cacheinfo "160000,$(git rev-parse HEAD),sub" && git commit -qm submodulo
) >/dev/null
i1="$(git -C "$r4" rev-parse HEAD)"
(
  cd "$r4" || exit 1
  git mv a.txt c.txt; git rm -q b.txt
  echo n2 >"$(printf 'nome\nquebrado.txt')"; echo u2 >"$(printf 'nao-utf8-\xff.txt')"
  rm tipo.txt; ln -s c.txt tipo.txt; cp orig.txt copia.txt; echo fim >>orig.txt
  echo e2 >'com espaço e "aspas".txt'; git add -A
  git update-index --add --cacheinfo "160000,$(git rev-parse HEAD),sub"
  git commit -qm mudancas
) >/dev/null
i2="$(git -C "$r4" rev-parse HEAD)"
check CA4 "interval roda" 0 "$(rc rr interval --repo "$r4" --anterior "$i1" --head "$i2")"
cp "$tmp/out" "$tmp/intervalo.json"
check CA4 "renomeação com o caminho anterior" "c.txt a.txt" \
  "$(jq -r '.arquivos[]|select(.status|startswith("R"))|"\(.caminho) \(.caminho_anterior)"' "$tmp/intervalo.json")"
check CA4 "exclusão" "D" "$(jq -r '.arquivos[]|select(.caminho=="b.txt")|.status' "$tmp/intervalo.json")"
check CA4 "submódulo marcado" "true" "$(jq -r '.arquivos[]|select(.caminho=="sub")|.submodulo' "$tmp/intervalo.json")"
check CA4 "troca de tipo" "T" "$(jq -r '.arquivos[]|select(.caminho=="tipo.txt")|.status' "$tmp/intervalo.json")"
check CA4 "nome com quebra de linha é caminho inválido" "true" \
  "$(jq -r '[.arquivos[]|select(.caminho|startswith("nome"))][0].caminho_invalido' "$tmp/intervalo.json")"
check CA4 "nome que não é UTF-8 é caminho inválido" "true" \
  "$(jq -r '[.arquivos[]|select(.caminho|startswith("nao-utf8"))][0].caminho_invalido' "$tmp/intervalo.json")"
check CA4 "o intervalo inteiro fica com caminho inválido" "true" "$(jq -r .caminho_invalido "$tmp/intervalo.json")"
check CA4 "os dois lados da renomeação entram nos arquivos" "sim sim" \
  "$(jq -r '.arquivos_do_intervalo|(index("a.txt")!=null), (index("c.txt")!=null)' "$tmp/intervalo.json" | sed 's/true/sim/' | paste -sd' ' -)"
check CA4 "cópia com a origem" "copia.txt orig.txt" \
  "$(jq -r '.arquivos[]|select(.status|startswith("C"))|"\(.caminho) \(.caminho_anterior)"' "$tmp/intervalo.json")"
check CA4 "nome com espaço e aspas preservado" "M" \
  "$(jq -r '.arquivos[]|select(.caminho=="com espaço e \"aspas\".txt")|.status' "$tmp/intervalo.json")"
check CA4 "heads iguais: intervalo vazio" "0 0" \
  "$(rc rr interval --repo "$r4" --anterior "$i2" --head "$i2") $(jq '.arquivos|length' "$tmp/out")"
check CA4 "head reescrito: não ancestral" "false" \
  "$(rr interval --repo "$r4" --anterior "$i2" --head "$i1" | jq -r .ancestral)"
check CA4 "ancestralidade" "true" "$(jq -r .ancestral "$tmp/intervalo.json")"
check CA4 "commit inexistente" 6 "$(rc rr interval --repo "$r4" --anterior "$i1" --head "$S6")"

echo "== CA5 e CA6: invalidação, modo e escopo base"
p="$tmp/projeto"
git init -q -b main "$p"
(
  cd "$p" || exit 1
  mkdir -p scripts docs/guias specs scripts/fixtures/issue-state
  for f in scripts/issue-state.py scripts/test-issue-state.sh scripts/test-issue-state-json.sh scripts/dispatch.sh docs/guias/dispatcher.md specs/SPEC-900.md; do
    seq 1 50 | sed "s|^|$f |" >"$f"
  done
  git add -A && git commit -qm base
  git checkout -qb feat
  echo "versão 1" >>scripts/issue-state.py && git commit -qam h1
  git checkout -q main && echo novo >README.md && git add README.md && git commit -qm m1
  git checkout -q feat
  echo "versão 2" >>scripts/issue-state.py && echo "teste 2" >>scripts/test-issue-state-json.sh && git commit -qam h2
) >/dev/null
B0="$(git -C "$p" rev-parse main~1)"; M1="$(git -C "$p" rev-parse main)"
H1="$(git -C "$p" rev-parse feat~1)"; H2="$(git -C "$p" rev-parse feat)"
# head reescrito: outro commit sobre a base, sem o H1
git -C "$p" checkout -q -b reescrita "$B0" && echo outra >>"$p/scripts/issue-state.py" && git -C "$p" commit -qam reescrita
H2R="$(git -C "$p" rev-parse HEAD)"; git -C "$p" checkout -q feat
sub() { sed -e "s/1\{40\}/$H1/g" -e "s/2\{40\}/$H2/g" -e "s/a\{40\}/$B0/g" -e "s/b\{40\}/$M1/g" "$1" >"$2"; }
sub "$tmp/j1.json" "$tmp/g1.json"; sub "$tmp/j2.json" "$tmp/g2.json"; sub "$e1" "$tmp/ge1.json"; sub "$e2" "$tmp/ge2.json"

c="$(nova_custodia)"
check CA7 "guarda a rodada 1 (valido)" "0 valido" \
  "$(rc rr store put --custodia "$c" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json") $(jq -r .estado "$tmp/out")"
h="$(exportar "$c")"
classifica() { rc rr classify --repo "$p" --historico "$1" --entrada "$2"; }
classe() { jq -r --arg id "$1" '[.evidencias[]|select(.id==$id)][0]|"\(.classe) \(.regras|join(","))"' "$tmp/out"; }

check CA6 "classify da rodada 2" 0 "$(classifica "$h" "$tmp/ge2.json")"
cp "$tmp/out" "$tmp/class-r2.json"
check CA6 "modo incremental com anterior válido" "incremental" "$(jq -r .modo "$tmp/class-r2.json")"
check CA6 "resultado_anterior" "1 $H1" "$(jq -r '"\(.resultado_anterior.rodada) \(.resultado_anterior.head)"' "$tmp/class-r2.json")"
check CA5 "E5 reutilizável (escopo fora do intervalo)" "reutilizavel " "$(classe E5)"
check CA5 "E1 (suíte, escopo **) invalidada pela I5" "invalidada I5" "$(classe E1)"
check CA5 "E2 invalidada pela I5 (o código exercitado mudou, C7)" "invalidada I5" "$(classe E2)"
check CA5 "E6 invalidada pela I5" "invalidada I5" "$(classe E6)"
check CA6 "escopo base com os arquivos do intervalo e os locais dos achados" "sim sim sim" \
  "$(jq -r '.escopo_base|(index("scripts/issue-state.py")!=null),(index("scripts/test-issue-state-json.sh")!=null),(index("**")!=null)' "$tmp/class-r2.json" | sed 's/true/sim/' | paste -sd' ' -)"

jm "$tmp/ge2.json" '.ambiente_atual.ferramentas.python="3.13.1"' "$tmp/t.json"
classifica "$h" "$tmp/t.json" >/dev/null
check CA5 "ambiente alterado derruba o comando pela I8, sem parar as outras causas (C1)" "invalidada I5,I8" "$(classe E1)"
jm "$tmp/ge2.json" '.ambiente_atual.entradas_ignoradas[0]|=(.sensibilidade="sensivel"|.verificavel=false|.integridade_antes=null|.integridade_depois=null)' "$tmp/t.json"
classifica "$h" "$tmp/t.json" >/dev/null
check CA5 "entrada ignorada sensível no ambiente atual dá I11 (R02)" sim "$(classe E1 | grep -q I11 && echo sim)"
jm "$tmp/ge2.json" '.base.drift="sobreposicao 1 docs/guias/dispatcher.md"' "$tmp/t.json"
classifica "$h" "$tmp/t.json" >/dev/null
check CA5 "base com sobreposição no escopo dá I7" "invalidada I7" "$(classe E5)"
jm "$tmp/ge2.json" ".spec.blob=\"$S6\" | .spec_aprovada.blob=\"$S6\"" "$tmp/t.json"
classifica "$h" "$tmp/t.json" >/dev/null
check CA6 "spec mudou: rodada completa (I4)" "completa I4" "$(jq -r '"\(.modo) \(.motivo_modo)"' "$tmp/out")"
check CA5 "spec mudou: E5 invalidada pela I4" "invalidada I4" "$(classe E5)"
jm "$tmp/ge2.json" '.base.drift="conflito 1 README.md"' "$tmp/t.json"
classifica "$h" "$tmp/t.json" >/dev/null
check CA6 "conflito com a base: rodada completa" "completa conflito-base" "$(jq -r '"\(.modo) \(.motivo_modo)"' "$tmp/out")"
check CA5 "na rodada completa, evidência sem causa é não reutilizada (pendência 4)" "nao-reutilizada  rodada-completa" \
  "$(jq -r '[.evidencias[]|select(.id=="E5")][0]|"\(.classe) \(.regras|join(",")) \(.motivo)"' "$tmp/out")"
jm "$tmp/ge2.json" ".head=\"$H2R\" | .arvore.head_antes=\"$H2R\" | .arvore.head_depois=\"$H2R\"" "$tmp/t.json"
classifica "$h" "$tmp/t.json" >/dev/null
check CA6 "head reescrito: rodada completa (I3, C17)" "completa I3" "$(jq -r '"\(.modo) \(.motivo_modo)"' "$tmp/out")"
check CA5 "head reescrito: todas caem pela I3" "0" "$(jq '[.evidencias[]|select((.regras|index("I3"))==null)]|length' "$tmp/out")"
cvv="$(nova_custodia)"; jm "$tmp/g1.json" '.version=2' "$tmp/v2r1.json"
rr store put --custodia "$cvv" --entrada "$tmp/ge1.json" --bruto "$tmp/v2r1.json" >/dev/null 2>&1
classifica "$(exportar "$cvv")" "$tmp/ge2.json" >/dev/null
check CA6 "anterior de version desconhecida: rodada completa (versao)" "completa versao" "$(jq -r '"\(.modo) \(.motivo_modo)"' "$tmp/out")"
vazio="$tmp/hist-vazio"; mkdir -p "$vazio"
classifica "$vazio" "$tmp/ge1.json" >/dev/null
check CA6 "sem histórico: rodada completa sem-anterior" "completa sem-anterior null" \
  "$(jq -r '"\(.modo) \(.motivo_modo) \(.resultado_anterior)"' "$tmp/out")"

# I2, I6, I9 e evidência sanitizada: variantes da rodada 1
variante() { # variante <filtro jq do resultado> <filtro jq da entrada> -> histórico
  local cv; cv="$(nova_custodia)"
  jm "$tmp/g1.json" "$1" "$tmp/v.json"; jm "$tmp/ge1.json" "$2" "$tmp/ve.json"
  rr store put --custodia "$cv" --entrada "$tmp/ve.json" --bruto "$tmp/v.json" >"$tmp/put.json" 2>"$tmp/err"
  exportar "$cv"
}
hv="$(variante '.ambientes+=[{"id":"AMB2","executor":"ci","runtime_observado":{"valor":null,"fonte":null},"isolamento":"runner-ci","ferramentas":{},"entradas_ignoradas":[],"dependencias_externas":[],"run_url":"https://github.com/exemplo/projeto/actions/runs/7"}] | .evidencias+=[{"id":"E7","tipo":"ci","natureza":"comportamento","run_url":"https://github.com/exemplo/projeto/actions/runs/7","head_sha":.head,"conclusao":"success","ambiente":"AMB2","head":.head,"base_sha":.base.sha,"escopo":["**"],"escopo_completo":true,"motivo_escopo":"workflow","produzida_por":"verificador","reaproveitada_de":null}]' '.')"
classifica "$hv" "$tmp/ge2.json" >/dev/null
check CA5 "CI de outro head dá I2" sim "$(classe E7 | grep -q I2 && echo sim)"
hv="$(variante '.evidencias[4].escopo_completo=false' '.')"
classifica "$hv" "$tmp/ge2.json" >/dev/null
check CA5 "escopo incompleto com head novo dá I6" "invalidada I6" "$(classe E5)"
hv="$(variante '.dod=[{"id":"D1","tipo":"deterministico","check":"make test","evidencias":["E1"],"estado":"nao-atendido"}]' ".dod_blob=\"$(printf 'd%.0s' {1..40})\"")"
jm "$tmp/ge2.json" ".dod_blob=\"$(printf 'e%.0s' {1..40})\"" "$tmp/t.json"
classifica "$hv" "$tmp/t.json" >/dev/null
check CA5 "DoD alterada derruba as evidências da DoD pela I9 (C2)" "invalidada I5,I9" "$(classe E1)"
jm "$tmp/t.json" '.ambiente_atual.ferramentas.python="3.13.1"' "$tmp/t2.json"
classifica "$hv" "$tmp/t2.json" >/dev/null
check CA5 "todas as causas são listadas, sem ordem de parada" "invalidada I5,I8,I9" "$(classe E1)"
hv="$(variante '.evidencias[0].escopo=["docs/guias/dispatcher.md"]' '.')"
classifica "$hv" "$tmp/ge2.json" >/dev/null
check CA5 "suíte com escopo menor é tratada como **" "invalidada I5" "$(classe E1)"
git -C "$p" checkout -q -b com-makefile "$H2" && echo 'test:' >"$p/Makefile" && git -C "$p" add Makefile && git -C "$p" commit -qm makefile
HMK="$(git -C "$p" rev-parse HEAD)"; git -C "$p" checkout -q feat
hv="$(variante '.evidencias+=[{"id":"E7","tipo":"comando","natureza":"comportamento","comando":"python3 scripts/check-docs.py","exit_code":0,"resumo":"ok","ambiente":"AMB1","assinatura_ambiente":null,"head":.head,"base_sha":.base.sha,"escopo":["docs/guias/dispatcher.md"],"escopo_completo":true,"motivo_escopo":"o guia","produzida_por":"verificador","reaproveitada_de":null}]' '.')"
jm "$tmp/ge2.json" ".head=\"$HMK\" | .arvore.head_antes=\"$HMK\" | .arvore.head_depois=\"$HMK\"" "$tmp/t.json"
classifica "$hv" "$tmp/t.json" >/dev/null
check CA5 "o conjunto mínimo de configuração entra no escopo do comando" "invalidada I5" "$(classe E7)"
check CA5 "a leitura do guia continua reutilizável" "reutilizavel " "$(classe E5)"
hv="$(variante '.evidencias[4].trecho="falar com fulano@exemplo.com.br sobre o guia"' '.')"
check CA5 "a sanitização registra o campo alterado" sim "$(tem '/resultado/evidencias/4/trecho' "$hv"/r001-t001-*.json)"
classifica "$hv" "$tmp/ge2.json" >/dev/null
check CA5 "evidência sem causa e sanitizada não é reaproveitada (D3)" "nao-reutilizada sanitizada" \
  "$(jq -r '[.evidencias[]|select(.id=="E5")][0]|"\(.classe) \(.motivo)"' "$tmp/out")"
hv="$(variante '.ambientes[0].entradas_ignoradas[0]|=(.caminho=".env"|.sensibilidade="sensivel"|.verificavel=false|.integridade_antes=null|.integridade_depois=null)' '.ambiente_atual.entradas_ignoradas[0]|=(.caminho=".env"|.sensibilidade="sensivel"|.verificavel=false|.integridade_antes=null|.integridade_depois=null)')"
jm "$tmp/ge2.json" '.ambiente_atual.entradas_ignoradas[0]|=(.caminho=".env"|.sensibilidade="sensivel"|.verificavel=false|.integridade_antes=null|.integridade_depois=null)' "$tmp/t.json"
classifica "$hv" "$tmp/t.json" >/dev/null
check CA5 ".env sensível derruba o comando pela I11 a cada rodada (R02)" sim "$(classe E1 | grep -q I11 && echo sim)"

echo "== CA7: tentativas e os cinco estados"
c7="$(nova_custodia)"
rr store put --custodia "$c7" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
jm "$tmp/g2.json" '.veredito="aprovar"' "$tmp/inv.json"
check CA7 "resultado incoerente vira julgamento-invalido" "0 julgamento-invalido" \
  "$(rc rr store put --custodia "$c7" --entrada "$tmp/ge2.json" --bruto "$tmp/inv.json") $(jq -r .estado "$tmp/out")"
check CA7 "o julgamento inválido guarda o resultado para auditoria" "sim" \
  "$(jq -r 'if .resultado != null then "sim" else "nao" end' "$(nova=$(exportar "$c7"); ls "$nova"/r002-t001-*.json)")"
printf '{"kind": "review_result", ' >"$tmp/malf.json"
jm "$tmp/ge2.json" '.motivo_rodada="repeticao-invalido"' "$tmp/ge2b.json"
check CA7 "JSON inválido vira malformado" "0 malformado" \
  "$(rc rr store put --custodia "$c7" --entrada "$tmp/ge2b.json" --bruto "$tmp/malf.json") $(jq -r .estado "$tmp/out")"
jm "$tmp/g2.json" '.version=2' "$tmp/v2.json"
check CA7 "version desconhecida" "0 versao-desconhecida" \
  "$(rc rr store put --custodia "$c7" --entrada "$tmp/ge2b.json" --bruto "$tmp/v2.json") $(jq -r .estado "$tmp/out")"
jm "$tmp/ge2.json" '.motivo_rodada="repeticao-teto"' "$tmp/ge2t.json"
check CA7 "teto de turnos vira parcial" "0 parcial" \
  "$(rc rr store put --custodia "$c7" --entrada "$tmp/ge2t.json" --bruto "$tmp/g2.json" --parcial) $(jq -r .estado "$tmp/out")"
check CA7 "falha sem resultado guarda só o registro de falha" "null malformado" \
  "$(h7=$(exportar "$c7"); jq -r '"\(.resultado) \(.falha.codigos[0] // "")"' "$h7"/r002-t002-*.json | sed 's/ json-malformado/ malformado/')"
check CA7 "tentativa inválida nunca serve de anterior" "valido 1" \
  "$(rc rr store latest --custodia "$c7" --issue 900 --serie "$serie" >/dev/null; jq -r '"\(.situacao) \(.rodada)"' "$tmp/out")"
h7="$(exportar "$c7")"
jm "$tmp/ge2.json" '.motivo_rodada="repeticao-invalido"' "$tmp/t.json"
classifica "$h7" "$tmp/t.json" >/dev/null
check CA5 "evidência de tentativa inválida dá I10 e não é reaproveitada" "de-resultado-invalido I10" \
  "$(jq -r '[.evidencias[]|select(.id=="E7")][0]|"\(.classe) \(.regras|join(","))"' "$tmp/out")"
check CA6 "teto de turnos na tentativa anterior: rodada completa" "completa teto-anterior" \
  "$(jq -r '"\(.modo) \(.motivo_modo)"' "$tmp/out")"
check CA7 "o estado gravado é recalculado na leitura" "valido julgamento-invalido malformado versao-desconhecida parcial" \
  "$(rr store list --custodia "$c7" --issue 900 --serie "$serie" | jq -r '[.[].estado]|join(" ")')"
check CA7 "resultado válido depois dos inválidos vira tentativa nova" "0 valido 5" \
  "$(rc rr store put --custodia "$c7" --entrada "$tmp/ge2b.json" --bruto "$tmp/g2.json") $(jq -r '"\(.estado) \(.tentativa)"' "$tmp/out")"
check CA7 "o novo válido passa a ser o anterior" "2 5" \
  "$(rr store latest --custodia "$c7" --issue 900 --serie "$serie" | jq -r '"\(.rodada) \(.tentativa)"')"

echo "== CA8: gate"
# A fábrica só julga em rodadas completas (modo incremental é da #263): a R2 que aprova é a do
# ADR sem o achado A4, em modo completo (E5 deixa de ser reaproveitada e vira não reutilizada).
H2_="$H2" jm "$tmp/g2.json" 'del(.achados[3]) | .veredito="aprovar" | .modo="completa" | .motivo_modo="rodada completa (SPEC-262)"
  | (.evidencias[]|select(.id=="E5")) as $e | .evidencias|=map(select(.id!="E5"))
  | .evidencias+=[$e|.id="E13"|.reaproveitada_de=null|.head=$ENV.H2_]
  | .cas|=map(if .id=="CA3" then .evidencias=["E13"] else . end)
  | .evidencias_nao_reutilizadas=[{"id":"E5","motivo":"rodada-completa"}]' "$tmp/g2a.json"
c8="$(nova_custodia)"
rr store put --custodia "$c8" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
check CA8 "resultado que aprova é guardado como válido" "valido" \
  "$(rr store put --custodia "$c8" --entrada "$tmp/ge2.json" --bruto "$tmp/g2a.json" 2>/dev/null | jq -r .estado)"
h8="$(exportar "$c8")"
env8="$(ls "$h8"/r002-t001-*.json)"
# O núcleo da decisão sem a etapa do snapshot: a pasta de histórico é tratada como verificada (o
# `--historico` antigo sempre acrescenta historico-nao-verificado; a etapa do snapshot tem testes
# próprios mais abaixo). A entrada do gate leva a tentativa alocada; as fixtures legadas a omitem.
gate_json() { # gate_json <entrada> <pasta> <envelope>
  python3 - "$script" "$p" "$1" "$2" "$3" <<'PY' 2>"$tmp/err"
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("rrmod", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
repo, ent, pasta, envf = sys.argv[2:6]
env = m._ler_envelope_arquivo(envf); entrada = m._ler_entrada(ent); envs = m.carregar_historico(pasta)
if entrada["tentativa"] is None:
    entrada["tentativa"] = env["tentativa"]
print(json.dumps(m.avaliar_gate(env, entrada, envs, repo, {"codigos": set(), "abandonadas": []})))
PY
}
gate() { gate_json "$1" "$2" "$3" | jq -r '.bloqueios|join(",")'; }
check CA8 "tudo certo: pronto_revisao" "true" \
  "$(gate_json "$tmp/ge2.json" "$h8" "$env8" | jq -r .pronto_revisao)"
gm() { jm "$tmp/ge2.json" "$1" "$tmp/gx.json"; gate "$tmp/gx.json" "$h8" "$env8"; }
check CA8 "merge-base diferente do julgado" "base" "$(gm ".base.merge_base=\"$S6\"")"
check CA8 "projeto diferente" "projeto" "$(gm '.projeto.repo_id=999')"
check CA8 "issue diferente" "issue" "$(gm '.issue=902')"
check CA8 "sem PR" "pr" "$(gm '.pr=null')"
check CA8 "PR diferente" "pr" "$(gm '.pr=902')"
check CA8 "head atual diferente do julgado" "ci-outro-head,head,veredito" "$(gm ".head=\"$S6\"")"
check CA8 "spec julgada diferente da aprovada (C26)" "spec-diverge" "$(gm ".spec_aprovada.blob=\"$S6\"")"
check CA8 "spec atual diferente da julgada" "spec-diverge" "$(gm ".spec.blob=\"$S6\"")"
check CA8 "aprovação indeterminada (C28)" "spec-indeterminada" "$(gm '.spec_aprovada=null')"
check CA8 "aprovação sem fonte" "spec-indeterminada" "$(gm '.spec_aprovada.fonte=null')"
check CA8 "CAs esperados mudaram" "cas-incompletos,entrada-divergente:cas_esperados" "$(gm '.cas_esperados+=["CA4"]')"
check CA8 "CI obrigatório ausente" "ci-ausente" "$(gm '.ci.runs=[]')"
check CA8 "CI de outro head (C11)" "ci-outro-head" "$(gm ".ci.runs[0].head_sha=\"$H1\"")"
check CA8 "CI pendente" "ci-pendente" "$(gm '.ci.runs[0].status="in_progress" | .ci.runs[0].conclusao=null')"
check CA8 "CI vermelho" "ci-vermelho" "$(gm '.ci.runs[0].conclusao="failure"')"
check CA8 "erro de consulta do CI não vale como ausência" "ci-indeterminado" "$(gm '.ci.situacao="indeterminado" | .ci.runs=[]')"
check CA8 "sem CI comprovado, com verificação do head" "" "$(gm '.ci.situacao="sem-ci" | .ci.runs=[]')"
check CA8 "informação do CI ausente bloqueia como indeterminada" "ci-indeterminado" "$(gm '.ci=null')"
check CA8 "execução do review_input atual não confirmada" "entrada-divergente:execucao,execucao-nao-confirmada" "$(gm '.execucao.status="failed"')"
check CA8 "execução ausente no review_input atual" "entrada-divergente:execucao,execucao-nao-confirmada" "$(gm '.execucao=null')"
check CA8 "base com sobreposição" "base-sobreposicao" "$(gm '.base.drift="sobreposicao 1 scripts/issue-state.py"')"
check CA8 "base em conflito (C12)" "base-conflito" "$(gm '.base.drift="conflito 1 scripts/issue-state.py"')"
check CA8 "drift ilegível bloqueia" "entrada-incompleta:base.drift" "$(gm '.base.drift="talvez"')"
check CA8 "pedido pendente no PR" "pedido-pendente" "$(gm '.pedidos_pendentes=1')"
check CA8 "pedidos desconhecidos bloqueiam" "entrada-incompleta:pedidos_pendentes" "$(gm '.pedidos_pendentes=null')"
check CA8 "escalonado" "escalonado" "$(gm '.labels=["spec-aprovada","escalonado"]')"
check CA8 "ação externa" "acao-externa" "$(gm '.labels=["spec-aprovada","acao-externa"]')"
jm "$env8" '.resultado.gate={"pronto_revisao":true,"avaliado_em_head":.head,"spec_aprovada_confere":true,"evidencias_ci":[],"bloqueios":[]}' "$tmp/falso.json"
check CA8 "gate autodeclarado pelo julgador não vale (envelope adulterado, fora do registro)" "historico-ambiguo,resultado-invalido,resultado-nao-registrado" "$(gate "$tmp/ge2.json" "$h8" "$tmp/falso.json")"
jm "$env8" '.estado="valido" | .resultado.cas[0].estado="nao-atendido"' "$tmp/falso.json"
check CA8 "envelope adulterado é recalculado" sim "$(gate "$tmp/ge2.json" "$h8" "$tmp/falso.json" | grep -q resultado-invalido && echo sim)"
env81="$(ls "$h8"/r001-t001-*.json)"
c8s="$(nova_custodia)"
jm "$tmp/g1.json" '.cas[0].estado="pendente-ci"' "$tmp/pend.json"
rr store put --custodia "$c8s" --entrada "$tmp/ge1.json" --bruto "$tmp/pend.json" >/dev/null 2>&1
h8s="$(exportar "$c8s")"
jm "$tmp/ge1.json" '.ci={"situacao":"sem-ci","runs":[]}' "$tmp/gx.json"
check CA8 "sem CI, CA pendente-ci e sem verificação do usuário" sim \
  "$(gate "$tmp/gx.json" "$h8s" "$(ls "$h8s"/r001-*.json)" | grep -q sem-ci-sem-verificacao && echo sim)"
jm "$tmp/gx.json" ".verificacoes_usuario=[{\"id\":\"E90\",\"tipo\":\"usuario\",\"natureza\":\"comportamento\",\"comando\":\"make e2e\",\"saida\":\"ok\",\"head\":\"$H1\",\"base_sha\":\"$B0\",\"escopo\":[\"**\"],\"escopo_completo\":true,\"motivo_escopo\":\"suíte\",\"produzida_por\":\"usuario\",\"reaproveitada_de\":null}]" "$tmp/gx2.json"
check CA8 "sem CI, com a verificação do usuário no head (fluxo atual)" nao \
  "$(gate "$tmp/gx2.json" "$h8s" "$(ls "$h8s"/r001-*.json)" | grep -q sem-ci-sem-verificacao && echo sim || echo nao)"
check CA8 "sem CI e sem CA pendente-ci não bloqueia por CI" nao \
  "$(gate "$tmp/gx.json" "$h8" "$env81" | grep -q 'sem-ci' && echo sim || echo nao)"
c8b="$(nova_custodia)"
jm "$tmp/ge1.json" '.execucao.status="failed"' "$tmp/gx.json"
rr store put --custodia "$c8b" --entrada "$tmp/gx.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
h8b="$(exportar "$c8b")"
check CA8 "execução não confirmada" "entrada-divergente:execucao,execucao-nao-confirmada,pr,resultado-invalido,veredito" \
  "$(gate "$tmp/ge1.json" "$h8b" "$(ls "$h8b"/r001-*.json)" | tr ',' '\n' | grep -v '^ci-' | paste -sd, -)"
check CA8 "rodada 1 do exemplo, com a R2 já no histórico: ci-ausente, pr, rodada superada e veredito (ajuste 3 e 9)" "ci-ausente,pr,rodada-superada,veredito" \
  "$(gate "$tmp/ge1.json" "$h8" "$env81")"

echo "== CA9: contagem de correções por fatos do git"
(
  cd "$p" || exit 1
  git checkout -q feat
  git merge -q --no-edit main
  git checkout -q main && echo m2 >m2.txt && git add m2.txt && git commit -qm m2 && git checkout -q feat
  git merge -q --no-commit main && echo "correção no merge" >>scripts/issue-state.py && git add -A && git commit -qm "merge com correção"
  echo h3 >>scripts/dispatch.sh && git commit -qam h3
) >/dev/null
M2="$(git -C "$p" rev-parse main)"; MC="$(git -C "$p" rev-parse feat~2)"; MD="$(git -C "$p" rev-parse feat~1)"; H3="$(git -C "$p" rev-parse feat)"
check CA9 "o candidato tem um merge limpo e um merge com correção" "3 3" \
  "$(git -C "$p" rev-list --parents -n1 "$MC" | wc -w | tr -d ' ') $(git -C "$p" rev-list --parents -n1 "$MD" | wc -w | tr -d ' ')"
origem9="$tmp/origem9.git"; git init -q --bare "$origem9"
c9="$(nova_custodia)"
ent9() { # ent9 <rodada> <head> <motivo> -> arquivo
  local f="$tmp/e9-$1-$3.json"
  jm "$tmp/ge2.json" ".rodada=$1 | .head=\"$2\" | .arvore.head_antes=\"$2\" | .arvore.head_depois=\"$2\" | .motivo_rodada=\"$3\" | .head_anterior=null | .base.sha=\"$M2\"" "$f"
  [[ "$1" == 1 ]] && jm "$f" '.pr=null' "$f.x" && mv "$f.x" "$f"
  echo "$f"
}
put9() { rr store put --custodia "$c9" --remoto "$origem9" --politica "$pol" --entrada "$1" --bruto "$tmp/g1.json" --parcial >/dev/null 2>"$tmp/err"; echo $?; }
check CA9 "rodada 1 (tentativa parcial)" 0 "$(put9 "$(ent9 1 "$H1" primeira)")"
check CA9 "rodada 2, correção (tentativa parcial)" 0 "$(put9 "$(ent9 2 "$H2" correcao)")"
# outra sessão, outra máquina: custódia nova, histórico só do remoto
cx="$(nova_custodia)"
hx="$(exportar "$cx" "$origem9")"
r9="$(classifica "$hx" "$(ent9 3 "$MC" base)")"
check CA9 "merge limpo da base não conta, recuperado em outra sessão com tentativas inválidas" "0 false 1" \
  "$r9 $(jq -r '"\(.conta_como_correcao) \(.correcoes_consumidas)"' "$tmp/out")"
check CA9 "motivo base com mudança além do merge é incoerente" 1 "$(classifica "$hx" "$(ent9 3 "$MD" base)")"
check CA9 "motivo ci-pendente com head alterado é incoerente" 1 "$(classifica "$hx" "$(ent9 3 "$MC" ci-pendente)")"
check CA9 "rodada 3 sobre o merge limpo" 0 "$(put9 "$(ent9 3 "$MC" base)")"
hx="$(exportar "$cx" "$origem9")"
check CA9 "merge com correção conta" "0 true 1" \
  "$(classifica "$hx" "$(ent9 4 "$MD" correcao)") $(jq -r '"\(.conta_como_correcao) \(.correcoes_consumidas)"' "$tmp/out")"
check CA9 "rodada 4 sobre o merge com correção" 0 "$(put9 "$(ent9 4 "$MD" correcao)")"
hx="$(exportar "$cx" "$origem9")"
check CA9 "terceira correção é recusada" "9 bloqueado limite-correcoes 2" \
  "$(classifica "$hx" "$(ent9 5 "$H3" correcao)") $(jq -r '"\(.modo) \(.motivo_modo) \(.correcoes_consumidas)"' "$tmp/out")"
check CA9 "repetir o julgamento do mesmo candidato não consome" "0 false" \
  "$(classifica "$hx" "$(ent9 4 "$MD" repeticao-invalido)") $(jq -r .conta_como_correcao "$tmp/out")"
check CA9 "a contagem usa todas as tentativas, inclusive as inválidas (D1)" "parcial parcial parcial parcial" \
  "$(jq -r '[.tentativas[].estado]|join(" ")' "$tmp/out")"
ultimo9="$(ls "$hx"/r004-*.json)"
jm "$(ent9 4 "$MD" correcao)" '.' "$tmp/gx.json"
check CA9 "o gate escala com duas correções e sem resultado válido" "true true" \
  "$(gate_json "$tmp/gx.json" "$hx" "$ultimo9" | jq -r '"\(.bloqueios|index("limite-correcoes")!=null) \(.escalonar)"')"

echo "== CA10: persistência, recuperação e concorrência contra origin bare"
o="$tmp/origem.git"; git init -q --bare "$o"
ca="$(nova_custodia)"
putr() { rr store put --custodia "$1" --remoto "$o" --politica "$pol" --entrada "$2" --bruto "$3" 2>"$tmp/err"; }
check CA10 "histórico ausente" "ausente" "$(rr store latest --custodia "$ca" --remoto "$o" --issue 900 --serie "$serie" | jq -r .situacao)"
check CA10 "publica a rodada 1" "true 1" "$(putr "$ca" "$tmp/ge1.json" "$tmp/g1.json" | jq -r '"\(.publicado) \(.tentativa)"')"
check CA10 "publica a rodada 2 contra o anterior lido do remoto" "valido 1" "$(putr "$ca" "$tmp/ge2.json" "$tmp/g2.json" | jq -r '"\(.estado) \(.tentativa)"')"
check CA10 "conteúdo idêntico é idempotente" "true 1" "$(putr "$ca" "$tmp/ge2.json" "$tmp/g2.json" | jq -r '"\(.idempotente) \(.tentativa)"')"
check CA10 "um commit por tentativa, um arquivo por commit" "2" "$(git --git-dir "$o" rev-list --count fabrica-revisoes)"
check CA10 "mensagem com o SHA-256 dos bytes" sim \
  "$(f=$(git --git-dir "$o" show --name-only --format= fabrica-revisoes); h=$(git --git-dir "$o" show "fabrica-revisoes:$f" | sha256sum | cut -d' ' -f1); git --git-dir "$o" log -1 --format=%B fabrica-revisoes | grep -q "sha256 $h" && echo sim)"
check CA10 "caminho com a série normalizada e o head completo" "issue-900/serie-feat_2f900-issue-state-json/r002/t001-$H2.json" \
  "$(git --git-dir "$o" show --name-only --format= fabrica-revisoes)"
cb="$(nova_custodia)"
check CA10 "outra sessão recupera o último válido" "valido 2 $H2" \
  "$(rr store latest --custodia "$cb" --remoto "$o" --issue 900 --serie "$serie" | jq -r '"\(.situacao) \(.rodada) \(.head)"')"
check CA10 "list" "2" "$(rr store list --custodia "$cb" --remoto "$o" --issue 900 --serie "$serie" | jq length)"
check CA10 "rodada abaixo da maior é conflito" 3 "$(rc putr "$ca" "$tmp/ge1.json" "$tmp/g1.json")"
jm "$tmp/ge2.json" ".head=\"$H3\" | .arvore.head_antes=\"$H3\" | .arvore.head_depois=\"$H3\"" "$tmp/t.json"
check CA10 "mesma rodada em outro head é conflito" 3 "$(rc putr "$ca" "$tmp/t.json" "$tmp/malf.json")"
jm "$tmp/ge2.json" '.pr=999 | .motivo_rodada="repeticao-invalido"' "$tmp/t.json"
check CA10 "série ligada a outro PR é conflito" 3 "$(rc putr "$ca" "$tmp/t.json" "$tmp/malf.json")"
# série com nomes que colidiriam numa normalização ingênua
for s in "feat/a_2fb" "feat/a/b" "Feat/A/B"; do
  jm "$tmp/ge1.json" ".serie=\"$s\"" "$tmp/t.json"; putr "$ca" "$tmp/t.json" "$tmp/g1.json" >/dev/null
done
check CA10 "normalização injetiva da branch" "1 1 1" \
  "$(for s in "feat/a_2fb" "feat/a/b" "Feat/A/B"; do rr store list --custodia "$cb" --remoto "$o" --issue 900 --serie "$s" | jq length; done | paste -sd' ' -)"
# ambíguo: dois válidos diferentes na mesma rodada
jm "$tmp/g2.json" '.nao_encontrado=["outra afirmação"]' "$tmp/g2x.json"
jm "$tmp/ge2.json" '.motivo_rodada="repeticao-invalido"' "$tmp/t.json"
check CA10 "segundo válido diferente na mesma rodada é guardado" "valido 2" "$(putr "$ca" "$tmp/t.json" "$tmp/g2x.json" | jq -r '"\(.estado) \(.tentativa)"')"
check CA10 "dois válidos diferentes na mesma rodada: ambiguo" 10 "$(rc rr store latest --custodia "$cb" --remoto "$o" --issue 900 --serie "$serie")"
check CA10 "remoto inexistente: inacessível" 7 "$(rc rr store latest --custodia "$cb" --remoto "$tmp/nao-existe.git" --issue 900 --serie "$serie")"
mkdir "$tmp/nao-bare"
check CA10 "remoto que não é repositório: inacessível" 7 "$(rc rr store latest --custodia "$cb" --remoto "$tmp/nao-bare" --issue 900 --serie "$serie")"
# corrompido: commit que troca o conteúdo mantendo a mensagem
oc="$tmp/origem-corrompida.git"; cp -r "$o" "$oc"
w="$tmp/w-corrompe"; git clone -q -b fabrica-revisoes "$oc" "$w" 2>/dev/null
f1="issue-900/serie-feat_2f900-issue-state-json/r001/t001-$H1.json"
(cd "$w" && jq -c '.motivos=["adulterado"]' "$f1" >x && mv x "$f1" && git commit -qam "review-result: adulterado" && git push -q origin fabrica-revisoes) >/dev/null 2>&1
check CA10 "conteúdo adulterado: corrompido" 4 "$(rc rr store latest --custodia "$(nova_custodia)" --remoto "$oc" --issue 900 --serie "$serie")"
oi="$tmp/origem-identidade.git"; cp -r "$o" "$oi"
w="$tmp/w-identidade"; git clone -q -b fabrica-revisoes "$oi" "$w" 2>/dev/null
(
  cd "$w" || exit 1
  d="issue-900/serie-feat_2f900-issue-state-json/r003"; mkdir -p "$d"
  cp "$f1" "$d/t001-$H1.json"; h=$(sha256sum "$d/t001-$H1.json" | cut -d' ' -f1)
  git add -A && git commit -qm "review-result: issue 900 serie x rodada 3 tentativa 1 head $H1 sha256 $h" && git push -q origin fabrica-revisoes
) >/dev/null 2>&1
check CA10 "caminho e conteúdo com identidade divergente: corrompido" 4 \
  "$(rc rr store list --custodia "$(nova_custodia)" --remoto "$oi" --issue 900 --serie "$serie")"
# reescrito: a custódia viu um tip que deixa de ser ancestral
orw="$tmp/origem-reescrita.git"; cp -r "$o" "$orw"
cr="$(nova_custodia)"
rr store list --custodia "$cr" --remoto "$orw" --issue 900 --serie "$serie" >/dev/null 2>&1
git --git-dir "$orw" update-ref refs/heads/fabrica-revisoes "$(git --git-dir "$orw" rev-list --max-parents=0 fabrica-revisoes)"
check CA10 "histórico reescrito depois de visto" 8 "$(rc rr store list --custodia "$cr" --remoto "$orw" --issue 900 --serie "$serie")"
check CA10 "a detecção depende de uma leitura anterior da mesma custódia" 0 \
  "$(rc rr store list --custodia "$(nova_custodia)" --remoto "$orw" --issue 900 --serie "$serie")"
git --git-dir "$orw" update-ref -d refs/heads/fabrica-revisoes
check CA10 "branch apagada depois de vista" 8 "$(rc rr store list --custodia "$cr" --remoto "$orw" --issue 900 --serie "$serie")"
# concorrência: escritas simultâneas de máquinas diferentes na mesma rodada
concorre() { # concorre <origem> <n>: n escritas simultâneas, cada uma com a sua custódia
  local i
  for ((i = 1; i <= $2; i++)); do
    jm "$tmp/g1.json" ".nao_encontrado=[\"variante $i de $2\"]" "$tmp/q$2-$i.json"
    (rr store put --custodia "$(nova_custodia)" --remoto "$1" --politica "$pol" --entrada "$tmp/ge1.json" \
      --bruto "$tmp/q$2-$i.json" >"$tmp/q$2-$i.out" 2>"$tmp/q$2-$i.err"; echo $? >"$tmp/q$2-$i.rc") &
  done
  wait
}
oq="$tmp/origem-concorrencia-3.git"; git init -q --bare "$oq"
concorre "$oq" 3
check CA10 "três escritas simultâneas terminam todas (cada uma perde no máximo duas corridas)" "0 0 0" \
  "$(cat "$tmp"/q3-?.rc | paste -sd' ' -)"
check CA10 "nenhuma escrita se perde e as tentativas são distintas" "1 2 3" \
  "$(jq -r .tentativa "$tmp"/q3-?.out | sort -n | paste -sd' ' -)"
check CA10 "a branch tem os três commits" 3 "$(git --git-dir "$oq" rev-list --count fabrica-revisoes)"
oq6="$tmp/origem-concorrencia-6.git"; git init -q --bare "$oq6"
concorre "$oq6" 6
ok6="$(grep -lx 0 "$tmp"/q6-?.rc | wc -l | tr -d ' ')"
check CA10 "com seis, cada escrita grava ou sai com 6 depois de 3 corridas perdidas" "" \
  "$(for i in 1 2 3 4 5 6; do r=$(cat "$tmp/q6-$i.rc"); [[ $r == 0 ]] || { [[ $r == 6 ]] && grep -q 'recusado 3 vezes' "$tmp/q6-$i.err"; } || echo "q$i=$r"; done)"
check CA10 "com seis, os commits são exatamente as escritas que gravaram" "$ok6" "$(git --git-dir "$oq6" rev-list --count fabrica-revisoes)"
check CA10 "com seis, as tentativas gravadas são distintas" "$ok6" \
  "$(cat "$tmp"/q6-?.out 2>/dev/null | jq -r '.tentativa? // empty' | sort -u | wc -l | tr -d ' ')"
repeticoes="$(cat "$tmp"/q3-?.err "$tmp"/q6-?.err | grep -c 'push recusado;' || true)"
echo "        (repetições por corrida comprovada observadas: $repeticoes; gravaram $ok6 de 6)"
# hook do remoto recusa: sem repetição
oh="$tmp/origem-hook.git"; git init -q --bare "$oh"
printf '#!/bin/sh\necho x >>"%s"\necho recusado pelo hook >&2\nexit 1\n' "$tmp/hook-contador" >"$oh/hooks/pre-receive"; chmod +x "$oh/hooks/pre-receive"
check CA10 "recusa do hook falha com 6" 6 "$(rc rr store put --custodia "$(nova_custodia)" --remoto "$oh" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
check CA10 "recusa do hook não repete" 1 "$(wc -l <"$tmp/hook-contador" | tr -d ' ')"
op="$tmp/origem-permissao.git"; git init -q --bare "$op"; chmod -R a-w "$op/objects" "$op/refs"
check CA10 "erro de escrita no remoto falha com 6 sem repetir" "6 0" \
  "$(rc rr store put --custodia "$(nova_custodia)" --remoto "$op" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json") $(grep -c 'tentativa 2 de 3' "$tmp/err")"
chmod -R u+w "$op"

antes="$(git -C "$p" rev-parse HEAD) $(git -C "$p" symbolic-ref HEAD) $(git -C "$p" status --porcelain=v1 --untracked-files=all | wc -l | tr -d ' ')"
od="$tmp/origem-padrao.git"; git init -q --bare "$od"
check CA10 "sem --custodia, usa o diretório comum do git" sim \
  "$( (cd "$p" && rr store put --remoto "$od" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1); [[ -d "$p/.git/fabrica/revisoes-brutos" ]] && echo sim)"
check CA10 "store não muda HEAD, branch, índice nem cópia de trabalho" "$antes" \
  "$(git -C "$p" rev-parse HEAD) $(git -C "$p" symbolic-ref HEAD) $(git -C "$p" status --porcelain=v1 --untracked-files=all | wc -l | tr -d ' ')"

echo "== CA10 e CA11: o remoto é só local de teste e a configuração do git não desvia o push"
for url in "https://github.com/exemplo/projeto.git" "git@github.com:exemplo/projeto.git" "ssh://git@exemplo.invalid/x.git" "file://host/x.git" "ext::sh -c x" "relativo.git"; do
  check CA10 "remoto não local recusado: $url" 11 \
    "$(rc rr store put --custodia "$(nova_custodia)" --remoto "$url" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
done
git init -q --bare "$tmp/oA.git"; git init -q --bare "$tmp/o%41.git"
check CA10 "remoto com % no caminho é recusado (o git decodificaria para outro destino)" "11 0" \
  "$(rc rr store put --custodia "$(nova_custodia)" --remoto "$tmp/o%41.git" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json") $(git --git-dir "$tmp/oA.git" rev-list --count fabrica-revisoes 2>/dev/null || echo 0)"
cmix="$(nova_custodia)"; omix="$tmp/origem-mista.git"; git init -q --bare "$omix"
rr store put --custodia "$cmix" --entrada "$tmp/ge1.json" --bruto "$tmp/q3-1.json" >/dev/null 2>&1
check CA10 "registro local e espelho do remoto numeram cada um por si" "0 1 true" \
  "$(rc rr store put --custodia "$cmix" --remoto "$omix" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json") $(jq -r '"\(.tentativa) \(.publicado)"' "$tmp/out")"
check CA10 "repetir a publicação é idempotente nos dois registros" "0 true 1" \
  "$(rc rr store put --custodia "$cmix" --remoto "$omix" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json") $(jq -r '"\(.idempotente) \(.tentativa)"' "$tmp/out")"
ov="$tmp/origem-verdadeira.git"; git init -q --bare "$ov"
oe="$tmp/origem-desvio.git"; git init -q --bare "$oe"
printf '[url "file://%s"]\n\tinsteadOf = file://%s\n\tpushInsteadOf = file://%s\n' "$oe" "$ov" "$ov" >"$tmp/gitconfig-desvio"
(
  export GIT_CONFIG_GLOBAL="$tmp/gitconfig-desvio" HOME="$tmp" XDG_CONFIG_HOME="$tmp/xdg"
  mkdir -p "$tmp/xdg/git"; cp "$tmp/gitconfig-desvio" "$tmp/xdg/git/config"; cp "$tmp/gitconfig-desvio" "$tmp/.gitconfig"
  export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="url.file://$oe.insteadOf" GIT_CONFIG_VALUE_0="file://$ov"
  export GIT_CONFIG_PARAMETERS="'url.file://$oe.pushinsteadof'='file://$ov'" GIT_ALLOW_PROTOCOL="file:ext:https"
  rr store put --custodia "$(nova_custodia)" --remoto "$ov" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >"$tmp/out" 2>"$tmp/err"
  echo $? >"$tmp/desvio.rc"
)
check CA10 "configuração herdada (global, HOME, XDG, GIT_CONFIG_*) não desvia o push" "0 1 0" \
  "$(cat "$tmp/desvio.rc") $(git --git-dir "$ov" rev-list --count fabrica-revisoes 2>/dev/null || echo 0) $(git --git-dir "$oe" rev-list --count fabrica-revisoes 2>/dev/null || echo 0)"
cd2="$(nova_custodia)"; rr store list --custodia "$cd2" --remoto "$ov" --issue 900 --serie "$serie" >/dev/null 2>&1
git --git-dir "$cd2/fabrica/revisoes-git" config "url.file://$oe.pushInsteadOf" "file://$ov"
check CA10 "reescrita de URL na configuração da custódia é recusada" 6 \
  "$(rc rr store list --custodia "$cd2" --remoto "$ov" --issue 900 --serie "$serie")"
git --git-dir "$cd2/fabrica/revisoes-git" config --unset "url.file://$oe.pushInsteadOf"
git --git-dir "$cd2/fabrica/revisoes-git" config remote.origin.pushurl "file://$oe"
check CA10 "pushurl na configuração da custódia é recusado" 6 \
  "$(rc rr store list --custodia "$cd2" --remoto "$ov" --issue 900 --serie "$serie")"
git --git-dir "$cd2/fabrica/revisoes-git" config --unset remote.origin.pushurl
printf '#!/bin/sh\nexit 0\n' >"$cd2/fabrica/revisoes-git/hooks/pre-push"; chmod +x "$cd2/fabrica/revisoes-git/hooks/pre-push"
check CA10 "hook na custódia é recusado" 6 "$(rc rr store list --custodia "$cd2" --remoto "$ov" --issue 900 --serie "$serie")"
check CA10 "nada chegou ao destino desviado" 0 "$(git --git-dir "$oe" rev-list --count fabrica-revisoes 2>/dev/null || echo 0)"
ln -s "$ov" "$tmp/origem-link.git"
check CA10 "remoto por link simbólico grava no destino efetivo" "0 $(git --git-dir "$ov" rev-list --count fabrica-revisoes)" \
  "$(rc rr store latest --custodia "$(nova_custodia)" --remoto "$tmp/origem-link.git" --issue 900 --serie "$serie") $(git --git-dir "$ov" rev-list --count fabrica-revisoes)"

echo "== CA11: custódia, sanitização e publicação fechada por padrão"
c11="$(nova_custodia)"
rr store put --custodia "$c11" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
check CA11 "diretórios da custódia com 0700" "700" "$(find "$c11/fabrica" -type d -printf '%m\n' | sort -u | paste -sd' ' -)"
check CA11 "arquivos da custódia com 0600" "600" "$(find "$c11/fabrica/revisoes" "$c11/fabrica/revisoes-brutos" -type f -printf '%m\n' | sort -u | paste -sd' ' -)"
check CA11 "o bruto fica só na custódia local" "1" "$(find "$c11/fabrica/revisoes-brutos" -name '*.bruto' | wc -l | tr -d ' ')"
check CA11 "sem política, nada vai para o remoto" "false" "$(rr store put --custodia "$c11" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" 2>/dev/null | jq -r .publicado)"
cl="$(nova_custodia)"; mkdir "$tmp/alvo-link"; ln -s "$tmp/alvo-link" "$cl/fabrica"
check CA11 "link simbólico na custódia é recusado" "6 0" \
  "$(rc rr store put --custodia "$cl" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json") $(find "$tmp/alvo-link" -type f | wc -l | tr -d ' ')"
cs="$(nova_custodia)"; rr store put --custodia "$cs" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
mv "$cs/fabrica/revisoes" "$cs/fabrica/revisoes-antigo"; mkdir "$tmp/alvo-troca"; ln -s "$tmp/alvo-troca" "$cs/fabrica/revisoes"
check CA11 "diretório trocado por link é recusado" "6 0" \
  "$(rc rr store put --custodia "$cs" --entrada "$tmp/ge2.json" --bruto "$tmp/g2.json") $(find "$tmp/alvo-troca" -type f | wc -l | tr -d ' ')"
ln -s "$c11" "$tmp/custodia-link"
check CA11 "custódia que é um link é recusada" 6 "$(rc rr store put --custodia "$tmp/custodia-link" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
ce="$(nova_custodia)"; rr store put --custodia "$ce" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
bruto_nome="$(ls "$ce/fabrica/revisoes-brutos/issue-900/")"
mv "$ce/fabrica/revisoes-brutos/issue-900/$bruto_nome" "$tmp/bruto-salvo"; echo outro >"$ce/fabrica/revisoes-brutos/issue-900/$bruto_nome"
check CA11 "escrita exclusiva: bruto existente com outro conteúdo é conflito" 3 \
  "$(rc rr store put --custodia "$ce" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
reg="$(ls "$c11"/fabrica/revisoes/issue-900/serie-*/local/r001-*.json | head -1)"
[[ -f "$reg" ]] && echo '{}' >"$reg"
check CA11 "registro local adulterado: corrompido" 4 "$(rc rr store latest --custodia "$c11" --issue 900 --serie "$serie")"
# o padrão é montado em tempo de execução, para o arquivo não conter um token
token_falso="ghp""_$(printf 'A%.0s' {1..30})"
jm "$tmp/g1.json" ".evidencias[0].resumo=\"token $token_falso vazou\"" "$tmp/seg.json"
cg="$(nova_custodia)"
check CA11 "padrão de segredo é recusado: nenhum bruto, só o registro mínimo, sem o token" "5 0 1 nao" \
  "$(rc rr store put --custodia "$cg" --entrada "$tmp/ge1.json" --bruto "$tmp/seg.json") $(find "$cg" -type f -path '*revisoes-brutos*' | wc -l | tr -d ' ') $(find "$cg" -type f -path '*revisoes/issue-*' | wc -l | tr -d ' ') $(grep -rqF "$token_falso" "$cg" "$tmp/out" "$tmp/err" && echo sim || echo nao)"
jm "$tmp/g1.json" '.evidencias[1].trecho="ver https://evil.example/x, https://github.com/exemplo/projeto/blob/main/a, 10.0.0.12, ops@empresa.com e /home/alguem/.ssh/id"' "$tmp/red.json"
cred="$(nova_custodia)"
rr store put --custodia "$cred" --entrada "$tmp/ge1.json" --bruto "$tmp/red.json" >/dev/null 2>&1
regred="$(ls "$cred"/fabrica/revisoes/issue-900/serie-*/local/r001-*.json)"
check CA11 "redige URL externa, IP, e-mail e caminho absoluto" "nao nao nao nao" \
  "$(for x in evil.example 10.0.0.12 ops@empresa.com /home/alguem; do tem "$x" "$regred"; done | paste -sd' ' -)"
check CA11 "mantém a URL do próprio repositório" sim "$(tem 'https://github.com/exemplo/projeto/blob/main/a' "$regred")"
check CA11 "o bruto continua íntegro na custódia" sim "$(tem 'ops@empresa.com' "$(ls "$cred"/fabrica/revisoes-brutos/issue-900/*.bruto)")"
export SEGREDO_CANARIO_134="canario-$$-nao-pode-aparecer"
check CA11 "variáveis de ambiente nunca entram no registro" nao "$(grep -rqF "$SEGREDO_CANARIO_134" "$cred/fabrica/revisoes" && echo sim || echo nao)"
unset SEGREDO_CANARIO_134
jm "$tmp/g1.json" '.nao_encontrado=["mande para fulano@empresa.com em https://evil.example/x e /home/fernando/segredo 10.0.0.5"] | .ambientes[0].run_url="https://ci.evil.example/run/1"' "$tmp/lista.json"
clr="$(nova_custodia)"; rr store put --custodia "$clr" --entrada "$tmp/ge1.json" --bruto "$tmp/lista.json" >/dev/null 2>&1
reglr="$(ls "$clr"/fabrica/revisoes/issue-900/serie-*/local/r001-*.json)"
check CA11 "redige texto livre dentro de listas e run_url externo" "nao nao nao nao nao" \
  "$(for x in fulano@empresa.com evil.example /home/fernando 10.0.0.5 ci.evil.example; do tem "$x" "$reglr"; done | paste -sd' ' -)"
jm "$tmp/g1.json" ".evidencias[0].resumo=\"clone em https://x:${token_falso}@github.com/o/r\"" "$tmp/segurl.json"
check CA11 "segredo dentro de URL é recusado com 5, não só redigido" 5 \
  "$(rc rr store put --custodia "$(nova_custodia)" --entrada "$tmp/ge1.json" --bruto "$tmp/segurl.json")"
jm "$tmp/ge1.json" ".execucao.id=\"$token_falso\"" "$tmp/segent.json"
check CA11 "segredo na entrada é recusado com 5" 5 "$(rc rr store put --custodia "$(nova_custodia)" --entrada "$tmp/segent.json" --bruto "$tmp/g1.json")"
jm "$tmp/g1.json" '.ambientes[0].entradas_ignoradas[0]|=(.caminho=".env")' "$tmp/auto.json"
jm "$tmp/ge1.json" '.ambiente_atual.entradas_ignoradas[0]|=(.caminho=".env")' "$tmp/autoe.json"
oauto="$tmp/origem-auto.git"; git init -q --bare "$oauto"
rr store put --custodia "$(nova_custodia)" --remoto "$oauto" --politica "$pol" --entrada "$tmp/autoe.json" --bruto "$tmp/auto.json" >/dev/null 2>"$tmp/err"
check CA11 "nao-sensivel autodeclarada fora da lista do projeto não publica hash" "nao desconhecida false" \
  "$(git --git-dir "$oauto" log -p fabrica-revisoes | grep -q cccccccccccc && echo sim || echo nao) $(git --git-dir "$oauto" show "fabrica-revisoes:issue-900/serie-feat_2f900-issue-state-json/r001/t001-$H1.json" | jq -r '.resultado.ambientes[0].entradas_ignoradas[0]|"\(.sensibilidade) \(.verificavel)"')"
csh="$(mktemp -d "$tmp/compartilhado-XXXXXX")"; git init -q --shared=group "$csh"; modo_antes="$(stat -c %a "$csh/.git")"
(cd "$csh" && rr store put --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1)
check CA11 "a raiz da custódia (diretório comum do git) não tem a permissão trocada" "$modo_antes" "$(stat -c %a "$csh/.git")"
mkdir -m 755 "$tmp/pub"
check CA11 "store get não troca a permissão do diretório do usuário" "755" \
  "$(rr store get --custodia "$cred" --issue 900 --serie "$serie" --destino "$tmp/pub/out" >/dev/null 2>&1; stat -c %a "$tmp/pub")"
check CA11 "destino de store get com acesso de outros é recusado" 6 \
  "$(rc rr store get --custodia "$cred" --issue 900 --serie "$serie" --destino "$tmp/pub")"
jm "$tmp/g1.json" '.achados[0].categoria="seguranca" | .achados[0].historico[0].motivo="injeção de comando em parse_labels via label" | .expansoes=[{"id":"X1","tipo":"risco-de-seguranca","motivo":"o label chega cru ao shell","origem":"scripts/issue-state.py","alvos":["scripts/dispatch.sh"]}]' "$tmp/segur.json"
os11="$tmp/origem-seguranca.git"; git init -q --bare "$os11"
csg="$(nova_custodia)"
rr store put --custodia "$csg" --remoto "$os11" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/segur.json" >/dev/null 2>"$tmp/err"
pub="$tmp/publicado.json"; git --git-dir "$os11" show "fabrica-revisoes:issue-900/serie-feat_2f900-issue-state-json/r001/t001-$H1.json" >"$pub"
check CA11 "texto do achado de segurança publicado como <restrito>" "<restrito> nao" \
  "$(jq -r '.resultado.achados[0].historico[0].motivo' "$pub") $(tem 'injeção de comando' "$pub")"
check CA11 "trechos citados pelo achado de segurança publicados como <restrito>" "<restrito> <restrito>" \
  "$(jq -r '[.resultado.evidencias[]|select(.id=="E1" or .id=="E3")|(.resumo // .trecho)]|join(" ")' "$pub")"
check CA11 "a publicação restrita continua válida" "valido" "$(jq -r .estado "$pub")"
check CA11 "a expansão de segurança é publicada como <restrito>" "<restrito>" "$(jq -r '.resultado.expansoes[0].motivo' "$pub")"
jm "$tmp/g1.json" '.ambientes[0].entradas_ignoradas[0]|=(.caminho=".env"|.sensibilidade="sensivel")' "$tmp/sens.json"
jm "$tmp/ge1.json" '.ambiente_atual.entradas_ignoradas[0]|=(.caminho=".env"|.sensibilidade="sensivel")' "$tmp/sense.json"
csn="$(nova_custodia)"
rr store put --custodia "$csn" --entrada "$tmp/sense.json" --bruto "$tmp/sens.json" >"$tmp/out" 2>"$tmp/err"
regsn="$(ls "$csn"/fabrica/revisoes/issue-900/serie-*/local/r001-*.json)"
check CA11 "entrada sensível com hash declarado vira julgamento-invalido" "julgamento-invalido" "$(jq -r .estado "$tmp/out")"
check CA11 "nenhum hash ou tamanho de entrada sensível no registro" "nao false" \
  "$(tem cccccccccccccccc "$regsn") $(jq -r '.entrada.ambiente_atual.entradas_ignoradas[0].verificavel' "$regsn")"
for vis in public desconhecida internal; do
  jm "$pol" ".visibilidade=\"$vis\"" "$tmp/pol-$vis.json"
  check CA11 "visibilidade $vis recusa a publicação" 11 \
    "$(rc rr store put --custodia "$(nova_custodia)" --remoto "$o" --politica "$tmp/pol-$vis.json" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
done
jm "$pol" '.publicar=false' "$tmp/pol-nao.json"
check CA11 "publicar false recusa" 11 "$(rc rr store put --custodia "$(nova_custodia)" --remoto "$o" --politica "$tmp/pol-nao.json" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
check CA11 "remoto sem política recusa" 11 "$(rc rr store put --custodia "$(nova_custodia)" --remoto "$o" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json")"
oint="$tmp/origem-interrompida.git"; git init -q --bare "$oint"
cin="$(nova_custodia)"
check CA11 "interrupção antes do push: nada publicado" "6 0" \
  "$(REVIEW_RESULT_TESTE_INTERROMPER=apos-commit rc rr store put --custodia "$cin" --remoto "$oint" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json") $(git --git-dir "$oint" rev-list --count fabrica-revisoes 2>/dev/null || echo 0)"
check CA11 "interrupção depois do push: publicado, registro local pendente" "6 1 0" \
  "$(REVIEW_RESULT_TESTE_INTERROMPER=apos-push rc rr store put --custodia "$cin" --remoto "$oint" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json") $(git --git-dir "$oint" rev-list --count fabrica-revisoes) $(find "$cin/fabrica/revisoes" -name 'r001-*.json' | wc -l | tr -d ' ')"
check CA11 "repetir depois da interrupção é idempotente e completa o registro local" "true 1 1" \
  "$(rr store put --custodia "$cin" --remoto "$oint" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" 2>/dev/null | jq -r .idempotente) $(git --git-dir "$oint" rev-list --count fabrica-revisoes) $(find "$cin/fabrica/revisoes" -name 'r001-*.json' | wc -l | tr -d ' ')"

echo "== CA12: projeção segura"
check CA12 "render da rodada 1 igual ao golden" "" "$(rr render "$fx/adr-0024-r1.json" | diff - "$fx/render-r1.md")"
check CA12 "render da rodada 2 igual ao golden" "" "$(rr render "$fx/adr-0024-r2.json" | diff - "$fx/render-r2.md")"
check CA12 "render da injeção igual ao golden" "" "$(rr render "$fx/injecao.json" | diff - "$fx/render-injecao.md")"
rr render "$fx/injecao.json" >"$tmp/inj.md"
check CA12 "sem HTML ativo" nao "$(grep -qiE '<(script|img|b|a |iframe)' "$tmp/inj.md" && echo sim || echo nao)"
check CA12 "sem comentário HTML" nao "$(grep -qF '<!--' "$tmp/inj.md" && echo sim || echo nao)"
check CA12 "sem marcador fabrica: formado" nao "$(grep -qE 'fabrica:(revisar|spec|custo)' "$tmp/inj.md" && echo sim || echo nao)"
check CA12 "sem menção formada" nao "$(grep -qE '@[A-Za-z0-9]' "$tmp/inj.md" && echo sim || echo nao)"
check CA12 "sem referência a issue formada" nao "$(grep -qE '#[0-9]' "$tmp/inj.md" && echo sim || echo nao)"
check CA12 "sem link Markdown formado" nao "$(grep -qE '\]\(' "$tmp/inj.md" && echo sim || echo nao)"
check CA12 "a tabela de achados mantém quatro linhas de seis colunas" "4 8" \
  "$(grep -c '^| A[0-9]' "$tmp/inj.md") $(grep '^| A[0-9]' "$tmp/inj.md" | sed 's/\\|//g' | awk -F'|' '{print NF}' | sort -u | paste -sd' ' -)"
check CA12 "envelope sem resultado vira linha de falha" sim \
  "$(rr render "$(ls "$h7"/r002-t003-*.json)" | grep -q 'Tentativa sem resultado válido' && echo sim)"

echo "== CA13: medição"
env13="$(ls "$h8"/r002-t001-*.json)"
rr stats "$env13" --historico "$h8" >"$tmp/st.json"
check CA13 "contagens derivadas (R2 completa)" "0 5 1" "$(jq -r '"\(.evidencias_reaproveitadas) \(.invalidadas_por_regra.I5) \(.nao_reutilizadas)"' "$tmp/st.json")"
# A R2 incremental do ADR (com evidência reaproveitada) continua coberta, como na #134.
c13="$(nova_custodia)"
rr store put --custodia "$c13" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
rr store put --custodia "$c13" --entrada "$tmp/ge2.json" --bruto "$tmp/g2.json" >/dev/null 2>&1
h13="$(exportar "$c13")"
rr stats "$(ls "$h13"/r002-t001-*.json)" --historico "$h13" >"$tmp/st13.json"
check CA13 "contagens derivadas (R2 incremental do ADR)" "1 5 0" "$(jq -r '"\(.evidencias_reaproveitadas) \(.invalidadas_por_regra.I5) \(.nao_reutilizadas)"' "$tmp/st13.json")"
check CA13 "duração desconhecida fica null" "null null null" "$(jq -r '"\(.duracao.inicio) \(.duracao.duracao_s) \(.duracao.fonte)"' "$tmp/st.json")"
rr stats "$env13" --coleta 2026-11-29T15:00:00Z >"$tmp/st.json"
check CA13 "a hora da coleta não vira o início" "null null 2026-11-29T15:00:00Z" "$(jq -r '"\(.duracao.inicio) \(.duracao.duracao_s) \(.duracao.coleta)"' "$tmp/st.json")"
rr stats "$env13" --inicio 2026-11-29T14:00:00Z --fim 2026-11-29T14:03:20Z >"$tmp/st.json"
check CA13 "duração com início e fim conhecidos" "200" "$(jq -r .duracao.duracao_s "$tmp/st.json")"
check CA13 "tokens sem fonte ficam null" "null null" "$(jq -r '"\(.tokens.valor) \(.tokens.fonte)"' "$tmp/st.json")"
check CA13 "tokens exigem fonte" 2 "$(rc rr stats "$env13" --tokens 10)"
check CA13 "reaproveitamento não é economia de tokens" nao "$(grep -qiE 'economi|poupad|saved' "$tmp/st.json" && echo sim || echo nao)"
check CA13 "instante fora do formato é erro de uso" 2 "$(rc rr stats "$env13" --inicio ontem --fim hoje)"

echo "== CA14 e CA15: ADRs e ausência de mudança de comportamento"
check CA14 "ADR 0024 continua proposto" sim "$(grep -q '^\*\*Status:\*\* proposto' "$raiz/docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md" && echo sim)"
check CA14 "ADR 0027 continua proposto" sim "$(grep -q '^\*\*Status:\*\* proposto' "$raiz/docs/adr/0027-review-results-numa-branch-orfa.md" && echo sim)"
check CA14 "as fixtures dos exemplos são os blocos do ADR 0024" "" \
  "$(python3 - "$raiz/docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md" "$fx" <<'PY'
import re, sys
blocos = re.findall(r"```json\n(.*?)\n```", open(sys.argv[1], encoding="utf-8").read(), re.S)
for nome, bloco in zip(("adr-0024-r1.json", "adr-0024-r2.json"), blocos):
    if open(f"{sys.argv[2]}/{nome}", encoding="utf-8").read() != bloco + "\n":
        print(f"{nome} difere do ADR")
PY
)"
check CA15 "AGENTS.md cita o script e o teste" "sim" \
  "$(grep -q 'review-result.py' "$raiz/AGENTS.md" && grep -q 'test-review-result.sh' "$raiz/AGENTS.md" && echo sim)"
check CA15 "nenhuma skill, agente ou workflow usa o núcleo novo" "" \
  "$(grep -rl 'review-result' "$raiz/skills" "$raiz/agents" "$raiz/agy-agents" "$raiz/hooks" "$raiz/githooks" "$raiz/templates" "$raiz/opencode" "$raiz/.github" 2>/dev/null | grep -v "/hooks/protect-main.sh$")"  # a recusa do store reconcile (SPEC-262, CA15) é a única menção permitida

echo "== V03 (D12): tentativa recusada por confidencialidade e continuidade das rodadas"
# cadeia H1 -> X (correção 1) -> Y (correção 2) -> Z (correção 3), só na linha de primeiros pais
git -C "$p" checkout -q -b v03 "$H1"
echo c1 >>"$p/scripts/issue-state.py"; git -C "$p" commit -qam "correção 1"; X="$(git -C "$p" rev-parse HEAD)"
echo c2 >>"$p/scripts/issue-state.py"; git -C "$p" commit -qam "correção 2"; Y="$(git -C "$p" rev-parse HEAD)"
echo c3 >>"$p/scripts/issue-state.py"; git -C "$p" commit -qam "correção 3"; Z="$(git -C "$p" rev-parse HEAD)"
git -C "$p" checkout -q feat
sed "s/$H2/$Y/g" "$tmp/g2.json" | jq '.rodada=3' >"$tmp/v3-g3.json"
sed "s/$H2/$Y/g" "$tmp/ge2.json" | jq '.rodada=3 | .motivo_rodada="correcao" | .execucao.id="exec-r3"' >"$tmp/v3-e3.json"
ev3() { # ev3 <rodada> <head> <motivo> <id da execução> -> arquivo
  local f; f="$(mktemp "$tmp/v3e-XXXXXX")"
  jm "$tmp/ge2.json" ".rodada=$1 | .head=\"$2\" | .arvore.head_antes=\"$2\" | .arvore.head_depois=\"$2\" | .ci.runs[0].head_sha=\"$2\" | .motivo_rodada=\"$3\" | .execucao.id=\"$4\"" "$f"
  echo "$f"
}
jq -n --arg t "$token_falso" '"" | ("{\"kind\":\"review_result\",\"resumo\":\"" + $t + "\"")' -r >"$tmp/v3-malformado.txt"
printf 'resposta truncada pelo teto de turnos com %s' "$token_falso" >"$tmp/v3-parcial.txt"
ov3="$tmp/origem-v03.git"; git init -q --bare "$ov3"
ca="$(nova_custodia)"
putv() { rr store put --custodia "$1" --remoto "$ov3" --politica "$pol" "${@:2}" >"$tmp/out" 2>"$tmp/err"; echo $?; }
check CA9 "V03 H0 válido (rodada 1)" "0 valido" "$(putv "$ca" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json") $(jq -r .estado "$tmp/out")"
check CA7 "V03 H1 recusado por segredo: saída 5 e registro mínimo" "5 recusado-confidencialidade true 1" \
  "$(putv "$ca" --entrada "$(ev3 2 "$X" correcao exec-r2a)" --bruto "$tmp/seg.json") $(jq -r '"\(.estado) \(.registrado) \(.tentativa)"' "$tmp/out")"
cp "$tmp/out" "$tmp/v3-rec.out"; cp "$tmp/err" "$tmp/v3-rec.err"
check CA9 "V03 H2 válido depois do recusado" "0 valido" "$(putv "$ca" --entrada "$tmp/v3-e3.json" --bruto "$tmp/v3-g3.json") $(jq -r .estado "$tmp/out")"
cb="$(nova_custodia)"; hv3="$(exportar "$cb" "$ov3")"
check CA9 "V03 recuperado em nova sessão: duas correções consumidas" "0 2 false" \
  "$(classifica "$hv3" "$(ev3 4 "$Y" ci-pendente exec-r4)") $(jq -r '"\(.correcoes_consumidas) \(.conta_como_correcao)"' "$tmp/out")"
check CA9 "V03 o anterior é o H2 válido, nunca o registro mínimo" "3 $Y" \
  "$(jq -r '"\(.resultado_anterior.rodada) \(.resultado_anterior.head)"' "$tmp/out")"
check CA9 "V03 terceira correção recusada" "9 limite-correcoes 2" \
  "$(classifica "$hv3" "$(ev3 4 "$Z" correcao exec-r4)") $(jq -r '"\(.motivo_modo) \(.correcoes_consumidas)"' "$tmp/out")"
check CA7 "V03 o registro mínimo é listado e nunca vira válido" "valido recusado-confidencialidade valido" \
  "$(rr store list --custodia "$cb" --remoto "$ov3" --issue 900 --serie "$serie" | jq -r '[.[].estado]|join(" ")')"
check CA7 "V03 stats conta a chamada do julgador da rodada recusada" "1" \
  "$(rr stats "$(ls "$hv3"/r002-*.json)" --historico "$hv3" | jq -r .chamadas_julgador)"
check CA8 "V03 gate do registro mínimo bloqueia" "true" \
  "$(gate_json "$(ev3 2 "$X" correcao exec-r2a)" "$hv3" "$(ls "$hv3"/r002-*.json)" | jq -r '.bloqueios|index("resultado-invalido")!=null')"
# repetição no mesmo head recusado
cr="$(nova_custodia)"
rr store put --custodia "$cr" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
rr store put --custodia "$cr" --entrada "$(ev3 2 "$X" correcao exec-a)" --bruto "$tmp/seg.json" >/dev/null 2>&1
check CA7 "V03 repetição recusada no mesmo head é outra tentativa" "5 2" \
  "$(rc rr store put --custodia "$cr" --entrada "$(ev3 2 "$X" repeticao-invalido exec-b)" --bruto "$tmp/seg.json") $(jq -r .tentativa "$tmp/out")"
rr store put --custodia "$cr" --entrada "$(ev3 2 "$X" repeticao-invalido exec-c)" --bruto "$tmp/g1.json" --parcial >/dev/null 2>&1
rr store put --custodia "$cr" --entrada "$tmp/v3-e3.json" --bruto "$tmp/v3-g3.json" >/dev/null 2>&1
check CA9 "V03 repetir o julgamento do head recusado não consome correção" "0 2" \
  "$(classifica "$(exportar "$cr")" "$(ev3 4 "$Y" ci-pendente exec-r4)") $(jq -r .correcoes_consumidas "$tmp/out")"
# as quatro origens do segredo
jm "$tmp/ge1.json" ".arvore.status_antes=\"token $token_falso\"" "$tmp/v3-entrada-seg.json"
for caso in "json-valido|--entrada $tmp/ge1.json --bruto $tmp/seg.json" \
            "json-malformado|--entrada $tmp/ge1.json --bruto $tmp/v3-malformado.txt" \
            "parcial|--entrada $tmp/ge1.json --bruto $tmp/v3-parcial.txt --parcial" \
            "review_input|--entrada $tmp/v3-entrada-seg.json --bruto $tmp/g1.json"; do
  nome="${caso%%|*}"; cs="$(nova_custodia)"; os_="$tmp/origem-seg-$nome.git"; git init -q --bare "$os_"
  # shellcheck disable=SC2086
  r="$(rr store put --custodia "$cs" --remoto "$os_" --politica "$pol" ${caso#*|} >"$tmp/out" 2>"$tmp/err"; echo $?)"
  check CA11 "V03 segredo em $nome: 5, registro mínimo e nenhum dado sensível" "5 true 0 nao" \
    "$r $(jq -r .registrado "$tmp/out") $(find "$cs" -type f -path '*revisoes-brutos*' | wc -l | tr -d ' ') $( { grep -rqF "$token_falso" "$cs" "$tmp/out" "$tmp/err" || git --git-dir "$os_" log -p --all | grep -qF "$token_falso"; } && echo sim || echo nao)"
done
reg3="$(git --git-dir "$ov3" show "fabrica-revisoes:issue-900/serie-feat_2f900-issue-state-json/r002/t001-$X.json")"
check CA11 "V03 o registro mínimo só tem identidades da coordenação" \
  "estado,head,issue,kind,motivos,ocorrencia,pr,projeto,rodada,serie,tentativa,version" "$(jq -r 'keys|join(",")' <<<"$reg3")"
check CA11 "V03 nem hash nem tamanho do conteúdo recusado aparecem" "nao nao" \
  "$(h="$(sha256sum "$tmp/seg.json" | cut -d' ' -f1)"; { grep -rqF "$h" "$ca" || git --git-dir "$ov3" log -p --all | grep -qF "$h"; } && echo sim || echo nao) $(grep -qE 'tamanho|sha256_bruto|falha' <<<"$reg3" && echo sim || echo nao)"
check CA11 "V03 saída e log não reproduzem o dado" "nao" "$(grep -qF "$token_falso" "$tmp/v3-rec.out" "$tmp/v3-rec.err" && echo sim || echo nao)"
jm "$tmp/ge1.json" '.execucao=null' "$tmp/v3-semexe.json"
ci_="$(nova_custodia)"
check CA11 "V03 sem identidade de execução: recusa sem fabricar registro" "5 false identidades-insuficientes 0" \
  "$(rc rr store put --custodia "$ci_" --entrada "$tmp/v3-semexe.json" --bruto "$tmp/seg.json") $(jq -r '"\(.registrado) \(.motivo_nao_registrado)"' "$tmp/out") $(find "$ci_" -type f -path '*revisoes*' ! -name 'trava-*.lock' | wc -l | tr -d ' ')"
jm "$tmp/ge1.json" ".serie=\"feat/$token_falso\"" "$tmp/v3-serieseg.json"
check CA11 "V03 segredo numa identidade: recusa sem registro e sem eco" "5 false nao" \
  "$(rc rr store put --custodia "$(nova_custodia)" --entrada "$tmp/v3-serieseg.json" --bruto "$tmp/g1.json") $(jq -r .registrado "$tmp/out") $(grep -qF "$token_falso" "$tmp/out" "$tmp/err" && echo sim || echo nao)"
# lacunas
cl="$(nova_custodia)"
rr store put --custodia "$cl" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
check CA9 "V03 rodada 3 sem a rodada 2 guardada é recusada" "3 1" \
  "$(rc rr store put --custodia "$cl" --entrada "$tmp/v3-e3.json" --bruto "$tmp/v3-g3.json") $(find "$cl" -type f -path '*revisoes/issue-*' | wc -l | tr -d ' ')"
check CA9 "V03 segredo numa lacuna: 5 sem registro" "5 false lacuna" \
  "$(rc rr store put --custodia "$cl" --entrada "$(ev3 3 "$Y" correcao exec-l)" --bruto "$tmp/seg.json") $(jq -r '"\(.registrado) \(.motivo_nao_registrado)"' "$tmp/out")"
check CA9 "V03 classify de rodada que pula outra é recusado" 3 "$(classifica "$(exportar "$cl")" "$(ev3 3 "$Y" correcao exec-l)")"
hb="$(exportar "$ca" "$ov3")"; rm -f "$hb"/r002-*.json
check CA9 "V03 histórico com buraco: classify recusa" 3 "$(classifica "$hb" "$(ev3 4 "$Y" ci-pendente exec-r4)")"
check CA8 "V03 histórico com buraco: gate bloqueia" "true" \
  "$(gate_json "$tmp/v3-e3.json" "$hb" "$(ls "$hb"/r003-*.json)" 2>/dev/null | jq -r '.bloqueios|index("historico-lacuna")!=null')"
# falha durante a persistência do registro mínimo
of="$tmp/origem-v03-falha.git"; git init -q --bare "$of"; cf="$(nova_custodia)"
putf() { rr store put --custodia "$cf" --remoto "$of" --politica "$pol" "$@" >"$tmp/out" 2>"$tmp/err"; echo $?; }
putf --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null
check CA10 "V03 interrupção antes do push: 5, sem registro, nada no remoto" "5 false persistencia-6 1" \
  "$(REVIEW_RESULT_TESTE_INTERROMPER=apos-commit putf --entrada "$(ev3 2 "$X" correcao exec-f)" --bruto "$tmp/seg.json") $(jq -r '"\(.registrado) \(.motivo_nao_registrado)"' "$tmp/out") $(git --git-dir "$of" rev-list --count fabrica-revisoes)"
check CA9 "V03 sem o registro, o avanço fica bloqueado" 3 "$(putf --entrada "$tmp/v3-e3.json" --bruto "$tmp/v3-g3.json")"
check CA10 "V03 interrupção depois do push: registro publicado, espelho local pendente" "5 false 2" \
  "$(REVIEW_RESULT_TESTE_INTERROMPER=apos-push putf --entrada "$(ev3 2 "$X" correcao exec-f)" --bruto "$tmp/seg.json") $(jq -r .registrado "$tmp/out") $(git --git-dir "$of" rev-list --count fabrica-revisoes)"
check CA10 "V03 repetir o registro mínimo é idempotente" "5 true true 1 2" \
  "$(putf --entrada "$(ev3 2 "$X" correcao exec-f)" --bruto "$tmp/seg.json") $(jq -r '"\(.registrado) \(.idempotente) \(.tentativa)"' "$tmp/out") $(git --git-dir "$of" rev-list --count fabrica-revisoes)"
check CA9 "V03 com o registro, a rodada seguinte avança" "0 valido" "$(putf --entrada "$tmp/v3-e3.json" --bruto "$tmp/v3-g3.json") $(jq -r .estado "$tmp/out")"
# concorrência do registro mínimo
oc="$tmp/origem-v03-conc.git"; git init -q --bare "$oc"
rr store put --custodia "$(nova_custodia)" --remoto "$oc" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
for i in 1 2 3; do
  e="$(ev3 2 "$X" correcao "exec-c$i")"
  (rr store put --custodia "$(nova_custodia)" --remoto "$oc" --politica "$pol" --entrada "$e" --bruto "$tmp/seg.json" \
    >"$tmp/v3c-$i.out" 2>"$tmp/v3c-$i.err"; echo $? >"$tmp/v3c-$i.rc") &
done
wait
check CA10 "V03 três registros mínimos simultâneos: todos gravados, tentativas distintas" "5 5 5|1 2 3|4" \
  "$(cat "$tmp"/v3c-?.rc | paste -sd' ' -)|$(jq -r 'select(.registrado) | .tentativa' "$tmp"/v3c-?.out | sort -n | paste -sd' ' -)|$(git --git-dir "$oc" rev-list --count fabrica-revisoes)"

echo "== D10 (D13): I8 conservadora para a evidência de CI"
amb_ci() { # amb_ci <ferramentas> <run_url> -> ambiente AMB2 em JSON
  printf '{"id":"AMB2","executor":"ci","runtime_observado":{"valor":null,"fonte":null},"isolamento":"runner-ci","ferramentas":%s,"entradas_ignoradas":[],"dependencias_externas":[],"run_url":"%s"}' "$1" "$2"; }
ev_ci='{"id":"E7","tipo":"ci","natureza":"comportamento","run_url":"https://github.com/exemplo/projeto/actions/runs/1","head_sha":.head,"conclusao":"success","ambiente":"AMB2","head":.head,"base_sha":.base.sha,"escopo":["**"],"escopo_completo":true,"motivo_escopo":"workflow","produzida_por":"verificador","reaproveitada_de":null}'
mesmo_head() { jm "$tmp/ge2.json" ".head=\"$H1\" | .arvore.head_antes=\"$H1\" | .arvore.head_depois=\"$H1\" | .head_anterior=\"$H1\" | .motivo_rodada=\"ci-pendente\" | .ci.runs[0].head_sha=\"$H1\" $1" "$tmp/d10.json"; echo "$tmp/d10.json"; }
hd="$(variante ".ambientes+=[$(amb_ci '{"python":"3.12.7"}' https://github.com/exemplo/projeto/actions/runs/1)] | .evidencias+=[$ev_ci]" '.')"
classifica "$hd" "$(mesmo_head '| .ambiente_atual.ferramentas.python="3.13.1"')" >/dev/null
check CA5 "D10 CI do mesmo head com ambiente divergente cai pela I8" "invalidada I8" "$(classe E7)"
check CA5 "D10 comando com ambiente divergente cai pela I8" "invalidada I8" "$(classe E1)"
amb_igual="$(jq -c '.ambiente_atual | {id:"AMB2", executor, runtime_observado:{valor:null,fonte:null}, isolamento, ferramentas, entradas_ignoradas, dependencias_externas, run_url:"https://github.com/exemplo/projeto/actions/runs/1"}' "$tmp/ge1.json")"
hd2="$(variante ".ambientes+=[$amb_igual] | .evidencias+=[$ev_ci]" '.')"
classifica "$hd2" "$(mesmo_head '')" >/dev/null
check CA5 "D10 CI do mesmo head e do mesmo run, sem ambiente atual de CI comparável, cai pela I8" "invalidada I8" "$(classe E7)"
check CA5 "D10 comando com ambiente equivalente não cai pela I8" "reutilizavel " "$(classe E1)"
classifica "$hd" "$tmp/ge2.json" >/dev/null
check CA5 "D10 CI de outro head com ambiente divergente acumula I2 e I8" "sim sim" \
  "$(classe E7 | grep -q I2 && echo sim) $(classe E7 | grep -q I8 && echo sim)"
check CA8 "D10 CI novo do head atual continua valendo no gate" "true" \
  "$(gate_json "$tmp/ge2.json" "$h8" "$env8" | jq -r '.pronto_revisao and ((.bloqueios|map(select(startswith("ci")))|length)==0)')"

echo "== Gate (D12): identidade da rodada julgada e continuidade a partir do envelope"
G() { gate_json "$3" "$1" "$2" 2>/dev/null | jq -r '.bloqueios|join(",")'; }
tem_cod() { [[ ",$1," == *",$2,"* ]] && echo sim || echo nao; }
sub_hist() { # sub_hist <origem> <globs...> -> pasta só com esses envelopes
  local d; d="$(mktemp -d "$tmp/sub-XXXXXX")"; local g; for g in "${@:2}"; do cp "$1"/$g "$d"/; done; echo "$d"; }
sed "s/$H2/$Y/g" "$tmp/g2a.json" | jq '.rodada=3' >"$tmp/gi-g3a.json"
ga="$(nova_custodia)"
rr store put --custodia "$ga" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
rr store put --custodia "$ga" --entrada "$(ev3 2 "$X" correcao exec-ga)" --bruto "$tmp/seg.json" >/dev/null 2>&1
check CA8 "gate: R3 que aprova, depois da R2 recusada, é guardada como válida" "valido aprovar" \
  "$(rr store put --custodia "$ga" --entrada "$tmp/v3-e3.json" --bruto "$tmp/gi-g3a.json" 2>/dev/null | jq -r .estado) $(jq -r .veredito "$tmp/gi-g3a.json")"
HA="$(exportar "$ga")"; envA3="$(ls "$HA"/r003-*.json)"
gb="$(nova_custodia)"
rr store put --custodia "$gb" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
rr store put --custodia "$gb" --entrada "$(ev3 2 "$X" correcao exec-gb)" --bruto "$tmp/g1.json" --parcial >/dev/null 2>&1
rr store put --custodia "$gb" --entrada "$tmp/v3-e3.json" --bruto "$tmp/gi-g3a.json" >/dev/null 2>&1
HB="$(exportar "$gb")"; envB3="$(ls "$HB"/r003-*.json)"
sed "s/$H2/$Y/g" "$tmp/g2a.json" >"$tmp/gi-g2y.json"
sed "s/$H2/$Y/g" "$tmp/ge2.json" | jq '.motivo_rodada="correcao" | .execucao.id="exec-gc2"' >"$tmp/gi-e2y.json"
jq '.rodada=3 | .resultado_anterior={"rodada":2,"head":.head}' "$tmp/gi-g2y.json" >"$tmp/gi-g3c.json"
jq '.rodada=3 | .head_anterior=.head | .motivo_rodada="ci-pendente" | .execucao.id="exec-gc3"' "$tmp/gi-e2y.json" >"$tmp/gi-e3c.json"
gc="$(nova_custodia)"
rr store put --custodia "$gc" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
check CA8 "gate: R2 válida no head Y" "valido" "$(rr store put --custodia "$gc" --entrada "$tmp/gi-e2y.json" --bruto "$tmp/gi-g2y.json" 2>/dev/null | jq -r .estado)"
estC3="$(rr store put --custodia "$gc" --entrada "$tmp/gi-e3c.json" --bruto "$tmp/gi-g3c.json" 2>/dev/null | jq -r .estado)"
HC="$(exportar "$gc")"; envC3="$(ls "$HC"/r003-*.json)"
jm "$tmp/v3-e3.json" '.rodada=2' "$tmp/gi-e3r2.json"
jm "$tmp/gi-e3c.json" '.rodada=4' "$tmp/gi-e3r4.json"
h1only="$(sub_hist "$h8" 'r001-*.json')"
# matriz de identidade e continuidade (veredito aprovar nos casos R3 de A e B)
c1="$(G "$h1only" "$env8" "$tmp/ge2.json")"
check CA8 "gate 1: histórico R1, envelope R2 fora do registro, entrada R2: continuidade válida, mas não registrado" "nao nao false" \
  "$(tem_cod "$c1" historico-lacuna) $(tem_cod "$c1" rodada) $(gate_json "$tmp/ge2.json" "$h1only" "$env8" | jq -r .pronto_revisao)"
c2="$(G "$(sub_hist "$HA" 'r001-*.json')" "$envA3" "$tmp/gi-e3r2.json")"
check CA8 "gate 2: histórico R1, envelope R3 que aprova, entrada R2: inválido, rodada e lacuna, sem depender do veredito" \
  "sim sim sim nao" "$(tem_cod "$c2" resultado-invalido) $(tem_cod "$c2" rodada) $(tem_cod "$c2" historico-lacuna) $(tem_cod "$c2" veredito)"
c3="$(G "$(sub_hist "$HA" 'r001-*.json')" "$envA3" "$tmp/v3-e3.json")"
check CA8 "gate 3: histórico R1, envelope R3 que aprova, entrada R3: lacuna" "sim nao" "$(tem_cod "$c3" historico-lacuna) $(tem_cod "$c3" veredito)"
check CA8 "gate 4: histórico R1 e R2 recusada, envelope R3, entrada R3: continuidade válida (fora do registro só bloqueia por isso)" "resultado-invalido,resultado-nao-registrado|" \
  "$(G "$(sub_hist "$HA" 'r001-*.json' 'r002-*.json')" "$envA3" "$tmp/v3-e3.json")|$(G "$HA" "$envA3" "$tmp/v3-e3.json")"
check CA8 "gate 5: histórico R1 e R2 inválida (parcial), envelope R3, entrada R3: continuidade válida (fora do registro só bloqueia por isso)" "resultado-invalido,resultado-nao-registrado|" \
  "$(G "$(sub_hist "$HB" 'r001-*.json' 'r002-*.json')" "$envB3" "$tmp/v3-e3.json")|$(G "$HB" "$envB3" "$tmp/v3-e3.json")"
c6="$(G "$(sub_hist "$HC" 'r001-*.json' 'r002-*.json')" "$envC3" "$tmp/gi-e3r4.json")"
check CA8 "gate 6: histórico R1 e R2 válida, envelope R3, entrada R4: identidade inválida" "sim sim" \
  "$(tem_cod "$c6" rodada) $(tem_cod "$c6" resultado-invalido)"
c7="$(G "$(sub_hist "$HC" 'r001-*.json' 'r002-*.json')" "$envC3" "$tmp/gi-e3c.json")"
check CA8 "gate 7: histórico R1 e R2 válida, envelope R3, entrada R3: continuidade válida (a R3 incoerente com a R2 continua inválida)" \
  "nao nao sim julgamento-invalido" "$(tem_cod "$c7" historico-lacuna) $(tem_cod "$c7" rodada) $(tem_cod "$c7" resultado-invalido) $estC3"
check CA2 "validate: resultado da R3 com entrada R2 é recusado pela identidade" "1 sim" \
  "$(rc rr validate --entrada "$tmp/gi-e3r2.json" "$tmp/gi-g3a.json") $(codigos | tr ',' '\n' | grep -qx head && echo sim)"
gs="$(nova_custodia)"; rr store put --custodia "$gs" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
check CA10 "store: R3 com histórico só da R1 é recusada" 3 \
  "$(rc rr store put --custodia "$gs" --entrada "$tmp/v3-e3.json" --bruto "$tmp/gi-g3a.json")"

echo "== SPEC-262 (262.1): o gate como decisão determinística"
# O gate lê o histórico por um snapshot do `store snapshot` (manifesto, âncora e ponteiros). Estes
# testes percorrem o caminho real (custódia temporária, `store snapshot`, `gate --snapshot`).
gent() { # gent <entrada-base> <filtro jq> <tentativa> -> arquivo da entrada do gate
  local f; f="$(mktemp "$tmp/gent-XXXXXX")"; jm "$1" ".tentativa=$3 | $2" "$f"; echo "$f"; }
snap() { # snap <custódia> [remoto] -> a pasta do snapshot; código em $tmp/snap.rc, saída em $tmp/snap.out
  local d; d="$(mktemp -u "$tmp/snap-XXXXXX")"
  if [[ -n "${2:-}" ]]; then rr store snapshot --custodia "$1" --remoto "$2" --issue 900 --serie "$serie" --saida "$d" >"$tmp/snap.out" 2>"$tmp/snap.err"
  else rr store snapshot --custodia "$1" --issue 900 --serie "$serie" --saida "$d" >"$tmp/snap.out" 2>"$tmp/snap.err"; fi
  echo $? >"$tmp/snap.rc"; echo "$d"; }
gsj() { rr gate --snapshot "$2" --custodia "$1" --repo "$p" --resultado "$4" --entrada "$3" 2>"$tmp/err"; } # custódia snapshot entrada envelope
gs() { gsj "$@" | jq -r '.bloqueios|join(",")'; }
cadeia() { # nova custódia com a R1 e a R2 que aprova (completa)
  local c; c="$(nova_custodia)"
  rr store put --custodia "$c" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
  rr store put --custodia "$c" --entrada "$tmp/ge2.json" --bruto "$tmp/g2a.json" >/dev/null 2>&1
  echo "$c"; }
env_de() { ls "$1"/r$(printf %03d "$2")-t$(printf %03d "$3")-*.json; } # env_de <pasta> <rodada> <tentativa>
gg2="$(gent "$tmp/ge2.json" '.' 1)"

c262="$(cadeia)"; s262="$(snap "$c262")"
check CA4 "store snapshot de uma série íntegra: ok, saída 0, marca d'água R2 t1" "0 ok 2 1" \
  "$(cat "$tmp/snap.rc") $(jq -r '"\(.estado) \(.marca_dagua.rodada) \(.marca_dagua.tentativa)"' "$tmp/snap.out")"
check CA4 "o snapshot guarda o manifesto, a execução produtora, a custódia, o tip e os SHA-256" "sim sim sim sim sim" \
  "$(jq -r '[(.execucao.id|length==32), (.custodia.sha256|length==64), (.arquivos|length==2), (.sha256_conjunto|length==64), has("tip")]|map(if . then "sim" else "nao" end)|join(" ")' "$s262/manifesto.json")"
check CA4 "gate sobre o snapshot verificado: pronto, sem bloqueio, com as contagens separadas" "true 2 1 1 1 inicial 1" \
  "$(gsj "$c262" "$s262" "$gg2" "$(env_de "$s262" 2 1)" | jq -r '"\(.pronto_revisao) \(.rodada) \(.tentativa) \(.correcoes_ciclo) \(.ciclo.id) \(.ciclo.fonte) \(.catalogo_versao)"')"
check CA10 "a saída do gate traz o total da issue e do ciclo separados" "1 1" \
  "$(gsj "$c262" "$s262" "$gg2" "$(env_de "$s262" 2 1)" | jq -r '"\(.correcoes_total_issue) \(.correcoes_ciclo)"')"
check CA4 "o --historico antigo sempre acrescenta historico-nao-verificado" "historico-nao-verificado,resultado-invalido" \
  "$(rr gate --repo "$p" --historico "$h8" --resultado "$env8" --entrada "$gg2" | jq -r '.bloqueios|join(",")')"

echo "== SPEC-262: rodada e tentativa superadas (G1 e G2)"
ge3="$tmp/ge3.json"; jm "$tmp/ge2.json" '.rodada=3 | .tentativa=null | .motivo_rodada="repeticao-invalido"' "$ge3"
jm "$tmp/g2a.json" '.rodada=3 | .veredito="corrigir"' "$tmp/g3x.json"
jm "$tmp/g2a.json" '.version=2' "$tmp/g2ver.json"
jm "$tmp/g2a.json" '.veredito="corrigir"' "$tmp/g2x.json"
for est in julgamento-invalido parcial malformado versao-desconhecida recusado-confidencialidade; do
  cx="$(cadeia)"
  case "$est" in
    julgamento-invalido) rr store put --custodia "$cx" --entrada "$ge3" --bruto "$tmp/g3x.json" >/dev/null 2>&1 ;;
    parcial) rr store put --custodia "$cx" --entrada "$ge3" --bruto "$tmp/g3x.json" --parcial >/dev/null 2>&1 ;;
    malformado) rr store put --custodia "$cx" --entrada "$ge3" --bruto "$tmp/malf.json" >/dev/null 2>&1 ;;
    versao-desconhecida) rr store put --custodia "$cx" --entrada "$ge3" --bruto "$tmp/g2ver.json" >/dev/null 2>&1 ;;
    recusado-confidencialidade) rr store put --custodia "$cx" --entrada "$ge3" --bruto "$tmp/seg.json" >/dev/null 2>&1 ;;
  esac
  sx="$(snap "$cx")"
  check CA1 "R1 válida, R2 que aprova e R3 $est: o gate da R2 dá rodada-superada (G1)" "false rodada-superada 3" \
    "$(gsj "$cx" "$sx" "$gg2" "$(env_de "$sx" 2 1)" | jq -r '"\(.pronto_revisao) \(.bloqueios|join(","))"') $(ls "$sx" | grep -c '^r00')"
done
cx="$(cadeia)"; sx="$(snap "$cx")"
check CA1 "a R2 que aprova, sem R3, continua pronta (controle da regressão G1)" "true" \
  "$(gsj "$cx" "$sx" "$gg2" "$(env_de "$sx" 2 1)" | jq -r .pronto_revisao)"
ge2t="$tmp/ge2t.json"; jm "$tmp/ge2.json" '.tentativa=null | .motivo_rodada="repeticao-invalido"' "$ge2t"
for est in julgamento-invalido parcial malformado versao-desconhecida recusado-confidencialidade; do
  cx="$(cadeia)"
  case "$est" in
    julgamento-invalido) rr store put --custodia "$cx" --entrada "$ge2t" --bruto "$tmp/g2x.json" >/dev/null 2>&1 ;;
    parcial) rr store put --custodia "$cx" --entrada "$ge2t" --bruto "$tmp/g2x.json" --parcial >/dev/null 2>&1 ;;
    malformado) rr store put --custodia "$cx" --entrada "$ge2t" --bruto "$tmp/malf.json" >/dev/null 2>&1 ;;
    versao-desconhecida) rr store put --custodia "$cx" --entrada "$ge2t" --bruto "$tmp/g2ver.json" >/dev/null 2>&1 ;;
    recusado-confidencialidade) rr store put --custodia "$cx" --entrada "$ge2t" --bruto "$tmp/seg.json" >/dev/null 2>&1 ;;
  esac
  sx="$(snap "$cx")"
  check CA2 "R2 t1 que aprova e R2 t2 $est: o gate da R2 t1 dá tentativa-superada (G2)" "false tentativa-superada" \
    "$(gsj "$cx" "$sx" "$gg2" "$(env_de "$sx" 2 1)" | jq -r '"\(.pronto_revisao) \(.bloqueios|join(","))"')"
done
cx="$(cadeia)"
check CA2 "t2 válida com conteúdo igual ao da t1 não cria tentativa (idempotência)" "0 1" \
  "$(rc rr store put --custodia "$cx" --entrada "$tmp/ge2.json" --bruto "$tmp/g2a.json") $(jq -r .tentativa "$tmp/out")"
jm "$tmp/g2a.json" '.nao_encontrado=["outro texto, ainda válido"]' "$tmp/g2dif.json"
rr store put --custodia "$cx" --entrada "$ge2t" --bruto "$tmp/g2dif.json" >/dev/null 2>&1
sx="$(snap "$cx")"
check CA2 "t2 válida com conteúdo diferente: ambígua, com o envelope já no histórico (G2)" "historico-ambiguo,resultado-invalido,tentativa-superada" \
  "$(gs "$cx" "$sx" "$gg2" "$(env_de "$sx" 2 1)")"
check CA2 "a ambiguidade também bloqueia a última tentativa" "sim" \
  "$(gs "$cx" "$sx" "$(gent "$tmp/ge2.json" '.' 2)" "$(env_de "$sx" 2 2)" | grep -q 'historico-ambiguo' && echo sim)"
check CA2 "o snapshot de uma série ambígua sai com 10" "10 ambiguo" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"

echo "== SPEC-262: histórico verificado, âncora e ponteiros (D12)"
c4="$(cadeia)"; s4="$(snap "$c4")"; env4="$(env_de "$s4" 2 1)"
cp -r "$s4" "$tmp/s4-sem"; rm "$tmp/s4-sem/manifesto.json"
check CA4 "pasta sem manifesto" "historico-nao-verificado,resultado-invalido" "$(gs "$c4" "$tmp/s4-sem" "$gg2" "$env4")"
s4b="$(snap "$c4")"
check CA4 "snapshot de outra execução, mesmo internamente coerente" "historico-nao-verificado,resultado-invalido" "$(gs "$c4" "$s4" "$gg2" "$env4")"
cp -r "$s4b" "$tmp/s4-menos"; rm "$(env_de "$tmp/s4-menos" 1 1)"
check CA4 "arquivo a menos" "historico-corrompido,historico-lacuna,resultado-invalido" "$(gs "$c4" "$tmp/s4-menos" "$gg2" "$env4" | tr ',' '\n' | grep -v '^resultado-nao-registrado$' | paste -sd, -)"
cp -r "$s4b" "$tmp/s4-mais"; cp "$(env_de "$tmp/s4-mais" 1 1)" "$tmp/s4-mais/r009-t001-$H1.json"
check CA4 "arquivo a mais" "sim" "$(gs "$c4" "$tmp/s4-mais" "$gg2" "$env4" | grep -q historico-corrompido && echo sim)"
cp -r "$s4b" "$tmp/s4-alt"; jq '.resultado.nao_encontrado=["adulterado"]' "$(env_de "$tmp/s4-alt" 2 1)" >"$tmp/alt.json" && cp "$tmp/alt.json" "$(env_de "$tmp/s4-alt" 2 1)"
check CA4 "arquivo alterado" "sim" "$(gs "$c4" "$tmp/s4-alt" "$gg2" "$env4" | grep -q historico-corrompido && echo sim)"
cp -r "$s4b" "$tmp/s4-man"; jq '.estado="ok" | .arquivos={}' "$tmp/s4-man/manifesto.json" >"$tmp/man.json" && cp "$tmp/man.json" "$tmp/s4-man/manifesto.json"
check CA4 "manifesto adulterado depois do snapshot" "sim" "$(gs "$c4" "$tmp/s4-man" "$gg2" "$env4" | grep -q historico-corrompido && echo sim)"
check CA4 "pasta de snapshot inexistente: erro de leitura vira código (P7)" "historico-inacessivel,historico-lacuna,resultado-invalido,resultado-nao-registrado 0" \
  "$(gs "$c4" "$tmp/nao-existe" "$gg2" "$env4") $(rc rr gate --snapshot "$tmp/nao-existe" --custodia "$c4" --repo "$p" --resultado "$env4" --entrada "$gg2")"
# manifesto reconstruído depois da remoção de uma tentativa na custódia
c4r="$(cadeia)"; reg4r="$(find "$c4r" -path '*local/r002-t001-*' -type f)"; rm "$reg4r"
s4r="$(snap "$c4r")"
check CA4 "remoção da última tentativa na custódia e snapshot novo: a âncora tem a R2 (saída 4)" "4 corrompido" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
check CA4 "manifesto reconstruído: o gate dá historico-corrompido" "sim" \
  "$(gs "$c4r" "$s4r" "$gg2" "$env4" | grep -q historico-corrompido && echo sim)"
c4s="$(cadeia)"; reg4s="$(find "$c4s" -path '*local/r002-t001-*' -type f)"; echo '{}' >"$reg4s"
snap "$c4s" >/dev/null
check CA4 "arquivo da custódia substituído: corrompido" "4 corrompido" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
# snapshot antigo coerente: a âncora avançou depois dele
c4a="$(cadeia)"; s4a="$(snap "$c4a")"
jm "$tmp/ge2.json" '.tentativa=null | .motivo_rodada="repeticao-invalido"' "$tmp/ge2tt.json"
rr store put --custodia "$c4a" --entrada "$tmp/ge2tt.json" --bruto "$tmp/malf.json" >/dev/null 2>&1
check CA4 "snapshot antigo internamente consistente, com a marca d'água abaixo da âncora" "sim sim" \
  "$(gs "$c4a" "$s4a" "$gg2" "$(env_de "$s4a" 2 1)" | grep -q historico-desatualizado && echo sim) $(gs "$c4a" "$s4a" "$gg2" "$(env_de "$s4a" 2 1)" | grep -q resultado-invalido && echo sim)"
# sem âncora local
c4n="$(cadeia)"; find "$c4n" -name 'ancora-*' -delete
s4n="$(snap "$c4n")"
check CA4 "sem âncora e com histórico conhecido: sem-ancora (saída 14), nunca a primeira rodada" "14 sem-ancora" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
check CA4 "o gate dá historico-sem-ancora" "historico-sem-ancora,resultado-invalido" "$(gs "$c4n" "$s4n" "$gg2" "$env4")"
# ausente comprovado só sem âncora, sem ponteiro e sem envelope
c4v="$(nova_custodia)"; s4v="$(snap "$c4v")"
check CA4 "série sem âncora, sem ponteiro e sem envelope: ausente-comprovado (saída 0)" "0 ausente-comprovado" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
gg1="$(gent "$tmp/ge1.json" '.pr=901' 1)"
check CA4 "ausente-comprovado: resultado de uma rodada que não está no registro" "sim" \
  "$(gs "$c4v" "$s4v" "$gg1" "$(env_de "$s4" 1 1)" | grep -q resultado-nao-registrado && echo sim)"
gp="$(gent "$tmp/ge1.json" '.pr=901 | .ponteiros_publicados=[{"caminho":"local/r001-t001-'"$H1"'.json","sha256":"'"$(printf 'f%.0s' {1..64})"'"}]' 1)"
check CA4 "ponteiro publicado e nenhum envelope local: a perda do histórico não é a primeira rodada" "sim" \
  "$(gs "$c4v" "$s4v" "$gp" "$(env_de "$s4" 1 1)" | grep -q historico-sem-ancora && echo sim)"
# ponteiros
sha_r2="$(sha256sum "$env4" | cut -d' ' -f1)"
gpo="$(gent "$tmp/ge2.json" '.ponteiros_publicados=[{"caminho":"local/r002-t001-'"$H2"'.json","sha256":"'"$sha_r2"'"}]' 1)"
check CA4 "ponteiro presente no snapshot, com o mesmo SHA-256: sem bloqueio" "true" "$(gsj "$c4" "$s4b" "$gpo" "$env4" | jq -r .pronto_revisao)"
gpr="$(gent "$tmp/ge2.json" '.ponteiros_publicados=[{"caminho":"issue-900/serie-x/r003/t001-'"$H2"'.json","sha256":"'"$sha_r2"'"}]' 1)"
check CA4 "ponteiro de tentativa que o snapshot não tem: historico-corrompido" "sim" "$(gs "$c4" "$s4b" "$gpr" "$env4" | grep -q historico-corrompido && echo sim)"
gph="$(gent "$tmp/ge2.json" '.ponteiros_publicados=[{"caminho":"local/r002-t001-'"$H2"'.json","sha256":"'"$(printf 'e%.0s' {1..64})"'"}]' 1)"
check CA4 "ponteiro com SHA-256 diferente: historico-corrompido" "sim" "$(gs "$c4" "$s4b" "$gph" "$env4" | grep -q historico-corrompido && echo sim)"
gpn="$(gent "$tmp/ge2.json" '.ponteiros_publicados=null' 1)"
check CA4 "ponteiros que não puderam ser lidos: historico-nao-verificado" "sim" "$(gs "$c4" "$s4b" "$gpn" "$env4" | grep -q historico-nao-verificado && echo sim)"
# reserva aberta
c4p="$(cadeia)"
rdir="$c4p/fabrica/revisoes/issue-900/serie-feat_2f900-issue-state-json/reservas"
mkdir -p "$rdir"; chmod 700 "$rdir"
nonce="$(printf 'a%.0s' {1..32})"
reserva() { jq -n --arg n "$nonce" --arg s "$serie" --arg e "$1" --argjson r "$2" --argjson t "$3" \
  '{kind:"review_reserva",version:1,nonce:$n,issue:900,serie:$s,rodada:$r,tentativa:$t,estado:$e,envelope_sha256:null}' >"$rdir/$nonce.json"; }
for est in reservada lancada concluida persistindo persistida; do
  reserva "$est" 3 1; sp="$(snap "$c4p")"
  check CA14 "reserva $est no snapshot: pendente (saída 12) e tentativa-pendente no gate" "12 pendente tentativa-pendente" \
    "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out") $(gs "$c4p" "$sp" "$gg2" "$(env_de "$sp" 2 1)")"
done
reserva fechada 3 1; sp="$(snap "$c4p")"
check CA14 "reserva fechada não bloqueia" "0 ok" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
reserva abandonada 3 1; sp="$(snap "$c4p")"
check CA15 "reserva abandonada: o gate da R2 anterior dá rodada-superada (a série reconciliada exige uma rodada nova)" "rodada-superada" "$(gs "$c4p" "$sp" "$gg2" "$(env_de "$sp" 2 1)")"
echo '{"kind":"review_reserva"}' >"$rdir/$nonce.json"
snap "$c4p" >/dev/null
check CA14 "reserva fora do formato: corrompido" "4 corrompido" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
# limite do mesmo UID: reescrita coordenada da custódia, da âncora e dos ponteiros não é detectada
c4u="$(cadeia)"; rm "$(find "$c4u" -path '*local/r002-t001-*' -type f)"
python3 - "$script" "$c4u" "$serie" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("m", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
raiz, serie = sys.argv[2], sys.argv[3]
m.os.remove(m.os.path.join(raiz, "fabrica", "revisoes", m._nome_ancora(900, serie, "local")))
envs = m.ler_locais(raiz, 900, serie)
m.atualizar_ancora(raiz, 900, serie, "local", envs)   # a âncora passa a conhecer só a R1
PY
s4u="$(snap "$c4u")"
check CA4 "limite do mesmo UID: reescrever de forma coordenada a custódia e a âncora não é detectado (o snapshot sai ok)" "0 ok" \
  "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
check CA4 "limite do mesmo UID: sem ponteiro publicado da R2, o gate da R1 não vê o histórico removido" "nao" \
  "$(gs "$c4u" "$s4u" "$(gent "$tmp/ge1.json" '.pr=901' 1)" "$(env_de "$s4u" 1 1)" | grep -q 'historico-\|rodada-superada' && echo sim || echo nao)"

echo "== SPEC-262: tip remoto (rollback) e âncora criada pelo snapshot remoto"
o4="$tmp/origem-262.git"; git init -q --bare "$o4"
cr4="$(nova_custodia)"
putr4() { rr store put --custodia "$cr4" --remoto "$o4" --politica "$pol" --entrada "$1" --bruto "$2" >/dev/null 2>&1; }
putr4 "$tmp/ge1.json" "$tmp/g1.json"; tip1="$(git --git-dir "$o4" rev-parse fabrica-revisoes)"
putr4 "$tmp/ge2.json" "$tmp/g2a.json"
sr="$(snap "$cr4" "$o4")"
check CA4 "snapshot remoto íntegro: ok, com o tip do remoto" "0 ok sim" \
  "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out") $([[ "$(jq -r .tip "$tmp/snap.out")" == "$(git --git-dir "$o4" rev-parse fabrica-revisoes)" ]] && echo sim)"
git --git-dir "$o4" update-ref refs/heads/fabrica-revisoes "$tip1"
srr="$(snap "$cr4" "$o4")"
check CA4 "rollback do tip remoto para um ancestral do tip ancorado: desatualizado (saída 13)" "13 desatualizado" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
check CA4 "o gate dá historico-desatualizado" "sim" "$(gs "$cr4" "$srr" "$gg2" "$(env_de "$sr" 2 1)" | grep -q historico-desatualizado && echo sim)"
# outra sessão, sem âncora local, com a política e o remoto: a âncora nasce do snapshot remoto
or2="$tmp/origem-262b.git"; git init -q --bare "$or2"; cn4="$(nova_custodia)"
rr store put --custodia "$cn4" --remoto "$or2" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
rr store put --custodia "$cn4" --remoto "$or2" --politica "$pol" --entrada "$tmp/ge2.json" --bruto "$tmp/g2a.json" >/dev/null 2>&1
cn5="$(nova_custodia)"; sn5="$(snap "$cn5" "$or2")"
check CA4 "remoto com envelopes e sem âncora local: ok-sem-ancora-previa (a âncora local é criada)" "0 ok-sem-ancora-previa 1" \
  "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out") $(find "$cn5" -name 'ancora-*' | wc -l | tr -d ' ')"
sha_n="$(sha256sum "$(env_de "$sn5" 2 1)" | cut -d' ' -f1)"
gpn5="$(gent "$tmp/ge2.json" '.ponteiros_publicados=[{"caminho":"issue-900/serie-x/r002/t001-'"$H2"'.json","sha256":"'"$sha_n"'"}]' 1)"
check CA4 "ok-sem-ancora-previa aceito quando nenhum ponteiro falta" "true" "$(gsj "$cn5" "$sn5" "$gpn5" "$(env_de "$sn5" 2 1)" | jq -r .pronto_revisao)"
gpn6="$(gent "$tmp/ge2.json" '.ponteiros_publicados=[{"caminho":"issue-900/serie-x/r003/t001-'"$H2"'.json","sha256":"'"$sha_n"'"}]' 1)"
check CA4 "ok-sem-ancora-previa com ponteiro faltando: bloqueia" "sim" "$(gs "$cn5" "$sn5" "$gpn6" "$(env_de "$sn5" 2 1)" | grep -q historico-corrompido && echo sim)"

echo "== SPEC-262: identidade e continuidade (CA5)"
# um campo por vez, sobre o histórico verificado da R2 (h8); cada fixture tem exatamente o código esperado
check CA5 "serie diferente" "serie" "$(gm '.serie="outra/serie"')"
check CA5 "projeto.repo diferente" "projeto" "$(gm '.projeto.repo="outro/projeto"')"
check CA5 "projeto.repo_id diferente" "projeto" "$(gm '.projeto.repo_id=777')"
check CA5 "base.ref diferente" "base" "$(gm '.base.ref="origin/outra"')"
check CA5 "rodada da entrada diferente da do envelope" "resultado-invalido,rodada" "$(gm '.rodada=3')"
check CA5 "tentativa diferente" "tentativa" "$(gm '.tentativa=2')"
check CA5 "tentativa nula na entrada do gate" "sim" \
  "$(jm "$tmp/ge2.json" '.tentativa=null' "$tmp/t.json"; gs "$c262" "$s262" "$tmp/t.json" "$(env_de "$s262" 2 1)" | grep -q '^tentativa$' && echo sim)"
check CA5 "arvore diferente da julgada" "entrada-divergente:arvore" "$(gm '.arvore.status_depois="?? scripts/x.py"')"
check CA5 "ambiente_atual diferente da julgada" "entrada-divergente:ambiente_atual" "$(gm '.ambiente_atual.ferramentas.python="3.13.1"')"
check CA5 "dod_blob diferente da julgada" "entrada-divergente:dod_blob" "$(gm ".dod_blob=\"$S6\"")"
check CA5 "motivo_rodada diferente da julgada" "sim sim" \
  "$(gm '.motivo_rodada="ci-pendente"' | grep -q 'entrada-divergente:motivo_rodada' && echo sim) $(gm '.motivo_rodada="ci-pendente"' | grep -q 'entrada-divergente' && echo sim)"
check CA5 "cas_esperados diferente da julgada" "cas-incompletos,entrada-divergente:cas_esperados" "$(gm '.cas_esperados+=["CA4"]')"
check CA5 "execucao diferente da julgada" "entrada-divergente:execucao,execucao-nao-confirmada" "$(gm '.execucao.id="exec-outra"')"
check CA5 "ciclo diferente do julgado" "sim" \
  "$(gm '.ciclo={"id":2,"abertura":{"comentario_id":9,"autor":"u","criado_em":"2026-11-21T10:00:00Z","sha256_corpo":"'"$(printf 'a%.0s' {1..64})"'"},"fonte":"solicitacao-humana"}' | grep -q 'entrada-divergente:ciclo' && echo sim)"
# observação fresca: só estes campos podem mudar entre o julgamento e o gate
check CA5 "base.sha, base.drift, ci, verificacoes_usuario, pedidos_pendentes, labels e politica_publicacao podem mudar" "" \
  "$(gm ".base.sha=\"$M2\" | .base.drift=\"em-dia\" | .ci.runs[0].run_url=\"https://github.com/exemplo/projeto/actions/runs/9\" | .verificacoes_usuario=[] | .pedidos_pendentes=0 | .labels=[\"spec-aprovada\"] | .politica_publicacao={\"publicar\":true,\"visibilidade\":\"private\",\"entradas_nao_sensiveis\":[]} | .ponteiros_publicados=[]")"
check CA5 "uma entrada com label fora do conjunto fechado é erro de esquema, nunca código" "1 tipo" \
  "$(jm "$tmp/ge2.json" '.labels=["spec-aprovada","rotulo-novo"]' "$tmp/t.json"; rc rr gate --historico "$h8" --resultado "$env8" --entrada "$tmp/t.json") $(grep -o 'invalido: [a-z]*' "$tmp/out" | head -1 | cut -d' ' -f2)"

echo "== SPEC-262: spec e aprovação normativa (CA6, D16)"
check CA6 "sem evento labeled" "spec-indeterminada" "$(gm '.aprovacao.evento=null')"
check CA6 "aprovador sem permissão de escrita" "spec-indeterminada" "$(gm '.aprovacao.aprovador_permissao="read"')"
check CA6 "permissão do aprovador não lida" "spec-indeterminada" "$(gm '.aprovacao.aprovador_permissao=null')"
check CA6 "nenhum pedido fabrica:spec antes do evento" "spec-indeterminada" "$(gm '.aprovacao.pedido=null')"
check CA6 "pedido editado depois do evento" "spec-indeterminada" "$(gm '.aprovacao.pedido.atualizado_em="2026-11-20T13:00:00Z"')"
check CA6 "pedido posterior ao evento" "spec-indeterminada" "$(gm '.aprovacao.pedido.criado_em="2026-11-20T13:00:00Z" | .aprovacao.pedido.atualizado_em="2026-11-20T13:00:00Z"')"
check CA6 "blob citado inexistente no repositório" "spec-indeterminada" "$(gm '.aprovacao.blob_existe=false')"
check CA6 "blob citado não verificado" "spec-indeterminada" "$(gm '.aprovacao.blob_existe=null')"
check CA6 "pedido sem o commit" "spec-indeterminada" "$(gm '.aprovacao.pedido.commit=null')"
check CA6 "timeline indisponível (a leitura inteira falhou)" "spec-indeterminada" "$(gm '.aprovacao=null')"
check CA6 "revogação e substituição não lidas" "spec-indeterminada" "$(gm '.aprovacao.revogada=null')"
check CA6 "unlabeled depois do evento" "spec-nao-aprovada" "$(gm '.aprovacao.revogada=true')"
check CA6 "pedido fabrica:spec novo depois do evento (substituição)" "spec-nao-aprovada" "$(gm '.aprovacao.substituida=true')"
check CA6 "label spec-aprovada ausente" "spec-nao-aprovada" "$(gm '.labels=[]')"
check CA6 "só a label, sem o registro da aprovação, não aprova" "spec-indeterminada" "$(gm '.aprovacao=null | .labels=["spec-aprovada"]')"
check CA6 "uma linha de aprovação humana na spec da branch, sem o evento, não aprova" "spec-indeterminada" \
  "$(gm '.aprovacao=null | .spec_aprovada.fonte="Aprovação humana: linha da própria spec"')"
check CA6 "blob atual diferente do julgado e do aprovado (spec editada depois da aprovação)" "spec-diverge" "$(gm ".spec.blob=\"$S6\"")"
check CA6 "blob do pedido diferente do aprovado declarado" "spec-diverge" "$(gm ".aprovacao.pedido.blob=\"$S6\"")"
check CA6 "blob aprovado diferente do julgado" "spec-diverge" "$(gm ".spec_aprovada.blob=\"$S6\" | .aprovacao.pedido.blob=\"$S6\"")"
check CA6 "CAs incompletos" "cas-incompletos,entrada-divergente:cas_esperados" "$(gm '.cas_esperados=["CA1"]')"

echo "== SPEC-262: evidência coerente com a classificação (CA7)"
# a classificação do ADR (incremental) já está em class-r2.json; a R2 completa tem as listas ajustadas
check CA7 "validate --classificacao: o resultado da R2 completa é coerente com o classify" "0" \
  "$(rc rr validate --entrada "$tmp/ge2.json" --anterior "$tmp/g1.json" --classificacao "$tmp/class-r2.json" "$tmp/g2a.json")"
check CA7 "evidência reaproveitada numa rodada completa" "1 classificacao" \
  "$(jm "$tmp/g2a.json" '.evidencias[0].reaproveitada_de=1' "$tmp/t.json"; rc rr validate --entrada "$tmp/ge2.json" --anterior "$tmp/g1.json" --classificacao "$tmp/class-r2.json" "$tmp/t.json") $(codigos | tr ',' '\n' | grep -x classificacao)"
check CA7 "evidencias_invalidadas com regras diferentes das do classify" "1 classificacao" \
  "$(jm "$tmp/g2a.json" '.evidencias_invalidadas|=map(if .id=="E1" then .regras=["I5","I8"] else . end)' "$tmp/t.json"; rc rr validate --entrada "$tmp/ge2.json" --anterior "$tmp/g1.json" --classificacao "$tmp/class-r2.json" "$tmp/t.json") $(codigos | tr ',' '\n' | grep -x classificacao)"
check CA7 "evidencias_invalidadas com um ID a menos" "1 classificacao" \
  "$(jm "$tmp/g2a.json" '.evidencias_invalidadas|=map(select(.id!="E4")) | .evidencias_nao_reutilizadas+=[{"id":"E4","motivo":"rodada-completa"}]' "$tmp/t.json"; rc rr validate --entrada "$tmp/ge2.json" --anterior "$tmp/g1.json" --classificacao "$tmp/class-r2.json" "$tmp/t.json") $(codigos | tr ',' '\n' | grep -x classificacao)"
check CA7 "evidencias_nao_reutilizadas com motivo diferente" "1 classificacao" \
  "$(jm "$tmp/g2a.json" '.evidencias_nao_reutilizadas|=map(.motivo="substituida")' "$tmp/t.json"; rc rr validate --entrada "$tmp/ge2.json" --anterior "$tmp/g1.json" --classificacao "$tmp/class-r2.json" "$tmp/t.json") $(codigos | tr ',' '\n' | grep -x classificacao)"
check CA7 "classificação que não é a saída do classify" "1 classificacao" \
  "$(echo '{"x":1}' >"$tmp/classif-ruim.json"; rc rr validate --entrada "$tmp/ge2.json" --anterior "$tmp/g1.json" --classificacao "$tmp/classif-ruim.json" "$tmp/g2a.json") $(codigos | tr ',' '\n' | grep -x classificacao)"
# no gate: a R2 válida (estrutura e coerência) mas incompatível com o classify
gtent() { # gtent <filtro do resultado> -> bloqueios do gate da R2 com esse resultado, numa custódia nova
  local cx; cx="$(nova_custodia)"; jm "$tmp/g2a.json" "$1" "$tmp/gt.json"
  rr store put --custodia "$cx" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
  rr store put --custodia "$cx" --entrada "$tmp/ge2.json" --bruto "$tmp/gt.json" >/dev/null 2>&1
  local sx; sx="$(snap "$cx")"; gs "$cx" "$sx" "$gg2" "$(env_de "$sx" 2 1)"; }
check CA7 "gate: R2 coerente com o classify" "" "$(gtent '.')"
check CA7 "gate: evidencias_invalidadas com regras diferentes" "evidencia-incompativel" "$(gtent '.evidencias_invalidadas|=map(if .id=="E1" then .regras=["I5","I8"] else . end)')"
check CA7 "gate: evidencias_nao_reutilizadas com motivo diferente" "evidencia-incompativel" "$(gtent '.evidencias_nao_reutilizadas|=map(.motivo="sanitizada")')"
check CA7 "gate: ID a menos nas invalidadas" "evidencia-incompativel" \
  "$(gtent '.evidencias_invalidadas|=map(select(.id!="E4")) | .evidencias_nao_reutilizadas+=[{"id":"E4","motivo":"rodada-completa"}]')"
jm "$tmp/g2.json" 'del(.achados[3]) | .veredito="aprovar"' "$tmp/g2inc.json"
cx="$(nova_custodia)"; rr store put --custodia "$cx" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
rr store put --custodia "$cx" --entrada "$tmp/ge2.json" --bruto "$tmp/g2inc.json" >/dev/null 2>&1; sx="$(snap "$cx")"
check CA7 "gate: resultado.modo incremental dá modo-nao-suportado (a incremental é da #263)" "sim" \
  "$(gs "$cx" "$sx" "$gg2" "$(env_de "$sx" 2 1)" | grep -q modo-nao-suportado && echo sim)"

echo "== SPEC-262: fluxo, ciclo e orçamento (CA10)"
check CA10 "precisa-info" "precisa-info" "$(gm '.labels=["spec-aprovada","precisa-info"]')"
check CA10 "labels nulo (leitura falhou)" "entrada-incompleta:labels" "$(gm '.labels=null')"
check CA10 "ciclo nulo" "entrada-divergente:ciclo,entrada-incompleta:ciclo" "$(gm '.ciclo=null')"
check CA10 "ponteiros_publicados e aprovacao ausentes do esquema histórico continuam válidos" "0" \
  "$(jm "$tmp/ge2.json" 'del(.ciclo,.ponteiros_publicados,.aprovacao)' "$tmp/t.json"; rc rr validate --entrada "$tmp/t.json" --anterior "$tmp/g1.json" "$tmp/g2.json")"
check CA10 "motivo_rodada contra os fatos (primeira com histórico) dá entrada-incoerente" "sim" \
  "$(c10="$(nova_custodia)"; jm "$tmp/ge2.json" '.motivo_rodada="primeira"' "$tmp/ge2p.json"
     rr store put --custodia "$c10" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
     rr store put --custodia "$c10" --entrada "$tmp/ge2p.json" --bruto "$tmp/g2a.json" >/dev/null 2>&1
     s10="$(snap "$c10")"; gs "$c10" "$s10" "$(gent "$tmp/ge2p.json" '.' 1)" "$(env_de "$s10" 2 1)" | grep -q entrada-incoerente && echo sim)"
ciclo2='{"id":2,"abertura":{"comentario_id":9,"autor":"usuario","criado_em":"2026-11-21T10:00:00Z","sha256_corpo":"'"$(printf 'a%.0s' {1..64})"'"},"fonte":"solicitacao-humana"}'
check CA10 "ciclo novo com solicitação registrada e o anterior no histórico: coerente" "" \
  "$(c10="$(nova_custodia)"; rr store put --custodia "$c10" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
     jm "$tmp/ge2.json" ".ciclo=$ciclo2" "$tmp/ge2c.json"; rr store put --custodia "$c10" --entrada "$tmp/ge2c.json" --bruto "$tmp/g2a.json" >/dev/null 2>&1
     s10="$(snap "$c10")"; gs "$c10" "$s10" "$(gent "$tmp/ge2c.json" '.' 1)" "$(env_de "$s10" 2 1)")"
for caso in 'ciclo que diminui|.ciclo={"id":1,"abertura":null,"fonte":"inicial"}' \
            'ciclo que pula um número|.ciclo.id=3' \
            'ciclo declarado sem solicitação|.ciclo={"id":2,"abertura":null,"fonte":"solicitacao-humana"}' \
            'ciclo inicial com abertura|.ciclo.fonte="inicial"'; do
  nome="${caso%%|*}"; filtro="${caso#*|}"
  check CA10 "$nome: entrada-incoerente" "sim" \
    "$(c10="$(nova_custodia)"; rr store put --custodia "$c10" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
       case "$nome" in
         'ciclo que diminui') jm "$tmp/ge2.json" ".ciclo=$ciclo2" "$tmp/ge2c.json"; rr store put --custodia "$c10" --entrada "$tmp/ge2c.json" --bruto "$tmp/g2a.json" >/dev/null 2>&1
            # a R3 volta ao ciclo 1 depois de a R2 abrir o 2
            jm "$tmp/ge2c.json" '.rodada=3 | .tentativa=null | .motivo_rodada="repeticao-invalido" | .ciclo={"id":1,"abertura":null,"fonte":"inicial"}' "$tmp/ge3c.json"
            rr store put --custodia "$c10" --entrada "$tmp/ge3c.json" --bruto "$tmp/g3x.json" >/dev/null 2>&1
            s10="$(snap "$c10")"; gs "$c10" "$s10" "$(gent "$tmp/ge3c.json" '.' 1)" "$(env_de "$s10" 3 1)" | grep -q entrada-incoerente && echo sim ;;
         *) jm "$tmp/ge2.json" ".ciclo=$ciclo2 | $filtro" "$tmp/ge2c.json"; rr store put --custodia "$c10" --entrada "$tmp/ge2c.json" --bruto "$tmp/g2a.json" >/dev/null 2>&1
            s10="$(snap "$c10")"; gs "$c10" "$s10" "$(gent "$tmp/ge2c.json" '.' 1)" "$(env_de "$s10" 2 1)" | grep -q entrada-incoerente && echo sim ;;
       esac)"
done
check CA10 "solicitação repetida (mesmo corpo) não abre ciclo novo: entrada-incoerente" "sim" \
  "$(c10="$(nova_custodia)"; rr store put --custodia "$c10" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
     jm "$tmp/ge2.json" ".ciclo=$ciclo2" "$tmp/ge2c.json"; rr store put --custodia "$c10" --entrada "$tmp/ge2c.json" --bruto "$tmp/g2a.json" >/dev/null 2>&1
     jm "$tmp/ge2c.json" '.rodada=3 | .tentativa=null | .motivo_rodada="repeticao-invalido" | .ciclo.id=3 | .ciclo.abertura.comentario_id=10' "$tmp/ge3c.json"
     rr store put --custodia "$c10" --entrada "$tmp/ge3c.json" --bruto "$tmp/g3x.json" >/dev/null 2>&1
     s10="$(snap "$c10")"; gs "$c10" "$s10" "$(gent "$tmp/ge3c.json" '.' 1)" "$(env_de "$s10" 3 1)" | grep -q entrada-incoerente && echo sim)"
echo "== SPEC-262: orçamento por ciclo (D14) e total da issue"
hx9="$(exportar "$c9" "$origem9")"; ultimo9="$(ls "$hx9"/r004-*.json)"
check CA10 "duas correções no ciclo 1 e achado grave aberto (ou sem resultado válido): limite-correcoes e escalonar" "true true 2 2" \
  "$(gate_json "$(ent9 4 "$MD" correcao)" "$hx9" "$ultimo9" | jq -r '"\(.bloqueios|index("limite-correcoes")!=null) \(.escalonar) \(.correcoes_total_issue) \(.correcoes_ciclo)"')"
jm "$(ent9 4 "$MD" correcao)" ".ciclo=$ciclo2" "$tmp/e9c2.json"
check CA10 "o ciclo 2 zera só correcoes_ciclo: o total da issue fica" "false false 2 0" \
  "$(gate_json "$tmp/e9c2.json" "$hx9" "$ultimo9" | jq -r '"\(.bloqueios|index("limite-correcoes")!=null) \(.escalonar) \(.correcoes_total_issue) \(.correcoes_ciclo)"')"
check CA10 "a saída traz ciclo.id e ciclo.fonte" "2 solicitacao-humana" "$(gate_json "$tmp/e9c2.json" "$hx9" "$ultimo9" | jq -r '"\(.ciclo.id) \(.ciclo.fonte)"')"

echo "== SPEC-262: entradas malformadas e falha fechada (P7)"
check P7 "gate sem argumentos é erro de uso" 2 "$(rc rr gate)"
check P7 "gate com --snapshot sem --custodia é erro de uso" 2 "$(rc rr gate --snapshot "$s262" --resultado "$env8" --entrada "$gg2")"
check P7 "gate com snapshot e histórico juntos é erro de uso" 2 "$(rc rr gate --snapshot "$s262" --custodia "$c262" --historico "$h8" --resultado "$env8" --entrada "$gg2")"
printf '{"kind": ' >"$tmp/env-ruim.json"
check P7 "envelope ilegível: saída diferente de 0, sem exceção" "4 nao" "$(rc rr gate --snapshot "$s262" --custodia "$c262" --resultado "$tmp/env-ruim.json" --entrada "$gg2") $(grep -q Traceback "$tmp/err" && echo sim || echo nao)"
check P7 "entrada fora do esquema: saída 1, sem exceção" "1 nao" "$(rc rr gate --snapshot "$s262" --custodia "$c262" --resultado "$env4" --entrada "$tmp/env-ruim.json") $(grep -q Traceback "$tmp/err" && echo sim || echo nao)"
check P7 "histórico antigo inexistente vira código, com saída 0" "0 sim" \
  "$(rc rr gate --historico "$tmp/sem-pasta" --repo "$p" --resultado "$env8" --entrada "$gg2") $(jq -r '.bloqueios|index("historico-inacessivel")!=null' "$tmp/out" | sed 's/true/sim/')"
check P7 "gate que avalia sai com 0 mesmo com bloqueios" "0 false" \
  "$(rc rr gate --snapshot "$tmp/s4-sem" --custodia "$c4" --repo "$p" --resultado "$env4" --entrada "$gg2") $(jq -r .pronto_revisao "$tmp/out")"
check P7 "gate de outra custódia: snapshot não vale" "historico-nao-verificado,resultado-invalido" "$(gs "$(nova_custodia)" "$s4b" "$gg2" "$env4")"

echo "== SPEC-262: catálogo fechado (CA8)"
check CA8 "gate --catalogo é igual ao golden versionado" "0 igual" \
  "$(rc rr gate --catalogo) $(cmp -s "$tmp/out" "$fx/gate-catalogo.json" && echo igual || echo diferente)"
check CA8 "o catálogo traz 1 versão, os códigos fixos e os parametrizados com as listas fechadas" "1 45 7 4" \
  "$(jq -r '"\(.versao) \([.grupos[].codigos[]]|length) \(.parametrizados["entrada-divergente"]|length) \(.parametrizados["entrada-incompleta"]|length)"' "$fx/gate-catalogo.json")"

echo "== SPEC-262: regressões G1 e G2 pelo núcleo (histórico tratado como verificado) e outros estados do store"
# G1 e G2 reproduzidos na spec: no 1bcd977 as duas dão pronto_revisao: true
cg1="$(cadeia)"; rr store put --custodia "$cg1" --entrada "$ge3" --bruto "$tmp/g3x.json" >/dev/null 2>&1; hg1="$(exportar "$cg1")"
check CA1 "G1 (regressão): R1 válida, R2 que aprova e R3 julgamento-invalido; o gate da R2 não autoriza" "false rodada-superada" \
  "$(gate_json "$gg2" "$hg1" "$(env_de "$hg1" 2 1)" | jq -r '"\(.pronto_revisao) \(.bloqueios|join(","))"')"
cg2="$(cadeia)"; rr store put --custodia "$cg2" --entrada "$ge2t" --bruto "$tmp/g2x.json" >/dev/null 2>&1; hg2="$(exportar "$cg2")"
check CA2 "G2 (regressão): R2 t1 que aprova e R2 t2 julgamento-invalido; o gate da R2 t1 não autoriza" "false tentativa-superada" \
  "$(gate_json "$gg2" "$hg2" "$(env_de "$hg2" 2 1)" | jq -r '"\(.pronto_revisao) \(.bloqueios|join(","))"')"
# remoto reescrito, inacessível e não autorizado
orw="$tmp/origem-rw.git"; git init -q --bare "$orw"; crw="$(nova_custodia)"
rr store put --custodia "$crw" --remoto "$orw" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
snap "$crw" "$orw" >/dev/null
check CA4 "snapshot do remoto íntegro antes da reescrita" "0 ok" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
oalt="$tmp/origem-alt.git"; git init -q --bare "$oalt"; calt="$(nova_custodia)"
jm "$tmp/g1.json" '.nao_encontrado=["outro histórico"]' "$tmp/g1alt.json"
rr store put --custodia "$calt" --remoto "$oalt" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1alt.json" >/dev/null 2>&1
git --git-dir "$orw" fetch -q --force "$oalt" refs/heads/fabrica-revisoes:refs/heads/fabrica-revisoes
srw="$(snap "$crw" "$orw")"
check CA4 "histórico remoto reescrito (nem ancestral nem descendente do tip visto): reescrito (saída 8)" "8 reescrito" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
check CA4 "o gate dá historico-reescrito" "sim" "$(gs "$crw" "$srw" "$(gent "$tmp/ge1.json" '.pr=901' 1)" "$(env_de "$s4" 1 1)" | grep -q historico-reescrito && echo sim)"
snap "$crw" "$tmp/nao-existe.git" >/dev/null
check CA4 "remoto inacessível: inacessivel (saída 7)" "7 inacessivel" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
snap "$crw" "https://github.com/exemplo/projeto" >/dev/null
check CA4 "remoto que não é local de teste continua não autorizado (saída 11)" "11" "$(cat "$tmp/snap.rc")"

echo "== SPEC-262: P3 (determinismo byte a byte) e P5 (independência do gravado) com o validador real"
rr gate --snapshot "$s262" --custodia "$c262" --repo "$p" --resultado "$(env_de "$s262" 2 1)" --entrada "$gg2" >"$tmp/p3a.json" 2>/dev/null
rr gate --snapshot "$s262" --custodia "$c262" --repo "$p" --resultado "$(env_de "$s262" 2 1)" --entrada "$gg2" >"$tmp/p3b.json" 2>/dev/null
check P3 "duas execuções do gate dão a mesma saída, byte a byte" "igual" "$(cmp -s "$tmp/p3a.json" "$tmp/p3b.json" && echo igual || echo diferente)"
check P1 "pronto_revisao é verdadeiro se e somente se não há bloqueio (CLI)" "true" "$(jq -r '.pronto_revisao == (.bloqueios|length==0)' "$tmp/p3a.json")"
p5() { # p5 <filtro jq do envelope gravado> -> bloqueios do gate com o envelope e o histórico alterados juntos
  local d; d="$(mktemp -d "$tmp/p5-XXXXXX")"; cp "$h8"/*.json "$d"/
  local e="$d/$(basename "$env8")"; jq "$1" "$env8" >"$e.t" && mv "$e.t" "$e"
  gate_json "$tmp/ge2.json" "$d" "$e" | jq -c '.bloqueios'; }
orig5="$(gate_json "$tmp/ge2.json" "$h8" "$env8" | jq -c .bloqueios)"
for alt in '.estado="julgamento-invalido"' \
           '.resultado.validade={"resultado":"invalido","execucao":null,"motivo":"x"}' \
           '.resultado.gate={"pronto_revisao":false,"avaliado_em_head":.head,"spec_aprovada_confere":false,"evidencias_ci":[],"bloqueios":["x"]}' \
           '.resultado.conta_como_correcao=true' \
           '.resultado.medicao={"chamadas_julgador":99,"duracao":{"inicio":null,"fim":null,"duracao_s":null,"coleta":null,"fonte":null},"tokens":{"valor":null,"fonte":null}}'; do
  check P5 "alterar o valor gravado ($alt) só muda a saída pelo resultado-invalido do recálculo" "true" \
    "$(jq -n --argjson o "$orig5" --argjson n "$(p5 "$alt")" '($o - $n == []) and (($n - $o) | all(. == "resultado-invalido"))')"
done

echo "== SPEC-262.2-A: reserva, máquina de estados D13 e reconciliação (CA14, CA15)"
nn() { printf '%032x' "$1"; }
rent() { # rent <rodada> <tentativa|null> <n do nonce> [filtro jq extra] -> arquivo da entrada da reserva
  local f; f="$(mktemp "$tmp/rent-XXXXXX")"; jm "$tmp/ge2.json" ".rodada=$1|.tentativa=$2|.nonce=\"$(nn "$3")\"|${4:-.}" "$f"; echo "$f"; }
sref() { echo "$1/fabrica/revisoes/issue-900/serie-feat_2f900-issue-state-json/reservas"; }
estado_res() { jq -r .estado "$(sref "$1")/$(nn "$2").json"; }
rs() { rr store reserve --custodia "$1" "${@:2}"; } # rs <custódia> args
rsm() { rs "$1" --issue 900 --serie "$serie" --nonce "$(nn "$2")" "${@:3}"; } # rsm <custódia> <n> args
putr() { rr store put --custodia "$1" --reserva "$(nn "$2")" --entrada "$3" "${@:4}"; }
gate_antes() { gsj "$1" "$2" "$gg2" "$(env_de "$2" 2 1)" | jq -c '[.pronto_revisao,.correcoes_total_issue,.correcoes_ciclo,.ciclo.id]'; }

cR="$(cadeia)"; sR="$(snap "$cR")"
base_gate="$(gate_antes "$cR" "$sR")"
check CA14 "controle: a R2 que aprova está pronta antes da reserva" "true" "$(jq -r '.[0]' <<<"$base_gate")"
e22="$(rent 2 null 1)"
check CA14 "store reserve: reservada, tentativa 2 alocada, ação lançar (saída 0)" "0 reservada 2 lancar" \
  "$(rc rs "$cR" --entrada "$e22") $(jq -r '"\(.estado) \(.tentativa) \(.acao)"' "$tmp/out")"
check CA14 "a reserva tem exatamente o formato fixado na 262.1, com o envelope nulo" \
  "envelope_sha256,estado,issue,kind,nonce,rodada,serie,tentativa,version null" \
  "$(jq -r 'keys_unsorted|sort|join(",")' "$(sref "$cR")/$(nn 1).json") $(jq -r '.envelope_sha256|tostring' "$(sref "$cR")/$(nn 1).json")"
sR2="$(snap "$cR")"
check CA14 "reserva aberta: o snapshot dá pendente (saída 12) e o gate da R2 anterior perde a autorização" "12 pendente false tentativa-pendente" \
  "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out") $(gsj "$cR" "$sR2" "$gg2" "$(env_de "$sR2" 2 1)" | jq -r '"\(.pronto_revisao) \(.bloqueios|map(select(.=="tentativa-pendente"))|join(","))"')"
check CA14 "segunda reserva para a mesma (rodada, tentativa) sai com 3" "3" "$(rc rs "$cR" --entrada "$(rent 2 2 2)")"
check CA14 "outra reserva com a reserva aberta sai com 12 (pendente), sem alocar nada" "12 1" \
  "$(rc rs "$cR" --entrada "$(rent 2 null 3)") $(ls "$(sref "$cR")" | wc -l | tr -d ' ')"
check CA14 "o mesmo nonce de novo, sem --retomar: 3" "3" "$(rc rs "$cR" --entrada "$e22")"
check CA14 "reserva fora de sequência (tentativa 5, a próxima é 2): 3" "3" "$(rc rs "$(cadeia)" --entrada "$(rent 2 5 4)")"
check CA14 "reserva com lacuna de rodada (rodada 4 sem a 3): 3" "3" "$(rc rs "$(cadeia)" --entrada "$(rent 4 null 5)")"
check CA14 "reserva de rodada abaixo da maior guardada: 3" "3" "$(rc rs "$(cadeia)" --entrada "$(rent 1 null 6)")"
check CA14 "store reserve sem --entrada nem --retomar/--marcar: erro de uso" "2" "$(rc rs "$cR")"
check CA14 "--retomar junto com --marcar: erro de uso" "2" "$(rc rsm "$cR" 1 --retomar --marcar lancada)"

# transições
check CA14 "reservada -> lancada, com lancada_em em UTC (contrato com o review-execution)" "0 lancada sim" \
  "$(rc rsm "$cR" 1 --marcar lancada) $(jq -r .estado "$tmp/out") $(jq -r '.lancada_em|test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")|if . then "sim" else "nao" end' "$(sref "$cR")/$(nn 1).json")"
le1="$(jq -r .lancada_em "$(sref "$cR")/$(nn 1).json")"
sleep 1.1
check CA14 "repetir lancada é idempotente e não muda o instante" "0 sim" \
  "$(rc rsm "$cR" 1 --marcar lancada) $([[ "$(jq -r .lancada_em "$(sref "$cR")/$(nn 1).json")" == "$le1" ]] && echo sim)"
check CA14 "o snapshot aceita o campo aditivo lancada_em (continua pendente, não corrompido)" "12 pendente" \
  "$(snap "$cR" >/dev/null; cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
check CA14 "concluida sem --bruto: erro de uso" "2" "$(rc rsm "$cR" 1 --marcar concluida)"
check CA14 "lancada -> concluida copia o bruto e grava a reserva" "0 concluida" \
  "$(rc rsm "$cR" 1 --marcar concluida --bruto "$tmp/malf.json") $(jq -r .estado "$tmp/out")"
check CA14 "put --reserva sem estar concluida: 3 (reservada não pula)" "3" \
  "$(c_=$(cadeia); rs "$c_" --entrada "$(rent 2 null 9)" >/dev/null; rc putr "$c_" 9 "$(rent 2 null 9)" --bruto "$tmp/malf.json")"
check CA14 "pular estado (reservada -> concluida): 3" "3" \
  "$(c_=$(cadeia); rs "$c_" --entrada "$(rent 2 null 7)" >/dev/null; rc rsm "$c_" 7 --marcar concluida --bruto "$tmp/malf.json")"
check CA14 "voltar de estado (concluida -> lancada): 3" "3" "$(rc rsm "$cR" 1 --marcar lancada)"
check CA14 "nonce inexistente: erro de uso" "2" "$(rc rsm "$cR" 99 --marcar lancada)"
check CA14 "put legado (sem --reserva) com reserva aberta na série: 12" "12" \
  "$(rc rr store put --custodia "$cR" --entrada "$tmp/ge2t.json" --bruto "$tmp/malf.json")"
check CA14 "put --reserva com a entrada de outra rodada: 3" "3" "$(rc putr "$cR" 1 "$(rent 3 null 1)")"
envR_antes="$(ls "$(sref "$cR")")"
check CA14 "put --reserva a partir do bruto custodiado (sem --bruto): persiste, fecha e aponta o envelope" "0 fechada 2 sim" \
  "$(rc putr "$cR" 1 "$e22") $(jq -r '"\(.reserva.estado) \(.tentativa)"' "$tmp/out") $([[ "$(jq -r .envelope_sha256 "$(sref "$cR")/$(nn 1).json")" == "$(sha256sum "$cR"/fabrica/revisoes/issue-900/serie-*/local/r002-t002-*.json | cut -d' ' -f1)" ]] && echo sim)"
sRf="$(snap "$cR")"
check CA14 "depois do fechamento o snapshot volta a ser ok, com marca d'água R2 t2" "0 ok 2 2" \
  "$(cat "$tmp/snap.rc") $(jq -r '"\(.estado) \(.marca_dagua.rodada) \(.marca_dagua.tentativa)"' "$tmp/snap.out")"
check CA14 "repetir o put --reserva numa reserva fechada é idempotente (sem novo envelope)" "0 1" \
  "$(rc putr "$cR" 1 "$e22") $(ls "$cR"/fabrica/revisoes/issue-900/serie-*/local/r002-t002-*.json | wc -l | tr -d ' ')"
check CA14 "put --reserva com outro bruto que o custodiado: 3" "3" "$(rc putr "$cR" 1 "$e22" --bruto "$tmp/g1.json")"
check CA14 "a próxima reserva da rodada aloca a tentativa 3" "0 3" "$(rc rs "$cR" --entrada "$(rent 2 null 10)") $(jq -r .tentativa "$tmp/out")"

echo "== SPEC-262.2-A: interrupção em cada estado de D13 e recuperação (CA14)"
# executa os passos até o fim; $1 custódia, $2 n do nonce, $3 entrada
p_reserve() { rs "$1" --entrada "$3"; }
p_lancada() { rsm "$1" "$2" --marcar lancada; }
p_concluida() { rsm "$1" "$2" --marcar concluida --bruto "$tmp/malf.json"; }
p_put() { putr "$1" "$2" "$3"; }
passos="p_reserve p_lancada p_concluida p_put"
for est in reservada lancada concluida persistindo persistida; do
  cI="$(cadeia)"; nI=20; eI="$(rent 2 null $nI)"
  case "$est" in reservada) alvo=p_reserve;; lancada) alvo=p_lancada;; concluida) alvo=p_concluida;; *) alvo=p_put;; esac
  for pf in $passos; do
    if [[ $pf == "$alvo" ]]; then
      rcI="$(REVIEW_RESULT_TESTE_INTERROMPER="reserva-apos-$est" rc $pf "$cI" $nI "$eI")"
      break
    fi
    $pf "$cI" $nI "$eI" >/dev/null 2>&1
  done
  sI="$(snap "$cI")"
  check CA14 "interrompida em $est: sai com 6 e a reserva fica em $est" "6 $est" "$rcI $(estado_res "$cI" $nI)"
  check CA14 "interrompida em $est: nunca restaura a autorização anterior (pendente, tentativa-pendente, pronto false)" "12 false sim" \
    "$(cat "$tmp/snap.rc") $(gsj "$cI" "$sI" "$gg2" "$(env_de "$sI" 2 1)" | jq -r '.pronto_revisao') $(gs "$cI" "$sI" "$gg2" "$(env_de "$sI" 2 1)" | grep -q tentativa-pendente && echo sim)"
  case "$est" in
    reservada)
      check CA14 "reservada: --retomar reabre a mesma reserva, sem nova tentativa (idempotente)" "0 reservada 2 lancar 1" \
        "$(rc rsm "$cI" $nI --retomar) $(jq -r '"\(.estado) \(.tentativa) \(.acao)"' "$tmp/out") $(ls "$(sref "$cI")" | wc -l | tr -d ' ')"
      check CA14 "reservada: --retomar duas vezes dá o mesmo resultado" "0 reservada 2" "$(rc rsm "$cI" $nI --retomar) $(jq -r '"\(.estado) \(.tentativa)"' "$tmp/out")" ;;
    lancada)
      check CA14 "lancada sem artefato informado: fica pendente (saída 12) e só sai pela reconciliação" "12 lancada reconciliar" \
        "$(rc rsm "$cI" $nI --retomar) $(jq -r '"\(.estado) \(.acao)"' "$tmp/out")"
      check CA14 "lancada com artefato ausente: pendente (12)" "12 lancada" "$(rc rsm "$cI" $nI --retomar --artefato ausente) $(estado_res "$cI" $nI)"
      check CA14 "lancada com artefato ambíguo: pendente (12)" "12 lancada" "$(rc rsm "$cI" $nI --retomar --artefato ambiguo) $(estado_res "$cI" $nI)"
      check CA14 "lancada com artefato achado e sem --bruto: erro de uso" "2" "$(rc rsm "$cI" $nI --retomar --artefato achado)"
      check CA14 "lancada com artefato achado: segue para concluida, sem nova tentativa" "0 concluida 2 put" \
        "$(rc rsm "$cI" $nI --retomar --artefato achado --bruto "$tmp/malf.json") $(jq -r '"\(.estado) \(.tentativa) \(.acao)"' "$tmp/out")" ;;
    concluida)
      check CA14 "concluida: --retomar manda refazer o put pelo bruto custodiado" "0 concluida put" \
        "$(rc rsm "$cI" $nI --retomar) $(jq -r '"\(.estado) \(.acao)"' "$tmp/out")" ;;
    persistindo|persistida)
      check CA14 "$est: --retomar manda repetir o put (idempotente)" "0 $est put" \
        "$(rc rsm "$cI" $nI --retomar) $(jq -r '"\(.estado) \(.acao)"' "$tmp/out")" ;;
  esac
  # completa a recuperação
  [[ $est == reservada ]] && rsm "$cI" $nI --marcar lancada >/dev/null 2>&1
  [[ $est == reservada || $est == lancada ]] && rsm "$cI" $nI --marcar concluida --bruto "$tmp/malf.json" >/dev/null 2>&1
  [[ $est == lancada ]] && { :; }
  check CA14 "$est: o put --reserva termina, fecha e deixa uma só tentativa 2 (sem chamar o julgador)" "0 fechada 1" \
    "$(rc putr "$cI" $nI "$eI") $(jq -r .reserva.estado "$tmp/out") $(ls "$cI"/fabrica/revisoes/issue-900/serie-*/local/r002-t002-*.json | wc -l | tr -d ' ')"
  snap "$cI" >/dev/null
  check CA14 "$est: depois da recuperação, o snapshot é ok" "0 ok" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
done
# pontos intermediários do put e da cópia do bruto
cI="$(cadeia)"; eI="$(rent 2 null 30)"; rs "$cI" --entrada "$eI" >/dev/null; rsm "$cI" 30 --marcar lancada >/dev/null
REVIEW_RESULT_TESTE_INTERROMPER=reserva-apos-bruto rc rsm "$cI" 30 --marcar concluida --bruto "$tmp/malf.json" >/dev/null
check CA14 "interrupção depois de copiar o bruto e antes de concluida: continua lancada (pendente)" "lancada" "$(estado_res "$cI" 30)"
check CA14 "repetir concluida depois dessa interrupção é idempotente" "0 concluida" "$(rc rsm "$cI" 30 --marcar concluida --bruto "$tmp/malf.json") $(estado_res "$cI" 30)"
rcE="$(REVIEW_RESULT_TESTE_INTERROMPER=reserva-apos-envelope rc putr "$cI" 30 "$eI")"
sE="$(snap "$cI")"
check CA14 "interrupção com o envelope gravado e a âncora ainda não atualizada: persistindo, pendente" "6 persistindo 12" \
  "$rcE $(estado_res "$cI" 30) $(cat "$tmp/snap.rc")"
check CA14 "repetir o put conclui: fechada, âncora com os 3 envelopes" "0 fechada 3" \
  "$(rc putr "$cI" 30 "$eI") $(estado_res "$cI" 30) $(jq -r .envelopes "$cI"/fabrica/revisoes/ancora-900-*.json)"

echo "== SPEC-262.2-A: reconciliação de autoridade limitada (CA15)"
for modo in tentativa rodada; do
  cK="$(cadeia)"; sK="$(snap "$cK")"; antes="$(gate_antes "$cK" "$sK")"
  if [[ $modo == tentativa ]]; then rs "$cK" --entrada "$(rent 2 null 40)" >/dev/null; else rs "$cK" --entrada "$(rent 3 null 40)" >/dev/null; fi
  rsm "$cK" 40 --marcar lancada >/dev/null
  anc_antes="$(sha256sum "$cK"/fabrica/revisoes/ancora-900-*.json | cut -d' ' -f1)"
  arqs_antes="$(find "$cK/fabrica/revisoes" -name 'r0*.json' | sort | xargs sha256sum | cut -d' ' -f1 | paste -sd, -)"
  check CA15 "reconcile ($modo): fecha a reserva como abandonada (saída 0)" "0 abandonada" \
    "$(rc rr store reconcile --custodia "$cK" --issue 900 --serie "$serie" --nonce "$(nn 40)" --motivo "julgador caiu sem artefato") $(jq -r .estado "$tmp/out")"
  sK2="$(snap "$cK")"
  esperado="tentativa-superada"; [[ $modo == rodada ]] && esperado="rodada-superada"
  check CA15 "reconcile ($modo): o snapshot deixa de ser pendente e o gate da R2 anterior dá $esperado" "0 false $esperado" \
    "$(cat "$tmp/snap.rc") $(gsj "$cK" "$sK2" "$gg2" "$(env_de "$sK2" 2 1)" | jq -r '"\(.pronto_revisao) \(.bloqueios|map(select(test("superada")))|join(","))"')"
  check CA15 "reconcile ($modo): o gate da R1 também fica superado (nenhuma tentativa anterior autoriza)" "rodada-superada" \
    "$(gs "$cK" "$sK2" "$(gent "$tmp/ge1.json" '.' 1)" "$(env_de "$sK2" 1 1)" | tr ',' '\n' | grep -x rodada-superada)"
  check CA15 "reconcile ($modo): não muda correcoes_total_issue, correcoes_ciclo nem o ciclo" "$(jq -c '.[1:]' <<<"$antes")" \
    "$(gsj "$cK" "$sK2" "$gg2" "$(env_de "$sK2" 2 1)" | jq -c '[.correcoes_total_issue,.correcoes_ciclo,.ciclo.id]')"
  check CA15 "reconcile ($modo): nenhum envelope nem a âncora mudam (não cria resultado)" "igual igual" \
    "$([[ "$(sha256sum "$cK"/fabrica/revisoes/ancora-900-*.json | cut -d' ' -f1)" == "$anc_antes" ]] && echo igual || echo dif) $([[ "$(find "$cK/fabrica/revisoes" -name 'r0*.json' | sort | xargs sha256sum | cut -d' ' -f1 | paste -sd, -)" == "$arqs_antes" ]] && echo igual || echo dif)"
  check CA15 "reconcile ($modo): o manifesto traz a reconciliada com o nonce e o motivo (projeção 'reconciliada')" "$(nn 40) julgador caiu sem artefato" \
    "$(jq -r '.reconciliadas[0]|"\(.nonce) \(.motivo)"' "$sK2/manifesto.json")"
  check CA15 "reconcile ($modo): repetir é idempotente" "0 abandonada" \
    "$(rc rr store reconcile --custodia "$cK" --issue 900 --serie "$serie" --nonce "$(nn 40)" --motivo "julgador caiu sem artefato") $(jq -r .estado "$tmp/out")"
  check CA15 "reconcile ($modo): retomar uma reserva abandonada é recusado (3)" "3" "$(rc rsm "$cK" 40 --retomar)"
done
cK="$(cadeia)"
check CA15 "reconcile sem --motivo: erro de uso" "2" "$(rc rr store reconcile --custodia "$cK" --issue 900 --serie "$serie" --nonce "$(nn 41)")"
check CA15 "reconcile de nonce inexistente: erro de uso" "2" "$(rc rr store reconcile --custodia "$cK" --issue 900 --serie "$serie" --nonce "$(nn 41)" --motivo x)"
check CA15 "reconcile de reserva fechada: 3 (só fecha como abandonada o que está aberto)" "3" \
  "$(cK2="$(cadeia)"; rs "$cK2" --entrada "$(rent 2 null 42)" >/dev/null; rsm "$cK2" 42 --marcar lancada >/dev/null; rsm "$cK2" 42 --marcar concluida --bruto "$tmp/malf.json" >/dev/null; putr "$cK2" 42 "$(rent 2 null 42)" >/dev/null; rc rr store reconcile --custodia "$cK2" --issue 900 --serie "$serie" --nonce "$(nn 42)" --motivo x)"
check CA15 "reconcile com padrão de segredo no motivo: 5, nada gravado" "5 nao" \
  "$(rs "$cK" --entrada "$(rent 2 null 43)" >/dev/null; rc rr store reconcile --custodia "$cK" --issue 900 --serie "$serie" --nonce "$(nn 43)" --motivo "ghp_abcdefghijklmnop") $([[ -e "$(sref "$cK")/$(nn 43).motivo" ]] && echo sim || echo nao)"
check CA15 "depois de reconciliar a tentativa 2, a próxima reserva da rodada aloca a 3 (a 2 fica queimada)" "0 3" \
  "$(rsm "$cK" 43 --marcar lancada >/dev/null; rr store reconcile --custodia "$cK" --issue 900 --serie "$serie" --nonce "$(nn 43)" --motivo "falha" >/dev/null 2>&1; rc rs "$cK" --entrada "$(rent 2 null 44)") $(jq -r .tentativa "$tmp/out")"

echo "== SPEC-262.2-A: segredo no bruto da reserva (D17)"
cS="$(cadeia)"; eS="$(rent 2 null 50)"
rs "$cS" --entrada "$eS" >/dev/null; rsm "$cS" 50 --marcar lancada >/dev/null
rsm "$cS" 50 --marcar concluida --bruto "$tmp/seg.json" >/dev/null 2>&1
check D17 "bruto com segredo: o bruto não é custodiado, só o SHA-256 marcado" "sim 0" \
  "$([[ "$(cat "$(sref "$cS")/$(nn 50).bruto")" == *" segredo" ]] && echo sim) $(find "$cS/fabrica/revisoes-brutos" -name '*.bruto' 2>/dev/null | xargs -r grep -l ghp_ 2>/dev/null | wc -l | tr -d ' ')"
check D17 "put --reserva sem o bruto que tem segredo: erro de uso" "2" "$(rc putr "$cS" 50 "$eS")"
check D17 "put --reserva com o bruto que tem segredo: 5, registro mínimo guardado e reserva fechada" "5 true fechada" \
  "$(rc putr "$cS" 50 "$eS" --bruto "$tmp/seg.json") $(jq -r .registrado "$tmp/out") $(estado_res "$cS" 50)"

echo "== SPEC-262.2-A: trava local por série (D26)"
mantem() { # mantem <custódia> <segundos> <sinal>: processo que segura a trava
  python3 - "$script" "$1" "$serie" "$3" "$2" <<'PY' &
import importlib.util, sys, time
spec = importlib.util.spec_from_file_location("m", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
with m.trava_serie(sys.argv[2], 900, sys.argv[3]):
    open(sys.argv[4], "w").close()
    time.sleep(float(sys.argv[5]))
PY
  holder=$!
  for _ in $(seq 1 200); do [[ -e "$3" ]] && break; sleep 0.05; done
}
cT="$(cadeia)"; sig="$tmp/sinal-trava-1"; mantem "$cT" 60 "$sig"
check D26 "trava ocupada: store reserve esgota o tempo e sai com 6, sem alterar nada" "6 sim 0" \
  "$(REVIEW_RESULT_TRAVA_TEMPO=0.3 rc rs "$cT" --entrada "$(rent 2 null 60)") $(grep -q 'trava da série ocupada' "$tmp/err" && echo sim) $(ls "$(sref "$cT")" 2>/dev/null | wc -l | tr -d ' ')"
check D26 "trava ocupada: store put também sai com 6" "6" "$(REVIEW_RESULT_TRAVA_TEMPO=0.3 rc rr store put --custodia "$cT" --entrada "$tmp/ge2t.json" --bruto "$tmp/malf.json")"
check D26 "trava ocupada: store snapshot sai com 6" "6" "$(REVIEW_RESULT_TRAVA_TEMPO=0.3 rc rr store snapshot --custodia "$cT" --issue 900 --serie "$serie" --saida "$tmp/snap-trava")"
check D26 "trava de outra série não bloqueia (a trava é por série)" "0" \
  "$(REVIEW_RESULT_TRAVA_TEMPO=0.3 rc rr store snapshot --custodia "$cT" --issue 901 --serie "feat/outra" --saida "$tmp/snap-outra")"
check D26 "tempo de trava inválido: erro de uso" "2" "$(REVIEW_RESULT_TRAVA_TEMPO=abc rc rs "$cT" --entrada "$(rent 2 null 60)")"
kill -9 "$holder" 2>/dev/null; wait "$holder" 2>/dev/null
check D26 "depois de kill -9 do processo que a segurava, a trava está livre (o SO a libera)" "0" \
  "$(REVIEW_RESULT_TRAVA_TEMPO=2 rc rs "$cT" --entrada "$(rent 2 null 60)")"
sig="$tmp/sinal-trava-2"; mantem "$cT" 1 "$sig"
check D26 "quem espera a trava a obtém quando ela é liberada dentro do tempo" "0" \
  "$(REVIEW_RESULT_TRAVA_TEMPO=10 rc rsm "$cT" 60 --retomar)" || true
wait "$holder" 2>/dev/null
check D26 "erro dentro da trava (nonce inexistente) não a deixa presa" "2 0" \
  "$(REVIEW_RESULT_TRAVA_TEMPO=1 rc rsm "$cT" 98 --marcar lancada) $(REVIEW_RESULT_TRAVA_TEMPO=1 rc rsm "$cT" 60 --retomar)"
check D26 "a trava não deixa dono nem prazo: o arquivo fica vazio" "0" "$(find "$cT/fabrica/revisoes" -name 'trava-*.lock' -size +0 | wc -l | tr -d ' ')"

echo "== SPEC-262.2-A: concorrência real entre processos (D26)"
corrida() { # corrida <prefixo> <n> <função que roda o i-ésimo>: barreira por arquivo, saídas em $tmp/<prefixo>-i.{rc,out}
  local pre=$1 n=$2 fn=$3 go="$tmp/go-$1-$RANDOM" i pids=()
  for i in $(seq 1 "$n"); do
    ( while [[ ! -e $go ]]; do sleep 0.01; done; $fn "$i" >"$tmp/$pre-$i.out" 2>"$tmp/$pre-$i.err"; echo $? >"$tmp/$pre-$i.rc" ) &
    pids+=($!)
  done
  sleep 0.4; touch "$go"; wait "${pids[@]}"
}
rcs() { local pre=$1 n=$2 i; for i in $(seq 1 "$n"); do cat "$tmp/$pre-$i.rc"; done | sort | uniq -c | awk '{printf "%s×%s ", $1, $2}' | sed 's/ $//'; }
jm "$tmp/ge1.json" '.tentativa=null' "$tmp/ent-conc-r1.json"
for rodada in 1 2 3; do
  cC="$(nova_custodia)"
  put_conc() { jm "$tmp/g1.json" ".nao_encontrado=[\"variante $1\"]" "$tmp/conc-b-$1.json"
    rr store put --custodia "$cC" --entrada "$tmp/ent-conc-r1.json" --bruto "$tmp/conc-b-$1.json"; }
  corrida "put$rodada" 8 put_conc
  check D26 "execução $rodada: 8 puts concorrentes na mesma série, todos com saída 0" "8×0" "$(rcs "put$rodada" 8)"
  check D26 "execução $rodada: nenhuma observação se perde nem se repete (tentativas 1 a 8, uma vez cada)" "1,2,3,4,5,6,7,8" \
    "$(for i in $(seq 1 8); do jq -r .tentativa "$tmp/put$rodada-$i.out"; done | sort -n | paste -sd, -)"
  check D26 "execução $rodada: a âncora final tem a união (8 envelopes, a marca d'água R1 t8, SHA do conjunto íntegro)" "8 1,8 igual" \
    "$(jq -r .envelopes "$cC"/fabrica/revisoes/ancora-900-*.json) $(jq -r '"\(.maior.rodada),\(.maior.tentativa)"' "$cC"/fabrica/revisoes/ancora-900-*.json) $(python3 - "$script" "$cC" "$serie" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("m", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
a, _ = m.ler_ancora(sys.argv[2], 900, sys.argv[3])
envs = m.ler_locais(sys.argv[2], 900, sys.argv[3])
print("igual" if sorted((e["rodada"], e["tentativa"], m.sha256_hex(m.canonico(e))) for e in envs) == sorted(tuple(t) for t in a["tentativas"]) else "diferente")
PY
)"
  # atualização antiga injetada: não regride a âncora
  check D26 "execução $rodada: uma atualização antiga injetada (só a t1) não regride a âncora" "8 1,8" \
    "$(python3 - "$script" "$cC" "$serie" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("m", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
envs = m.ler_locais(sys.argv[2], 900, sys.argv[3])
m.atualizar_ancora(sys.argv[2], 900, sys.argv[3], "local", [e for e in envs if e["tentativa"] == 1])
a, _ = m.ler_ancora(sys.argv[2], 900, sys.argv[3])
print(a["envelopes"], f'{a["maior"]["rodada"]},{a["maior"]["tentativa"]}')
PY
)"
done
# reservas concorrentes
res_conc() { rs "$cRC" --entrada "$(rent 2 null $((100 + $1)))"; }
cRC="$(cadeia)"; corrida res 8 res_conc
check D26 "8 reservas concorrentes (tentativa alocada): exatamente uma vence (0) e as outras ficam pendentes (12)" "1×0 7×12" "$(rcs res 8)"
check D26 "8 reservas concorrentes: uma só reserva gravada e nenhuma tentativa alocada duas vezes" "1 2" \
  "$(ls "$(sref "$cRC")"/*.json | wc -l | tr -d ' ') $(jq -rs 'map(.tentativa)|unique|join(",")' "$(sref "$cRC")"/*.json)"
res_mesma() { rs "$cRM" --entrada "$(rent 2 2 $((200 + $1)))"; }
cRM="$(cadeia)"; corrida resm 8 res_mesma
check D26 "8 reservas concorrentes para a mesma (rodada, tentativa): uma vence e as outras saem com 3" "1×0 7×3" "$(rcs resm 8)"
# fechamento concorrente da mesma tentativa
cF="$(cadeia)"; eF="$(rent 2 null 300)"; rs "$cF" --entrada "$eF" >/dev/null; rsm "$cF" 300 --marcar lancada >/dev/null; rsm "$cF" 300 --marcar concluida --bruto "$tmp/malf.json" >/dev/null
fecha_conc() { putr "$cF" 300 "$eF"; }
corrida fecha 8 fecha_conc
check D26 "8 put --reserva concorrentes da mesma reserva: todos terminam (0), um só envelope t2 e a reserva fechada uma vez" "8×0 1 fechada" \
  "$(rcs fecha 8) $(ls "$cF"/fabrica/revisoes/issue-900/serie-*/local/r002-t002-*.json | wc -l | tr -d ' ') $(estado_res "$cF" 300)"
check D26 "depois da corrida de fechamento, o snapshot é ok com 3 envelopes" "0 ok 3" "$(snap "$cF" >/dev/null; cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out") $(jq -r .envelopes "$tmp/snap.out")"
# tip monotônico da âncora
ot="$tmp/origem-trava.git"; git init -q --bare "$ot"; cTm="$(nova_custodia)"
rr store put --custodia "$cTm" --remoto "$ot" --politica "$pol" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
tipA="$(git --git-dir "$ot" rev-parse fabrica-revisoes)"
rr store put --custodia "$cTm" --remoto "$ot" --politica "$pol" --entrada "$tmp/ge2.json" --bruto "$tmp/malf.json" >/dev/null 2>&1
tipB="$(git --git-dir "$ot" rev-parse fabrica-revisoes)"
check D26 "o tip da âncora avança com o put remoto" "$tipB" "$(jq -r .tip "$cTm"/fabrica/revisoes/ancora-900-*-origem-*.json)"
python3 - "$script" "$cTm" "$serie" "$tipA" "$ot" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("m", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
destino = m.destino_local(m.validar_remoto(sys.argv[5]))
m.atualizar_ancora(sys.argv[2], 900, sys.argv[3], destino, [], sys.argv[4])   # atualização antiga: tip anterior
PY
check D26 "uma atualização antiga com o tip anterior não faz o tip da âncora recuar" "$tipB" "$(jq -r .tip "$cTm"/fabrica/revisoes/ancora-900-*-origem-*.json)"

echo "== SPEC-262.2-A: ponteiros monotônicos (D21) e CA4 pela linha de comando"
cP="$(cadeia)"
sha_e1="$(sha256sum "$(env_de "$(snap "$cP")" 1 1)" | cut -d' ' -f1)"; sha_e2="$(sha256sum "$(env_de "$(snap "$cP")" 2 1)" | cut -d' ' -f1)"
PTR="[{\"caminho\":\"local/r001-t001-$H1.json\",\"sha256\":\"$sha_e1\"},{\"caminho\":\"local/r002-t001-$H2.json\",\"sha256\":\"$sha_e2\"}]"
jm "$tmp/ge2t.json" ".ponteiros_publicados=$PTR" "$tmp/ent-ptr.json"
rr store put --custodia "$cP" --entrada "$tmp/ent-ptr.json" --bruto "$tmp/malf.json" >/dev/null 2>&1
check D21 "o put grava na âncora os ponteiros vistos na entrada" "2" "$(jq -r '.ponteiros|length' "$cP"/fabrica/revisoes/ancora-900-*.json)"
sP="$(snap "$cP")"; envP="$(env_de "$sP" 2 2)"
gp_() { gs "$cP" "$sP" "$(gent "$tmp/ge2t.json" ".ponteiros_publicados=$1" 2)" "$envP"; }
tem_() { grep -q "$1" <<<"$2" && echo sim || echo nao; }
check D21 "snapshot com a âncora de ponteiros íntegra: ok" "0 ok" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
check D21 "observação igual à ancorada: sem corrompido nem não-verificado" "nao nao" "$(o="$(gp_ "$PTR")"; echo "$(tem_ historico-corrompido "$o") $(tem_ historico-nao-verificado "$o")")"
check D21 "ponteiro desaparecido (estava na âncora): historico-corrompido" "sim" "$(tem_ historico-corrompido "$(gp_ "$(jq -c '.[1:]' <<<"$PTR")")")"
check D21 "todos os ponteiros desapareceram ([]): historico-corrompido" "sim" "$(tem_ historico-corrompido "$(gp_ '[]')")"
check D21 "ponteiro conflitante (mesmo caminho, outro SHA-256): historico-corrompido" "sim" \
  "$(tem_ historico-corrompido "$(gp_ "$(jq -c '.[1].sha256="'"$(printf 'd%.0s' {1..64})"'"' <<<"$PTR")")")"
check D21 "observação com o mesmo caminho duas vezes e SHA-256 diferentes: historico-corrompido" "sim" \
  "$(tem_ historico-corrompido "$(gp_ "$(jq -c '. + [{"caminho":.[0].caminho,"sha256":"'"$(printf 'c%.0s' {1..64})"'"}]' <<<"$PTR")")")"
check D21 "ponteiro novo sem envelope no snapshot (histórico omitido): historico-corrompido" "sim" \
  "$(tem_ historico-corrompido "$(gp_ "$(jq -c '. + [{"caminho":"local/r007-t001-'"$H2"'.json","sha256":"'"$(printf 'b%.0s' {1..64})"'"}]' <<<"$PTR")")")"
check D21 "ponteiro novo para um envelope que existe: aceito" "nao" \
  "$(tem_ historico-corrompido "$(gp_ "$(jq -c '. + [{"caminho":"local/r002-t002-'"$H2"'.json","sha256":"'"$(sha256sum "$envP" | cut -d' ' -f1)"'"}]' <<<"$PTR")")")"
check D21 "leitura nula: historico-nao-verificado" "sim" "$(tem_ historico-nao-verificado "$(gp_ null)")"
check D21 "leitura parcial (item com caminho ilegível): historico-nao-verificado" "sim" \
  "$(tem_ historico-nao-verificado "$(gp_ '[{"caminho":"lixo","sha256":"'"$(printf 'a%.0s' {1..64})"'"}]')")"
# regressão da referência: snapshot antigo (menos tentativas) e rollback do tip
cP2="$(cadeia)"; sOld="$(snap "$cP2")"
rr store put --custodia "$cP2" --entrada "$tmp/ent-ptr.json" --bruto "$tmp/malf.json" >/dev/null 2>&1
check D21 "regressão da referência (snapshot com menos tentativas que a âncora): historico-desatualizado" "sim" \
  "$(tem_ historico-desatualizado "$(gs "$cP2" "$sOld" "$gg2" "$(env_de "$sOld" 2 1)")")"
# âncora com ponteiro sem envelope e com ponteiro conflitante (snapshot)
reescreve_ancora() { # reescreve_ancora <custódia> <filtro python sobre a âncora (dict a)>
  python3 - "$script" "$1" "$serie" "$2" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("m", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
raiz = sys.argv[2]; a, _ = m.ler_ancora(raiz, 900, sys.argv[3]); exec(sys.argv[4])
a["tentativas"] = sorted(a["tentativas"]); a["envelopes"] = len(a["tentativas"])
a["sha256_conjunto"] = m._sha_conjunto([tuple(t) for t in a["tentativas"]])
import os
fd = m._abrir_dir_seguro(raiz, ["fabrica", "revisoes"]); m._gravar_atomico(fd, m._nome_ancora(900, sys.argv[3], "local"), m.canonico(a))
PY
}
cPc="$(cadeia)"; rr store put --custodia "$cPc" --entrada "$tmp/ent-ptr.json" --bruto "$tmp/malf.json" >/dev/null 2>&1
reescreve_ancora "$cPc" 'a["ponteiros"][1][1] = "e"*64'
snap "$cPc" >/dev/null
check D21 "snapshot com ponteiro ancorado de SHA-256 diferente do envelope: corrompido (saída 4)" "4 corrompido sim" \
  "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out") $(tem_ ponteiro-ancorado-conflitante "$(jq -r '.motivos|join(",")' "$tmp/snap.out")")"
cPs="$(cadeia)"; rr store put --custodia "$cPs" --entrada "$tmp/ent-ptr.json" --bruto "$tmp/malf.json" >/dev/null 2>&1
reescreve_ancora "$cPs" 'a["ponteiros"].append(["local/r002-t003-'"$H2"'.json", "f"*64])'
snap "$cPs" >/dev/null
check D21 "snapshot com ponteiro ancorado sem envelope: corrompido (saída 4)" "4 corrompido sim" \
  "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out") $(tem_ ponteiro-ancorado-sem-envelope "$(jq -r '.motivos|join(",")' "$tmp/snap.out")")"
check D21 "um snapshot sem ponteiros ancorados (âncora antiga, sem o campo) continua válido" "0 ok" \
  "$(c_="$(cadeia)"; reescreve_ancora "$c_" 'a.pop("ponteiros", None)'; snap "$c_" >/dev/null; cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"

# CA4 pela linha de comando: historico-lacuna e resultado-nao-registrado
cL="$(cadeia)"; jm "$tmp/ge2.json" '.rodada=3|.tentativa=null|.motivo_rodada="correcao"' "$tmp/ge3l.json"
rr store put --custodia "$cL" --entrada "$tmp/ge3l.json" --bruto "$tmp/g3x.json" >/dev/null 2>&1
rm "$(find "$cL" -path '*local/r002-t001-*' -type f)"
reescreve_ancora "$cL" 'a["tentativas"] = [t for t in a["tentativas"] if t[0] != 2]'
sL="$(snap "$cL")"
check CA4 "CLI: série com a rodada 2 ausente (custódia e âncora coerentes): store snapshot sai com 3, estado lacuna" "3 lacuna" "$(cat "$tmp/snap.rc") $(jq -r .estado "$tmp/snap.out")"
check CA4 "CLI: gate --snapshot --custodia dá historico-lacuna" "sim" "$(tem_ historico-lacuna "$(gs "$cL" "$sL" "$(gent "$tmp/ge3l.json" '.' 1)" "$(env_de "$sL" 3 1)")")"
cN="$(cadeia)"; sN="$(snap "$cN")"; jq '.tentativa=2' "$(env_de "$sN" 2 1)" >"$tmp/env-fora.json"
check CA4 "CLI: envelope fora do snapshot: gate --snapshot --custodia dá resultado-nao-registrado" "sim" \
  "$(tem_ resultado-nao-registrado "$(gs "$cN" "$sN" "$(gent "$tmp/ge2.json" '.' 2)" "$tmp/env-fora.json")")"
check CA4 "CLI: o envelope que está no snapshot não dá resultado-nao-registrado" "nao" \
  "$(tem_ resultado-nao-registrado "$(gs "$cN" "$sN" "$gg2" "$(env_de "$sN" 2 1)")")"

echo "== SPEC-262: propriedades do gate em processo (P1 a P8, CA3 e CA9)"
prop_out="$(python3 "$raiz/scripts/test-review-gate-properties.py" 2>&1)"; prop_rc=$?
printf '%s\n' "$prop_out" | grep -E '^(FALHOU|semente=|[0-9]+/[0-9]+ verifica|[0-9]+ falhas)' | head -20
check CA9 "enumeração exaustiva, 10.000 séries aleatórias com semente fixa, pares da matriz, P1 a P8 (determinístico)" 0 "$prop_rc"

echo
echo "$((total - failures))/$total verificações passaram"
[[ $failures -eq 0 ]]
