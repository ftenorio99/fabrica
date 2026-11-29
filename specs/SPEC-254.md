# SPEC-254: docs: define o contrato de revisão agnóstico de runtime

**Issue:** #254 · **PRD:** nenhuma funcionalidade direta (toca F6 e F10) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** M
**Status:** aprovada · **Atualizada em:** 2026-11-29

## Contexto
A revisão da fábrica é um fluxo em texto de skill (`skills/revisar/SKILL.md` com o subagente `agents/revisor.md`). Ela responde em Markdown livre, e só os CAs têm ID estável. O [ADR multi-runtime proposto](../docs/propostas/fabrica-codex-evolution/docs/02-adr-multi-runtime.md) prevê um ADR de revisão. A #134, a #133, a #211, a #139 e a B3 precisam de um formato comum antes de mexer nas skills. A issue é a proposta P04 da auditoria do backlog de 2026-11-28, com baseline em `origin/main` `9831c5b` (0.66.0).

## Objetivo
A fábrica passa a ter um ADR `proposto` com os papéis, o esquema versionado do resultado da revisão (Review Result v1), as regras de invalidação e de revisão incremental, o piso de severidade e a separação entre o veredito, a validade e o gate, sem nenhuma mudança de comportamento.

## Comportamento esperado
- Quem lê o ADR 0024 sabe três coisas sobre uma revisão, em qualquer runtime:
  - quem pode julgar, verificar e publicar, e o que cada papel não pode fazer;
  - que escrita temporária é permitida;
  - como se confere que a árvore julgada é o head fixado.
- Quem implementar a #134, a #133, a #211, a #139 ou a B3 encontra no ADR:
  - os campos, os estados, os IDs e as regras de invalidação e de veredito;
  - dois exemplos JSON coerentes entre si;
  - uma tabela de cenários adversariais com a decisão esperada.
- Nenhuma skill, agente, script, hook ou workflow muda: o `revisor` e o `/fabrica:revisar` seguem como na `main`.

## Telas
nenhuma (Interface: não)

## Critérios de aceite
| ID | Critério | Verificação |
|---|---|---|
| CA1 | Existe `docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md` com `**Status:** proposto` e `**Origem:** issue #254`. Nenhum outro arquivo de ADR com o prefixo `0024-` ou `0023-` é criado nesta branch. A seção "Consequências" diz que o ADR só passa a `aceito` num PR que implemente o contrato e demonstre a conformidade, e não pela existência de um consumidor parcial. | manual — `ls docs/adr/0023-* docs/adr/0024-*`, `head -3` do arquivo e leitura de "Consequências" |
| CA2 | **Papéis.** O ADR tem uma tabela com os papéis julgador, verificador e coordenação, e cada um tem as colunas "Faz", "Não faz" e "Produz". O texto diz que só a coordenação escreve (commit, push, comentário, label), que o julgador não é a sessão que implementou e que `spec-aprovada` e merge continuam sendo do usuário. **Escrita:** uma tabela separa a escrita temporária autorizada da alteração do candidato, e o julgador não altera código, spec, CAs nem evidências protegidas. **Árvore:** o ADR diz como se confere a árvore julgada contra o head (HEAD, mudanças não commitadas, não versionados e temporários), o que acontece antes e depois da rodada, e que papel lógico não é garantia técnica de isolamento (campo `julgador.isolamento`). **Ignorados:** a conferência distingue três classes (temporários autorizados, entradas relevantes com identidade, integridade e condição, e entradas desconhecidas ou não verificáveis), sem inventário indiscriminado. O ADR diz que a conferência antes e depois não detecta alterações transitórias e não equivale a contenção técnica. | manual — leitura da seção "1. Papéis e autoridade" |
| CA3 | **Esquema.** O ADR define o Review Result v1 numa tabela com quem preenche cada campo, incluindo `kind`, `version`, `head`, `arquivos_do_intervalo`, `base`, `julgador`, `arvore`, `ambientes`, `evidencias`, `evidencias_invalidadas`, `cas`, `dod`, `achados`, `expansoes`, `piso`, `veredito`, `validade` e `gate`. **Proveniência:** é feita por pares `{valor, fonte}` independentes, que separam `modelo_configurado` (resolução determinística, que prova o pedido) de `modelo_observado` (só artefato nativo), com `null` sem fonte. **Distinção:** uma seção separa o esquema do Execution Result v1. **Armazenamento:** fica para a #134 e a B3, com os requisitos de integridade, rastreabilidade e recuperação entre sessões, sem banco ou serviço novo sem necessidade comprovada. **Rodada 2:** o esquema também tem `resultado_anterior` e `spec` com a identidade julgada e a aprovada (`blob` na completa, `comentario_id` e `hash_conteudo` na curta). `gate` tem `spec_aprovada_confere` e `evidencias_ci`. Os ambientes usam `runtime_observado`. | manual — `grep -c` de cada campo e leitura das seções "2.", "10." e do esquema |
| CA4 | **Exemplos.** O ADR traz dois exemplos em blocos ```` ```json ````. O primeiro é de primeira rodada (`modo: completa`). O segundo é de rodada incremental, com uma expansão `impacto-transitivo` e um achado novo que a cita, uma evidência reaproveitada legitimamente, uma evidência de teste invalidada porque o código exercitado mudou, um achado com a severidade rebaixada que continua `aberto`, e `modelo_configurado` sem `modelo_observado`. **Coerência:** os blocos passam no `json.loads`, e as checagens semânticas da seção "Testes" desta spec valem. **Cenários adversariais:** o ADR tem uma tabela com entrada, decisão esperada e justificativa. Os cenários incluem: referência válida a evidência invalidada da rodada anterior (C21), mudança indevida da categoria de achado de segurança (C22), entrada ignorada relevante alterada (C23), entrada desconhecida (C24), sobreposição resolvida sem conflito e CI verde (C25), spec alterada sem reaprovação (C26), spec curta com comentário editado (C27), identidade aprovada indeterminada (C28) e rebaixamento de segurança sem evidência (C29). | manual — comando do parser da seção "Testes" e conferência, item a item, da lista de checagens semânticas |
| CA5 | **Invalidação.** O ADR avalia todas as causas de invalidação, sem parada na primeira, e registra todas as que se aplicam (`evidencias_invalidadas[].regras`). O reaproveitamento é um passo separado, só sem nenhuma causa. As causas cobrem: head mudado no escopo, escopo ausente ou incompleto, base com `sobreposicao` ou `conflito` (pelo `base-drift.sh`), ambiente mudado, DoD alterada, run do CI de outro head, head reescrito, spec alterada, anotação do `implementar` e evidência de resultado inválido. O ADR documenta os casos "base em dia com ambiente alterado" e "base em dia com DoD alterada". **Escopo:** inclui as dependências da afirmação, distingue a prova de existência da prova de comportamento e invalida de forma conservadora quando o escopo não é completo. **Globs:** a semântica é definida, com `["**"]` cobrindo os aninhados e `["*"]` só a raiz. Os IDs de `evidencias_invalidadas` são conferidos contra o `resultado_anterior`. A I11 impede o reaproveitamento de evidência que depende de entrada não verificável. A rodada completa não reaproveita evidência. O ADR registra que a I7 e o `base-drift.sh` não analisam dependências semânticas. | manual — leitura das seções "3." e "4." e dos cenários C1, C2, C7 e C8 |
| CA6 | **Rodada incremental.** O ADR define a entrada que a coordenação entrega (com `arquivos_do_intervalo`), o escopo base, a análise de impacto transitivo e a expansão com `motivo`. Um achado novo fora do intervalo só vale citando uma expansão, e o ADR lista as condições que forçam a volta à rodada completa. | manual — leitura da seção "5." |
| CA7 | **Piso.** Nenhuma rodada pula o piso obrigatório. A lista ampliada de arquivos sensíveis (hooks, githooks, isolamento, autenticação, autorização, credenciais, workflows, CI/CD, dispatcher, adaptadores, permissões, migrações, dependências, instalação, skills e agentes) obriga uma expansão `risco-de-seguranca`, e o projeto pode estender a lista, sem remover itens. **Achados:** a severidade e o estado de resolução (`aberto`, `resolvido`, `retirado`) são campos separados, a mudança de severidade é um evento do histórico, e um achado rebaixado de `bloqueante` para `importante` continua `aberto` e bloqueia. Achado `seguranca` ou `correcao` não é rebaixado por custo, tamanho do diff ou rodadas. **Veredito e gate:** o ADR define as condições de `aprovar`, `corrigir`, `incompleta` e de resultado `invalido`. Evidência válida de falha deixa o CA `nao-atendido`. O gate de `pronto-revisao` é separado do veredito e fica bloqueado por CI pendente ou de outro head, CA não atendido, DoD não atendida e base com `sobreposicao` ou `conflito`. Ele preserva a exceção `depois do merge` com motivo e recusa a injustificada, e não substitui a aprovação humana do merge. **Categorias protegidas:** `seguranca` e `correcao` não mudam de categoria, o rebaixamento vai no máximo até `importante`, com evidência, e o achado só deixa de bloquear como `resolvido` ou `retirado`. A coordenação só invalida o resultado. **Atualização da base:** o ADR tem uma tabela por situação (`em-dia`, atrás sem sobreposição, sobreposição sem conflito → incremental, conflito → completa, head reescrito → completa). Não há transferência de veredito entre SHAs, e o ADR registra que isso é mais rigoroso que o `revisar` atual. **Gate:** exige a identidade da spec aprovada igual à julgada e trata a identidade indeterminada como não aprovada. | manual — leitura das seções "6.", "7." e "9." e dos cenários C3–C6 e C11–C14 |
| CA8 | O ADR tem uma seção "Compatibilidade" com uma linha para cada um destes: ADR 0011, ADR 0019, ADR 0020, SPEC-135, a tabela de CAs do `revisor` (com a correspondência dos valores de "Atendido") e a paridade entre `agents/revisor.md` e `agy-agents/revisor.md`. | manual — leitura da seção |
| CA9 | A branch muda só `docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md` e `specs/SPEC-254.md`. A `version` do `.claude-plugin/plugin.json` não muda, nenhum ADR existente muda e o histórico da branch não tem force push. | manual — `git diff --name-only origin/main...HEAD` e `git log origin/main..HEAD` com os commits anteriores ainda presentes |

## Fora de escopo
- Implementar o ciclo de revisão em qualquer runtime (B3).
- Rodadas incrementais no `/fabrica:revisar` e no `revisor` (#134).
- Medir o diff e mudar a severidade no `revisor` (#133).
- O arquivo da DoD por projeto (#211) e o bloco visível dos comentários (#139).
- Modelo do revisor (#120).
- Alterar ADRs existentes, skills, agentes, scripts, testes e o manual em `docs/`. O ADR 0024 só complementa e cita os outros.
- Validadores do esquema e scripts de conferência: os exemplos são conferidos à mão nesta issue.
- Onde o objeto JSON fica guardado no PR, que fica para a #134 e a B3.
- O formato do arquivo em que o projeto estende a lista de arquivos sensíveis.

## Desenho técnico
**Arquivos e módulos:**
- `docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md` (novo), com o contrato completo, os exemplos e os cenários adversariais;
- `specs/SPEC-254.md` (esta spec).

**Dados:** nenhum.

**Interfaces:** o Review Result v1, objeto JSON definido no ADR (`kind: "review_result"`, `version: 1`). Nenhum código o lê ou escreve nesta issue.

**Decisões:**
- **Número 0024 para o ADR (recomendação da triagem):** o 0023 já está em `docs/adr/0023-observacao-do-executor-codex.md` na branch `feat/251-executor-programatico-codex` (SPEC-251). Alternativa descartada: 0023, que colide.
- **Papéis lógicos com isolamento e autoridade preservados (recomendação da triagem, ajustada em R06):** a mesma execução pode acumular o julgador e o verificador. A escrita temporária é limitada a uma lista, e a árvore é conferida antes e depois de cada rodada. A garantia técnica de cada runtime é registrada à parte. Alternativa descartada: processos separados, que quebrariam o `revisor` atual.
- **JSON versionado com nome próprio, `review_result` v1 (recomendação da triagem):** segue o precedente do Execution Result v1. O Markdown do PR é uma projeção. Alternativa descartada: só Markdown.
- **IDs `A<n>`, `E<n>`, `X<n>` e `D<n>` por PR, sem reuso (recomendação da triagem para `A<n>`, vinda da #134):** a identidade se mantém em toda mudança de severidade, categoria ou estado. Alternativa descartada: hash do local.
- **Severidades atuais mais `categoria` (recomendação da triagem):** a severidade é separada do estado de resolução (R02). Alternativa descartada: `rebaixado` como estado.
- **Invalidação pelo escopo das dependências da afirmação (recomendação da triagem, ajustada em R01 e R03):** todas as causas são avaliadas, e o reaproveitamento é um passo separado. Suítes declaram `["**"]`, e um escopo incompleto cai a cada head. Alternativa descartada: "primeira linha que se aplica", que deixava a base em dia esconder o ambiente e a DoD.
- **Proveniência com fontes independentes (R05):** separa o modelo configurado do observado. Alternativa descartada: um campo `modelo` único.
- **Veredito, validade e gate separados (R04):** o julgador dá o veredito, e a coordenação decide a validade do resultado e a autorização operacional de `pronto-revisao`. Alternativa descartada: o veredito `aprovar` autorizar `pronto-revisao` sozinho.
- **A troca de modelo ou de runtime do julgador não invalida evidência determinística:** a evidência depende do head, da base e do ambiente de verificação. Alternativa descartada: rodada completa a cada troca de modelo.
- **Base `atras-sem-sobreposicao` não é causa de invalidação:** mantém a SPEC-135, e não impede as outras causas. Alternativa descartada: invalidar a cada avanço da `main`.
- **Item de DoD `nao-atendido` sem exceção vira achado `bloqueante`:** preserva a #211. Alternativa descartada: deixar para a #211.
- **Armazenamento para depois (aprovada pelo usuário em 2026-11-28):** fica para a #134 e a B3, com integridade, rastreabilidade e recuperação entre sessões, sem banco ou serviço novo sem necessidade comprovada.
- **Lista ampliada de arquivos sensíveis, extensível por projeto (aprovada pelo usuário em 2026-11-28):** a extensão só acrescenta.
- **`aceito` só num PR que implemente o contrato e demonstre a conformidade (aprovada pelo usuário em 2026-11-28):** um consumidor parcial não basta.
- **A1, referências (aprovada pelo usuário em 2026-11-29):** as referências se dividem em três grupos. As do resultado atual são conferidas no objeto atual. As do resultado anterior (`evidencias_invalidadas`, `reaproveitada_de`) são conferidas contra o `resultado_anterior`. As origens históricas, citadas no `historico`, não precisam existir no objeto atual.
- **A2, categorias protegidas (aprovada pelo usuário em 2026-11-29):**
  - a coordenação só declara `invalido` e nunca altera severidade, categoria nem veredito;
  - `seguranca` e `correcao` não são reclassificadas;
  - o rebaixamento vai no máximo de `bloqueante` para `importante`, com evidência e justificativa;
  - o achado só deixa de bloquear com evidência de que a condição deixou de existir.
- **A3, ignorados (aprovada pelo usuário em 2026-11-29):**
  - três classes, cada uma com representação e conferência;
  - sem inventário indiscriminado;
  - o não verificável nunca é reaproveitado (I11);
  - o mecanismo fica para a #134 e a B3.
- **A4, mudança de head (aprovada pelo usuário em 2026-11-29):**
  - sem herança de veredito;
  - sobreposição sem conflito exige rodada incremental, e conflito ou head reescrito exigem rodada completa;
  - o CI verde não substitui o julgamento;
  - é registrado como mais rigoroso que o `revisar` atual.
- **A5, identidade da spec (aprovada pelo usuário em 2026-11-29):**
  - o julgamento e o gate se ligam ao conteúdo aprovado: o blob na spec completa, o comentário e o hash na spec curta;
  - alteração exige reaprovação;
  - a identidade indeterminada é tratada como não aprovada.
- **Sugestões 1 a 5 do revisor (aprovadas pelo usuário em 2026-11-29):**
  1. o CI obtido depois do julgamento vai para `gate.evidencias_ci`, sem mudar o veredito;
  2. a falha de ambiente sem CI corresponde a `pendente-ci`;
  3. os ambientes usam `runtime_observado`;
  4. a rodada completa não reaproveita evidência, e a spec curta registra o hash do conteúdo;
  5. o alcance da I7 e do `base-drift.sh` fica documentado.

**Fontes da documentação:** nenhuma biblioteca. O ADR não cita flag nem campo `--json` do `gh`. Os comandos de `git` citados (`rev-parse`, `status --porcelain=v1 --untracked-files=all`, `diff --name-status -M`, `merge-base`) são os de uso corrente na fábrica.

**ADR:** [docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md](../docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md)

## Testes
Não há código nem validador nesta issue. Os CAs são conferidos à mão.

**Parser (CA4):**

```bash
python3 -c "import re,json;s=open('docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md').read();bs=re.findall(r'\`\`\`json\n(.*?)\`\`\`',s,re.S);os_=[json.loads(b) for b in bs];[print(o['modo'], sorted(({r for c in o['cas'] for r in c['evidencias']}|{r for a in o['achados'] for r in a['evidencias']})-{e['id'] for e in o['evidencias']})) for o in os_]"
```

A saída esperada é `completa []` e `incremental []`. Passar no parser não prova o contrato: as checagens abaixo é que provam.

**Checagens semânticas dos exemplos (CA4):**
1. Toda evidência, expansão e ambiente citados existem no mesmo objeto.
2. Em cada rodada, a `arvore` tem `head_antes` e `head_depois` iguais ao `head`, com o status vazio.
3. Toda evidência nova tem o `head` da rodada, e todo CA registra o `head` da rodada.
4. Todo CA `atendido` que não é de leitura tem ao menos uma evidência de `comportamento`, e todo CA `nao-atendido` tem uma evidência de falha.
5. Em cada par `{valor, fonte}`, o valor só existe com fonte.
6. O `veredito` segue a ordem da seção 9 (`corrigir`, `incompleta`, `aprovar`), e o `gate` está fechado e com bloqueios.
7. Toda evidência da rodada 1 foi ou invalidada ou reaproveitada na rodada 2, e nenhuma está nas duas.
8. A evidência reaproveitada é idêntica à original, com `reaproveitada_de` preenchido, `escopo_completo: true` e escopo que não cruza os `arquivos_do_intervalo`. Ela também não é de CI.
9. Toda evidência invalidada pela I5 tem escopo que cruza de fato os `arquivos_do_intervalo`, pela semântica de globs da seção 3.
10. Nenhum achado da rodada 1 some na rodada 2, e o histórico da rodada 1 aparece como prefixo do histórico da rodada 2.
11. Todo achado novo fora dos arquivos do intervalo cita uma expansão.
12. O achado rebaixado continua `aberto`, e a severidade atual é a do último evento `severidade`.
13. `resultado_anterior` da rodada 2 aponta para a rodada 1, e os IDs de `evidencias_invalidadas` existem nas `evidencias` da rodada 1.
14. A spec julgada tem a identidade da aprovada, com `fonte` preenchida, e `gate.spec_aprovada_confere` é `true`.
15. Todo ambiente tem `runtime_observado` e `dependencias_externas`, e toda entrada ignorada relevante é verificável e íntegra antes e depois.
16. Nenhum achado de categoria protegida muda de categoria nem fica em `sugestao` enquanto `aberto`.
17. Todo evento `severidade` tem `evidencias` que existem no objeto.

O CI do PR roda as suítes de sempre, e nenhuma delas é afetada.

## Passos de produção
nenhum

## Riscos e dúvidas
- **O ADR invadir a #134:** ele define o formato e as regras, não os passos do `revisar` nem os nomes de seção do PR. Onde o objeto fica guardado está explicitamente fora.
- **Esquema grande demais para a primeira implementação:** a #134 pode implementar um subconjunto, mas o ADR só passa a `aceito` com a conformidade demonstrada.
- **Conferência da árvore com custo nos projetos com muitos arquivos ignorados:** o `status` sem `--ignored` cobre o candidato. Os ignorados entram só pela lista de temporários e pelas `entradas_ignoradas` do ambiente.

## Histórico
- 2026-11-28: criação.
- 2026-11-28: ajuste antes da aprovação, a pedido do usuário (R01–R06):
  - **R01:** invalidação acumulativa, com o reaproveitamento como passo separado;
  - **R02:** severidade separada do estado de resolução;
  - **R03:** escopo das dependências da afirmação, existência e comportamento, globs e queda conservadora;
  - **R04:** veredito, validade e gate;
  - **R05:** proveniência configurada e observada;
  - **R06:** escrita temporária, conferência da árvore e garantia técnica.

  Também foram registradas as três decisões aprovadas (armazenamento, arquivos sensíveis e promoção a `aceito`), refeitos os exemplos e acrescentada a tabela de cenários adversariais. CAs alterados: CA1 a CA7 e CA9, todos preservados e ampliados. Nenhum foi incluído ou removido.
- 2026-11-28: aprovada pelo usuário no SHA `210819b192f7d39495ae65ea086a008c8805f6a0`, sem mudança de conteúdo. O ADR 0024 continua `proposto`.
- 2026-11-29: mudança (alterar). Na segunda rodada de correção, autorizada pelo usuário, foram resolvidos os achados importantes A1 a A5 da revisão independente e aplicadas as sugestões 1 a 5, com as decisões do usuário. A base foi atualizada para `78dba96` (0.67.0, SPEC-251 integrada), sem colisão entre o ADR 0023 e o 0024. CAs: incluídos nenhum; removidos nenhum; alterados CA2, CA3, CA4, CA5 e CA7. Implementação afetada: sem código na branch. A aprovação anterior não cobria este conteúdo; a label `spec-aprovada` foi removida para a reaprovação.
- 2026-11-29: reaprovada explicitamente pelo usuário no SHA `c9cabe11f2ee8fc9686548492184e031bf2717b7` (blob da spec `5f3ca480b75a34afa9da94c71bc13703199a487f`, ADR 0024 `643823da1b6f47772078d121720579e339b14853`), sem mudança de conteúdo. A reaprovação não vale para alterações futuras. O ADR 0024 continua `proposto`.
