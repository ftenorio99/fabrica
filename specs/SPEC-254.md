# SPEC-254: docs: define o contrato de revisão agnóstico de runtime

**Issue:** #254 · **PRD:** nenhuma funcionalidade direta (toca F6 e F10) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** M
**Status:** rascunho · **Atualizada em:** 2026-11-28

## Contexto
A revisão da fábrica é um fluxo em texto de skill (`skills/revisar/SKILL.md` com o subagente `agents/revisor.md`). Ela responde em Markdown livre, e só os CAs têm ID estável. O [ADR multi-runtime proposto](../docs/propostas/fabrica-codex-evolution/docs/02-adr-multi-runtime.md) prevê um ADR de revisão. A #134, a #133, a #211, a #139 e a B3 precisam de um formato comum antes de mexer nas skills. A issue é a proposta P04 da auditoria do backlog de 2026-11-28, com baseline em `origin/main` `9831c5b` (0.66.0).

## Objetivo
A fábrica passa a ter um ADR `proposto` com os papéis, o esquema versionado do resultado da revisão (Review Result v1), as regras de invalidação e de revisão incremental e o piso de severidade, sem nenhuma mudança de comportamento.

## Comportamento esperado
- Quem lê o ADR 0024 sabe quem pode julgar, verificar e publicar numa revisão, em qualquer runtime, e o que cada papel não pode fazer.
- Quem implementar a #134, a #133, a #211, a #139 ou a B3 encontra no ADR os campos, os estados, os IDs e as regras de invalidação, com dois exemplos JSON que passam na leitura de um parser.
- Nenhuma skill, agente, script, hook ou workflow muda: o `revisor` e o `/fabrica:revisar` seguem como na `main`.

## Telas
nenhuma (Interface: não)

## Critérios de aceite
| ID | Critério | Verificação |
|---|---|---|
| CA1 | Existe `docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md` com `**Status:** proposto` e `**Origem:** issue #254`. Nenhum outro arquivo de ADR com o prefixo `0024-` ou `0023-` é criado nesta branch. | manual — `ls docs/adr/0023-* docs/adr/0024-*` e `head -3` do arquivo |
| CA2 | O ADR tem uma tabela com os papéis julgador, verificador e coordenação, e cada um tem as colunas "Faz", "Não faz" e "Produz". O texto diz que só a coordenação escreve (commit, push, comentário, label), que o julgador não é a sessão que implementou e que `spec-aprovada`, `pronto-revisao` e merge continuam sendo portões do usuário. | manual — leitura da seção "1. Papéis e autoridade" |
| CA3 | O ADR define o esquema do Review Result v1 numa tabela de campos com `kind`, `version`, `head`, `base`, `ambientes`, `evidencias`, `evidencias_invalidadas`, `cas`, `dod`, `achados`, `expansoes`, `piso` e `veredito`. Ele tem uma seção que o distingue do Execution Result v1, com os dois objetos de `version` próprio e sem mistura. | manual — `grep -c` de cada campo e leitura da seção "9." |
| CA4 | O ADR traz dois exemplos em blocos ```` ```json ````: uma primeira rodada (`modo: completa`) e uma rodada incremental (`modo: incremental`) com pelo menos uma expansão `impacto-transitivo` e um achado novo que a cita. Os dois blocos passam no `json.loads`, e toda evidência citada por um CA ou achado existe na lista `evidencias` do mesmo bloco. | manual — script Python de uma linha que extrai os blocos, faz o `json.loads` e confere as referências |
| CA5 | O ADR tem uma tabela de invalidação, avaliada de cima para baixo, com linhas para head mudado no `escopo`, base com `sobreposicao` ou `conflito` (pelo `base-drift.sh`), ambiente mudado, run do CI de outro head, head reescrito, spec alterada e anotação do `implementar`. A última linha diz quando a evidência é reaproveitada. | manual — leitura da seção "4." |
| CA6 | O ADR define a rodada incremental, com a entrada que a coordenação entrega, o escopo base, a análise de impacto transitivo, a expansão com `motivo` e a regra de que achado novo fora do intervalo só vale citando uma expansão. Ele lista também as condições que forçam a volta à rodada completa. | manual — leitura da seção "5." |
| CA7 | O ADR tem um piso obrigatório que nenhuma rodada pula (CAs com evidência válida, achados abertos reavaliados, varredura de segurança, sinais de atalho, CI e base). Ele diz que achado `seguranca` ou `correcao` não é rebaixado por custo, tamanho do diff ou rodadas, e que só o julgador rebaixa, sempre com motivo. | manual — leitura das seções "6." e "7." |
| CA8 | O ADR tem uma seção "Compatibilidade" com uma linha para cada um destes: ADR 0011, ADR 0019, ADR 0020, SPEC-135, a tabela de CAs do `revisor` (com a correspondência dos valores de "Atendido") e a paridade entre `agents/revisor.md` e `agy-agents/revisor.md`. | manual — leitura da seção |
| CA9 | A branch muda só `docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md` e `specs/SPEC-254.md`. A `version` do `.claude-plugin/plugin.json` não muda. | manual — `git diff --name-only origin/main...HEAD` |

## Fora de escopo
- Implementar o ciclo de revisão em qualquer runtime (B3).
- Rodadas incrementais no `/fabrica:revisar` e no `revisor` (#134).
- Medir o diff e mudar a severidade no `revisor` (#133).
- O arquivo da DoD por projeto (#211) e o bloco visível dos comentários (#139).
- Modelo do revisor (#120).
- Alterar ADRs existentes, skills, agentes, scripts, testes e o manual em `docs/`. O ADR 0024 só complementa e cita os outros.
- Onde o objeto JSON fica guardado no PR, que fica para a #134 e a B3.

## Desenho técnico
**Arquivos e módulos:**
- `docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md` (novo), com o contrato completo e os exemplos;
- `specs/SPEC-254.md` (esta spec).

**Dados:** nenhum.

**Interfaces:** o Review Result v1, objeto JSON definido no ADR (`kind: "review_result"`, `version: 1`). Nenhum código o lê ou escreve nesta issue.

**Decisões:**
- **Número 0024 para o ADR (recomendação da triagem):** o 0023 já está em `docs/adr/0023-observacao-do-executor-codex.md` na branch `feat/251-executor-programatico-codex` (SPEC-251). Alternativa descartada: 0023, que colide.
- **Papéis lógicos, não processos (recomendação da triagem):** a mesma execução pode acumular o julgador e o verificador desde que não escreva, como o `revisor` faz hoje. Alternativa descartada: processos separados, que quebrariam o `revisor` atual sem ganho de independência.
- **JSON versionado com nome próprio, `review_result` v1 (recomendação da triagem):** segue o precedente do Execution Result v1. O Markdown do PR é uma projeção. Alternativa descartada: só Markdown.
- **IDs `A<n>` para achados, `E<n>` para evidências, `X<n>` para expansões e `D<n>` para itens de DoD (recomendação da triagem para `A<n>`, vinda da #134):** os IDs valem dentro do PR e não são reaproveitados. Alternativa descartada: hash do local.
- **Severidades atuais mais um campo `categoria` (recomendação da triagem):** a categoria (`seguranca`, `correcao`, `excesso`, `dod`…) carrega o que a #133 e a #211 precisam. Alternativa descartada: uma escala nova.
- **Invalidação por `escopo` declarado (recomendação da triagem):** usa a interseção de caminhos, a mesma lógica do `base-drift.sh`. Suítes inteiras declaram `["*"]`, e uma evidência sem escopo cai a cada head. Alternativa descartada: invalidar tudo a cada head.
- **A troca de modelo ou de runtime do julgador não invalida evidência determinística:** a evidência depende do head, da base e do ambiente de verificação, não de quem julga. Alternativa descartada: rodada completa a cada troca de modelo, que puniria a subida de modelo do `avancar` (ADR 0013).
- **Base `atras-sem-sobreposicao` não invalida:** mantém a regra da SPEC-135, em que esse caso não exige atualização. Alternativa descartada: invalidar a cada avanço da `main`.
- **Item de DoD `nao-atendido` sem exceção vira achado `bloqueante`:** é o requisito "item falhando bloqueia `pronto-revisao`" preservado na #211. Alternativa descartada: deixar a severidade para a #211.
- **Promoção a `aceito` no PR que primeiro implementar o esquema (#134 ou B3):** até lá, o contrato não tem consumidor que o prove. Alternativa descartada: `aceito` já no merge desta issue.

**Fontes da documentação:** nenhuma biblioteca. O ADR não cita flag nem campo `--json` do `gh`.

**ADR:** [docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md](../docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md)

## Testes
Não há código, então não há teste novo. Os CAs são conferidos à mão pelos comandos da coluna "Verificação". O CA4 usa:

```bash
python3 -c "import re,json;s=open('docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md').read();bs=re.findall(r'\`\`\`json\n(.*?)\`\`\`',s,re.S);os_=[json.loads(b) for b in bs];[print(o['modo'], sorted(({r for c in o['cas'] for r in c['evidencias']}|{r for a in o['achados'] for r in a['evidencias']})-{e['id'] for e in o['evidencias']})) for o in os_]"
```

A saída esperada é `completa []` e `incremental []`. O CI do PR roda as suítes de sempre, e nenhuma delas é afetada.

## Passos de produção
nenhum

## Riscos e dúvidas
- **O ADR invadir a #134:** ele define o formato e as regras, não os passos do `revisar` nem os nomes de seção do PR. Onde o objeto fica guardado está explicitamente fora.
- **Esquema grande demais para a primeira implementação:** a #134 pode implementar um subconjunto (achados, head e intervalo), desde que os campos obrigatórios existam, mesmo que vazios.

## Histórico
- 2026-11-28: criação.
