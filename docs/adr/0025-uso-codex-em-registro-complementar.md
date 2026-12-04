# ADR 0025: uso Codex em registro complementar ao resultado técnico

**Transição NEXT-005.** A Next delega a execução e o julgamento à sessão do harness. As decisões abaixo documentam o contexto histórico e os contratos preservados. Consulte a [distribuição da Next](../guias/distribuicao-next.md).

**Status:** aceito · **Data:** 2026-11-28 · **Origem:** issue #256

## Contexto

O ADR 0023 separa captura nativa, recibo factual e interpretação. O PRD pede observabilidade de consumo por etapa, e a #253 precisa distinguir consumo conhecido, total e cobertura. A tag Codex 0.172.0 emite totais acumulados e pode preencher contadores ausentes com zero. Modelos configurado e efetivo também podem diferir ou não ser observáveis.

## Decisão

Produzir Execution Result V1 e Usage Record v1 como contratos independentes. Associar consumo ao `run_id` validado e aos artefatos de origem, com cobertura explícita para o registro e para cada contador. A classificação técnica mantém o contrato existente.

## Alternativas consideradas

| Alternativa | Limitação |
|---|---|
| Acrescentar métricas ou motivos de provedor a Execution Result V1 | Altera o contrato usado no legado e une cobertura de consumo a uma decisão técnica. |
| Gravar uso no recibo ou no JSONL bruto | Mistura observação do supervisor com interpretação posterior e impede preservar os bytes originais. |
| Somar todos os eventos terminais | Os contadores do perfil inicial são snapshots acumulados sem IDs de turno no JSONL. A soma duplicaria consumo. |

## Consequências

- O normalizador publica um único sidecar por tentativa, com hashes de conteúdo completo, bytes canônicos e recusa de substituição.
- A cobertura não depende do sucesso técnico. Zeros ambíguos, ausência e valor inválido permanecem explícitos. O modelo configurado e o observado exigem fontes distintas.
- B2.4 captura informação local. A #253 decide apresentação e agregação. A verificação real do provedor e o uso autenticado ficam para B2.5. Nenhuma dessas interfaces modifica o fluxo legado ou a política de habilitação do executor.
