# ADR 0024: Contrato de revisão agnóstico de runtime

**Transição NEXT-005.** A Next delega a execução e o julgamento à sessão do harness. As decisões abaixo documentam o contexto histórico e os contratos preservados. Consulte a [distribuição da Next](../guias/distribuicao-next.md).

**Status:** proposto · **Data:** 2026-11-28 · **Origem:** issue #254

## Contexto
Hoje a revisão é um fluxo em texto de skill. O `/fabrica:revisar` chama o subagente `revisor` (`agents/revisor.md`, com o mesmo corpo em `agy-agents/revisor.md`), que julga a branch e roda `make lint`, `make test` e `make e2e`. Depois a skill corrige, faz commit e push, espera o CI, confere a base e publica. A resposta do revisor é um Markdown livre. Os únicos IDs estáveis são os dos critérios de aceite, e a rodada seguinte começa do zero.

O [ADR multi-runtime proposto](../propostas/fabrica-codex-evolution/docs/02-adr-multi-runtime.md) prevê um ADR de revisão que separe o julgamento, a verificação e a autoridade de publicação. Esse ADR complementa a [ADR 0011](0011-verificacao-de-integracao-na-etapa.md) e preserva a [ADR 0020](0020-screenshots-das-telas-numa-branch-orfa.md) e a SPEC-135. Com Claude Code, Codex, OpenCode e Antigravity rodando as etapas, cada runtime interpreta o Markdown à sua maneira.

Quatro issues dependem de um formato comum:
- a #134, de rodadas incrementais;
- a #133, de severidade sem rebaixar riscos;
- a #211, da DoD com verificação determinística;
- a #139, de runtime e modelo só com fonte confiável.

Sem esse formato, cada uma define o seu.

Já existe um contrato versionado vizinho, o **Execution Result v1** ([resultado técnico](../propostas/fabrica-codex-evolution/docs/09-resultado-tecnico.md), SPEC-247), mas ele descreve outra coisa: como terminou o processo de um runtime. Ele não diz se a mudança atende a spec.

## Decisão
A revisão passa a ter três papéis lógicos com autoridade fixa e um resultado versionado, o **Review Result v1**, que todo runtime lê e escreve igual.
- **Âncora:** cada evidência fica presa ao head, à base, ao ambiente e a um escopo de arquivos. Ela cai quando qualquer causa de invalidação se aplica.
- **Rodadas:** a partir da segunda, a revisão pode ser incremental, com expansão de escopo justificada e um piso que nunca é pulado.
- **Separação:** o julgamento (veredito), a validade do resultado e a autorização operacional para `pronto-revisao` são coisas separadas.
- **Usuário:** o contrato não substitui os portões dele.

### 1. Papéis e autoridade
Os papéis são lógicos, não processos. Uma mesma execução pode acumular o julgador e o verificador, como o `revisor` faz hoje, desde que preserve o isolamento e a autoridade de cada um (abaixo). A coordenação nunca acumula o papel de julgador.

| Papel | Faz | Não faz | Produz |
|---|---|---|---|
| **Julgador** | Lê a issue, a spec, as regras do projeto, o diff e as evidências sobre o head fixado. Decide o estado de cada CA, de cada item de DoD e de cada achado, define a severidade e o escopo da rodada e pede verificações. | Não altera o candidato: arquivos versionados, a spec, os CAs e os arquivos não versionados fora da lista de temporários. Não altera as evidências protegidas (as do verificador, do CI e do usuário e as de rodadas anteriores). Não faz commit nem push, não comenta e não muda labels. Não aceita afirmação de quem implementou como evidência, salvo a prova do bug que o `revisor` já admite com ressalva. | O Review Result da rodada, sem `validade` e `gate`. |
| **Verificador** | Roda os comandos declarados (`make lint`, `make test`, `make e2e`, `make screenshots`, checks da DoD) no ambiente autorizado ([ADR 0011](0011-verificacao-de-integracao-na-etapa.md)) ou lê o run do CI do head ([ADR 0019](0019-ci-do-pr-pelo-modelo-da-fabrica.md)). | Não julga se a evidência atende o critério e não define severidade. Não altera o candidato. | Evidências determinísticas (seção 3). |
| **Coordenação** | Fixa o head e a base, confere a árvore antes e depois da rodada, monta a entrada, chama o julgador e o verificador, corrige, faz commit e push, espera o CI, confere a base (`base-drift.sh`), decide a `validade` e o `gate`, publica no PR e na issue e aplica as labels. Registra a ação tomada em cada achado. | Não muda o estado, a severidade, a categoria nem o veredito que o julgador deu. Quando o resultado viola o contrato, ela o declara `invalido` (seção 9), sem corrigi-lo. Uma discordância fica registrada com motivo (lição `achado-pendente`) e vai ao usuário, sem mudar o achado. Não faz merge. | `validade`, `gate` e a publicação, que é uma projeção do Review Result. |

**Escrita temporária autorizada e alteração do candidato:**

| Escrita | Quem pode | Condição |
|---|---|---|
| Saídas ignoradas pelo git e listadas em `arvore.temporarios_permitidos` (ex.: `screenshots/`) | verificador | O caminho está na lista antes da rodada. |
| Cópia temporária fora do clone (`mktemp -d`, prova do bug) | julgador e verificador | É apagada no fim e não tem link para dentro do clone, como hoje no `revisor`. |
| Estado de serviços do projeto (`make db-up`) | verificador | Fica fora do git. |
| Qualquer outra escrita na worktree: arquivo versionado, spec, CA, arquivo não versionado fora da lista, evidência protegida | ninguém durante a rodada | É alteração do candidato, e o resultado fica `invalido` (seção 9). |

**Árvore julgada igual ao head fixado:** a coordenação confere a worktree da issue ([ADR 0014](0014-uma-worktree-por-issue.md)) antes e depois da execução do julgador e do verificador, e grava o resultado em `arvore`:
- **Head:** `git rev-parse HEAD` precisa ser igual ao `head` fixado.
- **Status:** `git status --porcelain=v1 --untracked-files=all` precisa estar vazio. Ele pega mudanças não commitadas e arquivos não versionados e não ignorados.
- **Arquivos ignorados:** não há inventário nem hash de todos os ignorados (como `node_modules` e caches). Eles se dividem em três classes, descritas em "Entradas ignoradas" (seção 3): temporários autorizados, entradas relevantes à evidência e entradas desconhecidas ou não verificáveis. A coordenação confere antes e depois só a integridade das entradas relevantes. Uma mudança numa delas que a rodada não consiga atribuir a um comando declarado do verificador deixa o resultado `invalido`.

Se a conferência falha antes da rodada, a rodada não começa. A coordenação não descarta trabalho para limpar a árvore: ela para e avisa. Se falha depois, o resultado fica `invalido`.

**Papel lógico não é garantia técnica:** o contrato diz quem tem autoridade, não como o runtime a impõe. O `revisor` de hoje tem `Bash`, que consegue escrever: lá, o "não altera" é uma regra, e a conferência da árvore só detecta a violação depois. Cada resultado registra em `julgador.isolamento` a garantia que vale de fato: `regra` (só instrução e conferência da árvore) ou `tecnica` (sandbox de leitura, ferramentas sem escrita), com o mecanismo. Escolher e implementar a garantia por runtime é da B3. A conferência antes e depois também não detecta uma alteração transitória, feita e desfeita durante a execução: ela não equivale a contenção técnica.

- **Independência do julgador:** cada rodada roda num contexto novo, que não escreveu o código do PR e não herda a conversa de quem implementou ou corrigiu. Não é preciso usar outro runtime ou outro modelo. O modelo do julgador segue a [ADR 0013](0013-modelo-por-etapa-e-por-issue.md), e a escolha fica com a #120.
- **Usuário:** os portões `spec-aprovada` e merge continuam só dele. A coordenação aplica `pronto-revisao` quando o `gate` é satisfeito (seção 9), mas isso não é aprovação humana e não antecipa o merge.

### 2. Âncora e proveniência
| Campo | O que é |
|---|---|
| `head` | SHA completo do commit revisado. |
| `head_anterior`, `intervalo` | Head da rodada anterior e `<anterior>..<novo>`, ou `null` na primeira rodada. |
| `resultado_anterior` | `{rodada, head}` do Review Result anterior válido, contra o qual se conferem as referências históricas (seção 9), ou `null` na primeira rodada. |
| `arquivos_do_intervalo` | Caminhos de `git diff --name-status -M <anterior>..<novo>`. Entram os adicionados, os mudados e os apagados, os dois nomes de cada renomeação e os caminhos de submódulo. |
| `base.ref` e `base.sha` | Ref da base (`origin/main`) e SHA dela quando a rodada começou. |
| `base.merge_base` | `git merge-base base.sha head`. |
| `base.drift` | Saída do `base-drift.sh local` nesse instante (SPEC-135): `em-dia`, `atras-sem-sobreposicao <n>`, `sobreposicao <n> …` ou `conflito <n> …`. |
| `arvore` | `head_antes`, `head_depois`, `status_antes`, `status_depois` e `temporarios_permitidos` (seção 1). |
| `ambiente` | Onde a verificação rodou: `executor` (`etapa` ou `ci`), `runtime_observado`, `isolamento` (`sbx`, `sem-sandbox`, `job-dispatcher`, `runner-ci`), `ferramentas` (versões declaradas pelo projeto e pelo `Makefile`, ex.: `node`, `python`, `playwright`), `entradas_ignoradas` e `dependencias_externas` (seção 3) e `run_url` (no CI). |

**Proveniência:** cada dado sobre quem rodou é um par `{valor, fonte}`. As fontes são independentes, e um campo nunca é copiado de outro. Sem fonte, os dois ficam `null`. Não se infere pelo texto da sessão. É a regra da #139.

| Campo | Prova | Fontes aceitas | Não prova |
|---|---|---|---|
| `runtime_observado` (do julgador e de cada `ambiente`) | Qual runtime executou. | O `runtime` do Execution Result ou o artefato nativo da execução. | — |
| `modelo_configurado` | Qual modelo foi pedido. | A resolução determinística do adaptador: `stage-model.sh`, `.fabrica/codex-models.json`, label `modelo:*`. | Que esse modelo executou. |
| `modelo_observado` | Qual modelo executou de fato. | Só o artefato nativo da execução, quando ele informa o modelo usado. | — |

Um `modelo_configurado` preenchido com `modelo_observado` em `null` é o caso comum, e não é erro.

**Identidade da spec aprovada:** o julgamento e o gate se ligam ao conteúdo que o usuário aprovou, não à label.

| Spec | Identidade julgada (`spec`) | Identidade aprovada (`spec.aprovada`) |
|---|---|---|
| Completa (`specs/SPEC-<nº>.md`) | `caminho` e `blob`, o SHA do blob no head | O `blob` do arquivo no momento da aprovação |
| Curta (`### Spec curta` do comentário de triagem, no atalho) | `comentario_id` e `hash_conteudo`, o SHA-256 do corpo do comentário como o GitHub o devolve | O `comentario_id` e o `hash_conteudo` do corpo no momento da aprovação |

- A presença de `spec-aprovada` não prova que o conteúdo atual é o aprovado: a label pode ter sido aplicada antes de uma edição.
- Quem registra a identidade aprovada e como ela é recuperada fica para a #134 e a B3, dentro dos requisitos de armazenamento. O campo `fonte` diz de onde ela veio.
- **Identidade julgada diferente da aprovada:** a spec mudou depois da aprovação, e isso exige a reaprovação do usuário antes do gate (a I4 também vale). Uma edição do comentário da spec curta conta como mudança.
- **Identidade aprovada que não pode ser determinada** (sem registro, comentário apagado, fonte ilegível): `spec.aprovada.fonte` fica `null`, e a spec é tratada como não aprovada. O julgamento pode rodar, mas o gate fica bloqueado até o usuário reaprovar.

**Ajuste da SPEC-262 (seção 2):**
- **Execução do julgador por harness (D15):** a identidade, a atribuição, a conclusão, a integridade e a validade da execução são dimensões separadas, cada uma com evidência própria, natureza (`sintetica` ou `nativa-observada`), versão e origem. `succeeded` exige sinais positivos, nunca a ausência de falha. Fixtures sintéticas provam o leitor, não o suporte nativo do harness, que fica `nao-comprovado` até a evidência nativa.
- **Bruto pelo artefato nativo (D8):** o bruto e a identidade da execução saem do artefato nativo da chamada do julgador (no Claude Code, a transcrição do subagente), e não do texto que o modelo coordenador repassa.
- **Fonte da aprovação (D16):** a identidade aprovada vem do evento `labeled` de `spec-aprovada` na timeline da issue, feito por quem tem permissão `admin`, `maintain` ou `write`, ligado ao último pedido `fabrica:spec` anterior ao evento e sem edição posterior a ele, com o blob existente no repositório. O pedido não é a aprovação, e a branch não atesta a própria aprovação. `unlabeled` ou um `fabrica:spec` novo depois do evento derrubam a aprovação; um registro insuficiente a deixa indeterminada.

### 3. Evidência
Toda evidência tem estes campos:
- `id` (`E1`, `E2`…), `tipo` e `natureza`;
- `head` e `base_sha` em que foi produzida;
- `escopo`, `escopo_completo` e `motivo_escopo`;
- `produzida_por`: `verificador`, `julgador`, `ci` ou `usuario`;
- `reaproveitada_de`: `null` ou o número da rodada em que nasceu.

| Tipo | Natureza | Campos próprios | Quem produz |
|---|---|---|---|
| `comando` | `comportamento` | `comando`, `exit_code`, `resumo`, `ambiente`, `assinatura_ambiente` (ou `null`) | verificador |
| `ci` | `comportamento` | `run_url`, `head_sha` do run, `conclusao`, `ambiente` | verificador (leitura da API do Actions) |
| `usuario` | `comportamento` | `comando` e a saída que o usuário mostrou, repassados pela coordenação | usuário |
| `leitura` | `existencia` | `local` (`arquivo:linha` no `head`) e o `trecho` que sustenta a afirmação | julgador |
| `anotacao-implementar` | `comportamento`, com `reproduzida: false` | o teste e o erro anotados | só na prova do bug, como hoje |

- **Existência e comportamento:** uma `leitura` prova que o código ou o teste existe e diz algo. Só uma execução (`comando`, `ci`, `usuario`) prova que o comportamento acontece.
- **CA automatizado ou manual de comportamento:** fica `atendido` só com uma evidência de comportamento válida que mostre o resultado pedido. Com só existência, o CA é `parcial`. Uma evidência válida de falha deixa o CA `nao-atendido`: ela é válida *e* mostra que o critério falhou.
- **CA de leitura:** um CA cuja verificação é a leitura do próprio texto (ex.: "o guia cita a opção") pode ser atendido por existência.
- **CI depois do julgamento:** quando o run do CI do head termina depois que o julgador devolveu o resultado, o verificador produz a evidência `ci` e a coordenação a acrescenta em `gate.evidencias_ci`, não em `evidencias`. Ela serve só ao gate (seção 9) e não muda o veredito nem o estado de nenhum CA. Um CA `pendente-ci` só muda numa nova rodada de julgamento, como hoje.
- **Falha com assinatura de ambiente:** não vira achado. Ela produz uma evidência `comando` com `assinatura_ambiente` preenchida e deixa o CA `pendente-ci` (ADR 0011).

**Escopo:** é o conjunto de caminhos de que a **afirmação** depende, não só o arquivo onde ela foi lida.

| Afirmação | O escopo inclui |
|---|---|
| Um teste cobre um comportamento | O teste, o código que ele exercita, as fixtures, os helpers que ele carrega (`source`, `import`) e a configuração de teste que muda o resultado. |
| Uma linha de código faz X | O arquivo e os arquivos que definem o que a linha usa e que mudam a conclusão. |
| O resultado de uma suíte ou do CI | `["**"]`. |
| O texto de um documento | O documento. |

- **`escopo_completo`:** é `true` quando o julgador consegue enumerar as dependências, e o `motivo_escopo` diz como. Ele é `false` quando não consegue: import dinâmico, código gerado, configuração lida em tempo de execução, caminho montado por variável. Nesse caso, a evidência é tratada como `["**"]` (I6).

**Semântica dos globs:**
- **Caminhos:** são relativos à raiz do repositório, com `/`, sem `./` no começo e com diferença entre maiúsculas e minúsculas.
- **Curingas:** `*` casa qualquer sequência sem `/` dentro de um segmento, e `?` casa um caractere que não é `/`. `**`, como segmento inteiro, casa zero ou mais segmentos.
- **Pastas:** um caminho terminado em `/` vale como `<pasta>/**`.
- **Cobertura total:** `["**"]` cobre todo arquivo, inclusive os aninhados e os que começam com ponto. `["*"]` cobre só a raiz e não serve para uma suíte.
- **Sem negação:** não há `!` nem exclusão.
- **Cruzamento:** um escopo cruza um conjunto de caminhos quando algum glob casa com algum caminho dele.

**Entradas ignoradas:**

| Classe | O que é | Representação | Conferência |
|---|---|---|---|
| Temporário autorizado | Saída que o verificador pode gerar (ex.: `screenshots/`) | Caminho em `arvore.temporarios_permitidos` | Nenhuma de conteúdo. Não é entrada de evidência. |
| Entrada relevante | Arquivo ignorado que muda o resultado de uma evidência (ex.: `.env` gerado do `.env.example`, ou um arquivo gerado pelo build) | Item de `ambiente.entradas_ignoradas` com `id` (`IG1`…), `caminho`, `origem` (como é gerado), `sensibilidade`, `verificavel`, `integridade_antes` e `integridade_depois` (`{algoritmo, valor}`, só na `nao-sensivel`), `conferencia_rodada` (`igual`, `diferente` ou `null`) e `condicao` (o que precisa valer para a evidência ser aceita) | Integridade antes e depois da rodada e entre rodadas (I8), conforme a sensibilidade. |
| Desconhecida ou não verificável | Ignorado que pode influir mas não é enumerado ou não tem integridade calculável, ou dependência externa (serviço, rede, cache do sistema) | Item de `ambiente.entradas_ignoradas` com `verificavel: false` e integridades `null`, ou item de `ambiente.dependencias_externas` (`{descricao, verificavel}`) | Nenhuma possível. A evidência dependente é tratada de forma conservadora (I11). |

- **Sensibilidade:** cada entrada relevante declara `sensibilidade`: `nao-sensivel`, `sensivel` ou `desconhecida`. Só a `nao-sensivel`, declarada pelo projeto, registra SHA-256 e pode ser `verificavel: true`. A `sensivel` (ex.: `.env`) e a `desconhecida` registram só o resultado da conferência antes e depois da rodada (`conferencia_rodada`), sem hash, conteúdo ou tamanho, e são `verificavel: false` entre rodadas, com a I11. Presença e tamanho nunca contam como integridade.
- **Sem inventário indiscriminado:** diretórios de dependências e caches (`node_modules`, `.venv`, caches de ferramenta) não são inventariados. O que os determina é versionado (manifestos e lockfiles) e já entra no escopo `["**"]` das suítes. Se o projeto considera um deles relevante e não consegue conferi-lo, ele o declara como não verificável.
- **Mudança durante a rodada:** uma entrada relevante cuja integridade muda entre o antes e o depois, sem um comando declarado do verificador que a gere, deixa o resultado `invalido`. Com esse comando, a evidência usa a `integridade_depois`.
- **Contrato e mecanismo:** a representação é o contrato. O mecanismo de coleta é da #134 e da B3.

### 4. Invalidação e reaproveitamento
A avaliação tem dois passos. Toda evidência anterior passa pelo passo 1 inteiro: todas as causas são avaliadas, e nenhuma interrompe as outras. A evidência registra em `evidencias_invalidadas` **todas** as que se aplicam. Só a que não tem nenhuma causa vai para o passo 2.

**Passo 1, causas de invalidação** (todas avaliadas, sem ordem de parada):

| # | Causa | Efeito | Fonte |
|---|---|---|---|
| I1 | Evidência `anotacao-implementar` fora da prova do bug | Nunca é evidência | `agents/revisor.md` |
| I2 | Evidência `ci` de um run cujo `head_sha` é diferente do `head` da rodada | Inválida | ADR 0019 e `ci-wait.sh` |
| I3 | O `head` anterior não é ancestral do novo (rebase ou force push) | Todas inválidas, e a rodada é completa | — |
| I4 | A identidade da spec julgada mudou depois da rodada anterior (`spec.blob` ou, no atalho, `spec.hash_conteudo`) | A rodada é completa, e nenhuma evidência é reaproveitada (seção 5). Os achados ligados aos CAs incluídos, alterados ou removidos são reavaliados. | `skills/spec/SKILL.md` |
| I5 | `arquivos_do_intervalo` cruza o `escopo` | Inválida | issue #254 |
| I6 | `escopo` ausente ou `escopo_completo: false`, com head diferente | Inválida (tratada como `["**"]`) | issue #254 |
| I7 | `base.drift` é `sobreposicao` ou `conflito` e os arquivos listados cruzam o `escopo` | Inválida. A atualização da base cria um head novo, e a I5 vale também para ele. | SPEC-135 |
| I8 | Evidência `comando` ou `ci` cujo `ambiente` difere do ambiente em que ela seria usada em `executor`, `isolamento`, `ferramentas` ou `entradas_ignoradas`. Sem um ambiente atual comparável, a evidência é inválida: é o caso da `ci`, porque o `review_input` não traz o ambiente do CI atual, mesmo com o mesmo head ou o mesmo run (D13 da SPEC-134). | Inválida | issue #254 |
| I9 | O arquivo da DoD do projeto mudou | Inválidas as evidências dos itens de DoD | #211 |
| I10 | A evidência veio de um resultado `invalido` | Inválida | seção 9 |
| I11 | Evidência `comando` ou `ci` cujo `ambiente` tem uma entrada ignorada com `verificavel: false` ou uma dependência externa não verificável | Nunca reaproveitada: a dependência não pode ser conferida entre rodadas | issue #254 |

**Referências:** os IDs de `evidencias_invalidadas` apontam para as `evidencias` do `resultado_anterior`, não para as do objeto atual. A evidência invalidada não fica na lista de evidências válidas da rodada (seção 9).

**Rodada completa:** a evidência anterior com alguma causa vai para `evidencias_invalidadas`, e a sem causa vai para `evidencias_nao_reutilizadas` (`{id, motivo}`, com `rodada-completa`, `substituida` ou `sanitizada`). Nenhuma das duas entra em `evidencias`. O histórico continua no resultado anterior, sem virar prova atual.

**Evidência sanitizada:** a evidência sem causa cujo texto a sanitização do registro alterou (ADR 0027) não é reaproveitada, porque a informação de que ela dependia não está mais no registro. Ela vai para `evidencias_nao_reutilizadas` com o motivo `sanitizada`.

**Passo 2, reaproveitamento:** numa rodada incremental, a evidência sem nenhuma causa entra na rodada nova com `reaproveitada_de` preenchido. Ela mantém o `head` em que foi produzida, e o CA que a usa registra o `head` da rodada nova.

`base.drift` `em-dia` ou `atras-sem-sobreposicao` não é causa de invalidação, mas também não autoriza nada sozinho: as outras causas continuam valendo. Dois casos que a versão anterior desta tabela deixava passar:
- **Base em dia e ambiente alterado** (por exemplo, `python` 3.12.7 → 3.13.1): o `make test` da rodada anterior cai pela I8, mesmo com o intervalo vazio.
- **Base em dia e DoD alterada:** as evidências dos itens de DoD caem pela I9, mesmo que nenhum arquivo do escopo delas tenha mudado.

Uma troca do modelo ou do runtime do julgador não invalida evidência determinística. Ela fica registrada em `julgador`.

**Alcance da I7 e do `base-drift.sh`:** eles só veem os arquivos do PR que a `main` também mudou e não são uma análise de dependências semânticas.
- Quando o head incorpora a base atualizada (merge), os arquivos trazidos pela base entram nos `arquivos_do_intervalo`, e a I5 os cobre.
- Uma dependência fora do escopo declarado (um serviço, um arquivo fora do repositório, outra parte do código não enumerada) não é coberta por nenhuma das duas. O julgador a declara no escopo ou marca `escopo_completo: false`. Na dúvida, a evidência cai.

### 5. Rodadas
- **Rodada completa (`modo: completa`):** é a primeira rodada e cada volta listada abaixo, e é igual à revisão de hoje. O julgador vê todos os CAs, o diff inteiro e o histórico e faz a varredura completa de segurança e de sinais de atalho, e o verificador roda toda a verificação. Uma rodada completa não reaproveita nenhuma evidência anterior. Depois da primeira, os achados anteriores mantêm o ID e o histórico e são reavaliados.
- **Rodada incremental (`modo: incremental`):** a coordenação entrega:
  - o Review Result anterior (válido);
  - o `head` anterior, o `head` novo, o intervalo e os `arquivos_do_intervalo`;
  - para cada achado aberto, a ação tomada (`corrigido em <sha>` ou `discordancia: <motivo>`).

  O escopo base da rodada é formado pelos arquivos do intervalo, pelos locais dos achados abertos e pelos CAs com evidência invalidada (seção 4).
- **Impacto transitivo:** antes de fechar o escopo, o julgador procura o que o intervalo afeta fora dele:
  - os chamadores dos símbolos tocados;
  - os contratos alterados (formato de saída, códigos de saída, argumentos, marcadores, labels);
  - os testes que exercitam esses símbolos;
  - os CAs cuja evidência tem esses caminhos no `escopo`.

  O que ele encontrar entra no escopo como uma **expansão**.
- **Expansão justificada:** cada expansão registra `id` (`X1`, `X2`…), `tipo` e `motivo`, os `alvos` (caminhos e símbolos acrescentados) e a `origem` (o caminho do intervalo que levou a ela). Os tipos são `impacto-transitivo`, `mudanca-de-contrato`, `risco-de-seguranca`, `ca-indireto` e `base`. Um achado novo fora do intervalo só é aceito quando cita a expansão (`expansao: X<n>`). Sem expansão, ele é descartado.
- **Volta à rodada completa:** a rodada é `completa`, com `motivo_modo`, quando:
  - não há Review Result anterior válido, ou o resultado tem outra `version`;
  - vale a I3 (head reescrito);
  - a spec mudou (I4);
  - houve conflito com a base resolvido por merge;
  - a rodada anterior terminou `incompleta` por teto de turnos.

**Atualização da base e mudança de head:**

| Situação | O que acontece |
|---|---|
| `em-dia` | Fluxo normal. |
| `atras-sem-sobreposicao` | A base não é atualizada, e o head não muda, como hoje. O veredito vale para esse mesmo head enquanto todas as evidências dele continuarem válidas (seção 4). |
| `sobreposicao` resolvida por merge sem conflito | O merge cria um head novo, que altera o candidato, e é preciso uma nova rodada `incremental` de julgamento sobre o head do merge. |
| `conflito` resolvido por merge | Rodada `completa` sobre o head do merge. |
| Head reescrito (rebase, force push) | Rodada `completa` (I3). |

- **Sem transferência de veredito:** a coordenação não leva um veredito favorável de um SHA para outro. Todo head que altera o candidato precisa do próprio julgamento, e o CI verde do head novo não substitui o julgamento.
- **Mais rigoroso que hoje:** na `sobreposicao`, o `revisar` atual atualiza a branch "sem nova rodada do revisor" e aplica `pronto-revisao` com o CI verde do head novo (`skills/revisar/SKILL.md`, "Conferir a base"). Quando o contrato for implementado, esse passo passará a exigir a rodada incremental. Este ADR é `proposto` e não muda o comportamento atual.

### 6. Piso obrigatório e arquivos sensíveis
Nenhuma rodada, incremental ou não, termina sem estes itens. É o campo `piso`, sob a autoridade do julgador:
- todo CA da spec tem evidência válida para o head da rodada (seção 3) ou o estado `depois-do-merge` com motivo;
- todo achado aberto de severidade `bloqueante` ou `importante` foi reavaliado nesta rodada;
- a varredura de segurança cobriu o intervalo inteiro e as expansões: segredos, entrada sem validação, acesso sem login e permissões amplas;
- os sinais de atalho foram procurados nos commits do intervalo, como na tabela do `revisor`.

**Arquivos sensíveis:** um intervalo que toca um arquivo sensível abre uma expansão `risco-de-seguranca` obrigatória. Essa expansão inclui a análise de impacto transitivo sobre quem usa o arquivo. A lista base é:
- hooks do Claude Code e do runtime (`hooks/`) e do git (`githooks/`);
- isolamento: `job-isolation.sh`, `egress-addon.py`, `run-as-agent.sh`, a lista de domínios e a configuração do `sbx`;
- autenticação, autorização, permissões e credenciais;
- workflows, CI/CD e o dispatcher (`.github/`, `templates/workflows/`, `dispatch.sh`);
- os adaptadores de runtime;
- migrações de banco;
- dependências (manifestos e lockfiles) e instalação (`setup`, empacotamento do plugin);
- skills (`skills/`) e agentes (`agents/`, `agy-agents/`).

O projeto pode **estender** a lista num arquivo versionado de configuração, cujo formato fica para a implementação. A extensão só acrescenta caminhos e nunca remove os da lista base.

### 7. Severidade e estado dos achados
A **severidade** e o **estado de resolução** são campos independentes.
- **Severidade:** `bloqueante`, `importante` ou `sugestao`, com as definições atuais do `revisor`.
- **Categoria:** `seguranca`, `correcao`, `ca`, `teste`, `escopo`, `regra-do-projeto`, `excesso` (#133) ou `dod`.
- **Estado de resolução:**

  | Estado | Quando |
  |---|---|
  | `aberto` | O problema existe no head da rodada. |
  | `resolvido` | O julgador confirmou a correção, com a evidência e o SHA. O evento leva `evidencias`. Num achado protegido, ao menos uma foi produzida no head da rodada. |
  | `retirado` | O julgador concluiu, com evidência, que o problema não existe. O evento leva `evidencias`. |

- **Histórico:** registra cada evento com `rodada`, `head`, `evento`, `motivo` e `acao_coordenacao`. Os eventos são estes:
  - `aberto`, `mantido`, `resolvido`, `retirado`;
  - `reaberto`, quando um achado resolvido volta: o achado é o mesmo, com o mesmo ID;
  - `severidade`, com `severidade_de`, `severidade_para`, `evidencias` e o `motivo` e, se uma categoria não protegida também mudar, com `categoria_de` e `categoria_para`. Nas categorias protegidas, as `evidencias` são obrigatórias.
- **Rebaixamento não resolve:** um evento `severidade` não muda o estado. Um achado rebaixado de `bloqueante` para `importante` continua `aberto` e continua bloqueando o `aprovar`.
- **IDs:** `A1`, `A2`… valem dentro do PR e não se repetem. A identidade se mantém em toda mudança de severidade, categoria ou estado.
- **Quem muda a severidade e a categoria:** só o julgador, sempre com motivo. A coordenação não rebaixa, não reclassifica, não retira e não resolve achados. Quando um resultado viola as regras abaixo, ela o declara `invalido` (seção 9) e não corrige o conteúdo.
- **Categorias protegidas (`seguranca` e `correcao`):**
  - **Categoria fixa:** um achado protegido nunca sai de `seguranca` ou `correcao` por reclassificação. Se o julgador concluir que o problema era outro, ele retira o achado (`retirado`, com evidência) e abre um novo, com ID novo, citando o anterior no motivo.
  - **Rebaixamento técnico:** vai no máximo de `bloqueante` para `importante` e exige `evidencias` e justificativa técnica no evento. Custo, tamanho do diff, número de rodadas e prazo não são motivo.
  - **Bloqueio:** enquanto `aberto`, o achado continua bloqueando e não desce a `sugestao`. Ele só deixa de bloquear como `resolvido` ou `retirado`, com evidência suficiente de que a condição bloqueante deixou de existir.
  - **Risco aceito:** aceitar o risco é decisão do usuário no portão humano, registrada no PR.
- **Outras categorias:** o julgador pode mudar a severidade em qualquer direção, sempre com motivo.

### 8. DoD (ponte com a #211)
`dod` lista os itens do projeto, cada um com:
- `id` (`D1`…) e `tipo` (`deterministico` ou `julgamento`);
- o `check` (comando ou job do CI) ou o que conferir;
- a evidência;
- o estado: `atendido`, `nao-atendido`, `excecao-aprovada` ou `nao-se-aplica`.

O verificador produz a evidência dos itens determinísticos, e o julgador confere a execução, não a prosa. Um item `nao-atendido` sem exceção aprovada na spec vira achado `bloqueante` de categoria `dod`. Sem DoD no projeto, a lista fica vazia.

### 9. Veredito, validade e gate
São três decisões com autoridades diferentes.

**Validade (coordenação, campo `validade`):** o resultado é `invalido`, e não tem efeito, quando:
- a execução que o produziu não terminou `succeeded` no Execution Result;
- o objeto não segue o esquema, ou tem `version` desconhecida;
- o `head` do objeto difere do head fixado, ou a conferência da `arvore` falhou (seção 1);
- uma referência aponta para algo que não existe onde deveria estar:
  - as `evidencias` de `cas`, `achados` e `dod` e a `expansao` dos achados apontam para o objeto atual;
  - os IDs de `evidencias_invalidadas` apontam para as `evidencias` do `resultado_anterior`;
  - `reaproveitada_de` aponta para uma rodada cujo resultado tinha essa evidência, idêntica;
  - as entradas de `historico` das rodadas anteriores são iguais às do resultado anterior. Os SHAs e IDs citados nelas são origens históricas e não precisam existir no objeto atual;
- um achado que existia na rodada anterior desaparece, ou muda de ID;
- um achado de categoria protegida muda de categoria, desce a `sugestao` enquanto `aberto` ou é rebaixado sem `evidencias` (seção 7);
- uma entrada ignorada relevante mudou durante a rodada sem um comando declarado do verificador (seção 3);
- um evento `resolvido` ou `retirado` não tem `evidencias` ou, num achado protegido, `resolvido` não tem evidência produzida no head da rodada (seção 7);
- o julgador preencheu um campo da coordenação (`validade`, `gate`, `conta_como_correcao`, `medicao`);
- `cas` é diferente dos CAs esperados da spec aprovada;
- a identidade da execução técnica está ausente ou tem status diferente de `succeeded`. A integração de um runtime sem Execution Result declara a fonte equivalente, e a omissão nunca vale como `succeeded`.

Um resultado inválido não é publicado como julgamento, e a rodada se repete com as mesmas entradas, sem contar como rodada de correção. Na segunda invalidez seguida, a coordenação aplica `escalonado`, como na revisão parcial de hoje.

**Veredito (julgador, campo `veredito`):** é avaliado nesta ordem, e vale o primeiro que se aplica.

| Veredito | Quando |
|---|---|
| `corrigir` | Há um achado `aberto` de severidade `bloqueante` ou `importante`, ou um CA `nao-atendido` ou `parcial`. O CA `depois-do-merge-injustificado` e o item de DoD não atendido sem exceção já geram achado. |
| `incompleta` | Não há motivo para `corrigir`, mas falta evidência: o teto de turnos, um CA `pendente-ci`, um CA manual fora do alcance sem resposta do usuário ou um item do `piso` em `false`. As pendências vão em `pendencias`. |
| `aprovar` | O `piso` está todo em `true`. Todo CA está `atendido` ou `depois-do-merge` com motivo. Nenhum achado `bloqueante` ou `importante` está `aberto`. Todo item de DoD está `atendido`, `excecao-aprovada` ou `nao-se-aplica`. |

**Gate de `pronto-revisao` (coordenação, campo `gate`):** é a autorização operacional, e não um julgamento. O gate recalcula a validade e não confia em valores declarados pelo julgador. A falta de informação indispensável bloqueia. A coordenação aplica `pronto-revisao` só quando todas estas condições valem sobre o head atual do PR, e lista em `gate.bloqueios` as que faltam, com os códigos fixos do catálogo de bloqueios versão 1 (ajuste da SPEC-262, abaixo):
- o resultado é `valido`, com o veredito `aprovar` dado sobre esse mesmo head. Um veredito de outro head não vale, mesmo com o CI verde (seção 5);
- a identidade da spec julgada é igual à aprovada, e a aprovada foi determinada (seção 2);
- o CI desse head está verde: evidência `ci` com `head_sha` igual ao head e `conclusao` `success`, em `evidencias` ou em `gate.evidencias_ci`. O gate distingue seis situações: CI obrigatório ausente (`ci-ausente`), pendente (`ci-pendente`), vermelho (`ci-vermelho`), de outro head (`ci-outro-head`), disponibilidade indeterminada (`ci-indeterminado`) e projeto comprovadamente sem CI. O erro de consulta não vale como ausência de CI. No projeto comprovadamente sem CI, vale a verificação válida do usuário, como na regra atual do `revisar` (`sem-ci-sem-verificacao` quando falta);
- o `base-drift.sh` desse head dá `em-dia` ou `atras-sem-sobreposicao`. `sobreposicao` e `conflito` bloqueiam até a atualização e o novo julgamento;
- não há pedido novo no PR sem tratar, nem `escalonado` ou `acao-externa` na issue.

Os CAs `depois-do-merge` com motivo não bloqueiam e vão ao PR com ⏳, como hoje. O gate nunca autoriza o merge, que é do usuário.

**Ajuste da SPEC-262 (seção 9):**
- **Catálogo de bloqueios versão 1:** substitui a referência à lista do CA8 da SPEC-134. O catálogo, com os grupos, as implicações e os códigos parametrizados, é o que `review-result.py gate --catalogo` imprime. Ele acrescenta:
  - **I1, só a última tentativa autoriza:** o envelope avaliado é o maior `(rodada, tentativa)` do snapshot; uma tentativa posterior, em qualquer estado, dá `rodada-superada` ou `tentativa-superada`;
  - **P4, sem restauração:** nenhuma tentativa posterior, válida ou não, leva uma autorização anterior de `false` para `true`;
  - **P8, sem transferência:** a label só é aplicada com `avaliado_em_head` igual ao head do PR relido logo antes da aplicação, e é removida se a verificação logo depois divergir;
  - **os modos `sombra` e `concordancia`:** o gate só tem efeito em `concordancia`.
- **Matriz por modo (D11):** em `desligado`, a coordenação não chama o núcleo. Em `sombra`, o núcleo só observa, guarda, projeta e registra: nenhuma falha dele muda label, orçamento, `escalonado` ou rodada do legado, mas a confidencialidade vale igual. Em `concordancia`, a falha é fechada e o gate só restringe: `pronto-revisao` sai só quando o gate e a regra atual concordam.
- **Janela da label (D18):** em `concordancia`, revalidação imediatamente anterior (head do PR, labels, pedidos, CI, base e aprovação relidos, com o gate e a decisão recalculados sobre a mesma entrada), aplicação, verificação imediatamente posterior e compensação, que remove a label quando a verificação diverge. A releitura não é atômica e não há fencing: uma mudança concorrente entre as duas leituras pode conviver com a label até a próxima execução, e esse risco é declarado.
- **Evidência de execução (D40):** a entrada traz uma referência compacta à evidência custodiada, além de fonte, `id` e `status`: o hash do artefato nativo, o hash do bruto extraído, o SHA-256 canônico da evidência estruturada (calculado sobre o arquivo lido, não declarado pelo produtor) e a ligação com a reserva, a sessão, a rodada e a tentativa. O gate confere a referência contra o envelope e a entrada (`execucao-nao-confirmada`), e a autorização em `concordancia` exige a referência completa e coerente. Execução sem evidência vinculada não autoriza; envelopes antigos sem a referência continuam legíveis, sem autoridade retroativa.

### 10. Distinção do Execution Result v1
| | Execution Result v1 | Review Result v1 |
|---|---|---|
| Pergunta | Como terminou o processo do runtime? | A mudança atende a spec no head revisado? |
| Quem produz | O normalizador do adaptador (`claude-result.py`) | O julgador, com as evidências do verificador. A `validade` e o `gate` vêm da coordenação. |
| Campos centrais | `status`, `reason`, `exit_code`, `origin` | `head`, `base`, `cas`, `achados`, `dod`, `expansoes`, `veredito`, `validade`, `gate` |
| Relação | Uma rodada de revisão é uma execução: um `succeeded` só diz que o processo terminou. | O Review Result é `invalido` se a execução que o produziu não terminou `succeeded` (seção 9). |

Os dois têm `version` próprio e nunca se misturam num mesmo objeto.

## Esquema do Review Result v1
Objeto JSON. A projeção em Markdown no PR (seção "Revisão automática" e "Evidência por critério") é gerada a partir dele.

**Armazenamento:** definido no [ADR 0027](0027-review-results-numa-branch-orfa.md) (custódia local, registro sanitizado e publicação autorizada numa branch órfã), que preserva a integridade, a rastreabilidade e a recuperação entre sessões e runtimes.

| Campo | Tipo | Quem preenche | Semântica |
|---|---|---|---|
| `kind` | `"review_result"` | julgador | Distingue o objeto do Execution Result. |
| `version` | `1` | julgador | Versão do contrato. Outra versão força a rodada completa. |
| `issue`, `pr` | inteiro, inteiro ou `null` | julgador | A issue e o PR revisados. |
| `rodada` | inteiro ≥ 1 | julgador | Número da rodada no PR. |
| `modo`, `motivo_modo` | `completa` ou `incremental`, texto | julgador | O motivo é sempre preenchido. |
| `head`, `head_anterior`, `intervalo`, `arquivos_do_intervalo` | SHA, SHA ou `null`, texto ou `null`, lista | coordenação (entrada) | Seção 2. |
| `resultado_anterior` | `{rodada, head}` ou `null` | coordenação (entrada) | Seção 2. |
| `base` | `{ref, sha, merge_base, drift}` | coordenação (entrada) | Seção 2. |
| `spec` | `{tipo, caminho, blob, comentario_id, hash_conteudo, aprovada}` | coordenação (entrada) | `tipo` é `completa` ou `curta`. Na completa, `caminho` e `blob`. Na curta, `comentario_id` e `hash_conteudo`. Os outros campos ficam `null`. `aprovada` é `{blob, comentario_id, hash_conteudo, fonte}` (seção 2). |
| `julgador` | `{runtime_observado, modelo_configurado, modelo_observado, isolamento}` | coordenação | Cada campo de proveniência é `{valor, fonte}` (seção 2). `isolamento` é `{garantia, mecanismo}`. |
| `arvore` | `{head_antes, head_depois, status_antes, status_depois, temporarios_permitidos}` | coordenação | Seção 1. |
| `ambientes` | lista de `{id, executor, runtime_observado, isolamento, ferramentas, entradas_ignoradas, dependencias_externas, run_url}` | verificador | `runtime_observado` é `{valor, fonte}`. `entradas_ignoradas` e `dependencias_externas` seguem a seção 3. |
| `evidencias` | lista (seção 3) | verificador e julgador | Todas as evidências desta rodada, novas e reaproveitadas. |
| `evidencias_invalidadas` | lista de `{id, regras}` | julgador | Cada evidência anterior que caiu, com **todas** as causas da seção 4 que se aplicam. |
| `evidencias_nao_reutilizadas` | lista de `{id, motivo}` | julgador | Evidência anterior sem causa que não entrou na rodada: `rodada-completa`, `substituida` ou `sanitizada` (seção 4). |
| `cas` | lista de `{id, verificacao, estado, evidencias, head}` | julgador | `verificacao` é `automatizada`, `manual`, `leitura` ou `depois-do-merge`. `estado` é `atendido`, `nao-atendido`, `parcial`, `depois-do-merge`, `depois-do-merge-injustificado` ou `pendente-ci`. |
| `dod` | lista (seção 8) | julgador | Pode ser vazia. |
| `achados` | lista de `{id, severidade, categoria, local, afeta, evidencias, estado, expansao, historico}` | julgador | `severidade` e `estado` são os atuais (seção 7). `afeta` lista CAs, casos de erro da spec ou itens de DoD. `expansao` é `null` ou `X<n>`. |
| `expansoes` | lista de `{id, tipo, motivo, origem, alvos}` | julgador | Vazia na primeira rodada. |
| `piso` | `{cas, achados_abertos, seguranca, sinais_de_atalho}` | julgador | Seção 6. |
| `nao_encontrado` | lista de texto | julgador | Afirmações de quem implementou que não foram provadas. |
| `pendencias` | lista de texto | julgador | O que falta para sair de `incompleta`. |
| `veredito` | `aprovar`, `corrigir` ou `incompleta` | julgador | Seção 9. |
| `validade` | `{resultado, execucao, motivo}` | coordenação | `resultado` é `valido` ou `invalido`. `execucao` é o `status` do Execution Result. |
| `gate` | `{pronto_revisao, avaliado_em_head, spec_aprovada_confere, evidencias_ci, bloqueios}` | coordenação | Seção 9. `evidencias_ci` traz as evidências `ci` obtidas depois do julgamento (seção 3). |
| `conta_como_correcao` | booleano (opcional) | coordenação | Se a rodada consumiu uma correção, calculado pelos fatos do git (Compatibilidade, "Limite de duas rodadas"). |
| `medicao` | objeto (opcional) | coordenação | `chamadas_julgador`, `duracao` (`{inicio, fim, duracao_s, coleta, fonte}`, desconhecido como `null`, e a coleta nunca substitui o início) e `tokens` (`{valor, fonte}`). Evidência reaproveitada não é medida de economia de tokens. |

## Exemplos
Os SHAs, a issue #900, o PR #901, o run do CI e o nome do modelo Codex são fictícios. O cenário é a issue #900, que pede que o `scripts/issue-state.py` aceite `--json`. A spec tem três CAs:
- **CA1:** a saída padrão continua igual (teste automatizado);
- **CA2:** `--json` imprime o estado e sai com 0 (teste automatizado);
- **CA3:** o `docs/guias/dispatcher.md` cita a opção (leitura).

O [exemplo distribuído ao julgador](../../skills/revisar/review-result-v1-exemplo.json) traz
`validade` e `gate` nulos e sentinelas de proveniência. Os exemplos a seguir mostram
a forma preenchida pela coordenação. A complementação preserva CAs, evidências,
achados, DoD, histórico e veredito. O gate operacional vem do snapshot após o store.

### Primeira rodada
```json
{
  "kind": "review_result",
  "version": 1,
  "issue": 900,
  "pr": null,
  "rodada": 1,
  "modo": "completa",
  "motivo_modo": "primeira rodada",
  "head": "1111111111111111111111111111111111111111",
  "head_anterior": null,
  "resultado_anterior": null,
  "intervalo": null,
  "arquivos_do_intervalo": [],
  "base": {"ref": "origin/main", "sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merge_base": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "drift": "em-dia"},
  "spec": {"tipo": "completa", "caminho": "specs/SPEC-900.md", "blob": "5555555555555555555555555555555555555555", "comentario_id": null, "hash_conteudo": null, "aprovada": {"blob": "5555555555555555555555555555555555555555", "comentario_id": null, "hash_conteudo": null, "fonte": "registro da aprovação"}},
  "julgador": {"runtime_observado": {"valor": "claude-code", "fonte": "execution_result"}, "modelo_configurado": {"valor": "opus", "fonte": "stage-model.sh"}, "modelo_observado": {"valor": "claude-opus-5-5", "fonte": "artefato-nativo"}, "isolamento": {"garantia": "regra", "mecanismo": "agents/revisor.md com Bash; conferência da árvore"}},
  "arvore": {"head_antes": "1111111111111111111111111111111111111111", "head_depois": "1111111111111111111111111111111111111111", "status_antes": "", "status_depois": "", "temporarios_permitidos": ["screenshots/"]},
  "ambientes": [
    {"id": "AMB1", "executor": "etapa", "runtime_observado": {"valor": "claude-code", "fonte": "execution_result"}, "isolamento": "sbx", "ferramentas": {"python": "3.12.7"}, "entradas_ignoradas": [{"id": "IG1", "caminho": "build/issue-state-fixtures.json", "origem": "gerado das fixtures versionadas pelo make test", "sensibilidade": "nao-sensivel", "verificavel": true, "integridade_antes": {"algoritmo": "sha256", "valor": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"}, "integridade_depois": {"algoritmo": "sha256", "valor": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"}, "conferencia_rodada": "igual", "condicao": "igual ao gerado das fixtures do head"}], "dependencias_externas": [], "run_url": null}
  ],
  "evidencias": [
    {"id": "E1", "tipo": "comando", "natureza": "comportamento", "comando": "make test", "exit_code": 1, "resumo": "test_saida_padrao passou; test_json_sem_labels falhou (exit 2)", "ambiente": "AMB1", "assinatura_ambiente": null, "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["**"], "escopo_completo": true, "motivo_escopo": "suíte inteira", "produzida_por": "verificador", "reaproveitada_de": null},
    {"id": "E2", "tipo": "leitura", "natureza": "existencia", "local": "scripts/test-issue-state.sh:212", "trecho": "assert_eq \"$(issue-state.py 7)\" \"$esperado\"", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["scripts/test-issue-state.sh", "scripts/issue-state.py", "scripts/fixtures/issue-state/**"], "escopo_completo": true, "motivo_escopo": "o teste roda issue-state.py sobre as fixtures; não carrega outro arquivo", "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E3", "tipo": "leitura", "natureza": "existencia", "local": "scripts/issue-state.py:88", "trecho": "if not labels: sys.exit(2)", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["scripts/issue-state.py"], "escopo_completo": true, "motivo_escopo": "a afirmação é sobre esta linha", "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E4", "tipo": "leitura", "natureza": "existencia", "local": "scripts/test-issue-state-json.sh:12", "trecho": "assert_exit 0 issue-state.py --json 7", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["scripts/test-issue-state-json.sh", "scripts/issue-state.py"], "escopo_completo": true, "motivo_escopo": "o teste e o código que ele exercita", "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E5", "tipo": "leitura", "natureza": "existencia", "local": "docs/guias/dispatcher.md:57", "trecho": "`issue-state.py --json <nº>` imprime o estado em JSON", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["docs/guias/dispatcher.md"], "escopo_completo": true, "motivo_escopo": "o CA3 é sobre o próprio texto do guia", "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E6", "tipo": "leitura", "natureza": "existencia", "local": "scripts/issue-state.py:40", "trecho": "parser.add_argument(\"--pretty\")", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["scripts/issue-state.py", "specs/SPEC-900.md"], "escopo_completo": true, "motivo_escopo": "a opção e a spec contra a qual ela é julgada", "produzida_por": "julgador", "reaproveitada_de": null}
  ],
  "evidencias_invalidadas": [],
  "evidencias_nao_reutilizadas": [],
  "cas": [
    {"id": "CA1", "verificacao": "automatizada", "estado": "atendido", "evidencias": ["E1", "E2"], "head": "1111111111111111111111111111111111111111"},
    {"id": "CA2", "verificacao": "automatizada", "estado": "nao-atendido", "evidencias": ["E1", "E3"], "head": "1111111111111111111111111111111111111111"},
    {"id": "CA3", "verificacao": "leitura", "estado": "atendido", "evidencias": ["E5"], "head": "1111111111111111111111111111111111111111"}
  ],
  "dod": [],
  "achados": [
    {"id": "A1", "severidade": "bloqueante", "categoria": "correcao", "local": "scripts/issue-state.py:88", "afeta": ["CA2"], "evidencias": ["E1", "E3"], "estado": "aberto", "expansao": null, "historico": [
      {"rodada": 1, "head": "1111111111111111111111111111111111111111", "evento": "aberto", "severidade_para": "bloqueante", "motivo": "issue sem labels sai com 2 em vez de imprimir o JSON", "acao_coordenacao": null}
    ]},
    {"id": "A2", "severidade": "importante", "categoria": "teste", "local": "scripts/test-issue-state-json.sh:12", "afeta": ["CA2"], "evidencias": ["E4"], "estado": "aberto", "expansao": null, "historico": [
      {"rodada": 1, "head": "1111111111111111111111111111111111111111", "evento": "aberto", "severidade_para": "importante", "motivo": "o teste do --json só confere o código de saída, não o conteúdo", "acao_coordenacao": null}
    ]},
    {"id": "A3", "severidade": "importante", "categoria": "escopo", "local": "scripts/issue-state.py:40", "afeta": [], "evidencias": ["E6"], "estado": "aberto", "expansao": null, "historico": [
      {"rodada": 1, "head": "1111111111111111111111111111111111111111", "evento": "aberto", "severidade_para": "importante", "motivo": "opção --pretty que nenhum CA pede", "acao_coordenacao": null}
    ]}
  ],
  "expansoes": [],
  "piso": {"cas": true, "achados_abertos": true, "seguranca": true, "sinais_de_atalho": true},
  "nao_encontrado": [],
  "pendencias": [],
  "veredito": "corrigir",
  "validade": {"resultado": "valido", "execucao": "succeeded", "motivo": null},
  "gate": {"pronto_revisao": false, "avaliado_em_head": "1111111111111111111111111111111111111111", "spec_aprovada_confere": true, "evidencias_ci": [], "bloqueios": ["ci-ausente", "pr", "veredito"]}
}
```

### Rodada incremental, com expansão por impacto transitivo
A coordenação corrigiu o A1 e o A2 no commit `2222…`, que muda `scripts/issue-state.py` e `scripts/test-issue-state-json.sh`. O mesmo commit mudou o retorno de `parse_labels()`, que o `scripts/dispatch.sh` chama. A coordenação discordou do A3 com motivo. A base avançou sem sobreposição. O julgador desta rodada rodou no Codex, sem artefato que informe o modelo executado.

```json
{
  "kind": "review_result",
  "version": 1,
  "issue": 900,
  "pr": 901,
  "rodada": 2,
  "modo": "incremental",
  "motivo_modo": "head anterior é ancestral do novo, spec e DoD inalteradas, rodada anterior válida e completa",
  "head": "2222222222222222222222222222222222222222",
  "head_anterior": "1111111111111111111111111111111111111111",
  "resultado_anterior": {"rodada": 1, "head": "1111111111111111111111111111111111111111"},
  "intervalo": "1111111111111111111111111111111111111111..2222222222222222222222222222222222222222",
  "arquivos_do_intervalo": ["scripts/issue-state.py", "scripts/test-issue-state-json.sh"],
  "base": {"ref": "origin/main", "sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "merge_base": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "drift": "atras-sem-sobreposicao 2"},
  "spec": {"tipo": "completa", "caminho": "specs/SPEC-900.md", "blob": "5555555555555555555555555555555555555555", "comentario_id": null, "hash_conteudo": null, "aprovada": {"blob": "5555555555555555555555555555555555555555", "comentario_id": null, "hash_conteudo": null, "fonte": "registro da aprovação"}},
  "julgador": {"runtime_observado": {"valor": "codex", "fonte": "execution_result"}, "modelo_configurado": {"valor": "modelo-codex-exemplo", "fonte": ".fabrica/codex-models.json"}, "modelo_observado": {"valor": null, "fonte": null}, "isolamento": {"garantia": "regra", "mecanismo": "sandbox de leitura do runtime não confirmado; conferência da árvore"}},
  "arvore": {"head_antes": "2222222222222222222222222222222222222222", "head_depois": "2222222222222222222222222222222222222222", "status_antes": "", "status_depois": "", "temporarios_permitidos": ["screenshots/"]},
  "ambientes": [
    {"id": "AMB1", "executor": "etapa", "runtime_observado": {"valor": "claude-code", "fonte": "execution_result"}, "isolamento": "sbx", "ferramentas": {"python": "3.12.7"}, "entradas_ignoradas": [{"id": "IG1", "caminho": "build/issue-state-fixtures.json", "origem": "gerado das fixtures versionadas pelo make test", "sensibilidade": "nao-sensivel", "verificavel": true, "integridade_antes": {"algoritmo": "sha256", "valor": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"}, "integridade_depois": {"algoritmo": "sha256", "valor": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"}, "conferencia_rodada": "igual", "condicao": "igual ao gerado das fixtures do head"}], "dependencias_externas": [], "run_url": null},
    {"id": "AMB2", "executor": "ci", "runtime_observado": {"valor": null, "fonte": null}, "isolamento": "runner-ci", "ferramentas": {"python": "3.12.7"}, "entradas_ignoradas": [], "dependencias_externas": [], "run_url": "https://github.com/exemplo/projeto/actions/runs/1"},
    {"id": "AMB3", "executor": "etapa", "runtime_observado": {"valor": "codex", "fonte": "execution_result"}, "isolamento": "sbx", "ferramentas": {"python": "3.12.7"}, "entradas_ignoradas": [{"id": "IG1", "caminho": "build/issue-state-fixtures.json", "origem": "gerado das fixtures versionadas pelo make test", "sensibilidade": "nao-sensivel", "verificavel": true, "integridade_antes": {"algoritmo": "sha256", "valor": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"}, "integridade_depois": {"algoritmo": "sha256", "valor": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"}, "conferencia_rodada": "igual", "condicao": "igual ao gerado das fixtures do head"}], "dependencias_externas": [], "run_url": null}
  ],
  "evidencias": [
    {"id": "E5", "tipo": "leitura", "natureza": "existencia", "local": "docs/guias/dispatcher.md:57", "trecho": "`issue-state.py --json <nº>` imprime o estado em JSON", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["docs/guias/dispatcher.md"], "escopo_completo": true, "motivo_escopo": "o CA3 é sobre o próprio texto do guia", "produzida_por": "julgador", "reaproveitada_de": 1},
    {"id": "E7", "tipo": "comando", "natureza": "comportamento", "comando": "make test", "exit_code": 0, "resumo": "todas passaram, inclusive test_saida_padrao e test_json_sem_labels", "ambiente": "AMB3", "assinatura_ambiente": null, "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["**"], "escopo_completo": true, "motivo_escopo": "suíte inteira", "produzida_por": "verificador", "reaproveitada_de": null},
    {"id": "E8", "tipo": "leitura", "natureza": "existencia", "local": "scripts/test-issue-state.sh:212", "trecho": "assert_eq \"$(issue-state.py 7)\" \"$esperado\"", "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["scripts/test-issue-state.sh", "scripts/issue-state.py", "scripts/fixtures/issue-state/**"], "escopo_completo": true, "motivo_escopo": "o teste roda issue-state.py sobre as fixtures; não carrega outro arquivo", "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E9", "tipo": "leitura", "natureza": "existencia", "local": "scripts/test-issue-state-json.sh:14", "trecho": "assert_eq \"$(issue-state.py --json 7 | jq -r .estado)\" \"Triada\"", "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["scripts/test-issue-state-json.sh", "scripts/issue-state.py"], "escopo_completo": true, "motivo_escopo": "o teste e o código que ele exercita", "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E10", "tipo": "leitura", "natureza": "existencia", "local": "scripts/dispatch.sh:141", "trecho": "parse_labels \"$labels\" || exit_code=$?", "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["scripts/dispatch.sh", "scripts/issue-state.py"], "escopo_completo": true, "motivo_escopo": "o chamador e a função chamada", "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E11", "tipo": "ci", "natureza": "comportamento", "run_url": "https://github.com/exemplo/projeto/actions/runs/1", "head_sha": "2222222222222222222222222222222222222222", "conclusao": "success", "ambiente": "AMB2", "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["**"], "escopo_completo": true, "motivo_escopo": "o workflow roda a suíte inteira", "produzida_por": "verificador", "reaproveitada_de": null},
    {"id": "E12", "tipo": "leitura", "natureza": "existencia", "local": "specs/SPEC-900.md:41", "trecho": "saída legível para depuração com --pretty", "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["scripts/issue-state.py", "specs/SPEC-900.md"], "escopo_completo": true, "motivo_escopo": "a opção e a spec contra a qual ela é julgada", "produzida_por": "julgador", "reaproveitada_de": null}
  ],
  "evidencias_invalidadas": [
    {"id": "E1", "regras": ["I5"]},
    {"id": "E2", "regras": ["I5"]},
    {"id": "E3", "regras": ["I5"]},
    {"id": "E4", "regras": ["I5"]},
    {"id": "E6", "regras": ["I5"]}
  ],
  "evidencias_nao_reutilizadas": [],
  "cas": [
    {"id": "CA1", "verificacao": "automatizada", "estado": "atendido", "evidencias": ["E7", "E8"], "head": "2222222222222222222222222222222222222222"},
    {"id": "CA2", "verificacao": "automatizada", "estado": "atendido", "evidencias": ["E7", "E9", "E11"], "head": "2222222222222222222222222222222222222222"},
    {"id": "CA3", "verificacao": "leitura", "estado": "atendido", "evidencias": ["E5"], "head": "2222222222222222222222222222222222222222"}
  ],
  "dod": [],
  "achados": [
    {"id": "A1", "severidade": "bloqueante", "categoria": "correcao", "local": "scripts/issue-state.py:88", "afeta": ["CA2"], "evidencias": ["E7", "E9"], "estado": "resolvido", "expansao": null, "historico": [
      {"rodada": 1, "head": "1111111111111111111111111111111111111111", "evento": "aberto", "severidade_para": "bloqueante", "motivo": "issue sem labels sai com 2 em vez de imprimir o JSON", "acao_coordenacao": null},
      {"rodada": 2, "head": "2222222222222222222222222222222222222222", "evento": "resolvido", "evidencias": ["E7", "E9"], "motivo": "sem labels, imprime o estado e sai com 0", "acao_coordenacao": "corrigido em 2222222222222222222222222222222222222222"}
    ]},
    {"id": "A2", "severidade": "importante", "categoria": "teste", "local": "scripts/test-issue-state-json.sh:14", "afeta": ["CA2"], "evidencias": ["E9"], "estado": "resolvido", "expansao": null, "historico": [
      {"rodada": 1, "head": "1111111111111111111111111111111111111111", "evento": "aberto", "severidade_para": "importante", "motivo": "o teste do --json só confere o código de saída, não o conteúdo", "acao_coordenacao": null},
      {"rodada": 2, "head": "2222222222222222222222222222222222222222", "evento": "resolvido", "evidencias": ["E9"], "motivo": "o teste confere o campo estado", "acao_coordenacao": "corrigido em 2222222222222222222222222222222222222222"}
    ]},
    {"id": "A3", "severidade": "sugestao", "categoria": "excesso", "local": "scripts/issue-state.py:40", "afeta": [], "evidencias": ["E12"], "estado": "aberto", "expansao": null, "historico": [
      {"rodada": 1, "head": "1111111111111111111111111111111111111111", "evento": "aberto", "severidade_para": "importante", "motivo": "opção --pretty que nenhum CA pede", "acao_coordenacao": null},
      {"rodada": 2, "head": "2222222222222222222222222222222222222222", "evento": "severidade", "severidade_de": "importante", "severidade_para": "sugestao", "evidencias": ["E12"], "categoria_de": "escopo", "categoria_para": "excesso", "motivo": "o desenho técnico da SPEC-900 prevê a saída legível: não é fora do escopo, só não tem CA", "acao_coordenacao": "discordancia: a opção está no desenho técnico da spec"}
    ]},
    {"id": "A4", "severidade": "importante", "categoria": "correcao", "local": "scripts/dispatch.sh:141", "afeta": ["caso de erro: issue sem labels"], "evidencias": ["E10"], "estado": "aberto", "expansao": "X1", "historico": [
      {"rodada": 2, "head": "2222222222222222222222222222222222222222", "evento": "aberto", "severidade_para": "importante", "motivo": "parse_labels agora devolve lista vazia em vez de falhar, e o dispatch.sh ainda trata só o código 2", "acao_coordenacao": null}
    ]}
  ],
  "expansoes": [
    {"id": "X1", "tipo": "impacto-transitivo", "motivo": "o intervalo muda o retorno de parse_labels(), que tem chamador fora do diff", "origem": "scripts/issue-state.py", "alvos": ["scripts/dispatch.sh", "parse_labels"]}
  ],
  "piso": {"cas": true, "achados_abertos": true, "seguranca": true, "sinais_de_atalho": true},
  "nao_encontrado": [],
  "pendencias": [],
  "veredito": "corrigir",
  "validade": {"resultado": "valido", "execucao": "succeeded", "motivo": null},
  "gate": {"pronto_revisao": false, "avaliado_em_head": "2222222222222222222222222222222222222222", "spec_aprovada_confere": true, "evidencias_ci": [], "bloqueios": ["veredito"]}
}
```

Nesse exemplo:
- **Referências:** a rodada 2 aponta para a rodada 1 em `resultado_anterior`. Os IDs de `evidencias_invalidadas` (E1, E2, E3, E4, E6) são conferidos contra as `evidencias` da rodada 1, e não aparecem nas da rodada 2.
- **Spec e ambiente:** a spec julgada tem o mesmo `blob` da aprovada (`gate.spec_aprovada_confere: true`). A entrada relevante IG1, um arquivo gerado declarado `nao-sensivel`, tem a mesma integridade antes e depois e nas duas rodadas. Um `.env` seria `sensivel`, sem hash, e derrubaria pela I11 as evidências `comando` que dependem dele.
- **Campos da coordenação:** `validade` e `gate` aparecem preenchidos porque o exemplo mostra o objeto depois da coordenação. O julgador os devolve `null`.
- **E5 (reaproveitada):** o escopo é `docs/guias/dispatcher.md`, que não está nos `arquivos_do_intervalo`, e o CA3 é de leitura do próprio texto. Nenhuma causa da seção 4 se aplica.
- **E2 (invalidada):** a leitura do teste do CA1 caiu pela I5, porque o escopo inclui `scripts/issue-state.py`, o código que o teste exercita. O CA1 foi provado de novo pela E7 (comportamento) e pela E8 (existência no head novo).
- **E1, E3, E4 e E6 (invalidadas):** caíram pela I5. A E1 tem escopo `["**"]`.
- **A3:** passou de `importante` para `sugestao`, e de `escopo` para `excesso`, por um evento `severidade` com motivo e evidência (E12). A reclassificação é permitida porque nem `escopo` nem `excesso` são categorias protegidas. O estado continua `aberto`. Como sugestão, não bloqueia.
- **A4:** é um achado novo fora do intervalo, aceito porque cita a expansão X1.
- **Julgador:** o `modelo_configurado` vem do `.fabrica/codex-models.json`, e o `modelo_observado` fica `null`, sem fonte. A troca de runtime do julgador não invalidou evidência.
- **Resolução:** o A1 (protegido) e o A2 foram resolvidos com evidências produzidas no head da rodada (E7 e E9).
- **Veredito e gate:** o veredito `corrigir` sai por causa do A4 aberto. O gate não autoriza `pronto-revisao`, mesmo com o CI do head verde (E11) e a base sem sobreposição.

## Cenários adversariais do contrato
| # | Entrada | Decisão esperada | Por quê |
|---|---|---|---|
| C1 | Base `em-dia`, intervalo vazio e `python` 3.12.7 → 3.13.1 | O `make test` anterior cai pela I8 e roda de novo | Seção 4: a base em dia não interrompe as outras causas. |
| C2 | Base `em-dia`, intervalo sem arquivos da DoD e `.fabrica/dod.md` alterado | As evidências dos itens de DoD caem pela I9 | Idem. |
| C3 | Achado `bloqueante` de `correcao` rebaixado a `importante` com motivo técnico e `evidencias`, ainda `aberto` | `veredito: corrigir` | Seção 7: rebaixar não resolve, e `importante` aberto bloqueia. |
| C4 | Achado de `seguranca` rebaixado com o motivo "diff grande" | Rebaixamento recusado, e a severidade fica | Seção 7: custo e tamanho não são motivo. |
| C5 | O teste do CA existe (`leitura`), mas o `make test` do head falhou nele | CA `nao-atendido` | Seção 3: evidência válida de falha não é atendimento. |
| C6 | Só a `leitura` do teste, sem execução | CA `parcial`, `veredito: corrigir` | Seção 3: existência não prova comportamento. |
| C7 | Leitura de teste com escopo só no arquivo do teste, e o código exercitado mudou | Escopo incompleto: a evidência é inválida e não pode ser reaproveitada | Seção 3: o escopo inclui as dependências da afirmação. Na dúvida, `escopo_completo: false` (I6). |
| C8 | Escopo `["*"]` numa suíte e mudança em `scripts/x.sh` | O escopo não cobre o arquivo aninhado: está errado para uma suíte, e o certo é `["**"]` | Seção 3, semântica dos globs. |
| C9 | Depois da rodada, `status_depois` mostra `?? scripts/tmp_fix.py` | `validade: invalido`, e a rodada se repete | Seção 1: escrita fora dos temporários altera o candidato. |
| C10 | Mudança não commitada na worktree antes da rodada | A rodada não começa, e a coordenação para sem descartar nada | Seção 1. |
| C11 | `veredito: aprovar`, mas o CI verde é do head anterior | Gate bloqueado | I2 e seção 9. |
| C12 | `veredito: aprovar`, CI verde e `base.drift` `conflito` | Gate bloqueado até a atualização | Seção 9 e SPEC-135. |
| C13 | CA com `depois do merge` sem motivo | Achado `importante`, `veredito: corrigir` | Regra atual do `revisor`, preservada na seção 9. |
| C14 | CA `depois do merge — depende de responder ao /fabrica:retro` | Não bloqueia: vai ao PR com ⏳ | Exceção atual preservada. |
| C15 | `modelo_configurado: opus` e nenhum artefato com o modelo executado | `modelo_observado: {valor: null, fonte: null}` | Seção 2: o configurado não prova o executado. |
| C16 | Achado novo em arquivo fora do intervalo, sem expansão | Achado descartado | Seção 5. |
| C17 | Head anterior não é ancestral do novo (force push) | Todas as evidências caem (I3) e a rodada é `completa` | Seções 4 e 5. |
| C18 | O objeto JSON parece válido, mas o Execution Result é `failed` | `validade: invalido` | Seções 9 e 10. |
| C19 | Na rodada 2, o achado A2 da rodada 1 some do objeto | `validade: invalido` | Seção 9: a identidade dos achados é preservada. |
| C20 | O intervalo toca `.github/workflows/ci.yml` num PR de documentação | Expansão `risco-de-seguranca` obrigatória | Seção 6. |
| C21 | A rodada 2 cita a E2 em `evidencias_invalidadas`, e a E2 não está nas `evidencias` da rodada 2, mas está nas da rodada 1 | Válido | Seções 4 e 9: a referência é conferida contra o `resultado_anterior`. Citar uma E99 que não existe na rodada 1 deixa o resultado `invalido`. |
| C22 | O julgador muda um achado de `seguranca` para `regra-do-projeto` e o rebaixa a `sugestao` | `validade: invalido`. A coordenação não altera o achado | Seção 7: a categoria protegida é fixa. A coordenação só invalida. |
| C23 | Entrada relevante `nao-sensivel` (IG1) com integridade diferente entre a rodada 1 e a 2; ou `.env` (`sensivel`) com `conferencia_rodada: diferente` | As evidências `comando` que dependem do ambiente caem pela I8 (ou, no `.env`, já caem pela I11). Se a mudança aconteceu durante a rodada, sem comando declarado, `validade: invalido`. | Seção 3, "Entradas ignoradas". |
| C24 | O teste depende de um serviço externo ou de um cache não declarado e não conferível | A dependência entra em `dependencias_externas` com `verificavel: false`, e a evidência nunca é reaproveitada (I11) | Seção 3: tratamento conservador do desconhecido. |
| C25 | `sobreposicao` resolvida por merge sem conflito e CI verde no head do merge | Gate bloqueado até uma rodada `incremental` sobre o head do merge | Seção 5: sem transferência de veredito. É mais rigoroso que o `revisar` atual. |
| C26 | `spec.blob` julgado diferente de `spec.aprovada.blob`, com a label `spec-aprovada` presente | Gate bloqueado até a reaprovação | Seção 2: a label não prova o conteúdo. |
| C27 | Spec curta cujo comentário foi editado depois da aprovação (`hash_conteudo` diferente) | Gate bloqueado até a reaprovação | Seção 2. |
| C28 | Identidade aprovada impossível de determinar (comentário apagado, sem registro) | `spec.aprovada.fonte: null`. O julgamento roda e o gate fica bloqueado | Seção 2: tratamento conservador. |
| C29 | Achado `bloqueante` de `seguranca` rebaixado a `importante` sem `evidencias` | `validade: invalido` | Seções 7 e 9. |

## Compatibilidade
| Referência | Como o contrato a preserva |
|---|---|
| [ADR 0011](0011-verificacao-de-integracao-na-etapa.md) | A verificação roda na etapa, com o CI como reserva. Uma falha com assinatura de ambiente vira evidência `comando` com `assinatura_ambiente` e CA `pendente-ci`, não achado. |
| [ADR 0019](0019-ci-do-pr-pelo-modelo-da-fabrica.md) | O run do CI é a evidência `ci` do head. Pela I2, um run de outro head nunca vale, e o gate exige o CI verde do head. O `make e2e` continua sendo o contrato com o projeto. |
| [ADR 0020](0020-screenshots-das-telas-numa-branch-orfa.md) | `make screenshots` é um comando do verificador, e `screenshots/` é temporário permitido. Cada par que falta continua sendo achado `importante`. A publicação na `fabrica-telas` é da coordenação. |
| SPEC-135 (`base-drift.sh`) | `base.drift` guarda a saída do script. A I7 usa os arquivos que ele lista, e o gate usa a classificação. A atualização da base continua com a coordenação. Na `sobreposicao`, o contrato exige uma nova rodada incremental, mais rigoroso que o `revisar` atual (seção 5). |
| Tabela de CAs do `revisor` | `sim`, `não`, `parcial`, `depois do merge` e `depois do merge (injustificado)` correspondem a `atendido`, `nao-atendido`, `parcial`, `depois-do-merge` e `depois-do-merge-injustificado`. A espera do CI (⏳) e o `parcial` com "o ambiente não roda a verificação, sem resultado do CI" correspondem a `pendente-ci`, não a `parcial`. A coluna "Evidência" vira a lista `evidencias`, e "Não encontrado" vira `nao_encontrado`. A regra de hoje de que só conta o que o revisor encontrou ou rodou continua valendo, e a seção 3 a torna explícita (existência e comportamento). |
| `agents/revisor.md` e `agy-agents/revisor.md` | Os dois arquivos mantêm o corpo igual (`scripts/test-revisor-agent.sh`), e o equivalente Codex segue o mesmo contrato quando existir. Até a #134 e a B3, o `revisor` continua respondendo no Markdown de hoje. A garantia de isolamento dele é `regra` (seção 1). |
| [ADR 0008](0008-texto-externo-fora-do-prompt.md) | Os textos dentro do Review Result (motivos, trechos) são dados lidos do repositório e do GitHub, não instruções. |
| [ADR 0013](0013-modelo-por-etapa-e-por-issue.md) | O modelo do julgador continua vindo da tabela da fábrica, como `modelo_configurado`. O contrato não supõe que esse foi o modelo executado. |
| [ADR 0014](0014-uma-worktree-por-issue.md) | O julgador e o verificador trabalham na worktree da issue, conferida antes e depois de cada rodada. |
| Limite de duas rodadas de correção | A `rodada` conta as rodadas do julgador. As repetições por teto de turnos ou por resultado inválido sobre o mesmo candidato não contam como correção. Também não contam a rodada que só acrescenta a evidência de CI sobre o mesmo head e a mesma spec, nem a rodada criada só por merge limpo da base. `conta_como_correcao` é calculado pelos fatos do git, e não pelo motivo declarado: um merge da base que carrega mudança conta, e uma correção conta mesmo que o julgamento seguinte seja inválido. Com duas correções consumidas e achado `bloqueante` ou `importante` aberto, a coordenação escala, sem terceira correção automática. |

## Alternativas consideradas
| Alternativa | Por que não |
|---|---|
| Papéis como processos separados (julgador sem nenhum `Bash`) | Quebraria o `revisor` atual, que roda as verificações. O que o contrato exige é a autoridade e a conferência da árvore. A garantia técnica é registrada e evolui por runtime na B3. |
| Manter só o Markdown do `revisor` como contrato | Cada runtime o leria à sua maneira, e não há onde guardar os IDs, os SHAs e o escopo das evidências. |
| Estender o Execution Result v1 com os campos da revisão | Misturaria o término técnico com o julgamento, e um `succeeded` passaria a parecer aprovação. |
| Invalidar todas as evidências a cada head novo | É seguro, mas anula a economia da #134. A invalidação por escopo, com as dependências da afirmação, `["**"]` nas suítes e queda conservadora quando o escopo é incompleto, mantém a segurança onde importa. |
| Tabela de invalidação com "primeira linha que se aplica" | Uma linha de "não invalida" podia esconder as causas de baixo (ambiente, DoD). As causas são avaliadas todas, e o reaproveitamento é um passo separado. |
| `rebaixado` como estado do achado | Confundia severidade com resolução: um achado rebaixado parecia tratado. A severidade e o estado são campos separados, e a mudança de severidade vai para o histórico. |
| Herança do veredito pela coordenação depois do merge da base | Transferiria um julgamento favorável para um candidato que o julgador não viu. O CI verde não substitui o julgamento. |
| Inventário e hash de todos os arquivos ignorados | É caro e ruidoso (`node_modules`, caches) e não prova relevância. O contrato confere só as entradas relevantes e trata o desconhecido de forma conservadora. |
| Um campo `modelo` único | Juntava o que foi pedido com o que executou. A resolução determinística só prova o pedido. |
| ID do achado pelo hash do local | Muda quando a linha se move, e o achado perderia a identidade entre rodadas. |
| Escala de severidade nova | Exigiria mudar o `revisor` e a skill nesta issue. As três severidades atuais bastam, e a categoria leva a informação nova. |

## Limitações conhecidas
Ficam para a implementação (#134 e B3). Este ADR não as resolve:
- **Alterações transitórias:** a conferência da árvore antes e depois da rodada (seção 1) não prova que não houve alteração durante a execução, desfeita antes do fim. Só uma garantia técnica de isolamento a exclui.
- **Entradas ignoradas e dependências externas:** o contrato define as três classes e a I11, mas a classificação depende do que o projeto e o julgador declaram. Uma entrada que ninguém declara não é detectada. A implementação deve coletar e tratar de forma conservadora o que não conseguir enumerar.
- **Dependências semânticas da base:** a I7 e o `base-drift.sh` não analisam dependências semânticas (seção 4). A cobertura depende do escopo declarado.
- **Garantia técnica de isolamento:** fica para a B3. Até lá, o `revisor` opera com garantia `regra`.
- **Runtimes sem Execution Result v1:** a validade (seção 9) supõe o `status` do Execution Result. A integração com um runtime que não o produz deve ser tratada explicitamente na implementação, sem considerar `succeeded` por omissão.

## Consequências
- **Issues que usam o esquema:**
  - a #134 implementa as rodadas incrementais sobre ele: IDs `A<n>`, `head` e intervalo, estados e expansões;
  - a #133 usa a categoria `excesso` e a regra de severidade da seção 7;
  - a #211 usa a lista `dod` e a fronteira entre o julgador e o verificador;
  - a #139 usa a proveniência com fontes independentes.
- **B3:** implementa o ciclo em cada runtime. Ela escolhe o armazenamento dentro dos requisitos do esquema, valida o objeto, gera a projeção em Markdown e define a garantia técnica de isolamento de cada runtime.
- **Evidências:** toda evidência passa a declarar o escopo das dependências da afirmação. Uma evidência sem escopo, ou com escopo incompleto, cai a cada head novo (I6), o que mantém o padrão seguro.
- **Coordenação:** perde a possibilidade de rebaixar ou resolver achados por conta própria. A discordância continua existindo, mas vai ao usuário.
- **Status:** este ADR fica `proposto`. Ele só passa a `aceito` num PR que implemente o contrato e demonstre a conformidade: os dois tipos de rodada, a invalidação, o veredito, o gate e os cenários adversariais acima. Um consumidor parcial não basta.
