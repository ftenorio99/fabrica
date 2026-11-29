# SPEC-262: feat: revisor emite o Review Result v1 em rodadas completas (#134, parte 2)

**Issue:** #262 · **PRD:** nenhuma funcionalidade direta (apoia F5 e a medição da F9) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G, em quatro etapas internas (262.1–262.4)
**Status:** rascunho · **Atualizada em:** 2026-11-29

## Contexto
A #134 (PR #264, `1bcd977`) entregou o núcleo determinístico do Review Result v1, no `scripts/review-result.py`: validação, classificação, invalidação, persistência, recuperação, confidencialidade, registro mínimo de recusas, contagem de correções, projeção e estatísticas. O `gate` ficou preparatório, experimental e sem autoridade operacional (D15).

A conclusão dele foi transferida para esta issue com os requisitos obrigatórios A–G ([comentário de 2026-11-29](https://github.com/ftenorio99/fabrica/issues/262#issuecomment-7259947618)), junto com o CA8 e a parte do gate do CA9 da SPEC-134. O ADR 0024 (contrato) e o ADR 0027 (persistência) continuam `proposto`.

O usuário pediu em 2026-11-29 a divisão interna em quatro etapas e:
- no máximo dois ciclos de correção;
- nenhuma avaliação autenticada sem autorização específica;
- nenhuma mudança nos arquivos da #253 (métricas e consumo).

### Diagnóstico do comportamento atual (`main` `1bcd977`)
| # | Achado | Onde | Requisito |
|---|---|---|---|
| G1 | **Rodada superada aceita.** O `gate` só exige `env.rodada == entrada.rodada`, e a continuidade só recusa rodada acima da maior mais 1. **Reproduzido nesta spec:** com R1 válida, R2 válida que aprova e R3 `julgamento-invalido`, o gate da R2 dá `{"pronto_revisao": true, "bloqueios": []}`. | `review-result.py:1658`, `:1338` | A |
| G2 | **Tentativa superada aceita.** Com R2 t1 válida que aprova e R2 t2 `julgamento-invalido`, o gate da R2 t1 dá `pronto_revisao: true` (reproduzido). Com o envelope já no histórico, dois válidos diferentes na mesma rodada também não bloqueiam, porque a ambiguidade só é conferida para o envelope de fora. | `:1669–1681` | A, F |
| G3 | **Histórico não verificado.** O `--historico <pasta>` é lido arquivo a arquivo. Não há manifesto, tip nem hash, então uma pasta da qual se apagou a última tentativa passa. O envelope julgado pode estar fora do histórico. | `carregar_historico`, `:1389` | B, C |
| G4 | **Identidade incompleta.** O gate não confere `serie`, `tentativa`, a igualdade entre o `review_input` atual e o `entrada` do envelope, nem se a execução do envelope é a mesma da entrada: basta as duas dizerem `succeeded`. | `:1683–1698` | B |
| G5 | **Classificação ignorada.** O `validate` e o `gate` não conferem `reaproveitada_de`, `evidencias_invalidadas` e `evidencias_nao_reutilizadas` contra o `classify`, nem o `modo`. | `:828`, `:1651` | D |
| G6 | **Códigos abertos.** Os rótulos viram códigos pelo valor da entrada (`for lb in entrada["labels"]`), e não há catálogo publicado. `rodada` não está na lista do CA8. Faltam `precisa-info` e a ausência de `spec-aprovada`. | `:1760` | E |
| G7 | **Motivo da rodada.** O gate não confere o `motivo_rodada` contra os fatos (só o `classify` confere). | `:1528–1541` | F |
| G8 | **Execução sem fonte.** Nenhum harness produz a identidade da execução do subagente `revisor`. Com o gate ligado, todo resultado bloquearia por `execucao-nao-confirmada`. | SPEC-134, "Riscos" | B, G |
| G9 | **Sem consumidor.** O `revisor` responde em Markdown livre, os achados não têm ID entre rodadas, e o `revisar` aplica `pronto-revisao` pela regra em texto. | `agents/revisor.md`, `skills/revisar/SKILL.md` | — |
| G10 | **Contagem contra a regra atual.** O CA9 da SPEC-134 conta toda transição de head com commit que não é merge, mas o passo 2 do `revisar` diz que os ajustes pedidos no PR "não contam como rodada de revisão". | `:1484`, `revisar` passo 2 | — |
| G11 | **Repositório público.** A fábrica é pública (`gh api repos/ftenorio99/fabrica --jq .visibility`). A política fechada recusa a publicação, e a projeção de achados `seguranca` num PR público expõe o que o ADR 0027 restringe na `fabrica-revisoes`. | ADR 0027 | — |
| G12 | **Base com sobreposição.** O `revisar` aplica `pronto-revisao` depois do merge da base sem novo julgamento. O ADR 0024 (seção 5) exige julgar o head novo. | `revisar` passo 6 | G |

## Objetivo
O `/fabrica:revisar` passa a operar sobre o Review Result v1 em rodadas completas, com achados de ID estável entre sessões e um `gate` determinístico que cumpre A–G. O gate só ganha efeito operacional, sempre em concordância com a regra atual, depois da comprovação da 262.4 e de uma autorização explícita do usuário.

## Comportamento esperado
### Papéis e componentes
| Papel (ADR 0024, seção 1) | Componente | Faz | Não faz |
|---|---|---|---|
| Julgador | subagente `revisor` (`agents/revisor.md`, `agy-agents/revisor.md`) | Emite o Review Result v1 e o Markdown de hoje, num contexto novo a cada rodada | Escrever `review_input`, `validade`, `gate`, `conta_como_correcao` ou `medicao`; alterar o candidato |
| Verificador | o mesmo `revisor` (acúmulo permitido, garantia `regra`) | Roda `make lint`, `make test` e `make e2e`; o CI chega pelo `ci-wait.sh` | Julgar |
| Coordenador | `skills/revisar/SKILL.md`, mais os scripts `review-input.py` e `review-execution.py` (novos) | Monta o `review_input` de fontes determinísticas, reserva a tentativa, chama o julgador, extrai o bruto do artefato nativo, aciona a persistência e o gate e decide a ação | Fabricar ou editar o `review_input`, o bruto, a identidade da execução ou a evidência; mudar severidade, estado ou veredito |
| Persistência | `review-result.py store` | Custódia, registro, publicação autorizada, reserva, snapshot verificado | Decidir |
| Gate | `review-result.py gate` | Recalcula e autoriza, com códigos fixos | Chamar `gh` ou rede; confiar no gravado |
| Publicação | `revisar` (com o `render`) | Projeção no PR, ponteiro no comentário `fabrica:revisar`, labels pelo modo | Publicar bruto; publicar sem a política |

O modelo que conduz a skill nunca copia o bruto nem o `review_input` à mão. Os dois passam de script para script por arquivo ([ADR 0008](../docs/adr/0008-texto-externo-fora-do-prompt.md)).

### Modos do gate
O modo é um valor fixo do plugin, em `skills/revisar/modo-gate.txt`. Ele só muda por PR, e nenhum projeto o liga antes da hora.

| Modo | Efeito | Quando |
|---|---|---|
| `desligado` | O fluxo de hoje; o núcleo não é chamado | Rollback |
| `sombra` | Calcula, guarda e projeta. O resultado do gate vai ao comentário `fabrica:revisar` como informativo. A label continua sendo decidida pela regra atual, e as divergências entre o gate e a regra são registradas | Depois da 262.3 (valor do PR desta issue até a ativação) |
| `concordancia` | `pronto-revisao` só quando o gate e a regra atual concordam. O gate só restringe e nunca autoriza sozinho. Discordância: sem label, com `escalonado` e os códigos no comentário | Só no commit de ativação da 262.4 |

### Fluxo de uma rodada (262.3), em `sombra` e `concordancia`
1. **Pré-condição:** a árvore está limpa e o head foi fixado. Rode `store snapshot`, que devolve o histórico verificado. `inacessivel`, `corrompido`, `reescrito`, `ambiguo`, `lacuna` ou `pendente` param a etapa sem julgar: `escalonado` e comentário `fabrica:revisar` com o estado. `ausente` é a primeira rodada.
2. **`review-input.py build`:** monta o `review_input` da rodada pelas fontes da tabela "Fontes do `review_input`". A rodada e a tentativa vêm do snapshot, e o `nonce` é aleatório, gerado pelo script.
3. **`store reserve`:** grava a reserva (rodada, tentativa, head, nonce e fonte de execução esperada) antes de lançar o julgador.
4. **Julgador:** chamado como hoje, com o `review_input`, o Review Result anterior válido (só leitura, para manter os IDs) e o `nonce` no prompt. A rodada é sempre `completa`.
5. **`review-execution.py extract`:** lê o artefato nativo da execução e devolve a identidade (`fonte`, `id`, `status`, `runtime_observado`, `modelo_observado`) e o bruto, que é a última mensagem do subagente. A execução precisa ser única para aquele `nonce`.
6. **`store put`:** valida, sanitiza, guarda e fecha a reserva. A publicação remota só acontece com a política (tabela "Política de publicação").
7. **`gate`:** sobre o snapshot novo, com o `review_input` atualizado só nos campos de observação fresca (CI, base, pedidos e labels).
8. **Ação:** pela tabela "Ação da coordenação" e pelo modo. Logo antes de aplicar a label, a coordenação relê o head do PR, as labels e os pedidos. Se algo mudou, volta ao passo 7 com a entrada nova (P8).
9. **Publicação:** o `render` vai no comentário `fabrica:revisar`, seguido de `**Review Result:** <caminho> (sha256 <hash>, <local|publicado>)` e, em `sombra`, da linha `**Gate (sombra):** pronto | <códigos>`.

### Ação da coordenação
| Situação | Ação | Conta como correção |
|---|---|---|
| `store put` 0, estado `valido` | Segue para o gate | pelos fatos (CA9 da SPEC-134), por ciclo (D4) |
| `julgamento-invalido`, `malformado`, `versao-desconhecida` (1ª vez seguida na rodada) | Repete na mesma rodada, com as mesmas entradas e uma tentativa nova | não |
| Inválido pela 2ª vez seguida na mesma rodada | `escalonado`, sem `pronto-revisao` (ADR 0024, seção 9) | não |
| `parcial` 1ª vez / 2ª vez | Repete / rascunho e `escalonado` (regra atual) | não |
| `store put` 5 com `registrado: true` (segredo) | Registro mínimo guardado; `escalonado`, sem repetir (o segredo repetiria) | entra nas transições |
| `store put` 5 sem registro, 3, 6, 7, 8, 10 ou 11 | A reserva continua aberta; `escalonado` e comentário com o código. Nenhuma rodada nova até a reconciliação (D14) | — |
| Gate com `limite-correcoes` e `escalonar: true` | `escalonado` e lição `achado-pendente`, sem terceira correção | — |
| Reserva aberta encontrada no snapshot (`pendente`) | Para; só o usuário reconcilia, com `store reconcile` (D6) | a reconciliação entra nas transições |

### Fontes do `review_input`
Esta tabela completa a da SPEC-134. Todo campo sem fonte fica `null`, e o gate bloqueia. Nenhum valor é inferido do texto da sessão.

| Campo | Fonte determinística |
|---|---|
| `projeto` | `gh api repos/{dono}/{repo}` (`full_name`, `id`) |
| `issue`, `serie`, `pr` | argumento; `git -C <wt> rev-parse --abbrev-ref HEAD`; `gh pr view --json number,headRefOid` (`null` sem PR) |
| `rodada`, `tentativa` | `store snapshot`: a maior rodada, ou a seguinte, e a tentativa alocada |
| `head`, `head_anterior`, `arvore` | `git rev-parse`, `git status --porcelain=v1 --untracked-files=all` antes e depois |
| `base` | `git fetch origin`, `git merge-base`, saída literal do `base-drift.sh local` |
| `spec`, `spec_aprovada` | Blob da spec no head. A aprovada é o blob registrado no último comentário `fabrica:spec` ou no histórico "aprovação humana" da spec, conferido contra a label `spec-aprovada` |
| `cas_esperados` | Tabela de CAs da spec aprovada (blob aprovado) |
| `execucao` | `review-execution.py`. Antes do julgamento fica `null`, e o `store put` recebe a identidade extraída |
| `ambiente_atual` | `setup-isolation.sh --check`, versões declaradas no `Makefile` e entradas ignoradas da política |
| `ci` | Workflows com `pull_request` na árvore do head e a saída do `ci-wait.sh` (código e linhas `falhou:`) |
| `pedidos_pendentes` | A coleta do passo 2 do `revisar` (âncora e referência), por script |
| `labels` | `gh issue view --json labels`, filtrado para o conjunto fechado `escalonado`, `acao-externa`, `precisa-info`, `spec-aprovada` |
| `ciclo` (novo, D4) | ID do último comentário de pedido do usuário no PR tratado, ou `0` |
| `motivo_rodada` | Coordenação, conferido contra os fatos pelo gate (`entrada-incoerente`) |
| `politica_publicacao` | `.fabrica/revisoes.json` lido de `origin/main`, com a visibilidade de `gh api repos/{dono}/{repo} --jq .visibility` |

### Identidade da execução por harness (262.2)
| Harness | Fonte nativa proposta | Estado |
|---|---|---|
| Claude Code | Transcrição do subagente da sessão atual (`~/.claude/projects/<projeto>/<sessão>/subagents/agent-<id>.jsonl`): `agentId`, primeira mensagem com o `nonce`, última mensagem do assistente, `message.model` e fim sem teto. O leitor é próprio e não reaproveita o `scripts/stage-usage.py` (da #253) | formato observado nesta spec, não documentado como contrato estável: a 262.2 fixa as fixtures e falha fechada se o formato mudar |
| OpenCode | Registro da sessão do subagente `fabrica/revisor` no armazenamento local do OpenCode | não verificada; a 262.2 confirma, ou a fonte fica indisponível |
| Antigravity | Artefato do `invoke_subagent` | não verificada; mesma regra |
| Codex | Fora: o executor continua bloqueado | — |

Sem fonte comprovada, `review-execution.py` devolve `status: null`, e o gate dá `execucao-nao-confirmada`. A ativação é global: enquanto um dos três harnesses não tiver a fonte comprovada por fixture, não há `concordancia` (D3).

### Política de publicação
| Situação | Registro sanitizado | `fabrica-revisoes` | Projeção no PR |
|---|---|---|---|
| Sem `.fabrica/revisoes.json` em `origin/main` | local | não | completa, salvo `seguranca` em repositório não privado |
| Política com `publicar: true` e visibilidade `private` | local | sim, só para o `origin` do próprio repositório | completa |
| Visibilidade `public`, `internal` ou desconhecida | local | não (saída 11) | texto livre de `seguranca` como `<restrito>` (D7) |

A recomendação de proteger a `fabrica-revisoes` contra force push vai para o guia.

## Telas
nenhuma (Interface: não)

## Critérios de aceite
Salvo indicação, a verificação é unitária, em `bash scripts/test-review-result.sh` (que chama `scripts/test-review-gate-properties.py`) ou nos testes novos citados. A coluna "Req." liga cada CA aos requisitos A–G.

| ID | Req. | Critério | Verificação |
|---|---|---|---|
| **262.1 — Conclusão do gate** | | | |
| CA1 | A | **Rodada superada.** O histórico tem R1 válida e R2 válida com `veredito: aprovar`, seguidas de uma R3 em cada estado não válido (`julgamento-invalido`, `parcial`, `malformado`, `versao-desconhecida`, `recusado-confidencialidade`) ou válida. O `gate` com o envelope e a entrada da R2 dá `pronto_revisao: false`, com `rodada-superada`. O caso de G1 fica no teste como regressão: hoje ele dá `true`. | unitário |
| CA2 | A | **Tentativa superada.** Com R2 t1 válida que aprova e uma R2 t2 posterior em qualquer estado, o gate da R2 t1 dá `tentativa-superada`. Uma t2 válida com conteúdo igual ao da t1 não cria tentativa (idempotência); com conteúdo diferente, dá `historico-ambiguo`, também com o envelope já no histórico (G2). Só a última tentativa (maior `(rodada, tentativa)`) do histórico verificado pode ser autorizada. | unitário |
| CA3 | A, F | **Sem restauração (P4).** Para toda série de até 3 tentativas, com 6 estados e 2 heads (1.728 séries, enumeração exaustiva), e para 10.000 séries aleatórias de até 6 tentativas (semente fixa, registrada na saída do teste): acrescentar ao histórico qualquer tentativa posterior ao envelope nunca leva o gate de `false` para `true`, e nenhum envelope que não seja o último dá `true`. | unitário (propriedade) |
| CA4 | B, C | **Histórico verificado.** O gate lê o histórico só por um snapshot do `store snapshot`: pasta mais `manifesto.json`, com `estado`, `tip` e o SHA-256 de cada arquivo. Os bloqueios são:<br>- `historico-nao-verificado`: pasta sem manifesto;<br>- `historico-corrompido`: manifesto divergente, ou arquivo a mais ou a menos;<br>- `historico-inacessivel`, `historico-reescrito`, `historico-ambiguo` e `historico-lacuna`: estados do store;<br>- `tentativa-pendente`: reserva aberta;<br>- `resultado-nao-registrado`: envelope fora do snapshot.<br>Uma pasta da qual se apagou a última tentativa dá `historico-corrompido`. | unitário |
| CA5 | B | **Identidade e continuidade.** O gate confere o envelope, o `entrada` dele e o `review_input` atual. Uma fixture por campo, cada uma com exatamente o código esperado:<br>- `projeto` (`repo` ou `repo_id`), `issue`, `serie`, `pr` (não nulo e diferente), `head`, `base` (`ref` ou `merge_base`), `rodada`, `tentativa`;<br>- `entrada-divergente:<campo>` para `cas_esperados`, `execucao`, `arvore`, `ambiente_atual`, `dod_blob`, `motivo_rodada` e `ciclo`.<br>Podem mudar entre o julgamento e o gate, por serem observação fresca, só `base.sha`, `base.drift`, `ci`, `verificacoes_usuario`, `pedidos_pendentes`, `labels` e `politica_publicacao`. | unitário |
| CA6 | B | **Spec.** Os bloqueios são:<br>- `spec-nao-aprovada`: falta `spec-aprovada` em `labels`;<br>- `spec-indeterminada`: aprovada sem fonte;<br>- `spec-diverge`: blob julgado, aprovado e atual não iguais, inclusive a spec editada depois da aprovação;<br>- `cas-incompletos`.<br>Uma fixture por código. | unitário |
| CA7 | D | **Evidência coerente com a classificação.** O `validate --classificacao <saída do classify>` e o gate recalculam o `classify` da tentativa (entrada histórica e anterior daquele momento). São `classificacao` no `validate` (a tentativa vira `julgamento-invalido`) e `evidencia-incompativel` no gate:<br>- evidência com `reaproveitada_de` numa rodada `completa`;<br>- `evidencias_invalidadas` com IDs ou regras diferentes das `invalidada` do `classify`;<br>- `evidencias_nao_reutilizadas` com IDs ou motivos diferentes;<br>- CA ou achado que cita como prova atual uma evidência anterior não reutilizável.<br>`resultado.modo` diferente de `completa` dá `modo-nao-suportado`: a incremental é da #263. | unitário |
| CA8 | E | **Catálogo fechado.** `review-result.py gate --catalogo` imprime a lista versionada da seção "Catálogo de bloqueios", igual ao golden `scripts/fixtures/review-result/gate-catalogo.json`.<br>- Todo código emitido em qualquer caso de teste está no catálogo.<br>- Todo código do catálogo tem uma fixture que o produz sozinho, ou com os códigos que ele implica pela tabela de implicação.<br>- Os únicos parametrizados são `entrada-incompleta:<campo>` e `entrada-divergente:<campo>`, com campos das listas fixas.<br>- Nenhum código sai do texto da entrada: um rótulo fora do conjunto fechado é erro de esquema (`tipo`). | unitário |
| CA9 | F | **Invariantes como conjunto.** Para as propriedades P1–P8 da "Matriz de invariantes":<br>- P1, pronto ⟺ sem bloqueio;<br>- P2, fechamento;<br>- P3, determinismo byte a byte em duas execuções;<br>- P5, alterar `estado`, `validade`, `gate`, `conta_como_correcao`, `medicao` ou `pronto_revisao` gravados não muda a saída, salvo pelo `resultado-invalido` do recálculo;<br>- P6, composição: para cada par de condições impeditivas da matriz (todas as combinações de duas), os bloqueios contêm a união dos códigos de cada uma;<br>- P7, `gate` sai com 0 sempre que avalia e com 2 só por uso. O erro de leitura vira código, nunca exceção.<br>P4 está no CA3, e P8 no CA20. | unitário (propriedade e combinatório) |
| CA10 | F | **Fluxo e orçamento no gate.**<br>- `precisa-info`, `escalonado` e `acao-externa` em `labels` dão o código de mesmo nome;<br>- `entrada-incoerente`: `motivo_rodada` contra os fatos, recalculado pela regra do `classify`;<br>- `limite-correcoes` com `escalonar: true`: duas correções consumidas no ciclo atual (D4) e achado `bloqueante` ou `importante` aberto;<br>- `entrada-incompleta:<campo>` para `base.drift`, `pedidos_pendentes`, `ciclo` e `labels` nulos.<br>Os códigos de CI, base, piso e DoD do CA8 da SPEC-134 continuam iguais. | unitário |
| **262.2 — Coordenação** | | | |
| CA11 | B | **`review_input` por fontes determinísticas.** `scripts/review-input.py build` monta cada campo pela tabela "Fontes do `review_input`", com `FABRICA_GH_BIN` falso, um repositório temporário e as saídas gravadas do `base-drift.sh` e do `ci-wait.sh`. Uma fonte que falha deixa o campo `null`, e o gate bloqueia pelo código correspondente: nunca há valor adivinhado. A política vem de `origin/main`: uma política na branch do PR é ignorada. | `bash scripts/test-review-input.sh` |
| CA12 | B, G | **Identidade da execução (Claude Code).** `scripts/review-execution.py extract --harness claude-code --nonce <n>` lê a transcrição do subagente da sessão (`CLAUDE_CODE_SESSION_ID`) e devolve `{fonte: "claude-code-subagente", id, status, runtime_observado, modelo_observado}` e o bruto. Fixtures:<br>- ok: `succeeded`;<br>- sem transcrição, ou sem o `nonce`: `status: null`;<br>- dois subagentes com o mesmo `nonce`: `null`;<br>- teto de turnos: `parcial`;<br>- transcrição truncada ou formato desconhecido: `null`.<br>O bruto é a última mensagem da transcrição, nunca um texto repassado pelo modelo. O `modelo_configurado` vem do `stage-model.sh`, e o `observado` só da transcrição. | `bash scripts/test-review-execution.sh` |
| CA13 | B, G | **OpenCode e Antigravity.** A mesma interface tem fixtures da fonte nativa de cada um. Sem fonte comprovada, `status: null`, e o gate dá `execucao-nao-confirmada`. A conclusão (comprovada ou indisponível) fica registrada por harness na matriz de conformidade (CA25). | `bash scripts/test-review-execution.sh` |
| CA14 | C | **Reserva antes do lançamento (D14).** `store reserve` grava, com escrita exclusiva, a reserva da tentativa (rodada, tentativa, head, `nonce`, fonte esperada). O `store put` com o mesmo `nonce` a fecha. Com uma reserva aberta, `store snapshot` e `store latest` devolvem `pendente` (saída 12, nova), e o gate dá `tentativa-pendente`. Uma segunda reserva com a mesma rodada e tentativa sai com 3. A reserva segue a mesma política de publicação dos envelopes, porque só tem identidades. | unitário |
| CA15 | C | **Reconciliação só humana.** `store reconcile --nonce <n> --motivo <texto>` fecha a reserva como o registro `abandonada`, que tem só as identidades e entra nas transições da contagem (conservador). Nenhuma skill ou agente chama `reconcile`: o `test-skill-frontmatter.sh`, ou um teste equivalente, confere que o texto das skills e do `revisor` não o cita como passo do agente. O guia mostra o comando que o usuário roda com `!`. | unitário e inspeção por teste |
| CA16 | C | **Falha de persistência.** Para cada saída do `store put` (0, 3, 5 com e sem registro, 6, 7, 8, 10 e 11), injetada pelo `_falha_injetada` existente, a decisão da coordenação segue a tabela "Ação da coordenação". O teste chama a função de decisão do `review-input.py decide`, que é determinística, e confere que nenhum caminho de falha leva a uma rodada nova nem a `pronto-revisao`. | `bash scripts/test-review-input.sh` |
| CA17 | — | **Contagem e limites.**<br>- A rodada que só traz o CI pendente sobre o mesmo head e a mesma spec não conta (pendência 3 do PR #261), nem a criada só por merge limpo da base;<br>- duas invalidezes seguidas na rodada escalam;<br>- o `ciclo` reinicia a contagem só quando aumenta, com o ID de um comentário do usuário posterior à âncora (D4). Um `ciclo` que diminui, ou que não corresponde a um comentário do usuário, dá `entrada-incoerente`. | unitário |
| CA18 | — | **Confidencialidade.**<br>- Sem política, ou com visibilidade diferente de `private`, nada vai para a `fabrica-revisoes`: o teste roda com um `origin` bare local e confere que a branch não é criada;<br>- o bruto nunca sai da custódia;<br>- o `render --restringir-seguranca` substitui por `<restrito>` o texto livre dos achados `seguranca` e os trechos que eles citam, e o `revisar` o usa quando a visibilidade não é `private` (D7);<br>- o `store put` remoto aceita `https` só para o `origin` cujo endereço é `github.com/<projeto.repo>`, empurra só `refs/heads/fabrica-revisoes` e confere o destino depois (D5). | unitário |
| **262.3 — Integração operacional** | | | |
| CA19 | — | **Julgador.** O `revisor` devolve um bloco `` ```json `` com `"kind": "review_result"` e o Markdown de hoje.<br>- `agents/revisor.md` e `agy-agents/revisor.md` mantêm o corpo igual;<br>- o `test-revisor-agent.sh` confere o bloco, os campos da coordenação como `null` e a instrução de manter os IDs do anterior;<br>- o julgador recebe o anterior válido só como leitura e continua sem `Write` nem `Edit`. | `bash scripts/test-revisor-agent.sh` |
| CA20 | — | **Skill `revisar` por modo.** A skill segue o "Fluxo de uma rodada" e a "Ação da coordenação":<br>- em `sombra`, a label segue a regra atual, e o comentário traz o gate como informativo;<br>- em `concordancia`, `pronto-revisao` só com o gate sem bloqueio e a regra atual satisfeita;<br>- antes da label, a coordenação relê o head, as labels e os pedidos (P8);<br>- `modo-gate.txt` só aceita `desligado`, `sombra` ou `concordancia`;<br>- a skill não chama o `review-result.py` em `desligado`. | `bash scripts/test-revisar-coordenacao.sh` (texto da skill e valores do modo) e manual: `claude --plugin-dir <clone>` na branch, numa issue e num PR de teste deste repositório, fechados no fim com o comentário de que eram teste |
| CA21 | — | **Segunda rodada completa.** Na rodada 2, cada achado da rodada 1 aparece com o mesmo ID e o estado atual (o `validate` já recusa `achado-sumiu` e `achado-id-alterado`). O corpo do PR mostra os achados com ID, estado e SHA, pela projeção do `render`. | unitário (fixture de duas rodadas) e o mesmo manual do CA20 |
| CA22 | — | **Ponteiro e estados.** O comentário `fabrica:revisar` traz a linha `**Review Result:** <caminho> (sha256 <hash>, local|publicado)`. O `skills/status/estados.md` a descreve e diz que ela não muda o estado da issue. Nenhuma label nova. | `bash scripts/test-regras-etapas.sh` ou inspeção por teste novo |
| CA23 | G | **Base com sobreposição em `concordancia`.** Depois do merge da base, a coordenação faz uma nova rodada completa sobre o head do merge, que não conta como correção (fatos do CA9 da SPEC-134). Em `sombra`, a regra atual vale, e a divergência fica registrada. | unitário (decisão da coordenação) |
| CA24 | — | **Codex e documentação.**<br>- `codex/build-plugin.py` regera o plugin com os arquivos novos, e `python3 codex/test-codex.py` passa sem o executor real, que continua bloqueado;<br>- `docs/guias/revisar-pr.md` e o guia novo `docs/guias/review-result.md` (modos, política, reconciliação, proteção da branch) estão atualizados;<br>- o `AGENTS.md` cita os scripts e testes novos;<br>- a `version` sobe para 0.69.0. | `python3 codex/test-codex.py` e inspeção do diff |
| **262.4 — Conformidade e ativação** | | | |
| CA25 | G | **Matriz de conformidade com o ADR 0024.** `scripts/fixtures/review-result/conformidade.json` lista cada item normativo:<br>- do ADR 0024: seção 1 (papéis, árvore, independência), seção 2 (âncora, proveniência, spec), seção 5 (só `completa`), seções 7 e 9 e os cenários adversariais;<br>- do ADR 0027: continuidade, D14 e confidencialidade.<br>Cada item tem os testes que o provam, ou `fora: #263` ou `fora: B3`, com motivo. O `test-review-result.sh` falha com um item sem teste nem `fora`, ou com um teste citado que não existe. | unitário |
| CA26 | — | **Regressões e qualidade.**<br>- Todas as suítes `scripts/test-*.sh` do CI passam;<br>- o eval `bash scripts/test-revisor-quality.sh` acha os 3 defeitos plantados e aprova o controle limpo, e o Review Result das duas branches é `valido`. Ele só roda com autorização específica do usuário, registrada na issue. | CI do PR e manual (eval sob demanda, com autorização) |
| CA27 | G | **Ativação.** O commit que muda `modo-gate.txt` para `concordancia` só existe:<br>- depois de CA1–CA26 com evidência no PR;<br>- com a fonte de execução comprovada nos três harnesses (CA12 e CA13);<br>- com um comentário do usuário na issue autorizando a ativação, que cita o SHA avaliado.<br>Sem isso, o PR é entregue em `sombra`, e a ativação fica para um PR posterior desta mesma regra. O rollback é a volta para `sombra` ou `desligado` num commit, sem migração de dados. | manual (diff e comentário de autorização) |

**Casos adversariais não aplicáveis:** todos — a spec não tem CA verificado por `e2e`. Os casos adversariais do contrato estão nos CAs 1–5, 7, 8, 12, 14 e 18.

## Fora de escopo
- A revisão incremental, o reaproveitamento efetivo de evidências e a ativação dela (#263).
- A conformidade nativa por runtime, a garantia técnica de isolamento e o ADR 0024 a `aceito` (B3).
- O executor Codex automatizado (continua bloqueado) e as issues #258, #259 e #260.
- A #253: `scripts/stage-usage.py`, `skills/metricas/` e a linha de custo não mudam. O `stats` continua como fonte, sem consumidor novo.
- Mudar o Execution Result v1, o Usage Record v1, o limite de duas correções ou o modelo do revisor (#120).
- Limpar a `fabrica-revisoes`.
- Promover os ADRs 0024 ou 0027.

## Desenho técnico
**Arquivos e módulos:**

| Arquivo | Etapa | Mudança |
|---|---|---|
| `scripts/review-result.py` | 262.1, 262.2 | gate (catálogo, invariantes I1–I21, `--catalogo`, snapshot); `validate --classificacao`; `store snapshot`, `reserve` e `reconcile`; saída 12; contagem por ciclo; destino `https` com política; `render --restringir-seguranca` |
| `scripts/test-review-result.sh`, `scripts/test-review-gate-properties.py` (novo, chamado pelo `.sh`) | 262.1 | CAs 1–10, 14, 15, 17, 18, 21, 25. O `.py` importa o script por `importlib`, sem rede, e roda em processo |
| `scripts/fixtures/review-result/` | 262.1 | fixtures novas, `gate-catalogo.json`, `conformidade.json`, `README.md` atualizado |
| `scripts/review-input.py` e `scripts/test-review-input.sh` (novos) | 262.2 | `build` e `decide` (CA11, CA16, CA23) |
| `scripts/review-execution.py`, `scripts/test-review-execution.sh` e `scripts/fixtures/review-execution/` (novos) | 262.2 | CA12 e CA13 |
| `skills/revisar/SKILL.md`, `skills/revisar/modo-gate.txt` e `skills/revisar/coordenacao.md` (novos; o `SKILL.md` remete a eles para não crescer) | 262.3 | CA20–CA23 |
| `scripts/test-revisar-coordenacao.sh` (novo) | 262.3 | CA20 |
| `agents/revisor.md`, `agy-agents/revisor.md`, `scripts/test-revisor-agent.sh` | 262.3 | CA19 |
| `skills/status/estados.md`, `docs/guias/revisar-pr.md`, `docs/guias/review-result.md` (novo), `docs/README.md` | 262.3 | CA22 e CA24 |
| `codex/resources.json` e o plugin gerado | 262.3 | CA24, só se o build exigir os arquivos novos |
| `docs/adr/0024-…`, `docs/adr/0027-…` | 262.1–262.3 | só o "Ajuste proposto aos ADRs", aprovado com esta spec; os dois continuam `proposto` |
| `AGENTS.md`, `.claude-plugin/plugin.json` (0.69.0) | 262.3 | CA24 |

**Dados:** sem banco. Há duas novidades:
- a reserva, guardada na custódia local (`<git common dir>/fabrica/revisoes/…/reservas/`) e publicada só com a política;
- o arquivo de política do projeto, `.fabrica/revisoes.json` (`{"publicar": bool, "entradas_nao_sensiveis": [glob]}`), lido de `origin/main`.

### Catálogo de bloqueios (versão 1)
| Grupo | Códigos |
|---|---|
| Resultado e execução | `resultado-invalido`, `execucao-nao-confirmada`, `veredito`, `modo-nao-suportado` |
| Rodada e histórico | `rodada`, `tentativa`, `rodada-superada`, `tentativa-superada`, `tentativa-pendente`, `resultado-nao-registrado`, `historico-nao-verificado`, `historico-inacessivel`, `historico-corrompido`, `historico-reescrito`, `historico-ambiguo`, `historico-lacuna` |
| Identidade | `projeto`, `issue`, `serie`, `pr`, `head`, `base`, `entrada-divergente:<campo>` (`cas_esperados`, `execucao`, `arvore`, `ambiente_atual`, `dod_blob`, `motivo_rodada`, `ciclo`) |
| Spec | `spec-nao-aprovada`, `spec-indeterminada`, `spec-diverge`, `cas-incompletos` |
| Evidência | `evidencia-incompativel` |
| CI | `ci-ausente`, `ci-pendente`, `ci-vermelho`, `ci-outro-head`, `ci-indeterminado`, `sem-ci-sem-verificacao` |
| Base | `base-sobreposicao`, `base-conflito` |
| Fluxo | `piso`, `dod`, `pedido-pendente`, `escalonado`, `acao-externa`, `precisa-info`, `limite-correcoes`, `entrada-incoerente` |
| Entrada | `entrada-incompleta:<campo>` (`base.drift`, `pedidos_pendentes`, `ciclo`, `labels`) |

**Implicações fixas** (o código da esquerda sempre vem com os da direita):
- `rodada` → `resultado-invalido`;
- `resultado-nao-registrado` → `resultado-invalido`;
- `historico-*` → `resultado-invalido`.

Fora dessas implicações, cada condição dá só o próprio código.

### Matriz de invariantes
| ID | Invariante | Estado válido | Estado impeditivo | Código | Req. | CA |
|---|---|---|---|---|---|---|
| I1 | Só a última tentativa autoriza | o envelope é o maior `(rodada, tentativa)` do snapshot | há tentativa posterior em qualquer estado | `rodada-superada`, `tentativa-superada` | A | 1–3 |
| I2 | Rodada esperada | `env.rodada == entrada.rodada == max` | diferente | `rodada` | A, B | 1, 5 |
| I3 | Tentativa esperada | `env.tentativa == entrada.tentativa`, não nula | diferente ou nula | `tentativa` | B | 5 |
| I4 | Envelope registrado | o envelope está no snapshot (mesmo SHA-256) | fora | `resultado-nao-registrado` | B, C | 4 |
| I5 | Histórico íntegro | manifesto confere e `estado` é `ok` | sem manifesto, divergente, inacessível, reescrito ou ambíguo | `historico-*` | B | 4 |
| I6 | Continuidade | rodadas de 1 até a maior, sem reserva aberta | buraco ou reserva aberta | `historico-lacuna`, `tentativa-pendente` | C | 4, 14 |
| I7 | Validade recalculada | `_recalcular == valido` | qualquer outro estado | `resultado-invalido` | F | 9 |
| I8 | Execução confirmada | mesma `fonte` e `id` no envelope e na entrada, `status: succeeded`, fonte aceita | ausente, divergente ou não `succeeded` | `execucao-nao-confirmada`, `entrada-divergente:execucao` | B, G | 5, 12, 13 |
| I9 | Identidade | `projeto`, `issue`, `serie`, `pr`, `head` e `base` coerentes | divergente | código do campo | B | 5 |
| I10 | Entrada estável | campos não frescos iguais | divergente | `entrada-divergente:<campo>` | B | 5 |
| I11 | Spec aprovada | label presente, identidades julgada, aprovada e atual iguais, CAs esperados | qualquer falha | `spec-*`, `cas-incompletos` | B | 6 |
| I12 | Veredito no head | `aprovar` sobre o head atual | outro veredito ou outro head | `veredito`, `head` | F | 9 |
| I13 | Modo suportado | `completa` | `incremental` | `modo-nao-suportado` | D | 7 |
| I14 | Evidência coerente | igual ao `classify` | divergente | `evidencia-incompativel` | D | 7 |
| I15 | CI do head | verde, ou sem CI comprovado com verificação do usuário | as seis situações | `ci-*`, `sem-ci-sem-verificacao` | F | 10 |
| I16 | Base | `em-dia` ou `atras-sem-sobreposicao` | `sobreposicao` ou `conflito` | `base-*` | F | 10 |
| I17 | Portões humanos | sem pedido, sem `escalonado`, `acao-externa` ou `precisa-info` | presente | código de mesmo nome | F | 10 |
| I18 | Piso e DoD | todos atendidos | falta | `piso`, `dod` | F | 10 |
| I19 | Orçamento | menos de 2 correções no ciclo, ou sem achado grave aberto | 2 ou mais, com achado `bloqueante` ou `importante` aberto | `limite-correcoes` | F | 10, 17 |
| I20 | Motivo coerente | `motivo_rodada` e `ciclo` batem com os fatos | contradição | `entrada-incoerente` | F | 10, 17 |
| I21 | Completude | todo campo indispensável presente | `null` | `entrada-incompleta:<campo>` | F | 10 |

**Propriedades globais:**
- **P1:** `pronto_revisao` ⟺ `bloqueios == []`.
- **P2, fechamento:** `bloqueios` ⊆ catálogo.
- **P3, determinismo:** as mesmas entradas dão a mesma saída, byte a byte.
- **P4, monotonicidade:** nenhuma tentativa posterior, válida ou não, leva uma autorização anterior de `false` para `true`.
- **P5, independência do gravado:** alterar os valores gravados não muda a saída, salvo pelo `resultado-invalido` do recálculo.
- **P6, composição:** num par de condições impeditivas, os bloqueios contêm a união dos códigos de cada uma.
- **P7, falha fechada:** erro de leitura vira código; para a coordenação, saída diferente de 0 ou JSON ilegível é "não autorizado".
- **P8, sem transferência:** a label só é aplicada com `avaliado_em_head` igual ao head do PR relido logo antes da aplicação.

**Interfaces:**
- **`gate --snapshot <pasta> --resultado <envelope> --entrada <review_input> --repo <wt> [--catalogo]`:** devolve `{pronto_revisao, avaliado_em_head, rodada, tentativa, bloqueios, escalonar, correcoes_consumidas, ciclo, catalogo_versao}`. O `--historico` antigo continua para os testes da #134, mas sempre acrescenta `historico-nao-verificado`.
- **`store snapshot --custodia … --issue … --serie … [--remoto …] --saida <pasta>`:** `estado` é `ok`, `ausente`, `inacessivel`, `corrompido`, `reescrito`, `ambiguo`, `lacuna` ou `pendente`.
- **`store reserve`, `store reconcile`;** saída 12 (`pendente`).
- **`review-input.py build --issue <n> --wt <wt> [--pr <n>] --saida <arquivo>`;** `review-input.py decide --put-saida <código> --gate <arquivo> --modo <modo> --regra-atual <pronto|nao>`.
- **`review-execution.py extract --harness <h> --nonce <n> --saida-bruto <arquivo> --saida-execucao <arquivo>`.**
- **`review_input` v1 (aditivo, sem mudar a `version`):** `ciclo` (inteiro, opcional no esquema histórico e exigido pelo gate); `labels` aceita também `precisa-info` e `spec-aprovada`, e `null` quando a leitura falha; `execucao` ganha `runtime_observado`, `modelo_configurado` e `modelo_observado` como `{valor, fonte}`; `nonce`.

### Decisões
- **D1, divisão interna (recomendação da triagem):** quatro etapas numa branch e num PR, com revisão preventiva do desenho ao fim da 262.1, antes de qualquer integração. Alternativa descartada: quatro issues, que multiplicariam ciclos de spec e revisão.
- **D2, modos do gate (recomendação da triagem):** `sombra` no PR de implementação e `concordancia` só no commit de ativação, depois do CA27. Alternativa descartada: ativar no PR de implementação, o que viola o D15.
- **D3, ativação global:** um único modo para os três harnesses. A `concordancia` exige a fonte de execução comprovada em todos. A paridade é preservada: nenhum harness fica com um portão mais fraco que outro. Alternativa descartada: ativação por harness, que criaria comportamentos diferentes para o mesmo contrato.
- **D4, contagem por ciclo:** o `review_input.ciclo` é o ID do último pedido do usuário no PR tratado (fonte determinística: os comentários do PR). A contagem do CA9 da SPEC-134 vale dentro do ciclo, e o ciclo só aumenta. Os pedidos humanos continuam sem consumir o orçamento das correções automáticas, como no passo 2 do `revisar`. Alternativa descartada: só os fatos, que faria os ajustes pedidos pelo usuário consumirem o orçamento e mudaria o comportamento atual (G10).
- **D5, publicação remota real:** `https` só para o `origin` do próprio repositório, com o credential helper do `gh` passado explicitamente pelo script e o resto do git ainda sem configuração global. O push vai só para `refs/heads/fabrica-revisoes` e é conferido depois. Isso ajusta o "Destino efetivo" do ADR 0027. Alternativa descartada: liberar a configuração global do git, que reabriria hooks e redirecionamentos.
- **D6, reserva e reconciliação:** a reserva é gravada antes do lançamento e fechada pelo `put`. Uma reserva aberta bloqueia, e só o usuário a reconcilia. Isso torna detectável a tentativa que nunca chegou ao núcleo (a lacuna declarada no D14). Alternativa descartada: confiar só na disciplina da coordenação.
- **D7, projeção em repositório não privado:** o texto livre de `seguranca` vai como `<restrito>` também no PR, mesmo critério da `fabrica-revisoes`. É mais restritivo que hoje, em que o `revisor` publica tudo no PR. Alternativa descartada: manter, o que exporia vulnerabilidades ainda não corrigidas em repositório público, como a própria fábrica.
- **D8, bruto pelo artefato nativo:** o bruto e a identidade saem da transcrição do subagente, e não do texto que o modelo coordenador repassa. Isso impede a coordenação de fabricar o resultado. Alternativa descartada: o modelo grava a resposta do subagente num arquivo.
- **D9, política lida da `main` (recomendação da triagem).** Alternativa descartada: ler da branch do PR, que deixaria o próprio PR liberar a publicação.
- **D10, `review_input` aditivo na `version` 1:** não há consumidor operacional ainda, e os envelopes históricos revalidam com a própria entrada. Alternativa descartada: `version` 2, que exigiria migração sem ganho.

### Ajuste proposto aos ADRs (aplicado na implementação, depois da aprovação; os dois seguem `proposto`)
1. **ADR 0024, seção 9 (gate):** o catálogo de bloqueios versão 1 substitui a referência à lista do CA8 da SPEC-134, acrescido de I1 (só a última tentativa autoriza), P4 (sem restauração), P8 (sem transferência) e dos modos `sombra` e `concordancia`.
2. **ADR 0024, seção 2:** a fonte da identidade da execução por harness e a regra de que o bruto vem do artefato nativo (D8).
3. **ADR 0027:** o snapshot verificado, a reserva e a reconciliação (D6), o destino `https` (D5), a política em `.fabrica/revisoes.json` lida da `main` (D9), a saída 12 e a remoção da frase "Até a #262, o script só aceita um remoto local de teste".

**Fontes da documentação:**
- `gh 2.105.0`: `gh api --help` (`--jq`, `--method`) e `gh pr view --help` (`comments`, `headRefOid`, `number`).
- Formato da transcrição de subagente do Claude Code: observado num arquivo local desta máquina (`agentId`, `isSidechain`, `message`, `sessionId`), não verificado como contrato estável.
- OpenCode e Antigravity: não verificada (CA13).

**ADR:** nenhum novo; só o ajuste aos ADRs 0024 e 0027.

## Testes
- **Unitários e de propriedade (262.1):** `bash scripts/test-review-result.sh`. Ele chama `python3 scripts/test-review-gate-properties.py`, que enumera as 1.728 séries, roda as 10.000 aleatórias com semente fixa e testa todos os pares da matriz em processo, sem `git` nem rede para o núcleo da propriedade. Alvo: menos de 60 s no CI.
- **Coordenação (262.2):** `bash scripts/test-review-input.sh` e `bash scripts/test-review-execution.sh`, com o `gh` falso (`FABRICA_GH_BIN`), repositórios e `origin` bare temporários e as fixtures de transcrição.
- **Integração (262.3):** `bash scripts/test-revisor-agent.sh`, `bash scripts/test-revisar-coordenacao.sh`, `python3 codex/test-codex.py` e a verificação manual com `claude --plugin-dir` numa issue e num PR de teste.
- **Conformidade (262.4):** o `conformidade.json` conferido pelo `test-review-result.sh`. O eval `test-revisor-quality.sh` só roda com autorização.
- **Reuso:** um teste só cita como evidência uma fixture produzida no mesmo head. As fixtures da #134 continuam valendo, e as que mudam ganham o motivo no `README.md` delas.

## Checklist de revisão preventiva (ao fim da 262.1, antes de integrar)
Para revisão proporcional e sem julgamento autenticado novo, salvo autorização:
1. Cada código do catálogo tem fixture isolada, e nenhum código sai do texto da entrada.
2. CA1 e CA2 passam, e o teste de regressão de G1 falha no `1bcd977` (prova de que testa o defeito).
3. A propriedade P4 cobre todas as séries de até 3 tentativas, e a semente aleatória aparece na saída.
4. O snapshot recusa uma pasta adulterada: apagar, acrescentar ou alterar um arquivo.
5. Nenhum caminho do gate lança exceção não tratada (P7); o `--historico` antigo sempre bloqueia.
6. O `entrada-divergente` cobre todos os campos não frescos, e a lista dos frescos está fechada.
7. O `classify` recalculado no gate é o mesmo do `store`, sem segunda implementação.
8. O diff da 262.1 só toca `scripts/review-result.py`, os testes e as fixtures.
9. Nenhum arquivo da #253 está no diff (`git diff --name-only origin/main... -- scripts/stage-usage.py skills/metricas`).
10. O consumo da etapa está registrado na linha de custo do handoff.

## Passos de produção
nenhum

## Riscos e dúvidas
- **Formato da transcrição do Claude Code:** não é contrato público. Uma mudança faz o gate bloquear (fechado), sem autorizar indevidamente, e exige ajuste do leitor.
- **OpenCode e Antigravity sem fonte nativa:** pelo D3, impedem a ativação. Nesse caso, a issue termina em `sombra`, e a ativação espera a B3.
- **Dispatcher sem publicação:** o runner é descartável, e o histórico e as reservas somem no fim do job. Toda rodada no dispatcher começa sem histórico, o que é seguro e sem economia (ADR 0027).
- **Mais escalonamentos em `concordancia`:** a sobreposição da base passa a exigir julgamento (G12), e a falta de fonte bloqueia.
- **Conflitos com a #253:**
  - `AGENTS.md` e `version` (conflito textual trivial, resolvido por merge da `main`);
  - leitura dos logs de sessão do Claude Code, também feita pelo `stage-usage.py`;
  - semântica de "modelo observado" e "modelo configurado", também usada na linha de custo.

  A #262 não altera os arquivos da #253. A convergência dos dois leitores e o significado comum de `modelo_observado` devem ser registrados na #253 para coordenação.
- **Conflito com a #258:** `codex/resources.json`, que só muda se o build exigir.
- **Tamanho:** G, acima de 2 dias. As quatro etapas mantêm o desenho conferível, mas o PR é grande, e a revisão preventiva da 262.1 reduz o risco de ciclos extras.

## Histórico
- 2026-11-29: criação, a partir da triagem de 2026-11-29, dos requisitos A–G (D15) e da divisão interna pedida pelo usuário. G1 e G2 reproduzidos na `main` `1bcd977`.
