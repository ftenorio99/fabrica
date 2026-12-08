# Comandos

Cada etapa é uma skill que você pode chamar como `/fabrica:<nome>`. O harness também pode invocar as etapas do fluxo e fazer consultas dentro do escopo autorizado. Veja [Invocação de skills](principios.md#invocação-de-skills).

## `/fabrica:prd [ideia do produto em uma frase]`
- **Quando:** no início de um projeto, ou quando o escopo do produto mudar.
- **O que faz:** conduz uma entrevista em rodadas (problema, objetivo, escopo, restrições, riscos) e escreve o PRD, com funcionalidades numeradas (F1, F2…), regras de borda de horário e infraestrutura quando aplicáveis, e um fatiamento em marcos `M<n>`.
- **PRD que já existe:** é a baseline do produto. Antes de escrever, o `/fabrica:prd` classifica cada mudança (incluir, excluir ou alterar) e mostra o impacto nas issues do GitHub, com a ação indicada para cada uma. Para um item cuja issue foi fechada como "not planned", a ação indicada é reabri-la, se o item continua no PRD; a reabertura é sua. Você aceita, rejeita ou adia cada mudança, e só as aceitas entram no PRD. Todas, com o motivo, ficam registradas na tabela "Mudanças" do histórico.
- **Lê:** as regras do projeto (`AGENTS.md`; num projeto não migrado, `CLAUDE.md`), `README.md` e o que existir em `docs/`. Ao atualizar, lê também as issues e os PRs do repositório.
- **Cria:** `docs/prd.md`, sem commit; oferece um PR na branch `docs/prd`. Ao criar o PRD, cria também as labels do repositório. Ao atualizar, não mexe em labels nem em issues.
- **Labels:** não aplica labels em issues. Próximo passo, depois do merge: `/fabrica:backlog`.
- Detalhes: [`skills/prd/SKILL.md`](../skills/prd/SKILL.md).

## `/fabrica:backlog`
- **Quando:** depois do merge do PRD, quando o marco atual estiver perto de fechar ou quando o PRD mudar.
- **O que faz:** compara o fatiamento do PRD com o GitHub e mostra um plano. Só aplica o que você confirmar. Se você aplicar sem os possíveis pares, cada um ganha um comentário de recusa e não volta nas execuções seguintes; para desfazer a recusa, apague o comentário.
- **Lê:** o `docs/prd.md` da `main` ou, com um PR `docs/backlog` aberto, o da branch desse PR com a `main` mesclada; as milestones e todas as issues do repositório.
- **Cria:** as milestones `M<n> · <nome>`; issues enxutas, com o marcador `fabrica:backlog`, só para o marco atual e o seguinte; e um PR `docs/backlog` que anota no PRD o número de cada issue.
- **Labels:** cria as issues com `enhancement`, se a label existir. Não aplica `agente`: puxar a issue é com você.
- Detalhes: [`skills/backlog/SKILL.md`](../skills/backlog/SKILL.md).

## `/fabrica:setup [<dono>/<repo>]`
Prepara labels, hooks Git, isolamento e CI de PR. A instalação dos hooks e a criação do CI onde ainda não existe usam as confirmações descritas na [skill de setup](../skills/setup/SKILL.md). Quem usa o dispatcher existente encontra a manutenção no [guia legado](https://github.com/ftenorio99/fabrica/blob/2072908262daafdaa8a609c4d7b4b3b66dd09e58/docs/guias/dispatcher.md).

## `/fabrica:pesquisar <questão técnica> [recorte autorizado]`

Investiga uma decisão com ou sem issue. Você pode cadastrar uma projeção de leitura nas instruções pessoais do harness e autorizar seu uso na sessão. Sem acesso ao Vault, a etapa pode recorrer ao projeto e a fontes públicas. [Configurar o corpus](guias/pesquisa.md).

## `/fabrica:triagem <número da issue>`
- **Quando:** numa issue com `agente` que ainda não foi triada, ou depois de você responder as perguntas da triagem.
- **O que faz:** classifica tipo, classe e tamanho, liga a issue ao PRD, ao documento de escopo que as regras do projeto indicam (ex.: uma story) e às dependências, e procura lacunas que só você pode responder. Um documento de escopo que falta na issue ou no repositório é lacuna. Pergunta só o que não sabe recomendar: uma escolha em aberto para a qual a triagem tem uma recomendação apoiada numa fonte (a issue, o PRD, um ADR, uma spec, o código ou uma convenção do repositório) vai no comentário como recomendação e segue para a spec, onde você a confirma ao aprovar.
- **Lê:** a issue e os comentários, as regras do projeto (`AGENTS.md`; num projeto não migrado, `CLAUDE.md`) e, de forma seletiva, as seções ligadas à issue em `docs/prd.md`, specs, ADRs e código provável; carrega o modelo da spec curta apenas quando a issue cabe no atalho.
- **Cria:** um comentário de triagem na issue, que sempre diz se a issue tem interface (algo que o usuário final vê na tela; na dúvida, sim) e se ela cabe no [atalho](fluxo.md#atalho), e por quê. Uma issue com interface não cabe no atalho, porque a descrição das telas é parte da spec completa ([guia](guias/telas-e-screenshots.md)). No atalho, o comentário traz uma spec curta, com o objetivo, os critérios de aceite, o que fica fora do escopo e o nome da branch, e a triagem aplica `spec-pronta`. Não escreve código nem cria a branch.
- **Labels:** aplica `precisa-info` quando há perguntas e a remove quando não há. No atalho, aplica `spec-pronta`.
- Detalhes: [`skills/triagem/SKILL.md`](../skills/triagem/SKILL.md).

## `/fabrica:spec <número da issue> [ajustes pedidos]`
- **Quando:** numa issue triada e sem perguntas abertas, ou para ajustar uma spec que você ainda não aprovou. Numa issue no atalho, quando você comenta antes de aprovar: o comentário tira a issue do atalho, e a spec completa substitui a spec curta.
- **Ajustes:** vêm dos seus comentários na issue depois do último comentário de spec (no atalho, depois da triagem). O texto depois do número é opcional e soma com eles. Sem comentário novo nem texto, a spec não muda e a etapa avisa que não há ajuste pedido. O `/fabrica:avancar` passa só o número ([ADR 0008](adr/0008-texto-externo-fora-do-prompt.md)).
- **O que faz:** antes de escrever, confere que o documento de escopo da triagem (ex.: uma story, quando as regras do projeto pedem) existe na `main`; se não existe, não escreve a spec e pede o arquivo na issue com `precisa-info`. Depois, escreve a spec com critérios de aceite verificáveis (CA1, CA2…) e o desenho técnico. Um CA que não tem como ser verificado antes do merge vem marcado `depois do merge`, com o motivo. Nas regras com limite ou com dado herdado, a spec diz o que acontece nos casos de borda e cobre cada um com um CA. Quando a spec tem CA de ponta a ponta, ela traz também CAs adversariais, verificados por `e2e`: ID de outro usuário, entrada vazia ou maliciosa, sessão expirada, duplo envio e abuso de limite, os que se aplicam ao fluxo, com os que não se aplicam listados numa linha, com o motivo.
- O desenho técnico rastreia quem produz e quem consome o formato ou símbolo que muda, registra o destino de arquivos substituídos e confere se recursos novos de execução chegam ao deploy. Veja [Arquivos e módulos na skill](../skills/spec/SKILL.md#4-escrever).
- **Lê:** a issue e a triagem, com as recomendações que ela levou para a spec, que viram decisões para você confirmar, as regras do projeto (`AGENTS.md`; num projeto não migrado, `CLAUDE.md`) e, de forma seletiva, as seções pertinentes de PRD, ADRs, specs e código a tocar; carrega as regras condicionais de interface/telas, casos adversariais, bibliotecas/`gh` e ajuste de spec aprovada/atalho sob demanda. Quando o desenho técnico cita flags ou campos `--json` do `gh`, confere-os na ajuda do `gh` instalado (`gh <comando> --help`).
- **Cria:** a branch `<tipo>/<nº>-<descrição>`, na [worktree da issue](fluxo.md#uma-worktree-por-issue) `<clone>/.worktrees/<nº>`, `specs/SPEC-<nº>.md` (e um ADR, se a decisão vale para além da issue) e um comentário com o resumo. Na primeira issue com interface de um projeto sem `docs/design.md`, cria o design system a partir de `templates/design.md` e lista as escolhas visuais para você confirmar; um `docs/design.md` que já existe vale como está ([ADR 0009](adr/0009-aprovacao-visual-sem-ferramenta-de-design.md)). Numa issue com interface, a seção `## Telas` descreve cada tela (rota, o que aparece, ações e estados); sem interface, ela diz `nenhuma (Interface: não)` ([guia](guias/telas-e-screenshots.md)).
- **Spec já aprovada:** para mudá-la, remova `spec-aprovada` antes. O ajuste registra no histórico da spec o tipo, o motivo e os CAs incluídos, removidos e alterados, e o comentário na issue aponta o código da branch que esses CAs tocam.
- **Labels:** aplica `spec-pronta`. Se surgir uma lacuna de negócio, aplica `precisa-info` e remove `spec-pronta`. Nunca aplica `spec-aprovada`, que é sua.
- Detalhes: [`skills/spec/SKILL.md`](../skills/spec/SKILL.md).

## `/fabrica:implementar <número da issue>`
- **Quando:** depois que você aplicou `spec-aprovada`.
- **O que faz:** implementa só o que a spec pede, com testes de cada critério, `make lint`, `make test`, o `make e2e` quando a spec tem CA de ponta a ponta e as verificações manuais. A verificação de integração (banco, Docker, navegador) roda na própria etapa, nos dois modos de isolamento; quando o ambiente não a roda, ela fica para o CI do PR ([ADR 0011](adr/0011-verificacao-de-integracao-na-etapa.md)). Numa spec com telas, cria no projeto o alvo `make screenshots`, se ele falta, e o roda depois do `make e2e` ([guia](guias/telas-e-screenshots.md)). Sem `.fabrica/isolamento.txt`, segue e avisa para rodar o `/fabrica:setup`. Respeita o limite de 3 issues em andamento. Termina chamando a etapa de revisão.
- **Lê:** a spec aprovada (no atalho, a spec curta da triagem), as regras do projeto (`AGENTS.md`; num projeto não migrado, `CLAUDE.md`), o código que será tocado e a documentação das bibliotecas.
- **Cria:** commits na branch da issue, na [worktree da issue](fluxo.md#uma-worktree-por-issue). No atalho, cria também a branch e a worktree, com o nome que a triagem anunciou.
- **Labels:** remove `escalonado` ao retomar. Aplica `escalonado` quando para por falha ou por um desvio da spec que você precisa decidir. Quando depende de uma ação sua fora do GitHub (criar conta, cadastrar secret, gerar chave), publica uma checklist na issue e aplica `acao-externa`, que sai quando você marca todos os itens e a etapa retoma ([Ação externa](guias/acao-externa.md)).
- Detalhes: [`skills/implementar/SKILL.md`](../skills/implementar/SKILL.md).

## `/fabrica:revisar <número da issue>`
- **Quando:** chamada pela implementação, ou de novo depois que você comentar pedidos no PR.
- **O que faz:** usa um revisor independente para conferir cada critério da SPEC, corrige os achados procedentes e reúne a evidência no PR. Trata os seus pedidos que cabem na SPEC, confere a base do PR e verifica o CI aplicável ao commit revisado. Pendências de CI mantêm o PR fora da fila de revisão humana. Numa SPEC com telas, destaca as capturas pertinentes na descrição do PR. [CI do PR](guias/ci-do-pr.md#espera-na-revisão), [telas](guias/telas-e-screenshots.md).
- **Teto do revisor:** o subagente revisor para depois de 80 turnos (`maxTurns` em [`agents/revisor.md`](../agents/revisor.md)). Uma revisão que atinge o teto volta marcada como parcial e não vale como aprovação: a etapa chama o revisor de novo uma vez e, se ele parar no teto outra vez, deixa o PR em rascunho e aplica `escalonado`.
- **Lê:** a spec (no atalho, a spec curta da triagem, com a linha "Fora do escopo"), os ADRs que ela cita, as regras do projeto (`AGENTS.md`; num projeto não migrado, `CLAUDE.md`), o diff da branch contra a `main` e os seus comentários no PR.
- **Cria:** o PR com a evidência de cada critério, ou atualiza a descrição de um PR que já existe, e um comentário no PR com o que foi feito em cada pedido seu.
- **Labels:** aplica `pronto-revisao` e remove `escalonado`. Se sobrar pendência, ou se um pedido seu mudar a spec, aplica `escalonado` em vez de `pronto-revisao`; com pendência da revisão, o PR fica como rascunho. Como a implementação, aplica `acao-externa` quando depende de uma ação sua fora do GitHub, como um secret que o CI precisa ([Ação externa](guias/acao-externa.md)).
- Detalhes: [`skills/revisar/SKILL.md`](../skills/revisar/SKILL.md).

## `/fabrica:avancar [número da issue]`
Avança uma issue no repositório atual até o próximo portão humano usando coleta mínima e o leitor determinístico `scripts/issue-state.py`, preservando os portões de segurança, a completude das consultas e o fallback condicional em `estados.md`. Usa o modelo e o esforço da sessão, lê o estado novamente a cada passagem e para quando precisar de decisão humana, houver falha, consulta inconclusiva ou o trabalho não avançar. Veja a [skill Avançar](../skills/avancar/SKILL.md).

## `/fabrica:status [repositório]`
- **Quando:** a qualquer momento, para saber o que falta e quem age.
- **O que faz:** mostra o que espera você, as ações externas pendentes (com quantos passos você já marcou), o que espera agente (com o comando e o diretório), o avanço dos marcos, a próxima issue a puxar e os alertas. Numa issue no [atalho](fluxo.md#atalho), o próximo passo aponta para a spec curta no comentário de triagem. Há um alerta para o PR esperando a sua revisão que ficou atrás da `main` em arquivos que ele toca, ou em conflito. Um dos alertas é o de requisito instável: um F com 3 ou mais mudanças aceitas no histórico do PRD.
- **Contexto e esforço:** roda num subagente (`context: fork` no frontmatter), em esforço médio, e a sua sessão espera o resultado no mesmo turno. Os comandos `gh` e a saída deles ficam no subagente; na sua sessão chega só o quadro completo. O subagente não vê a conversa: diga o repositório no argumento, em vez de "aquele repo de antes".
- **Lê:** as issues com `agente`, os comentários dos agentes, os PRs, o backlog, as milestones, o PRD e as issues e PRs com `licao` dos seus repositórios.
- **Cria:** nada. Só lê.
- Detalhes: [`skills/status/SKILL.md`](../skills/status/SKILL.md).

## `/fabrica:metricas [repositório] [período] [período de comparação]`
- **Quando:** para saber como a fábrica está indo, ou se uma mudança nela melhorou o fluxo.
- **O que faz:** para issues entregues no período, mostra consumo conhecido, total verificável e cobertura por etapa, contador, runtime e modelo. Uma soma conhecida pode cobrir só parte da issue. O total integral precisa de inventário exaustivo e medidas compatíveis. Valores ausentes aparecem como `não medido` ou `null` no JSON. Runtime e modelo configurados aparecem em campos próprios.
- **Tempos e custos:** a timeline preserva tempo de fluxo e espera nos portões. A janela do marcador legado, a duração de execução e a coleta têm proveniência própria. A fila exige intervalos e cobertura compatíveis. O relatório separa estimativa informada, estimativa calculada e cobrança comprovada. Tokens não representam cota de assinatura.
- **Fontes e comparação:** lê marcadores históricos. A entrada local aceita artefatos sanitizados e vinculados pelo operador, inclusive Usage Record v1 e observações cumulativas de sessão. Com dois períodos inclusivos, mostra diferenças descritivas com cobertura e, quando há evidência de equivalência, compara a eficiência. Preserva os indicadores de fluxo e pós-merge.
- **Relatório local:** use `python3 skills/metricas/costs.py --diagnostic coleta.json` para JSON, `--format text` para texto detalhado ou `--format text --summary` para o resumo usado no chat. O resumo indica os itens omitidos e agrupa lacunas e diagnósticos. A chamada histórica de dois arquivos continua disponível.
- **Referências:** os relatórios usam rótulos opacos locais ao recorte para identificadores e rótulos fornecidos por fontes externas. Os rótulos mantêm as ligações dentro do relatório e podem mudar com o recorte. Valores tipados, como números, instantes UTC e nomes canônicos de contadores, conservam sua forma. O conjunto de entrada fica sob custódia do operador.
- **Contexto e esforço:** roda num subagente (`context: fork` no frontmatter), em esforço médio, e a sua sessão espera o resultado no mesmo turno. Os comandos `gh` e a saída deles ficam no subagente; na sua sessão chega só o relatório completo. O subagente não vê a conversa: diga o repositório no argumento, em vez de "aquele repo de antes".
- **Lê:** as issues fechadas com `agente`, a linha do tempo das labels de cada uma, os comentários dos agentes, os PRs (incluindo os revertidos no período) e as issues de `bug` abertas no período.
- **Cria:** nada. Só lê.
- Detalhes: [`skills/metricas/SKILL.md`](../skills/metricas/SKILL.md).

## `/fabrica:retro [repositório]`
- **Quando:** ao fechar um marco, ou quando você quiser saber o que mudar na fábrica.
- **O que faz:** desde o último marco fechado (ou nos últimos 30 dias), junta o que deu errado: as lições ainda não consideradas, os escalonamentos, as issues com mais de uma rodada de triagem ou de spec e os seus pedidos nos PRs comparados com o que o revisor tinha apontado. Agrupa em padrões, cada um com as evidências e uma proposta de mudança num arquivo do fabrica. Você escolhe quais viram issue no fabrica, revê o texto e confirma. A comparação com o revisor é um julgamento da skill e aparece como "provável".
- **Lê:** as issues com `agente`, os comentários, a linha do tempo das labels e os PRs dos seus repositórios, e as issues que retrospectivas anteriores criaram no fabrica.
- **Cria:** com a sua confirmação, as issues no fabrica, sem `agente`, e a linha `Retro` nas lições consideradas, para elas não voltarem na próxima retrospectiva. Não edita o fabrica.
- Detalhes: [`skills/retro/SKILL.md`](../skills/retro/SKILL.md).

## `/fabrica:lancamento [número da issue de runbook]`
- **Quando:** quando você decidir levar o projeto para produção pela primeira vez. Rode no clone do repositório. A etapa fica fora do `/fabrica:avancar`: o momento é seu.
- **O que faz:** sem argumento, confere o projeto sem tocar em produção (padrões de produção, `.env` de produção fora do git, chaves de teste na configuração de deploy, variáveis do `.env.example`, migrações, testes e e2e contra dev ou homologação, testes de isolamento entre usuários e issues ainda no fluxo) e abre uma issue de runbook com o resultado de cada conferência e uma checklist dos passos que você faz em produção: os bloqueios que as conferências acharam, o backup, as chaves, as migrações, os "Passos de produção" das specs, o isolamento entre contas e o teste de ponta a ponta com casos adversariais. Com o número da issue de runbook e a checklist toda marcada, fecha o runbook. Não gera outro runbook depois do primeiro lançamento; um runbook fechado como "not planned" é descartado e não conta.
- **Lê:** as regras do projeto (`AGENTS.md`; num projeto não migrado, `CLAUDE.md`), `.fabrica/producao.txt`, `.gitignore`, `.env.example`, a configuração de deploy, as migrações, os testes, as specs da branch padrão e as issues com `agente`. Nunca lê `.env.production*` nem os secrets do provedor.
- **Cria:** a issue de runbook, sem `agente`, com o comentário de ação da checklist; na retomada, o comentário "Lançamento concluído", e fecha a issue. Não cria branch, PR nem commit.
- **Labels:** cria a issue com `acao-externa` e a remove quando você marca todos os passos ([Lançamento](guias/lancamento.md)).
- Detalhes: [`skills/lancamento/SKILL.md`](../skills/lancamento/SKILL.md).

## `/fabrica:licao [<dono>/<repo>#]<número> <texto da lição>`
- **Quando:** quando você quiser anotar algo que deu errado, ou que vale lembrar na retrospectiva, numa issue ou num PR.
- **O que faz:** organiza o seu texto no formato de lição (o que aconteceu, causa provável, ação sugerida e origem), mostra o resultado e só publica depois que você confirma. Campos que o texto não preenche ficam "não informado". Sem número, pergunta o destino. Com `<dono>/<repo>#<nº>`, registra em outro repositório, como uma lição sobre a fábrica vista no kairo.
- **Lê:** o seu texto e o título da issue ou PR de destino.
- **Cria:** um comentário de lição no destino. Ele não muda o estado da issue.
- **Labels:** aplica `licao` no destino.
- Detalhes: [`skills/licao/SKILL.md`](../skills/licao/SKILL.md) e o formato comum em [`skills/licao/formato.md`](../skills/licao/formato.md).
