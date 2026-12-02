# SPEC-273: feat: demonstra aquisição atômica de posse local por issue

**Issue:** [#273](https://github.com/ftenorio99/fabrica/issues/273) · **PRD:** requisito de concorrência por issue · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G
**Status:** rascunho · **Atualizada em:** 2026-11-30

## Contexto

O [PRD](../docs/prd.md#requisitos-não-funcionais) estabelece a coordenação por issue, e o [ADR 0014](../docs/adr/0014-uma-worktree-por-issue.md) faz as etapas reaproveitarem o mesmo checkout. Dois participantes trabalhando na mesma issue podem, por isso, tentar escrever na mesma worktree. A #273 especifica a entrega A da D1.1, uma prova em Linux com fixtures descartáveis. A [decisão do mantenedor](https://github.com/ftenorio99/fabrica/issues/273#issuecomment-7295686417) e a [última triagem](https://github.com/ftenorio99/fabrica/issues/273#issuecomment-7295724342) delimitam esta entrega e a validação posterior da entrega B.

## Objetivo

Demonstrar que, para uma issue em um mesmo diretório comum do Git, no máximo um participante cooperativo obtém autorização local de escrita por vez.

## Comportamento esperado

A prova usa um clone Git local descartável, uma worktree já registrada e uma única raiz de estado privada no diretório comum canônico do Git. O mantenedor prepara a fixture e autoriza a inicialização explicitamente nessa raiz. Os quatro runtimes são representados como metadados opcionais, junto da sessão quando observável. A atribuição identifica a tarefa, o proprietário identifica uma instância escritora e a geração identifica a posse atual. Uma troca de sessão por si só não autoriza uma troca de proprietário.

| Pedido | Resultado observável |
|---|---|
| Sem opt-in | O fluxo legado não chama o helper nem cria estado. Uma chamada direta sem a autorização da fixture retorna `desativado`. |
| `init` | Consome a autorização de uso único na raiz canônica sem substituir uma ativação existente. Repetir com registro íntegro e relógio comparável retorna `ok` com indicação de reutilização, preservando ativação, contador e reservas. Ativação usada com registro ausente ou inválido retorna `indeterminado`. |
| `acquire` | Uma issue livre, num registro íntegro e com relógio comparável, recebe proprietário e geração nova. Uma reserva existente retorna `conflito`, inclusive após o prazo no mesmo boot ou a saída do proprietário. |
| `status` | Retorna `ok` com estado `livre`, `vigente` ou `expirada` quando consegue confirmar o estado. A checagem só confirma `write_allowed` para o papel de escritor, com posse vigente, proprietário e geração correspondentes. Estado incerto retorna `indeterminado` e `write_allowed=false`. |
| `renew` | Confirma proprietário, geração e vigência dentro da transação. Define o novo prazo a partir da amostra usada na transação, mantendo a ativação, a geração e a atribuição. |
| `release` | Confirma proprietário, geração e vigência dentro da transação. Libera a reserva. A próxima aquisição recebe geração nova. |
| `transfer` | Exige registro íntegro, proprietário e geração anteriores esperados, declaração explícita do mantenedor de que reconciliou a posse anterior e interrompeu suas mutações, e identidade do novo proprietário. Troca o proprietário e a geração em uma transação. Preserva a atribuição da tarefa. A repetição com a geração anterior retorna `conflito`. |

A vigência é avaliada com a amostra tomada após a obtenção do bloqueio transacional e a releitura da posse, imediatamente antes da decisão de mutação. O prazo vale enquanto `agora < vence_em`. No limite exato, ou depois dele, a consulta recusa autorização de escrita e `renew` e `release` retornam `expirada` para o proprietário e a geração corretos. A expiração no mesmo boot admite transferência explícita com a reserva íntegra. Se o boot mudou ou o relógio perdeu comparabilidade, o estado é `indeterminado`, inclusive quando o registro mostra uma issue livre. Nessa condição, `acquire`, `renew`, `release` e `transfer` são recusados. A entrega A não troca a referência de boot nem recupera a ativação automaticamente. Uma nova tarefa começa por aquisição de um registro livre e comparável.

O julgador usa `status` com o papel declarado pela fixture, recebe `write_allowed=false` e tem pedidos de mutação rejeitados. O papel declarado e a reconciliação declarada pelo mantenedor são dados da prova, sem autenticação independente. O helper lê a worktree e seus metadados Git. Uma recusa, expiração ou transferência preserva o HEAD, o índice, as mudanças nos arquivos rastreados e os arquivos não rastreados. A checagem de escrita representa um instante. Cabe aos participantes cooperativos parar suas escritas antes de transferir a posse.

Se o helper não conseguir confirmar o resultado de uma transação, retorna `indeterminado`, preserva o material e encerra o pedido sem repeti-lo. A consulta de reconciliação abre outra conexão e relata o estado que consegue observar. O chamador cooperativo suspende novas mutações do protocolo e escritas na worktree até que a consulta e a reconciliação explícita esclareçam o resultado. Uma resposta de consulta, por si só, não retoma o trabalho. Essa pausa pertence ao chamador e sua passagem de contexto, sem bloqueio global, registro persistente adicional ou contenção de escrita pelo sistema operacional.

## Telas

nenhuma (Interface: não)

## Critérios de aceite

| ID | Critério | Verificação |
|---|---|---|
| CA1 | Sem opt-in, as entradas nativas preservam o caminho legado e nenhum estado de posse é criado. Uma fixture aceita Claude Code, Codex CLI, OpenCode e Antigravity como metadados, inclusive sessão ausente. | Unitário offline com sentinela de estado e regressões de worktree e de seleção de runtime. |
| CA2 | Uma fixture nova só fica ativa após `init` explícito. Com ativação existente, inclusive diante de outra autorização de inicialização, o descritor de ativação, o contador e a reserva são preservados. | Unitário com inicialização e repetição sequenciais. Conferir o descritor byte a byte e o contador e a posse por consulta independente. |
| CA3 | Duas aquisições da mesma issue, liberadas por uma barreira, produzem um sucesso e um conflito, com uma só geração vigente. | Unitário com dois processos e consulta final em conexão independente. |
| CA4 | A espera acumulada por contenção tem teto de 2 s. No limite, o pedido termina com `contencao` e sem mudança de posse. | Unitário com uma conexão que mantém a trava além do teto, relógio observável e margem documentada para o escalonamento do processo. |
| CA5 | Clone principal, subdiretório, alias por symlink e worktree vinculada da fixture resolvem a mesma chave. Issue inválida, worktree divergente ou branch divergente são recusadas antes da mutação. | Unitário com Git local descartável, outro common dir e uma branch inesperada. Testar issue vazia, zero, valor negativo e ref inválida. |
| CA6 | Renovação e liberação com proprietário incorreto ou geração antiga são recusadas, com prazo e posse intactos. Uma liberação válida permite nova aquisição com geração diferente. | Unitário com G1 e G2, incluindo o caso em que o proprietário de G2 é igual ao de G1. |
| CA7 | No mesmo boot, em `agora = vence_em - 1 ns` a posse está vigente. Em `agora = vence_em` e depois, ela mantém a reserva e recusa nova aquisição, escrita, renovação e liberação comum. A transferência explícita continua possível. | Unitário com relógio injetável, posse ainda associada a processo ativo e valor cruzando o limite enquanto aguarda a transação. |
| CA8 | A saída do processo não libera a reserva. Após reconciliação explícita, `transfer` entrega uma geração nova ao novo proprietário com a mesma atribuição. G1 não pode renovar, liberar nem repetir a transferência sobre G2. | Unitário com subprocesso encerrado, declaração ausente, transferência válida e reenvio da geração anterior. |
| CA9 | Transferência para o mesmo proprietário ou com atribuição diferente é recusada sem mudar a reserva. | Unitário com ambos os pedidos e comparação de proprietário, geração, atribuição e prazo. |
| CA10 | O julgador em contexto independente, sobre um HEAD fixo, consulta o estado, recebe `write_allowed=false` e tem mutações recusadas com `papel_nao_autorizado`, inclusive quando apresenta os identificadores da posse vigente. | Unitário com fixture de julgador, tentativa de aquisição, renovação, liberação e transferência, e comparação do registro antes e depois. |
| CA11 | Recusa, expiração e transferência preservam HEAD, a imagem do índice e os bytes de arquivos staged, unstaged e não rastreados. | Unitário com fixture Git que prepara e fotografa as quatro categorias antes de cada operação. |
| CA12 | Um registro ausente após ativação, ilegível, corrompido ou de versão incompatível retorna `indeterminado`. O helper recusa aquisição e mutações, não recria o registro e preserva o material encontrado. | Unitário com estado inválido fornecido pela fixture e verificação de ausência de criação ou reparo. |
| CA13 | O helper retorna sucesso só depois da confirmação transacional. Sem confirmação, retorna `indeterminado` sem repetir a chamada. Uma consulta independente pode observar o estado confirmado ou continuar reportando incerteza. | Unitário com conexão independente, transação confirmada e falha de confirmação simulada na interface de persistência. Conferir o código, o estado persistido e a contagem de operações. |
| CA14 | Duas raízes candidatas para a mesma issue e o mesmo common dir canônico resultam em uma única autoridade. Só a raiz derivada do common dir pode adquirir, mesmo que a raiz alternativa apresente um descritor e banco válidos copiados da primeira. | Unitário com clone e worktree, duas raízes candidatas e dois pedidos de aquisição. Primeiro, o pedido alternativo recebe `entrada_invalida` e preserva ambos os registros e contadores. Depois, o pedido canônico registra uma única geração. |
| CA15 | Com boot diferente ou amostra incomparável, consulta retorna `indeterminado` com `write_allowed=false` e as quatro operações de posse retornam `indeterminado`. A identidade de ativação, o boot original, o contador e as reservas são preservados. | Unitário com amostra injetada de outra época e relógio inválido, incluindo issue livre e issue reservada. Conferir que nenhuma mutação foi gravada. |
| CA16 | Ao receber `indeterminado`, o chamador da fixture suspende mutações do protocolo e escritas na worktree. Uma consulta conclusiva sem reconciliação explícita mantém a pausa. | Unitário com uma resposta incerta simulada, sentinela de escrita e contadores de chamadas. Conferir ausência de repetição ou nova escrita, consulta independente durante a pausa e retomada de nova decisão só após consulta conclusiva e reconciliação explícita. |

## Fora de escopo

- Uso operacional em worktrees reais, integração com skills e dispatcher, mudança dos pontos de entrada nativos ou da política de capacidade.
- Contenção de escrita pelo SO, revogação técnica, escritor único obrigatório, coordenação entre clones ou máquinas e autorização para push, PR ou outros efeitos remotos.
- D1.2, recuperação automática da D2, aceites com CLIs reais e orçamento impeditivo P07.
- A campanha de falhas que pertence à entrega B. A tabela registra a fronteira dos 15 critérios iniciais da issue.

| Critérios originais | Cobertura da entrega A | Rastreabilidade da entrega B, dependente de A |
|---|---|---|
| 1–4 | CA3–CA6, CA8 e CA14 cobrem disputa, prazo, autoridade única, vínculo Git e proprietários ou gerações incorretos. | — |
| 5–6 | CA7–CA8 cobrem expiração e reserva após a saída do processo. CA15 caracteriza a recusa com relógio incomparável desde A. | Aprofundar a prova de suspensão e mudança de boot e o procedimento de reconciliação para uma referência temporal incompatível. |
| 7 | CA12 já recusa registro inválido e preserva o material. | Aprofundar os cenários de corrupção, incompatibilidade, indisponibilidade e reconciliação. |
| 8–11 | CA1 e CA8–CA11 cobrem transferência, julgador, preservação da árvore e regressão sem opt-in. | — |
| 12 | A atribuição é preservada na transferência, como parte do CA8. | Exercitar a fixture P07 com deduplicação por ID, manutenção de 1 de 2 após troca de sessão e posse, e avanço a 2 de 2 só com outra tentativa explicitamente autorizada. A contagem fica fora do helper. |
| 13 | CA2, CA12 e CA14 cobrem ativação explícita sem sobrescrita, autoridade única e recusa de recriação de registro perdido. | Provar disputa na inicialização e perda do registro depois de uma ativação observada. |
| 14–15 | CA13 verifica confirmação transacional, resposta conservadora e consulta independente. CA16 prova a pausa cooperativa na fixture. | Injetar resposta perdida após commit e interrupção na persistência. Conferir a transição completa ou o estado anterior e exercitar repetição obsoleta, troca de sessão e reconciliação sob incerteza. |

## Desenho técnico

**Arquivos e módulos:** prever `scripts/issue-ownership.py` para o helper interno e `scripts/test-issue-ownership.sh` para a entrada da suíte offline. Usar o contrato existente de `scripts/issue-worktree.sh` para localizar a worktree. A validação Git tem precedentes em `codex/exec-stage.py` e na SPEC-251. Atualizar o manual em `docs/` e a versão do plugin na implementação conforme `AGENTS.md`. A suíte nova entra pelo padrão `scripts/test-*.sh` do CI existente.

**Dados:** derivar a única raiz válida como `<common-dir-canônico>/fabrica/ownership-v1`. A partir de qualquer entrada Git válida, resolver primeiro o common dir físico da fixture e conferir que os componentes da raiz e os arquivos de controle esperados são reais, sem redirecionamento por symlinks. Uma raiz apresentada pelo chamador serve somente como asserção de igualdade com a localização derivada. Se divergir, recusar antes de abrir ou criar qualquer estado. Vincular a autorização, o descritor e a base ao mesmo common dir e à mesma identidade de ativação.

A preparação da fixture deixa uma autorização de inicialização de uso único na raiz derivada. Somente com autorização válida e sem ativação ou banco existente, `init` pode consumi-la, renomeando-a para o nome fixo do descritor consumido com `renameat2(RENAME_NOREPLACE)` no mesmo diretório. Se a origem desaparecer ou o destino já existir durante a tentativa, reler o estado a partir da raiz canônica sem sobrescrever o descritor. Se a operação sem substituição estiver indisponível, retornar `indeterminado`. Sincronizar o diretório após o consumo antes de criar a base. O descritor permanece após a ativação. Ausência ou divergência entre descritor consumido e base, ou inicialização incompleta, produz `indeterminado`, sem sobrescrita, reativação ou recriação. As operações normais jamais recriam a autorização ou abrem o banco em modo de criação.

SQLite v1 mantém uma linha de metadados com versão, identidade da ativação, common dir, boot da ativação, última amostra gravada e contador crescente de geração. A chave da posse é `(common_dir, issue)`, única, com a worktree e a branch esperadas, atribuição, proprietário, geração, prazo e, quando disponíveis, runtime e sessão. O ID de posse combina ativação e contador. O contador só avança na aquisição ou transferência confirmada, nunca é zerado na liberação e não reutiliza uma geração. Recusar ao esgotar o intervalo do contador. Nenhum erro ou troca de boot redefine a ativação, o boot de referência ou o contador.

**Interfaces:** chamadas internas das fixtures para `init`, `acquire`, `status`, `renew`, `release` e `transfer`. O pedido carrega um contexto Git da fixture e, quando se aplica à posse, issue positiva, vínculo Git e campos do participante. A consulta retorna o estado, os identificadores necessários à reconciliação e o indicador `write_allowed`. Só `status` pode confirmar esse indicador. Os demais pedidos retornam um código e, em caso de sucesso, a identidade resultante quando aplicável.

| Código | Condição |
|---|---|
| `ok` | Consulta conclusiva, mutação com commit confirmado ou inicialização repetida sem alteração de estado. |
| `desativado` | Sem opt-in para a prova. |
| `entrada_invalida` | Entrada incompleta, raiz alternativa, vínculo Git divergente ou tentativa de transferir para o mesmo proprietário ou com outra atribuição. |
| `papel_nao_autorizado` | O julgador declarado solicita uma mutação. |
| `conflito` | Reserva já existe, proprietário ou geração esperada diverge, ou falta a confirmação explícita exigida na transferência. |
| `expirada` | Proprietário e geração correspondem, mas a renovação ou liberação ocorre no limite ou depois dele no mesmo boot. |
| `contencao` | O teto de espera por bloqueio foi atingido e é possível confirmar que o pedido não foi aplicado. |
| `indeterminado` | Registro inválido ou indisponível, tempo incomparável ou resultado transacional sem confirmação. Prevalece sobre inferências de posse a partir de dados incompletos. |

**Decisões:**

- **Vínculo Git** (recomendação da triagem) — usar leitura do registro Git com `git worktree list --porcelain -z`, `git rev-parse --path-format=absolute --git-common-dir` e `git symbolic-ref HEAD`. Canonicalizar o caminho a partir de qualquer entrada válida da fixture. Confirmar o diretório comum, a worktree registrada para a issue e a ref da branch esperada antes da mutação. Executar Git sem overrides herdados de diretório, worktree ou índice. Provisionar worktrees no helper foi descartado por ampliar o escopo e as superfícies de mutação. [ADR 0014](../docs/adr/0014-uma-worktree-por-issue.md) · [SPEC-251](SPEC-251.md)
- **Autoridade única** — derivar a localização do common dir canônico e usar consumo sem substituição para a ativação. Uma localização escolhida por chamada permitiria duas bases independentes para a mesma issue. O repositório já usa publicação sem sobrescrita em Linux. [Empacotador Codex](../codex/build-plugin.py)
- **Persistência** — usar `sqlite3` da biblioteca padrão, journal de rollback `DELETE` e `synchronous=EXTRA` em filesystem local. Conferir identidade, esquema, invariantes e integridade antes de aceitar mutações. Abrir a consulta independente em `mode=ro` e mutações em `mode=rw`. Fazer a verificação final de estado, alocação de geração e alteração na mesma transação `BEGIN IMMEDIATE`. Limitar a espera por bloqueios a um orçamento de 2 s que começa na primeira tentativa, sem reiniciar o orçamento no commit. Em erro conhecido anterior ao commit, reverter a transação. Sem confirmação, retornar `indeterminado` e preservar o registro e seus arquivos auxiliares para reconciliação. Um arquivo JSON com trava foi descartado porque exigiria implementar separadamente atomicidade, recuperação e controle de concorrência. [Transações SQLite](https://www.sqlite.org/lang_transaction.html) · [Configuração de sincronização](https://www.sqlite.org/pragma.html#pragma_synchronous) · [Modos de abertura](https://www.sqlite.org/uri.html)
- **Prazo** — fixar a validade em 60 s na prova. Registrar a identidade do boot lida de `/proc/sys/kernel/random/boot_id` na ativação, antes de haver reservas. Amostrar `time.clock_gettime_ns(time.CLOCK_BOOTTIME)` dentro da transação, depois da espera e da leitura do estado. Gravar a amostra com as mutações confirmadas. Recusar amostra sem identidade, negativa, regressiva em relação à última amostra gravada ou de boot diferente. Descartar relógio de parede, sujeito a ajustes e inadequado para comparar épocas diferentes. [Relógios do Python](https://docs.python.org/3.14/library/time.html#time.CLOCK_BOOTTIME)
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
- A confiança está no ambiente local e no provisionamento da fixture. A perda simultânea da raiz de controle e do banco deixa a ativação indeterminada. O helper não restaura uma autorização de inicialização perdida. Um novo experimento exige outro clone descartável, com common dir próprio.
- A prova de falhas de persistência e a decisão de qualquer uso operacional exigem etapas próprias depois desta entrega.

## Histórico

- 2026-11-30: criação para a entrega A da D1.1, com rastreabilidade da entrega B.
- 2026-11-30: ajusta a autoridade por common dir, a recusa em boot incompatível e a pausa cooperativa após incerteza transacional. Revisados CA2, CA7, CA10 e CA13 e incluídos CA14–CA16, com rastreabilidade atualizada. [Revisão do mantenedor](https://github.com/ftenorio99/fabrica/issues/273#issuecomment-7296437254)
