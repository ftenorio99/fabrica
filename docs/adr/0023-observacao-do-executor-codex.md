# ADR 0023: observação do executor Codex separada do resultado técnico

**Transição NEXT-005.** A Next delega a execução e o julgamento à sessão do harness. As decisões abaixo documentam o contexto histórico e os contratos preservados. Consulte a [distribuição da Next](../guias/distribuicao-next.md).

**Status:** aceito · **Data:** 2026-11-28 · **Origem:** issue #251

## Contexto

O Codex emite eventos JSONL e diagnósticos nativos. Esses canais e o código do processo não expressam por si só o motivo da parada local. B1 já distingue a classificação técnica do avanço observado no GitHub. O executor local precisa entregar fatos suficientes para que B2.4 produza Execution Result V1 sem reclassificar por convenções de shell.

## Decisão

O executor Codex registra a condição de captura e os fatos do processo em recibo local versionado, separado dos canais nativos e do Execution Result V1. O normalizador interpreta evidências na etapa seguinte, e decisões de workflow continuam dependentes do estado observado no GitHub.

## Alternativas consideradas

| Alternativa | Limitação |
|---|---|
| Usar somente o código do processo | Um retorno numérico pode coincidir com um valor convencional de timeout sem que um prazo tenha sido aplicado. |
| Inserir observações no próprio JSONL | A proveniência do fluxo se mistura com a do supervisor e a captura deixa de ser byte a byte. |
| Normalizar dentro do supervisor | Acopla preservação de evidências, política de término e interpretação de um protocolo que varia com a CLI. |

## Consequências

- O recibo v1 informa o que o supervisor conseguiu observar. Eventos de prazo e interrupção exigem ação correlacionada. Ausência de evidência continua explícita.
- Captura completa é uma propriedade dos canais coletados. B2.4 define a completude do protocolo e converte evidência suficiente em Execution Result V1.
- Artefatos parciais são mantidos sob acesso restrito. Nenhum consumidor deve considerar a falta de recibo final como confirmação de sucesso.
- A seleção explícita e a resolução da SPEC-245 permanecem. O contrato não altera os adaptadores, a fachada Claude, o isolamento existente nem os gates.
