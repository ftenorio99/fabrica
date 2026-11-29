### Revisão automática

Rodada 2 (incremental) no head ` 2222222222222222222222222222222222222222 `. Veredito: **corrigir**.

| ID | Estado | Evidências | Head |
|---|---|---|---|
| CA1 | atendido | E7, E8 | ` 222222222222 ` |
| CA2 | atendido | E7, E9, E11 | ` 222222222222 ` |
| CA3 | atendido | E5 | ` 222222222222 ` |

| Achado | Severidade | Categoria | Estado | Local | Head do último evento |
|---|---|---|---|---|---|
| A1 | bloqueante | correcao | resolvido | ` scripts/issue-state.py:88 ` | ` 222222222222 ` |
| A2 | importante | teste | resolvido | ` scripts/test-issue-state-json.sh:14 ` | ` 222222222222 ` |
| A3 | sugestao | excesso | aberto | ` scripts/issue-state.py:40 ` | ` 222222222222 ` |
| A4 | importante | correcao | aberto | ```` scripts/dispatch.sh:141 ``` \| <⁠b>x<⁠/b> @⁠fulano #⁠3 ```` | ` 222222222222 ` |

**Expansões:**
- X1 (impacto-transitivo): &lt;script&gt;alert\(1\)&lt;/script&gt; &lt;img src=x&gt; &lt;\!-- fabrica⁠:revisar --&gt; @⁠ftenorio99 #⁠12 \[clique\]\(https:⁠//evil.example/x\) \| coluna nova linha \`code\` \*\*negrito\*\* &lt;b&gt;x&lt;/b&gt; https:⁠//evil.example www⁠.evil.example fabrica⁠:spec

Evidências reaproveitadas: 1. Invalidadas por regra: I5: 5. Não reutilizadas: 0.
