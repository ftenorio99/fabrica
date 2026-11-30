# SPEC-253: diagnóstico de consumo, duração e cobertura por etapa, runtime e modelo

**Issue:** #253 · **PRD:** F9 (diagnóstico com as fontes atuais) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G

**Status:** aprovada · **Atualizada em:** 2026-11-29

## Contexto

A baseline é a main `1bcd9775f8b8182c9723665f30a0eeec6b1aeace`, Fábrica 0.68.0. O `/fabrica:metricas` já coleta comentários e eventos do GitHub para as issues entregues, mas perde as medidas válidas de uma issue quando um comentário obrigatório não tem linha de custo ou uma linha indica `tokens=nao-medido` ou `parcial=sim`. A [#253](https://github.com/ftenorio99/fabrica/issues/253) pede uma baseline para identificar onde se gasta tempo e tokens e onde falta medição. A [lição da #254](https://github.com/ftenorio99/fabrica/issues/253#issuecomment-7255896617) registra um início de revisão substituído pela hora da coleta, gerando um segundo espúrio de duração.

## Objetivo

O `/fabrica:metricas` apresenta o consumo conhecido, o total verificável e a cobertura por projeto, issue, etapa, runtime e modelo, com duração, tentativas e correções rastreáveis às respectivas fontes.

## Comportamento esperado

- A consulta continua somente leitura. A seleção padrão continua por data de fechamento das issues entregues. Para diagnosticar uma issue aberta, rodar o mesmo agregador sobre um conjunto local explicitamente identificado como fotografia incompleta.
- Cada execução identificável aparece uma vez. Uma tentativa inválida pode consumir tokens e tempo. Uma nova tentativa da mesma rodada aparece separadamente. Contar correções só a partir dos fatos confirmados pela coordenação.
- Preservar números válidos de fontes parciais com a cobertura correspondente. Exibir `null` no JSON e “não medido” para grandezas ausentes na projeção textual. Exibir “não informado” para identidades desconhecidas. Zero medido fica visível.
- Apresentar resultados reproduzíveis com as mesmas entradas, inclusive sinalizando cortes de coleta, dados incompatíveis, cobertura desigual e comparações que não podem ser feitas.

## Telas

nenhuma (Interface: não)

## Diagnóstico e inventário na baseline

| Fonte | Medida ou interface existente | Alcance e lacunas |
|---|---|---|
| [`skills/metricas/SKILL.md`](../skills/metricas/SKILL.md) | Coleta issues entregues, timeline, comentários da issue e do PR entregue e indicadores pós-merge. Compara períodos fechados inclusivos. | Limite de busca e falhas de coleta podem retirar issues. O relatório agrupa por issue, repositório e marco, sem compor medidas por etapa, runtime ou modelo. |
| [`skills/metricas/costs.py`](../skills/metricas/costs.py) | Lê lista ou páginas de comentários. Exige linha da etapa nos comentários de triagem e spec na issue e de revisão no PR. Soma os quatro contadores e os intervalos, com retorno `medida`, `tokens`, `trabalho_min`. | A linha de implementação pode vir junto com a de revisão, mas sua ausência não derruba `medida` por si só. Uma linha sem tokens ou parcial invalida também o trabalho. Não deduplica e converte intervalos invertidos em zero. |
| [`scripts/stage-usage.py`](../scripts/stage-usage.py) | Lê os JSONL da sessão Claude Code e dos subagentes. Soma por `message.id`, com fallback para `requestId` e `uuid`. Espera o log principal atualizar, com prazo padrão de 30 s. O início efetivo pode recuar até 30 min, salvo `--exact`. | A janela pode incluir subagentes e trabalho fora do início inicialmente registrado. O script termina a janela de consumo no instante da chamada, antes da publicação. O prazo vencido emite `parcial=sim`. Campos ausentes são somados como zero. O marcador perde identidades por mensagem, modelo e runtime e não informa raciocínio, total nativo nem custo monetário. |
| [Marcadores históricos](SPEC-58.md), [parcialidade](SPEC-62.md) e [transição encadeada](SPEC-66.md) | `etapa`, `inicio`, `fim` mais `entrada`, `saida`, `cache_escrita`, `cache_leitura`, ou `tokens=nao-medido`. `parcial=sim` qualifica uma soma disponível. | A triagem e a spec publicam na issue. A implementação publica no escalonamento da issue ou antes da linha de revisão no comentário do PR. O aviso de PR aberto e a lição ficam fora. Uma chamada que para antes de comentar pode desaparecer do histórico. |
| [`skills/metricas/durations.py`](../skills/metricas/durations.py) | Tempos da issue em minutos a partir de abertura, fechamento, labels e reaberturas. Desconta intervalos fechados e une os portões de espera sobrepostos. | Tempo “com o agente” inclui fila. A skill hoje subtrai trabalho desse valor e limita o negativo a zero. A timeline não identifica tempo de processo ou espera por etapa sem instrumentação adicional. |
| [Resultado Claude e Execution Result V1](../docs/propostas/fabrica-codex-evolution/docs/09-resultado-tecnico.md) | `scripts/claude-result.py` lê a resposta nativa de `claude -p` e projeta o resultado técnico e, quando válido, `metadata.duration_ms`. A seleção de `--model` fica em `stage-model.sh`. | V1 não leva consumo, identidade da tentativa, custo nem modelo. Para ligar o resultado a uma tentativa, é preciso o vínculo do chamador. O JSON nativo pode preservar métricas com escopo próprio. A fixture da [statusline](../scripts/test-statusline.sh) inclui `cost.total_cost_usd` no JSON de sessão. A [statusline em produção](../scripts/statusline.sh) omite esse valor. |
| [Usage Record v1](SPEC-256.md), [ADR 0025](../docs/adr/0025-uso-codex-em-registro-complementar.md) e [normalizador](../codex/normalize-result.py) | Sidecar fechado por tentativa com `run_id`, hashes, duração do recibo, perfil, estados e cobertura de cinco contadores do snapshot acumulado de `turn.completed`. A cobertura independe do status de Execution Result V1. | É local e precisa de vínculo de projeto. O perfil `codex-exec-0.172.0` deixa os dois modelos nulos, não registra carimbos de início/fim, total nativo nem custo. A duração do V1 Codex e do Usage Record provém do mesmo recibo. |
| [Review Result](SPEC-134.md) e [interface `stats`](../scripts/review-result.py) | `stats` recebe `--inicio`, `--fim`, `--coleta` e o par `--tokens` / `--fonte-tokens`. Projeta duração, valor/fonte de tokens, escopo, evidências e chamadas do julgador quando recebe histórico. O envelope distingue série, rodada, tentativa e estado. | Tokens são fornecidos pelo chamador. A contagem de chamadas vale para o histórico fornecido da rodada. `stats` sozinho não prova correções, consumo do coordenador ou completude do histórico. Na baseline, a skill de revisão ainda não usa esse núcleo. |
| Relatos de harness | Valores explícitos de execução, ferramenta ou subagente atribuídos pelo operador à ocorrência correspondente. | Evidência histórica de escopo limitado. Ausência de semântica comprovada impede a projeção no total de tokens de uma etapa. |

O manual de métricas descreve o GitHub Actions como sem medição, enquanto o [ADR 0015](../docs/adr/0015-dispatcher-no-github-actions.md) prevê leitura do log da sessão do runner. A medição é condicional à presença do log e do marcador, inclusive em CI. A inspeção da baseline não mede a frequência dessa disponibilidade.

### Matriz de cobertura possível na baseline

A matriz descreve as capacidades das fontes e suas condições. A frequência efetiva exige dados de execução.

| Runtime e caminho | Triagem | Spec | Implementar | Revisar | Identidade observável |
|---|---|---|---|---|---|
| Claude Code na sessão | Linha na issue | Linha na issue | Linha no escalonamento ou no PR encadeado | Linha no PR | Quatro contadores e janela se houver log atribuível. Linhas antigas omitem runtime e modelo. A janela com subagentes pode incluir mais de um modelo. |
| Claude Code `-p` local ou Actions | Linha na issue, condicional | Linha na issue, condicional | Linha no escalonamento ou no PR, condicional | Linha no PR, condicional | O coletor de linha exige log aproveitável. V1 ou resultado nativo com vínculo podem dar duração de processo. Seleção de modelo só prova configuração. |
| Codex em modo assistido | Marcador legado pode declarar tokens indisponíveis | Idem | Idem | Idem | Hora registrada manualmente e relatos nativos podem documentar uma janela ou sessão. A baseline carece de importador automático de uso por etapa nesse modo. |
| Codex no perfil da SPEC-256, a partir de artefato existente | Sidecar local | Sidecar local | Sidecar local | Sidecar local | Cinco contadores e duração condicionalmente disponíveis. Runtime observado no recibo validado, modelos nulos. A leitura de artefato existente independe de habilitar o executor. |
| OpenCode ou Antigravity na sessão | Tempo se registrado com início real | Idem | Idem | Idem | O produtor de custo procura log Claude. Marcadores sem telemetria nativa mantêm tokens, runtime e modelo desconhecidos onde faltarem fontes. |
| Runtime desconhecido em registros antigos | Linha ou lacuna | Linha, lacuna ou atalho | Linha ou lacuna | Linha ou lacuna | Agrupar identidades ausentes como “não informado”. O conjunto dos quatro contadores legados fica na semântica do marcador histórico, sem atribuir a execução a um runtime. |

As estatísticas do Review Result acrescentam uma fonte de revisão, com o escopo e a disponibilidade informados no envelope e na coordenação. A etapa completa inclui o coordenador e pode incluir julgador, verificador e espera de CI. A presença de estatísticas de um componente não mede os outros.

## Desenho técnico

### Entrada e saída

Reaproveitar o carregamento de comentários e a timeline existentes (**recomendação da triagem**). Manter a invocação histórica de `costs.py <comentários-issue> <comentários-pr|->`, suas regras e o JSON de três campos para consumidores atuais. O `/fabrica:metricas` passa a usar `python3 skills/metricas/costs.py --diagnostic <coleta.json> [--format json|text]`, com JSON por padrão. Adaptar cada fonte para um conjunto comum de ocorrências e medidas. A decisão de completude e as duas projeções usam esse conjunto. `durations.py` mantém a CLI e seu resultado de timeline. A projeção diagnóstica lida com trabalho e fila usando métricas compatíveis, com as regras abaixo.

O JSON de entrada usa `schema_version: 1` e `issues[]`. Cada issue carrega `project` (`owner/repo` e ID do repositório, se conhecido), `issue`, `pr`, `closed_at`, `workflow` (`regular`, `shortcut`, `in_progress` ou `unknown`), `coverage_basis` (`workflow_history` ou `explicit_inventory`), `collection` (estado por fonte, seleção, cortes e falhas), `issue_comments` e `pr_comments` (lista simples ou paginada), `timeline_metrics` (a saída existente ou `null`) e `artifacts[]` (opcional, entradas locais associadas explicitamente pelo operador). Quando houver inventário explícito, `expected_occurrences[]` identifica as ocorrências esperadas e sinaliza se o inventário é exaustivo para o escopo declarado. Cada artefato traz `kind`, `ref` sanitizada, `payload` e o vínculo da tentativa e do escopo. O adaptador confere a concordância dos campos presentes no próprio artefato. A entrada pode carregar exceções de qualidade por referência exata de origem, campo e motivo, fornecidas pelo operador. As duas datas de cada período são inclusivas em UTC e se referem ao fechamento. Sem período, o modo local analisa as issues fornecidas e mantém as abertas.

Os tipos de artefato são `execution_result_v1`, `usage_record_v1`, `claude_measurement`, `review_stats`, `harness_report`, `session_snapshot` e `cost_evidence`. As duas primeiras entradas carregam os objetos V1. A medição Claude é uma projeção de campos métricos da fonte nativa e sua identificação, sem saída textual de execução. `review_stats` carrega a saída de `stats` e o vínculo da coordenação. Um relato carrega nome nativo, valor, unidade e escopo. O snapshot local carrega contadores cumulativos no escopo de sessão e usa a identidade de coleta definida em R03. Evidência de custo carrega categoria, valor, moeda, referência de origem e, quando calculada, a referência da tabela usada. A coleta declara `complete`, `partial` ou `unavailable` por fonte. A leitura de artefatos locais requer custódia confiável e associação explícita. O agregador lê o conjunto fornecido, sem abrir caminhos nem buscar URLs indicados pelo conteúdo.

O JSON de saída usa `schema_version: 1`, `issues[]`, `groups[]`, `comparisons[]` e `diagnostics[]`. Inclui inventário de etapas, ocorrências e lacunas, amostra e cobertura por fonte, grupo e contador, e as medidas normalizadas que sustentam cada agregado. A projeção textual usa esses resultados. Ordem estável por período, projeto, issue e etapa na ordem do fluxo, depois por chave da ocorrência e da série. Serializar em UTF-8 com chaves em ordem estável e LF final. Tempo em milissegundos inteiros até a apresentação, custo em decimal exato, datas de coleta fornecidas na entrada. A mesma entrada, inclusive com páginas ou artefatos permutados, produz os mesmos bytes. Um arquivo malformado recebe diagnóstico fechado. Erro estrutural no conjunto inteiro tem código de saída não zero. Um registro opcional inválido ou uma fonte não coletada aparece entre as lacunas com código fechado, preservando as outras fontes.

### R01 — Limites de entrada e de cálculo

Os limites abaixo valem para `--diagnostic`. A invocação legada conserva suas regras de leitura. Todos os máximos são inclusivos. Contar entradas antes de deduplicar, inclusive registros repetidos, listas paginadas e campos desconhecidos.

| Limite | Regra |
|---|---|
| JSON | 32 MiB, incluindo espaços. Ler em UTF-8 estrito e detectar o primeiro byte excedente. |
| Profundidade e elementos | 48 níveis de objetos e arrays, com a raiz no nível 1. Até 250.000 elementos estruturais. Contar cada contêiner, chave e escalar, incluindo `null`. Aplicar antes de materializar a estrutura completa. |
| Issues | Até 1.000 registros no conjunto. |
| Comentários | Até 2.000 por issue, somando issue e PR, e 20.000 no conjunto. Achatar páginas para contar. |
| Artefatos | Até 200 por issue e 5.000 no conjunto. O teto de elementos também cobre inventários, páginas e exceções de qualidade. |
| Chaves, referências e textos | Até 128 escalares Unicode por chave, 256 por referência ou identificador e 4.096 por outro texto. A exceção é `body` de comentário, até 65.536 escalares Unicode. Contar após desserializar escapes. Validar referências pelo tipo de origem. O limite de bytes continua valendo para o conjunto todo. |
| Valores individuais | Lexema numérico JSON de até 64 bytes. IDs positivos e contadores, quantidades e durações em ms não negativos, até `2^63−1`, respeitando também as faixas mais estreitas de cada fonte. A tentativa 0 só vale quando o contrato de origem a permite. Valores monetários em string decimal exata, sem expoente, de 0 a `999999999999.999999999`, até 9 casas fracionárias. |
| Valores agregados | Mesmo limite superior para somas de contadores, quantidades e tempos, e para somas monetárias na mesma unidade, moeda e categoria. Deltas comparativos podem ser negativos, com o mesmo limite em módulo. Calcular com precisão exata e conferir o resultado matemático. Medianas de inteiros podem terminar em `.5`. Taxas são razões exatas até a projeção, com arredondamento a seis casas pelo critério de empate para o par. Denominador zero produz `null`. |

- UTF-8 inválido, ponto de código substituto isolado, JSON malformado, chaves duplicadas em qualquer objeto (inclusive após decodificar escapes), `NaN`, `Infinity`, `-Infinity` e violações dos limites estruturais rejeitam o conjunto inteiro. Emitir código de saída 2, stdout vazio e somente códigos fixos em stderr. Havendo vários erros, usar a prioridade fixa `input_bytes`, `invalid_utf8`, `invalid_json`, `duplicate_key`, `nonfinite_number`, `input_depth`, `input_elements`, `input_count`, `input_text`, `input_number_length`, `invalid_envelope`, considerando os erros encontrados dentro dos limites de leitura. A inspeção pode encerrar na primeira violação física que impeça examinar o restante. Não aproveitar prefixos de uma coleta rejeitada como se fossem o universo.
- Tipos e valores por campo são verificados após a validação estrutural. Booleano, fração, número com expoente em campo inteiro, negativo ou valor fora da faixa invalidam o campo. Uma métrica inválida fica nula com motivo; se o erro tornar inválida a identidade obrigatória ou um objeto V1, descartar o registro afetado, preservar a lacuna no inventário e manter as demais fontes. A falta de identidade no próprio envelope do conjunto é `invalid_envelope`. Preservar os estados de campo válidos já codificados no Usage Record v1.
- Se um resultado de soma ou delta passar do limite, emitir `aggregate_out_of_range` para a grandeza e coorte, com o resultado excedente nulo, sem truncamento, saturação ou escolha de subconjunto. Quando a soma exceder, `known_sum` e `total` ficam nulos. Preservar a cobertura dos valores individuais e as outras medidas. O estado de cobertura continua a descrever o conjunto de entradas, e a projeção sinaliza que o agregado ficou indisponível por limite.
- Diagnósticos usam códigos fechados, enum de fonte/campo e localizador gerado ou validado para a origem. Não reproduzir valores recusados, chaves arbitrárias, mensagens de exceção, texto de comentários, caminhos, URLs ou segredos. O único arquivo aberto pelo diagnóstico é o conjunto indicado explicitamente na CLI. Referências da entrada são identificadores, sem resolução de arquivos ou URLs. Para entradas aceitas, ordenar também as lacunas e os diagnósticos pelo mesmo critério estável da saída, sem depender da posição original das páginas ou dos artefatos.

### Contrato de dados diagnóstico

Este contrato pertence à projeção de métricas da #253. O `schema_version` da projeção é independente dos contratos de execução, uso e revisão.

| Campo lógico | Forma e regra |
|---|---|
| `project`, `issue`, `stage` | Repositório com ID estável se disponível e slug para apresentação, issue inteira positiva, etapa do fluxo. Vincular o PR pela regra em [estados.md](../skills/status/estados.md). `lancamento` tem fluxo próprio e fica fora da cobertura do fluxo regular. |
| `occurrence_id`, `execution_id`, `run_id`, `round`, `attempt` | `occurrence_id` identifica o item no relatório. `execution_id` identifica a execução quando a fonte faz a ligação. `run_id` é o ID nativo quando disponível. Rodada e tentativa são inteiros ou `null`, com a origem preservada. No Review Result, a tentativa 0 de registro mínimo preserva sua identidade de ocorrência, incluindo `ocorrencia.fonte/id`; não equivale à primeira tentativa numerada. |
| `runtime.configured/observed`, `model.configured/observed` | Cada campo é `{value, source}`, aceitando `null` no valor e na fonte quando ausentes. Configuração contemporânea pode preencher somente `configured`. Evidência nativa tipada, recibo validado ou atestação da coordenação que tenha observado o fato podem preencher `observed`. Configuração atual, label, apelido e texto livre de reroute ficam fora da atribuição. Se uma janela agrega modelos distintos comprovados sem distribuição por modelo, `model.observed.value` fica nulo com motivo `mixed_models`. |
| `profile`, `workload` | Perfil de coleta, versão atestada do runtime, modo e esforço quando conhecidos. Para comparação, `workload` contém versão da Fábrica, identidade exata da spec/base/head e escopo ou chave de carga equivalente informada pelo operador, quando disponíveis. Perfis descrevem fatos da execução. |
| `scope`, `technical_status`, `review_status` | Escopo de cada medida, por exemplo `stage_window`, `process`, `primary_thread_snapshot`, `review_judge`, `session` ou `issue_timeline`. Status técnico e validade da revisão são independentes e podem ser nulos. O sucesso ou a validade não determina cobertura. |
| `time` | Início, fim e coleta UTC independentes. Cada duração carrega valor em ms, escopo, fonte e cobertura. Manter execução observada, espera observada e janela legado como medidas distintas. Duração direta do processo pode existir sem início ou fim absolutos. |
| `tokens` | Contadores `input`, `cached_input`, `cache_write`, `output`, `reasoning`, `reported_total`, cada um com valor inteiro não negativo até `2^63−1` ou `null`, semântica, escopo, fonte, estado de campo e cobertura. `reported_total` exige um total explícito da fonte. Um total derivado justificável é uma série separada, como `legacy_token_sum`. Um relato opaco usa o nome nativo como série própria. |
| `costs` | Lista de medidas `{kind, amount, currency, scope, source, coverage}`. Categorias `runtime_estimate`, `calculated_estimate`, `verified_charge` ou `unknown`. Valor decimal em string ou `null`, com moeda identificada. Estimativa calculada requer tabela explícita, versionada e datada, sem fetch ou cálculo automático nesta entrega. Cobrança comprovada exige comprovante atribuível à execução. A unidade monetária ou a presença de um valor estimado não provam cobrança nem consumo de cota. |
| `review` | Série, rodada, tentativa, ocorrência, `counts_as_correction` trivalente e, quando fornecidos, escopo e contagens estruturadas. A identidade e o booleano de correção precisam de evidência da coordenação validada. Ferramentas, chamadas do julgador e correções têm unidades distintas. |
| `source` e `diagnostics` | Para cada fato, tipo e referência sanitizada, versão, escopo e estado de validação. Referências possíveis incluem IDs de comentário, hash de artefato permitido ou ID seguro de ocorrência. Aceitar apenas campos estruturados. O relatório não emite conteúdo de prompts, logs brutos, mensagens, paths absolutos ou segredos. Hash identifica bytes em custódia, sem atestar autoria. |

### Regras por fonte

1. **Marcadores.** Ler os formatos históricos sem migração, segundo R02. Aplicar os contextos da SPEC-58 e contabilizar `implementar` e `revisar` em separado no comentário encadeado. Também considerar os comentários de ação externa que as skills usam na baseline. Marcadores copiados em texto, citações ou cercas de código ficam fora do diagnóstico.
2. **Claude legado e nativo.** Preservar a soma convencional de entrada, saída e caches dos quatro campos na série semântica histórica `legacy_token_sum`. Campos positivos atribuíveis e sem sinal de parcialidade são completos para o campo no escopo do marcador. `parcial=sim` garante no máximo cobertura parcial para seus valores. Um zero legado pode ser um campo ausente preenchido pelo coletor. Manter o zero literal para auditoria e projetar o contador como `null` com motivo `ambiguous_default`, salvo fonte capaz de atestar a presença original ou que o zero foi medido. No diagnóstico, a soma convencional usa os contadores atribuíveis, com cobertura parcial se algum faltar e valor nulo se nenhum estiver disponível. Uma linha `tokens=nao-medido` deixa os tokens indisponíveis e pode conservar duração com proveniência válida. Campos nativos retidos no resultado Claude só entram com vínculo à tentativa e semântica comprovada. Mapear `total_cost_usd` de uma fonte nativa conhecida para estimativa reportada, mantendo o escopo original. Para a taxa de leitura de cache, usar `leitura / (entrada_sem_cache + escrita_cache + leitura)` apenas para fontes que comprovem as três partes disjuntas, completas e com denominador positivo. A taxa histórica, quando as partes são válidas pela convenção do produtor, fica rotulada como taxa do marcador. Taxa de grupo é razão entre as somas da mesma coorte completa.
3. **Usage Record v1.** Importar apenas sidecars existentes do contrato com proveniência e vínculo confiáveis. Preservar `measurement`, `field_state`, `counter_coverage` e razões. No perfil atual, `input_tokens` e `output_tokens` são totais reportados dos respectivos campos. Cache de leitura pode integrar entrada, e raciocínio pode integrar saída, conforme a fonte. Escrita de cache depende do provedor. O adaptador mantém valores reportados inclusive quando um detalhe supera o suposto pai. O total global e a taxa ficam indisponíveis para esse perfil, conforme R02 da SPEC-256. Manter zeros ambíguos nulos. Um contador completo em registro parcial continua completo para aquele snapshot. Os IDs e hashes identificam snapshots, que nunca são acumulados pela leitura do JSONL no agregador.
4. **Execution Result V1 e Review Result.** Consumir V1 técnico vinculado para status e duração. Tratar duração do sidecar e do V1 Codex com o mesmo recibo como uma medida. Importar Review Result via projeção sanitizada de `stats` e os mínimos de identidade da tentativa, com a proveniência da coordenação. `tokens.valor` sem fonte e escopo verificáveis aparece como relato ou fica indisponível. `chamadas_julgador` agrega por série/rodada, mesmo se várias projeções da mesma rodada o repetirem. A cobertura é do histórico fornecido. `counts_as_correction` usa a classificação confirmada para cada transição de candidato, contabilizada uma vez. A rodada inicial, nova tentativa no mesmo candidato e rodadas só de CI com o mesmo head/spec e merges limpos classificados pela coordenação não acrescentam correção. Com cobertura insuficiente da série, o total de correções fica nulo e a contagem observada permanece.
5. **Tempo.** Preservar duração direta válida, inclusive zero comprovado. Derivar `fim − início` só com extremos conhecidos, comparáveis e da mesma ocorrência e escopo. Igualdade no relógio com precisão suficiente dá zero, e resolução insuficiente de uma janela legada é registrada como tal. Datas inválidas, inversão ou coletores que preencheram o início com a hora da coleta deixam duração de execução nula. Uma janela histórica com extremos válidos e sem evidência adicional fica rotulada como janela declarada, com a limitação do relógio original. No exemplo documentado da #254, manter coleta e fim separáveis e aplicar a exceção por referência de origem. Evitar heurísticas por limite de segundos. Preservar espera da timeline da issue. Espera por etapa só entra com o intervalo observado e atribuído. Só derivar fila como residual quando o trabalho cobrir todo o intervalo “com o agente” em escopos compatíveis, com união de intervalos para evitar sobreposição e unidades compatíveis. Residual negativo, sobreposição não resolvida ou ausência de intervalos deixa fila nula e registra o motivo.

### R02 — Consumidores e compatibilidade dos marcadores

| Consumidor ou produtor na baseline | Leitura estática dos cinco campos |
|---|---|
| [`costs.py`](../skills/metricas/costs.py) e a [skill de métricas](../skills/metricas/SKILL.md) | O parser divide a linha em pares e ignora `runtime=`, `modelo=` e `coleta=` no cálculo legado. `inicio=desconhecido` e `fim=desconhecido` são incompatíveis com a conversão ISO quando a linha tem contadores. O erro faz `medida=false` e anula ambos os totais da CLI. Com `tokens=nao-medido`, a CLI pula a conversão e já retorna indisponibilidade. |
| [Regra comum](../skills/etapas/regras.md) e chamadas em [triagem](../skills/triagem/SKILL.md), [spec](../skills/spec/SKILL.md), [implementar](../skills/implementar/SKILL.md), [revisar](../skills/revisar/SKILL.md) e [lancamento](../skills/lancamento/SKILL.md) | Acrescentam a saída do produtor ao comentário. O encadeamento de implementação e revisão também usa `fim` em UTC como o próximo `--since` e como referência dos pedidos lidos. Nesse caminho, `fim=desconhecido` é incompatível. `coleta=` no rodapé não altera a âncora `Pedidos lidos até`. |
| [`stage-usage.py`](../scripts/stage-usage.py) | Produz o rodapé e reconhece chamadas anteriores pelo nome do script no log do Claude. Requer `--since` e não aceita flags para os campos novos. A falha de interpretação de `--since` deixa tokens indisponíveis e mantém o texto recebido em `inicio`. Isso não torna `desconhecido` um valor contratual para chamadores legados. |
| [Estado](../scripts/issue-state.py), [status](../skills/status/SKILL.md) e [filtro do dispatcher](../templates/workflows/agente.yml) | Usam o marcador de abertura do comentário ou a âncora de pedidos. Os campos do rodapé ficam fora da decisão. A [renderização da revisão](../scripts/test-review-result.sh) testa que texto copiado não forja marcadores. Esse teste não lê métricas. |
| [`test-stage-usage.sh`](../scripts/test-stage-usage.sh), [`test-costs.sh`](../scripts/test-costs.sh), [`test-issue-state.sh`](../scripts/test-issue-state.sh) e [inventário Codex](../codex/resources.json) | O primeiro fixa o formato exato do produtor em fixtures. O segundo fixa o JSON legado. O terceiro verifica que o rodapé não muda estado. O inventário inclui o produtor e os leitores por caminho, sem interpretar os campos das linhas. OpenCode e Antigravity consomem as mesmas skills pelo caminho de sessão. |

**Extensão compatível.** Preservar `stage-usage.py --stage <etapa> --since <UTC> [--exact]` e a saída padrão byte a byte para as mesmas entradas e relógio. No diagnóstico, aceitar opcionalmente `runtime=`, `modelo=` e `coleta=` numa linha histórica com extremos UTC. Os dois identificadores são observados e exigem fonte comprovável. A chamada legada segue emitindo o formato atual, sem anexar campos automaticamente. `coleta` é independente e nunca preenche `inicio` ou `fim`.

Para representar extremos desconhecidos, usar o rodapé opt-in `<!-- fabrica:medicao-v1 etapa=… inicio=desconhecido fim=desconhecido coleta=… tokens=nao-medido -->`. Ele usa os mesmos campos aditivos, aceita UTC ou `desconhecido` em cada extremo e tem leitura exclusiva do diagnóstico. A chamada `stage-usage.py --stage <etapa> --diagnostic-marker [--since <UTC|desconhecido>] [--until <UTC|desconhecido>]` emite somente esse rodapé. Nesse modo, `coleta` registra a observação do coletor, um extremo ausente ou informado como `desconhecido` permanece desconhecido, e um fim conhecido exige `--until` explícito. Sem janela atribuível, a fonte não atribui tokens por relógio. Em um comentário existente, uma linha histórica continua intacta. Novo rodapé pode complementar uma ocorrência legada somente com associação inequívoca à única linha elegível da mesma etapa no mesmo comentário, ou vínculo explícito na coleta. As duas representações ligadas formam uma ocorrência, e medidas divergentes do mesmo escopo ficam indisponíveis. Se só houver rodapé novo numa etapa esperada, o leitor legado continua a indicar a falta de linha histórica. No diagnóstico, sentinelas encontradas em linhas históricas já existentes são lidas como extremos desconhecidos, sem reescrever registros. Campos duplicados ou tempos malformados no rodapé novo geram diagnóstico fechado, sem substituir medidas atribuíveis de outro rodapé ou artefato.

O rodapé opt-in só vai ao fim do comentário. O marcador de abertura, o formato de `Pedidos lidos até` e a passagem de `fim` da linha histórica no encadeamento continuam no contrato existente. Nenhum chamador da #262 precisa do novo formato. Os dois modos serão exercitados via fixtures e entrada explícita nessa subentrega.

### R03 — Snapshots cumulativos de sessão

Um snapshot descreve contadores acumulados até a observação em um escopo definido. Armazenar o nome nativo de cada contador, a semântica da fonte e a identidade disponível: projeto, fonte/runtime, `session_id` seguro, geração do contador quando conhecida, ID ou sequência atestada do snapshot, escopo, perfil e `observed_at`. O timestamp da amostra é hora de observação. O término da sessão requer evidência separada. O normalizador Codex continua responsável pelo snapshot de uma tentativa no Usage Record v1. Esta regra complementa esse contrato para dados de sessão que o operador já possui.

| Situação | Tratamento |
|---|---|
| Mesmo snapshot duplicado | Colapsar pelo ID comprovado da amostra na sessão e geração, ou pela mesma referência integral de artefato e localizador. Contadores ou proveniências incompatíveis para a mesma amostra geram conflito. Preservar as referências e projetar o valor em conflito como indisponível. Igualdade de números sozinha não prova duplicação. |
| Snapshots sucessivos da mesma sessão | Manter cada observação. Para mostrar o acumulado observado até um corte, usar apenas a última amostra com ordem atestada com `observed_at ≤ corte`, e mostrar a hora real da amostra. Sem amostra elegível ou sem valor para o contador nessa amostra, o acumulado nesse recorte fica nulo. Nunca somar snapshots sucessivos. Um delta por contador só é permitido entre limites confiáveis e compatíveis, ambos conhecidos, com identidade, geração, ordem, semântica e continuidade comprovadas. Um contador ausente em qualquer extremo deixa seu delta nulo. |
| Sessões distintas | Exibir cada sessão separadamente. Para agregar, exigir prova de disjunção das contribuições no escopo consultado, além da semântica compatível e dos limites confiáveis. IDs diferentes, por si, não comprovam disjunção. |
| Identidade ausente ou ordem desconhecida | Preservar relatos isolados e eventual duplicata de origem comprovada. O agregado de sessão e o delta ficam nulos. Não escolher por ordem da lista, hora de importação ou maior valor. Para ordenar amostras, aceitar sequência atestada ou relógio da fonte com ordenação comprovável e sem empate irresolvido. |
| Reinício de contador | Não calcular delta que atravesse um reset, uma mudança de geração ou uma redução do contador. Uma redução sem causa atestada rompe a continuidade. Uma nova geração comprovada pode ter acumulado próprio, sem adição automática à anterior. |
| Sobreposição de sessões ou escopos | Sessão principal, subagente, janela de etapa e snapshot de execução permanecem em séries próprias. Evidência de sobreposição, ou sua ausência de resolução, mantém nula a soma combinada. |
| Limites temporais ausentes ou não confiáveis | Um valor válido continua como observação cumulativa no escopo de origem. O delta de intervalo e a atribuição por etapa ficam nulos. Um delta comprovado continua sendo uma medida do intervalo da sessão. Etapas exigem uma medida separada com vínculo atestado. |

Um snapshot de sessão fica fora do inventário de tentativas de etapa. Identidade, corretude temporal e intervalo são tratados por contador, com diagnóstico estável para lacunas e conflitos. A importação é explícita, por artefato existente fornecido pelo operador.

**Fixture conceitual da #253.** O Codex CLI reportou `event_msg.token_count.info.total_token_usage` observado em **2026-11-29T18:14:08Z**. A projeção mantém o acumulado até esse instante no escopo de sessão. A identificação local da sessão não é publicada. [Relato original na #253](https://github.com/ftenorio99/fabrica/issues/253#issuecomment-7260329123)

| Campo nativo | Valor reportado | Semântica na projeção |
|---|---:|---|
| `total_tokens` | 1.536.929 | Total cumulativo reportado. |
| `input_tokens` | 1.516.218 | Entrada cumulativa segundo a fonte. |
| `cached_input_tokens` | 1.409.024 | Detalhe de entrada em cache. Não adicionar ao total. |
| `output_tokens` | 20.711 | Saída cumulativa segundo a fonte. |
| `reasoning_output_tokens` | 1.787 | Detalhe de raciocínio. Não adicionar ao total. |

Os marcadores históricos observaram **117 s de triagem** e **379 s de spec** até os respectivos pontos de coleta. Os valores de tokens por etapa e o instante de término da sessão ficam nulos. O relatório mantém os dois limites de observação temporal e o snapshot, sem converter a observação em data de encerramento, em soma de etapas ou em cota de assinatura.

### Associação, cobertura e agregação

**Inventário primeiro** (**recomendação da triagem**). Montar as etapas esperadas a partir do fluxo e associar ocorrências antes de ler valores. Em issue entregue pelo fluxo regular, esperar triagem, spec, implementação e revisão. No atalho documentado, spec é inaplicável e fica fora do denominador. Em issue aberta, apurar até o estado observado e mostrar etapas futuras como pendentes, fora da cobertura atual. Em fluxo desconhecido, usar só as etapas e ocorrências evidenciadas e marcar o inventário como aberto. Cada comentário oficial de etapa, tentativa atestada ou ocorrência do inventário explícito gera expectativa de medição. Uma etapa requerida sem nenhuma ocorrência gera uma lacuna, assim como comentário obrigatório sem linha. Um registro de implantação com etapa diferente ou origem incompatível não preenche a lacuna. Coleta de PR não encontrado ou truncada fica marcada. Ocorrências que nunca deixaram rastro podem impedir uma cobertura integral até em issues encerradas.

**Uma identidade, uma contribuição.** Usar `project + runtime + run_id` para o Usage Record v1 e conferir issue e etapa como invariantes. Para revisão, usar projeto, issue, série, rodada e tentativa, com referência de ocorrência para registros mínimos. Para marcadores, usar repositório, issue ou PR, ID do comentário, etapa e posição da linha elegível. Repetições idênticas da mesma linha no mesmo comentário colapsam com diagnóstico de duplicação. Fallback sem ID nativo usa a localização estável na coleta ou o localizador explícito, como confiança limitada. Dois comentários distintos com o mesmo texto podem ser duas execuções. Duas fontes da mesma execução só se unem com ID explícito ou associação verificada pelo inventário. Em conflito de valores ou de identidades no mesmo escopo, preservar referências e contar a ocorrência uma vez com a medida conflitante indisponível. Igualdade de relógio, tokens, head ou rodada não cria vínculo.

Quando a mesma medida tem duas projeções equivalentes, conservar uma contribuição com ambas as referências. Quando um snapshot de julgador pode estar incluído numa janela do coordenador ou de um marcador, manter as medidas em séries de escopo distinto e excluir a adição num suposto total de etapa. Se duas fontes podem medir o mesmo escopo e a ligação não é comprovada, manter ambas como observações com diagnóstico de sobreposição incerta. Um agregado pode usar uma série única com atribuição segura. Um agregado combinado fica nulo até que a atribuição ou a disjunção possa ser provada.

**Contar de forma independente por contador e por tempo** (**recomendação da triagem**). Para cada grandeza e coorte compatível, a unidade primária é a ocorrência esperada. Manter também a cobertura por etapa, em que a etapa é completa quando todas as suas ocorrências esperadas têm a medida completa e o inventário daquele escopo é exaustivo. Uma etapa é parcial se possui algo conhecido e alguma ocorrência ou parte sem cobertura. Sem valor atribuível, é indisponível. Para a cobertura global de tokens do escopo, avaliar o conjunto de contadores aplicáveis ao perfil da fonte. Um campo não produzido nesse perfil aparece como indisponível por capacidade, sem alterar a cobertura declarada dos campos existentes. Para consultas específicas a esse campo, a lacuna aparece no denominador do escopo consultado. Preservar a cobertura do snapshot informada pelo Usage Record v1.

| Saída de cada grandeza | Regra |
|---|---|
| `known_sum` | Soma de valores válidos atribuíveis e disjuntos da mesma série, inclusive parcelas de cobertura parcial, com `partial_contributors` explícito. Sem qualquer valor da série, `null`. Em coortes incompatíveis, mostrar as somas de cada série e deixar nula a soma comum. |
| `total` | Igual à soma conhecida quando existe ao menos uma unidade esperada, todas são completas, a janela de coleta e o inventário fecham o escopo declarado e a série é compatível. Caso contrário, `null`. Um histórico inferido de comentários pode documentar o total das ocorrências observadas quando esse universo está explicitamente delimitado, e deixa o total integral de execução da issue em `null` se não houver inventário exaustivo. O total de um snapshot continua restrito ao snapshot. |
| `coverage` | Inclui `unit` (`occurrence` ou `stage`), `expected`, `complete`, `partial`, `unavailable`, `gaps[]` com referência e motivo e `inventory_complete`. Os três estados somam `expected`. A taxa de cobertura completa é `complete / expected` com inventário fechado e denominador positivo. Para inventário aberto, `expected` representa apenas o mínimo identificável e vem assim rotulado, com taxa nula. Quando o denominador conhecido é zero, taxa e soma são nulas. |
| `measurement` | `complete` para o escopo e perfil quando todo o aplicável foi medido, com denominador fechado. `partial` com pelo menos uma medida conhecida e alguma lacuna de campo, ocorrência ou inventário. `unavailable` sem medida válida. Calcular também para consumidores que filtram por etapa, runtime observado e modelo observado. Atribuições desconhecidas compõem grupos próprios e permanecem no denominador geral. Configurado é uma dimensão distinta, opcional para consulta. |

### Matriz de invariantes

| Invariante | Efeito verificável | Aceite |
|---|---|---|
| Ausência não equivale a zero | Ausência produz `null` e motivo. Zero com evidência é apresentado como zero medido. | CA1, CA2, CA3, CA5, CA12 |
| Uma identidade não contribui duas vezes | Cópias e fontes redundantes conservam uma contribuição. Conflito não escolhe vencedor pela ordem. | CA6, CA13, CA14 |
| Total exige inventário exaustivo | Soma conhecida pode existir com lacunas. `total` exige cobertura completa no escopo declarado e agregado representável. | CA1, CA9, CA12, CA16 |
| Séries incompatíveis não são somadas | Semânticas, unidades ou escopos incompatíveis são projetados em séries próprias. | CA3, CA6, CA8 |
| Snapshot cumulativo não é execução independente | Repetições e amostras sucessivas permanecem observações. Nenhuma vira tentativa nem consumo de etapa. | CA3, CA14 |
| Sobreposição incerta não vira soma integral | O combinado fica nulo. As observações e as razões permanecem disponíveis. | CA6, CA14 |
| Configuração não equivale a observação | Campo observado sem evidência continua nulo mesmo com configuração conhecida. | CA4, CA13 |
| Duração desconhecida não é derivada da coleta | Início ou fim ausente deixa a diferença nula. A coleta mantém campo próprio. | CA5, CA13, CA14 |
| Estimativa não equivale a cobrança | Valores de tipos distintos são rotulados e agregados em séries próprias. | CA8 |
| Tokens não equivalem à cota de assinatura | A saída projeta tokens por semântica e não deriva unidade de cota. | CA3, CA8, CA14 |

**Exemplo.** Com cinco ocorrências exigidas em cinco etapas de um inventário explícito e comparável, três com valores 10, 20 e 30, e duas indisponíveis, a soma conhecida é 60, a cobertura é 3/5 e o total integral é `null`. Uma ocorrência parcialmente medida com valor 7 aumentaria a soma conhecida para 67 e mudaria a cobertura para 3 completas, 1 parcial e 1 indisponível. Se as três medidas fossem de séries incompatíveis, elas seriam exibidas como valores separados, sem soma comum.

Exemplo de um item de agregado para esse primeiro caso:

```json
{
  "series": "legacy_token_sum",
  "scope": "stage_window",
  "unit": "tokens",
  "measurement": "partial",
  "known_sum": 60,
  "total": null,
  "partial_contributors": 0,
  "coverage": {
    "unit": "stage",
    "expected": 5,
    "complete": 3,
    "partial": 0,
    "unavailable": 2,
    "inventory_complete": true,
    "gaps": [
      {"ref": "stage:4", "reason": "missing_record"},
      {"ref": "stage:5", "reason": "unmeasured"}
    ]
  }
}
```

### Caso histórico da #134

Transcrição de relatos do harness fornecidos pelo operador durante a triagem da #253. Tratar cada linha como relato de uma rodada de julgamento, com fonte `harness_report` e escopo `review_judge`. A associação à rodada é a do relato, com runtime/modelo observados e tentativa deixados nulos se a fonte não os identificar.

| Revisão | `subagent_tokens` relatado | Duração relatada (s) | Ferramentas relatadas |
|---|---:|---:|---:|
| 1 | 188.448 | 490 | — |
| 2 | 210.419 | 169 | — |
| 3 | 110.373 | 391 | 35 |
| 4 | 68.427 | 358 | 14 |
| Sessão principal | — | — | — |

O subtotal aritmético da coluna de relatos é **577.667**. Há quatro de quatro valores e durações relatados para as rodadas listadas e duas de quatro contagens de ferramentas. Isso dá cobertura dos relatos identificados, com a semântica de `subagent_tokens` ainda não comprovada. Os contadores canônicos, o consumo da sessão principal e o total integral da issue ficam desconhecidos. Não somar os tempos relatados ao tempo da sessão nem presumir execução serial. As rodadas dirigidas tiveram valores menores nos dois últimos relatos. Escopo e contexto também mudaram, logo a comparação é descritiva e não permite atribuir a redução à orientação da revisão.

### Relatórios e comparabilidade

- **Por issue e etapa:** soma conhecida, total verificável, cobertura e causas por contador e escopo, tempo observado, janelas legadas, espera, tentativas e correções. Separar rodadas confirmadas, tentativas identificadas, ocorrências somente documentais e lacunas no histórico.
- **Por runtime, modelo, etapa, repositório e período:** medidas por semântica de contador, com os grupos sem identidade, estimativas e cobranças em séries separadas por moeda e tipo, e um quadro de disponibilidade dos dados. Manter a timeline e os indicadores pós-merge da skill.
- **Distribuição e evolução:** contar `n` válido, excluído e cobertura, com mínimo, mediana e máximo para séries comparáveis. Usar valores completos no resumo de distribuição e mostrar as medidas parciais em separado. Ordenar as maiores contribuições conhecidas de consumo e duração para orientar a investigação de otimizações, com a cobertura e a amostra visíveis.
- **Dois períodos:** preservar a seleção atual e indicar corte de coleta, amostras vazias, diferença de cobertura e mudanças na composição dos grupos. Mostrar deltas descritivos onde existir a mesma série e ambas as amostras tiverem medidas completas. Exibir comparação de eficiência somente em coortes de mesmo projeto, etapa, escopo da medida, semântica, runtime, modelo observado, versão e perfil de execução, com mesma carga (spec, base, head e escopo, ou equivalência explícita do operador), condições de cache e espera observáveis para a métrica e mesma classe de status. Lacunas em campos requeridos pela comparação, amostras vazias, inventários divergentes ou escopos diferentes produzem `delta: null` com motivos. Grupos com modelo desconhecido continuam visíveis como diagnóstico. Variações controladas de um fator podem ser exibidas lado a lado, com o fator declarado e qualquer inferência causal fora do relatório.

### R04 — Organização e distribuição

| Camada | Responsabilidade e arquivo previsto |
|---|---|
| Interface pública | `skills/metricas/costs.py` despacha o caminho legado e o diagnóstico. O legado mantém seus argumentos, saída e semântica. A skill em `skills/metricas/SKILL.md` coleta as fontes e exibe a projeção gerada pelo comando. |
| Validação e adaptadores | Um módulo privado proposto, `skills/metricas/diagnostic_input.py`, concentra o leitor com limites, validação por fonte e normalização de identidade, semântica e proveniência. Uma função por tipo de fonte entrega observações normalizadas e diagnósticos. A fronteira separa a leitura de dados das regras que somam medidas e permite testar os dois lados por fixtures. |
| Deduplicação, inventário e agregação | Funções distintas no caminho diagnóstico de `costs.py`: primeiro resolver identidade, conflito e escopo, depois construir o inventário e calcular cobertura, soma e total por coorte. A camada recebe dados já validados e não reinterpreta o formato dos artefatos. |
| Comparações e projeções | Funções distintas em `costs.py` comparam as coortes normalizadas e projetam o mesmo resultado para JSON e texto. A formatação não calcula consumo nem cobertura. |
| Tempo e emissão de marcadores | Reutilizar `durations.py` para a timeline e extrair o cálculo de intervalos apenas se necessário. `scripts/stage-usage.py` conserva o padrão legado e oferece a emissão opt-in de R02. |
| Testes e manual | Ampliar `scripts/test-costs.sh`, `scripts/test-durations.sh` e `scripts/test-stage-usage.sh` nos casos afetados. Atualizar `docs/comandos.md` com o significado das projeções e as lacunas. |

| Distribuição | Impacto a verificar quando houver implementação |
|---|---|
| Claude Code | A skill e os arquivos auxiliares ficam na árvore do plugin. Conferir que `costs.py` funciona a partir dessa árvore e que consegue carregar o módulo vizinho, se criado. Um módulo Python privado não vira nova skill. Manifestos e versão seguem a coordenação de release. |
| Codex | [`codex/resources.json`](../codex/resources.json) autoriza arquivos explícitos e referências da skill. Se o módulo privado for criado, coordenar inclusão na lista `files` e nas dependências declaradas da skill ou de seu ponto de entrada, conforme o validador. Exercitar o [empacotador](../codex/build-plugin.py), os testes existentes de inventário e uma fixture que execute as duas interfaces de `costs.py` da árvore gerada. O executor da Fábrica fica fora desse teste. |
| OpenCode | [O adaptador](../opencode/server.ts) resolve a skill e os caminhos auxiliares na raiz do clone. Conferir a resolução a partir da instalação e rodar o comando Python com fixture, sem sessão autenticada. A leitura de logs nativos do OpenCode continua fora da entrega. |
| Antigravity | A conversão de plugin precisa preservar o acesso ao caminho do leitor e de um eventual módulo vizinho. Conferir em árvore instalada ou fixture equivalente de distribuição e rodar o comando Python isoladamente. O registro do revisor e a possibilidade de medição de tokens nativos são independentes. [Guia do Antigravity](../docs/guias/antigravity.md) |

O módulo privado é proposto para separar entradas heterogêneas e limites do núcleo de agregação. Qualquer alteração de inventário, manifesto ou arquivo compartilhado depende de coordenação prévia com o operador. Se o inventário não puder ser coordenado nessa entrega, manter as mesmas fronteiras em funções internas nos arquivos já distribuídos. A implementação deve provar por fixtures que ambos os caminhos da CLI funcionam a partir das árvores distribuídas afetadas. Verificação estrutural de empacotamento não atesta conformidade com sessão real de um runtime.

### R05 — Interface futura para a #262

A #253 tem aceite independente da entrega da #262 e dispõe de marcadores, artefatos explicitamente associados, projeções sanitizadas existentes, relatos de proveniência conhecida e fixtures representativas. A proposta de integração futura é uma entrada local `review_stats` no conjunto diagnóstico, sem alterações nos contratos V1. Quem fornece o artefato associa explicitamente o vínculo e atesta a origem da projeção. Não há busca automática de histórico nem instrumentação na coordenação.

| Parte da proposta | Campos mínimos e regra |
|---|---|
| Identidade e vínculo | Projeto, issue, PR se conhecido, série, rodada, tentativa ou referência opaca de ocorrência para recusa, referência da execução se conhecida, head e identidade da spec quando disponíveis. Conferir concordância com os identificadores do artefato. |
| Escopo e proveniência | Escopo `stage_window`, `review_coordination` ou `review_judge`, referência sanitizada, status técnico e status da revisão, runtime e modelo observados com fontes separadas quando houver. Uma projeção sem escopo verificável não contribui com tokens de etapa. |
| Medição | Saída existente de `stats` com valores atribuíveis e sua fonte. Vincular início, fim, coleta e duração ao escopo apropriado. Esses tempos podem estar ausentes independentemente. |
| Histórico e correções | Indicação de completude do histórico e `conta_como_correcao` confirmado para cada transição quando disponíveis. Sem confirmação, preservar contagens conhecidas e deixar os totais de tentativas, tempo, consumo ou correções nulos para o escopo incompleto. |

A proposta não exige uma implementação na #262. Quando a projeção não existir, o relatório ainda usa as fontes disponíveis e mostra as lacunas. `scripts/review-result.py`, `scripts/test-review-result.sh`, `skills/revisar/`, agentes revisores e ADRs 0024 e 0027 são superfícies fora da propriedade desta entrega.

**Decisões.** Usar arquivos locais e JSON determinístico em vez de banco, dashboard ou coleta permanente. Manter a seleção e os indicadores atuais da skill e inserir as projeções a partir de um único cálculo. A alternativa de substituir o resultado técnico V1 alteraria uma interface independente já usada no legado. Botar o consumo inteiro em um número perderia os escopos, as unidades e a cobertura.

**Fontes da documentação.** Interfaces versionadas lidas na baseline, [SPEC-53](SPEC-53.md), [SPEC-58](SPEC-58.md), [SPEC-62](SPEC-62.md), [SPEC-75](SPEC-75.md), [SPEC-134](SPEC-134.md), [SPEC-256](SPEC-256.md) e [ADR 0025](../docs/adr/0025-uso-codex-em-registro-complementar.md). O desenho reutiliza a biblioteca padrão do Python e a coleta atual com `gh`.

**ADR.** Nenhum novo. A projeção é interna ao comando de métricas e a integração reutiliza os contratos versionados em vigor.

## Critérios de aceite

| ID | Critério | Verificação |
|---|---|---|
| CA1 | Uma issue entregue com três de cinco etapas requeridas medidas mostra a soma conhecida, cobertura 3/5, as duas lacunas e total integral nulo. Uma fixture exaustiva compatível completa produz total. Sem valores ou com zero unidades esperadas, a soma fica nula. | unitário, golden JSON e texto |
| CA2 | Marcador antigo sem runtime/modelo, histórico sem linhas, `tokens=nao-medido`, `parcial=sim`, zero legado ambíguo, atalho e implementar/revisar encadeados são aceitos com os efeitos definidos. A CLI histórica mantém os goldens. | unitário, `test-costs.sh` e `test-stage-usage.sh` |
| CA3 | Codex preserva os cinco contadores, estados, zeros comprovados ou ambíguos e snapshot parcial sob status técnico distinto. Cache e raciocínio sobrepostos permanecem separados e não geram taxa ou total derivado. Claude e Codex não compartilham uma soma por semântica incompatível. | unitário, fixtures locais |
| CA4 | Runtime/modelo ausente entra no grupo desconhecido e continua na cobertura geral. Configuração de uma execução sem observação não preenche o observado. Janela de modelos mistos sem atribuição continua em grupo próprio de origem desconhecida ou mista. | unitário, fixtures com observação ausente, única e mista |
| CA5 | Tempo com início/fim conhecidos, duração direta sem relógio absoluto, zero comprovado, coleta sem início, datas inválidas e intervalo invertido têm o resultado previsto. A janela espúria da #254 é excluída da duração observada. Espera e execução permanecem separadas e fila sem intervalos compatíveis fica nula. | unitário, `test-durations.sh` e regressões em `test-costs.sh` |
| CA6 | Importar duas vezes o mesmo artefato ou a mesma página não muda as somas. Reexecuções distintas do mesmo candidato ou da mesma rodada contam separadamente. Uma tentativa recusada ou inválida fica no denominador e pode ter uso verificável. Disputa de identidade, medida divergente e sobreposição não comprovada não duplicam consumo. | unitário, permutações de entrada e fixtures com conflitos |
| CA7 | A série de revisão distingue chamadas, rodadas, tentativas e correções. Só as transições classificadas contam como correção. A #134 mostra 577.667 como soma dos relatos e total integral nulo, com cobertura explícita do julgamento e da sessão principal. | unitário, fixtures sanitizadas e reconstrução do exemplo |
| CA8 | Estimativa informada, estimativa calculada com tabela datada, cobrança atribuível e custo desconhecido aparecem como categorias distintas. Moedas, escopos ou categorias diferentes não produzem uma soma comum. Nenhuma saída converte tokens em cota. | unitário, fixtures monetárias e golden textual |
| CA9 | Relatórios mostram medidas por issue, etapa, runtime e modelo, distribuição e evolução em dois períodos. Casos com datas iguais nos limites entram. Comparações vazias, com carga, escopo ou cobertura incompatíveis, omitem o delta de eficiência e identificam o motivo. | unitário, goldens JSON e texto e comparação de coortes |
| CA10 | Arquivos e fixtures de Execution Result V1 e Usage Record v1 ficam idênticos à baseline. A leitura usa artefatos existentes e mantém o fluxo e o gate do executor como na baseline. | verificação de blobs e suítes existentes offline, com executor real ausente |
| CA11 | O manual descreve consumo conhecido, total, cobertura, janela histórica, custo estimado e dados desconhecidos. A prova da #253 usa fixtures e não depende de coordenar ou alterar os arquivos da #262. | revisão documental, diff de escopo e execução das suítes determinísticas |
| CA12 | R01 aceita os máximos inclusivos e rejeita excedentes de estrutura com diagnóstico fechado e stdout vazio. Campos inválidos perdem a medida sem apagar fontes independentes. Agregados fora da faixa ficam nulos com a cobertura preservada. Referências da entrada não causam acesso externo nem aparecem brutas nos erros. | unitário, fronteiras por limite, fixtures malformadas e projeções de excesso |
| CA13 | R02 mantém os goldens das chamadas históricas, inclusive o `fim` UTC do encadeamento. Campos aditivos compatíveis são opcionais. Extremos desconhecidos do rodapé opt-in aparecem separadamente da coleta, sem mudar estado ou duplicar uma ocorrência com rodapé histórico. | unitário, fixtures de produtor, parser legado e diagnóstico, encadeamento e estado |
| CA14 | R03 preserva a fixture #253 e os contadores nativos, sem atribuir tokens à triagem/spec, encerrar a sessão ou somar cache e raciocínio. Amostras duplicadas, sucessivas, reiniciadas, sem identidade ou ordem, e sessões com escopo sobreposto obedecem às regras de soma e delta. | unitário, fixture #253, permutações e combinações de fontes conflitantes |
| CA15 | R04 mantém `costs.py` como ponto de entrada e executa o diagnóstico com a mesma fixture no clone e nas árvores distribuídas afetadas. JSON e texto partem do mesmo resultado, e todo caminho adicional de distribuição está inventariado e coordenado. | inspeção dos arquivos, teste offline de empacotamento e fixtures na árvore instalada/gerada |
| CA16 | R05 produz relatório utilizável sem dados de coordenação, com lacunas e totais desconhecidos, e enriquece somente os campos atribuíveis quando recebe projeção sanitizada existente. A validação da #253 independe de branch, alterações ou execução da #262. | fixtures com e sem projeção e inspeção do diff |

## Testes

- **CA1–CA4:** ampliar `scripts/test-costs.sh` e `scripts/test-stage-usage.sh` com comentários paginados, execuções completas e parciais, nenhuma fonte, campos legados, zeros explícitos/ambíguos, booleanos, contadores negativos ou inválidos, Claude agregado e sidecars Codex sintéticos válidos, ausentes ou conflitantes. Cobrir o caso em que detalhe supera o contador pai e um contador está completo em registro parcial.
- **CA5–CA6:** combinar fixtures de `test-durations.sh` com início desconhecido, instante de coleta, relógios de fontes distintas, revisão e implementação encadeadas, tempos sobrepostos, espera sem atribuição e timeline reaberta. Exercitar páginas sobrepostas, IDs ausentes, conflitos de projeto e fontes redundantes. Reordenar entradas e comparar o JSON byte a byte.
- **CA7–CA9:** usar projeções de revisão com tentativas inválidas e repetidas, rodada só de CI e correções classificadas. Exercitar os quatro relatos da #134, parcialidade por fonte, regressão com período vazio, bordas inclusivas, datas inválidas, cobertura móvel, escopos comparáveis e incomparáveis e custos de tipos ou moedas diferentes.
- **CA10–CA11:** rodar `bash scripts/test-claude-result.sh` e `python3 -I codex/test-normalize-result.py` e comparar os contratos e fixtures da baseline e do candidato. Revisar o manual, comandos e diff antes do aceite. A prova usa o CI unitário existente e fixtures sintéticas. Nenhum modelo, workflow de execução de etapas ou avaliação autenticada é necessário.
- **CA12:** testar limite exato e limite mais um para bytes, profundidade, elementos, quantidade total e por issue, Unicode já decodificado, referência, texto, lexema numérico e magnitude individual e agregada. Incluir vazio, zero, valores negativos, booleanos, frações, `NaN`, infinidades, chaves duplicadas com escapes, UTF-8 inválido, substituto isolado, caminhos e URLs inseridos no conteúdo, e textos sentinela para provar que o diagnóstico não os reproduz. Cobrir somas e deltas monetários, de tempo e de tokens com resultado fora da faixa.
- **CA13–CA14:** comparar bytes das saídas legadas com relógio e logs de fixture. Exercitar os cinco campos em cada formato, combinações de extremos UTC/desconhecidos, horários de coleta independentes, rodapé único, rodapés combinados e conflito no mesmo escopo. Permutar páginas, comentários e artefatos, inclusive conflitantes, e exigir JSON e texto byte a byte iguais. Combinar marcador, snapshot de sessão, sidecar de tentativa e `stats` de julgador para verificar redundância, sobreposição incerta e prova de disjunção. Cobrir resets, intervalos com e sem evidência de continuidade e a fixture da #253.
- **CA15–CA16:** verificar interfaces na árvore de distribuição e o inventário do Codex sem iniciar runtime. Rodar as mesmas fixtures de revisão com projeção completa, parcial, contraditória e ausente. Manter os resultados dos casos históricos e documentar qualquer diferença de disponibilidade. Usar a matriz de invariantes como checklist dos testes.

## Fora de escopo

- Orçamento automático, escolha de modelo, perfis de política, troca automática de runtime, compactação de contexto, otimização de prompts, revisão incremental, dispatcher multi-harness e workers paralelos.
- Dashboard, armazenamento permanente, alterações de assinatura, telemetria de provedor ao vivo, coletor automático de snapshots, coleta pelo executor Codex e habilitação de gates.
- Mudanças de Execution Result V1, Usage Record v1 ou dos contratos e arquivos de coordenação da revisão.

## Passos de produção

nenhum

## Riscos e dúvidas

- Histórico de comentários tem viés de sobrevivência. Execuções que param antes de comentar, PRs ausentes e resultados não publicados podem deixar o denominador real desconhecido.
- O reagrupamento por runtime/modelo pode ter grande cobertura de tokens e pouca cobertura de identidade. Expor ambos os recortes e mostrar o grupo desconhecido.
- A convenção de cache e a janela legada descrevem o que o coletor conseguiu atribuir. Repetição de mensagens, atraso do log e sobreposição com dados nativos podem mudar a interpretação. A mesma unidade “token” entre provedores não prova equivalência.
- A cobertura de uma amostra histórica não prova a cobertura da população buscada. Cortes de busca e amostras pequenas limitam ranking e análise de tendência.
- Sem projeções de revisão e inventário confirmado, correções, subcomponentes e cobertura integral podem permanecer desconhecidos. A disponibilidade dessa fonte não condiciona a entrega.
- Os limites de entrada podem exigir uma janela de consulta menor. Uma coleta rejeitada permanece indisponível, sem truncamento silencioso.
- O agregado cumulativo depende da proveniência do runtime. Reinícios e sobreposição podem impedir um delta mesmo com valores válidos.
- A capacidade de distribuição de módulos auxiliares no Antigravity convertido depende da árvore instalada. A verificação estrutural prevista não comprova conformidade nativa.

## Histórico

- 2026-11-29. Criação após triagem assistida no Codex CLI, a partir da baseline 0.68.0.
- 2026-11-29. Revisão documental R01–R05 após aprovação conceitual do desenho em `d7204578bdd6428db69eeefe23d3ff16fd7db8ae` (blob `164cda254b74e18da2d71e0a07eece9637056e16`). CA1–CA11 preservados, com CA12–CA16 adicionais. Aguarda aprovação normativa.
- 2026-11-29. Aprovação normativa de R01–R05 e CA1–CA16 no commit `0be81563bddc61eedeefefd5c1ec37d17531f1d3`, blob `2ffbde335bbd396f24ab494172ee52e38712f74b`. [Registro na issue](https://github.com/ftenorio99/fabrica/issues/253#issuecomment-7262275361)
