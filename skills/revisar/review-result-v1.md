# Esquema do Review Result v1

Material de apoio do [`SKILL.md`](SKILL.md) e da [coordenação](coordenacao.md): o `revisar` passa o caminho deste arquivo ao revisor junto com o `review_input`. A tabela abaixo reproduz o esquema do ADR 0024. O [exemplo de saída bruta](review-result-v1-exemplo.json) corresponde à fase `julgador`. Os exemplos preenchidos do ADR ilustram a coordenação. Use `validade: null` e `gate: null` no bruto e copie as sentinelas de proveniência do exemplo. Preencha `spec.aprovada` a partir de `spec_aprovada` do Review Input. A extração preserva os bytes e a coordenação acrescenta seus campos após validar o bruto. O gate é calculado depois do store.

## Campos

| Campo | Tipo | Quem preenche | Semântica |
|---|---|---|---|
| `kind` | `"review_result"` | julgador | Distingue o objeto do Execution Result. |
| `version` | `1` | julgador | Versão do contrato. Outra versão força a rodada completa. |
| `issue`, `pr` | inteiro, inteiro ou `null` | julgador | A issue e o PR revisados. |
| `rodada` | inteiro ≥ 1 | julgador | Número da rodada no PR. |
| `modo`, `motivo_modo` | `completa` ou `incremental`, texto | julgador | O motivo é sempre preenchido. |
| `head`, `head_anterior`, `intervalo`, `arquivos_do_intervalo` | SHA, SHA ou `null`, texto ou `null`, lista | coordenação (entrada) | Seção 2. |
| `resultado_anterior` | `{rodada, head}` ou `null` | coordenação (entrada) | Seção 2. |
| `base` | `{ref, sha, merge_base, drift}` | coordenação (entrada) | Seção 2. |
| `spec` | `{tipo, caminho, blob, comentario_id, hash_conteudo, aprovada}` | coordenação (entrada) | `tipo` é `completa` ou `curta`. Na completa, `caminho` e `blob`. Na curta, `comentario_id` e `hash_conteudo`. Os outros campos ficam `null`. `aprovada` é `{blob, comentario_id, hash_conteudo, fonte}` (seção 2). |
| `julgador` | `{runtime_observado, modelo_configurado, modelo_observado, isolamento}` | coordenação | Cada campo de proveniência é `{valor, fonte}` (seção 2). `isolamento` é `{garantia, mecanismo}`. |
| `arvore` | `{head_antes, head_depois, status_antes, status_depois, temporarios_permitidos}` | coordenação | Seção 1. |
| `ambientes` | lista de `{id, executor, runtime_observado, isolamento, ferramentas, entradas_ignoradas, dependencias_externas, run_url}` | verificador | `runtime_observado` é `{valor, fonte}`. `entradas_ignoradas` e `dependencias_externas` seguem a seção 3. |
| `evidencias` | lista (seção 3) | verificador e julgador | Todas as evidências desta rodada, novas e reaproveitadas. |
| `evidencias_invalidadas` | lista de `{id, regras}` | julgador | Cada evidência anterior que caiu, com **todas** as causas da seção 4 que se aplicam. |
| `evidencias_nao_reutilizadas` | lista de `{id, motivo}` | julgador | Evidência anterior sem causa que não entrou na rodada: `rodada-completa`, `substituida` ou `sanitizada` (seção 4). |
| `cas` | lista de `{id, verificacao, estado, evidencias, head}` | julgador | `verificacao` é `automatizada`, `manual`, `leitura` ou `depois-do-merge`. `estado` é `atendido`, `nao-atendido`, `parcial`, `depois-do-merge`, `depois-do-merge-injustificado` ou `pendente-ci`. |
| `dod` | lista (seção 8) | julgador | Pode ser vazia. |
| `achados` | lista de `{id, severidade, categoria, local, afeta, evidencias, estado, expansao, historico}` | julgador | `severidade` e `estado` são os atuais (seção 7). `afeta` lista CAs, casos de erro da spec ou itens de DoD. `expansao` é `null` ou `X<n>`. |
| `expansoes` | lista de `{id, tipo, motivo, origem, alvos}` | julgador | Vazia na primeira rodada. |
| `piso` | `{cas, achados_abertos, seguranca, sinais_de_atalho}` | julgador | Seção 6. |
| `nao_encontrado` | lista de texto | julgador | Afirmações de quem implementou que não foram provadas. |
| `pendencias` | lista de texto | julgador | O que falta para sair de `incompleta`. |
| `veredito` | `aprovar`, `corrigir` ou `incompleta` | julgador | Seção 9. |
| `validade` | `{resultado, execucao, motivo}` | coordenação | `resultado` é `valido` ou `invalido`. `execucao` é o `status` do Execution Result. |
| `gate` | `{pronto_revisao, avaliado_em_head, spec_aprovada_confere, evidencias_ci, bloqueios}` | coordenação | Seção 9. `evidencias_ci` traz as evidências `ci` obtidas depois do julgamento (seção 3). |
| `conta_como_correcao` | booleano (opcional) | coordenação | Se a rodada consumiu uma correção, calculado pelos fatos do git (Compatibilidade, "Limite de duas rodadas"). |
| `medicao` | objeto (opcional) | coordenação | `chamadas_julgador`, `duracao` (`{inicio, fim, duracao_s, coleta, fonte}`, desconhecido como `null`, e a coleta nunca substitui o início) e `tokens` (`{valor, fonte}`). Evidência reaproveitada não é medida de economia de tokens. |

## Evidência e veredito

- Use `leitura` para existência, com local e trecho. Reserve `ambiente` para `comando` e `ci`. Use `assinatura_ambiente` só em `comando`, com valor nulo quando não houver assinatura.
- Relacione cada CA à evidência e à modalidade normativa. Para atendimento de comportamento, cite a observação do caso no head julgado. Uma anotação de implementação é referência à prova do bug.
- Use `corrigir` com achado grave aberto, CA `parcial` ou `nao-atendido`, ou DoD não atendida sem exceção. Registre o achado de adiamento injustificado. Com pendências compatíveis e sem razão prioritária para corrigir, use `incompleta`. Com piso, CAs e DoD em conformidade, use `aprovar`.
