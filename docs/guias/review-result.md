# Review Result e o gate da revisão

Para leitura histórica e reversão, siga a [decisão de transição](transicao-next.md). O núcleo e esta documentação histórica ficam disponíveis no repositório.

Registro do fluxo formal da SPEC-262. A revisão da Fábrica Next usa o parecer nativo no PR. Para reproduzir este fluxo legado, carregue uma revisão do plugin que ainda o executava.

O `/fabrica:revisar` passou a ter um núcleo determinístico ao lado da revisão de sempre (SPEC-262, ADR 0024 e ADR 0027, no repositório da fábrica). O revisor, além do relatório em Markdown, devolve o **Review Result v1**: um bloco JSON com os critérios, os achados e as evidências. O núcleo valida esse bloco, guarda cada rodada e calcula um **gate**: a resposta, sem julgamento de modelo, à pergunta "este head pode ir para `pronto-revisao`?".

Este guia explica o que muda para você. As regras ficam na [coordenação do revisar](../../skills/revisar/coordenacao.md) e no [esquema](../../skills/revisar/review-result-v1.md).

## Prontidão, tentativa e evidência

A revisão formal confere a worktree, o head, a aprovação normativa e a fonte de cada critério
antes de reservar. Uma fonte pode ser uma observação já disponível ou uma verificação específica
que o julgador pode executar no ambiente autorizado. Uma lacuna aponta o CA. Em sombra, o fluxo
legado segue com seu comportamento habitual.

A reserva identifica a entrada que o julgador recebe. A extração comprova a atribuição na sessão e
a integridade do bruto, e a coordenação valida seu próprio complemento. O histórico anterior
permanece consultável. Uma nova decisão operacional exige vínculo da tentativa e prova atual.
Uma tentativa sem preparo vinculado continua legível no histórico. O gate atual exige a reserva
formal fechada, a entrada custodiada e o bruto da tentativa, inclusive quando a série é lida de um
remoto. Ele confere a projeção do julgamento e recalcula o complemento da coordenação.
Uma alteração só de versão exige nova prova de comportamento no head final.

O preflight recusa modalidades conflitantes ou indeterminadas. Citações de leitura apontam para
linhas existentes no blob do head julgado. O revisor avalia se o trecho basta para o critério.
Um comando Bash só serve de evidência observada quando o retorno inequívoco do comando registra
`is_error: false`. Retornos ambíguos ficam sem crédito.

O diagnóstico de consumo distingue entrada sem cache, criação e leitura de cache e saída.
O total só é informado com cobertura suficiente. Custo informado, limites técnicos e cota têm
fontes próprias, com valores desconhecidos quando o runtime não os informa. Um teto de tokens
declarado para o leitor é observado após a execução. Os hashes da custódia protegem o vínculo e
detectam divergências sob o mesmo modelo de confiança do store.

O Claude Code dispõe de leitor de transcrição. OpenCode e Antigravity têm cobertura sintética e
informam indisponibilidade do caminho formal quando falta uma fonte nativa atribuível. Consulte a
[coordenação](../../skills/revisar/coordenacao.md) para preparar o manifesto e interpretar os estados.

## Os três modos
O modo é uma linha do plugin, em `skills/revisar/modo-gate.txt`, e só muda por PR na fábrica.

| Modo | O que o núcleo pode | Para você |
|---|---|---|
| `desligado` | Nada: o `revisar` não chama o núcleo. | A revisão é a de antes. |
| `sombra` (o modo entregue) | Só observar, guardar e registrar. Label, rodadas, escalonamento e base seguem a regra de antes, sem consultar o núcleo. | O comentário da revisão ganha as linhas do núcleo, abaixo. Nada mais muda. |
| `concordancia` | Só restringir: `pronto-revisao` só sai quando o gate e a regra de antes concordam. Qualquer fonte que falta bloqueia. | Chega por um PR de ativação separado, depois de a sombra mostrar que o gate concorda com a revisão. |

Um `modo-gate.txt` ausente ou com outro texto vale como `desligado`, e o comentário da revisão avisa.

## As linhas no comentário da revisão
Em `sombra` e `concordancia`, o comentário `<!-- fabrica:revisar -->` traz linhas geradas por script. Nenhuma delas muda o estado da issue nem pede ação sua ([estados](../../skills/status/estados.md#estados)).
- **`**Review Result:** <caminho> (sha256 <hash>, local|publicado)`:** onde a rodada foi guardada e o hash do registro. `local` fica só no seu clone; `publicado` está na branch órfã `fabrica-revisoes`, e isso só acontece quando a política do projeto permite.
- **`**Pedido processado:** …`:** um pedido seu no PR que a revisão tratou, com a ação (`ajuste`, `nao-procede` ou `mudanca-de-escopo`) e o commit da correção. É registro, não autorização.
- **`**Gate (sombra):** …`:** o que o gate decidiria, e se isso diverge da regra de antes. Em `sombra`, a divergência é só informação, mas é ela que mostra se a `concordancia` está pronta.
- **`**Núcleo (sombra):** indisponível — …`:** o núcleo falhou nesta rodada. A revisão segue como antes.
- **`**Núcleo (sombra):** não publicado — <causa>; ficou só o registro local`:** a tentativa foi guardada no seu clone, mas não foi para a `fabrica-revisoes`, e a causa diz por quê (seção "Registro local e publicação", abaixo). Não é falha da revisão, e o ponteiro continua `local`.

Quando o revisor termina mas o bloco JSON não pode ser extraído da transcrição (formato não reconhecido, bloco ausente ou repetido), o núcleo registra a tentativa como inválida (`malformado`, motivo `execucao-sem-bruto`), desde que a execução esteja comprovada: a sessão, a rodada e o encerramento da chamada. Essa tentativa não autoriza nada e não chama o revisor de novo. Sem a comprovação, a rodada fica pendente e o núcleo fica indisponível na série até a reconciliação, que só você pode fazer (seção "Reserva aberta e reconciliação", abaixo).

O corpo do PR mostra os achados com ID, estado e SHA, pela projeção sanitizada do Review Result. Os IDs se mantêm entre rodadas: o `A2` da rodada 1 é o mesmo `A2` da rodada 2, agora `resolvido` ou ainda `aberto`. Uma reserva que você reconciliou aparece na projeção seguinte e em "Para a sua revisão" do corpo do PR como `reconciliada: <nonce>, <motivo>` (seção "Onde a reconciliação aparece", abaixo).

## Na `concordancia`: a janela da label
Antes de aplicar `pronto-revisao`, a revisão relê o que pode ter mudado depois do julgamento: o head do PR, as labels, os pedidos novos, o CI, a base e a aprovação da spec. Se você remover `spec-aprovada` depois do julgamento, a label não sai. Logo depois de aplicar, ela relê de novo e remove a label se algo divergiu, com um comentário explicando o motivo.

Uma mudança feita nos segundos entre essas duas leituras pode conviver com a label até a próxima execução. Confira o `/fabrica:status` antes do merge, como sempre ([Revisar um PR](revisar-pr.md#antes-do-merge)).

## Onde a rodada fica: custódia local e publicação
Cada tentativa vira um envelope `review_attempt`, o registro estruturado e sanitizado da rodada. Ele sempre fica no seu clone e só sai dele quando todas as condições da política valem juntas. Na dúvida, nada é publicado, e o registro local continua valendo.

### O que fica sempre local
A custódia fica em `<git common dir>/fabrica/`, com permissão 0700 nas pastas e 0600 nos arquivos. Os brutos vão para `revisoes-brutos/`; os envelopes, as reservas, a âncora de cada série e os arquivos laterais de cada reserva, para `revisoes/`. Nunca saem do clone:
- a saída bruta do revisor e a cópia da transcrição da sessão (`<nonce>.artefato`);
- a classificação e a evidência de execução custodiadas (`<nonce>.classificacao` e `<nonce>.execucao`);
- o arquivo bruto com o motivo de uma reconciliação (`<nonce>.motivo`). No PR sai só o motivo redigido da linha `reconciliada`, nunca o arquivo;
- a âncora da série (a marca d'água do histórico);
- variáveis de ambiente e o conteúdo, o hash ou o tamanho de entradas ignoradas sensíveis, como o `.env`.

No runner descartável do dispatcher, a custódia some no fim do job.

### Quando o envelope pode ser publicado
O destino é a branch órfã `fabrica-revisoes` do `origin`. Um commit por tentativa, com um único arquivo `issue-<nº>/serie-<branch>/r<NNN>/t<NNN>-<head>.json` e o SHA-256 dele na mensagem. A branch não muda o head do PR e não entra na `main`. Ela serve para outro clone, outra máquina ou o dispatcher acharem o histórico e para detectar reescrita.

A publicação exige tudo isto ao mesmo tempo:
- **pedido e autorização:** a configuração `.fabrica/revisoes.json` em `origin/main` pede `"publicar": true`, e a política resolvida da entrada autoriza (abaixo). A configuração da branch do PR é ignorada, para o próprio PR não liberar a publicação;
- **repositório `private`:** a visibilidade e o `id` vêm do `gh api repos/<dono>/<repo>` no momento do push e precisam bater com os da entrada. Erro de leitura não vale como `private`;
- **destino:** o `origin` é `https://github.com/<dono>/<repo>` (com ou sem `.git`), sem renomeação nem redirecionamento, e o push vai só para `refs/heads/fabrica-revisoes`, sem force e sem tags;
- **git controlado:** sem configuração global nem de sistema, sem hooks e só com o credential helper do `gh` para o `github.com`;
- **confirmação:** depois do push, o `git ls-remote` precisa mostrar o commit no ref. Sem isso, a falha é `publicacao-nao-confirmada` (saída 6).

Qualquer condição que falta deixa a publicação de fora (saída 11 ou 6) e não altera o que já está no registro local. O formato do arquivo de configuração, com valores de exemplo:

```json
{"publicar": true, "entradas_nao_sensiveis": ["<glob de uma entrada ignorada que pode ter hash>"]}
```

#### Configuração, política resolvida e evidência do destino
São três coisas diferentes:
- **configuração do projeto:** o arquivo `.fabrica/revisoes.json` em `origin/main`. É o pedido: diz se o projeto quer publicar e quais entradas ignoradas não são sensíveis. A coordenação não o lê por conta própria: ele só entra pela política resolvida, depois do `fetch` do `build`, para que um `origin/main` desatualizado nunca escolha o destino;
- **política resolvida:** a `politica_publicacao` da entrada, montada pelo `review-input.py build` com o `publicar` desse arquivo, a visibilidade lida do `gh` e as entradas não sensíveis. Arquivo ausente, ilegível, sem o `publicar` booleano ou com entradas fora do formato dá `null`. É ela que autoriza, só com `publicar: true` e `visibilidade: private`;
- **evidência do destino:** a identidade (`id` e `full_name`) e a visibilidade do repositório lidas no instante do push. Só o destino `https` as confere, e ele ainda não é operacional ("O que ainda não está comprovado", abaixo).

No `store put`, o `--politica` é a `politica_publicacao` da própria entrada que o `put` recebe, nunca um arquivo montado à parte. Na linha de comando, o `store put --remoto` sem `--politica`, ou com uma que não autoriza, sai com 11 e nada é publicado.

#### Registro local e publicação
O registro local não depende da publicação (D11 e D17 da SPEC-262). Um comando só decide o destino, o `store destino` do núcleo. Na preparação, ele diz onde a série nasceu, sem reservar, publicar nem mudar âncora ou registro. Ler o `origin` atualiza só o cache de observação dele na custódia (o que foi buscado e o último tip visto, que só anda para a frente): esse cache serve para recusar rollback ou reescrita do remoto e nunca autoriza um destino. No passo 3, junta essa origem com a política resolvida. No passo 6, refaz a decisão com a entrada que o `put` recebe.

Cada passo confere a saída do anterior contra o que ele mesmo sabe, e não só contra o que o arquivo declara. A decisão precisa ser coerente com os fatos: a local não tem remoto, a remota é o `origin` da preparação num transporte que publica, e nenhuma decisão interrompida segue. A saída precisa ser desta operação: a mesma issue, série e `origin` da chamada; no passo 3, a saída da preparação, com as mesmas reservas na custódia; no passo 6, a saída do passo 3 e a reserva da tentativa (`--reserva`), que precisa ser a mais recente da série. Qualquer outra sai com 2 e não reserva, não publica nem mexe na reserva que já existe. Essa conferência evita a reutilização acidental de uma saída de outra fase ou operação. Ela não protege contra um processo com o mesmo usuário que reescreva a custódia e os arquivos da sessão de forma coordenada.

Só um envelope prova o destino de uma série. Os envelopes do registro local, conferidos contra a âncora, provam que ela é local; os do espelho do `origin`, ou do próprio `origin`, provam que é remota. Uma reserva prova que a série já começou, e a numeração continua a partir dela, mas não diz o destino. Uma falha ao ler o `origin` não prova nada, nem que a série está lá nem que não está. Com isso, a origem da série é uma destas:
- **série local:** continua local, mesmo com o `origin` inacessível ou `https`, e mesmo que a política passe a pedir publicação;
- **série local sem envelope:** só reservas fechadas (por exemplo, uma tentativa que você reconciliou) e um `origin` que não pode ter a série. Continua local, na tentativa seguinte;
- **série remota:** continua no remoto. Se o `origin` estiver inacessível, a rodada do núcleo para no snapshot e não muda para o registro local;
- **série nova:** sem nada no clone, e com um `origin` que não pode ter a série. A política decide entre o remoto e o registro local;
- **origem indeterminada:** nada no clone prova a origem, e o `origin` está inacessível ou tem histórico inválido. Sem a política que autoriza, a operação fica restrita ao registro local, com o diagnóstico `remoto-inacessivel` ou `remoto-invalido`; esse registro não prova que outro clone não tenha a série no remoto. Com a política que autoriza, a rodada do núcleo para sem reserva;
- **conflito, destino incompatível, reserva aberta ou custódia inválida:** a rodada do núcleo para na preparação, com o estado equivalente do snapshot (`ambiguo`, `pendente` ou o da conferência). Os registros ficam como estão, e nenhum destino é escolhido por preferência. A resolução de um conflito entre clones está fora desta versão.

A publicação, por situação:

| Situação | Registro local | Publicação | Diagnóstico |
|---|---|---|---|
| Sem configuração, ou `publicar: false` | sim | não | nenhum |
| Configuração presente e ilegível, ou fora do formato | sim | não, nem a projeção no PR | `configuracao-ilegivel`, política indeterminada |
| `publicar: true` e visibilidade que o `gh` não informou | sim | não, nem a projeção no PR | `visibilidade-desconhecida`, política indeterminada |
| `publicar: true` num repositório que não é `private` | sim | não | `visibilidade-incompativel` |
| A política autoriza, e o `origin` é `https` | sim | não: a obrigação não foi cumprida | `transporte-indisponivel` |
| A política autoriza, e o núcleo recusa o `origin` (por exemplo, `%` no caminho) | sim | não: a obrigação não foi cumprida | `destino-recusado` |
| A política autoriza, numa série que nasceu no registro local | sim | não: a obrigação não foi cumprida | `serie-iniciada-no-registro-local` |
| Numa série local, a política passou a autorizar durante a rodada | sim | não, nesta tentativa | `serie-iniciada-no-registro-local` |
| Origem indeterminada, sem a política que autoriza | sim | não | `remoto-inacessivel` ou `remoto-invalido` (ou a causa da política) |
| Origem indeterminada, com a política que autoriza | não | não | a rodada do núcleo para com o estado do remoto (por exemplo, `inacessivel`), sem reserva |
| A política autoriza, numa série nova, com o `origin` bare local | no espelho do remoto, depois do push | sim | nenhum |
| Numa série nova, a política deixou de autorizar durante a rodada | sim | não; nunca com a autorização velha | `politica-revogada-na-rodada` |
| Numa série nova, a política passou a autorizar durante a rodada | sim | não, nesta tentativa | `politica-autorizada-na-rodada` |
| Série que nasceu no remoto, e a política não autoriza mais | não: a série não continua sem misturar as numerações | não | a rodada do núcleo para com 11, sem reserva |

Em `sombra`, o diagnóstico vai para o comentário da revisão na linha `**Núcleo (sombra):** não publicado — <causa>; ficou só o registro local`. Com a política indeterminada, o núcleo também fica indisponível por política (`politica-indeterminada`) e não publica nada no PR além das linhas de registro. Uma série fica no destino em que nasceu: o núcleo nunca mistura a numeração do registro local com a do espelho do remoto. Por isso a série que começou local continua local, e a que começou publicada só continua com a política que autoriza.

O registro local não dá autoridade: em `concordancia`, com um desses diagnósticos, a continuidade é `incerta`, e a janela da label não aplica `pronto-revisao`. A confidencialidade não muda: o padrão de segredo continua recusando a tentativa, que vira só o registro mínimo, com ou sem publicação.

#### Ordem da persistência quando a publicação falha
Com o remoto, o `store put` confere a política antes de tudo: se ela não autoriza, sai com 11 sem mexer na reserva, que continua `concluida`. Depois, ele guarda o bruto na custódia, passa a reserva para `persistindo` (com o SHA-256 do envelope), publica e confere o push. Só então grava o envelope no clone, atualiza a âncora e fecha a reserva.

Se o push falha ou não se confirma (6), nada fica no registro local nem no remoto, a reserva fica `persistindo` e a série fica `pendente`. Resolvida a causa, repetir o mesmo `store put --reserva` é idempotente: publica, grava e fecha. A reserva em si nunca vai para o remoto.

### O que a projeção pode mostrar
A projeção do Review Result, no comentário e no corpo do PR, sai só pelo `render` sanitizado. O núcleo nunca publica o bruto nem o Markdown do revisor.
- IDs, estados, severidades, categorias, SHAs, códigos, contagens e caminhos do repositório saem sempre.
- O texto livre sai redigido (e-mail, IP, URL fora do repositório e caminho absoluto). Um padrão de segredo recusa a tentativa, que vira só o registro mínimo `recusado-confidencialidade`.
- Fora de um repositório `private` com política, o texto dos achados `seguranca` vira `<restrito>`, e a saída de comando vira só o código, o tamanho e o SHA-256.

A coordenação chama o `render` sem `--politica`, então a projeção no PR sai sempre pelo lado restritivo, mesmo num repositório privado. Em `sombra`, o Markdown do revisor continua indo para o PR pelo fluxo de antes, com o risco de sempre.

### Envelopes e reservas
A reserva é o registro de que uma tentativa começou. Ela só tem identidades: issue, série, rodada, tentativa, nonce, estado, o instante do lançamento e o SHA-256 do envelope que a fechou. Pelo contrato, ela segue a mesma política dos envelopes, e o motivo da reconciliação nunca entra no formato publicado.

A diferença está no que existe hoje: o envelope tem caminho de publicação no `store put`; a reserva, não. A publicação das reservas está pendente (D41 da SPEC-262). Ela existe só como contrato testado offline, e nenhum comando a executa. Então outro clone não vê uma tentativa em andamento, e a continuidade entre clones não está comprovada.

### O que ainda não está comprovado
- A linha de comando só aceita como `--remoto` um repositório bare local (`file://` ou caminho absoluto). O transporte `https` real é recusado com 11 até uma prova operacional autorizada: o destino controlado acima existe só como contrato offline, com transporte simulado.
- Por isso, num projeto com `origin` no GitHub, o ponteiro sai sempre `local`, e a recuperação entre sessões funciona só na mesma máquina. Com `"publicar": true`, a rodada fica no registro local e o comentário diz `transporte-indisponivel`: a obrigação de publicação não foi cumprida, e isso nunca aparece como publicado.
- Uma série não troca de destino: a que nasceu local continua local mesmo quando a política passa a autorizar, e a que nasceu publicada para o núcleo se a política deixa de autorizar. Migrar uma série entre os dois destinos não existe nesta versão. Também não há sincronização nem reconciliação entre destinos: um conflito de histórico só para a rodada do núcleo e fica para você resolver.
- A publicação das reservas está pendente, como acima.

## Reserva aberta e reconciliação
A reserva é gravada antes de chamar o revisor e passa por `reservada`, `lancada`, `concluida`, `persistindo`, `persistida` e `fechada`. Uma interrupção deixa a reserva no último estado gravado, e enquanto ela estiver aberta a série não avança: o `store snapshot` sai com 12 (`pendente`), e um novo `store reserve` recusa com 12.

### Quando a reserva fica aberta
A própria coordenação retoma o que tem artefato: `reservada` e `lancada` com o artefato achado, pelo `store reserve --retomar`; `concluida` e `persistindo`, pelo `store put --reserva`, sem chamar o revisor de novo; e `persistida`, que só fecha. Você não precisa fazer nada nesses casos.

A reserva fica aberta, à espera da sua decisão, quando:
- o revisor terminou, mas o bloco JSON não foi extraído e falta alguma condição da tentativa inválida sem bruto: artefato ausente, ambíguo, truncado ou ainda ativo; subagente sem retorno à sessão; leitura que falha; sessão, reserva ou atribuição divergentes. No OpenCode e no Antigravity essa conclusão não se aplica, e a reserva sempre fica aberta;
- o `store put` saiu com 3, 6, 7, 8, 10 ou 11, ou com 5 sem o registro mínimo.

### Como saber que é com você
- Em `sombra`, a rodada em que a reserva ficou aberta traz `**Núcleo (sombra):** store put saiu com <código>` no comentário da revisão. A linha cita o `store put` mesmo quando o passo que falhou foi outro, como a conclusão que sai com 12. Nas rodadas seguintes da série, ela vira `**Núcleo (sombra):** indisponível — pendente`, até a reconciliação. O legado segue sem mudança.
- Em `concordancia`, a issue fica `escalonado`, e nenhuma rodada nova começa até a reconciliação.

O nonce está na mensagem de recusa do `store reserve` (`reserva aberta (<nonce>)`) e no nome do arquivo da reserva. Para ler sem mudar nada, liste a pasta das reservas da série. Nos caminhos, a branch aparece codificada: o que não é `a-z`, `0-9`, `-` ou `.` vira `_` mais o código hexadecimal, como `_2f` para `/`. Com valores fictícios (issue 42, branch `feat/42-exemplo`):

```bash
ls "$(git rev-parse --path-format=absolute --git-common-dir)/fabrica/revisoes/issue-42/serie-feat_2f42-exemplo/reservas/"
jq . "$(git rev-parse --path-format=absolute --git-common-dir)/fabrica/revisoes/issue-42/serie-feat_2f42-exemplo/reservas/0123456789abcdef0123456789abcdef.json"
```

Uma reserva com `estado` diferente de `fechada` e de `abandonada` está aberta.

### Como reconciliar
A reconciliação é decisão sua. O hook `protect-main.sh` recusa o comando vindo do agente, então rode-o você mesmo, no clone ou na worktree do projeto. No Claude Code, use o prefixo `!`. Os valores abaixo são fictícios; troque cada `<…>` e cada exemplo pelos da sua série:

```bash
! python3 <diretório do plugin>/scripts/review-result.py store reconcile --issue 42 --serie feat/42-exemplo --nonce 0123456789abcdef0123456789abcdef --motivo "<por que a tentativa é abandonada>"
```

- `--issue`, `--serie` e `--nonce` (32 hexadecimais minúsculos) identificam a reserva. Sem `--custodia`, a custódia é a do clone em que você está.
- `--motivo` é obrigatório: de 1 a 500 caracteres, sem caracteres de controle. Um padrão de segredo recusa com 5. O arquivo do motivo fica só no clone, mas a versão redigida dele vai para o PR, que pode ser público: não escreva nele dados sensíveis.
- Com sucesso, a saída é 0 e um JSON com o nonce, `"estado": "abandonada"`, a rodada e a tentativa. Um nonce que não existe na série sai com 2; uma reserva já `fechada`, com 3. Repetir com o mesmo motivo não muda nada; com outro motivo, sai com 3.

### O que `abandonada` quer dizer
`abandonada` é um estado final. A reconciliação só fecha a reserva:
- **não cria resultado:** nenhum envelope, nenhum gate e nenhuma autorização. A âncora e os envelopes não mudam. O registro é a própria reserva, mais o motivo local, e entra nas transições da contagem;
- **não restaura nada:** nenhuma tentativa anterior da série volta a ser autorizável. Uma tentativa posterior na mesma rodada dá `tentativa-superada` à anterior, uma rodada posterior dá `rodada-superada`, e outra reserva aberta dá `tentativa-pendente`. Só uma rodada nova e completa pode ser autorizada;
- **não mexe no orçamento:** o total de correções da issue, o ciclo e as rodadas do legado continuam como estavam.

O snapshot seguinte deixa de sair `pendente` por essa reserva. O manifesto dele registra a tentativa em dois campos, com papéis diferentes:
- `abandonadas`: só a rodada e a tentativa. É o que o gate usa nas transições da contagem e na superação das tentativas anteriores;
- `reconciliadas`: o nonce, a rodada, a tentativa e o motivo lido do `<nonce>.motivo`. Só alimenta a projeção da reconciliação, abaixo, e nenhuma decisão o lê.

O manifesto fica na pasta temporária da sessão e não é publicado. A tentativa abandonada preenche a continuidade da rodada, e a próxima reserva da mesma rodada recebe o número seguinte: a numeração nunca reaproveita a abandonada.

### Onde a reconciliação aparece
A projeção seguinte, no comentário da revisão, e o corpo do PR, na seção "Para a sua revisão", trazem uma linha `reconciliada: <nonce>, <motivo>` por reserva reconciliada da série, depois de uma nota fixa que diz o que ela não é. Quem as gera é o `render` com `--snapshot` e `--custodia` ([coordenação](../../skills/revisar/coordenacao.md#o-que-vai-no-comentário-fabricarevisar)), e só a partir de um snapshot que vale para o uso:
- é o snapshot vigente da custódia (o último que ela registrou), com o manifesto igual ao registrado e os envelopes iguais aos do manifesto;
- é da série do envelope projetado, e o histórico está `ok` (ou `ok-sem-ancora-previa`);
- as `reconciliadas` conferem com as reservas `abandonada` e com os motivos que estão agora na custódia.

Se algo não confere, nada é projetado: 4 (manifesto, envelopes, custódia ou motivo que não batem), 3 (envelope de outra série ou fora do snapshot), 13 (snapshot que não é o vigente, ou reconciliação feita depois dele) ou o código do estado do histórico, como 12 com reserva aberta. O comentário registra o código, e o legado segue.

O motivo publicado é o redigido pela tabela de D17: e-mail, IP, URL fora do repositório, caminho absoluto e token longo viram marcadores; um padrão de segredo troca o motivo inteiro por `<recusado-segredo>`; HTML, estrutura Markdown, menções, referências e marcadores da fábrica saem escapados.

No corpo, o comando mexe só no bloco gerado, entre os dois comentários HTML que marcam o início e o fim dele (`reconciliadas: início do bloco gerado…` e `reconciliadas: fim do bloco gerado…`). O interior do bloco, a nota e as linhas `- reconciliada:`, é refeito a cada vez pela lista inteira da série. Sem o bloco, o comando o insere no fim do texto direto da seção, antes da primeira subseção. Os comentários só delimitam o texto gerado: não são marcadores da fábrica e nenhuma etapa os lê como autorização.
- **O resto do corpo fica como está:** texto e anotações suas, subseções, linhas em branco seguidas, cercas de código (de crases ou de tils) e finais de linha (inclusive CRLF). Uma linha `- reconciliada:` que você escrever fora do bloco continua lá como texto seu, sem valor de reconciliação; dentro do bloco, ela é trocada pelo que está na custódia.
- **O que está dentro de código não é estrutura:** um título, um `Fixes #n`, um delimitador ou uma linha `- reconciliada:` dentro de uma cerca de código ou de um comentário HTML não abre nem fecha a seção e não é lido como bloco.
- **Reconstruir não duplica:** com a mesma lista, o corpo sai byte a byte igual.
- **Estrutura ambígua:** cerca ou comentário sem fechamento, nenhuma seção "Para a sua revisão" (ou mais de uma), ou um bloco incompleto, repetido, fora de ordem ou fora da seção. O comando sai com 2, não imprime nada e o corpo fica como estava.

**Sem envelope:** se a reserva reconciliada era a única tentativa da série (o julgamento caiu antes de qualquer resultado), não há envelope a projetar. A reconciliação continua registrada na custódia e no manifesto do snapshot, e aparece na primeira projeção posterior que tiver um envelope elegível.

A linha não é um resultado válido, não resolve achado, não é a sua aprovação da spec nem do PR, não restaura resultado anterior, não reinicia orçamento e não muda a decisão do gate. Nenhuma etapa a lê como autorização.

## Proteção da branch `fabrica-revisoes`
A fábrica não promete imutabilidade da `fabrica-revisoes`. Ela detecta a reescrita e a corrupção, e cabe a você evitar que elas aconteçam.

| Camada | O que existe |
|---|---|
| Exigido pela decisão (ADR 0027 e D17 da SPEC-262) | Push sem force, num único refspec, sem tags, conferido depois; um caminho existente com conteúdo diferente é conflito e nunca é sobrescrito; a recomendação de proteger a branch contra force push |
| Implementado no `review-result.py` | Tudo da linha acima, testado só com `origin` bare local e `gh` simulado. A custódia guarda o último tip visto do remoto, e o snapshot o compara com o tip atual |
| Depende do seu ambiente | Uma regra de proteção ou um ruleset no GitHub que barre force push e exclusão da `fabrica-revisoes`. A fábrica não a cria nem confere se existe, e a disponibilidade depende do plano e das permissões da conta |

Os hooks do git da fábrica (`githooks/`) só protegem a `main` e a `master`. Nada no clone impede um `git push --force` manual para a `fabrica-revisoes` por quem tem escrita.

### Diante de divergência ou falta de evidência
O snapshot para sem decidir e diz o que viu:
- **`reescrito` (saída 8):** o tip remoto sumiu depois de visto, ou não descende do tip anterior;
- **`desatualizado` (13):** o tip remoto voltou para um ancestral do tip já visto;
- **`corrompido` (4):** envelope adulterado, identidade divergente do caminho, tentativa ancorada que falta ou ponteiro publicado sem envelope;
- **`inacessivel` (7):** o `fetch` falhou. A falta de leitura não vale como histórico vazio;
- **`sem-ancora` (14):** sem remoto, há envelopes no histórico local, mas não há âncora local (com o remoto e a política, o snapshot cria a âncora e sai `ok-sem-ancora-previa`). O `store put`, o `get` e o `latest` saem com o mesmo 14. O snapshot não lê os comentários do PR, então não vê um ponteiro publicado sem âncora: quem o detecta é o gate, que compara os `ponteiros_publicados` da entrada com o snapshot e dá `historico-sem-ancora`. Nos dois casos, a perda da custódia nunca vira primeira rodada.

Em `sombra`, isso aparece como `**Núcleo (sombra):** indisponível — <estado>`. Em `concordancia`, a issue fica `escalonado`, sem julgamento.

### O que fica com você
- Proteger a `fabrica-revisoes` contra force push e exclusão antes de ligar `publicar: true` num projeto.
- Não reescrever nem apagar a branch, e não apagar a âncora ou a custódia para destravar uma série: isso não volta à primeira rodada, só troca o estado por `sem-ancora` ou `corrompido`.
- Diante de `reescrito`, `corrompido` ou `desatualizado`, investigar a causa antes de decidir. O núcleo não decide por você.

Hoje nenhum projeto publica na `fabrica-revisoes` (veja "O que ainda não está comprovado", acima), então essa proteção ainda não está em uso real.

## Limites de confiança
O núcleo é uma camada de verificação, não de isolamento. Ele protege contra erro, acidente e corrida, não contra quem controla a sua conta.
- **Custódia local:** as permissões 0700 e 0600 e a abertura sem seguir links barram outros usuários da máquina, a corrupção, o truncamento acidental e uma coordenação que erra. Não barram um processo do mesmo usuário.
- **Mesmo UID e mesma conta do GitHub:** você e o agente rodam com o mesmo usuário do sistema e a mesma credencial do `gh`. Um processo com eles pode reescrever, de forma coordenada, a custódia, a âncora e os comentários, e escrever um comentário que parece seu. A fábrica não distingue tecnicamente você do agente.
- **Credencial do `gh`:** é a da sessão, e a fábrica não consegue limitá-la à `fabrica-revisoes`.
- **Defesas, não isolamento:** a recusa do `store reconcile` pelo `protect-main.sh`, o push sem force e as permissões da custódia reduzem o erro e o atalho. Nenhuma delas impede um processo com o seu usuário e a sua credencial de agir por fora delas.
- **O que a fábrica detecta:** envelope adulterado ou truncado, tentativa removida do histórico, ponteiro publicado sem envelope, reescrita ou recuo do remoto, reserva aberta, rodada ou tentativa superada, identidade divergente e spec divergente ou revogada.
- **O que ela não garante:** a autenticidade diante de uma adulteração coordenada da custódia, da âncora e dos comentários; a autoria de um comentário da mesma conta; a ausência de force push sem a proteção do GitHub; e a detecção de uma tentativa cuja existência nunca chegou ao núcleo.
- **Harnesses:** os três (Claude Code, OpenCode e Antigravity) continuam com o suporte da evidência de execução `nao-comprovado`, porque as provas nativas autenticadas ainda não foram feitas. O formato da transcrição do Claude Code não é contrato público: uma mudança nele deixa o núcleo indisponível, sem autorizar nada.
- **Reservas:** ficam só no clone local, e a publicação delas está pendente, como acima.
- **Sem autoridade em `sombra`:** nada do núcleo muda label, rodadas, orçamento ou `escalonado`. Um `**Gate (sombra):** pronto` é observação, não autorização. A `concordancia` não está ligada em nenhum projeto e só chega por um PR de ativação separado.

## A identidade da spec aprovada
O comentário `<!-- fabrica:spec -->` traz três linhas geradas pelo `review-input.py identidade-spec`, logo depois do push da spec ([`/fabrica:spec`](../../skills/spec/SKILL.md)). Com valores fictícios:

```text
**Commit:** `<commit completo, 40 hexadecimais>`
**Blob:** `<blob completo da spec nesse commit>`
**Permalink:** https://github.com/<dono>/<repo>/blob/<commit completo>/specs/SPEC-<nº>.md
```

- **Commit:** o commit da branch, já enviado ao remoto, em que a spec foi publicada. O script recusa uma spec com mudança sem commit ou um commit que ainda não foi enviado.
- **Blob:** o objeto do git com o conteúdo exato da spec nesse commit. É ele que a revisão compara: o blob julgado e o blob da spec no head precisam ser iguais ao aprovado, ou o gate dá `spec-diverge`.
- **Permalink:** o link fixo para a spec naquele commit, para você ler exatamente o texto que vai aprovar.

**Relação com a sua aprovação:** o comentário é o pedido, não a aprovação. A aprovação é você aplicar `spec-aprovada`, um evento da timeline da issue feito por alguém com permissão `admin`, `maintain` ou `write`. A revisão liga o evento ao último comentário `fabrica:spec` criado antes dele, que não pode ter sido editado depois do evento. Remover a label, ou um `fabrica:spec` novo depois dela, dá `spec-nao-aprovada`. A seção de aprovação dentro da própria spec não conta: a branch não atesta a própria aprovação.

**Identidades que não fecham:** um comentário só com o permalink tem o commit tirado do permalink e o blob tirado da spec nesse commit. Um commit e um permalink que apontam para commits diferentes, ou um blob que não é o da spec no commit citado, deixam o registro insuficiente. Nada é escolhido entre eles.

**Comentários históricos insuficientes:** um `fabrica:spec` sem essas linhas (anterior a esta entrega, ou com link para a branch em vez do commit) não é completado depois. A revisão não deduz a identidade pelo horário nem pelo link da branch, e o gate dá `spec-indeterminada`. Em `sombra`, isso só aparece no `**Gate (sombra):**`. Para ter a identidade registrada, siga o caminho normal de ajuste da spec: remova `spec-aprovada`, rode `/fabrica:spec <nº> <ajuste>` e aprove de novo.
