# Prova de posse cooperativa por issue

A entrega A da D1.1 exercita a posse de escrita entre participantes que seguem o mesmo protocolo. A prova usa Linux, filesystem local, Python 3.11 ou superior, SQLite 3.37 ou superior e Git com suporte a `worktree list --porcelain -z`. Use somente clones descartáveis com as worktrees já registradas. O fluxo da Fábrica continua seguindo seus pontos de entrada usuais. [SPEC-273](../../specs/SPEC-273.md) · [ADR 0028](../adr/0028-posse-cooperativa-local-por-issue.md)

A suíte provisiona o clone, a worktree da issue e a autorização descartável. O helper recebe o diretório Git de entrada em `--git`. O clone principal, seus subdiretórios e aliases, e as worktrees vinculadas convergem no mesmo diretório comum físico. A única raiz de posse é `<common-dir-canônico>/fabrica/ownership-v1`. O argumento opcional `--root` exige igualdade com esse caminho.

A fixture prepara essa raiz privada com modo `0700` e um `permit.json` regular. O objeto contém `version` igual a `1`, `common_dir` igual ao caminho físico absoluto e `activation` igual a um UUID em formato canônico, novo a cada fixture. `init` consome o arquivo por renomeação atômica sem substituição para `activation.json`, sincroniza a raiz e só então cria `ownership.sqlite3`. Se uma ativação perder o banco ou os arquivos de controle, preserve o material restante. Uma nova prova começa em outro clone descartável.

## Interface da fixture

Chame o helper com uma operação por processo. Todos os pedidos da prova usam `--opt-in`, `--git` e `--role escritor` ou `--role julgador`. Salvo em `init`, informe `--issue`, `--worktree` e a ref completa em `--branch refs/heads/…`. A worktree deve corresponder à pasta `<clone>/.worktrees/<issue>`, ao registro do Git e ao HEAD simbólico esperado.

| Operação | Identificadores e efeito |
|---|---|
| `init` | Consome a autorização quando a fixture é nova. Uma ativação íntegra e comparável retorna `reused=true` na repetição. |
| `acquire` | Recebe `--assignment` e `--owner`. Uma issue livre recebe uma geração nova. Aceita `--runtime` e `--session` como metadados opcionais. |
| `status` | Consulta `livre`, `vigente` ou `expirada`. Um escritor pode apresentar `--owner` e `--generation` para conferir o seu `write_allowed` nesse instante. O julgador sempre recebe `write_allowed=false`. |
| `renew` | Recebe `--owner` e `--generation` vigentes. O novo prazo começa na amostra da transação. |
| `release` | Recebe `--owner` e `--generation` vigentes. Libera a issue e conserva o contador de gerações. |
| `transfer` | Recebe `--owner` e `--generation` anteriores, `--new-owner`, a mesma `--assignment` e `--reconciled`. A declaração representa a decisão humana de que o trabalho anterior foi reconciliado e suas mutações cessaram. Retorna uma geração nova e aceita os metadados opcionais do sucessor. |

A saída é um objeto JSON com `code` e `write_allowed`. O processo sai com código 0 para `ok` e 1 para recusas ou incerteza. Consulte os códigos e as condições de recusa na SPEC. A geração combina o UUID da ativação e o contador crescente, separados por `:`. O papel do julgador e a declaração de reconciliação são dados fornecidos pela fixture.

O SQLite usa journal `DELETE` e `synchronous=EXTRA` para gravar. Cada mutação confirma o resultado depois do `COMMIT` de uma transação `BEGIN IMMEDIATE`. A espera por bloqueios usa um orçamento de 2 s para o pedido inteiro, incluindo o commit. A consulta abre uma conexão somente leitura. O prazo de 60 s usa `CLOCK_BOOTTIME` amostrado após o bloqueio e a releitura da reserva. No limite exato cessa a autorização de escrita. A reserva persiste após vencer ou após o processo sair. Com a referência do mesmo boot comparável, o mantenedor pode transferir a reserva após reconciliá-la.

Diante de `indeterminado`, o chamador suspende novas mutações e escritas na árvore. A consulta independente ajuda a observar o estado. A retomada exige também uma decisão explícita de reconciliação. A fixture demonstra essa pausa em memória. A garantia cobre participantes cooperativos de um único diretório comum e a autorização representa o instante observado.

## Verificação

Execute `bash scripts/test-issue-ownership.sh`. A suíte usa subprocessos reais com barreira para a disputa, um relógio controlável para expiração e troca de boot e conexões SQLite independentes para contenção e reconciliação. A medição externa de contenção aceita 1,80 a 2,65 s para acomodar a resolução da espera SQLite, os comandos Git, o escalonamento e a comunicação dos subprocessos. A configuração do helper mantém o teto de 2 s.

Os casos ampliados de perda e corrupção do registro, mudança de boot e reconciliação, resposta perdida após commit, interrupção da persistência e continuidade da P07 seguem para a entrega B conforme a tabela de rastreabilidade da SPEC.
