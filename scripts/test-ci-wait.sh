#!/usr/bin/env bash
# Testa o scripts/ci-wait.sh (SPEC-136, CA1 a CA9 e CA12), com um gh falso no
# PATH. Não usa o gh da máquina nem a rede.
# Uso: bash scripts/test-ci-wait.sh [--ca7-slice]
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
sut="$script_dir/ci-wait.sh"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

unset FABRICA_CI_WAIT_INTERVAL FABRICA_CI_WAIT_SLICE FABRICA_CI_WAIT_MAX

failures=0 total=0

# result <ok: 0|1> <CA> <descrição>
result() {
  total=$((total + 1))
  if (( $1 == 0 )); then
    printf 'ok      %-5s %s\n' "$2" "$3"
  else
    failures=$((failures + 1))
    printf 'FALHOU  %-5s %s\n' "$2" "$3"
    printf '        código: %s\n        saída: %s\n        stderr: %s\n' "${rc-}" "${out-}" "${err-}"
  fi
}

# check <CA> <descrição> <comando...>: ok se o comando sai com 0.
check() {
  local ca=$1 desc=$2
  shift 2
  if "$@"; then result 0 "$ca" "$desc"; else result 1 "$ca" "$desc"; fi
}

summary() {
  echo
  echo "$((total - failures))/$total verificações passaram."
  ((failures == 0))
}

# O gh falso grava os argumentos e responde, na chamada n, com saida-<n>.tsv, ou
# falha se houver falha-<n>. Sem arquivo para a vez, repete o último.
mkdir -p "$tmp/bin"
cat >"$tmp/bin/gh" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_DIR/calls.log"
if [[ -f "$FAKE_DIR/clock" ]]; then
  cat "$FAKE_DIR/clock" >>"$FAKE_DIR/query-times.log"
fi
n=$(wc -l <"$FAKE_DIR/calls.log")
while ((n > 1)) && [[ ! -e "$FAKE_DIR/saida-$n.tsv" && ! -e "$FAKE_DIR/saida-$n.json" && ! -e "$FAKE_DIR/falha-$n" ]]; do
  n=$((n - 1))
done
if [[ -e "$FAKE_DIR/falha-$n" ]]; then
  printf 'gh: Resource not accessible (HTTP 403)\nsegunda linha\n' >&2
  exit 1
fi
# Exercite o filtro do gh quando a fixture representa a resposta bruta.
if [[ -e "$FAKE_DIR/saida-$n.json" ]]; then
  exec jq -r "$4" "$FAKE_DIR/saida-$n.json"
fi
cat "$FAKE_DIR/saida-$n.tsv"
EOF
chmod +x "$tmp/bin/gh"

repo=dono/projeto
sha=0123456789abcdef0123456789abcdef01234567
cases=0

# scenario: começa uma sequência de respostas nova.
scenario() {
  cases=$((cases + 1))
  FAKE_DIR="$tmp/caso-$cases"
  mkdir -p "$FAKE_DIR"
  : >"$FAKE_DIR/calls.log"
}

# answer <n> [linha de run...]: resposta da chamada n (sem linhas, nenhum run).
answer() {
  local n=$1
  shift
  : >"$FAKE_DIR/saida-$n.tsv"
  (($# == 0)) || printf '%s\n' "$@" >"$FAKE_DIR/saida-$n.tsv"
}
fail_on() { : >"$FAKE_DIR/falha-$1"; }

# line <nome> <status> <conclusion>
line() { printf '%s\t%s\t%s\thttps://github.com/dono/projeto/actions/runs/%s' "$1" "$2" "$3" "$1"; }
link() { echo "https://github.com/dono/projeto/actions/runs/$1"; }

# ago <segundos>: instante UTC no passado.
ago() { date -u -d "@$(($(date +%s) - $1))" +%Y-%m-%dT%H:%M:%SZ; }

# run [VAR=valor...] -- <args...>: guarda saída em $out, $err e $rc.
run() {
  local vars=()
  while [[ "$1" != -- ]]; do
    vars+=("$1")
    shift
  done
  shift
  out=$(env "${vars[@]}" FAKE_DIR="$FAKE_DIR" PATH="$tmp/bin:$PATH" bash "$sut" "$@" 2>"$tmp/err")
  rc=$?
  err=$(cat "$tmp/err")
}

calls() { wc -l <"$FAKE_DIR/calls.log"; }
count() { grep -cF -- "$1" <<<"$out"; }
last() { tail -n 1 <<<"$out"; }
# ends <código> <resultado>
ends() { [[ $rc == "$1" && "$(last)" == "resultado: $2" ]]; }

fast=(FABRICA_CI_WAIT_INTERVAL=0 FABRICA_CI_WAIT_SLICE=3)
once=(FABRICA_CI_WAIT_SLICE=0)

check_slice_case() {
  local label=$1 tick_after=$2 expected_count=$3 expected_times=$4
  local -a query_times
  scenario
  fail_on 1
  printf '0\n' >"$FAKE_DIR/clock"
  printf '%s\n' "$tick_after" >"$FAKE_DIR/tick-after"
  : >"$FAKE_DIR/query-times.log"

  PATH="$tmp/ca7-bin:$PATH" run REAL_DATE="$real_date" CLOCK_EPOCH="$clock_epoch" \
    FABRICA_CI_WAIT_INTERVAL=2 FABRICA_CI_WAIT_SLICE=3 -- "$repo" "$sha" "$since"

  mapfile -t query_times <"$FAKE_DIR/query-times.log"
  check CA7 "$label: fatia acaba com menos de 5 falhas, continua, código 6" ends 6 continua
  check CA7 "$label: $expected_count consultas" test "$(calls)" = "$expected_count"
  check CA7 "$label: consulta também no fim da fatia (3 s)" \
    test "$(tail -n 1 "$FAKE_DIR/query-times.log")" = 3
  check CA7 "$label: consultas em ${query_times[*]} s (esperado: $expected_times s)" \
    test "${query_times[*]}" = "$expected_times"
}

check_slice_cases() {
  local since=2026-01-01T00:00:00Z real_date clock_epoch
  real_date=$(type -P date) || return 1
  clock_epoch=$("$real_date" -u -d "$since" +%s) || return 1

  # Só as chamadas de ci-wait destes cenários veem este relógio.
  mkdir -p "$tmp/ca7-bin"
  cat >"$tmp/ca7-bin/date" <<'EOF'
#!/usr/bin/env bash
now=$(<"$FAKE_DIR/clock")
case "$*" in
  +%s)
    # As duas primeiras leituras validam <desde> e abrem a fatia.
    # No cenário B, a virada acontece após a leitura que abre a fatia.
    reads_left=$(<"$FAKE_DIR/tick-after")
    if ((reads_left > 0)); then
      printf '%s\n' "$((reads_left - 1))" >"$FAKE_DIR/tick-after"
      if ((reads_left == 1)); then
        printf '%s\n' "$((now + 1))" >"$FAKE_DIR/clock"
      fi
    fi
    printf '%s\n' "$((CLOCK_EPOCH + now))"
    ;;
  '-u +%Y-%m-%dT%H:%M:%SZ')
    exec "$REAL_DATE" -u -d "@$((CLOCK_EPOCH + now))" +%Y-%m-%dT%H:%M:%SZ
    ;;
  *) exec "$REAL_DATE" "$@" ;;
esac
EOF
  cat >"$tmp/ca7-bin/sleep" <<'EOF'
#!/usr/bin/env bash
now=$(<"$FAKE_DIR/clock")
printf '%s\n' "$((now + $1))" >"$FAKE_DIR/clock"
EOF
  chmod +x "$tmp/ca7-bin/date" "$tmp/ca7-bin/sleep"

  check_slice_case A 0 3 '0 2 3'
  check_slice_case B 2 2 '1 3'
}

if [[ ${1-} == --ca7-slice ]]; then
  check_slice_cases || exit 1
  summary
  exit $?
fi

# --- CA1: verde ---
scenario
answer 1 "$(line a completed success)" "$(line b completed skipped)" "$(line c completed neutral)"
run "${fast[@]}" -- "$repo" "$sha" "$(ago 0)"
check CA1 "success, skipped e neutral: verde, código 0" ends 0 verde
check CA1 "nenhuma linha falhou:" test "$(count 'falhou:')" = 0

# --- CA9: a consulta ---
check CA9 "consulta os runs do head com per_page=100" \
  grep -qF "api repos/$repo/actions/runs?head_sha=$sha&per_page=100 --jq " "$FAKE_DIR/calls.log"
check CA9 "o filtro compara o head e lê todas as páginas" \
  grep -qF "select(.head_sha == \"$sha\") | [.name, .status, .conclusion, .html_url] | @tsv --paginate" "$FAKE_DIR/calls.log"

scenario
old_sha=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
printf '{"workflow_runs":[{"head_sha":"%s","name":"antigo","status":"completed","conclusion":"success","html_url":"%s"}]}\n' \
  "$old_sha" "$(link antigo)" >"$FAKE_DIR/saida-1.json"
run "${once[@]}" -- "$repo" "$sha" "$(ago 3600)"
check NEXT "CI verde de SHA antigo não aprova o head atual" ends 4 tempo-esgotado-sem-run

# --- CA2: vermelho ---
scenario
answer 1 "$(line lint completed failure)" "$(line testes completed cancelled)" "$(line docs completed success)"
run "${fast[@]}" -- "$repo" "$sha" "$(ago 0)"
check CA2 "failure e cancelled: vermelho, código 1" ends 1 vermelho
check CA2 "linha do failure com nome, conclusão e link" \
  test "$(count "falhou: lint"$'\t'"failure"$'\t'"$(link lint)")" = 1
check CA2 "linha do cancelled com nome, conclusão e link" \
  test "$(count "falhou: testes"$'\t'"cancelled"$'\t'"$(link testes)")" = 1
check CA2 "só duas linhas falhou:" test "$(count 'falhou:')" = 2

scenario
answer 1 "$(line lint completed failure)" "$(line e2e queued '')"
run "${once[@]}" -- "$repo" "$sha" "$(ago 3600)"
check NEXT "falha conhecida continua vermelha com outro run pendente" ends 1 vermelho

scenario
answer 1 "$(line vazio completed '')" "$(line docs completed success)"
run "${fast[@]}" -- "$repo" "$sha" "$(ago 0)"
check CA2 "conclusion vazia: vermelho" ends 1 vermelho
check CA2 "conclusion vazia: link no lugar certo" \
  test "$(count "falhou: vazio"$'\t\t'"$(link vazio)")" = 1

# --- CA3: espera e imprime só as mudanças ---
scenario
answer 1 "$(line ci in_progress '')"
answer 2 "$(line ci in_progress '')"
answer 3 "$(line ci completed success)"
run "${fast[@]}" -- "$repo" "$sha" "$(ago 0)"
check CA3 "espera o run terminar: verde" ends 0 verde
check CA3 "três consultas" test "$(calls)" = 3
check CA3 "uma linha na primeira consulta" test "$(count "ci"$'\t'"in_progress"$'\t\t'"$(link ci)")" = 1
check CA3 "outra quando o run muda" test "$(count "ci"$'\t'"completed"$'\t'"success"$'\t'"$(link ci)")" = 1
check CA3 "nada além disso" test "$(wc -l <<<"$out")" = 3
check CA3 "a linha de estado começa com o instante UTC" \
  grep -qE '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z ci'$'\t' <<<"$out"

# --- CA4: run ainda não criado ---
scenario
answer 1
answer 2 "$(line ci completed success)"
since="$(ago 600)"
run "${once[@]}" -- "$repo" "$sha" "$since"
check NEXT "lista vazia aos 600 s: ainda aguardando, código 6" ends 6 continua
check CA4 "avisa que não há run" test "$(count 'nenhum run do head')" = 1
run "${once[@]}" -- "$repo" "$sha" "$since"
check NEXT "run criado depois do antigo limite fica verde na próxima fatia" ends 0 verde

scenario
answer 1
answer 2 "$(line ci completed success)"
run "${once[@]}" FABRICA_CI_WAIT_MAX=60 -- "$repo" "$sha" "$(ago 60)"
check NEXT "prazo configurado sem run: tempo-esgotado-sem-run, código 4" ends 4 tempo-esgotado-sem-run
run "${once[@]}" FABRICA_CI_WAIT_MAX=60 -- "$repo" "$sha" "$(ago 0)"
check NEXT "retomada após timeout observa o run no mesmo head" ends 0 verde

scenario
answer 1
run FABRICA_CI_WAIT_INTERVAL=1 FABRICA_CI_WAIT_SLICE=2 -- "$repo" "$sha" "$(ago 0)"
check CA4 "sem run antes do prazo: continua ao fim da fatia" ends 6 continua
check CA4 "a linha sem run sai uma vez por chamada" test "$(count 'nenhum run do head')" = 1

# --- CA5: run aguardando ou em execução ---
scenario
answer 1 "$(line ci queued '')"
run "${once[@]}" -- "$repo" "$sha" "$(ago 600)"
check CA5 "queued depois do antigo limite: continua" ends 6 continua

scenario
answer 1 "$(line ci queued '')"
run "${once[@]}" FABRICA_CI_WAIT_MAX=3 -- "$repo" "$sha" "$(ago 10)"
check CA5 "queued no tempo máximo: tempo-esgotado, código 4" ends 4 tempo-esgotado

# --- CA6: tempo máximo ---
scenario
answer 1 "$(line ci queued '')"
run -- "$repo" "$sha" "$(ago 3600)"
check CA6 "3600 s com run queued: tempo-esgotado, código 4" ends 4 tempo-esgotado

scenario
answer 1 "$(line ci queued '')"
before=$(date +%s)
run FABRICA_CI_WAIT_MAX=100 FABRICA_CI_WAIT_SLICE=60 FABRICA_CI_WAIT_INTERVAL=60 -- "$repo" "$sha" "$(ago 98)"
elapsed=$(($(date +%s) - before))
check CA6 "chega ao máximo no meio da fatia: código 4" ends 4 tempo-esgotado
check CA6 "sem esperar a fatia inteira (${elapsed} s)" test "$elapsed" -lt 10

# --- CA7: falhas de leitura ---
scenario
fail_on 1
run "${fast[@]}" -- "$repo" "$sha" "$(ago 0)"
check CA7 "5 falhas seguidas: erro-leitura, código 5" ends 5 erro-leitura
check CA7 "uma linha por falha, com a primeira linha do erro" \
  test "$(count 'falha ao ler os runs: gh: Resource not accessible (HTTP 403)')" = 5
check CA7 "só a primeira linha do erro" test "$(count 'segunda linha')" = 0
check CA7 "cinco consultas" test "$(calls)" = 5

scenario
for n in 1 2 3 4; do fail_on "$n"; done
answer 5 "$(line ci completed success)"
run "${fast[@]}" -- "$repo" "$sha" "$(ago 0)"
check CA7 "4 falhas e depois verde: código 0" ends 0 verde

scenario
for n in 1 2 3 4 6 7 8 9; do fail_on "$n"; done
answer 5 "$(line ci queued '')"
answer 10 "$(line ci completed success)"
run "${fast[@]}" -- "$repo" "$sha" "$(ago 0)"
check CA7 "uma consulta certa zera a contagem" ends 0 verde

check_slice_cases || exit 1

scenario
fail_on 1
run "${once[@]}" -- "$repo" "$sha" "$(ago 3600)"
check CA7 "falha no tempo máximo: erro-leitura, sem pedir outra chamada" ends 5 erro-leitura

# --- CA8: uso inválido ---
scenario
answer 1
now="$(ago 0)"
invalid() { # invalid <descrição> [VAR=valor...] -- <args...>
  local desc=$1
  shift
  run "$@"
  check CA8 "$desc: código 2 e uso no stderr" test "$rc|$(grep -c '^uso: ' "$tmp/err")" = "2|1"
}
invalid "argumentos a menos" -- "$repo" "$sha"
invalid "argumentos a mais" -- "$repo" "$sha" "$now" extra
invalid "repositório sem /" -- projeto "$sha" "$now"
invalid "repositório com 3 partes" -- a/b/c "$sha" "$now"
invalid "SHA curto demais" -- "$repo" 012345 "$now"
invalid "SHA com letra fora do hexadecimal" -- "$repo" 012345g "$now"
invalid "desde mal formado" -- "$repo" "$sha" "2026-11-27 10:00:00"
invalid "desde com data impossível" -- "$repo" "$sha" "2026-13-45T10:00:00Z"
invalid "desde no futuro" -- "$repo" "$sha" "$(ago -120)"
for var in INTERVAL SLICE MAX; do
  invalid "FABRICA_CI_WAIT_$var não inteira" "FABRICA_CI_WAIT_$var=1.5" -- "$repo" "$sha" "$now"
done
invalid "variável vazia" FABRICA_CI_WAIT_SLICE= -- "$repo" "$sha" "$now"
check CA8 "nenhuma chamada ao gh" test "$(calls)" = 0

# --- SPEC-270: contrato optativo, separado do modo de três argumentos ---
scenario
answer 1 '[{"total_count":0,"workflow_runs":[]}]'
run -- --structured-query "$repo" "$sha" 123
check P270 "consulta estruturada mantém as páginas JSON" \
  test "$rc|$out" = '0|[{"total_count":0,"workflow_runs":[]}]'
check P270 "filtra por workflow, SHA e evento via GET" \
  test "$(cat "$FAKE_DIR/calls.log")" = \
    "api --hostname github.com --method GET repos/$repo/actions/workflows/123/runs?head_sha=$sha&event=pull_request&per_page=100 --paginate --slurp"
run -- --structured-query "$repo" "$sha" '123&invalid'
check P270 "identidade inválida sem consulta adicional" test "$rc|$(calls)" = '2|1'
run FABRICA_CI_WAIT_MAX=1 -- --structured-limits
check P270 "limites normativos do modo estruturado" \
  test "$rc|$out" = '0|{"interval":30,"slice":100,"no_ci":600,"max":3600,"failures":5,"query_timeout":15}'

# --- CA12: duração ---
check CA12 "a suíte roda em menos de 30 s (${SECONDS} s)" test "$SECONDS" -lt 30

summary
