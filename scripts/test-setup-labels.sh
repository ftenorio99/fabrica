#!/usr/bin/env bash
# Testa o scripts/setup-labels.sh contra a tabela real de
# skills/status/estados.md e contra cópias dela (issue #288, CA1 e CA3),
# com um gh falso: nada é chamado no GitHub.
# Uso: bash scripts/test-setup-labels.sh
set -uo pipefail
export LC_ALL=C.UTF-8

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
setup="$script_dir/setup-labels.sh"
states="$script_dir/../skills/status/estados.md"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

failures=0 total=0

# check <CA> <descrição> <esperado> <obtido>
check() {
  total=$((total + 1))
  if [[ "$4" == "$3" ]]; then
    printf 'ok      %-4s %s\n' "$1" "$2"
  else
    failures=$((failures + 1))
    printf 'FALHOU  %-4s %s\n        esperado: %s\n        obtido:   %s\n' "$1" "$2" "$3" "$4"
  fi
}

# gh falso: registra o nome de cada label criada.
mkdir "$tmp/bin"
cat >"$tmp/bin/gh" <<'EOF'
#!/usr/bin/env bash
if [[ "$1 $2" == "label create" ]]; then echo "$3" >>"$GH_LOG"; fi
EOF
chmod +x "$tmp/bin/gh"

# run <script> -> preenche status, output e created (uma label por linha)
run() {
  : >"$tmp/gh.log"
  output="$(PATH="$tmp/bin:$PATH" GH_LOG="$tmp/gh.log" bash "$1" dono/repo 2>&1)"
  status=$?
  created="$(<"$tmp/gh.log")"
}

# copy_with <nome> <descrição> -> cópia do script e da tabela, com a descrição
# de pronto-revisao trocada; imprime o caminho do script copiado.
copy_with() {
  local root="$tmp/$1"
  mkdir -p "$root/scripts" "$root/skills/status"
  cp "$setup" "$root/scripts/"
  awk -F'|' -v OFS='|' -v d="$2" '/^\| *`pronto-revisao`/ { $5 = " " d " " } { print }' \
    "$states" >"$root/skills/status/estados.md"
  echo "$root/scripts/setup-labels.sh"
}

# --- Tabela real ---
expected="agente precisa-info spec-pronta spec-aprovada escalonado acao-externa pronto-revisao licao em-andamento modelo:haiku modelo:sonnet modelo:opus"
run "$setup"
check CA1 "a tabela real sai com 0" "0" "$status"
check CA1 "a tabela real cria as 12 labels" "$expected" "${created//$'\n'/ }"

# --- Limite de 100 caracteres ---
printf -v long '%*s' 101 ''
long="${long// /á}"

run "$(copy_with over "$long")"
check CA3 "descrição de 101 caracteres falha" "1" "$status"
check CA3 "descrição de 101 caracteres não cria label" "" "$created"
check CA3 "o erro cita a label e o tamanho" \
  "setup-labels: label \`pronto-revisao\`: descrição com 101 caracteres (máximo 100)." "$output"

run "$(copy_with limit "${long:1}")"
check CA3 "descrição de 100 caracteres passa" "0" "$status"

echo
echo "$((total - failures))/$total verificações passaram"
((failures == 0))
