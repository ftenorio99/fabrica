---
name: revisar
description: Faz a revisão automática da branch de uma issue contra a spec com o subagente revisor, corrige os achados bloqueantes e importantes, abre o PR com a evidência de cada critério de aceite, espera o CI, atualiza a branch se a main avançou em arquivos do PR ou há conflito, e aplica pronto-revisao. Também trata os comentários do usuário no PR: corrige o que cabe na spec, escala o que muda a spec e responde no PR. Use depois de /fabrica:implementar, ou depois de comentar pedidos no PR.
argument-hint: "<número da issue>"
---

# Revisão automática e PR

Issue: #$ARGUMENTS

A revisão automática é a primeira passada antes da revisão humana. Ela confere a mudança contra a spec, não contra o gosto de quem revisa. Esta skill **nunca faz merge**.

**Regras comuns:** antes de seguir, leia [../etapas/regras.md](../etapas/regras.md) e aplique as regras dele com `<etapa>` = `revisar`: corpo por arquivo; plano B; label inexistente; marcador; linha de custo.

Confira a [autorização de operações](../etapas/regras.md#autorização-de-operações) antes de escrever no GitHub.


## 1. Pré-requisitos
- **`gh`:** rode `bash <diretório base desta skill>/../../scripts/check-gh.sh`. Se a linha não for `ok`, pare antes de ler ou escrever no GitHub, como diz [../setup/gh.md](../setup/gh.md). Seguida a partir do `/fabrica:implementar`, que já fez a checagem, não a repita.
- **Worktree da issue** ([ADR 0014](../../docs/adr/0014-uma-worktree-por-issue.md)): seguida a partir do `/fabrica:implementar`, use o `<wt>` dele. Rodada sozinha, pegue a branch pela regra da spec da issue de [estados.md](../status/estados.md) (o comentário `<!-- fabrica:spec -->` ou, no atalho, a spec curta da triagem) e rode `bash <diretório base desta skill>/../../scripts/issue-worktree.sh ensure <nº> <branch>`, que reusa a worktree criada pelo `implementar`; guarde a última linha impressa como `<wt>`. Se o `ensure` falhar, pare sem commit e repita no chat a mensagem do script. Aplique [Vínculo com a worktree](../etapas/regras.md#vínculo-com-a-worktree) para confirmar issue, branch, `<wt>`, raiz efetiva e proteções de somente leitura aplicáveis. Daqui em diante, rode todo comando `git`, `make` e `gh pr` como `cd <wt> && …`, no mesmo comando, e leia e escreva os arquivos pelo caminho absoluto dentro de `<wt>`. Não troque a branch do clone principal.
- Confira a [aprovação da SPEC](../etapas/aprovacao.md) em `<wt>`. A branch deve ter commits além da base. Confira `git status` e preserve alterações locais. Com a árvore limpa, commits só locais podem ser revisados. Envie-os pela branch da issue quando o passo pedir PR (inclusive rascunho), depois de verificar o candidato e com autorização de publicação.
- **Modo de isolamento:** seguida a partir do `/fabrica:implementar`, use o modo que ele já leu. Rodada sozinha, leia-o com `bash <diretório base desta skill>/../../scripts/setup-isolation.sh --check` e siga a tabela "Modo de isolamento" do passo "Verificar" do [`/fabrica:implementar`](../implementar/SKILL.md#4-verificar): o modo não muda o caminho, só a anotação e a orientação, e a saída `ausente` ou `inválido` não para a etapa.
- **Ação externa:** se a issue tiver `acao-externa`, é uma retomada depois de uma ação externa: siga a seção "Retomar" de [../status/acao-externa.md](../status/acao-externa.md). Só continue nesta etapa se ela mandar seguir.
- `make lint` e `make test` passam, ou falham só com as assinaturas de ambiente do [`/fabrica:implementar`](../implementar/SKILL.md#4-verificar), com a verificação pendente para o CI anotada. Se falharem por outro motivo, volte para a etapa de implementação em vez de revisar.

## 2. Pedidos no PR
Antes de qualquer consulta ao PR, guarde o **instante da coleta** em UTC: `date -u +%Y-%m-%dT%H:%M:%SZ`. Use esse instante na resposta do passo 6.

Confirme `<repo>` pela origem e `<branch>` pela SPEC aprovada. Consulte no GitHub todos os estados do PR da branch e guarde a lista em um arquivo temporário.

```
gh pr list -R <repo> --head <branch> --state all --limit 100 --json number,state,isCrossRepository > <lista-pr.json>
python3 <diretório base desta skill>/../../scripts/issue-state.py pr <lista-pr.json>
```

Só rode o leitor se o `gh` tiver saído com 0. Se a coleta falhar ou o leitor indicar `pr-consulta-inconclusiva` ou `pr-associacao-ambigua`, pare antes de alterar código, PR, labels ou evidências. Informe a inconsistência e os PRs encontrados ao mantenedor para que ele resolva a associação. A saída vazia com código 0 confirma a ausência. Com número, use-o explicitamente em todas as operações de PR e confira o estado aberto com `gh pr view <nº do PR> -R <repo> --json state`. Se a consulta falhar ou o PR estiver encerrado, pare para decisão humana.

Trate os pedidos do PR confirmado antes da revisão. Sem PR, ou sem pedido novo, siga para o passo 3, salvo no caso abaixo.

Repita a consulta da associação antes de abrir ou converter um rascunho, publicar o candidato ou suas evidências e aplicar `pronto-revisao`. Para um PR existente, reconfirme pelo número que o estado ainda é `OPEN`; um fechamento durante a execução também interrompe a etapa. Se a associação ou o estado mudar, pare para reconciliar. Quando esta rodada criar o PR, confirme o número criado e passe a usá-lo nas consultas seguintes.

**Execução só para conferir a base:** com `pronto-revisao`, PR aberto e sem pedidos novos, reutilize a revisão anterior somente quando o último comentário `fabrica:revisar` com `**Head revisado:**` identifica o mesmo SHA de `git rev-parse HEAD` e do `headRefOid` do PR. Pule para o passo 6, que relê o CI e a base. Se faltar essa prova ou o head mudou, remova `pronto-revisao` e rode a revisão completa.

**Termos:**
- **Comentário do usuário no PR:** comentário da conversa, review submetida ou comentário em linha que não começa com um marcador `<!-- fabrica:<etapa> -->` nem com `<!-- fabrica:licao`. Ignore revisão pendente e `APPROVED` sem corpo. Uma revisão submetida sem corpo pode carregar pedidos em linha.
- **Âncora:** o último comentário com `<!-- fabrica:revisar -->` na conversa do PR.
- **Referência:** o instante da linha `**Pedidos lidos até:**` da âncora. Numa âncora antiga, sem essa linha, a referência é a data de criação da própria âncora.
- **Pedido novo:** comentário do usuário no PR posterior à referência, pela data de criação do comentário ou de envio da review (`submittedAt`). Sem âncora, todo comentário do usuário no PR conta.

**Coletar:**
- `gh pr view <nº do PR> --json comments,reviews,headRefOid,reviewDecision`: conversa e reviews;
- `gh api repos/<dono>/<repo>/pulls/<nº do PR>/comments`: comentários em linha, com arquivo e linha.

**Classificar** cada pedido novo:
- **Ajuste:** resolve-se sem incluir, remover ou alterar um CA nem um item de "Fora de escopo" da spec (bug, caso-limite que um CA já cobre, nome, mensagem, teste faltando, documentação, estilo).
- **Mudança de escopo:** exige incluir, remover ou alterar um CA, ou fazer algo de "Fora de escopo". Na dúvida, é mudança de escopo. No atalho, o "Fora de escopo" é a linha `**Fora do escopo:**` da spec curta.

**Tratar:**
- **Ajuste:** corrija na branch, rode `make lint` e `make test`, faça commit (`fix: ...` ou o tipo adequado) e push. Essas correções não contam como rodada de revisão.
- **Mudança de escopo:** não altere o código para ela nem edite a spec. Aplique `escalonado` na issue (`gh issue edit <nº> --add-label escalonado`). Na resposta, indique o caminho: o usuário remove `spec-aprovada`, roda `/fabrica:spec <nº> <ajuste>`, aprova de novo e retoma com `/fabrica:implementar <nº>`. Os ajustes do mesmo lote continuam sendo corrigidos.
- **Não procede:** se discordar de um pedido, não o aplique e registre o motivo na resposta.

Guarde, para cada pedido, um trecho dele e o que foi feito: o commit da correção, "mudança de escopo, escalado" ou "não procede", com o motivo. Isso vai para a resposta do passo 6.

## 3. Rodada de revisão
Use [Pesquisar](../pesquisar/SKILL.md) quando um achado depender de verificar uma restrição técnica ou uma fonte original. Compare a evidência com a SPEC aprovada.

**Verificação pedida ao usuário:** peça ao usuário a verificação de integração quando tiver confirmado a ausência de CI aplicável (item 1 abaixo), ou a verificação de um CA manual fora do alcance do agente (passo 4).
- **Pedido:** comente na issue, com o marcador `<!-- fabrica:revisar -->`, cada CA envolvido, o comando exato a rodar com `!` (ex.: `! make test && make e2e`) e o que conferir na saída. Peça ao usuário que responda **na issue** com o comando e a saída e depois rode `/fabrica:revisar <nº>`, sem tirar o `escalonado`: a retomada tira a label. Aplique `escalonado` e pare.
- **Retomada:** se, depois do último comentário `<!-- fabrica:revisar -->` da issue com esse pedido, há uma resposta do usuário na issue com o resultado, remova `escalonado` e use a resposta como verificação manual de cada CA do pedido: passe ao revisor o comando e a saída que o usuário mostrou, e cite-os em "Verificações manuais" no PR. Se a resposta mostra falha, volte ao `/fabrica:implementar`. Sem resposta nova, a issue continua esperando o usuário: diga isso no chat e pare.

**Verificação pendente para o CI** ([ADR 0011](../../docs/adr/0011-verificacao-de-integracao-na-etapa.md)): a verificação de integração roda na etapa. O CI é a reserva para quando o ambiente não a roda: se o `implementar` anotou comandos que o ambiente não roda, ou se o `make test` que você rodou falhou só com as assinaturas de ambiente, o CI do PR faz essa verificação antes do revisor:
1. **Ausência comprovada de CI aplicável:** siga "Determinar o CI aplicável" do passo 6 antes de usar este caminho.
   - **Primeira vez:** faça o "Pedido" da verificação pedida ao usuário, com os comandos que o ambiente não roda e a orientação do modo.
   - **Retomada:** siga a "Retomada" da verificação pedida ao usuário. Sem PR em rascunho e sem esperar CI, siga a partir do revisor.
2. **PR em rascunho:** sem PR, abra-o já como rascunho (`gh pr create --draft --body-file <arquivo>`), com o corpo do passo 5 e os CAs que dependem da verificação que o ambiente não roda com ⏳ "aguardando o CI". Em "Para a sua revisão", liste a anotação de cada comando e a orientação do modo. Com PR, use-o e, se ele não estiver em rascunho, converta com `gh pr ready <nº do PR> --undo`.
3. **CI:** espere o CI do head com o `ci-wait.sh`, como no passo 6 ("Ler o CI"), e aja pela tabela de códigos de lá.
4. **Revisor:** passe a ele, além do que vem abaixo, os comandos que o ambiente não roda e o resultado do CI: nome, `conclusion` e link de cada run.

Sem verificação pendente, o PR só é aberto no passo 5 e não nasce em rascunho por causa da verificação de integração: o revisor roda a verificação, e a evidência dos CAs de integração é a dele. O CI do passo 6 continua sendo esperado, como em todo PR.

**Telas** ([ADR 0020](../../docs/adr/0020-screenshots-das-telas-numa-branch-orfa.md)): a spec "tem telas" quando a seção `## Telas` dela traz ao menos uma subseção `### <id>`; com `nenhuma (Interface: não)`, sem a seção ou no atalho, nada deste item nem da seção `## Telas` do passo 5 se aplica. Numa spec com telas e o `make screenshots` na verificação pendente para o CI, depois de esperar o CI do head, procure o artefato `telas` dele:
```
gh api "repos/<dono>/<repo>/actions/artifacts?name=telas" -q '.artifacts[] | select(.workflow_run.head_sha == "<sha do head>") | .workflow_run.id'
```
Com um `<run-id>`, baixe-o com `gh run download <run-id> -n telas -D <pasta temporária>` e passe a pasta ao revisor; o link do run é `https://github.com/<dono>/<repo>/actions/runs/<run-id>`. Sem nenhum, as telas ficam pendentes (passo 5).

Registre o SHA de `git rev-parse HEAD` e chame um revisor independente pelo recurso nativo da sessão. Use o agente publicado por este plugin quando disponível (por exemplo, `fabrica:revisor` no Claude Code). Para outro revisor nativo, passe os critérios de [../../agents/revisor.md](../../agents/revisor.md) e restrinja sua atuação a leitura e verificações em ambiente isolado. Use modelo e esforço nativos. Se estiver sem revisor ou sem parecer completo, registre a pendência e mantenha o PR em rascunho.

Passe ao revisor:
- o número da issue e o caminho da spec ou, no atalho, o link do comentário de triagem com a spec curta;
- a branch, a base (`origin/main`) e o caminho `<wt>` da worktree da issue, onde ele lê o código e roda as verificações;
- as anotações da implementação (verificações manuais feitas, desvios da spec e, numa issue de `fix`, a prova do bug: a reprodução antes e depois ou o motivo de não haver reprodução), rotuladas como "afirmações do `implementar`, a conferir": o revisor só aceita como evidência o que ele mesmo encontra ou roda, com a exceção da prova do bug prevista nas instruções dele. Rodada sozinha, com PR, a prova do bug é a que o corpo do PR cita;
- na retomada de uma verificação pedida ao usuário, o comando e a saída da resposta dele, com os CAs a que ela se refere;
- a saída do `setup-isolation.sh --check`;
- com verificação pendente para o CI, os comandos que o ambiente não roda e o resultado do CI do head;
- numa spec com telas e o `make screenshots` pendente para o CI, a pasta com o artefato `telas` baixado, ou "o CI do head não tem o artefato `telas`";
- o SHA a revisar. Confira após a rodada que a árvore rastreada continua limpa e o SHA do parecer é o HEAD atual. Rode outra revisão se o head mudar.

O revisor devolve, para cada critério de aceite, se está atendido e com qual evidência, e uma lista de achados com severidade `bloqueante`, `importante` ou `sugestão`.

**Revisão parcial:** o revisor tem um teto de turnos (`maxTurns` em [../../agents/revisor.md](../../agents/revisor.md)). Trate resultado interrompido ou que não cobre os critérios como parcial.

| Resultado do revisor | O que fazer |
|---|---|
| Completo | Siga para o passo 4. |
| Marcado como parcial (atingiu o teto), 1ª vez nesta rodada | Não é aprovação nem lista de achados. Chame o revisor de novo, uma vez, numa chamada nova (não retome o mesmo subagente), com as mesmas entradas e a lista dos CAs que a saída parcial já cobriu com evidência. Essa chamada não conta como rodada de correção. |
| Parcial de novo | Abra ou atualize o PR como rascunho (`gh pr create --draft --body-file <arquivo>` ou, com PR, `gh pr ready <nº do PR> --undo`), com o corpo do passo 5 e "revisão incompleta: o revisor atingiu o teto de turnos" nos achados pendentes, sem `pronto-revisao`. Aplique `escalonado` e pare. |

Um CA atendido na saída parcial só vale como evidência se aparecer de novo na saída completa: não junte as duas saídas.

## 4. Corrigir
- **Assinatura de ambiente só no revisor:** se o revisor anotou "o ambiente não roda a verificação (<assinatura>)" num comando que não estava na verificação pendente para o CI (por exemplo, o `make e2e` passou no `implementar` e falhou com assinatura no revisor), isso não é achado a corrigir nem conta como rodada. Acrescente o comando à verificação pendente e siga os itens da "Verificação pendente para o CI" do passo 3: sem CI, o "Pedido" ao usuário; com CI, o PR em rascunho, a espera do CI do head e uma nova chamada ao revisor com o resultado. Os demais achados seguem as regras abaixo antes disso.
- Um CA que o revisor devolve como `depois do merge` não é achado nem pendência: ele vai para o PR com ⏳ (passo 5).
- **CA manual fora do alcance:** um CA de verificação manual que o revisor devolve como não feito por um destes motivos, sem retomada com a resposta do usuário, não é achado a corrigir nem conta como rodada: a verificação depende do usuário (outra sessão, conta externa, passo interativo), ou a tentativa de rodá-la falhou com assinatura de ambiente. Um CA que precisa do app rodando com banco não entra aqui só por isso: o revisor tenta rodá-lo antes. Abra ou atualize o PR como rascunho (`gh pr create --draft --body-file <arquivo>` ou, com PR, `gh pr ready <nº do PR> --undo`), com o corpo do passo 5 e esse CA com ⏳ "aguardando a sua verificação", e faça o "Pedido" da verificação pedida ao usuário do passo 3. Os demais achados seguem as regras abaixo antes do pedido.
- **Ação externa:** se a revisão, a correção ou o CI só podem seguir depois de uma ação do usuário fora do GitHub (por exemplo, um secret que o CI do PR precisa), pare como diz a seção "Parar" de [../status/acao-externa.md](../status/acao-externa.md), com `etapa=revisar` no marcador. Ela não gera lição nem conta como rodada de correção. Um CI vermelho só por falta do secret também não conta como rodada.
- Corrija todos os achados `bloqueante` e `importante` que procedem. Antes de corrigir ou publicar um head novo, retire `pronto-revisao` se estiver aplicada. Se discordar de um achado, registre o motivo; ele vai para o PR.
- Depois de corrigir, rode `make lint` e `make test`, faça commit (`fix: ...` ou o tipo adequado) e push, e faça uma nova rodada de revisão. Com verificação pendente para o CI, espere antes o CI do head novo e passe o resultado ao revisor. Um CI vermelho por causa da mudança é achado `bloqueante` e conta como rodada.
- No máximo **duas rodadas de correção**. Se ainda restarem achados bloqueantes, abra o PR mesmo assim como rascunho (`--draft`), liste os achados pendentes, aplique `escalonado` na issue e não aplique `pronto-revisao`.
- Registre no PR, com motivo e evidência, cada achado bloqueante ou importante que ficou pendente.
- Sugestões não são aplicadas nem geram lição: elas vão listadas no PR para o usuário decidir.

## 5. Abrir o PR

Siga [Abrir o PR](publicar.md#5-abrir-o-pr) para publicar a revisão e as telas aplicáveis.

## 6. CI, labels e resposta no PR

Siga [CI, labels e resposta no PR](publicar.md#6-ci-labels-e-resposta-no-pr), incluindo [Conferir a base](publicar.md#conferir-a-base).

## Regras
- Nunca faça merge, nem aprove o próprio PR.
- Não mude a spec para fazer a implementação passar, nem por um pedido feito no PR. Se a spec estiver errada, comente na issue.
- Exceções ao marcador: o comentário de lição, que segue [../licao/formato.md](../licao/formato.md), e o comentário de ação, que segue [../status/acao-externa.md](../status/acao-externa.md).
- O status de cada CA no PR precisa ter evidência; "implementado" sem evidência não conta. A exceção é o CA marcado `depois do merge — <motivo>` na spec, que vai com ⏳ e "confere depois do merge: <o quê>".
- A exceção à regra da label inexistente é a `licao`: sem ela, a etapa avisa e segue, como diz [../licao/formato.md](../licao/formato.md).
