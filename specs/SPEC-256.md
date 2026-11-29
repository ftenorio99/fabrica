# SPEC-256: feat: normaliza resultados codex e registra consumo por tentativa

**Issue:** [#256](https://github.com/ftenorio99/fabrica/issues/256) · **PRD:** F1, F9, F10 · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G

**Status:** aprovada · **Atualizada em:** 2026-11-28

## Contexto

A Fabrica 0.67.0 no commit `78dba960ec279e8893682b769e388c14d52043ae` integra B1, SPEC-245, SPEC-246 e SPEC-251. B2.3 guarda stdout JSONL, stderr e observação de processo, com a entrada pública bloqueada. B2.4 acrescenta classificação técnica e P03 de captura de consumo. A #253 consumirá métricas sanitizadas em outra entrega.

## Objetivo

Normalizar os artefatos de uma tentativa Codex para Execution Result V1 e registrar consumo observado em um Usage Record v1 local, com vínculo seguro e reprodução determinística.

## Comportamento esperado

1. Dado o diretório fechado de uma tentativa e o perfil do protocolo, verificar identidade, custódia, arquivos e limites de leitura.
2. Ler o recibo factual e o JSONL. Produzir o resultado técnico pela primeira regra aplicável da matriz. O stderr só participa da verificação física e de identidade.
3. Quando a origem for atribuível, publicar `usage-v1.json` com os contadores observados e as faltas explícitas. Reexecuções idênticas reaproveitam o registro.
4. Emitir um Execution Result V1 em stdout. O estado da issue e a decisão de avançar continuam pertencendo ao workflow. Preservar todos os bytes brutos.

## Telas

nenhuma (Interface: não)

## Critérios de aceite

| ID | Critério | Verificação |
|---|---|---|
| CA1 | Preservar Execution Result V1, inclusive stdout byte a byte das fixtures Claude existentes. | Capturar os goldens da baseline para entradas de B1 e comparar bytes e códigos. Validar campos, enums, ordem estável e ausência de métricas na saída Codex. |
| CA2 | Classificar apenas pelos fatos da matriz. | Exercitar recibo ausente/incoerente, pré-spawn, inicialização, captura, supervisão, sinais, concorrência com saída natural e ação sem alvo ou com erro. Confirmar que coincidência de sinal, exits 124/130/143 e textos de cota, auth ou rate limit não liberam estados reservados. |
| CA3 | Validar protocolo da tag 0.172.0 e sequência do turno principal. | Fixtures de tipos upstream, stream vazio, erro recuperável seguido de sucesso, truncamento, tipo desconhecido, terminais repetidos ou contraditórios, exit incompatível, versão conflitante e metadados ignorados. |
| CA4 | Preservar os cinco contadores com cobertura independente do resultado técnico. | Distinguir ausente, zero comprovável, zero padrão, positivo e inválido. Cobrir booleanos, frações, negativos, overflow, ambos os modelos indisponíveis e razões objetivas por registro e contador. |
| CA5 | Evitar contagem duplicada de snapshots e preservar uso parcial atribuível. | Vetores cumulativos 100→150 jamais somam 250. Duplicata idêntica é contada no máximo uma vez. Conflito, nova thread, novo turno e origem ambígua ficam indisponíveis. Tail truncado após snapshot único preserva o prefixo como parcial. Reprocessar o mesmo run não duplica registros. |
| CA6 | Ler com memória limitada e publicar exclusivamente em diretório confiável sem alterar os brutos. | Testar limites exato e mais um, profundidade, chaves duplicadas, FIFO, symlink, hardlink, substituição durante a leitura, publicação interrompida e concorrente, sidecar divergente e erro de escrita. Conferir hashes, modos, stdout vazio em erro local e diagnósticos sanitizados. |
| CA7 | Verificar regressões offline e preservar o bloqueio do executor. | Rodar testes novos, Claude V1, fachada, harness, pacote e suíte combinada. Confirmar negação pública B2.3 e separar inspeção do upstream, fixtures determinísticas e aceite real pendente. |

## Fora de escopo

- B2.5 valida execução autenticada, contenção real e semântica efetiva do provedor. A entrada pública do executor permanece bloqueada.
- #253 apresenta e agrega métricas por etapa, runtime e modelo. Publicar linhas de custo, decidir orçamento ou estimar cobrança/cota exige outro escopo.
- Nenhuma alteração de Execution Result V1, SPEC-254, dispatcher multi-runtime, consumidor legado, autenticação, isolamento, workflows, Claude, OpenCode ou Antigravity.

## Desenho técnico

**Arquivos e módulos:** criar `codex/normalize-result.py` e `codex/test-normalize-result.py`, com biblioteca padrão. Atualizar `scripts/test-codex.sh`, inventário Codex e manual. Incluir o normalizador e excluir testes da distribuição. Na implementação, versão candidata 0.68.0 com paridade dos manifestos se a main continuar em 0.67.0. A SPEC e o ADR não aplicam bump.

**Dados:** somente artefatos locais sob custódia do operador, com recibos independentes. Rollback por remoção da chamada opt-in ou reversão do PR. Brutos e evidências anteriores permanecem utilizáveis.

### Interface e identidade

```bash
python3 -I codex/normalize-result.py --run-dir /artefatos/<run_id> \
  --protocol codex-exec-0.172.0
```

- Usar nomes de entrada fixos `observation.json`, `stdout.jsonl` e `stderr.log`. Validar que `run_id` é o identificador B2.3 de 32 caracteres hexadecimais minúsculos e coincide com o nome do diretório. `--protocol` escolhe o perfil e não atesta versão de instalação. Havendo `cli_version` verificada no recibo, conferir correspondência. Sem ela, a origem do perfil fica a cargo do chamador confiável e o registro preserva versão nula. Nenhum outro perfil é suportado.
- Código `0` do normalizador indica V1 emitido, inclusive se a execução representada falhou. Código `2` representa argumentos inválidos. Código `1` representa erro local que impede a entrega, como caminho inseguro, origem instável ou publicação impossível. Em `1` ou `2`, stdout vazio e diagnóstico fechado, sem conteúdo da entrada. Nenhum desses códigos substitui o exit nativo ou do wrapper B2.3.
- Em V1, manter os campos existentes, `runtime=codex` e `metadata.duration_ms` somente quando o recibo válido observou duração inteira não negativa. `exit_code` vem só de código nativo no recibo coerente. É nulo para sinal ou ausência de observação. Nunca sintetizar `128+n`. Não exportar identidade de thread, processo, ferramenta, textos de erro ou estado do GitHub.

### Protocolo e matriz ordenada

A tag `rust-v0.172.0` em `3d86e43b075adeba2193ec5c22ac92f55afd82e6` filtra a thread e o turno principais e inicia shutdown em seu término. `turn.started` e os terminais não têm ID explícito de turno no JSONL. Para sucesso, requerer uma única thread e início de turno em ordem, um único `turn.completed` atribuível e fluxo estável até EOF com LF final. Objeto bem formado com tipo desconhecido é inerte e não abre, conclui ou autoriza um turno. Duplicatas mesmo idênticas impedem declarar sucesso. `error` anterior ao terminal pode decorrer de retry interno. O tipo por si só não prevalece sobre `turn.completed` mais exit zero. `turn.failed` é terminal, difere de falha de um item e não informa causa tipada de provedor. `Interrupted` não emite terminal próprio. `usage` ausente ou inválido afeta a medição, independentemente da classificação técnica.

Prevalece a primeira linha aplicável. Causas reservadas descrevem o contrato V1, sem criar uma nova entrada de evidência para esta issue.

| Ordem | Condição | Status | Reason | Origin |
|---|---|---|---|---|
| 1 | Recibo ausente, inválido, incompatível, com identidade divergente ou fatos contraditórios | `failed` | `invalid_result` | `null` |
| 2 | Recibo coerente de recusa de configuração ou perfil antes do spawn | `failed` | `configuration` | `pre_exec` |
| 3 | Recibo coerente de falha de inicialização ou preparação de captura antes do spawn | `failed` | `execution` | `pre_exec` |
| 4 | Prazo comprovado como causa do término por evidência tipada e correlacionada | `timed_out` | `timeout` | `observer` |
| 5 | Cancelamento comprovado como causa do término por evidência tipada e correlacionada | `cancelled` | `cancellation` | `observer` |
| 6 | Falha observada de captura ou supervisão, ou captura parcial sem outra causa comprovada | `failed` | `execution` | `observer` para falha registrada, `null` para captura parcial sem proveniência do erro |
| 7 | Falha nativa com negação de permissão comprovada por fonte tipada autorizada | `blocked` | `permission_denied` | `executor` se houve término nativo observado, senão `null` |
| 8 | Código nativo não zero ou sinal observado sem causa comprovada, inclusive sinal só no filho e códigos 2/124/130/143 | `failed` | `execution` | `executor` |
| 9 | Exit zero ou ausente com perfil incompatível, limite físico de artefato excedido ou stream inválido, vazio, truncado, excedido, mal ordenado, sem terminal, duplicado ou contraditório. Inclui `turn.failed` com exit zero e stderr obrigatório ausente | `failed` | `invalid_result` | `executor` se houve término nativo observado, senão `null` |
| 10 | Exit zero e terminal concluído, mas com parada aceita dirigida ao grupo em janela que pode concorrer com o desfecho | `failed` | `null` | `null` |
| 11 | `turn.failed` coerente com código nativo desconhecido | `failed` | `execution` | `null` |
| 12 | Exit zero, captura completa, stream válido e término concluído sem ambiguidade aplicável | `succeeded` | `null` | `executor` |
| 13 | Evidência restante insuficiente para sucesso ou causa específica | `failed` | `null` | `null` |

- Validar `started`, `capture`, erro local fechado, código e sinal mutuamente exclusivos, ausência de evidência nativa pré-spawn e ordem interna das ações monotônicas. Uma ação de coleta posterior à saída observada do líder pode referir-se aos descendentes. Ela não torna o recibo intrinsecamente inválido.
- **Linhas 4, 5 e 7 ficam reservadas na 0.172.0 com o recibo B2.3.** `sent` prova aceitação da ação sobre o grupo. Mesmo coincidindo número e tempo do sinal observado no líder, o recibo não identifica quem causou o sinal. `no_target`, `error` e sinal do filho isolado tampouco provam causa. Recibo com erro local segue a linha 6. Saída natural íntegra, sem ação concorrente aceita, segue a linha 12 se todas as demais condições valerem. Para a linha 10, uma ação aceita com instante não posterior à duração observada, ou sem duração conhecida, constitui janela ambígua. Se a ação foi comprovadamente posterior à saída, a linha 10 não se aplica. Equiparar ação a causa ou povoar um canal de prova adicional exigiria decisão própria.
- Cota, autenticação, rate limit e negativas aparecem sem semântica tipada suficiente nos brutos da versão estudada. A classificação segue as regras de falha observada, sem analisar mensagens, logs, comandos, código HTTP citado em texto ou stderr.

### Correção de P03 e contadores

`turn.completed.usage` na tag estudada copia `last_total_token_usage.total`, um **snapshot acumulado da thread**, e usa `Usage::default()` quando falta atualização. Logo, seus números não são incrementos independentes de turno. O caminho Responses preenche zero quando os detalhes de leitura/escrita de cache e raciocínio faltam. A disponibilidade descrita abaixo vale apenas para o tipo e a projeção da 0.172.0.

| Contador | Semântica e disponibilidade na versão |
|---|---|
| `input_tokens` | Entrada reportada pela CLI na thread principal. OpenAI Responses inclui cache de entrada segundo sua semântica do provedor. |
| `cached_input_tokens` | Leitura de cache reportada. É subconjunto de entrada em Responses e pode virar zero padrão sem detalhe. |
| `cache_write_input_tokens` | Escrita de cache reportada. Disponibilidade efetiva depende de modelo/provedor. O mapeamento upstream pode produzir zero padrão. |
| `output_tokens` | Saída reportada. Inclui raciocínio no caso da API Responses. |
| `reasoning_output_tokens` | Detalhe de raciocínio reportado. Pode virar zero padrão na ausência de detalhe. |

- Inteiro positivo no intervalo `0..2^63−1` é valor reportado se atribuível. Entrada ou saída zero é representável como valor reportado se o campo estiver presente e houver evidência de medição no vetor por outro contador válido positivo. Um vetor zerado não distingue falta de atualização de medição zero. Zero dos três detalhes é ambíguo sem indicador de presença na origem. Representar esses casos como `null`. Campo faltante é `missing`; booleano, negativo, fracionário ou fora da faixa é `invalid`. Não somar detalhes aos seus totais nem converter tokens em dinheiro ou cota.
- Uma tentativa nova no perfil B2.3 admite uma thread, um início e um terminal. Atribuir um snapshot só a uma linha completa de `turn.completed` desse slot, em stream com identidade confirmada. Repetição desse terminal com os mesmos contadores inteiros válidos e a mesma presença de campos conserva no máximo uma cópia como parcial. Terminais contraditórios no mesmo slot, abertura adicional, outra thread ou outro snapshot distinto sem atribuição segura invalidam a associação. Não escolher o maior ou o último. Não agregar através de concatenados, retries ou reinícios. Um perfil futuro com múltiplos turnos exigirá IDs e semântica comprovada de snapshot ou deltas disjuntos.
- Preservar métricas conhecidas **como parciais** se a captura terminou incompleta ou com uma última linha truncada após o snapshot elegível e o prefixo restante é atribuível. Um erro que impeça conferir o resto do protocolo e possa encobrir terminais concorrentes torna a atribuição indisponível. Sem snapshot elegível não há medição.
- Cobertura é independente de `status`, motivo e código nativo. `complete` exige os cinco contadores conhecidos, captura completa e um snapshot atribuível sem duplicidade ou perda de fluxo. Um terminal concluído com exit não zero pode ter cobertura completa. `partial` exige pelo menos um número atribuível com lacunas de campo ou fluxo. `unavailable` significa nenhum valor atribuível. Cobertura se refere ao snapshot reportado pela CLI e não é garantia da totalidade de chamadas do provedor ou de faturamento.

### Usage Record v1

Objeto JSON com campos fechados e serialização canônica determinística em UTF-8 mais LF. Sem mensagens, comandos, argumento, paths absolutos, IDs nativos de agente, hash de prompt ou usuário.

| Campo | Forma e proveniência |
|---|---|
| `version`, `runtime` | Constantes `1` e `codex`. |
| `run_id`, `stage`, `issue`, `duration_ms` | Identidade, etapa, issue inteira positiva e duração ou nulo do recibo v1 validado. A chave `runtime + run_id` identifica a tentativa para #253. |
| `model.configured`, `model.observed` | Separados e nulos nesta versão. Um valor futuro só pode vir de configuração contemporânea comprovada ou de evento tipado do runtime/provedor, respectivamente. O recibo atual não guarda modelo selecionado e o JSONL estudado não identifica modelo efetivo em campo confiável. Não reler a configuração atual nem inferir por texto de reroute. |
| `source` | `profile=codex-exec-0.172.0`, `cli_version` atestada ou nulo, `event=turn.completed`, `scope=primary_thread_snapshot`, `line` positiva ou nulo. `artifacts` é objeto de três chaves fixas `observation.json`, `stdout.jsonl`, `stderr.log`. Cada valor é `{sha256, bytes}` do conteúdo completo lido ou nulo para ausência aceita. Sem digest de prefixo apresentado como identidade integral. |
| `measurement` | `complete`, `partial` ou `unavailable` conforme a cobertura global. |
| `tokens` | Mapa dos cinco nomes de contador para inteiros não negativos na faixa ou `null`. |
| `field_state` | Mapa dos mesmos nomes para `reported`, `missing`, `ambiguous_default`, `invalid` ou `unattributed`. |
| `counter_coverage` | Mapa dos mesmos nomes para `complete` se o valor conhecido cobre todo o snapshot atribuível, `partial` se cobre apenas um prefixo elegível ou uma duplicata descartada, `unavailable` para nulo. Pode haver contadores completos num registro global parcial. |
| `reasons` | Lista ordenada e sem repetição de motivos objetivos, vazia em `complete`. Vocabulário: `no_completed_snapshot`, `missing_counter`, `ambiguous_zero`, `invalid_counter`, `capture_incomplete`, `stream_truncated`, `stream_invalid`, `ambiguous_snapshot`, `stream_limit`, `unsupported_protocol`, `missing_artifact`. |
| `turns` | Contagens estruturais `started`, `completed` e `accepted_snapshots` do prefixo validado. O último valor é 0 ou 1. A contagem não representa quantidade faturada de chamadas. |

A atribuição de modelo e a semântica efetiva do provedor ficam para B2.5. A #253 receberá dados sanitizados, separará conhecido/total/cobertura e deduplicará por identidade de tentativa. As linhas legadas de custo e V1 ficam preservadas. Não gerar projeção em comentários nesta issue.

### Segurança, limites e publicação

| Limite inclusivo | Justificativa |
|---|---|
| `observation.json` **64 KiB** | O recibo tem campos fixos e poucas ações. Oferece margem para diagnóstico estruturado sem aceitar carga arbitrária. |
| `stdout.jsonl` **256 MiB**, **1.000.000 de eventos**, **8 MiB por linha incluindo LF** | A CLI pode incluir saídas de ferramentas extensas. O limite por linha permite eventos grandes. O de bytes contém I/O total e o de eventos limita trabalho com registros pequenos. |
| `stderr.log` **64 MiB** só para hash | Permite vincular o canal bruto pelo conteúdo integral sem interpretar mensagens nem ler volume arbitrário. |
| Profundidade **64** de contêineres, até **100.000 elementos estruturais por documento/linha** e numérico lexical de até **128 bytes** | Contar cada chave, contêiner e valor escalar como um elemento. Isso restringe amplificação da decodificação, profundidade de pilha e conversões numéricas até no payload desconhecido. São limites de engenharia da Fabrica. |

- Ler em blocos, guardar até uma linha e seu objeto liberável, e manter só estado fixo de protocolo, um snapshot e hashes incrementais. Aplicar profundidade e complexidade antes de materializar a estrutura. Usar UTF-8 estrito, rejeitar JSON fora da gramática, chaves duplicadas em qualquer nível, números não finitos e tipos incoerentes. Valores de contador inválidos mas JSON estruturalmente válido afetam o contador. Uma linha vazia, fora do tamanho permitido, com tipo raiz incorreto ou sem LF no final impede verificar conclusão do stream.
- Se o limite de eventos, linha ou estrutura for ultrapassado dentro do orçamento de bytes, interromper interpretação, terminar o hash dentro do teto e registrar `stream_limit` com medição indisponível. Ultrapassar o teto de bytes impede identidade integral. Não publicar sidecar nesses casos, emitir V1 de falha conforme a matriz e diagnóstico fechado. Não ler além do teto, exceto uma sonda limitada de um byte para distinguir fronteira exata de excesso. Recibo acima do limite ou inválido não fornece identidade suficiente para publicar consumo.
- Exigir tentativa fechada, raiz confiável e sem escritores concorrentes. Fixar ancestrais e diretório por descritores, recusar links, tipos especiais e hardlinks de entrada. Conferir tipo regular antes de abrir para leitura e não bloquear em FIFO. Usar nomes relativos ao diretório fixado e verificar identidade, tamanho, tempos de modificação e troca ou criação de entradas até a publicação. Hashes vinculam os bytes observados e não autenticam o autor. Alteração detectada aborta com código 1 e sem nova publicação. A garantia pressupõe custódia do diretório. Ameaça de escritor malicioso com o mesmo UID fora dessa custódia não é coberta.
- Com recibo validado e identidade integral dos artefatos presentes, gerar sidecar até quando medição for indisponível. Na falta de recibo válido, emitir falha V1 e omitir sidecar por falta de vínculo. Uma ausência admissível de arquivo anterior ao spawn ou de captura perdida é registrada como nulo. Ausência contraditória com captura completa impede sucesso.
- Produzir sidecar em temporário exclusivo e 0600 no diretório fixado. Sincronizar antes de publicar atomicamente sem substituição. Se existir destino regular e seguro com bytes canônicos iguais, reutilizar sem escrever ou duplicar. Se divergir, for link, houver falha de gravação/publicação ou origem mudar, falhar com código 1, sem stdout de sucesso de entrega e preservando registros anteriores e brutos. Temporário incompleto nunca vira registro oficial. Se a falha vier após publicação íntegra, preservar o destino e exigir reconferência no reprocessamento. Nunca sobrescrever ou apagar evidências para resolver a divergência.

**Decisões:** sidecar complementar, uso cumulativo e causas reservadas conforme recomendações da triagem. Limites são ajustáveis em revisão da SPEC com evidência de volume da CLI. Custódia manual e prova real de isolamento permanecem requisitos do ambiente, sem liberação decorrente deste normalizador.

**Fontes da documentação**

- Codex CLI 0.172.0. [Tipos JSONL](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/exec/src/exec_events.rs) · [emissão e totais](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/exec/src/event_processor_with_jsonl_output.rs) · [loop do exec](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/exec/src/lib.rs) · [mapeamento Responses](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/codex-api/src/sse/responses.rs) · [testes upstream](https://github.com/openai/codex/blob/3d86e43b075adeba2193ec5c22ac92f55afd82e6/codex-rs/exec/tests/event_processor_with_json_output.rs).
- [Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching) e [contagem](https://developers.openai.com/api/docs/guides/token-counting) são referências sobre a API. Elas não comprovam a semântica observada de uma execução assinada da CLI.
- [SPEC-251](SPEC-251.md) · [ADR 0023](../docs/adr/0023-observacao-do-executor-codex.md) · [Execution Result V1](../docs/propostas/fabrica-codex-evolution/docs/09-resultado-tecnico.md) · [#253](https://github.com/ftenorio99/fabrica/issues/253). A investigação P03 está na auditoria local do backlog.
- gh 2.105.0. Validar comandos de publicação com `gh issue create --help` e `gh issue view --help`.

**ADR:** [0025](../docs/adr/0025-uso-codex-em-registro-complementar.md), aceito no portão da SPEC. O número 0024 pertence à SPEC-254.

### Esclarecimentos do portão de aprovação

- **R01 — limites.** Se exceder linha, contagem de eventos, profundidade, complexidade ou limite lexical e ainda for possível obter as identidades integrais dentro dos tetos físicos, publicar Usage Record v1 com `unavailable` e `stream_limit`. Se qualquer teto físico impedir o hash integral, omitir o sidecar. Não publicar hash de prefixo. Testar os dois grupos sem mudar a matriz técnica.
- **R02 — cobertura.** `complete` descreve a completude dos contadores reportados no snapshot atribuível. Não demonstra consumo integral do provedor, faturamento, cota de assinatura nem ausência de retries internos. Se a CLI reportar, por exemplo, cache maior que entrada ou raciocínio maior que saída sem semântica de provedor comprovada, preservar os inteiros reportados no próprio campo, sem ajustar, somar, subtrair ou derivar totais e taxas. Valores fora da faixa ou do tipo do contador mantêm `null` e sua causa própria.
- **R03 — custódia.** Os hashes vinculam os bytes lidos e não autenticam o produtor. `--protocol` seleciona o perfil e não atesta a versão da CLI. A identidade confiável da tentativa, o diretório fechado e a proveniência da versão dependem da custódia do operador e do chamador confiável. A entrega dispensa assinatura, certificação ou infraestrutura adicional.
- **R04 — idempotência.** Instalar o sidecar e emitir V1 em stdout são operações distintas, sem transação atômica conjunta. Testar interrupção após publicação íntegra e antes da emissão. Reprocessar os mesmos artefatos reutiliza os bytes equivalentes sem regravar o sidecar e emite o mesmo V1. A presença do sidecar não comprova sucesso técnico ou avanço. Em divergência, preservar o destino anterior.

## Testes

- Fixtures determinísticas com perfis verificados na fonte upstream e goldens V1 e Usage Record. Separar testes da tabela de decisão, validação/incremento de fluxo e segurança física dos artefatos.
- Exercitar limites com fixtures reduzidas sob controle, incluindo contagem exata e excesso de um. Incluir pelo menos um caso de fluxo grande para mostrar que memória não cresce com número de linhas. Sincronizar substituições e publicação concorrente por barreiras, sem sleeps como evidência.
- Rodar suíte Codex, `scripts/test-claude-result.sh`, `scripts/test-stage-model.sh`, `scripts/test-harness.sh`, regressões de isolamento e suíte combinada do CI. Gerar pacote offline e provar bloqueio do executor empacotado. Reaproveitar evidências no mesmo SHA, ambiente e entradas.
- Fixture demonstra projeção, classificação e ausência de efeitos. Inspeção versionada comprova tipos, ordem emitida e origem dos contadores no código. Aceite com provedor, presença real de campos, modelo efetivo e contenção continuam em B2.5 e exigem autorização própria.

## Passos de produção

nenhum

## Riscos e dúvidas

- Aprovar reserva de causas não comprováveis pela SPEC-251, cobertura independente e limites iniciais. Caso a confirmação causal seja exigida, será preciso evidência adicional aprovada.
- Aprovar vínculo por hashes de conteúdo completo e política de omissão do sidecar quando esse vínculo não for possível. Limites conservadores podem descartar medição útil em logs legítimos muito grandes.
- No protocolo atual, zeros de detalhe e modelo efetivo podem continuar desconhecidos. B2.5 poderá fortalecer a evidência sem alterar V1. Apresentação e agregação ficam na #253.

## Histórico

- 2026-11-28. Criação após aprovação arquitetural de B2.4 e P03 e triagem da issue #256.
- 2026-11-28. Aprovação humana de `feb1376` com R01 a R04. CA1 a CA7 e as 13 regras permanecem inalterados.
