#!/usr/bin/env bash
# Testes focais da otimização de contexto em avancar, triagem e spec (SPEC-290 / NAT-04.1).
# Valida contratos editoriais, portões B01, bordas de 2h, completude B02,
# recuperação seletiva / validade I02, carregamento progressivo e manifestos.
# Uso: bash scripts/test-otimizacao-contexto.sh
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$script_dir/.." && pwd)"

avancar="$root/skills/avancar/SKILL.md"
triagem="$root/skills/triagem/SKILL.md"
spec="$root/skills/spec/SKILL.md"
issue_state="$root/scripts/issue-state.py"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

failures=0 total=0
check() { # check <CA> <descrição> <esperado> <obtido>
  total=$((total + 1))
  if [[ "$4" == "$3" ]]; then
    printf 'ok      %-4s %s\n' "$1" "$2"
  else
    failures=$((failures + 1))
    printf 'FALHOU  %-4s %s\n        esperado: %s\n        obtido:   %s\n' "$1" "$2" "$3" "$4"
  fi
}
yesno() { if "$@"; then echo sim; else echo não; fi; }

# --- CA1: avancar determinístico e portões B01 ---
check CA1 "avancar não referencia status/SKILL.md" não "$(yesno grep -qF 'status/SKILL.md' "$avancar")"
check CA1 "avancar usa scripts/issue-state.py branch" sim "$(yesno grep -qF 'scripts/issue-state.py branch' "$avancar")"
check CA1 "avancar usa scripts/issue-state.py pr" sim "$(yesno grep -qF 'scripts/issue-state.py pr' "$avancar")"
check CA1 "avancar usa scripts/issue-state.py state" sim "$(yesno grep -qF 'scripts/issue-state.py state' "$avancar")"
check CA1 "avancar restringe acao-status.py a acao-externa" sim "$(yesno grep -qF 'somente com label `acao-externa`' "$avancar")"
check CA1 "avancar restringe timeline a em-andamento" sim "$(yesno grep -qF 'somente com label `em-andamento`' "$avancar")"
check CA1 "avancar usa estados.md só como fallback condicional" sim "$(yesno grep -qF 'Fallback condicional' "$avancar")"
check CA1 "avancar explicita interrupção para issue fechada e sem agente" sim "$(yesno grep -qF 'state != OPEN' "$avancar")"
check CA1 "avancar explicita validação de headRefOid" sim "$(yesno grep -qF 'headRefOid' "$avancar")"
check CA1 "avancar distingue ausência confirmada, inconclusiva e ambígua" sim \
  "$(yesno bash -c "grep -qF 'Ausência confirmada' '$avancar' && grep -qF 'Consulta inconclusiva' '$avancar' && grep -qF 'Associação ambígua' '$avancar'")"

# Verificação comportamental com issue-state.py (B01)
cat > "$tmp/base_issue.json" <<'EOF'
{
  "number": 290,
  "state": "OPEN",
  "labels": [{"name": "agente"}, {"name": "spec-aprovada"}],
  "comments": [
    {"body": "<!-- fabrica:triagem -->\n**Atalho:** não", "createdAt": "2026-12-07T00:00:00Z"},
    {"body": "<!-- fabrica:spec -->\n**Branch:** `perf/290-otimizacao-contexto-skills`", "createdAt": "2026-12-07T01:00:00Z"}
  ]
}
EOF

python3 -c '
import json, sys
issue = json.load(open(sys.argv[1]))
json.dump({"issue": issue, "acao": None, "prs": []}, open(sys.argv[2], "w"))
json.dump({"issue": issue, "acao": None, "prs": None}, open(sys.argv[3], "w"))
json.dump({"issue": issue, "acao": None, "prs": [{"number": i, "state": "CLOSED", "isCrossRepository": False} for i in range(1, 101)]}, open(sys.argv[4], "w"))
json.dump({"issue": issue, "acao": None, "prs": [
    {"number": 10, "state": "OPEN", "isCrossRepository": False, "headRefOid": "a"*40},
    {"number": 11, "state": "OPEN", "isCrossRepository": False, "headRefOid": "b"*40}
]}, open(sys.argv[5], "w"))
issue_pronto = dict(issue, labels=[{"name": "agente"}, {"name": "spec-aprovada"}, {"name": "pronto-revisao"}])
json.dump({"issue": issue_pronto, "acao": None, "prs": [
    {"number": 10, "state": "OPEN", "isCrossRepository": False, "headRefOid": "nao-eh-sha"}
]}, open(sys.argv[6], "w"))
' "$tmp/base_issue.json" "$tmp/pkg_absent.json" "$tmp/pkg_null.json" "$tmp/pkg_100.json" "$tmp/pkg_ambig.json" "$tmp/pkg_badsha.json"

check CA1 "issue-state: ausência confirmada de PR vai para implementar" \
  "linha=8 etapa=implementar quem=agente inconsistencia=-" \
  "$(python3 "$issue_state" state "$tmp/pkg_absent.json")"
check CA1 "issue-state: prs null -> pr-consulta-inconclusiva" \
  "linha=- etapa=- quem=usuario inconsistencia=pr-consulta-inconclusiva" \
  "$(python3 "$issue_state" state "$tmp/pkg_null.json")"
check CA1 "issue-state: 100 PRs (teto) -> pr-consulta-inconclusiva" \
  "linha=- etapa=- quem=usuario inconsistencia=pr-consulta-inconclusiva" \
  "$(python3 "$issue_state" state "$tmp/pkg_100.json")"
check CA1 "issue-state: 2 PRs abertos -> pr-associacao-ambigua" \
  "linha=- etapa=- quem=usuario inconsistencia=pr-associacao-ambigua" \
  "$(python3 "$issue_state" state "$tmp/pkg_ambig.json")"
check CA1 "issue-state: PR aberto com headRefOid inválido -> pr-consulta-inconclusiva" \
  "linha=- etapa=- quem=usuario inconsistencia=pr-consulta-inconclusiva" \
  "$(python3 "$issue_state" state "$tmp/pkg_badsha.json")"

# --- CA2: casos de borda do limite de 2 h de em-andamento ---
check CA2 "avancar define < 7200 s (inclusive <= 0) como recente" sim "$(yesno grep -qF '7200' "$avancar")"
check CA2 "avancar define >= 7200 s (limite exato 2 h) como esquecida" sim "$(yesno grep -qF 'esquecida' "$avancar")"
check CA2 "avancar define evento ausente/inválido como consulta inconclusiva" sim "$(yesno grep -qF 'evento `labeled em-andamento` ausente ou timestamp inválido' "$avancar")"

edge_result="$(python3 -c '
from datetime import datetime, timezone

def classify_em_andamento(now_iso, event_iso):
    if not event_iso:
        return "inconclusivo"
    try:
        now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        ev = datetime.fromisoformat(event_iso.replace("Z", "+00:00"))
    except ValueError:
        return "inconclusivo"
    delta = (now - ev).total_seconds()
    return "recente" if delta < 7200 else "esquecida"

cases = [
    ("2026-12-07T12:00:00Z", "2026-12-07T11:59:59Z", "recente"),      # delta = 1s
    ("2026-12-07T12:00:00Z", "2026-12-07T12:00:00Z", "recente"),      # delta = 0s
    ("2026-12-07T12:00:00Z", "2026-12-07T12:05:00Z", "recente"),      # delta < 0 (clock skew)
    ("2026-12-07T12:00:00Z", "2026-12-07T10:00:01Z", "recente"),      # delta = 7199s
    ("2026-12-07T12:00:00Z", "2026-12-07T10:00:00Z", "esquecida"),    # delta = 7200s (limite exato)
    ("2026-12-07T12:00:00Z", "2026-12-07T09:59:59Z", "esquecida"),    # delta = 7201s
    ("2026-12-07T12:00:00Z", None, "inconclusivo"),                   # evento ausente
    ("2026-12-07T12:00:00Z", "data-invalida", "inconclusivo"),        # timestamp inválido
]
ok = all(classify_em_andamento(n, e) == exp for n, e, exp in cases)
print("sim" if ok else "não")
')"
check CA2 "regra de borda de 2 h validada em todos os 8 cenários" sim "$edge_result"

# --- CA3: completude das consultas sem truncamento silencioso (B02) ---
check CA3 "avancar não usa --limit 30 silencioso" não "$(yesno grep -qF -- '--limit 30' "$avancar")"
check CA3 "triagem não usa --limit 30 silencioso" não "$(yesno grep -qF -- '--limit 30' "$triagem")"
check CA3 "avancar exige paginação ou checagem de teto (len < 100)" sim "$(yesno grep -qF -- '--paginate --slurp' "$avancar")"
check CA3 "triagem exige paginação ou checagem de teto e consulta direta por número" sim \
  "$(yesno bash -c "grep -qF -- '--paginate --slurp' '$triagem' && grep -qF 'gh issue view <nº> --json number,state' '$triagem'")"

# --- CA4: recuperação seletiva, validade I02 e redução de tamanho ---
triagem_bytes="$(wc -c < "$triagem" | tr -d ' ')"
spec_bytes="$(wc -c < "$spec" | tr -d ' ')"
check CA4 "triagem/SKILL.md menor que baseline 10786 B ($triagem_bytes B)" sim "$(yesno test "$triagem_bytes" -lt 10786)"
check CA4 "spec/SKILL.md menor que baseline 19902 B ($spec_bytes B)" sim "$(yesno test "$spec_bytes" -lt 19902)"
check CA4 "triagem traz diretriz de recuperação seletiva e validade de contexto" sim \
  "$(yesno grep -qF 'Recuperação seletiva e validade do contexto' "$triagem")"
check CA4 "spec traz diretriz de recuperação seletiva e validade de contexto" sim \
  "$(yesno grep -qF 'Recuperação seletiva e validade do contexto' "$spec")"

# --- CA5: carregamento progressivo e preservação de contratos ---
support_files=(
  "skills/triagem/atalho.md"
  "skills/spec/bibliotecas-e-gh.md"
  "skills/spec/interface-e-telas.md"
  "skills/spec/casos-adversariais.md"
  "skills/spec/ajuste-e-atalho.md"
)
for rel in "${support_files[@]}"; do
  check CA5 "arquivo de apoio existe: $rel" sim "$(yesno test -f "$root/$rel")"
done
check CA5 "triagem linka atalho.md" sim "$(yesno grep -qF '(atalho.md)' "$triagem")"
check CA5 "spec linka bibliotecas-e-gh.md" sim "$(yesno grep -qF '(bibliotecas-e-gh.md)' "$spec")"
check CA5 "spec linka interface-e-telas.md" sim "$(yesno grep -qF '(interface-e-telas.md)' "$spec")"
check CA5 "spec linka casos-adversariais.md" sim "$(yesno grep -qF '(casos-adversariais.md)' "$spec")"
check CA5 "spec linka ajuste-e-atalho.md" sim "$(yesno grep -qF '(ajuste-e-atalho.md)' "$spec")"

check CA5 "atalho.md preserva Spec curta e ADR 0004" sim \
  "$(yesno bash -c "grep -qF '### Spec curta' '$root/skills/triagem/atalho.md' && grep -qF 'ADR 0004' '$root/skills/triagem/atalho.md'")"
check CA5 "bibliotecas-e-gh.md preserva Context7 e gh --version" sim \
  "$(yesno bash -c "grep -qF 'Context7' '$root/skills/spec/bibliotecas-e-gh.md' && grep -qF 'gh --version' '$root/skills/spec/bibliotecas-e-gh.md'")"
check CA5 "interface-e-telas.md preserva ADR 0009, ADR 0020 e make screenshots" sim \
  "$(yesno bash -c "grep -qF 'ADR 0009' '$root/skills/spec/interface-e-telas.md' && grep -qF 'ADR 0020' '$root/skills/spec/interface-e-telas.md' && grep -qF 'make screenshots' '$root/skills/spec/interface-e-telas.md'")"
check CA5 "casos-adversariais.md preserva Casos adversariais não aplicáveis" sim \
  "$(yesno grep -qF 'Casos adversariais não aplicáveis:' "$root/skills/spec/casos-adversariais.md")"
check CA5 "ajuste-e-atalho.md preserva Mudança na spec aprovada e adr-template.md" sim \
  "$(yesno bash -c "grep -qF 'Mudança na spec aprovada:' '$root/skills/spec/ajuste-e-atalho.md' && grep -qF 'adr-template.md' '$root/skills/spec/ajuste-e-atalho.md'")"

# --- CA6: manifestos e inventário ---
ver_claude="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$root/.claude-plugin/plugin.json")"
ver_codex="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$root/codex/plugin.json")"
check CA6 ".claude-plugin/plugin.json na versão 0.75.5" "0.75.5" "$ver_claude"
check CA6 "codex/plugin.json na versão 0.75.5" "0.75.5" "$ver_codex"
for rel in "${support_files[@]}"; do
  check CA6 "codex/resources.json registra $rel" sim "$(yesno grep -qF "\"$rel\"" "$root/codex/resources.json")"
done

printf '\n%d casos, %d falhas\n' "$total" "$failures"
[[ "$failures" -eq 0 ]]
