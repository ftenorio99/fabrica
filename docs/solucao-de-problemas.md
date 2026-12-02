# Solução de problemas

Problemas que já apareceram no uso real e como resolver cada um.

## O comando agiu no repositório errado ou não achou a issue
- **Sintoma:** o `/fabrica:triagem 12` lê outra issue 12, ou diz que a issue não existe.
- **Causa:** as etapas usam o repositório do diretório em que o Claude Code foi aberto.
- **O que fazer:** abra o Claude Code no clone do repositório da issue, por exemplo `~/projetos/kairo`, e rode de novo. O `/fabrica:status` mostra o diretório de cada passo. Veja [Onde rodar cada comando](primeiros-passos.md#onde-rodar-cada-comando).

## "Esta skill só pode ser chamada por você"
- **Sintoma:** você pede em texto livre "faça a spec da 12", e o Claude responde que não pode chamar a skill.
- **Causa:** as skills que mudam algo têm `disable-model-invocation: true` e só rodam quando você digita o comando. Veja [Skills só por comando](principios.md#skills-só-por-comando).
- **O que fazer:** digite o comando, por exemplo `/fabrica:spec 12`. O único que o Claude chama sozinho é o `/fabrica:status`.

## A fábrica se comporta como na versão antiga
- **Sintoma:** um PR da fábrica já foi mergeado, mas as skills ainda seguem as regras de antes.
- **Causa:** o plugin instalado não foi atualizado.
- **O que fazer:**
  ```
  /plugin marketplace update fabrica
  /reload-plugins
  ```
  A versão em uso aparece no caminho da skill (`.../fabrica/<versão>/skills/...`).

## "A label `<label>` não existe neste repositório"
- **Sintoma:** uma etapa para com essa mensagem, comum num repositório novo.
- **Causa:** as labels do fluxo ainda não foram criadas nesse repositório.
- **O que fazer:** rode `/fabrica:setup` no clone e repita a etapa. As etapas não criam labels sozinhas, de propósito.

## "O `gh` <versão> está abaixo da mínima da fábrica" ou "Não consegui ler a versão do `gh`"
- **Sintoma:** uma etapa para com uma dessas mensagens antes de mexer no GitHub, ou o `gh pr edit` falha com "Projects (classic) is being deprecated".
- **Causa:** o `gh` instalado é anterior à correção do bug dos Projects clássicos (cli/cli#11983). Isso é comum com o `gh` do repositório do Ubuntu. Na segunda mensagem, o `gh --version` não devolveu uma versão legível, e o `gh` precisa ser reinstalado.
- **O que fazer:** rode `/fabrica:setup`, que mostra a versão atual, a mínima e o comando para instalar pelo repositório oficial. Atualize e repita a etapa. Se a falha aparecer mesmo assim, a etapa refaz a edição pela API REST e avisa no chat, como diz [`skills/setup/gh.md`](../skills/setup/gh.md).

## "O `gh` não está autenticado" ou "O `gh` não está instalado"
- **Sintoma:** o setup ou uma etapa para com uma dessas mensagens.
- **O que fazer:** rode `gh auth login`, ou instale o `gh` pelas [instruções oficiais](https://github.com/cli/cli#installation), e repita o comando.

## Não há nada no fluxo
- **Sintoma:** o `/fabrica:status` não mostra nenhuma issue esperando você ou um agente.
- **Causa:** nenhuma issue tem `agente` aberta.
- **O que fazer:**
  - Com backlog, o `/fabrica:status` sugere a próxima issue: aplique `agente` nela e rode `/fabrica:triagem <nº>`.
  - Com PRD mas sem backlog, rode `/fabrica:backlog`.
  - Sem PRD, comece com `/fabrica:prd`. Veja [Projeto do zero](guias/projeto-do-zero.md).

## "Este comando desligaria os hooks do git que protegem a main"
- **Sintoma:** um comando Bash do Claude é bloqueado com essa mensagem, às vezes num comando inofensivo.
- **Causa:** o hook `protect-main.sh` lê o texto do comando e bloqueia o que citar as formas de desligar a proteção:
  - `--no-verify` e `commit -n`;
  - `core.hooksPath` e `GIT_CONFIG*`;
  - atribuições a `HOME=` ou `XDG_CONFIG_HOME=`;
  - a pasta `fabrica/githooks`.

  Ele bloqueia mesmo quando o texto só cita essas formas, como o corpo de um PR montado num heredoc.
- **O que fazer:**
  - **Corpo de issue, comentário ou PR:** escreva-o num arquivo com a ferramenta Write e passe `--body-file <arquivo>` ao `gh`. As skills já fazem assim.
  - **Comando que você quer mesmo rodar:** rode você mesmo no terminal, com `!` no prompt do Claude Code.

## "Os hooks do git da fábrica não estão instalados nesta máquina"
- **Sintoma:** a sessão abre com esse aviso, ou o Claude é bloqueado em qualquer `commit` ou `push`.
- **Causa:** a máquina ainda não tem os hooks globais do git, ou o `core.hooksPath` foi alterado.
- **O que fazer:** rode `/fabrica:setup` e confirme a instalação. Para conferir o estado, use `bash scripts/setup-githooks.sh --check` no clone da fábrica, onde o script fica. O `--check` não muda a configuração do git, mas não é só leitura: quando a origem é mais nova ou a pasta está danificada, ele publica os hooks e diz o que fez. As outras respostas estão na seção seguinte.

## Os hooks do git da fábrica avisam de outro estado
A pasta dos hooks é uma só por máquina e é compartilhada pelo Claude Code, pelo Antigravity, pelo OpenCode, pelo Codex e pelos clones usados com `--plugin-dir`, cada um na sua versão. O `setup-githooks.sh` nunca volta sozinho para uma versão menor, troca os arquivos sem deixar faltar as entradas de proteção e usa uma trava para duas sessões não escreverem ao mesmo tempo ([SPEC-246](../specs/SPEC-246.md), emenda da [ADR 0002](adr/0002-protecao-da-main-por-hooks-do-git.md)).
- **Sintoma:** a sessão abre com um aviso sobre os hooks do git, ou o `--check` responde algo além de `ok`, `atualizado <versão>`, `mais-novo <versão>` e `ocupado integra`, que são as respostas sem aviso.
- **O que cada resposta quer dizer:**
  - `reparado <versão>`: a pasta estava danificada, ou uma atualização tinha sido interrompida, e foi recuperada nessa versão. Não precisa fazer nada.
  - `mais-novo <versão> incerta`: a pasta é de uma versão mais nova que a deste plugin, gravada por um script antigo, e o script não consegue provar que ela está íntegra. Nada foi trocado.
  - `divergente <versão>` ou `divergente <versão> incerta`: a pasta tem a mesma versão do plugin, mas outro conteúdo. Nada foi trocado. A saída é rodar o setup de uma distribuição de versão maior; o `--allow-downgrade` não troca conteúdo da mesma versão.
  - `falha danificada` ou `falha versao-desconhecida`: a pasta está danificada e é de uma versão maior que a deste plugin, ou de uma versão que não dá para provar. Só os invólucros que faltavam foram recriados, e as permissões perdidas, devolvidas; nada foi sobrescrito.
  - `falha interrompida` ou `falha danificada` depois de uma atualização interrompida: este plugin é mais antigo que a versão que estava sendo instalada, que o diário da pasta registra. Rode o setup de uma distribuição dessa versão ou mais nova; o diário fica até lá.
  - `falha rollback-interrompido`: um rollback ou uma substituição foi interrompido. Ele não continua sozinho: rode o rollback de novo, com uma nova confirmação, ou, depois de um rollback, o setup de uma distribuição de versão maior ou igual à que estava instalada antes dele (o `de` do diário), que sobe pelo caminho normal.
  - `ocupado incerta`: outro setup está rodando, ou a trava da pasta ficou num estado que o script não decide sozinho (um `.break` deixado por uma execução interrompida, um `.lock` fora do formato, ou restos de um dono morto que não saem). Se o aviso se repetir, siga a recuperação manual abaixo.
  - `falha <outro código>`: `origem-invalida` (versão do plugin fora do formato), `destino-invalido` (a pasta dos hooks virou um symlink ou um arquivo, ou tem uma subpasta, que o script não remove; confira o conteúdo e remova-a à mão), `preparacao` ou `publicacao` (cópia ou troca dos arquivos falhou, sem perder as entradas de proteção) e `trava` (o setup perdeu a trava no meio ou não conseguiu liberá-la; nesse caso a trava fica e a execução seguinte a quebra sozinha). O detalhe sai no erro do script. Em `preparacao` com "não consegui apagar os restos de outra execução", há um `.stage.*` ou `.publicando.*` que o script não conseguiu apagar: veja a recuperação manual.
- **O que fazer:**
  - O caminho normal é rodar o `/fabrica:setup` de uma distribuição na versão indicada ou mais nova, ou atualizar todas, como em "Migração" abaixo.
  - **Rollback:** para voltar de propósito para uma versão menor, rode o `/fabrica:setup` dessa distribuição e confirme o rollback, ou rode `bash scripts/setup-githooks.sh --allow-downgrade <versão do plugin>` no clone dela. A versão repetida é a confirmação. Sem nada a reverter (a mesma versão, mesmo com conteúdo diferente, ou uma versão maior), o script sai com 2, diz por quê e não altera nada. A versão menor pode ter menos proteções que a instalada, e o rollback dura até uma distribuição mais nova rodar o setup, que sobe a versão de novo. Para mantê-lo, atualize ou desative as distribuições mais novas. Se o rollback for interrompido, ele só continua com um novo `--allow-downgrade` confirmado.
  - **O que o script recupera sozinho:** uma trava (`.lock`) cujo dono comprovadamente terminou, no mesmo host, é quebrada pela execução seguinte que precisar escrever, que antes apaga o stage (`.stage.<token>`) e o diário temporário (`.publicando.<token>`) desse dono. Restos de outros donos saem logo depois que uma execução adquire a trava. Uma trava que ficou porque a liberação falhou segue o mesmo caminho. Nada disso pede intervenção.
  - **Recuperação manual**, só quando o script responde `ocupado incerta` ou `falha preparacao` de forma repetida. Faça no terminal, porque o `protect-main.sh` recusa comandos do agente que citam a pasta dos hooks:
    1. Confirme que nenhum setup nem processo filho dele está rodando: `pgrep -af setup-githooks.sh` não deve listar nada, e `ps -ef` não deve mostrar `mv`, `rm`, `cp`, `ln` ou `chmod` com o caminho da pasta. Um filho pode sobreviver a um setup morto e ainda agir; com qualquer dúvida, espere e confira de novo, e não apague nada.
    2. Inspecione a pasta com `ls -la ~/.config/fabrica/githooks/` (ou o caminho com `XDG_CONFIG_HOME`) e o `readlink` do `.lock` e do `.break`. Cada um traz `host=`, `pid=`, `start=` e `token=`. Confira se o host é esta máquina e se o PID não existe mais (`kill -0 <pid>` falha) ou é de outro processo (marca de início diferente). Se o host for outro, a pasta é compartilhada entre máquinas ou contêineres, fora do que o script cobre: não remova nada daqui.
    3. Remova só o que for comprovadamente abandonado, um item por vez, pelo nome exato (sem `*`):
       - o `.break` e o `.lock` do dono morto, com `rm` (ou `rm -r` no `.lock` se ele for uma pasta criada por engano);
       - o `.stage.<token>` e o `.publicando.<token>` com o token desse dono morto, com `rm -r` (se a remoção falhar por permissão, devolva a escrita com `chmod -R u+w` no stage antes);
       - nunca o `.publicando` sem sufixo: é o diário de uma publicação interrompida, e a execução seguinte o usa para não baixar a versão.
    4. Rode `bash <clone>/scripts/setup-githooks.sh --check` e confira que ele não responde mais `ocupado incerta`.
- **Migração:** a proteção completa só vale depois que todas as distribuições ativas na máquina tiverem o script novo. Uma distribuição antiga ainda pode trocar a pasta por uma versão menor ou abrir a janela sem as entradas de proteção; o script novo detecta isso na sessão seguinte e volta para a versão maior quando pode. Para atualizar:
  - Claude Code: `claude plugin marketplace update fabrica` e `claude plugin update fabrica@fabrica`;
  - Antigravity: reinstale com `agy plugin install`;
  - OpenCode: atualize o adaptador, como diz o [`opencode/README.md`](../opencode/README.md);
  - clones usados com `--plugin-dir`: rebase sobre a `main`;
  - Codex: gere o pacote de novo depois da readequação da SPEC-245.

  Depois, abra uma sessão ou rode o `/fabrica:setup` e confira que o `--check` responde `ok`. Numa máquina com umask 002, se os arquivos do plugin também tiverem permissões 0775 (por exemplo, um clone feito com esse umask), a pasta gravada pelo script antigo fica com 0775 e conta como danificada: a primeira execução nova a republica (`reparado`) ou, se este plugin for mais antigo que ela, avisa sem trocar nada.
- **Limites:** a proteção cobre interrupções, disco cheio, sessões simultâneas e distribuições de versões diferentes. Ela não cobre distribuições antigas, edição manual da pasta, processos do mesmo usuário que ignoram a trava, pasta em NFS ou compartilhada entre contêineres com o mesmo nome de host, nem o macOS, que não foi testado. A lista completa está na SPEC-246.

## "Commit direto na 'main' bloqueado" ou "Push para a main bloqueado"
- **Sintoma:** o git recusa um commit ou um push.
- **Causa:** os hooks globais recusam commit na `main`/`master` e push para a `main`/`master` remota. Isso vale para os repositórios da máquina, inclusive comandos feitos à mão, exceto os que têm `core.hooksPath` local (veja [`main` protegida](principios.md#main-protegida)).
- **O que fazer:**
  - **Commit:** crie uma branch e abra um PR. Se o commit já foi feito na `main` local, mova-o:
    ```
    git switch -c <tipo>/<nº>-<descricao>
    git branch -f main origin/main
    ```
  - **Exceção de verdade, num repositório seu:** use `--no-verify` no seu terminal.

  O commit inicial e o primeiro push de um repositório novo passam sem bloqueio.

## A etapa parou no `issue-worktree.sh ensure`
- **Sintoma:** o `/fabrica:spec`, o `/fabrica:implementar` ou o `/fabrica:revisar` para antes de qualquer commit e repete no chat uma mensagem do `issue-worktree.sh` ([Uma worktree por issue](fluxo.md#uma-worktree-por-issue)).
- **O que fazer**, conforme a mensagem:
  - **A worktree está noutra branch (saída 3):** a pasta `<clone>/.worktrees/<nº>` existe com uma branch diferente da issue, ou não é uma worktree. Confira se a branch da issue mudou; se a pasta não serve mais, remova-a com `git worktree remove <pasta>` e repita a etapa.
  - **A branch está em uso noutra pasta (saída 4):** em geral, o clone principal está na branch da issue, como numa issue que começou antes das worktrees. Troque essa pasta de branch uma vez (`git -C <pasta> switch main`) e repita a etapa.
  - **Limite de worktrees (saída 5):** o clone já tem 3 worktrees de issue. A saída lista o motivo de cada uma; uma de PR fechado sem merge (`pr-fechado`) ou de branch com mais de um PR (`pr-ambiguo`) só sai por decisão sua. Termine uma com o merge do PR e rode o `/fabrica:avancar`, ou a próxima etapa, que remove as de um único PR mergeado, limpas e contidas nele.
- **`gh pr merge --delete-branch` avisa que não apagou a branch local:** rodado no clone, o `gh` não consegue apagar a branch que está presa numa worktree. O merge acontece mesmo assim, e a próxima etapa ou o `/fabrica:avancar` remove a worktree e a branch local.
- **Uma worktree de PR fechado ou de branch ambígua não some:** o PR foi fechado sem merge ou a branch tem mais de um PR e nenhum aberto. Ela aparece como `mantida … pr-fechado` ou `mantida … pr-ambiguo` no relatório do `/fabrica:avancar` e continua contando no limite de 3. A fábrica ainda não tem descarte explícito (#278): decida você. Para liberar a vaga sem apagar a branch, arquive a worktree à mão, com as pré-condições abaixo.

## Arquivar uma worktree à mão

O `clean` preserva a worktree de PR fechado sem merge e a de branch ambígua; até a #278, o descarte é decisão sua. O arquivamento manual com `git worktree remove` **sem** `--force` libera a vaga e mantém a branch local com os commits. Faça só com todas as pré-condições, nesta ordem; se uma falhar, não arquive.

1. **Autorização explícita do usuário** para aquela worktree, com o número da issue e a branch.
2. **Identidade confirmada:** o caminho aparece em `git worktree list --porcelain`, com `branch refs/heads/<branch>` (branch simbólica, sem `HEAD` destacado) e sem a linha `locked`. O `git -C <pasta> rev-parse HEAD` é o SHA que você conferiu. Uma worktree travada não é arquivada.
3. **Sem atividade concorrente conhecida:** nenhuma sessão, etapa, `/fabrica:avancar` ou workflow usando a worktree ou a issue, e nenhuma operação do Git em curso nela (rebase, merge, cherry-pick, bisect).
4. **Sem trabalho fora do Git:** `git -C <pasta> status --porcelain` vazio e `git -C <pasta> status --porcelain --ignored` sem arquivo ignorado relevante. O Git define worktree limpa como sem arquivos não rastreados e sem modificação em arquivos rastreados, então o `remove` sem `--force` não protege os ignorados: eles (`.env`, configuração local, dependências) somem com a pasta.
5. **Recuperabilidade confirmada:** `git rev-parse refs/heads/<branch>` é igual ao `HEAD` da worktree, e a branch não será apagada. Confira se outra ref contém a ponta (`git for-each-ref --contains <ponta>`, `git branch -r --contains <ponta>`).
6. **Backup independente quando necessário:** quando só a branch local contém a ponta, quando há arquivos ignorados relevantes ou quando algum metadado próprio da worktree importa, faça antes um backup fora do clone (por exemplo `git bundle create <arquivo> <branch>`, conferido com `git bundle verify <arquivo>`, e a cópia dos arquivos ignorados). O local do backup é seu e não vai para issue, PR nem manual.
7. **Revalidação imediatamente antes:** repita os itens 2 a 5 logo antes do comando. Se algo mudou, pare.

**Comando:** `git worktree remove <pasta>`, sem `--force`. Se ele recusar, pare: não acrescente `--force`. Depois, a pasta sai de `git worktree list` e `git rev-parse refs/heads/<branch>` mostra o mesmo SHA. Um `ensure` posterior reusa a branch. Apagar a branch é outra decisão sua, fora desta orientação.

**O que manter a branch não preserva:** a branch guarda os commits e o reflog dela, que fica no diretório comum do repositório. Os metadados próprios da worktree saem com ela: o reflog do `HEAD` daquela worktree, o índice, as refs por worktree (`refs/bisect`, `refs/worktree`, `refs/rewritten`), o `config.worktree` (com `extensions.worktreeConfig`) e os arquivos ignorados da pasta.

A fábrica não ganha comando de arquivamento, e nenhuma etapa executa esta orientação.
