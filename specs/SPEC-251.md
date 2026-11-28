# SPEC-251: feat: adiciona executor programático codex para etapas da fábrica

**Issue:** [#251](https://github.com/ftenorio99/fabrica/issues/251) · **PRD:** F1, F2, F9, F10 · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G

**Status:** aprovada · **Atualizada em:** 2026-11-28

## Contexto

A Fabrica 0.66.0, no commit `9831c5bf748479aad0839d6481b34bea02b38a4f`, incorpora B1, SPEC-246 e SPEC-245. A distribuição nativa, a descoberta de Skills na worktree e a resolução por etapa já foram verificadas offline. Falta uma entrada programática opt-in que execute uma tentativa Codex local e preserve fatos para o futuro normalizador.

## Objetivo

Executar uma tentativa explícita de `codex exec` para uma etapa em worktree existente, com configuração por projeto, supervisão de processo e artefatos restritos.

## Comportamento esperado

1. O chamador informa `codex`, etapa, issue, clone e worktree gerenciada. A Fabrica valida os argumentos, a identidade Git e a política de execução.
2. O resolvedor da SPEC-245 lê a configuração v1 da worktree. O executor usa o modelo resolvido e passa o esforço somente quando presente.
3. O executor inicia uma tentativa diretamente, por argv, com cwd e `--cd` na raiz da worktree. Envia um bootstrap confiável por stdin e fecha o canal.
4. O supervisor captura stdout e stderr em paralelo, registra o término observado e publica o recibo de captura. A etapa pode ter emitido JSONL incompleto ou inválido. O executor preserva os bytes recebidos sem interpretá-los.
5. O chamador recebe um identificador quando a captura finaliza. Retornos nativos e sinais ficam no recibo. Avanço da issue, mudanças no GitHub e interpretação do resultado ficam fora desta entrega.

## Telas

nenhuma (Interface: não)

## Critérios de aceite

| ID | Critério | Verificação |
|---|---|---|
| CA1 | Runtime literal `codex` é obrigatório nas quatro etapas. Ausência do binário, sinais de outras sessões e binários concorrentes não provocam seleção implícita, fallback ou execução do Claude. | Fakes de Codex e das outras CLIs gravam invocações. Cobrir runtime omitido, inválido e sessão herdada. Confirmar contratos da fachada e detecção atuais. |
| CA2 | Somente worktree registrada para a issue e vinculada ao clone esperado é aceita. O processo recebe cwd exato. | Git local descartável com clone principal, worktree válida, outra issue, outro common dir, subpasta, symlink e diretório substituído antes do spawn. Comparar listagens antes e depois. |
| CA3 | O resolvedor v1 é a fonte do modelo e effort. Sem effort, omitir override. | Inspecionar argv em sucesso e conferir ausência de spawn em configuração inválida. Cobrir modelo iniciado por hífen, aspas, barras, controles e entrada que não pode ser serializada em TOML. |
| CA4 | Bootstrap usa referência validada da issue e Skill fixada à distribuição confiável. O conteúdo do projeto não pode substituir essa fonte. | Fakes capturam stdin. Testar as quatro etapas, Skill homônima no projeto, recurso ausente ou alterado, issue inválida e ausência de texto externo no prompt. |
| CA5 | Os dois fluxos são preservados byte a byte e o recibo versionado descreve a captura e o resultado observado. | Emissões simultâneas maiores que o buffer, registros truncados, stdout vazio, código nativo e sinal, colisão, modos, falta de espaço e falha de publicação. Confirmar retenção das evidências parciais. |
| CA6 | O supervisor distingue pré-exec, conclusão do filho, timeout e cancelamento comprovados. Uma tentativa por chamada, sem retry. | Relógio controlado e barreiras para a fronteira do prazo, corrida com término natural, sinais ao supervisor e só ao filho, filho que ignora TERM, descendente que retém canais, cota e erro de inicialização. Códigos 124, 130 e 143 sem evidência permanecem nativos. |
| CA7 | Política Linux local, opt-in e somente leitura é aplicada sem ampliação automática de permissões. O pacote Codex entrega a entrada sem degradar as distribuições existentes. | Fakes verificam argv, ambiente e efetivação dos pré-requisitos. Teste offline confere isolamento de rede, ausência de escrita remota e hooks ativos, empacotamento e suíte combinada aplicável. Evidência de configuração real da CLI fica limitada às verificações estruturais offline. |

## Fora de escopo

- B2.4 interpreta JSONL e produz Execution Result V1. B2.5 valida execução autenticada da Skill e os efeitos autorizados no GitHub.
- Dispatcher multi-runtime, `avancar`, Fase F, hooks Codex ativos, agentes personalizados, worktree Codex aninhada, automação remota, ativação de confiança, mudanças de autenticação e alterações nas outras CLIs.
- Fachada Claude, normalizador Claude, coordenação B1, proteções compartilhadas da SPEC-246 e gates permanecem como integrados.

## Desenho técnico

**Arquivos e módulos:** criar `codex/exec-stage.py` e `codex/test-exec-stage.py` com biblioteca padrão. Atualizar `scripts/test-codex.sh`, o inventário explícito `codex/resources.json` e `docs/guias/codex.md`. Incluir no pacote apenas arquivos necessários à execução. Testes ficam fora do pacote. Na implementação, ajustar os manifestos em paridade conforme a main e a regra de versão. O resolvedor, a fachada e o dispatcher atuais são dependências preservadas.

**Dados:** diretório local por execução. Sem armazenamento remoto ou persistência adicional de métricas.

**Entrada proposta:**

```bash
python3 -I /pacote-confiavel/codex/exec-stage.py \
  --runtime codex --stage triagem --issue 42 \
  --clone /projetos/exemplo --worktree /projetos/exemplo/.worktrees/42 \
  --artifacts-root /var/tmp/fabrica-runs-operador --timeout-seconds 900
```

- `stage` aceita `triagem`, `spec`, `implementar` ou `revisar`. Issue é decimal positiva canônica, sem sinal, zeros à esquerda ou texto adicional. O timeout é inteiro positivo em segundos, explícito e representável pelo relógio do supervisor. Ausente, zero, negativo, fracionário ou fora da faixa representável é inválido. O exemplo de 900 segundos pertence ao chamador.
- Validar caminhos absolutos e a raiz Git, registro de worktrees e identidade do common dir. O chamador informa o clone esperado. A worktree deve ser exatamente `<clone>/.worktrees/<issue>`. Usar Git somente para leitura, com saída delimitada por NUL e sem overrides herdados de Git. Revalidar antes de iniciar e conferir a identidade do cwd no lançamento. Recusar inconsistência sem criar ou alterar worktree.
- Usar `codex/resolve-stage.py --runtime codex --stage <etapa> --project <worktree>` da mesma distribuição verificada. Validar sua saída para o pedido corrente. O effort informado vira valor de uma única chave TOML fixa, com serialização segura e nenhuma enumeração própria. O modelo vira um único argumento `--model=<id>`. Uma configuração inválida nunca recorre a configuração de outro runtime.

**Execução:** usar `codex -a never exec --json --color never --sandbox read-only --cd <worktree> --model=<id> [-c <override TOML>] -`. Resolver o caminho absoluto do binário em instalação examinada pelo operador, antes de criar o ambiente filho. Usar argv e stdin direto, sem shell. Preservar a checagem Git nativa e dispensar `--worktree`, `--trust`, bypasses e extensões ativas.

### Fronteira de confiança

- A Skill é o arquivo canônico da etapa distribuído no pacote verificado pelo operador. Fixar o pacote por origem e versão/hash, sob raiz confiável fora da worktree, validar os caminhos e ler os bytes dessa fonte. O bootstrap informa a etapa e o número e aponta explicitamente o recurso fixado. Uma Skill homônima, configuração ou caminho do projeto não define essa fonte. Ausência, link ou alteração do recurso autorizado impede a execução. Nenhum texto de issue, PR ou evento vai no prompt. Dados remotos, quando permitidos posteriormente, chegam por ferramenta conforme ADR 0008.
- Construir ambiente mínimo a partir da configuração dedicada do operador, com `CODEX_HOME` próprio e PATH de diretórios permitidos. Excluir diretório corrente e árvore da issue da busca por executáveis, marcadores de sessão Claude, OpenCode e Antigravity, wrappers, `BASH_ENV`, `ENV`, variáveis Git de redirecionamento e credenciais ambientes desnecessárias. Os testes usam instalação sem os demais runtimes. O adaptador jamais chama `harness.sh detect` para escolher binário.
- Perfil Linux local prevê sandbox somente leitura, aprovação nativa `never`, sem hooks Codex, MCP ou extensões executáveis. A política efetiva de configuração da CLI, inclusive camada de projeto e ferramentas, deve ser comprovada em ambiente controlado. Mantém-se a rede das ferramentas fechada e sem credenciais GitHub ou acesso a produção. Um sandbox somente leitura, por si, permite outros efeitos potenciais e nunca basta para autorizar a execução. Se não for possível demonstrar a configuração e a contenção exigidas, limitar o uso a fixtures. Credenciais de modelo, egress e operações GitHub exigem aceite próprio. O supervisor não habilita nem copia credenciais.

### Supervisão e limites

- Contar o prazo pelo relógio monotônico a partir do spawn. No instante do prazo, conferir o estado do processo principal antes de iniciar a parada. Um filho já concluído mantém a conclusão natural. Evidência causal exige evento do supervisor e ação de sinal observada, com origem e ordem registradas. Sinal recebido apenas pelo filho, código nativo ou passagem do relógio isolada não identifica a causa.
- Iniciar um grupo POSIX dedicado para o filho e seus descendentes. Ao vencer prazo ou receber SIGINT/SIGTERM do operador com tentativa ativa, enviar SIGTERM ao grupo, aguardar até **5 s** e enviar SIGKILL se ainda houver processos identificáveis do grupo. Usar a mesma contenção para falha de captura, registrando a causa de I/O separadamente. Manter a identidade do líder até concluir a atuação no grupo e nunca sinalizar um ID cuja associação à tentativa não esteja comprovada. Tentar colher o filho e drenar canais por até **2 s** após a conclusão ou escalonamento. Se o filho não terminar nesse prazo, registrar falha de supervisão com código nativo desconhecido e encaminhar a limpeza restante ao operador. Uma falha em enviar sinal ou em drenar os canais permanece explícita. Se término natural e parada competirem sem fato suficiente, preservar os fatos disponíveis para que B2.4 mantenha a causa desconhecida.
- O grupo controla o ciclo de vida dos processos que nele permanecem. Descendentes que se desacoplem exigem contenção do ambiente. Se o grupo não puder ser controlado ou os canais não fecharem, registrar a limitação e captura parcial quando descumprida a coleta. Uma execução seguida da perda do supervisor deixa as evidências parciais, sem retomada ou repetição automática.
- O help de 0.172.0 confirma o mecanismo de execução e captura, sem opções de teto universal de turnos, custo ou tempo para `exec`. Prazo local é tempo de supervisão, sem garantia de custo, cota ou cancelamento de trabalho no provedor. Erro de cota, rate limit ou autenticação permanece nos canais brutos. O executor faz uma única invocação e não controla tentativas internas da CLI ou do provedor.

### Artefatos e recibo de observação v1

Criar diretório exclusivo por tentativa, fora da worktree, em raiz do operador autorizada e sem links. Diretório em modo `0700` e arquivos em `0600`. Usar nomes fixos, criação exclusiva e referências à raiz/diretório fixado, preservando o pacote e tentativas anteriores. O processo agente não ganha permissão de escrita sobre a raiz. Atributos POSIX não isolam um leitor do mesmo UID por si.

| Artefato | Contrato |
|---|---|
| `stdout.jsonl` | Bytes nativos de stdout. Preservar linhas completas e fragmentos, inclusive fluxo vazio. |
| `stderr.log` | Bytes nativos de stderr. Diagnósticos do wrapper saem por seu próprio stderr sanitizado. |
| `observation.json` | Recibo independente de Execution Result V1, publicado pelo supervisor quando puder registrar a observação de forma íntegra. |

| Campo | Semântica |
|---|---|
| `version`, `run_id` | Inteiro `1` do recibo e identificador exclusivo opaco da tentativa. |
| `runtime`, `stage`, `issue` | Pedido validado, com runtime `codex` e issue numérica. |
| `duration_ms` | Duração monotônica inteira não negativa do processo iniciado, ou `null` quando não observada. |
| `started`, `exit_code`, `signal` | Spawn observado, código nativo normal ou sinal POSIX observado. Código e sinal são mutuamente exclusivos e podem ambos ser nulos quando desconhecidos. |
| `supervisor_event` | `null` ou objeto com `trigger` (`timeout`, `cancellation` ou `capture_failure`), `observed_ms` desde o spawn, `received_signal` (número POSIX ou `null`) e `actions` em ordem. Cada ação informa `signal`, `observed_ms` e `outcome` (`sent`, `no_target` ou `error`). `sent` registra aceitação do envio pelo sistema, sem garantir entrega a cada descendente. |
| `local_error` | `null` ou código fechado `invalid_configuration`, `unsupported_profile`, `spawn_failed`, `supervision_failed` ou `capture_failed`. Sem conteúdo de logs ou textos vindos do agente. |
| `capture` | `complete`, `partial` ou `not_started`. `complete` comprova a captura, não a validade semântica do JSONL. |
| `cli_version`, `cli_sha256` | Metadados opcionais, somente quando conhecidos por verificação da instalação. |

Se gravação, flush ou publicação falharem, sinalizar erro do executor e manter os bytes já persistidos. Publicar o recibo por arquivo transitório dentro da tentativa, sem sobrescrever outro recibo. Se a publicação de um diagnóstico parcial for possível após o spawn, indicar `partial`. Sem recibo final, a captura nunca conta como concluída. Manter as evidências até limpeza manual autorizada e manter os logs brutos fora do GitHub. Uma interrupção não autoriza sobrescrever diretório, retomar sessão ou executar de novo.

Saída do wrapper: `0` indica processo iniciado e recibo/captura finalizados, inclusive quando o processo teve saída nativa diferente de zero ou parada observada. Stdout contém apenas o identificador da tentativa. `2` indica recusa do pedido, configuração ou política anterior ao spawn. `1` indica falha de inicialização, supervisão ou captura. Em erro, stdout vazio e diagnóstico sanitizado, com identificador opaco se o diretório já tiver sido criado. Valores do wrapper não são estados de workflow.

**Decisões**

- Perfil somente leitura, rede das ferramentas fechada e sem acesso GitHub por padrão (recomendação da triagem). Abrir escrita agora impediria caracterizar a fronteira local separadamente.
- Skill fixada à distribuição verificada (recomendação da triagem). A precedência do catálogo não basta para validar a origem. Validar a invocação efetiva pelo modelo é parte de B2.5.
- Recibo factual separado do contrato normalizado (recomendação da triagem). Código nativo ou JSONL sozinho não demonstra ação causal do supervisor.
- Uma tentativa, prazo por chamada e logs brutos privados. Capturar duração e reter eventos nativos que possam conter consumo. B2.4 extrai métricas quando presentes. Nenhuma chamada extra ao modelo para relatório.

**Fontes da documentação**

- Codex CLI 0.172.0 — `codex --version`, `codex --help` e `codex exec --help` capturados no planejamento. [Modo não interativo](https://learn.chatgpt.com/docs/non-interactive-mode) · [Configuração](https://learn.chatgpt.com/docs/config-file/config-reference).
- Git 2.53.0 — `git worktree list --porcelain` e contrato do [ADR 0014](../docs/adr/0014-uma-worktree-por-issue.md). gh 2.105.0 — `scripts/check-gh.sh`, `gh issue create --help` e `gh issue view --help` para publicação desta SPEC.
- [SPEC-245](SPEC-245.md), [ADR 0022](../docs/adr/0022-distribuicao-e-selecao-codex.md), [ADR 0008](../docs/adr/0008-texto-externo-fora-do-prompt.md) e [Execution Result V1](../docs/propostas/fabrica-codex-evolution/docs/09-resultado-tecnico.md).

**ADR:** [0023](../docs/adr/0023-observacao-do-executor-codex.md), aceito no portão da SPEC.

### Definições do portão de aprovação

- A decisão aprova Linux local opt-in, somente leitura, aprovação nativa `never`, configuração Codex dedicada, prazo explícito obrigatório, 5 s para encerramento gracioso e até 2 s de coleta final. O recibo v1 é independente de Execution Result V1. Custódia e limpeza são manuais. A versão candidata é 0.67.0 enquanto a main estiver em 0.66.0.
- Distinguir configuração solicitada (argv), configuração efetiva da CLI e contenção observada de filesystem, rede e ferramentas. Fakes e argv provam apenas o pedido e o comportamento do adaptador. A entrada pública deve recusar execução enquanto o perfil efetivo e a contenção real não puderem ser comprovados. Enquanto isso, somente fixtures internas exercitam o lançamento. Nenhuma opção pública ou variável herdada libera o gate.
- Fixar e conferir a origem do binário, do resolvedor e da Skill sob instalação confiável, mantendo a identidade de leitura/uso e fechando a janela entre validação e lançamento. Delimitar quem controla instalação, worktree e artefatos. Revalidar a inscrição Git e testar troca do diretório, symlink e common dir incorreto. 0700/0600 protegem contra outros UIDs. Uma prova de que o agente não altera os artefatos ou o pacote exige uma fronteira adicional. Sem ela, vale a restrição a fixtures.
- Manter associação comprovada ao grupo durante TERM, KILL e coleta. Registrar falhas de supervisão e processos desacoplados como limitações da observação. Captura completa, JSONL válido e sucesso da etapa são estados distintos. Captura parcial e arquivos já gravados permanecem locais, sem recibo que ateste conclusão indevida, sobrescrita ou publicação automática.
- Preservar códigos do wrapper e fatos nativos, sem inferir causa a partir do código observado ou interpretar o JSONL. Timeout, cancelamento e falha de cota não geram retries. A invocação efetiva da Skill e a contenção da CLI real ficam para aceite próprio.

## Testes

- Criar fixtures sem credenciais ou rede, com fakes que reportam argv, stdin, cwd, ambiente, PID e sinais. Orientar cada asserção pelos CAs. Usar barreiras e relógio injetável ao provar a fronteira do prazo, com limite externo mesmo em testes de processo.
- Rodar `bash scripts/test-codex.sh`, a regressão aplicável de `scripts/test-stage-model.sh`, `scripts/test-harness.sh` e a suíte determinística combinada do CI. Reportar pulos e exclusões separadamente.
- Reaproveitar a evidência da SPEC-245 quando SHA dos recursos relevantes, CLI, entradas e ambiente forem equivalentes. Confirmar o novo conteúdo do pacote em ensaio estrutural offline. Esperar autorização de B2.5 para prova autenticada.

## Passos de produção

nenhum

## Riscos e dúvidas

- Confirmar o perfil Linux somente leitura e a forma de comprovar a procedência da instalação e seu perfil efetivo. Compatibilidade com outras versões da CLI, execução autenticada e confiança no catálogo durante execução pedem evidência própria.
- Confirmar os prazos de tolerância e drenagem propostos, o recibo v1 e a retenção manual. Grupos POSIX não contêm processos desacoplados. Ambiguidade causal e perda dos artefatos devem bloquear consumidores futuros.
- Logs podem carregar texto de ferramentas ou dados sensíveis. Confirmar responsável pela custódia e limpeza manual. O perfil não autoriza publicação automática.
- As Skills canônicas incluem comportamentos que podem depender de ferramentas indisponíveis no piloto local. Adaptação completa das ferramentas e autorização de efeitos externos permanecem em B2.5 ou entregas posteriores.

## Histórico

- 2026-11-28. Criação após aprovação da proposta arquitetural e triagem da issue #251.
- 2026-11-28. Aprovação humana de `e4caca59` com as definições registradas acima. CA1 a CA7 permanecem com as verificações originais.
