# SPEC-275: protege trabalho não integrado na limpeza de worktrees (Parte 1 — proteção imediata)

**Issue:** #275 · **PRD:** nenhuma funcionalidade específica (infraestrutura da fábrica, como a SPEC-182) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** M (só a Parte 1)
**Status:** rascunho · **Atualizada em:** 2026-12-02

## Contexto
A [SPEC-182](SPEC-182.md) e o [ADR 0014](../docs/adr/0014-uma-worktree-por-issue.md) criaram a worktree por issue. O `scripts/issue-worktree.sh clean` remove a worktree e a branch local quando o PR mais recente da branch está `MERGED` **ou** `CLOSED`, a worktree está limpa e o `HEAD` está contido no `headRefOid` ([`scripts/issue-worktree.sh:154`](../scripts/issue-worktree.sh#L154)). No EXP-03A, executado sobre o baseline histórico `09ad465` (`0.71.0`), um PR `CLOSED` sem integração e sem outra referência perdeu a worktree, a branch e o reflog, e dois commits só foram recuperados com `git fsck`. O usuário aprovou dividir a #275 em três partes ([resposta](https://github.com/ftenorio99/fabrica/issues/275#issuecomment-7319595591), [triagem rodada 2](https://github.com/ftenorio99/fabrica/issues/275#issuecomment-7319645427)). Esta spec cobre só a **Parte 1, proteção imediata**. A Parte 2 é a [#277](https://github.com/ftenorio99/fabrica/issues/277) e a Parte 3 é a [#278](https://github.com/ftenorio99/fabrica/issues/278).

**Baselines.** O `09ad465765a6bb7a3f08061407df566690d3f372` (`0.71.0`) é o baseline histórico do EXP-03A, preservado como registro do ambiente em que o experimento foi executado; ele não é o baseline de implementação desta spec. A baseline de implementação é a `main` efetiva `9aef6d81ae538a2eed80b216429d7431eb6817e8` (`0.73.0`, árvore `bad8beb3c2b1ae7c3ae00bb18e46be3bcee183b1`), integrada a esta branch por merge. A previsão de publicação é `0.74.0`, sujeita à baseline efetiva no portão de publicação ([SPEC-270](SPEC-270.md)).

## Objetivo
O fechamento de um PR sem merge deixa de autorizar o descarte local. O `clean` só remove sozinho a worktree de um único PR `MERGED`, com resposta do `gh` válida e comprovadamente completa, e preserva, com motivo explícito, todo o resto.

## Comportamento esperado
### `clean`
Para cada pasta diretamente abaixo de `<clone>/.worktrees/`, inclusive as ocultas, nesta ordem:

1. A pasta não é worktree registrada no Git, ou é uma worktree registrada com `HEAD` destacado: a linha é `mantida <nome> - desconhecida`, sem consulta. Isso não muda. Uma worktree registrada com nome não numérico (ex.: `.worktrees/12-x`) segue os passos 2 a 5 como as numéricas, como hoje.
2. **Consulta obrigatória:** `gh pr list --head <branch> --state all --limit 30 --json number,state,headRefOid`. Os campos são os de hoje, sem campo novo. O `--limit 30` só torna explícito o padrão atual do `gh` (seção "Completude da consulta"). Todas as consultas acontecem antes de qualquer remoção, como já é hoje.
3. **Validação da resposta**, em duas categorias (seção "Validação da resposta").
4. **Falha do `gh`, erro de parsing ou resposta semanticamente inválida** em qualquer consulta: nenhuma worktree do lote é removida, inclusive as já consultadas e elegíveis. Nenhuma linha `removida` é impressa, o stderr leva uma mensagem com o nome da branch e a saída é `1`. As linhas `desconhecida` já impressas no passo 1 continuam podendo aparecer.
5. **Decisão**, na primeira linha da tabela que casar. `<k>` é a quantidade de itens da resposta já validada:

| Situação dos PRs da branch | Condição local | Ação | Linha |
|---|---|---|---|
| `<k>` = 0 | — | mantém | `mantida <nº> <branch> em-andamento` |
| algum item `OPEN`, com qualquer `<k>` ≥ 1 | — | mantém | `mantida <nº> <branch> em-andamento` |
| `<k>` ≥ 2, nenhum item `OPEN` (inclusive `<k>` = 30, a resposta não comprovadamente completa) | — | mantém; não escolhe o mais recente | `mantida <nº> <branch> pr-ambiguo` |
| `<k>` = 1, `CLOSED` | qualquer: limpa ou suja, com o `HEAD` igual, atrás ou à frente do `headRefOid`, publicada ou não, com o conteúdo integrado ou não | mantém worktree, branch e reflog | `mantida <nº> <branch> pr-fechado` |
| `<k>` = 1, `MERGED` | `git status --porcelain` não vazio, **ou** o próprio `git status` saiu com código diferente de `0` | mantém | `mantida <nº> <branch> trabalho-local` |
| `<k>` = 1, `MERGED` | `HEAD` não ancestral de `headRefOid` nem igual a ele, ou o `merge-base` falhou (ex.: `headRefOid` ausente do repositório local) | mantém | `mantida <nº> <branch> trabalho-local` |
| `<k>` = 1, `MERGED` | limpa e contida no PR | `git worktree remove` + `git branch -D`, como hoje | `removida <nº> <branch>` (ou `mantida <nº> <branch> erro`, se um dos dois comandos falhar, como hoje) |

6. No fim, `git worktree prune` e saída `0`, como hoje.

**Fronteiras da contagem de PRs:** 0, 1 e 2 ou mais são os três casos, sem outro. "Mais recente" deixa de decidir qualquer coisa.

**O que não muda:** o formato das linhas (`<ação> <nome> <branch|-> [<motivo>]`), as saídas `0` e `1`, os motivos `em-andamento`, `trabalho-local`, `desconhecida` e `erro`, a mensagem do `gh` que falha e o caminho de um único PR `MERGED`. Esse caminho continua sem conferir destino, repositório nem ref de recuperação, porque isso é da #277.

### Completude da consulta
A ajuda do `gh pr list` da versão instalada (2.106.0) documenta `--limit` como "Maximum number of items to fetch (default 30)" e não documenta total de itens, paginação nem resposta parcial. Por isso o script só considera uma resposta completa pelo que ele mesmo confere:

| Situação | Tratamento |
|---|---|
| `gh` sai com código diferente de `0`, com qualquer stdout, inclusive JSON válido | falha (passo 4). Um resultado parcial acompanhado de erro nunca é lido |
| `gh` sai com `0` e a resposta passa na validação com `<k>` < 30 | completa: a tabela do passo 5 decide |
| `gh` sai com `0` e a resposta passa na validação com `<k>` = 30 | **não comprovadamente completa:** pode haver mais PRs além do limite. Ela nunca autoriza remoção. Como `<k>` ≥ 2, a tabela já dá `em-andamento` (algum `OPEN` visto) ou `pr-ambiguo` |
| `<k>` > 30 | resposta semanticamente inválida (o `gh` devolveu mais do que pediu) |

**Exatamente um PR** só é afirmado quando valem todas: o `gh` saiu com `0`; o stdout é um único valor JSON; ele é uma lista com um item; o item passou em todas as regras de validação; e o limite pedido é maior que 1 (é 30, fixo no script). Fora disso, a resposta não autoriza remoção.

**Números repetidos:** dois itens com o mesmo `number` tornam a resposta semanticamente inválida, e o lote é abortado (passo 4), mesmo que os itens sejam idênticos. Num repositório, o número identifica um PR só, e a repetição torna a contagem não confiável.

**Fora desta parte:** se o PR devolvido pertence de fato a esta branch neste repositório. O `--head` não aceita `<owner>:<branch>`, segundo a própria ajuda, e um PR de fork com o mesmo nome de branch pode aparecer na resposta. A identidade completa (`headRefName`, `baseRefName`, `isCrossRepository`, `mergedAt`) é da #277.

### Validação da resposta
As regras valem para o `clean` e para o diagnóstico do `ensure`. A ordem dos itens não importa. Campos além dos três pedidos são ignorados.

| Categoria | Quando | Mensagem no stderr |
|---|---|---|
| **Erro de parsing** | o stdout está vazio, não é JSON ou tem mais de um valor JSON (ex.: `[] []`) | `issue-worktree: resposta inesperada do gh para a branch '<branch>' (JSON inválido); nenhuma worktree foi removida.` |
| **Resposta semanticamente inválida** | um único valor JSON que viola uma regra da tabela abaixo | `issue-worktree: resposta inesperada do gh para a branch '<branch>' (fora do contrato: <regra>); nenhuma worktree foi removida.` |

O começo `resposta inesperada do gh para a branch '<branch>'` e o fim `; nenhuma worktree foi removida.` são os da mensagem de hoje. A categoria vem entre parênteses. Nenhuma skill lê esse texto: elas só leem a saída `1`.

| Regra | Viola (exemplos de fixture) | `<regra>` na mensagem |
|---|---|---|
| o valor é uma lista | objeto, texto, número, `null` | `não é lista` |
| a lista tem no máximo 30 itens | 31 itens | `mais de 30 PRs` |
| cada item é um objeto | `null`, `12`, `"x"`, `[]` | `item <i> não é objeto` |
| `number` é número JSON inteiro ≥ 1 | ausente, `null`, `0`, `-3`, `1.5`, `"12"` | `item <i>: number inválido` |
| os `number` são distintos | dois itens com `number` `7` | `number <n> repetido` |
| `state` é `OPEN`, `CLOSED` ou `MERGED`, exatamente | ausente, `null`, `"DRAFT"`, `"merged"`, `1` | `item <i>: state inválido` |
| `headRefOid` casa com `^[0-9a-f]{40}$` | ausente, `null`, `"aaaa"`, 40 hex maiúsculos, 64 hex, número | `item <i>: headRefOid inválido` |

`<i>` é a posição do item na lista, a partir de 1. Os textos de `<regra>` ajudam o diagnóstico, e os testes conferem só a categoria e o nome da branch.

### `ensure`
**O que conta no limite de 3** (não muda). A contagem usa as worktrees registradas no Git (`git worktree list --porcelain`) cujo caminho fica diretamente abaixo de `<clone>/.worktrees/` e cujo nome é só de dígitos. O limite é inclusivo: com 3 contadas, a quarta criação é recusada; com 2, ela é aceita.

| Situação em `<clone>/.worktrees/` | Conta no limite | `clean` | Linha no diagnóstico da saída `5` |
|---|---|---|---|
| worktree registrada com nome numérico (`.worktrees/12`), inclusive preservada (`pr-fechado`, `pr-ambiguo`, `trabalho-local`) ou com `HEAD` destacado | sim | consulta e decide (passo 5); com `HEAD` destacado, `desconhecida` | sim |
| worktree registrada com nome não numérico (`.worktrees/12-x`) | não | consulta e decide (passo 5), como hoje | não |
| pasta não registrada, com qualquer nome (`.worktrees/8`, `.worktrees/notas`) | não | `mantida <nome> - desconhecida` | não |
| worktree registrada cuja pasta sumiu | sim, até o `git worktree prune` do fim do `clean` | não é visitada | sim, como `motivo desconhecido` |

**Ordem do `ensure <nº> <branch>`** (não muda; o caminho pedido é `<clone>/.worktrees/<nº>`):

| Caso | Saída | `gh` |
|---|---|---|
| o caminho pedido já é worktree registrada na mesma branch: **reuso** | `0` e o caminho, mesmo com 3 contadas | não chama |
| o caminho pedido é worktree registrada noutra branch | `3`, mensagem atual | não chama |
| o caminho pedido existe e **não é worktree registrada** | `3`, mensagem atual ("a pasta … existe e não é uma worktree do git"), antes da contagem e mesmo com 3 contadas; nada é criado e a pasta fica intocada | não chama |
| a branch está em uso noutra pasta | `4`, mensagem atual | não chama |
| 3 ou mais contadas | `5` (abaixo) | só no diagnóstico |
| demais casos | cria e sai com `0` | não chama |

**Saída `5`:**
- A primeira linha do stderr continua idêntica à de hoje: `issue-worktree: já há <n> worktrees de issue neste clone: #<a> (<branch>), …. A fábrica aceita 3; termine uma antes.`
- **Diagnóstico novo**, só no caminho da saída `5`: depois da primeira linha, vem uma linha no stderr por worktree contada. Ela é calculada pela mesma consulta, validação e tabela do `clean`, por melhor esforço, sem remover nada. A classificação vale para o momento da consulta e não promete o resultado de uma remoção futura:

| Classificação | Linha (`issue-worktree: #<nº> (<branch>): …`) |
|---|---|
| `em-andamento` | `em andamento (PR #<n> aberto)` ou `em andamento (sem PR)` |
| `pr-fechado` | `preservada: o PR #<n> foi fechado sem merge, e fechar o PR não autoriza o descarte. A fábrica ainda não tem o descarte explícito; decida você (docs/solucao-de-problemas.md).` |
| `pr-ambiguo` | `preservada: a branch tem <k> PRs (#<a>, #<b>…) e nenhum aberto; a fábrica não escolhe um deles. Decida você (docs/solucao-de-problemas.md).` Com `<k>` = 30, o texto diz `30 ou mais PRs` |
| `trabalho-local` | `preservada: o PR #<n> foi mergeado, mas há trabalho fora dele. Envie o trabalho ou decida você (docs/solucao-de-problemas.md).` |
| elegível pela regra atual (um único `MERGED`, limpa e contida) | `elegível à remoção pela regra atual (PR #<n> mergeado, worktree limpa e contida nele). A próxima etapa ou o /fabrica:avancar reavalia antes de remover, e o resultado pode mudar. Até a #277, a remoção não guarda ref de recuperação: num squash, os commits originais ficam sem ref local.` |
| `gh` falhou, resposta inválida, `HEAD` destacado ou pasta sumida | `motivo desconhecido (o gh falhou ou respondeu fora do esperado).` Para `HEAD` destacado ou pasta sumida: `motivo desconhecido (worktree sem branch ou sem pasta).` |

- A saída continua `5` e nada é criado, com o `gh` funcionando ou falhando. No caminho de sucesso e nas saídas `3` e `4`, o `ensure` continua sem chamar o `gh`.

### Consumidores
| Consumidor | Hoje | Depois |
|---|---|---|
| `skills/avancar/SKILL.md`, passo 1 e relatório | alerta das linhas `removida` e `mantida … trabalho-local` | alerta também de `mantida … pr-fechado` e `mantida … pr-ambiguo`. A saída `1` continua anotada nos alertas |
| `skills/status/SKILL.md`, alertas | "worktree que sobrou" para o PR mais recente `MERGED` **ou** `CLOSED`, com "a próxima etapa ou o `/fabrica:avancar` a remove" | três textos, pelos PRs da branch que ele já lê (`number,state`, consulta sem mudança). **Um único `MERGED`:** "`<repo>`: a worktree da #<nº> é de um PR mergeado e pode ser elegível à remoção pela regra atual. A próxima etapa ou o `/fabrica:avancar` reavalia e só a remove se estiver limpa e contida no PR. Até a #277, essa remoção não guarda ref de recuperação dos commits originais." **Um único `CLOSED`:** "`<repo>`: a worktree da #<nº> está preservada: o PR #<pr> foi fechado sem merge. Ela ocupa uma das 3 vagas até você decidir ([como](../../docs/solucao-de-problemas.md))." **2 ou mais PRs, nenhum aberto:** "`<repo>`: a worktree da #<nº> está preservada: a branch tem mais de um PR e nenhum aberto. Decida você ([como](../../docs/solucao-de-problemas.md))." O `status` só lê e nunca autoriza remoção |
| `skills/spec/SKILL.md` e `skills/implementar/SKILL.md`, passo 2 | "remove as worktrees de PRs já fechados" | "remove as worktrees elegíveis de PRs já mergeados (as de PR fechado sem merge ficam preservadas)". O uso da saída do `clean` não muda: só a saída `1` gera aviso |
| `skills/status/estados.md`, linha da worktree da issue | "removida depois do PR fechado" | "removida depois do merge do PR, se continuar elegível; a de PR fechado sem merge fica preservada ([ADR 0029](../../docs/adr/0029-fechamento-de-pr-nao-autoriza-descarte.md))". Labels, marcadores e estados não mudam |
| `scripts/dispatch.sh`, `templates/workflows/agente.yml`, `opencode/` | não leem a saída do `clean` (o OpenCode lê o texto das skills) | sem mudança |
| `scripts/test-issue-worktree.sh` | o caso `feat/40-x` (um `CLOSED` com `headRefOid` `aaaa` e um `MERGED`) espera `removida`. O caso `feat/43-x` (`CLOSED` com commit fora) espera `trabalho-local` | `feat/40-x` passa a esperar `pr-ambiguo`, e a fixture usa SHAs válidos. `feat/43-x` passa a esperar `pr-fechado`. O caso de remoção com um único `MERGED` (`feat/40-x` com só o PR `MERGED`, ou um caso novo equivalente) continua esperando `removida` |

**Compatibilidade com as versões `0.72.0` e `0.73.0`:** nenhuma das duas alterou o contrato do `issue-worktree.sh`, as linhas do `clean` nem os textos que `avancar`, `status`, `spec` e `implementar` leem desse script. A `0.72.0` (SPEC-262) acrescentou a identidade do `fabrica:spec` (D37, no passo 5 do `spec`) e as linhas do núcleo de revisão no `estados.md`; a linha da worktree continua na linha 40 do arquivo, e o passo 2 das skills continua com o mesmo texto. A `0.73.0` (SPEC-273) acrescentou o helper de posse offline do ADR 0028, que só lê o contrato do `issue-worktree.sh` e não é usado por nenhuma etapa. Por isso a tabela acima continua valendo.

### Arquivamento manual enquanto a #278 não existe
O manual (`docs/solucao-de-problemas.md`) passa a orientar, para `pr-fechado` e `pr-ambiguo`, o arquivamento manual com `git worktree remove <pasta>` **sem** `--force`, mantendo a branch local. A referência conceitual é o arquivamento manual da worktree da #245, feito com autorização do usuário, que liberou uma vaga preservando a branch e um checkpoint. O manual não publica caminhos, hashes de backup nem inventário de nenhuma máquina.

**Pré-condições**, todas, nesta ordem. Se uma falhar, não arquive:
1. **Autorização explícita do usuário** para aquela worktree, com número da issue e branch. Um agente só segue com essa autorização, dada para aquela worktree.
2. **Identidade confirmada:** o caminho aparece em `git worktree list --porcelain`, com `branch refs/heads/<branch>` (branch simbólica, sem `HEAD` destacado) e sem a linha `locked`. O `git -C <pasta> rev-parse HEAD` é o SHA que o usuário conferiu. Uma worktree travada não é arquivada.
3. **Sem atividade concorrente conhecida:** nenhuma sessão, etapa, `/fabrica:avancar` ou workflow usando a worktree ou a issue (ex.: `em-andamento` recente), e nenhuma operação do Git em curso nela (rebase, merge, cherry-pick, bisect).
4. **Sem trabalho fora do Git:** `git -C <pasta> status --porcelain` vazio (sem alteração rastreada nem arquivo não rastreado) e `git -C <pasta> status --porcelain --ignored` sem arquivo ignorado relevante. A documentação do Git define worktree limpa como "sem arquivos não rastreados e sem modificação em arquivos rastreados", então o `remove` sem `--force` não protege os ignorados: eles (ex.: `.env`, configuração local, dependências) somem com a pasta.
5. **Recuperabilidade confirmada:** `git rev-parse refs/heads/<branch>` é igual ao `HEAD` da worktree, e a branch não será apagada. Confira se outra ref contém a ponta (`git for-each-ref --contains <ponta>`, `git branch -r --contains <ponta>`).
6. **Backup independente quando necessário:** quando só a branch local contém a ponta, quando há arquivos ignorados relevantes ou quando algum metadado próprio da worktree importa, faça antes um backup fora do clone (ex.: `git bundle create <arquivo> <branch>`, conferido com `git bundle verify <arquivo>`, e a cópia dos arquivos ignorados). O local do backup é do usuário e não vai para issue, PR nem manual.
7. **Revalidação imediatamente antes:** repita os itens 2 a 5 logo antes do comando. Se algo mudou, pare.

**Comando:** `git worktree remove <pasta>`, sem `--force`. Se ele recusar, pare: não acrescente `--force`. Depois, a pasta sai de `git worktree list` e `git rev-parse refs/heads/<branch>` mostra o mesmo SHA. Um `ensure` posterior reusa a branch. Apagar a branch é outra decisão do usuário, fora desta orientação.

**O que manter a branch não preserva:** a branch guarda os commits e o reflog dela, que fica no diretório comum do repositório. Os metadados próprios da worktree saem com ela: o reflog do `HEAD` daquela worktree, o índice, as refs por worktree (`refs/bisect`, `refs/worktree`, `refs/rewritten`), o `config.worktree` (com `extensions.worktreeConfig`) e os arquivos ignorados da pasta.

A fábrica não ganha comando de arquivamento, e nenhuma etapa executa esta orientação.

## Telas
nenhuma (Interface: não)

## Critérios de aceite
| ID | Critério | Verificação |
|---|---|---|
| CA1 | Um único PR `CLOSED`, worktree limpa, `HEAD` igual ao `headRefOid`, branch publicada no remote local: `clean` imprime `mantida <nº> <branch> pr-fechado` e sai com `0`. A pasta, `refs/heads/<branch>` (com o mesmo SHA) e o reflog da branch continuam lá | unitário (`scripts/test-issue-worktree.sh`, repositório temporário com remote `--bare` e `gh` falso) |
| CA2 | Um único PR `CLOSED` e a worktree com 2 commits locais além do `headRefOid`: `pr-fechado`, e os 2 commits continuam alcançáveis por `refs/heads/<branch>` | unitário |
| CA3 | Um único PR `CLOSED`, branch nunca publicada e nenhuma outra ref contendo os commits (`git for-each-ref --contains <ponta>` só lista a branch): `pr-fechado`, e depois do `clean` a ponta continua alcançável pela branch, sem `git fsck` | unitário |
| CA4 | Um único PR `CLOSED` cujos commits foram aplicados por cherry-pick na `origin/main` (conteúdo igual, SHAs diferentes): `pr-fechado`, sem remoção | unitário |
| CA5 | Um único PR `CLOSED` e worktree suja: `pr-fechado`, sem remoção, e o arquivo não commitado continua lá | unitário |
| CA6 | Um PR `OPEN`: `em-andamento`. Sem PR: `em-andamento`. Um `CLOSED` antigo e um `OPEN` novo na mesma branch: `em-andamento`. Nenhum deles é removido | unitário |
| CA7 | Dois PRs, nenhum `OPEN`, com `{CLOSED, MERGED}` e com `{MERGED, MERGED}`, em que o `HEAD` está contido no `headRefOid` do mais recente: `mantida <nº> <branch> pr-ambiguo` nos dois casos, sem remoção | unitário |
| CA8 | Um único PR `MERGED`, limpa e contida: `removida <nº> <branch>`, sem a pasta e sem a branch local. Um único `MERGED` com arquivo não commitado, ou com commit fora do PR: `trabalho-local`. Pasta não registrada: `mantida <nome> - desconhecida`, intocada. Worktree registrada com nome não numérico, um único `MERGED`, limpa e contida: `removida`, como hoje | unitário |
| CA9 | Um único `MERGED`, worktree limpa e contida, e o `git status` falhando nela: `trabalho-local`, sem remoção. A falha é produzida gravando conteúdo inválido no arquivo de índice da worktree (caminho de `git -C <wt> rev-parse --git-path index`), o que não depende de permissões nem do usuário (vale como root). Logo antes do `clean`, o teste confere que `git -C <wt> status --porcelain` sai com código diferente de `0`; se sair com `0`, o caso **falha** com a mensagem "pré-condição do CA9 não ocorreu", e nunca conta como aprovado nem é pulado. Também: um único `MERGED` com `headRefOid` válido mas ausente do repositório local (o teste confere antes que `git cat-file -e <oid>` falha): `trabalho-local` | unitário |
| CA10 | Lote com 2 worktrees, a primeira elegível à remoção (um único `MERGED`, limpa e contida) e o `gh` falso falhando só na segunda consulta: saída `1`, nenhuma linha `removida`, as duas pastas e branches intactas e o stderr com o nome da segunda branch. O mesmo com o `gh` falso saindo com `1` e imprimindo no stdout um JSON válido com um único `MERGED` | unitário (`gh` falso que falha a partir da N-ésima chamada) |
| CA11 | Resposta inválida em qualquer worktree do lote, com a primeira elegível, um caso por fixture. **Erro de parsing:** stdout vazio; texto que não é JSON; dois valores JSON (`[] []`). **Semanticamente inválida:** objeto em vez de lista; item que não é objeto (`null`, `12`, `"x"`, `[]`); `number` ausente, `null`, `0`, negativo, fracionário (`1.5`) e textual (`"12"`); dois itens com o mesmo `number`, iguais ou não; `state` ausente, `null` e desconhecido (`"DRAFT"`, `"merged"`); `headRefOid` ausente, `null` e malformado (`"aaaa"`, 40 hex maiúsculos, 64 hex). Em cada caso: saída `1`, nenhuma linha `removida`, nada removido, e o stderr tem o nome da branch e `JSON inválido` (parsing) ou `fora do contrato` (semântica). Uma resposta válida com um campo a mais (ex.: `"title"`) não é inválida | unitário |
| CA12 | Fixture com 3 worktrees registradas de nome numérico (uma delas de PR `CLOSED` preservada), uma worktree registrada de nome não numérico (`7-x`), uma pasta não registrada de nome numérico (`8`) e uma não registrada não numérica (`notas`). O `ensure` de uma quarta issue (`9`) sai com `5`, não cria pasta nem branch, e a primeira linha do stderr fica no formato atual e cita só as 3 numéricas registradas. O `ensure 8 <branch>` sai com `3`, com a mensagem atual, sem chamar o `gh` e sem tocar a pasta. O `ensure` da worktree preservada sai com `0` e o mesmo caminho. Com só 2 numéricas registradas, mais a `7-x`, a `8` e a `notas`, o `ensure` de uma nova sai com `0` | unitário |
| CA13 | Na saída `5` do CA12, com o `gh` falso respondendo, o stderr tem uma linha por worktree contada, com a classificação da tabela "Diagnóstico novo". A de PR `CLOSED` cita o número do PR e diz que a fábrica ainda não tem o descarte explícito. A de um único `MERGED`, limpa e contida, diz `elegível à remoção pela regra atual`, `reavalia` e `#277`, e não diz que a etapa "a remove". Com o `gh` falso falhando, cada linha diz `motivo desconhecido` e a saída continua `5`. No caminho de sucesso do `ensure` (criação e reuso) e na saída `3`, um `gh` falso que falha se chamado não é chamado | unitário |
| CA14 | Os consumidores acompanham o contrato. O `skills/avancar/SKILL.md` cita `pr-fechado` e `pr-ambiguo` entre as linhas de alerta. O `skills/status/SKILL.md` não diz mais que a worktree de PR `CLOSED` "a próxima etapa ou o `/fabrica:avancar` a remove", tem os textos de `CLOSED` e de mais de um PR, e o texto de um único `MERGED` diz "pode ser elegível" e cita a #277. O `skills/spec/SKILL.md`, o `skills/implementar/SKILL.md` e o `skills/status/estados.md` não dizem mais que a remoção é "depois do PR fechado" ou "de PRs já fechados" | unitário (`grep` no `scripts/test-issue-worktree.sh`, como o CA17 da SPEC-182) |
| CA15 | Aceite operacional nativo, descrito na seção "Aceite operacional (CA15)": o `/fabrica:avancar <nº da issue de teste>`, com o plugin da branch, mantém a worktree e a branch de um PR de teste fechado sem merge, o relatório mostra `mantida <nº> <branch> pr-fechado`, e nenhum efeito no GitHub sai do conjunto permitido | manual, antes do merge — `claude --plugin-dir <clone temporário da fabrica>` na branch, com uma issue e um PR exclusivos num repositório de teste autorizado |
| CA16 | A decisão histórica fica intacta: `git diff origin/main -- specs/SPEC-182.md` vem vazio. No ADR 0014, `git diff --numstat origin/main -- docs/adr/0014-uma-worktree-por-issue.md` mostra só linhas acrescentadas e nenhuma removida, e a única linha acrescentada com texto é a remissão ao ADR 0029, logo abaixo da linha de status. O ADR 0029 existe com status `proposto`, regra substituída, motivação, evidência do EXP-03A, limitações temporárias e relação com #277 e #278 | manual (revisor) |
| CA17 | Completude da consulta. O `gh` falso registra os argumentos, e toda consulta do `clean` e do diagnóstico do `ensure` tem `--limit 30` e `--json number,state,headRefOid`, sem outro campo. Uma resposta válida com 30 itens, nenhum `OPEN`, em que um deles é `MERGED` com o `HEAD` contido: `pr-ambiguo`, sem remoção. Com 30 itens e um `OPEN`: `em-andamento`. Com 31 itens: saída `1`, `fora do contrato`, nada removido. Um único item `MERGED`, limpa e contida: `removida` (o caso do CA8, agora com a consulta conferida) | unitário |

**Casos adversariais não aplicáveis:** nenhum CA é verificado por `e2e`, então a regra não se aplica.

### Aceite operacional (CA15)
O clone temporário isola só os efeitos locais. Os efeitos no GitHub são delimitados assim:

- **Ambiente preferido:** um repositório de teste autorizado pelo usuário, sem o workflow do dispatcher (`.github/workflows/agente.yml` ausente, conferido antes), com as labels da fábrica. Ele é compatível com o objetivo do CA15, porque o `clean` age sobre o clone em que a sessão roda e o `gh` sobre o remote dele. São dois clones temporários, fora de `~/projetos/fabrica`: o da `fabrica` no commit da branch, usado como `--plugin-dir`, e o do repositório de teste, onde a sessão roda.
- **Repositório oficial, só se indispensável:** se o usuário disser que o repositório de teste não serve, o CA15 só roda no `ftenorio99/fabrica` depois de uma autorização específica do usuário, escrita na #275 antes de criar qualquer artefato remoto, que nomeie a issue e o PR de teste planejados. Valem as mesmas regras abaixo, e o dispatcher continua ausente (conferido antes).
- **Identidade dos artefatos:** uma issue com título `[teste SPEC-275 CA15] worktree de PR fechado sem merge`, com a label `agente` e corpo dizendo que é teste do CA15 da SPEC-275 e não deve ser processada por outro fluxo; uma branch `feat/<nº da issue de teste>-ca15-pr-fechado`, publicada, com 1 commit; e um PR dessa branch para a `main`, com o mesmo prefixo no título, fechado sem merge antes da execução. Os números e URLs ficam registrados antes da execução.
- **Isolamento da seleção:** o `/fabrica:avancar` roda sempre com o número da issue de teste, nunca sem argumento. Com número, ele só considera aquela issue. Antes de rodar, confirme que `gh issue list --label agente --state open` no repositório de teste lista só a issue de teste e que `issue-worktree.sh list` no clone temporário lista só a worktree dela. Com o PR fechado sem merge e a issue aberta, a issue fica num estado do usuário (linha `-` e inconsistência `pr-fechado-sem-merge` de `estados.md`), e o `avancar` não executa nenhuma etapa.
- **Efeitos permitidos durante o `/fabrica:avancar`:** leituras no GitHub (`gh repo view`, `gh issue list`, `gh issue view`, `gh pr list`, `gh pr view`, timeline) e, no clone temporário do repositório de teste, o `clean` e o `git worktree prune`. Antes e depois, o operador cria a issue, a branch, o commit e o PR, fecha o PR, comenta e fecha a issue.
- **Efeitos proibidos:** qualquer escrita do `/fabrica:avancar` no GitHub (comentário, label, edição, push, criação, edição, merge ou fechamento de PR, fechamento de issue); qualquer leitura ou escrita sobre issues e PRs que não sejam os de teste, além da listagem acima; qualquer comando no `~/projetos/fabrica` ou nas worktrees dele; `--force`, `git branch -D` ou descarte da worktree de teste; execução de workflow.
- **Evidências**, registradas num comentário na #275 sem caminhos locais: os números e URLs da issue e do PR de teste; `gh pr view <pr> --json state,mergedAt` com `CLOSED` e `mergedAt` nulo; o commit da `fabrica` usado como plugin; antes e depois, a saída de `issue-worktree.sh list`, `git rev-parse refs/heads/<branch>` e a quantidade de entradas de `git reflog show <branch>` no clone temporário; a linha `mantida <nº> <branch> pr-fechado` do relatório; e a contagem de eventos da timeline da issue e do PR de teste antes e depois, sem evento novo causado pela execução.
- **Encerramento:** a issue e o PR de teste recebem um comentário dizendo que eram teste do CA15, com o link da #275. O PR continua fechado, e a issue é fechada como não planejada. A issue, o PR e a branch remota de teste ficam para consulta, e apagá-los é outra decisão do usuário. Antes de apagar os clones temporários, confira que a ponta da branch de teste está na branch remota (`git branch -r --contains <ponta>`).

## Rastreabilidade dos critérios originais da #275
| CA original | Nesta spec | Outra parte |
|---|---|---|
| CA1 — Preservação de PR `CLOSED` | integral: CA1, CA3, CA4 (limpa e `HEAD` igual, publicada, sem outra ref, cherry-pick), CA2 e CA5 (commits locais e suja) e CA15 (fluxo real) | — |
| CA2 — Caminhos seguros | integral: CA6 (`OPEN` e sem PR), CA7 e CA8 (identidade ambígua ou desconhecida), CA8 e CA9 (trabalho local, suja e `git status` ou `merge-base` falhando), CA10, CA11 e CA17 (falha, resposta inválida e resposta não comprovadamente completa abortam ou preservam) | identidade completa do PR (repositório, origem, destino): #277 |
| CA3 — Limpeza automática após merge | não | #277 |
| CA4 — Descarte explícito | não | #278 |
| CA5 — Referência de recuperação | não | #277 |
| CA6 — Revalidação | não | #277 |
| CA7 — Concorrência | não | #277 |
| CA8 — Limite de worktrees | contagem da preservada, das registradas não numéricas e das pastas não registradas, quarta com saída `5`, caminho pedido ocupado por pasta não registrada e reuso: CA12. Diagnóstico: CA13 (a alternativa é o arquivamento manual documentado) | a liberação da vaga por remoção autorizada fica na #278 |
| CA9 — Regressões | linha `CLOSED` limpo e publicado: CA1 · commits locais: CA2 · sem outra ref, só preservação: CA3 · cherry-pick: CA4 · `OPEN`: CA6 · falha na segunda consulta: CA10 · fixtures de resposta inválida: CA11 e CA17 · identidade desconhecida: CA7 e CA8 · limite de três: CA12 | `MERGED` tradicional, squash, destino arbitrário, mudança entre verificações e colisão ou falha da ref ficam na #277. Descarte explícito recuperado pela ref e autorizações inválidas ficam na #278 |

O comportamento atual de um único PR `MERGED` (CA8 desta spec) é **regressão preservada**, e não o CA3 original. Ele não confere destino, repositório nem ref de recuperação, e a elegibilidade observada não garante a remoção futura.

## Fora de escopo
- Ref local de recuperação, identidade ampliada do PR (`headRefName`, `baseRefName`, `isCrossRepository`, `mergedAt`), destino autorizado, revalidação e exclusão condicional da branch: #277.
- Novo protocolo de concorrência, `flock` ou posse. A posse cooperativa por issue da SPEC-273 está integrada desde a `0.73.0` (ADR 0028) como prova offline em fixtures, sem uso operacional em worktrees reais, sem integração com skills ou dispatcher e sem integração com a limpeza; esta parte não a usa nem a altera.
- O comando `discard` e a liberação da vaga por remoção autorizada: #278.
- Comando ou arquivamento automático de worktrees. Nenhuma etapa executa a orientação manual do manual.
- Migrar as worktrees existentes, fazer limpeza distribuída, mudar o limite de 3 worktrees ou de 3 issues com `spec-aprovada`, alterar a #262 (incluindo o restante não integrado) ou reabrir a SPEC-182.
- Repetir o EXP-03A. Os testes desta spec são fixtures novas e não reproduzem o experimento sobre o clone oficial.

## Desenho técnico
**Arquivos e módulos:**
- `scripts/issue-worktree.sh` (alterado):
  - `cmd_clean` ganha a consulta com `--limit 30`, a validação em duas categorias e a tabela de decisão do passo 5. A expressão `jq` de hoje, `max_by(.number)`, sai. No lugar dela, uma função de classificação lê a lista inteira e devolve `classe` e dados, por exemplo `em-andamento`, `pr-ambiguo <números>`, `pr-fechado <n>`, `merged <n> <oid>`, `parse` ou `invalida <regra>`. O limite fica numa constante ao lado de `max_worktrees`.
  - O teste do `git status` passa a olhar o código de saída, além do stdout. Hoje, `git status --porcelain 2>/dev/null` com falha devolve stdout vazio, que é lido como "limpa".
  - A mesma função serve ao diagnóstico da saída `5` do `ensure`, sem remover nada.
  - A contagem, a ordem do `ensure` e as mensagens das saídas `3`, `4` e `5` (primeira linha) ficam como estão.
  - Os comentários do topo trocam "remove as worktrees de PR fechado e limpas" por "remove as de um único PR mergeado, limpas e contidas no PR", citando o ADR 0029, e descrevem a saída `1` do `clean` como "o gh falhou ou respondeu fora do contrato, e nada foi removido".
- `scripts/test-issue-worktree.sh` (alterado): CA1 a CA14 e CA17, com os ajustes de fixture da tabela "Consumidores". O `gh` falso ganha um modo que falha a partir da N-ésima chamada (CA10), um modo que sai com `1` e imprime JSON (CA10), um modo que registra os argumentos (CA13 e CA17) e respostas lidas de arquivo por branch (CA11 e CA17).
- `skills/avancar/SKILL.md`, passo 1 e modelo do relatório; `skills/status/SKILL.md`, alerta de worktree; `skills/spec/SKILL.md` e `skills/implementar/SKILL.md`, passo 2; `skills/status/estados.md`, linha 40: o texto da tabela "Consumidores".
- Manual:
  - `docs/fluxo.md`, seção "Uma worktree por issue", item "Quem remove", com as limitações temporárias. Ele não promete segurança integral da limpeza após o merge.
  - `docs/solucao-de-problemas.md`, item "Limite de worktrees (saída 5)" e item "Uma worktree de PR fechado não some": `pr-fechado`, `pr-ambiguo`, o que conta no limite, o arquivamento manual com as pré-condições da seção "Arquivamento manual" e o que a branch não preserva, e a ausência temporária do descarte explícito.
  - `docs/glossario.md`, verbete "Worktree da issue": "sai depois do merge do PR, se continuar elegível".
- `docs/adr/0029-fechamento-de-pr-nao-autoriza-descarte.md` (novo, nesta spec; ajustado nesta rodada com a completude, a validação, o arquivamento manual e a elegibilidade).
- `docs/adr/0014-uma-worktree-por-issue.md`: só a linha de remissão ao ADR 0029 no cabeçalho, nesta spec (confirmada pelo usuário). O texto da decisão não muda.
- `.claude-plugin/plugin.json` e `codex/plugin.json`: a implementação sobe a `version` (minor), em paridade entre os dois manifestos, conforme o `AGENTS.md` e a [SPEC-270](SPEC-270.md). A previsão é `0.74.0`, sujeita à baseline efetiva no portão de publicação. O bump fica num commit único de publicação, filho direto do candidato, que só altera os campos `version`; ele não faz parte da implementação funcional. Nesta etapa, nada muda.
- `codex/resources.json`: sem mudança. O ADR 0029 segue o mesmo tratamento dos ADRs 0022 a 0028, que não entram no inventário `files` do plugin Codex, e nenhum script novo é distribuído.
- `AGENTS.md`: sem mudança. A descrição do `issue-worktree.sh` ("cria, reusa e limpa") continua correta.

**Dados:** nenhum. O estado continua local, nas pastas de `.worktrees/` e nas branches.

**Interfaces:**
- `issue-worktree.sh clean`: linhas `removida <nº> <branch>` e `mantida <nome> <branch|-> <motivo>`, com os motivos `em-andamento`, `pr-ambiguo`, `pr-fechado`, `trabalho-local`, `desconhecida` e `erro`. Saídas `0` e `1`. Na `1`, o stderr distingue a falha do `gh` (mensagem atual), o erro de parsing (`JSON inválido`) e a resposta fora do contrato.
- `issue-worktree.sh ensure <nº> <branch>`: saídas `0`, `1`, `2`, `3`, `4` e `5`, sem mudança. Na `5`, a primeira linha do stderr fica igual e as linhas de diagnóstico vêm depois.
- `issue-worktree.sh list`: sem mudança e sem `gh` (CA13 da SPEC-182).

**Decisões:**
- **Motivo próprio `pr-fechado` para todo PR único `CLOSED`, mesmo com trabalho local** (recomendação da triagem; confirmada pelo usuário) — o fechamento é por si só o motivo da preservação, e uma regra só é mais fácil de ler e testar. Alternativa descartada: manter `trabalho-local`, que esconde a diferença entre trabalho não enviado e PR fechado. Também foi descartado dar prioridade a `trabalho-local` quando os dois valem.
- **Ambiguidade: 2 ou mais PRs sem nenhum aberto dão `pr-ambiguo`, e a remoção só segue com um único PR `MERGED`** (recomendação da triagem; confirmada pelo usuário) — é a política conservadora mínima para não descartar trabalho de um PR `CLOSED` escondido atrás de um mais recente, e o reflog da branch apagada pode ser a única ref dos commits do PR fechado. Isso muda o caso `{CLOSED, MERGED}` da suíte atual. Alternativa descartada: o "mais recente" da SPEC-182. Também foi descartado conferir se o `headRefOid` do PR fechado é ancestral do `HEAD`, que antecipa a verificação de identidade da #277.
- **Completude: `--limit 30` explícito, e 30 itens nunca autorizam remoção** — o 30 é o padrão documentado do `gh` 2.106.0, então a consulta devolve o mesmo que hoje, e fixá-lo no script tira a regra da dependência de um padrão que pode mudar. Como só `<k>` = 1 remove, um limite maior que 1 basta para afirmar "exatamente um", e uma lista cheia cai em `em-andamento` ou `pr-ambiguo`. Alternativas descartadas: abortar o lote quando `<k>` = 30, que bloqueia a limpeza das outras worktrees sem ganho de segurança; e paginar até o fim, que depende de comportamento que a ajuda do `gh` não documenta.
- **Número repetido aborta o lote** — a repetição é resposta fora do contrato, e deduplicar seria o script adivinhar o que o `gh` quis dizer. Alternativa descartada: deduplicar itens idênticos.
- **Validação mínima do JSON, em duas categorias** (recomendação da triagem, detalhada nesta rodada) — lista com até 30 objetos, `number` inteiro ≥ 1 e distinto, `state` conhecido e `headRefOid` com 40 hex bastam para o CA2 sem pedir campo novo ao `gh`. Parsing e semântica têm mensagens próprias, que mantêm o começo e o fim da mensagem atual. Alternativa descartada: ampliar agora para `headRefName,baseRefName,isCrossRepository,mergedAt`, que é a identidade da #277.
- **Diagnóstico só na saída `5`, por melhor esforço, pela mesma classificação do `clean`, sem prometer remoção** (recomendação da triagem) — o `list` e o caminho de sucesso do `ensure` continuam sem `gh`, e a regra fica num lugar só. A worktree removível aparece como "elegível pela regra atual", com a reavaliação e a limitação até a #277. Alternativa descartada: o `clean` gravar uma nota local por worktree, que é mais um estado para manter coerente.
- **O `status` mantém a leitura própria (`list` + `gh pr list`) e só troca os textos** — o `status` só lê, e chamar o `clean` nele removeria worktrees. Alternativa descartada: um subcomando novo de classificação só leitura, que é mudança de interface fora do recorte.
- **O arquivamento temporário é manual, com `git worktree remove` sem `--force`, mantendo a branch e com pré-condições explícitas** — ele libera a vaga sem perder a ref da branch, como no arquivamento da #245, e as pré-condições cobrem o que o `remove` não protege (arquivos ignorados e metadados da worktree). Alternativa descartada: recomendar `--force` e `git branch -D`, que repete o caminho do EXP-03A.
- **CA15 num repositório de teste, com o `avancar` sempre com número** — o clone temporário não isola o GitHub, e uma issue e um PR exclusivos num repositório sem dispatcher deixam a seleção restrita ao cenário. Alternativa descartada: usar o repositório oficial sem autorização específica, onde o `avancar` sem número alcançaria a #262 e outras issues abertas.
- **CA9 por índice com conteúdo inválido e pré-condição conferida** — `chmod 000` não falha para root e deixaria o caso passar sem exercitar a falha. Alternativa descartada: pular o caso quando a falha não ocorre, que esconderia a lacuna.
- **Remissão no ADR 0014** (confirmada pelo usuário) — só uma linha no cabeçalho, sem tocar no texto da decisão, para quem chega pelo ADR antigo achar o novo.

**Fontes da documentação:**
- gh 2.106.0 — `gh pr list --help`: `--head` ("Filter by head branch ("<owner>:<branch>" syntax not supported)"), `--state` (`all`), `--limit` ("Maximum number of items to fetch (default 30)") e os campos `number`, `state` e `headRefOid` do `--json`. A ajuda não documenta total de itens, paginação nem resposta parcial.
- git 2.53.0 — `git help worktree`: `remove` ("Only clean worktrees (no untracked files and no modification in tracked files) can be removed"; `--force` duas vezes para worktree travada), refs por worktree (`refs/bisect`, `refs/worktree`, `refs/rewritten`) e `config.worktree`. `git help status` (`--ignored`) e `git help bundle` (`verify`). Conferido localmente, sem worktree: `git status --porcelain` sai com `128` com o índice ilegível por `chmod 000` (usuário comum) e com o índice de conteúdo inválido ("index file smaller than expected"). `git merge-base --is-ancestor` e `git for-each-ref --contains`: os mesmos já usados pelo script, não verificados além da versão.
- jq 1.8.1 — conferido localmente: `jq -s` devolve `0` valores para stdout vazio e `2` para `[] []`, sai com `5` para texto que não é JSON, e `type`, `floor` e `unique` distinguem `1.5`, `"12"` e números repetidos.

**ADR:** [docs/adr/0029-fechamento-de-pr-nao-autoriza-descarte.md](../docs/adr/0029-fechamento-de-pr-nao-autoriza-descarte.md) (proposto). Ele substitui parcialmente o ADR 0014 na regra de remoção, e o ADR 0014 ganha a remissão no cabeçalho.

## Testes
- `bash scripts/test-issue-worktree.sh`: CA1 a CA14 e CA17. Cada fixture cria o próprio repositório temporário em `mktemp -d`, com remote `--bare` local e o `gh` falso em `FABRICA_GH_BIN`. Nenhum teste toca o clone oficial nem o GitHub.
  - CA1 a CA5: monte a branch, o PR falso e o estado local, rode o `clean` e confira a linha, a pasta, `git rev-parse refs/heads/<branch>` antes e depois, `git reflog show <branch>` não vazio e, no CA3, `git for-each-ref --contains`.
  - CA4: faça o cherry-pick dos commits na `main` do remote antes do `clean`.
  - CA7: dois objetos no JSON falso.
  - CA9: grave bytes inválidos no índice da worktree, confira que `git status` falha antes do `clean` e falhe o caso se não falhar. No caso do `merge-base`, use um `headRefOid` de 40 hex que não existe no repositório e confira com `git cat-file -e`.
  - CA10: contador de chamadas no `gh` falso, e o modo que sai com `1` imprimindo JSON.
  - CA11: um caso por fixture da lista, conferindo a categoria no stderr.
  - CA12 e CA13: 3 worktrees numéricas registradas, a `7-x` registrada e as pastas `8` e `notas` não registradas, com o `gh` falso respondendo, falhando e registrando chamadas.
  - CA14: `grep` nos `SKILL.md` e no `estados.md`.
  - CA17: argumentos registrados pelo `gh` falso e respostas com 1, 30 e 31 itens.
- As suítes que já existem continuam verdes, em especial `bash scripts/test-protect-main.sh` (CA14 da SPEC-182).
- CA15 e CA16: verificação manual, descrita na tabela e na seção "Aceite operacional (CA15)".

## Passos de produção
nenhum

## Riscos e dúvidas
- **Vagas presas:** até a #278, cada PR fechado sem merge prende uma das 3 vagas até você decidir. O diagnóstico e o manual dizem isso, mas o fluxo fica mais lento enquanto houver worktrees assim.
- **Squash segue arriscado até a #277:** a remoção após `MERGED` continua deixando os originais inalcançáveis no squash, que é o merge padrão. A Parte 1 não muda isso, e o ADR 0029, o diagnóstico e o `status` registram a limitação.
- **Identidade do PR até a #277:** o `--head` não distingue o dono da branch, e um PR de fork com o mesmo nome pode entrar na contagem. Na maioria dos casos isso leva a `pr-ambiguo` (preservação). O caso em que o único PR devolvido é `MERGED` mas de outra origem continua sem conferência até a #277.
- **Mudança na suíte da SPEC-182:** o caso `{CLOSED, MERGED}` da suíte atual deixa de remover. Quem usava uma branch reaproveitada depois de um PR fechado verá `pr-ambiguo` até decidir à mão.
- **Sobreposição com a #262, já resolvida:** a SPEC-262 foi integrada na `main` pela `0.72.0` (PR #274) e alterou `skills/spec/SKILL.md` (a identidade do `fabrica:spec`, D37) e `skills/status/estados.md` (as linhas do núcleo de revisão). O passo 2 das skills e a linha 40 do `estados.md` continuam como esta spec prevê, e a baseline `0.73.0` entra por merge nesta branch, sem rebase. A parte da #262 ainda não integrada segue em aberto e fora desta spec.
- **CA15 usa o GitHub:** mesmo no repositório de teste, o operador cria uma issue, uma branch e um PR. Se ele não existir ou não servir, o CA15 espera a autorização específica para o repositório oficial.

## Histórico
- 2026-12-01: criação (Parte 1 da divisão aprovada; Partes 2 e 3 em #277 e #278).
- 2026-12-01: ajuste (revisão pontual pedida pelo usuário antes da aprovação). Completude da consulta com `--limit 30` explícito, regra de "exatamente um PR" e número repetido inválido (A1); validação em duas categorias e fixtures completas no CA11 (A2); contagem descrita como worktrees registradas de nome numérico, com os casos de pasta não registrada e reuso no CA12 (A3); pré-condições do arquivamento manual e o que a branch não preserva (A4); aceite operacional do CA15 delimitado a um repositório de teste (A5); diagnóstico de elegibilidade sem promessa de remoção (A6); CA9 por índice inválido com pré-condição conferida; remissão no ADR 0014. CAs: incluído CA17; alterados CA8, CA9, CA10, CA11, CA12, CA13, CA14, CA15 e CA16. Decisões de política (`pr-ambiguo`, todo `CLOSED` único preservado, teto de 3, remissão no ADR 0014) confirmadas pelo usuário.
- 2026-12-02: atualização contextual antes da aprovação, depois das SPECs 262 (`0.72.0`) e 273 (`0.73.0`), com a baseline `9aef6d8` integrada por merge e sem rebase. O baseline histórico do EXP-03A (`09ad465`, `0.71.0`) fica preservado e separado do baseline de implementação; a referência ao rebase da #262 sai, porque ela já está integrada; a posse da SPEC-273 passa a constar como integrada e fora desta parte; versionamento e distribuição são alinhados à SPEC-270 (`0.74.0` previsto, bump em commit único de publicação, paridade Claude/Codex); a compatibilidade dos consumidores com `0.72.0` e `0.73.0` é registrada. Nenhum critério de aceite muda.
