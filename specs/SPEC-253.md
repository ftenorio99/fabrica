# SPEC-253: diagnóstico de consumo, duração e cobertura por etapa, runtime e modelo

**Issue:** #253 · **PRD:** F9 (diagnóstico com as fontes atuais) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G

**Status:** rascunho · **Atualizada em:** 2026-11-29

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

Reaproveitar o carregamento de comentários e a timeline existentes (**recomendação da triagem**). Manter a invocação histórica de `costs.py <comentários-issue> <comentários-pr|->` e o seu JSON de três campos para consumidores atuais. O `/fabrica:metricas` passa a usar o modo `python3 skills/metricas/costs.py --diagnostic <coleta.json>`. Uma função por formato em `costs.py` adapta as fontes para um conjunto comum de ocorrências e medidas. A decisão de completude e as projeções usam esse conjunto. `durations.py` mantém a CLI e seu resultado de timeline. A projeção diagnóstica lida com trabalho e fila usando métricas compatíveis, com as regras abaixo.

O JSON de entrada usa `schema_version: 1` e `issues[]`. Cada issue carrega `project` (`owner/repo` e ID do repositório, se conhecido), `issue`, `pr`, `closed_at`, `workflow` (`regular`, `shortcut`, `in_progress` ou `unknown`), `coverage_basis` (`workflow_history` ou `explicit_inventory`), `collection` (estado por fonte, seleção, cortes e falhas), `issue_comments` e `pr_comments` (lista simples ou paginada), `timeline_metrics` (a saída existente ou `null`) e `artifacts[]` (opcional, entradas locais associadas explicitamente pelo operador). Quando houver inventário explícito, `expected_occurrences[]` identifica as ocorrências esperadas e sinaliza se o inventário é exaustivo para o escopo declarado. Cada artefato traz `kind`, `ref` sanitizada, `payload` e o vínculo da tentativa e do escopo. O adaptador confere a concordância dos campos presentes no próprio artefato. A entrada pode carregar exceções de qualidade por referência exata de origem, campo e motivo, fornecidas pelo operador. As duas datas de cada período são inclusivas em UTC e se referem ao fechamento. Sem período, o modo local analisa as issues fornecidas e mantém as abertas.

Os tipos de artefato são `execution_result_v1`, `usage_record_v1`, `claude_measurement`, `review_stats`, `harness_report` e `cost_evidence`. As duas primeiras entradas carregam os objetos V1. A medição Claude é uma projeção de campos métricos da fonte nativa e sua identificação, sem saída textual de execução. `review_stats` carrega a saída de `stats` e o vínculo da coordenação. Um relato carrega nome nativo, valor, unidade e escopo. Evidência de custo carrega categoria, valor, moeda, referência de origem e, quando calculada, a referência da tabela usada. A coleta declara `complete`, `partial` ou `unavailable` por fonte. A leitura de artefatos locais requer custódia confiável e associação explícita. O agregador lê o conjunto fornecido, sem abrir caminhos nem buscar URLs indicados pelo conteúdo.

O JSON de saída usa `schema_version: 1`, `issues[]`, `groups[]`, `comparisons[]` e `diagnostics[]`. Inclui inventário de etapas, ocorrências e lacunas, amostra e cobertura por fonte, grupo e contador, e as medidas normalizadas que sustentam cada agregado. A projeção textual usa esses resultados. Ordem estável por período, projeto, issue e etapa na ordem do fluxo, depois por chave da ocorrência e da série. Tempo em milissegundos inteiros até a apresentação, custo em decimal exato, datas de coleta fornecidas na entrada. A mesma entrada, inclusive com páginas ou artefatos permutados, produz os mesmos bytes. Um arquivo malformado recebe diagnóstico fechado. Erro estrutural no conjunto inteiro tem código de saída não zero. Um registro opcional inválido ou uma fonte não coletada aparece entre as lacunas com código fechado, preservando as outras fontes.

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

1. **Marcadores.** Ler os formatos históricos sem migração. No diagnóstico novo, usar os contextos declarados pela SPEC-58 e identificar `implementar` e `revisar` em separado no comentário encadeado. Uma linha válida na posição esperada vale dentro do escopo declarado. Marcadores copiados em texto, citações ou cercas de código ficam fora do diagnóstico. Aceitar os campos novos opcionais `runtime=` e `modelo=` para identidades observadas. A ausência de campo continua válida. No produtor, registrar runtime só quando a fonte o comprovar, e modelo só quando um campo estruturado inequívoco cobrir as mensagens medidas. Manter uma chamada de coleta com início desconhecido possível, com `inicio=desconhecido`, `fim=desconhecido` se não for conhecido e `coleta=<UTC>`, usando `tokens=nao-medido` se faltar uma janela para atribuir tokens. Para novos registros de duração válidos, `fim` representa um limite real do escopo medido. A adaptação dos chamadores que pertencem à #262 depende da coordenação.
2. **Claude legado e nativo.** Preservar a soma convencional de entrada, saída e caches dos quatro campos na série semântica histórica `legacy_token_sum`. Campos positivos atribuíveis e sem sinal de parcialidade são completos para o campo no escopo do marcador. `parcial=sim` garante no máximo cobertura parcial para seus valores. Um zero legado pode ser um campo ausente preenchido pelo coletor. Manter o zero literal para auditoria e projetar o contador como `null` com motivo `ambiguous_default`, salvo fonte capaz de atestar a presença original ou que o zero foi medido. No diagnóstico, a soma convencional usa os contadores atribuíveis, com cobertura parcial se algum faltar e valor nulo se nenhum estiver disponível. Uma linha `tokens=nao-medido` deixa os tokens indisponíveis e pode conservar duração com proveniência válida. Campos nativos retidos no resultado Claude só entram com vínculo à tentativa e semântica comprovada. Mapear `total_cost_usd` de uma fonte nativa conhecida para estimativa reportada, mantendo o escopo original. Para a taxa de leitura de cache, usar `leitura / (entrada_sem_cache + escrita_cache + leitura)` apenas para fontes que comprovem as três partes disjuntas, completas e com denominador positivo. A taxa histórica, quando as partes são válidas pela convenção do produtor, fica rotulada como taxa do marcador. Taxa de grupo é razão entre as somas da mesma coorte completa.
3. **Usage Record v1.** Importar apenas sidecars existentes do contrato com proveniência e vínculo confiáveis. Preservar `measurement`, `field_state`, `counter_coverage` e razões. No perfil atual, `input_tokens` e `output_tokens` são totais reportados dos respectivos campos. Cache de leitura pode integrar entrada, e raciocínio pode integrar saída, conforme a fonte. Escrita de cache depende do provedor. O adaptador mantém valores reportados inclusive quando um detalhe supera o suposto pai. O total global e a taxa ficam indisponíveis para esse perfil, conforme R02 da SPEC-256. Manter zeros ambíguos nulos. Um contador completo em registro parcial continua completo para aquele snapshot. Os IDs e hashes identificam snapshots, que nunca são acumulados pela leitura do JSONL no agregador.
4. **Execution Result V1 e Review Result.** Consumir V1 técnico vinculado para status e duração. Tratar duração do sidecar e do V1 Codex com o mesmo recibo como uma medida. Importar Review Result via projeção sanitizada de `stats` e os mínimos de identidade da tentativa, com a proveniência da coordenação. `tokens.valor` sem fonte e escopo verificáveis aparece como relato ou fica indisponível. `chamadas_julgador` agrega por série/rodada, mesmo se várias projeções da mesma rodada o repetirem. A cobertura é do histórico fornecido. `counts_as_correction` usa a classificação confirmada para cada transição de candidato, contabilizada uma vez. A rodada inicial, nova tentativa no mesmo candidato e rodadas só de CI com o mesmo head/spec e merges limpos classificados pela coordenação não acrescentam correção. Com cobertura insuficiente da série, o total de correções fica nulo e a contagem observada permanece.
5. **Tempo.** Preservar duração direta válida, inclusive zero comprovado. Derivar `fim − início` só com extremos conhecidos, comparáveis e da mesma ocorrência e escopo. Igualdade no relógio com precisão suficiente dá zero, e resolução insuficiente de uma janela legada é registrada como tal. Datas inválidas, inversão ou coletores que preencheram o início com a hora da coleta deixam duração de execução nula. Uma janela histórica com extremos válidos e sem evidência adicional fica rotulada como janela declarada, com a limitação do relógio original. No exemplo documentado da #254, manter coleta e fim separáveis e aplicar a exceção por referência de origem. Evitar heurísticas por limite de segundos. Preservar espera da timeline da issue. Espera por etapa só entra com o intervalo observado e atribuído. Só derivar fila como residual quando o trabalho cobrir todo o intervalo “com o agente” em escopos compatíveis, com união de intervalos para evitar sobreposição e unidades compatíveis. Residual negativo, sobreposição não resolvida ou ausência de intervalos deixa fila nula e registra o motivo.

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

### Propriedade e integração com a #262

| Arquivo ou área | Uso previsto após aprovação |
|---|---|
| `skills/metricas/costs.py` e `skills/metricas/SKILL.md` | Reutilizar a coleta e o parser. Adicionar modo diagnóstico, organização das coortes, cobertura, relatórios e projeção textual. |
| `skills/metricas/durations.py` | Reusar a timeline. Extrair lógica de intervalos apenas se necessária para a projeção de duração e fila. Preservar a interface atual. |
| `scripts/stage-usage.py` | Preservar chamada legada e estender o produtor com proveniência verificável de runtime/modelo e representação de início desconhecido. |
| `scripts/test-costs.sh`, `scripts/test-durations.sh`, `scripts/test-stage-usage.sh` | Ampliar fixtures sintéticas e as regressões das interfaces existentes. Usar os mesmos recursos empacotados. |
| `docs/comandos.md` | Documentar o relatório, a leitura histórica, as fontes parciais e as regras de comparação. |
| `scripts/review-result.py`, `scripts/test-review-result.sh`, `skills/revisar/`, `agents/`, `agy-agents/`, `agents.json`, ADRs 0024 e 0027 | Leitura de interface. A coordenação da revisão e os produtores desses arquivos pertencem à #262. |
| `AGENTS.md`, manifestos e inventário de empacotamento | Arquivos compartilhados. Qualquer alteração de release, versão ou empacotamento exige alinhamento prévio com o operador e a #262. Os caminhos propostos já constam do inventário do Codex. |

**Contrato proposto para integração posterior** (**recomendação da triagem**). A entrada mínima de revisão é uma projeção sanitizada local, gerada ou atestada pela coordenação e vinculada a projeto/issue/PR, série/rodada/tentativa, referência de execução, head/spec, escopo (etapa, coordenação ou julgador), status e identidade observada com fonte. Para ampliar cobertura, fornecer `stats` e sua origem, tempos independentes de coleta e execução, `conta_como_correcao` validado e indicação de completude do histórico. Usar `null` para ausências e uma referência segura para tentativas recusadas. O operador precisa confirmar o fornecimento dessa projeção antes de qualquer mudança na coordenação. Até lá, aceitar dados já custodiados e fixtures e mostrar as lacunas explicitamente. A #253 não precisa estar sincronizada com a implementação da #262 para entregar os relatórios com as fontes existentes.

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

## Testes

- **CA1–CA4:** ampliar `scripts/test-costs.sh` e `scripts/test-stage-usage.sh` com comentários paginados, execuções completas e parciais, nenhuma fonte, campos legados, zeros explícitos/ambíguos, booleanos, contadores negativos ou inválidos, Claude agregado e sidecars Codex sintéticos válidos, ausentes ou conflitantes. Cobrir o caso em que detalhe supera o contador pai e um contador está completo em registro parcial.
- **CA5–CA6:** combinar fixtures de `test-durations.sh` com início desconhecido, instante de coleta, relógios de fontes distintas, revisão e implementação encadeadas, tempos sobrepostos, espera sem atribuição e timeline reaberta. Exercitar páginas sobrepostas, IDs ausentes, conflitos de projeto e fontes redundantes. Reordenar entradas e comparar o JSON byte a byte.
- **CA7–CA9:** usar projeções de revisão com tentativas inválidas e repetidas, rodada só de CI e correções classificadas. Exercitar os quatro relatos da #134, parcialidade por fonte, regressão com período vazio, bordas inclusivas, datas inválidas, cobertura móvel, escopos comparáveis e incomparáveis e custos de tipos ou moedas diferentes.
- **CA10–CA11:** rodar `bash scripts/test-claude-result.sh` e `python3 -I codex/test-normalize-result.py` e comparar os contratos e fixtures da baseline e do candidato. Revisar o manual, comandos e diff antes do aceite. A prova usa o CI unitário existente e fixtures sintéticas. Nenhum modelo, workflow de execução de etapas ou avaliação autenticada é necessário.

## Fora de escopo

- Orçamento automático, escolha de modelo, perfis de política, troca automática de runtime, compactação de contexto, otimização de prompts, revisão incremental, dispatcher multi-harness e workers paralelos.
- Dashboard, armazenamento permanente, alterações de assinatura, telemetria de provedor ao vivo, coleta pelo executor Codex e habilitação de gates.
- Mudanças de Execution Result V1, Usage Record v1 ou dos contratos e arquivos de coordenação da revisão.

## Passos de produção

nenhum

## Riscos e dúvidas

- Histórico de comentários tem viés de sobrevivência. Execuções que param antes de comentar, PRs ausentes e resultados não publicados podem deixar o denominador real desconhecido.
- O reagrupamento por runtime/modelo pode ter grande cobertura de tokens e pouca cobertura de identidade. Expor ambos os recortes e mostrar o grupo desconhecido.
- A convenção de cache e a janela legada descrevem o que o coletor conseguiu atribuir. Repetição de mensagens, atraso do log e sobreposição com dados nativos podem mudar a interpretação. A mesma unidade “token” entre provedores não prova equivalência.
- A cobertura de uma amostra histórica não prova a cobertura da população buscada. Cortes de busca e amostras pequenas limitam ranking e análise de tendência.
- Sem projeções sanitizadas e inventário confirmado da #262, correções, subcomponentes da revisão e cobertura integral podem permanecer desconhecidos. A dependência deverá ser decidida pelo operador antes de alterar a coordenação.

## Histórico

- 2026-11-29. Criação após triagem assistida no Codex CLI, a partir da baseline 0.68.0.
