# ADR 0024: Contrato de revisão agnóstico de runtime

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
A revisão passa a ter três papéis lógicos com autoridade fixa e um resultado versionado, o **Review Result v1**, que todo runtime lê e escreve igual. Toda evidência do resultado fica ancorada no head, na base e no ambiente, e um conjunto fixo de condições a invalida. A partir da segunda rodada, a revisão pode ser incremental, com expansão de escopo justificada e um piso que nunca é pulado. O contrato não substitui os portões do usuário.

### 1. Papéis e autoridade
Os papéis são lógicos, não processos. Uma mesma execução pode acumular o julgador e o verificador, como o `revisor` faz hoje, desde que não escreva nada. A coordenação nunca acumula o papel de julgador.

| Papel | Faz | Não faz | Produz |
|---|---|---|---|
| **Julgador** | Lê a issue, a spec, as regras do projeto, o diff e as evidências sobre um head fixado. Decide o estado de cada CA, de cada item de DoD e de cada achado, define a severidade e o escopo da rodada e pede verificações. | Não edita arquivos, não faz commit nem push, não comenta e não muda labels. Não aceita afirmação de quem implementou como evidência, salvo a prova do bug que o `revisor` já admite com ressalva. | O Review Result da rodada. |
| **Verificador** | Roda os comandos declarados (`make lint`, `make test`, `make e2e`, `make screenshots`, checks da DoD) no ambiente autorizado ([ADR 0011](0011-verificacao-de-integracao-na-etapa.md)) ou lê o run do CI do head ([ADR 0019](0019-ci-do-pr-pelo-modelo-da-fabrica.md)). | Não julga se a evidência atende o critério e não define severidade. Não altera arquivos versionados. Pode gerar saídas fora do git, como `screenshots/` e cópias temporárias fora do clone. | Evidências determinísticas (seção 3). |
| **Coordenação** | Fixa o head e a base, monta a entrada de cada rodada, chama o julgador e o verificador, corrige, faz commit e push, espera o CI, confere a base (`base-drift.sh`), publica no PR e na issue e aplica as labels. Registra a ação tomada em cada achado. | Não muda o estado, a severidade nem o veredito que o julgador deu. Uma discordância fica registrada com motivo (lição `achado-pendente`) e vai ao usuário, sem mudar o achado. | A publicação, que é uma projeção do Review Result. |

- **Independência do julgador:** cada rodada roda num contexto novo, que não escreveu o código do PR e não herda a conversa de quem implementou ou corrigiu. Não é preciso usar outro runtime ou outro modelo. O modelo do julgador segue a [ADR 0013](0013-modelo-por-etapa-e-por-issue.md), e a escolha fica com a #120.
- **Head fixado:** a coordenação grava o SHA do head antes da rodada. Se o head da worktree mudar durante a rodada, o resultado é `invalido` e a rodada se repete.
- **Usuário:** os portões `spec-aprovada`, `pronto-revisao` e merge continuam só dele. O veredito `aprovar` do julgador autoriza a coordenação a aplicar `pronto-revisao` nas condições de hoje, mas não é aprovação humana e não antecipa o merge.

### 2. Âncora de cada rodada
| Campo | O que é |
|---|---|
| `head` | SHA completo do commit revisado. |
| `base.ref` e `base.sha` | Ref da base (`origin/main`) e SHA dela quando a rodada começou. |
| `base.merge_base` | `git merge-base base.sha head`. |
| `base.drift` | Saída do `base-drift.sh local` nesse instante (SPEC-135): `em-dia`, `atras-sem-sobreposicao <n>`, `sobreposicao <n> …` ou `conflito <n> …`. |
| `ambiente` | Onde a verificação rodou. Os campos são `executor` (`etapa` ou `ci`), `runtime` (`claude-code`, `codex`, `opencode`, `antigravity` ou `null`), `isolamento` (`sbx`, `sem-sandbox`, `job-dispatcher`, `runner-ci`), `ferramentas` (versões declaradas pelo projeto e pelo `Makefile`, por exemplo `node`, `python`, `playwright`) e `run_url` (no CI). |

Runtime e modelo só são preenchidos quando vêm de uma fonte confiável da execução: o Execution Result, o artefato nativo ou a resolução determinística do adaptador. Sem essa fonte, o valor é `null`, e não se infere pelo texto da sessão nem pelo modelo pedido. É a mesma regra da #139.

### 3. Evidência
Toda evidência tem `id` (`E1`, `E2`…), `tipo`, `head`, `base_sha`, `escopo`, `produzida_por` e `reaproveitada_de`.
- **`escopo`** é a lista de caminhos ou globs de que o resultado depende. Uma suíte inteira declara `["*"]`.
- **`produzida_por`** é `verificador`, `julgador`, `ci` ou `usuario`.
- **`reaproveitada_de`** é `null` ou o `head` da rodada em que a evidência nasceu.

| Tipo | Campos próprios | Quem produz |
|---|---|---|
| `comando` | `comando`, `exit_code`, `resumo`, `ambiente`, `assinatura_ambiente` (ou `null`) | verificador |
| `ci` | `run_url`, `head_sha` do run, `conclusao` | verificador (leitura da API do Actions) |
| `leitura` | `local` (`arquivo:linha` no `head`) e o trecho que sustenta a conclusão | julgador |
| `usuario` | `comando` e a saída que o usuário mostrou, repassados pela coordenação | usuário |
| `anotacao-implementar` | o teste e o erro anotados, com `reproduzida: false` | só na prova do bug, como hoje |

Uma falha com assinatura de ambiente não vira achado. Ela produz uma evidência `comando` com `assinatura_ambiente` preenchida e deixa o CA `pendente-ci` (ADR 0011).

### 4. Invalidação e reaproveitamento
Na rodada seguinte, toda evidência anterior passa por esta tabela, de cima para baixo. Vale a primeira linha que se aplica.

| # | Condição | Efeito | Fonte |
|---|---|---|---|
| I1 | Evidência `anotacao-implementar` fora da prova do bug | Nunca é evidência | `agents/revisor.md` |
| I2 | Evidência `ci` de um run cujo `head_sha` é diferente do `head` da rodada | Inválida | ADR 0019 e `ci-wait.sh` |
| I3 | O `head` anterior não é ancestral do novo (rebase ou force push) | Todas inválidas, e a rodada é completa | — |
| I4 | A spec mudou depois da rodada anterior (ajuste de spec aprovada) | Inválidas as evidências dos CAs incluídos, alterados ou removidos. Os achados ligados a eles voltam a `aberto` para reavaliação. | `skills/spec/SKILL.md` |
| I5 | `git diff --name-only <head anterior>..<head novo>` cruza o `escopo` da evidência | Inválida | issue #254 |
| I6 | Evidência sem `escopo` declarado e head diferente | Inválida | issue #254 |
| I7 | `base.drift` passou a `sobreposicao` ou `conflito` e os arquivos listados cruzam o `escopo` | Inválida. A atualização da base cria um head novo, e a I5 também vale para ele. | SPEC-135 |
| I8 | `base.drift` é `em-dia` ou `atras-sem-sobreposicao` | Não invalida por causa da base | SPEC-135 |
| I9 | Evidência `comando` e o `ambiente` mudou em `isolamento`, `executor` ou em uma das `ferramentas` declaradas | Inválida | issue #254 |
| I10 | O arquivo da DoD do projeto mudou | Inválidas as evidências dos itens de DoD | #211 |
| I11 | Nenhuma das anteriores | Reaproveitável: a evidência entra na rodada nova com `reaproveitada_de` preenchido | — |

Uma troca do modelo ou do runtime do julgador não invalida evidência determinística. Ela fica registrada em `julgador` (seção 6).

### 5. Rodadas
- **Primeira rodada (`modo: completa`):** igual à de hoje. O julgador vê todos os CAs, o diff inteiro e o histórico, faz a varredura completa de segurança e de sinais de atalho, e o verificador roda toda a verificação.
- **Rodada incremental (`modo: incremental`):** a coordenação entrega o Review Result anterior, o `head` anterior, o `head` novo, o intervalo `<anterior>..<novo>` e, para cada achado aberto, a ação tomada (`corrigido em <sha>` ou `discordancia: <motivo>`). O escopo base da rodada é formado pelo intervalo, pelos locais dos achados abertos e pelos CAs com evidência invalidada (seção 4).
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
  - a rodada anterior terminou `incompleta`.

### 6. Piso obrigatório
Nenhuma rodada, incremental ou não, termina sem estes itens:
- todo CA da spec tem evidência válida para o head da rodada, reaproveitada pela I11 ou nova, ou o estado `depois-do-merge`, com motivo, ou `pendente-ci`;
- todo achado `bloqueante` ou `importante` em aberto foi reavaliado nesta rodada;
- a varredura de segurança cobriu o intervalo inteiro e as expansões: segredos, entrada sem validação, acesso sem login e permissões em `.github/`. Um intervalo que toca arquivo sensível (`.github/`, `hooks/`, `githooks/`, isolamento, segredos, autenticação, migrações) abre uma expansão `risco-de-seguranca` obrigatória;
- os sinais de atalho foram procurados nos commits do intervalo, como na tabela do `revisor`;
- a coordenação tem o CI do head novo e a base conferida antes de `pronto-revisao`, como hoje.

### 7. Severidade e estado dos achados
- **Severidade:** `bloqueante`, `importante` ou `sugestao`, com as definições atuais do `revisor`.
- **Categoria:** `seguranca`, `correcao`, `ca`, `teste`, `escopo`, `regra-do-projeto`, `excesso` (#133) ou `dod`.
- **Estado entre rodadas:**

  | Estado | Quando |
  |---|---|
  | `novo` | O achado aparece nesta rodada. |
  | `aberto` | Persiste de uma rodada anterior, com o motivo. |
  | `resolvido` | O julgador confirmou a correção, com a evidência e o SHA. |
  | `rebaixado` | A severidade caiu, com o motivo. |
  | `retirado` | O julgador concluiu, com evidência, que o problema não existe. |

  Cada transição guarda o `motivo`, a rodada e o head em que aconteceu.
- **IDs:** `A1`, `A2`… valem dentro do PR, não se repetem e não são reaproveitados depois de `resolvido` ou `retirado`.
- **Quem rebaixa:** só o julgador, e sempre com motivo. A coordenação não rebaixa nem retira achados.
- **Riscos de segurança e de correção:** um achado de categoria `seguranca` ou `correcao` não é rebaixado por custo, tamanho do diff, número de rodadas ou prazo. Ele só sai como `retirado` (com evidência de que o risco não existe) ou como `resolvido`. Aceitar o risco é decisão do usuário no portão humano, registrada no PR.

### 8. DoD (ponte com a #211)
`dod` lista os itens do projeto com `id` (`D1`…), `tipo` (`deterministico` ou `julgamento`), o `check` (comando ou job do CI) ou o que conferir, a evidência e o estado (`atendido`, `nao-atendido`, `excecao-aprovada` ou `nao-se-aplica`). O verificador produz a evidência dos itens determinísticos, e o julgador confere a execução, não a prosa. Um item `nao-atendido` sem exceção aprovada na spec vira achado `bloqueante` de categoria `dod`. Sem DoD no projeto, a lista fica vazia.

### 9. Distinção do Execution Result v1
| | Execution Result v1 | Review Result v1 |
|---|---|---|
| Pergunta | Como terminou o processo do runtime? | A mudança atende a spec no head revisado? |
| Quem produz | O normalizador do adaptador (`claude-result.py`) | O julgador, com evidências do verificador |
| Campos centrais | `status`, `reason`, `exit_code`, `origin` | `head`, `base`, `cas`, `achados`, `dod`, `expansoes`, `veredito` |
| Relação | Uma rodada de revisão é uma execução: um `succeeded` só diz que o processo terminou. | O Review Result só vale se a execução que o produziu terminou `succeeded` e ele passa na validação do esquema. Do contrário, a rodada é `invalido`. |

Os dois têm `version` próprio e nunca se misturam num mesmo objeto.

## Esquema do Review Result v1
Objeto JSON. A projeção em Markdown no PR (seção "Revisão automática" e "Evidência por critério") é gerada a partir dele. Onde o objeto é guardado no PR fica para a #134 e a B3.

| Campo | Tipo | Obrigatório | Semântica |
|---|---|---|---|
| `kind` | `"review_result"` | sim | Distingue o objeto do Execution Result. |
| `version` | `1` | sim | Versão do contrato. Outra versão força a rodada completa. |
| `issue`, `pr` | inteiro, inteiro ou `null` | sim | A issue e o PR revisados. |
| `rodada` | inteiro ≥ 1 | sim | Número da rodada no PR. |
| `modo`, `motivo_modo` | `completa` ou `incremental`, texto | sim | O `motivo_modo` é obrigatório quando a rodada é `completa` depois da primeira. |
| `head`, `head_anterior`, `intervalo` | SHA, SHA ou `null`, `"<a>..<b>"` ou `null` | sim | A âncora (seção 2). |
| `base` | `{ref, sha, merge_base, drift}` | sim | A âncora (seção 2). |
| `spec` | `{caminho, blob}` | sim | O arquivo da spec e o SHA do blob, ou `{caminho: "triagem#<id do comentário>", blob: null}` no atalho. |
| `julgador` | `{runtime, modelo, fonte}` | sim | `null` em cada campo sem fonte confiável (seção 2). |
| `ambientes` | lista de `ambiente` com `id` | sim | Os ambientes citados pelas evidências. |
| `evidencias` | lista (seção 3) | sim | Todas as evidências desta rodada, novas e reaproveitadas. |
| `evidencias_invalidadas` | lista de `{id, regra}` | sim | As evidências anteriores que caíram, com a linha da seção 4. |
| `cas` | lista de `{id, estado, evidencias, head}` | sim | `estado` é `atendido`, `nao-atendido`, `parcial`, `depois-do-merge`, `depois-do-merge-injustificado` ou `pendente-ci`. |
| `dod` | lista (seção 8) | sim | Pode ser vazia. |
| `achados` | lista de `{id, severidade, categoria, local, afeta, evidencias, estado, historico, expansao}` | sim | `afeta` lista CAs, casos de erro da spec ou itens de DoD. `historico` lista `{rodada, head, estado, motivo, acao_coordenacao}`. `expansao` é `null` ou `X<n>`. |
| `expansoes` | lista de `{id, tipo, motivo, origem, alvos}` | sim | Vazia na primeira rodada. |
| `piso` | `{cas, achados_abertos, seguranca, sinais_de_atalho}` com `true` ou `false` | sim | Itens da seção 6 sob a autoridade do julgador. |
| `nao_encontrado` | lista de texto | sim | Afirmações de quem implementou que não foram provadas. |
| `veredito` | `aprovar`, `corrigir` ou `incompleta` | sim | `aprovar` exige `piso` todo `true` e nenhum achado `bloqueante` ou `importante` em `novo` ou `aberto`. |

## Exemplos
Os SHAs, a issue #900 e o PR #901 são fictícios. Cenário: a issue #900 pede que o `scripts/issue-state.py` aceite `--json`. A spec tem dois CAs: o CA1 diz que a saída padrão continua igual, e o CA2 diz que `--json` imprime o estado em JSON e sai com 0.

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
  "intervalo": null,
  "base": {"ref": "origin/main", "sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merge_base": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "drift": "em-dia"},
  "spec": {"caminho": "specs/SPEC-900.md", "blob": "5555555555555555555555555555555555555555"},
  "julgador": {"runtime": "claude-code", "modelo": null, "fonte": "execution_result"},
  "ambientes": [
    {"id": "AMB1", "executor": "etapa", "runtime": "claude-code", "isolamento": "sbx", "ferramentas": {"python": "3.12.7"}, "run_url": null}
  ],
  "evidencias": [
    {"id": "E1", "tipo": "comando", "comando": "make test", "exit_code": 1, "resumo": "test_json_vazio falhou: exit 2", "ambiente": "AMB1", "assinatura_ambiente": null, "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["*"], "produzida_por": "verificador", "reaproveitada_de": null},
    {"id": "E2", "tipo": "leitura", "local": "scripts/test-issue-state.sh:212", "trecho": "assert_eq \"$(issue-state.py 7)\" \"$esperado\"", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["scripts/test-issue-state.sh"], "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E3", "tipo": "leitura", "local": "scripts/issue-state.py:88", "trecho": "if not labels: sys.exit(2)", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["scripts/issue-state.py"], "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E8", "tipo": "leitura", "local": "scripts/test-issue-state-json.sh:12", "trecho": "assert_exit 0 issue-state.py --json 7", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["scripts/test-issue-state-json.sh"], "produzida_por": "julgador", "reaproveitada_de": null}
  ],
  "evidencias_invalidadas": [],
  "cas": [
    {"id": "CA1", "estado": "atendido", "evidencias": ["E2"], "head": "1111111111111111111111111111111111111111"},
    {"id": "CA2", "estado": "nao-atendido", "evidencias": ["E1", "E3"], "head": "1111111111111111111111111111111111111111"}
  ],
  "dod": [],
  "achados": [
    {"id": "A1", "severidade": "bloqueante", "categoria": "correcao", "local": "scripts/issue-state.py:88", "afeta": ["CA2"], "evidencias": ["E1", "E3"], "estado": "novo", "historico": [{"rodada": 1, "head": "1111111111111111111111111111111111111111", "estado": "novo", "motivo": "issue sem labels sai com 2 em vez de imprimir o JSON", "acao_coordenacao": null}], "expansao": null},
    {"id": "A2", "severidade": "importante", "categoria": "teste", "local": "scripts/test-issue-state-json.sh:12", "afeta": ["CA2"], "evidencias": ["E8"], "estado": "novo", "historico": [{"rodada": 1, "head": "1111111111111111111111111111111111111111", "estado": "novo", "motivo": "o teste do --json só confere o código de saída, não o conteúdo", "acao_coordenacao": null}], "expansao": null},
    {"id": "A3", "severidade": "sugestao", "categoria": "excesso", "local": "scripts/issue-state.py:40", "afeta": [], "evidencias": [], "estado": "novo", "historico": [{"rodada": 1, "head": "1111111111111111111111111111111111111111", "estado": "novo", "motivo": "opção --pretty que nenhum CA pede", "acao_coordenacao": null}], "expansao": null}
  ],
  "expansoes": [],
  "piso": {"cas": true, "achados_abertos": true, "seguranca": true, "sinais_de_atalho": true},
  "nao_encontrado": [],
  "veredito": "corrigir"
}
```

### Rodada incremental, com expansão por impacto transitivo
A coordenação corrigiu o A1 e o A2 no commit `2222…`. Esse commit também mudou a assinatura de `parse_labels()`, que o `scripts/dispatch.sh` chama. Ela discordou do A3 com motivo. A base avançou sem sobreposição.

```json
{
  "kind": "review_result",
  "version": 1,
  "issue": 900,
  "pr": 901,
  "rodada": 2,
  "modo": "incremental",
  "motivo_modo": "head anterior é ancestral do novo, spec inalterada, rodada anterior completa",
  "head": "2222222222222222222222222222222222222222",
  "head_anterior": "1111111111111111111111111111111111111111",
  "intervalo": "1111111111111111111111111111111111111111..2222222222222222222222222222222222222222",
  "base": {"ref": "origin/main", "sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "merge_base": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "drift": "atras-sem-sobreposicao 2"},
  "spec": {"caminho": "specs/SPEC-900.md", "blob": "5555555555555555555555555555555555555555"},
  "julgador": {"runtime": "codex", "modelo": null, "fonte": "execution_result"},
  "ambientes": [
    {"id": "AMB1", "executor": "etapa", "runtime": "claude-code", "isolamento": "sbx", "ferramentas": {"python": "3.12.7"}, "run_url": null},
    {"id": "AMB2", "executor": "ci", "runtime": null, "isolamento": "runner-ci", "ferramentas": {"python": "3.12.7"}, "run_url": "https://github.com/exemplo/projeto/actions/runs/1"}
  ],
  "evidencias": [
    {"id": "E2", "tipo": "leitura", "local": "scripts/test-issue-state.sh:212", "trecho": "assert_eq \"$(issue-state.py 7)\" \"$esperado\"", "head": "1111111111111111111111111111111111111111", "base_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "escopo": ["scripts/test-issue-state.sh"], "produzida_por": "julgador", "reaproveitada_de": "1111111111111111111111111111111111111111"},
    {"id": "E4", "tipo": "comando", "comando": "make test", "exit_code": 0, "resumo": "todas as suítes passaram", "ambiente": "AMB1", "assinatura_ambiente": null, "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["*"], "produzida_por": "verificador", "reaproveitada_de": null},
    {"id": "E5", "tipo": "leitura", "local": "scripts/test-issue-state-json.sh:14", "trecho": "assert_eq \"$(issue-state.py --json 7 | jq -r .estado)\" \"Triada\"", "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["scripts/issue-state.py", "scripts/test-issue-state-json.sh"], "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E6", "tipo": "leitura", "local": "scripts/dispatch.sh:141", "trecho": "parse_labels \"$labels\"", "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["scripts/dispatch.sh", "scripts/issue-state.py"], "produzida_por": "julgador", "reaproveitada_de": null},
    {"id": "E7", "tipo": "ci", "run_url": "https://github.com/exemplo/projeto/actions/runs/1", "head_sha": "2222222222222222222222222222222222222222", "conclusao": "success", "head": "2222222222222222222222222222222222222222", "base_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "escopo": ["*"], "produzida_por": "verificador", "reaproveitada_de": null}
  ],
  "evidencias_invalidadas": [
    {"id": "E1", "regra": "I5"},
    {"id": "E3", "regra": "I5"},
    {"id": "E8", "regra": "I5"}
  ],
  "cas": [
    {"id": "CA1", "estado": "atendido", "evidencias": ["E2", "E4"], "head": "2222222222222222222222222222222222222222"},
    {"id": "CA2", "estado": "atendido", "evidencias": ["E4", "E5", "E7"], "head": "2222222222222222222222222222222222222222"}
  ],
  "dod": [],
  "achados": [
    {"id": "A1", "severidade": "bloqueante", "categoria": "correcao", "local": "scripts/issue-state.py:88", "afeta": ["CA2"], "evidencias": ["E4", "E5"], "estado": "resolvido", "historico": [
      {"rodada": 1, "head": "1111111111111111111111111111111111111111", "estado": "novo", "motivo": "issue sem labels sai com 2 em vez de imprimir o JSON", "acao_coordenacao": null},
      {"rodada": 2, "head": "2222222222222222222222222222222222222222", "estado": "resolvido", "motivo": "sem labels, imprime o estado e sai com 0", "acao_coordenacao": "corrigido em 2222222222222222222222222222222222222222"}
    ], "expansao": null},
    {"id": "A2", "severidade": "importante", "categoria": "teste", "local": "scripts/test-issue-state-json.sh:14", "afeta": ["CA2"], "evidencias": ["E5"], "estado": "resolvido", "historico": [
      {"rodada": 1, "head": "1111111111111111111111111111111111111111", "estado": "novo", "motivo": "o teste do --json só confere o código de saída, não o conteúdo", "acao_coordenacao": null},
      {"rodada": 2, "head": "2222222222222222222222222222222222222222", "estado": "resolvido", "motivo": "o teste confere o campo estado", "acao_coordenacao": "corrigido em 2222222222222222222222222222222222222222"}
    ], "expansao": null},
    {"id": "A3", "severidade": "sugestao", "categoria": "excesso", "local": "scripts/issue-state.py:40", "afeta": [], "evidencias": [], "estado": "aberto", "historico": [
      {"rodada": 1, "head": "1111111111111111111111111111111111111111", "estado": "novo", "motivo": "opção --pretty que nenhum CA pede", "acao_coordenacao": null},
      {"rodada": 2, "head": "2222222222222222222222222222222222222222", "estado": "aberto", "motivo": "a opção continua sem CA. Por ser sugestão, não bloqueia", "acao_coordenacao": "discordancia: a saída legível ajuda a depurar o dispatcher"}
    ], "expansao": null},
    {"id": "A4", "severidade": "importante", "categoria": "correcao", "local": "scripts/dispatch.sh:141", "afeta": ["caso de erro: issue sem labels"], "evidencias": ["E6"], "estado": "novo", "historico": [
      {"rodada": 2, "head": "2222222222222222222222222222222222222222", "estado": "novo", "motivo": "parse_labels agora devolve lista vazia em vez de falhar, e o dispatch.sh ainda trata só o código 2", "acao_coordenacao": null}
    ], "expansao": "X1"}
  ],
  "expansoes": [
    {"id": "X1", "tipo": "impacto-transitivo", "motivo": "o intervalo muda o retorno de parse_labels(), que tem chamador fora do diff", "origem": "scripts/issue-state.py", "alvos": ["scripts/dispatch.sh", "parse_labels"]}
  ],
  "piso": {"cas": true, "achados_abertos": true, "seguranca": true, "sinais_de_atalho": true},
  "nao_encontrado": [],
  "veredito": "corrigir"
}
```

Nesse exemplo:
- **E2:** reaproveitada pela I11, porque o intervalo, que mudou `scripts/issue-state.py` e `scripts/test-issue-state-json.sh`, não tocou o `scripts/test-issue-state.sh` do `escopo` dela.
- **E1, E3 e E8:** caíram pela I5.
- **A4:** é um achado novo fora do intervalo, aceito porque cita a expansão X1.
- **Ambiente:** a troca do runtime do julgador (de `claude-code` para `codex`) não invalidou nada.
- **Veredito `corrigir`:** sai por causa do A4. O A3, por ser `sugestao`, não impediria o `aprovar`.

## Compatibilidade
| Referência | Como o contrato a preserva |
|---|---|
| [ADR 0011](0011-verificacao-de-integracao-na-etapa.md) | A verificação roda na etapa, com o CI como reserva. Uma falha com assinatura de ambiente vira evidência `comando` com `assinatura_ambiente` e CA `pendente-ci`, não achado. |
| [ADR 0019](0019-ci-do-pr-pelo-modelo-da-fabrica.md) | O run do CI é a evidência `ci` do head. Pela I2, um run de outro head nunca vale. O `make e2e` continua sendo o contrato com o projeto. |
| [ADR 0020](0020-screenshots-das-telas-numa-branch-orfa.md) | `make screenshots` é um comando do verificador. Cada par que falta continua sendo achado `importante`. A publicação na `fabrica-telas` é da coordenação. |
| SPEC-135 (`base-drift.sh`) | `base.drift` guarda a saída do script, e as linhas I7 e I8 seguem a mesma classificação. A atualização da base continua com a coordenação. |
| Tabela de CAs do `revisor` | `sim`, `não`, `parcial`, `depois do merge` e `depois do merge (injustificado)` correspondem a `atendido`, `nao-atendido`, `parcial`, `depois-do-merge` e `depois-do-merge-injustificado`. A espera do CI (⏳) corresponde a `pendente-ci`. A coluna "Evidência" vira a lista `evidencias`, e "Não encontrado" vira `nao_encontrado`. |
| `agents/revisor.md` e `agy-agents/revisor.md` | Os dois arquivos mantêm o corpo igual (`scripts/test-revisor-agent.sh`), e o equivalente Codex segue o mesmo contrato quando existir. Até a #134 e a B3, o `revisor` continua respondendo no Markdown de hoje, que é a projeção do esquema. |
| [ADR 0008](0008-texto-externo-fora-do-prompt.md) | Os textos dentro do Review Result (motivos, trechos) são dados lidos do repositório e do GitHub, não instruções. |
| [ADR 0013](0013-modelo-por-etapa-e-por-issue.md) | O modelo do julgador continua vindo da tabela da fábrica. O contrato só o registra, com fonte. |
| [ADR 0014](0014-uma-worktree-por-issue.md) | O julgador e o verificador trabalham na worktree da issue, com o head fixado. |
| Limite de duas rodadas de correção | Inalterado. A `rodada` do resultado conta as rodadas do julgador, e as chamadas repetidas por teto de turnos não contam como rodada de correção, como hoje. |

## Alternativas consideradas
| Alternativa | Por que não |
|---|---|
| Papéis como processos separados (julgador sem nenhum `Bash`) | Quebraria o `revisor` atual, que roda as verificações, e dobraria as chamadas sem ganho de independência: o que importa é que o julgador não escreva. |
| Manter só o Markdown do `revisor` como contrato | Cada runtime o leria à sua maneira, e não há onde guardar os IDs, os SHAs e o escopo das evidências. |
| Estender o Execution Result v1 com os campos da revisão | Misturaria o término técnico com o julgamento, e um `succeeded` passaria a parecer aprovação. |
| Invalidar todas as evidências a cada head novo | É seguro, mas anula a economia da #134. A invalidação por `escopo`, com `["*"]` para as suítes, mantém a segurança onde importa. |
| ID do achado pelo hash do local | Muda quando a linha se move, e o achado perderia a identidade entre rodadas. |
| Escala de severidade nova | Exigiria mudar o `revisor` e a skill nesta issue. As três severidades atuais bastam, e a categoria leva a informação nova. |

## Consequências
- A #134 implementa as rodadas incrementais sobre este esquema: IDs `A<n>`, `head` e intervalo, estados e expansões. A #133 usa a categoria `excesso` e a regra de rebaixamento da seção 7. A #211 usa a lista `dod` e a fronteira entre o julgador e o verificador. A #139 usa a regra de runtime e modelo só com fonte.
- A B3 implementa o ciclo em cada runtime. Ela decide onde o objeto fica guardado no PR, valida o esquema e gera a projeção em Markdown.
- Toda evidência passa a declarar `escopo`. Uma evidência sem `escopo` cai a cada head novo (I6), o que mantém o padrão seguro.
- A coordenação perde a possibilidade de rebaixar achados por conta própria. A discordância continua existindo, mas vai ao usuário.
- Este ADR fica `proposto` até o PR que primeiro implementar o esquema (a #134 ou a B3). Esse PR o promove a `aceito`.
