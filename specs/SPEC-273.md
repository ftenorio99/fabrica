# SPEC-273: feat: demonstra aquisição atômica de posse local por issue

**Issue:** [#273](https://github.com/ftenorio99/fabrica/issues/273) · **PRD:** requisito de concorrência por issue · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G
**Status:** rascunho · **Atualizada em:** 2026-11-30

## Contexto

O [PRD](../docs/prd.md#requisitos-não-funcionais) estabelece a coordenação por issue, e o [ADR 0014](../docs/adr/0014-uma-worktree-por-issue.md) faz as etapas reaproveitarem o mesmo checkout. Dois participantes trabalhando na mesma issue podem, por isso, tentar escrever na mesma worktree. A #273 especifica a entrega A da D1.1, uma prova em Linux com fixtures descartáveis. A [decisão do mantenedor](https://github.com/ftenorio99/fabrica/issues/273#issuecomment-7295686417) e a [última triagem](https://github.com/ftenorio99/fabrica/issues/273#issuecomment-7295724342) delimitam esta entrega e a validação posterior da entrega B.

## Objetivo

Demonstrar que, para uma issue em um mesmo diretório comum do Git, no máximo um participante cooperativo obtém autorização local de escrita por vez.

## Comportamento esperado

A prova usa um clone Git local descartável, uma worktree já registrada e uma raiz de estado privada da fixture. O mantenedor prepara a fixture e autoriza a inicialização explicitamente. Os quatro runtimes são representados como metadados opcionais, junto da sessão quando observável. A atribuição identifica a tarefa, o proprietário identifica uma instância escritora e a geração identifica a posse atual. Uma troca de sessão por si só não autoriza uma troca de proprietário.

| Pedido | Resultado observável |
|---|---|
| Sem opt-in | O fluxo legado não chama o helper nem cria estado. Uma chamada direta sem a autorização da fixture retorna `desativado`. |
| `init` | Consome uma autorização de inicialização de uma fixture nova e vincula o registro ao diretório comum canônico. Repetir com registro íntegro informa que já foi inicializado e preserva o estado. Ativação usada com registro ausente ou inválido retorna `indeterminado`. |
| `acquire` | Uma issue livre recebe proprietário e geração nova. Uma reserva existente retorna `conflito`, inclusive após o prazo ou a saída do proprietário. |
| `status` | Observa `livre`, `vigente`, `expirada` ou `indeterminado`. A checagem cooperativa de escrita só confirma `write_allowed` para o papel de escritor quando a posse está vigente e o proprietário e a geração conferem. O papel de julgador pode consultar o registro sem ganhar posse. |
| `renew` | Confirma proprietário, geração e vigência dentro da transação. Define o novo prazo a partir do instante da renovação, mantendo a geração e a atribuição. |
| `release` | Confirma proprietário, geração e vigência dentro da transação. Libera a reserva. A próxima aquisição recebe geração nova. |
| `transfer` | Exige registro íntegro, proprietário e geração anteriores esperados, declaração explícita do mantenedor de que reconciliou a posse anterior e interrompeu suas mutações, e identidade do novo proprietário. Troca o proprietário e a geração em uma transação. Preserva a atribuição da tarefa. A repetição com a geração anterior retorna `conflito`. |

O prazo vale enquanto `agora < vence_em`. No limite exato, ou depois dele, a verificação de escrita, a renovação e a liberação comum são recusadas. Se o relógio não for comparável, inclusive por troca de boot, a escrita e as mutações do protocolo são recusadas. Em caso de prazo vencido no mesmo boot, pode haver transferência explícita com a reserva ainda íntegra. Um pedido que tente trocar a atribuição durante a transferência é recusado. Uma nova tarefa começa por aquisição de um registro livre.

O helper lê a worktree e seus metadados Git. Uma recusa, expiração ou transferência preserva o HEAD, o índice, as mudanças nos arquivos rastreados e os arquivos não rastreados. A declaração do mantenedor é um fato fornecido à fixture. Ela não comprova por si só identidade ou autorização independente. A checagem de escrita representa um instante. Uma mudança de posse depois da consulta e antes da escrita só pode ser evitada pelos participantes que seguem o protocolo e param antes da transferência.

## Telas

nenhuma (Interface: não)

## Critérios de aceite

| ID | Critério | Verificação |
|---|---|---|
| CA1 | Sem opt-in, as entradas nativas preservam o caminho legado e nenhum estado de posse é criado. Uma fixture aceita Claude Code, Codex CLI, OpenCode e Antigravity como metadados, inclusive sessão ausente. | Unitário offline com sentinela de estado e regressões de worktree e de seleção de runtime. |
| CA2 | Uma fixture nova só fica ativa após `init` explícito. Repetir a inicialização de um registro íntegro preserva sua identidade e uma reserva existente. | Unitário com diretórios descartáveis, comparando a identidade e a posse antes e depois. |
| CA3 | Duas aquisições da mesma issue, liberadas por uma barreira, produzem um sucesso e um conflito, com uma só geração vigente. | Unitário com dois processos e consulta final em conexão independente. |
| CA4 | A espera acumulada por contenção tem teto de 2 s. No limite, o pedido termina com `contencao` e sem mudança de posse. | Unitário com uma conexão que mantém a trava além do teto, relógio observável e margem documentada para o escalonamento do processo. |
| CA5 | Clone principal, subdiretório, alias por symlink e worktree vinculada da fixture resolvem a mesma chave. Issue inválida, worktree divergente ou branch divergente são recusadas antes da mutação. | Unitário com Git local descartável, outro common dir e uma branch inesperada. Testar issue vazia, zero, valor negativo e ref inválida. |
| CA6 | Renovação e liberação com proprietário incorreto ou geração antiga são recusadas, com prazo e posse intactos. Uma liberação válida permite nova aquisição com geração diferente. | Unitário com G1 e G2, incluindo o caso em que o proprietário de G2 é igual ao de G1. |
| CA7 | Em `agora = vence_em - 1 ns` a posse está vigente. Em `agora = vence_em` e depois, ela mantém a reserva e recusa nova aquisição, escrita, renovação e liberação comum. Uma amostra de relógio inválida ou de época incompatível nunca autoriza escrita. | Unitário com relógio injetável e posse ainda associada a processo ativo. |
| CA8 | A saída do processo não libera a reserva. Após reconciliação explícita, `transfer` entrega uma geração nova ao novo proprietário com a mesma atribuição. G1 não pode renovar, liberar nem repetir a transferência sobre G2. | Unitário com subprocesso encerrado, declaração ausente, transferência válida e reenvio da geração anterior. |
| CA9 | Transferência para o mesmo proprietário ou com atribuição diferente é recusada sem mudar a reserva. | Unitário com ambos os pedidos e comparação de proprietário, geração, atribuição e prazo. |
| CA10 | O julgador em contexto independente, sobre um HEAD fixo, consulta o estado, recebe `write_allowed=false` e não adquire posse, inclusive quando apresenta os identificadores da posse vigente. | Unitário com fixture de julgador e comparação do registro antes e depois. |
| CA11 | Recusa, expiração e transferência preservam HEAD, a imagem do índice e os bytes de arquivos staged, unstaged e não rastreados. | Unitário com fixture Git que prepara e fotografa as quatro categorias antes de cada operação. |
| CA12 | Um registro ausente após ativação, ilegível, corrompido ou de versão incompatível retorna `indeterminado`. O helper recusa aquisição e mutações, não recria o registro e preserva o material encontrado. | Unitário com estado inválido fornecido pela fixture e verificação de ausência de criação ou reparo. |
| CA13 | Uma operação tem efeito integral após confirmação transacional. Uma falha de persistência que deixe o resultado incerto retorna `indeterminado`. O chamador suspende mutações até uma consulta compatível com o estado observado e reconciliação explícita. | Unitário com transação abortada e erro devolvido pela camada de persistência, conferindo estado anterior e ausência de repetição automática. |

## Fora de escopo

- Uso operacional em worktrees reais, integração com skills e dispatcher, mudança dos pontos de entrada nativos ou da política de capacidade.
- Contenção de escrita pelo SO, revogação técnica, escritor único obrigatório, coordenação entre clones ou máquinas e autorização para push, PR ou outros efeitos remotos.
- D1.2, recuperação automática da D2, aceites com CLIs reais e orçamento impeditivo P07.
- A campanha de falhas que pertence à entrega B. A tabela registra a fronteira dos 15 critérios iniciais da issue.

| Critérios originais | Cobertura da entrega A | Rastreabilidade da entrega B, dependente de A |
|---|---|---|
| 1–4 | CA3–CA6 e CA8 cobrem disputa, prazo, vínculo Git e proprietários ou gerações incorretos. | — |
| 5–6 | CA7–CA8 cobrem a suspensão da autorização no vencimento e a reserva após saída do processo. | Exercitar suspensão do sistema e mudança de boot com relógio controlado. |
| 7 | CA12 já recusa registro inválido e preserva o material. | Aprofundar os cenários de corrupção, incompatibilidade, indisponibilidade e reconciliação. |
| 8–11 | CA1 e CA8–CA11 cobrem transferência, julgador, preservação da árvore e regressão sem opt-in. | — |
| 12 | A atribuição é preservada na transferência, como parte do CA8. | Exercitar a fixture P07 com deduplicação por ID, manutenção de 1 de 2 após troca de sessão e posse, e avanço a 2 de 2 só com outra tentativa explicitamente autorizada. A contagem fica fora do helper. |
| 13 | CA2 e CA12 definem ativação explícita e recusa de recriação de registro perdido. | Provar disputa na inicialização e perda do registro depois de uma ativação observada. |
| 14–15 | CA13 exige transação, erro conservador e bloqueio de novas mutações na dúvida desde A. | Injetar resposta perdida após commit e interrupção na persistência. Conferir por consulta a transição completa ou o estado anterior, rejeitar repetição obsoleta e exercitar reconciliação quando houver incerteza. |

## Desenho técnico

**Arquivos e módulos:** prever `scripts/issue-ownership.py` para o helper interno e `scripts/test-issue-ownership.sh` para a entrada da suíte offline. Usar o contrato existente de `scripts/issue-worktree.sh` para localizar a worktree. A validação Git tem precedentes em `codex/exec-stage.py` e na SPEC-251. Atualizar o manual em `docs/` e a versão do plugin na implementação conforme `AGENTS.md`. A suíte nova entra pelo padrão `scripts/test-*.sh` do CI existente.

**Dados:** em uma raiz privada e estável da fixture, manter um descritor de ativação separado do banco. A preparação cria uma autorização de uso único vinculada à raiz e ao common dir esperado. `init` a consome por renomeação atômica no mesmo diretório e sincroniza o diretório antes de criar o banco. A autorização consumida identifica a ativação e permanece depois dela. Somente esse caminho cria a base. Se a preparação, o descritor ou o banco esperado estiverem ausentes, ambíguos ou incompatíveis, recusar. As operações normais jamais recriam a autorização ou abrem o banco em modo de criação. Um início incompleto continua indeterminado e exige uma decisão explícita fora do helper.

SQLite v1 mantém uma linha de metadados com versão, identidade da ativação, common dir e contador crescente de geração. A chave da posse é `(common_dir, issue)`, única, com a worktree e a branch esperadas, atribuição, proprietário, geração, referência de boot, prazo e, quando disponíveis, runtime e sessão. O ID de posse combina ativação e contador. O contador só avança na aquisição ou transferência confirmada, nunca é zerado na liberação e não reutiliza uma geração. Recusar ao esgotar o intervalo do contador.

**Interfaces:** chamadas internas das fixtures para `init`, `acquire`, `status`, `renew`, `release` e `transfer`. Cada pedido carrega a raiz da fixture, a issue positiva e, conforme a operação, o vínculo Git e os campos do participante. Solicitações incompletas recebem `entrada_invalida`. A resposta discrimina `ok`, `desativado`, `conflito`, `expirada`, `contencao` e `indeterminado`. Uma consulta inclui somente o estado e os identificadores necessários à reconciliação. `ok` para mutação só sai após o commit confirmado. O chamador cooperativo conserva a incerteza da tentativa até reconciliá-la, inclusive se houver troca de sessão.

**Decisões:**

- **Vínculo Git** (recomendação da triagem) — usar leitura do registro Git com `git worktree list --porcelain -z`, `git rev-parse --path-format=absolute --git-common-dir` e `git symbolic-ref HEAD`. Canonicalizar o caminho a partir de qualquer entrada válida da fixture. Confirmar o diretório comum, a worktree registrada para a issue e a ref da branch esperada antes da mutação. Executar Git sem overrides herdados de diretório, worktree ou índice. Provisionar worktrees no helper foi descartado por ampliar o escopo e as superfícies de mutação. [ADR 0014](../docs/adr/0014-uma-worktree-por-issue.md) · [SPEC-251](SPEC-251.md)
- **Persistência** — usar `sqlite3` da biblioteca padrão, journal de rollback `DELETE` e `synchronous=EXTRA` em filesystem local. Conferir identidade, esquema, invariantes e integridade antes de aceitar mutações. Abrir consultas em `mode=ro` e mutações em `mode=rw`. Fazer a verificação final de estado, alocação de geração e alteração na mesma transação `BEGIN IMMEDIATE`. Limitar a espera por bloqueios a um orçamento de 2 s que começa na primeira tentativa, sem reiniciar o orçamento no commit. Em erro conhecido anterior ao commit, reverter a transação. Quando não houver confirmação, retornar `indeterminado` e usar consulta independente antes de qualquer nova decisão. Durante a incerteza, preservar o registro e seus arquivos auxiliares para reconciliação. Um arquivo JSON com trava foi descartado porque exigiria implementar separadamente atomicidade, recuperação e controle de concorrência. [Transações SQLite](https://www.sqlite.org/lang_transaction.html) · [Configuração de sincronização](https://www.sqlite.org/pragma.html#pragma_synchronous) · [Modos de abertura](https://www.sqlite.org/uri.html)
- **Prazo** — fixar a validade em 60 s na prova. Guardar `time.clock_gettime_ns(time.CLOCK_BOOTTIME)` e a identidade do boot lida de `/proc/sys/kernel/random/boot_id`. Calcular o prazo depois da espera pela transação. Recusar amostra sem identidade, negativa, regressiva em relação à observação gravada ou de boot diferente. Descartar relógio de parede, sujeito a ajustes e inadequado para comparar épocas diferentes. [Relógios do Python](https://docs.python.org/3.14/library/time.html#time.CLOCK_BOOTTIME)
- **Transferência** — comparar proprietário e geração anteriores e exigir declaração de reconciliação do mantenedor antes de confirmar a troca na mesma transação. Descartar a aquisição automática após expiração ou saída do PID, pois o estado do trabalho local pode continuar pendente.

**Fontes da documentação:**

- Python 3.14.4 com SQLite 3.46.1 no ambiente de referência, conferidos localmente com `sys.version` e `sqlite3.sqlite_version`. O projeto usa Python 3 no CI, sem versão fixada para SQLite. [Biblioteca padrão](https://docs.python.org/3.14/library/sqlite3.html) · [SQLite](https://www.sqlite.org/lang_transaction.html)
- Git 2.53.0, ajuda local e padrões de consulta dos scripts existentes. gh 2.106.0, ajuda local de `gh issue comment --help` e `gh issue edit --help` para a publicação desta SPEC.

**ADR:** [0028 — Posse cooperativa local por issue](../docs/adr/0028-posse-cooperativa-local-por-issue.md), proposto neste portão.

## Testes

A implementação deve rodar a suíte offline de posse em Linux e as regressões `bash scripts/test-issue-worktree.sh`, `bash scripts/test-harness.sh` e `bash scripts/test-codex.sh`. A suíte de posse usa worktrees descartáveis já provisionadas, subprocessos com barreira e relógio controlável. Nenhum CA depende de publicação no GitHub, CLIs reais ou execução sobre uma worktree operacional.

## Passos de produção

nenhum

## Riscos e dúvidas

- A autorização cooperativa vale no instante da consulta. Um participante que ignore o protocolo ou a decisão do mantenedor ainda pode escrever na worktree.
- A confiança está no ambiente local e no provisionamento da fixture. A perda simultânea de toda a raiz de controle e do banco deixa esta ativação indeterminada. Criar uma fixture nova é outro experimento, sem continuidade de posse.
- A prova de falhas de persistência e a decisão de qualquer uso operacional exigem etapas próprias depois desta entrega.

## Histórico

- 2026-11-30: criação para a entrega A da D1.1, com rastreabilidade da entrega B.
