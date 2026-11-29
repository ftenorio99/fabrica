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
jm "$tmp/g2.json" 'del(.achados[3]) | .veredito="aprovar"' "$tmp/g2a.json"
c8="$(nova_custodia)"
rr store put --custodia "$c8" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
check CA8 "resultado que aprova é guardado como válido" "valido" \
  "$(rr store put --custodia "$c8" --entrada "$tmp/ge2.json" --bruto "$tmp/g2a.json" 2>/dev/null | jq -r .estado)"
h8="$(exportar "$c8")"
env8="$(ls "$h8"/r002-t001-*.json)"
gate() { rr gate --repo "$p" --historico "$2" --resultado "$3" --entrada "$1" 2>"$tmp/err" | jq -r '.bloqueios|join(",")'; }
check CA8 "tudo certo: pronto_revisao" "true" \
  "$(rr gate --repo "$p" --historico "$h8" --resultado "$env8" --entrada "$tmp/ge2.json" | jq -r .pronto_revisao)"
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
check CA8 "CAs esperados mudaram" "cas-incompletos" "$(gm '.cas_esperados+=["CA4"]')"
check CA8 "CI obrigatório ausente" "ci-ausente" "$(gm '.ci.runs=[]')"
check CA8 "CI de outro head (C11)" "ci-outro-head" "$(gm ".ci.runs[0].head_sha=\"$H1\"")"
check CA8 "CI pendente" "ci-pendente" "$(gm '.ci.runs[0].status="in_progress" | .ci.runs[0].conclusao=null')"
check CA8 "CI vermelho" "ci-vermelho" "$(gm '.ci.runs[0].conclusao="failure"')"
check CA8 "erro de consulta do CI não vale como ausência" "ci-indeterminado" "$(gm '.ci.situacao="indeterminado" | .ci.runs=[]')"
check CA8 "sem CI comprovado, com verificação do head" "" "$(gm '.ci.situacao="sem-ci" | .ci.runs=[]')"
check CA8 "informação do CI ausente bloqueia como indeterminada" "ci-indeterminado" "$(gm '.ci=null')"
check CA8 "execução do review_input atual não confirmada" "execucao-nao-confirmada" "$(gm '.execucao.status="failed"')"
check CA8 "execução ausente no review_input atual" "execucao-nao-confirmada" "$(gm '.execucao=null')"
check CA8 "base com sobreposição" "base-sobreposicao" "$(gm '.base.drift="sobreposicao 1 scripts/issue-state.py"')"
check CA8 "base em conflito (C12)" "base-conflito" "$(gm '.base.drift="conflito 1 scripts/issue-state.py"')"
check CA8 "drift ilegível bloqueia" "entrada-incompleta:base.drift" "$(gm '.base.drift="talvez"')"
check CA8 "pedido pendente no PR" "pedido-pendente" "$(gm '.pedidos_pendentes=1')"
check CA8 "pedidos desconhecidos bloqueiam" "entrada-incompleta:pedidos_pendentes" "$(gm '.pedidos_pendentes=null')"
check CA8 "escalonado" "escalonado" "$(gm '.labels=["escalonado"]')"
check CA8 "ação externa" "acao-externa" "$(gm '.labels=["acao-externa"]')"
jm "$env8" '.resultado.gate={"pronto_revisao":true,"avaliado_em_head":.head,"spec_aprovada_confere":true,"evidencias_ci":[],"bloqueios":[]}' "$tmp/falso.json"
check CA8 "gate autodeclarado pelo julgador não vale" "resultado-invalido" "$(gate "$tmp/ge2.json" "$h8" "$tmp/falso.json")"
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
check CA8 "execução não confirmada" "execucao-nao-confirmada,pr,resultado-invalido,veredito" \
  "$(gate "$tmp/ge1.json" "$h8b" "$(ls "$h8b"/r001-*.json)" | tr ',' '\n' | grep -v '^ci-' | paste -sd, -)"
check CA8 "rodada 1 do exemplo: ci-ausente, pr e veredito (ajuste 3 e 9)" "ci-ausente,pr,veredito" \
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
  "$(rr gate --repo "$p" --historico "$hx" --resultado "$ultimo9" --entrada "$tmp/gx.json" | jq -r '"\(.bloqueios|index("limite-correcoes")!=null) \(.escalonar)"')"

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
  "$(rc rr store put --custodia "$cg" --entrada "$tmp/ge1.json" --bruto "$tmp/seg.json") $(find "$cg" -type f -path '*revisoes-brutos*' | wc -l | tr -d ' ') $(find "$cg" -type f -path '*revisoes/*' | wc -l | tr -d ' ') $(grep -rqF "$token_falso" "$cg" "$tmp/out" "$tmp/err" && echo sim || echo nao)"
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
check CA13 "contagens derivadas" "1 5 0" "$(jq -r '"\(.evidencias_reaproveitadas) \(.invalidadas_por_regra.I5) \(.nao_reutilizadas)"' "$tmp/st.json")"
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
  "$(grep -rl 'review-result' "$raiz/skills" "$raiz/agents" "$raiz/agy-agents" "$raiz/hooks" "$raiz/githooks" "$raiz/templates" "$raiz/opencode" "$raiz/.github" 2>/dev/null)"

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
  "$(rr gate --repo "$p" --historico "$hv3" --resultado "$(ls "$hv3"/r002-*.json)" --entrada "$(ev3 2 "$X" correcao exec-r2a)" | jq -r '.bloqueios|index("resultado-invalido")!=null')"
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
  "$(rc rr store put --custodia "$ci_" --entrada "$tmp/v3-semexe.json" --bruto "$tmp/seg.json") $(jq -r '"\(.registrado) \(.motivo_nao_registrado)"' "$tmp/out") $(find "$ci_" -type f -path '*revisoes*' | wc -l | tr -d ' ')"
jm "$tmp/ge1.json" ".serie=\"feat/$token_falso\"" "$tmp/v3-serieseg.json"
check CA11 "V03 segredo numa identidade: recusa sem registro e sem eco" "5 false nao" \
  "$(rc rr store put --custodia "$(nova_custodia)" --entrada "$tmp/v3-serieseg.json" --bruto "$tmp/g1.json") $(jq -r .registrado "$tmp/out") $(grep -qF "$token_falso" "$tmp/out" "$tmp/err" && echo sim || echo nao)"
# lacunas
cl="$(nova_custodia)"
rr store put --custodia "$cl" --entrada "$tmp/ge1.json" --bruto "$tmp/g1.json" >/dev/null 2>&1
check CA9 "V03 rodada 3 sem a rodada 2 guardada é recusada" "3 1" \
  "$(rc rr store put --custodia "$cl" --entrada "$tmp/v3-e3.json" --bruto "$tmp/v3-g3.json") $(find "$cl" -type f -path '*revisoes/*' | wc -l | tr -d ' ')"
check CA9 "V03 segredo numa lacuna: 5 sem registro" "5 false lacuna" \
  "$(rc rr store put --custodia "$cl" --entrada "$(ev3 3 "$Y" correcao exec-l)" --bruto "$tmp/seg.json") $(jq -r '"\(.registrado) \(.motivo_nao_registrado)"' "$tmp/out")"
check CA9 "V03 classify de rodada que pula outra é recusado" 3 "$(classifica "$(exportar "$cl")" "$(ev3 3 "$Y" correcao exec-l)")"
hb="$(exportar "$ca" "$ov3")"; rm -f "$hb"/r002-*.json
check CA9 "V03 histórico com buraco: classify recusa" 3 "$(classifica "$hb" "$(ev3 4 "$Y" ci-pendente exec-r4)")"
check CA8 "V03 histórico com buraco: gate bloqueia" "true" \
  "$(rr gate --repo "$p" --historico "$hb" --resultado "$(ls "$hb"/r003-*.json)" --entrada "$tmp/v3-e3.json" 2>/dev/null | jq -r '.bloqueios|index("historico-lacuna")!=null')"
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
  "$(rr gate --repo "$p" --historico "$h8" --resultado "$env8" --entrada "$tmp/ge2.json" | jq -r '.pronto_revisao and ((.bloqueios|map(select(startswith("ci")))|length)==0)')"

echo "== Gate (D12): identidade da rodada julgada e continuidade a partir do envelope"
G() { rr gate --repo "$p" --historico "$1" --resultado "$2" --entrada "$3" 2>/dev/null | jq -r '.bloqueios|join(",")'; }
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
check CA8 "gate 1: histórico R1, envelope R2, entrada R2: continuidade válida e pronto" "nao nao true" \
  "$(tem_cod "$c1" historico-lacuna) $(tem_cod "$c1" rodada) $(rr gate --repo "$p" --historico "$h1only" --resultado "$env8" --entrada "$tmp/ge2.json" | jq -r .pronto_revisao)"
c2="$(G "$(sub_hist "$HA" 'r001-*.json')" "$envA3" "$tmp/gi-e3r2.json")"
check CA8 "gate 2: histórico R1, envelope R3 que aprova, entrada R2: inválido, rodada e lacuna, sem depender do veredito" \
  "sim sim sim nao" "$(tem_cod "$c2" resultado-invalido) $(tem_cod "$c2" rodada) $(tem_cod "$c2" historico-lacuna) $(tem_cod "$c2" veredito)"
c3="$(G "$(sub_hist "$HA" 'r001-*.json')" "$envA3" "$tmp/v3-e3.json")"
check CA8 "gate 3: histórico R1, envelope R3 que aprova, entrada R3: lacuna" "sim nao" "$(tem_cod "$c3" historico-lacuna) $(tem_cod "$c3" veredito)"
check CA8 "gate 4: histórico R1 e R2 recusada, envelope R3, entrada R3: continuidade válida" "|" \
  "$(G "$(sub_hist "$HA" 'r001-*.json' 'r002-*.json')" "$envA3" "$tmp/v3-e3.json")|$(G "$HA" "$envA3" "$tmp/v3-e3.json")"
check CA8 "gate 5: histórico R1 e R2 inválida (parcial), envelope R3, entrada R3: continuidade válida" "|" \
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

echo
echo "$((total - failures))/$total verificações passaram"
[[ $failures -eq 0 ]]
