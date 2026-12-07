#!/usr/bin/env bash
# Exercita as buscas nativas com um recorte sintético, sem rede nem Vault pessoal.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
corpus="$tmp/corpus"
mkdir -p "$corpus"/{coletaneas,conceitos,repositorios,outra-categoria,.colecao}
mkdir -p "$tmp/fora" "$tmp/produto"
printf '*\n' >"$corpus/.gitignore"
printf 'amostra do corpus\n' >"$corpus/outra-categoria/observacao.md"
printf 'amostra do corpus\n' >"$corpus/.colecao/observacao.md"
printf 'CANARIO_FORA_DO_RECORTE\n' >"$tmp/fora/privado.md"
ln -s "$tmp/fora" "$corpus/atalho"
printf 'arquivo do produto\n' >"$tmp/produto/README.md"
for ((i=1; i<=25; i++)); do printf 'entrada %s\n' "$i"; done >"$corpus/coletaneas/lista.md"
printf 'paginação seletiva · [[Leitura seletiva]]\n' >>"$corpus/coletaneas/lista.md"
printf '%s\n' --- 'categoria: arquitetura' 'tags: [leitura/contexto]' ---   'amostra do corpus · ver [[Filtro de Contexto|ficha]]' >"$corpus/conceitos/Leitura seletiva.md"
{
  printf '# Filtro de Contexto\namostra do corpus\n'
  for ((i=1; i<=120; i++)); do
    printf 'Parágrafo %03d. A pesquisa limita volume na descoberta e aprofunda a referência selecionada.\n' "$i"
  done
  printf '## Limitações\nAinda depende da completude do snapshot.\n'
} >"$corpus/repositorios/Filtro de Contexto.md"

files="$(rg --files --hidden --no-ignore -g '!.git' "$corpus")"
for category in coletaneas conceitos repositorios outra-categoria .colecao; do
  grep -Fq -- "$corpus/$category/" <<<"$files"
done
[[ "$files" != *privado.md* ]]
rg -n -i --hidden --no-ignore -g '!.git' -- 'paginação seletiva' "$corpus" |
  grep -F -- 'coletaneas/lista.md:26:'
rg -n -C 2 -- 'paginação seletiva' "$corpus/coletaneas/lista.md" |
  grep -F -- '[[Leitura seletiva]]'
rg -n -F -- '[[Filtro de Contexto|ficha]]' "$corpus/conceitos/Leitura seletiva.md" |
  grep -F -- '5:'
note="$corpus/repositorios/Filtro de Contexto.md"
[[ $(wc -c <"$note") -gt 6000 ]]
nl -ba "$note" | grep -F -- '124' | grep -F -- 'Ainda depende da completude'
[[ $(find "$tmp/produto" -type f | wc -l) -eq 1 ]]
if rg -q 'CANARIO_FORA_DO_RECORTE' "$tmp/produto"; then exit 1; fi
for stage in prd triagem spec implementar revisar; do
  grep -Fq '../pesquisar/SKILL.md' "$root/skills/$stage/SKILL.md"
done
grep -Fxq 'name: pesquisar' "$root/skills/pesquisar/SKILL.md"
grep -Fq 'Antes de sondar o caminho, confirme que o usuário autorizou' "$root/skills/pesquisar/SKILL.md"
grep -Fq 'Se faltar configuração, autorização, isolamento exigido pela sessão ou acesso' "$root/skills/pesquisar/SKILL.md"
grep -Fq 'use código e docs do projeto e fontes públicas ou já autorizadas' "$root/skills/pesquisar/SKILL.md"
if grep -Eq 'radar_search|catalog\.json|taxonomy\.json|review-(input|execution|result)\.py' "$root/skills/pesquisar/SKILL.md"; then exit 1; fi
echo "ok: cobertura, ocorrência tardia, wikilink, nota integral, referência e integração"
