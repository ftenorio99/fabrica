#!/usr/bin/env bash
# Espera o CI de um commit pelos runs do GitHub Actions (SPEC-136). Lê a API do
# Actions, e não os checks, que o token fine-grained não lê.
#
# Uso: ci-wait.sh <dono>/<repo> <sha> <desde>
#   <desde> é o início da espera em UTC (AAAA-MM-DDTHH:MM:SSZ). Cada chamada roda
#   no máximo uma fatia; com o código 6, chame de novo com os mesmos argumentos.
#
# Imprime uma linha por mudança de estado de cada run e termina com
# "resultado: <nome>" e o código:
#   0  verde           todos os runs terminaram em success, skipped ou neutral
#   1  vermelho        algum run terminou com falha (linhas "falhou:")
#   2  uso inválido    sem consultar a API
#   4  tempo-esgotado-sem-run  nenhum run do head ao fim da espera
#   4  tempo-esgotado          o CI do head não terminou no prazo
#   5  erro-leitura    5 falhas seguidas da consulta, ou falha no tempo máximo
#   6  continua        a fatia acabou sem resultado
#
# FABRICA_CI_WAIT_MAX ajusta o prazo total em segundos (padrão: 3600).
# Os testes ajustam o intervalo (30) e a fatia (100) com
# FABRICA_CI_WAIT_INTERVAL e FABRICA_CI_WAIT_SLICE.
set -uo pipefail

max_failures=5
# Teto de uma consulta, para um gh pendurado não estourar o tempo do comando.
query_timeout=15
default_interval=30 default_slice=100 default_max=3600

# Modo optativo da SPEC-270. A coordenação mantém o relógio e o contador
# entre fatias. Cada consulta devolve todas as páginas do workflow indicado.
if [[ ${1-} == --structured-limits && $# == 1 ]]; then
  structured_no_ci=600
  printf '{"interval":%d,"slice":%d,"no_ci":%d,"max":%d,"failures":%d,"query_timeout":%d}\n' \
    "$default_interval" "$default_slice" "$structured_no_ci" "$default_max" "$max_failures" "$query_timeout"
  exit 0
fi
if [[ ${1-} == --structured-query ]]; then
  if (( $# != 4 )) || [[ ! $2 =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ||
    ! $3 =~ ^[0-9a-f]{40}$ || ! $4 =~ ^[1-9][0-9]*$ ]]; then
    printf 'ci-wait: argumentos estruturados inválidos\n' >&2
    exit 2
  fi
  exec gh api --hostname github.com --method GET \
    "repos/$2/actions/workflows/$4/runs?head_sha=$3&event=pull_request&per_page=100" --paginate --slurp
fi

tab=$'\t'

usage() {
  echo "ci-wait: $1" >&2
  echo "uso: ci-wait.sh <dono>/<repo> <sha> <AAAA-MM-DDTHH:MM:SSZ>" >&2
  exit 2
}

(($# == 3)) || usage "são 3 argumentos"
repo=$1 sha=$2 since=$3
[[ "$repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || usage "repositório inválido"
[[ "$sha" =~ ^[0-9a-f]{7,64}$ ]] || usage "SHA inválido"
# Preserve a entrada abreviada para consumidores legados. A revisão passa
# sempre o SHA completo e só aceita runs da mesma revisão.
if (( ${#sha} == 40 || ${#sha} == 64 )); then
  match_sha=".head_sha == \"$sha\""
else
  match_sha=".head_sha | startswith(\"$sha\")"
fi
filter=".workflow_runs[] | select($match_sha) | [.name, .status, .conclusion, .html_url] | @tsv"
[[ "$since" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] || usage "<desde> fora do formato"
since_s=$(date -u -d "$since" +%s 2>/dev/null) || usage "<desde> não é uma data"
((since_s <= $(date +%s))) || usage "<desde> no futuro"

interval=${FABRICA_CI_WAIT_INTERVAL-$default_interval}
slice=${FABRICA_CI_WAIT_SLICE-$default_slice}
max=${FABRICA_CI_WAIT_MAX-$default_max}
for value in "$interval" "$slice" "$max"; do
  [[ "$value" =~ ^[0-9]{1,9}$ ]] || usage "as variáveis FABRICA_CI_WAIT_* são segundos inteiros"
done
interval=$((10#$interval)) slice=$((10#$slice)) max=$((10#$max))

err_file=$(mktemp) || exit 5
trap 'rm -f "$err_file"' EXIT

limit=()
command -v timeout >/dev/null 2>&1 && limit=(timeout "$query_timeout")

now_utc() { date -u +%Y-%m-%dT%H:%M:%SZ; }

finish() { # finish <resultado> <código>
  echo "resultado: $1"
  exit "$2"
}

declare -A seen=()
failures=0 first=1
slice_end=$(($(date +%s) + slice))
max_end=$((since_s + max))

while true; do
  query_start=$(date +%s)
  if runs=$("${limit[@]}" gh api "repos/$repo/actions/runs?head_sha=$sha&per_page=100" --jq "$filter" --paginate 2>"$err_file"); then
    failures=0
    total=0 pending=0 failed=()
    while IFS= read -r line; do
      [[ -n "$line" ]] || continue
      # Separa à mão: o read com IFS de tab juntaria uma conclusion vazia.
      name=${line%%"$tab"*} rest=${line#*"$tab"}
      status=${rest%%"$tab"*} rest=${rest#*"$tab"}
      conclusion=${rest%%"$tab"*} url=${rest#*"$tab"}
      total=$((total + 1))
      state="$status$tab$conclusion"
      if [[ "${seen[$url]-}" != "$state" ]]; then
        printf '%s %s\t%s\t%s\t%s\n' "$(now_utc)" "$name" "$status" "$conclusion" "$url"
        seen[$url]=$state
      fi
      if [[ "$status" != completed ]]; then
        pending=$((pending + 1))
      elif [[ ! "$conclusion" =~ ^(success|skipped|neutral)$ ]]; then
        failed+=("$name$tab$conclusion$tab$url")
      fi
    done <<<"$runs"
    if ((first && total == 0)); then
      echo "$(now_utc) nenhum run do head"
    fi
    first=0

    now=$(date +%s)
    if ((${#failed[@]} > 0)); then
      printf 'falhou: %s\n' "${failed[@]}"
      finish vermelho 1
    fi
    ((total > 0 && pending == 0)) && finish verde 0
    if ((now >= max_end)); then
      ((total == 0)) && finish tempo-esgotado-sem-run 4
      finish tempo-esgotado 4
    fi
  else
    code=$?
    message=$(head -n 1 "$err_file")
    ((code == 124)) && message="a consulta passou de $query_timeout s"
    echo "$(now_utc) falha ao ler os runs: ${message:-código $code}"
    failures=$((failures + 1))
    now=$(date +%s)
    # No tempo máximo não há mais o que esperar: sem isso, consultas lentas que
    # falham não juntariam 5 numa fatia, e a etapa chamaria o script sem fim.
    ((failures >= max_failures || now >= max_end)) && finish erro-leitura 5
  fi

  ((now >= slice_end)) && finish continua 6

  # O intervalo conta do início da consulta, sem passar do fim da fatia nem do
  # tempo máximo.
  next=$((query_start + interval))
  ((next > slice_end)) && next=$slice_end
  ((next > max_end)) && next=$max_end
  ((next > now)) && sleep $((next - now))
done
