### Revisão automática

Rodada 1 (completa) no head ` 1111111111111111111111111111111111111111 `. Veredito: **corrigir**.

| ID | Estado | Evidências | Head |
|---|---|---|---|
| CA1 | atendido | E1, E2 | ` 111111111111 ` |
| CA2 | nao-atendido | E1, E3 | ` 111111111111 ` |
| CA3 | atendido | E5 | ` 111111111111 ` |

| Achado | Severidade | Categoria | Estado | Local | Head do último evento |
|---|---|---|---|---|---|
| A1 | bloqueante | correcao | aberto | ` scripts/issue-state.py:88 ` | ` 111111111111 ` |
| A2 | importante | teste | aberto | ` scripts/test-issue-state-json.sh:12 ` | ` 111111111111 ` |
| A3 | importante | escopo | aberto | ` scripts/issue-state.py:40 ` | ` 111111111111 ` |

Evidências reaproveitadas: 0. Invalidadas por regra: nenhuma. Não reutilizadas: 0.
