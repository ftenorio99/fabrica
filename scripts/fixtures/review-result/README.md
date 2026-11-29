# Fixtures do `review-result.py`

Usadas por `scripts/test-review-result.sh` (SPEC-134).

| Arquivo | O que é |
|---|---|
| `adr-0024-r1.json`, `adr-0024-r2.json` | Os dois exemplos do ADR 0024, copiados dos blocos `json` do ADR. O teste confere que continuam iguais ao ADR. Trazem `validade` e `gate` preenchidos, como depois da coordenação; o teste os anula para obter a saída do julgador. |
| `entrada-r1.json`, `entrada-r2.json` | O `review_input` de referência de cada rodada dos exemplos. |
| `politica-privada.json` | A política que autoriza a publicação (`publicar: true`, `visibilidade: private`). |
| `injecao.json` | A rodada 2 com texto adversarial na expansão e no local de um achado (HTML, comentário, marcador, menção, referência, link, `|` e quebra de linha). |
| `render-r1.md`, `render-r2.md`, `render-injecao.md` | Os goldens do `render`. |

Os SHAs fictícios dos exemplos (`1111…`, `2222…`, `aaaa…`, `bbbb…`) são trocados pelos SHAs reais do repositório que o teste monta. As fixtures de cada código de erro são variantes geradas pelo teste a partir destes arquivos, com `jq`.

Para regenerar um golden depois de mudar a projeção de propósito:

    python3 scripts/review-result.py render scripts/fixtures/review-result/adr-0024-r1.json > scripts/fixtures/review-result/render-r1.md
