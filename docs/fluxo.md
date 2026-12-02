# Fluxo

Uma ideia vira produto em duas camadas:
- **Planejamento:** o PRD e o backlog, feitos uma vez e revistos quando o produto muda.
- **Ciclo de cada issue:** triagem, spec, implementação, revisão e merge, uma issue por vez.

```mermaid
flowchart TD
    prd["/fabrica:prd<br/>PRD em docs/prd.md"] --> backlog["/fabrica:backlog<br/>milestones e issues"]
    backlog --> puxar{{"Você aplica agente"}}
    puxar --> triagem["/fabrica:triagem"]
    triagem -->|perguntas| info{{"Você responde na issue"}}
    info --> triagem
    triagem --> spec["/fabrica:spec<br/>spec-pronta"]
    spec --> aprovar[["Portão: você aprova a spec<br/>spec-aprovada"]]
    triagem -->|atalho: spec curta<br/>spec-pronta| aprovar
    aprovar --> implementar["/fabrica:implementar"]
    implementar --> revisar["/fabrica:revisar<br/>PR e pronto-revisao"]
    revisar --> merge[["Portão: você revisa e faz o merge"]]

    classDef gate fill:#fde68a,stroke:#b45309,color:#000
    classDef user fill:#dbeafe,stroke:#1d4ed8,color:#000
    class aprovar,merge gate
    class puxar,info user
```

Os retângulos são etapas de agente, que você dispara com o comando. Os hexágonos são ações suas que destravam o fluxo. Os retângulos duplos em amarelo são os **portões humanos**: nenhum agente passa deles sem você.

## Quem age em cada etapa
| Etapa | Quem age | O que sai |
|---|---|---|
| PRD | você e o agente, em entrevista | `docs/prd.md` com funcionalidades (F1, F2…) e fatiamento em marcos |
| Backlog | agente, com a sua confirmação | milestones `M<n> · <nome>` e issues enxutas do marco atual e do seguinte |
| Puxar | você | a label `agente` numa issue de backlog |
| Triagem | agente | comentário de triagem, com o campo `Interface`; perguntas na issue só para o que ela não sabe recomendar, e as recomendações seguem para a spec; no [atalho](#atalho), a spec curta e a label `spec-pronta` |
| Spec | agente | `specs/SPEC-<nº>.md` na branch da issue e a label `spec-pronta`; numa issue com interface, a descrição de cada tela e, na primeira, também o `docs/design.md` do projeto ([ADR 0009](adr/0009-aprovacao-visual-sem-ferramenta-de-design.md)) |
| **Aprovar a spec** | **você** | a label `spec-aprovada`, que também confirma as recomendações que a triagem levou para a spec |
| Implementação | agente | código e testes na branch, verificações registradas |
| Revisão | agente | revisão contra a spec, PR com evidências e a label `pronto-revisao`; numa issue com interface, o PR mostra os screenshots de cada tela no celular e no computador ([guia](guias/telas-e-screenshots.md)) |
| **Merge** | **você** | squash na `main`; a issue fecha sozinha |

Você pode rodar cada etapa do agente pelo comando dela, ou deixar o [`/fabrica:avancar`](comandos.md#fabricaavancar-número-da-issue) executar as etapas em sequência. Ele para sozinho onde a tabela diz "você".

## Modelo por etapa
No Claude Code e no dispatcher, o `/fabrica:avancar` roda cada etapa no modelo que a [tabela da fábrica](../skills/avancar/modelos.md) dá para ela:

| Etapa | Modelo |
|---|---|
| Triagem | Sonnet |
| Spec | Opus, esforço médio |
| Implementação | o da label `modelo:haiku`, `modelo:sonnet` ou `modelo:opus` da issue (Sonnet sem label) |
| Revisão | Sonnet; Opus nas issues `modelo:opus` |

A triagem sugere a label pela complexidade da issue, e você pode trocá-la até aplicar `spec-aprovada`. A triagem fica fora do Opus porque é a primeira etapa a ler texto de issue, e o Opus segue instrução plantada em texto bem mais que o Sonnet. Se a implementação falha por qualidade, o `avancar` sobe o modelo da issue: Haiku passa para Sonnet na primeira falha e Sonnet passa para Opus na segunda. A decisão e as alternativas estão no [ADR 0013](adr/0013-modelo-por-etapa-e-por-issue.md).

No OpenCode e no Antigravity (detectado automaticamente ou via `FABRICA_HARNESS=antigravity`), a etapa roda no modelo da sessão: a tabela não é usada, a triagem não aplica `modelo:*` e não há escalonamento. A escolha é pela harness, não pela presença do binário `claude`, porque as ferramentas podem estar instaladas na mesma máquina.

As etapas que só leem ou rodam scripts (`/fabrica:status`, `/fabrica:metricas` e `/fabrica:setup`) declaram esforço médio no frontmatter da skill; as etapas da tabela acima não declaram esforço nem modelo no frontmatter, para não passar por cima dela.

Antes de liberar o PR, a revisão confere se a `main` avançou em arquivos que ele toca ou se há conflito e, nesses casos, atualiza a branch e espera o CI de novo ([`revisar`](../skills/revisar/SKILL.md#conferir-a-base)).

O revisor tem um teto de turnos. Uma revisão parcial, que parou no teto, não aprova nada: a revisão roda o revisor de novo uma vez e, se ele parar no teto outra vez, deixa o PR em rascunho e escala ([`revisar`](../skills/revisar/SKILL.md)).

Quando algo dá errado, o agente para, comenta na issue e aplica `escalonado`. Veja o guia [Issue escalonada](guias/issue-escalonada.md).

Quando a implementação ou a revisão dependem de uma ação sua fora do GitHub (criar uma conta, cadastrar um secret, gerar uma chave), o agente publica na issue uma checklist passo a passo e aplica `acao-externa`. Você faz os passos, marca os itens e retoma com `/fabrica:avancar`. Veja o guia [Ação externa](guias/acao-externa.md).

## Prova do bug
Numa issue de `fix`, o teste verde não basta: um teste que já passava antes da correção não prova que ela resolveu o problema. Por isso, a implementação reproduz a falha antes de corrigir, vê o teste novo falhar e roda a mesma reprodução depois ([`implementar`](../skills/implementar/SKILL.md)). O revisor confere que o teste falha sem a correção, sem mexer na branch nem na worktree ([`revisor`](../agents/revisor.md)), e o PR mostra o antes e o depois ([`revisar`](../skills/revisar/SKILL.md)). Quando o bug não pode ser reproduzido, o PR traz o motivo em "Para a sua revisão". Nos outros tipos de issue, nada disso é exigido.

## Primeira ida para produção
Produção fica fora do alcance dos agentes ([ADR 0006](adr/0006-producao-fora-do-alcance-do-agente.md)). Quando você decidir lançar o projeto, rode [`/fabrica:lancamento`](comandos.md#fabricalancamento-número-da-issue-de-runbook): ele confere o que dá para conferir no repositório e em dev ou homologação e abre uma issue de runbook com a checklist dos passos que você faz em produção, partindo dos "Passos de produção" das specs. A etapa fica fora do ciclo das issues e do `/fabrica:avancar`, e vale só para o primeiro lançamento. Veja o guia [Lançamento](guias/lancamento.md).

## Atalho
Uma issue pequena e sem ambiguidade não precisa da etapa de spec. Quando a triagem vê que a issue é pequena, simples ou de documentação, sem perguntas, sem arquivos sensíveis e sem interface, ela publica no próprio comentário uma **spec curta**, com o objetivo, os critérios de aceite, o que fica fora do escopo e o nome da branch, e aplica `spec-pronta`.

Os seus portões são os mesmos: você aprova a spec curta com `spec-aprovada`, e a issue segue para a implementação, a revisão e o merge como qualquer outra. Ela também conta para o limite de 3 em andamento.

Para tirar uma issue do atalho, comente na issue antes de aprovar. O próximo passo passa a ser o `/fabrica:spec`, que escreve a spec completa levando o seu comentário em conta. O critério está na [triagem](../skills/triagem/SKILL.md), e a decisão, no [ADR 0004](adr/0004-atalho-da-triagem-com-spec-curta.md).

## Uma worktree por issue
Cada issue com branch trabalha na própria worktree do git, em `<clone>/.worktrees/<nº>`. Assim, duas sessões, ou duas etapas do `/fabrica:avancar`, em issues diferentes do mesmo repositório nunca trocam a branch uma da outra, e o clone principal fica na branch em que você o deixou.
- **Quem cria:** a primeira etapa que precisa da branch (o `/fabrica:spec` ou, no atalho, o `/fabrica:implementar`). As seguintes reusam a mesma pasta.
- **Quem remove:** o merge é sempre seu, fora da fábrica. Por isso, o `/fabrica:spec`, o `/fabrica:implementar` e o `/fabrica:avancar` removem no começo as worktrees e as branches locais de um único PR mergeado, limpas e contidas nele. As de PR fechado sem merge e as de branch com mais de um PR ficam preservadas, com o motivo no relatório (`pr-fechado` ou `pr-ambiguo`), e uma worktree com trabalho não enviado nunca é removida sozinha. O `/fabrica:status` aponta as que sobraram. Esta limpeza ainda não confere destino, identidade do PR nem guarda ref de recuperação: num squash, os commits originais podem ficar sem ref local (#277), e o descarte explícito de PR fechado é da #278 ([ADR 0029](adr/0029-fechamento-de-pr-nao-autoriza-descarte.md)). Por isso a fábrica não promete segurança integral da limpeza após o merge.
- **Limite:** no máximo 3 worktrees de issue por clone, contando as specs ainda não aprovadas. Uma worktree preservada de PR fechado continua contando.
- **Arquivos fora do git:** um `.env` e afins não vão para a worktree. Liste no `.worktreeinclude` do clone, no mesmo formato do Claude Code, os arquivos ignorados que a worktree nova deve receber.
- **Dependências:** a worktree nova não tem `node_modules` nem outras dependências instaladas; o `make` do projeto decide como instalá-las.

O script é o `scripts/issue-worktree.sh`, e a decisão está no [ADR 0014](adr/0014-uma-worktree-por-issue.md). As mensagens do script estão em [Solução de problemas](solucao-de-problemas.md#a-etapa-parou-no-issue-worktreesh-ensure).

## Onde está o estado
Não existe arquivo de estado. O estado de cada issue é lido do GitHub:
- as labels;
- os comentários dos agentes, que começam com um marcador como `<!-- fabrica:spec -->`, e a checklist do comentário de ação externa;
- o PR da branch da issue;
- nas issues de backlog, a milestone `M<n>` e o marcador `<!-- fabrica:backlog item=<n> -->` no corpo, que dão o avanço por marco.

A tabela completa de estados, com quem age e o próximo passo de cada um, fica em [`skills/status/estados.md`](../skills/status/estados.md). O `/fabrica:status` aplica essa tabela e mostra o quadro.

## Lições aprendidas
O que dá errado no caminho fica registrado na hora, num comentário de lição na issue, com a label `licao`:
- **Pelos agentes:** a triagem, a implementação e a revisão registram uma lição quando param para perguntar, escalam, precisam de várias rodadas de correção, desviam do desenho da spec ou deixam um achado sério sem corrigir.
- **Por você:** com [`/fabrica:licao`](comandos.md#fabricalicao-donoreponúmero-texto-da-lição), numa issue ou num PR.

A lição não muda o estado da issue. O `/fabrica:status` conta as lições desde o último marco fechado, e a busca pela label `licao` reúne todas. O [`/fabrica:retro`](comandos.md#fabricaretro-repositório) lê as lições ainda não consideradas, junto com os escalonamentos e os seus pedidos nos PRs, e propõe mudanças no fabrica. As lições que ele considera ganham a linha `Retro` e não voltam na próxima retrospectiva. O formato e os gatilhos estão em [`skills/licao/formato.md`](../skills/licao/formato.md).

## Planejamento em ondas
O backlog não cria todas as issues de uma vez:
- **Milestones:** todas existem desde o início.
- **Issues:** só o marco atual e o seguinte ganham issues.
- **Avanço:** quando o marco atual está perto de fechar, o `/fabrica:status` avisa para rodar o `/fabrica:backlog` de novo, e a janela avança.

Veja [Fechar um marco](guias/fechar-marco.md) e a seção "Backlog" de [`estados.md`](../skills/status/estados.md).
