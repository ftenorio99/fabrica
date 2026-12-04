# Plugin Codex local

Use o [pacote filtrado e identificado pelo SHA](distribuicao-next.md) em um perfil descartável. As 14 skills compartilham o fluxo nativo da Next. A referência do revisor acompanha o pacote e a sessão fornece a execução e o isolamento.

As seções sobre resolvedor, executor e normalização documentam as fontes legadas. Para operar ou recuperar registros desse caminho, consulte a [transição](transicao-next.md).

A Fabrica pode ser empacotada como plugin Codex a partir do clone. O marketplace local `fabrica-local` instala o catálogo `fabrica`, incluindo as Skills compartilhadas, suas regras e seus recursos. A versão de referência é Codex CLI 0.172.0. O empacotador e o resolvedor exigem Linux com procfs em `/proc` e Python 3.10 ou superior. A geração exige um sistema de arquivos que aceite publicação atômica por `renameat2(RENAME_NOREPLACE)`.

## Gerar e instalar

A partir do clone da Fabrica:

```bash
base_codex="$(mktemp -d)"
pacote_codex="$base_codex/marketplace"
python3 codex/build-plugin.py --source "$PWD" --output "$pacote_codex"
codex plugin marketplace add "$pacote_codex"
codex plugin add fabrica@fabrica-local
```

Guarde a árvore gerada fora do clone enquanto ela for uma fonte do marketplace. O diretório pai do destino deve existir e o destino precisa ser novo. Em sucesso, o gerador imprime o caminho absoluto do marketplace. O pacote pressupõe um clone íntegro e usa o inventário da mesma revisão da ferramenta. O Git recebe apenas as fontes e o inventário.

O pai do destino deve ter dono `root` ou o usuário efetivo e deve impedir escrita por grupo e outros. Cada ancestral precisa de um dono confiável e da mesma proteção. Um ancestral compartilhado com *sticky bit*, como `/tmp`, é aceito quando protege a entrada seguinte. Use um diretório privado criado por `mktemp -d` como pai do pacote. Componentes simbólicos e sistemas que recusam a operação atômica são rejeitados.

A geração fixa o temporário, a árvore gerada e o destino em descritores, confere a árvore e usa publicação atômica sem sobrescrita. O gerador confere a identidade do caminho antes e depois da publicação e, durante a limpeza, remove apenas o temporário com a identidade esperada. Use uma origem íntegra e mantenha os diretórios estáveis durante a operação. O modelo confia em `root`, nos processos do mesmo usuário e em sistemas de arquivos Linux que cumpram as permissões e a semântica de renomeação. Processos privilegiados ou do mesmo UID podem mudar o caminho fora do controle do utilitário. Use sistemas de arquivos que implementem as permissões e a renomeação do Linux. Evite caminhos de destino que sejam aliases da origem por `bind mount`. A checagem de caminhos e da identidade da raiz não detecta todos os aliases de descendentes montados.

O plugin expõe as Skills como `fabrica:<skill>`, inclusive nas worktrees. Se a fonte canônica marca uma Skill como `disable-model-invocation: true`, o pacote exige invocação explícita no Codex. A alternativa de desenvolvimento é a descoberta de Skills em `.agents/skills`.

## Configurar os modelos das etapas no legado

Crie `.fabrica/codex-models.json` na raiz do projeto com as quatro etapas. Substitua os IDs ilustrativos por IDs nativos disponíveis na sua conta.

```json
{
  "version": 1,
  "triagem": {"runtime": "codex", "model": "id-triagem"},
  "spec": {"runtime": "codex", "model": "id-spec", "reasoning_effort": "medium"},
  "implementar": {"runtime": "codex", "model": "id-implementacao"},
  "revisar": {"runtime": "codex", "model": "id-revisao", "reasoning_effort": "high"}
}
```

O campo `version` identifica o formato da configuração. Ele evolui independentemente da versão do plugin e do Execution Result. `--runtime codex` seleciona explicitamente a resolução do Codex. O diretório passado em `--project` determina a única configuração consultada. O modelo é um ID sem espaços ou caracteres de controle e o esforço, quando informado, é uma string não vazia compatível com o formato nativo. O Codex 0.172.0 aceita estruturalmente nomes de esforço anunciados por cada modelo. Omitir `reasoning_effort` preserva o padrão nativo quando houver um executor.

```bash
python3 "$pacote_codex/plugins/fabrica/codex/resolve-stage.py" \
  --runtime codex --stage revisar --project /caminho/do/projeto
```

Para o exemplo, o comando imprime `{"model": "id-revisao", "reasoning_effort": "high", "runtime": "codex", "stage": "revisar"}`. A validação é estrutural. A disponibilidade dos IDs e a compatibilidade de cada esforço com a conta e o modelo dependem de um aceite de execução. A configuração precisa ser um arquivo regular. O resolvedor rejeita symlinks no diretório de projeto informado, em `.fabrica` e no arquivo de configuração. Erros são emitidos em stderr com stdout vazio. A configuração local independe de `harness.sh detect`, de variáveis de ambiente e das labels Claude.

## Atualizar ou remover

Gere a nova revisão em outro diretório antes de remover o registro atual. Então, use:

```bash
codex plugin remove fabrica@fabrica-local
codex plugin marketplace remove fabrica-local
```

Para atualizar, execute os dois comandos de instalação com o novo diretório e confira o catálogo. Para reverter, remova a revisão atual e instale novamente a partir da árvore anterior.

## Manter o pacote

Edite o conteúdo em `skills/`, `agents/`, `scripts/`, `templates/` ou na documentação canônica. Para novos recursos, atualize o inventário explícito em `codex/resources.json`. O reconhecedor separa os trechos de links, URLs avulsas e referências operacionais antes de normalizar destinos. O inventário autoriza os arquivos distribuídos. O empacotador verifica a integridade desses arquivos e gera o artefato de forma determinística. O validador editorial confere apenas referências estáticas. Interpretar e executar comandos cabe ao runtime, com as permissões e proteções do sandbox.

- **Markdown.** Use rótulos com colchetes balanceados, links inline ou definições com o destino na mesma linha ou na seguinte, com o mesmo nível de citação. O rótulo pode conter uma URL. São aceitos destinos entre `<...>`, parênteses balanceados, escapes Markdown e títulos cotados de uma linha. Um fragmento com âncora aponta para o próprio arquivo. Destinos ausentes, consultas sem caminho e estruturas incompletas são rejeitados. As URLs HTTP(S) avulsas permanecem no texto. Os exemplos com nomes fictícios são reconhecidos nos templates que os declaram.
- **Caminhos operacionais.** Use os nomes `bash`, `sh`, `python` e `python3` sem aspas, escapes ou prefixos de caminho. Grafias estáticas equivalentes fora desse formato são rejeitadas antes da leitura editorial. Escreva o primeiro operando como um único segmento sem aspas ou inteiramente entre aspas simples ou duplas. Separe o operando por espaço, fim da linha, fechamento do código inline ou um dos operadores `;`, `&`, `&&`, `|`, `|&` e `||`. Esses operadores também iniciam um comando mesmo quando encostados ao interpretador. O nome do interpretador precisa ser seguido de espaço ou tabulação e de um operando estático. Operadores colados ao nome e redirecionamentos no lugar do primeiro operando são rejeitados. Quando definem a fronteira do interpretador ou do operando, agrupamentos, redirecionamentos adjacentes, substituições e operadores fora dessa lista ou escapados são rejeitados. O reconhecedor lê as aspas até o fechamento e valida todo o conteúdo. Espaços no nome do recurso, escapes de shell, segmentos concatenados, opções do interpretador e expansões como variáveis e globs são rejeitados. São preservadas as menções canônicas a `-c` e a expressão inline de mediana da Skill de métricas.
- **Placeholders e referências em texto.** Use os prefixos de diretório base já presentes nas Skills, seguidos do caminho relativo. A forma `../<etapa>/` representa as quatro etapas de agente. Para um caminho editorial avulso, use código inline ou os prefixos `scripts/`, `agents/`, `skills/` e `templates/` em prosa. Esses caminhos são literais. Escapes e parâmetros de URL só são tratados em destinos Markdown.

Os metadados de invocação usam um frontmatter plano. Use uma chave simples em cada linha, com aspas simples, duplas ou sem aspas. Para `disable-model-invocation`, use `true` ou `false` sem aspas no valor. Chaves repetidas, valores ambíguos e estruturas como mapas aninhados, aliases e escalares multilinha interrompem a geração.

O perfil portátil da Fabrica exige um objeto `plugin.json` com `$schema` da versão 1.0.0, `name` igual a `fabrica`, descrição textual não vazia e `version` numérica no formato `MAIOR.MENOR.CORREÇÃO`, sem prefixos ou zeros iniciais. Cada componente tem até nove dígitos, o mesmo limite usado pelo setup dos hooks Git. A versão do manifesto gera o marcador dos hooks.

O catálogo contém o texto editorial das etapas. A execução no Codex ainda requer adaptar os prompts e ferramentas para argumentos e diretórios das Skills, perguntas interativas, chamada ao revisor e passos de setup ou diagnóstico voltados ao Claude, como statusline e migração do sandbox nativo. O arquivo do revisor é distribuído como referência. O executor, a leitura JSONL, agentes instaláveis, hooks Codex e a integração ao workflow têm aceites próprios.

Os hooks Git e seu script de setup são recursos compartilhados. O pacote Codex gera `codex/githooks-version` do manifesto portátil para que a checagem funcione sem o manifesto Claude. As instalações Claude continuam lendo seu manifesto original. A statusline e a configuração em `.claude` são específicas do Claude. O texto editorial sobre a statusline continua disponível como referência, e a adaptação da etapa de setup para ignorar opções exclusivas de outra CLI fica para o aceite de execução das Skills.

Quando `core.hooksPath` aponta para o diretório compartilhado, o setup das duas distribuições segue a [SPEC-246](../../specs/SPEC-246.md). A origem Claude tem precedência quando seu manifesto está presente. O pacote Codex usa o marcador gerado como arquivo regular, com uma única linha de versão válida. Uma origem ausente ou inválida falha antes de tocar nos hooks. Uma distribuição antiga não baixa automaticamente uma instalação íntegra mais nova. Na mesma versão e com os mesmos arquivos, as duas distribuições encontram o estado `ok`. O ciclo do marketplace Codex mantém esse diretório intacto. A checagem e qualquer atualização dos hooks passam pelo setup compartilhado.

Para verificar em um ambiente descartável, rode `bash scripts/test-codex.sh` e `python3 -I codex/test-local.py`. O segundo comando usa Codex CLI e Bubblewrap e exercita apenas o ciclo local do catálogo com rede isolada. [SPEC-245](../../specs/SPEC-245.md) · [ADR 0022](../adr/0022-distribuicao-e-selecao-codex.md)

## Executor programático legado

A entrada `codex/exec-stage.py` recebe runtime explícito, etapa, issue, clone, worktree, raiz de artefatos e prazo em segundos. Nesta versão ela recusa execução pública enquanto a contenção real da CLI não estiver comprovada. A suíte determinística exercita a interface, o lançamento e o supervisor com um perfil interno de fixtures. Argumentos ou variáveis de ambiente não liberam esse gate. [SPEC-251](../../specs/SPEC-251.md) · [ADR 0023](../adr/0023-observacao-do-executor-codex.md)

O executor solicita sandbox somente leitura e aprovação `never`, usa configuração Codex dedicada e resolve modelo e esforço pela SPEC-245. Fixture e argv comprovam o pedido. A configuração efetiva e a contenção de rede, ferramentas, pacote e artefatos precisam de verificação própria no ambiente real. O registro Git e o inode da worktree são conferidos novamente antes do spawn. O cwd e o argumento nativo `--cd /proc/self/cwd` apontam para o diretório fixado, mesmo se o nome for posteriormente trocado. Uma futura habilitação pública precisa também impedir alteração concorrente da inscrição Git e da árvore por terceiros.

O binário e o resolvedor usados pela fixture são copiados para descritores Linux selados após a conferência dos bytes. O bootstrap incorpora apenas a Skill da etapa, proveniente dos bytes conferidos da distribuição, junto com o número validado. A invocação e as regras efetivamente usadas pelo modelo ficam para B2.5.

Cada tentativa mantém stdout JSONL, stderr e fatos do processo em arquivos distintos, privados e sem sobrescrita. O recibo publicado confirma a coleta e distingue código nativo, sinal, evidência do supervisor e captura incompleta. O prazo externo controla a espera local. Descendentes que saem do grupo POSIX exigem contenção adicional. Os artefatos permanecem locais sob custódia do operador.

## Normalização local de uma tentativa

Aponte `python3 -I codex/normalize-result.py --run-dir <diretório-da-tentativa> --protocol codex-exec-0.172.0` para um diretório fechado e sob custódia confiável. O normalizador lê os três arquivos da tentativa e emite Execution Result V1 em stdout. Código 0 indica que o resultado foi emitido, inclusive quando ele relata falha. Código 1 indica erro local de entrega e código 2, uso inválido. Nenhum estado normalizado representa avanço no GitHub. [SPEC-256](../../specs/SPEC-256.md) · [ADR 0025](../adr/0025-uso-codex-em-registro-complementar.md)

`usage-v1.json` vincula os contadores ao `run_id` e aos hashes integrais dos brutos. O mesmo registro pode ser reutilizado byte a byte. Um destino divergente é preservado e a operação falha. O registro e stdout são entregas distintas. Um registro existente não confirma sucesso técnico. Sem recibo válido ou hash integral, o sidecar fica ausente. A leitura usa `procfs` no Linux e a publicação requer suporte a `renameat2(RENAME_NOREPLACE)`.

O uso da 0.172.0 é um snapshot acumulado. Contadores ausentes, inválidos ou com zero ambíguo ficam nulos. A cobertura indica o que a CLI reportou no snapshot atribuível, sem estimar cobrança, cota de assinatura ou uso integral no provedor. O perfil selecionado e os hashes não atestam versão ou autoria. O stderr é verificado apenas como artefato bruto. O executor público segue bloqueado.
