# SPEC-262: feat: revisor emite o Review Result v1 em rodadas completas (#134, parte 2)

**Issue:** #262 · **PRD:** nenhuma funcionalidade direta (apoia F5 e a medição da F9) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G, em quatro etapas internas (262.1–262.4)
**Status:** rascunho · **Atualizada em:** 2026-11-30

## Contexto
A #134 (PR #264, `1bcd977`) entregou o núcleo determinístico do Review Result v1, no `scripts/review-result.py`: validação, classificação, invalidação, persistência, recuperação, confidencialidade, registro mínimo de recusas, contagem de correções, projeção e estatísticas. O `gate` ficou preparatório, experimental e sem autoridade operacional (D15 da SPEC-134).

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
O `/fabrica:revisar` passa a operar sobre o Review Result v1 em rodadas completas, com achados de ID estável entre sessões e um `gate` determinístico que cumpre A–G. O PR desta issue entrega o gate em `sombra`, sem autoridade. Ele só ganha efeito operacional, sempre em concordância com a regra atual, num PR de ativação separado, depois da comprovação da 262.4 e de uma autorização explícita do usuário ligada ao SHA comprovado.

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
O modo é um valor fixo do plugin, em `skills/revisar/modo-gate.txt`. Ele só muda por PR, e nenhum projeto o liga antes da hora. O PR desta issue entrega `sombra`. A `concordancia` só chega num **PR separado de ativação** (CA27).

| Modo | Autoridade do núcleo | Efeito | Quando |
|---|---|---|---|
| `desligado` | nenhuma | O fluxo de hoje; o núcleo não é chamado | Rollback |
| `sombra` | nenhuma | Observa, guarda, projeta e registra divergências e indisponibilidade. A label, o orçamento, o `escalonado` e todas as decisões continuam com a regra atual (o fluxo legado), que roda como se o núcleo não existisse | PR desta issue |
| `concordancia` | só restringir | `pronto-revisao` só quando o gate e a regra atual concordam. Falha fechada. O gate nunca autoriza sozinho | Só depois do PR de ativação |

**Matriz por modo e tipo de falha (D11):**

| Falha | `sombra` | `concordancia` |
|---|---|---|
| Snapshot `inacessivel`, `corrompido`, `reescrito`, `ambiguo`, `lacuna`, `pendente`, `desatualizado` ou `sem-ancora` | O núcleo para a própria observação. O comentário `fabrica:revisar` ganha `**Núcleo (sombra):** indisponível — <estado>`. O legado segue sem mudança | Sem julgar: `escalonado`, comentário com o estado, sem `pronto-revisao` |
| `review-input.py build` com campo `null` | Observa com o campo nulo e registra os códigos | O gate bloqueia pelo código; sem `pronto-revisao` |
| Julgador sem o bloco JSON, ou com o bloco inválido | Registra a tentativa inválida. O legado usa o Markdown como hoje, e a repetição do núcleo não chama o julgador de novo: o orçamento e as rodadas do legado não mudam | Repete na mesma rodada (1ª vez); `escalonado` na 2ª invalidez seguida (ADR 0024, seção 9) |
| `review-execution.py` com `status` diferente de `succeeded` | Registra `execucao-nao-confirmada` | O gate bloqueia; sem `pronto-revisao` |
| `extract` sem bruto, com todas as condições da D43 | Registra a tentativa como `malformado` (`execucao-sem-bruto`) e fecha a reserva. O legado segue sem mudança, e o núcleo não chama o julgador de novo | Igual ao julgador inválido: repete na mesma rodada (1ª vez); `escalonado` na 2ª invalidez seguida. Sem ciclo novo, sem correção e sem `pronto-revisao` |
| `extract` sem bruto, sem alguma condição da D43 (artefato ausente, ambíguo ou ainda ativo, leitura transitória, custódia não comprovada) | A reserva fica `lancada`. O snapshot seguinte sai `pendente`, e o núcleo fica indisponível na série até a reconciliação humana | Reserva aberta; `escalonado` e nenhuma rodada nova até a reconciliação (D13) |
| `store put` 3, 5, 6, 7, 8, 10 ou 11 | Registra o código. A reserva fica aberta e só bloqueia a observação seguinte do núcleo | Reserva aberta; `escalonado` e nenhuma rodada nova até a reconciliação (D13) |
| Gate com bloqueios | Registra `**Gate (sombra):** <códigos>` e a divergência com a regra atual | Sem `pronto-revisao`; `escalonado` com os códigos (salvo os bloqueios que a regra atual também trata, como CI pendente, que seguem o fluxo legado de espera) |
| `limite-correcoes` com `escalonar` | Registra | `escalonado` e lição `achado-pendente`, sem terceira correção |
| Divergência depois da label (D18) | — (em `sombra`, o núcleo nunca aplica nem remove label) | Compensação: remove `pronto-revisao` e comenta |
| Política, visibilidade ou sanitização indeterminadas | Nada é publicado pelo núcleo: nem projeção, nem `fabrica-revisoes`. Fica só o registro local | Igual. Sem a projeção publicada, a coordenação não aplica `pronto-revisao` |

Em nenhum modo uma falha do núcleo relaxa a confidencialidade. A projeção nova só sai pelo `render` sanitizado (D17). Na dúvida sobre a política, o núcleo não publica.

### Fluxo de uma rodada (262.3)
Em `sombra`, os passos 1–7 e 9 rodam como observação, e o passo 8 é só registro. A ordem do legado (revisor, correções, CI, base, label) não muda: o núcleo usa a mesma chamada do revisor.
1. **Pré-condição:** a árvore está limpa e o head foi fixado. O `store snapshot` devolve o histórico verificado contra a âncora (D12). A ação para cada estado diferente de `ok` ou `ausente-comprovado` segue a matriz de falhas.
2. **`review-input.py build`:** monta o `review_input` pelas fontes da tabela "Fontes do `review_input`". A rodada e a tentativa vêm do snapshot, e o `nonce` é aleatório, gerado pelo script.
3. **`store reserve`:** cria a reserva (`reservada`) e a marca `lancada` imediatamente antes de chamar o julgador (D13).
4. **Julgador:** chamado como hoje, com o `review_input`, o Review Result anterior válido (só leitura, para manter os IDs) e o `nonce` no prompt. A rodada é sempre `completa`.
5. **`review-execution.py extract`:** extrai do artefato nativo as evidências de identidade, atribuição, conclusão e integridade (D15), e copia o bruto para a custódia com o hash. A reserva passa a `concluida`. Sem bruto, essa passagem só acontece pela D43; fora dela, a reserva fica `lancada` (matriz de falhas).
6. **`store put`:** `persistindo`, depois `persistida`, e fecha a reserva. A publicação remota só acontece pela política (D17).
7. **`gate`:** sobre o snapshot novo, com o `review_input` atualizado só nos campos de observação fresca (CI, base, pedidos e labels).
8. **Ação:** pela matriz de falhas e pela janela da label (D18).
9. **Publicação:** a projeção do `render` sanitizado vai no comentário `fabrica:revisar`, com:
   - `**Review Result:** <caminho> (sha256 <hash>, <local|publicado>)`;
   - em `sombra`, `**Gate (sombra):** pronto | <códigos>` e a divergência com a regra atual.

### Ação da coordenação em `concordancia`
| Situação | Ação | Conta como correção |
|---|---|---|
| `store put` 0, estado `valido` | Segue para o gate | pelos fatos (CA9 da SPEC-134), no ciclo (D14) |
| `julgamento-invalido`, `malformado`, `versao-desconhecida` (1ª vez seguida na rodada) | Repete na mesma rodada, com as mesmas entradas e uma tentativa nova | não |
| Inválido pela 2ª vez seguida na mesma rodada | `escalonado`, sem `pronto-revisao` | não |
| `parcial` 1ª vez / 2ª vez | Repete / rascunho e `escalonado` (regra atual) | não |
| `store put` 5 com `registrado: true` (segredo) | Registro mínimo guardado; `escalonado`, sem repetir (o segredo repetiria) | entra nas transições |
| `store put` 5 sem registro, 3, 6, 7, 8, 10 ou 11 | A reserva fica aberta; `escalonado` e comentário com o código. Nenhuma rodada nova até a reconciliação (D14 da SPEC-134, D13) | — |
| Gate com `limite-correcoes` e `escalonar: true` | `escalonado` e lição `achado-pendente`, sem terceira correção | — |
| Reserva aberta no snapshot (`pendente`) | Para. A recuperação automática só vale nos estados da tabela de D13; o resto, só a reconciliação | a reconciliação entra nas transições |

### Fontes do `review_input`
Esta tabela completa a da SPEC-134. Todo campo sem fonte fica `null`, e o gate bloqueia. Nenhum valor é inferido do texto da sessão.

| Campo | Fonte determinística |
|---|---|
| `projeto` | `gh api repos/{dono}/{repo}` (`full_name`, `id`) |
| `issue`, `serie`, `pr` | argumento; `git -C <wt> rev-parse --abbrev-ref HEAD`; `gh pr view --json number,headRefOid` (`null` sem PR) |
| `rodada`, `tentativa` | `store snapshot`: a maior rodada, ou a seguinte, e a tentativa alocada |
| `head`, `head_anterior`, `arvore` | `git rev-parse`, `git status --porcelain=v1 --untracked-files=all` antes e depois |
| `base` | `git fetch origin`, `git merge-base`, saída literal do `base-drift.sh local` |
| `spec`, `spec_aprovada` | O blob julgado e o atual vêm do `git`. A aprovação vem do evento `labeled` de `spec-aprovada` na timeline da issue, ligado ao pedido de aprovação que ele responde (D16). A branch candidata não é fonte |
| `cas_esperados` | Tabela de CAs do blob aprovado |
| `execucao` | `review-execution.py` (D15). Antes do julgamento fica `null` |
| `ambiente_atual` | `setup-isolation.sh --check`, versões declaradas no `Makefile` e entradas ignoradas da política |
| `ci` | Workflows com `pull_request` na árvore do head e a saída do `ci-wait.sh` (código e linhas `falhou:`) |
| `pedidos_pendentes` | A coleta do passo 2 do `revisar` (âncora e referência), por script |
| `labels` | `gh issue view --json labels`, filtrado para o conjunto fechado `escalonado`, `acao-externa`, `precisa-info`, `spec-aprovada` |
| `ciclo` (novo, D14) | `{id, abertura, pedidos, fonte}` derivado do histórico de ciclos e das solicitações válidas do PR |
| `ponteiros_publicados` (novo, D12) | Os caminhos e SHA-256 das linhas `**Review Result:**` dos comentários `fabrica:revisar` da issue e do PR |
| `motivo_rodada` | Coordenação, conferido contra os fatos pelo gate (`entrada-incoerente`) |
| `politica_publicacao` | `.fabrica/revisoes.json` lido de `origin/main`, com a identidade e a visibilidade do `gh api repos/{dono}/{repo}` (D17) |

### Histórico verificado e âncora (D12)
O manifesto e os hashes internos provam só a coerência interna de um snapshot. Não provam que ele é autêntico nem que é o mais recente. A atualidade se ancora em três registros independentes:

| Registro | Onde | O que prova | Limite |
|---|---|---|---|
| **Âncora local** | `<git common dir>/fabrica/revisoes/ancora-<issue>-<serie>.json`, gravada só pelo `store`, com escrita exclusiva e substituição atômica | Marca d'água: o maior `(rodada, tentativa)` já visto, o número de envelopes, o SHA-256 do conjunto e o último tip do remoto | Só nesta máquina. Um processo com o mesmo UID pode reescrevê-la |
| **Ponteiros publicados** | Linhas `**Review Result:**` dos comentários `fabrica:revisar` no GitHub | Toda tentativa que já foi projetada existiu | Comentários editáveis e apagáveis pela mesma conta |
| **Tip remoto** | `fabrica-revisoes`, só com a política | Continuidade entre máquinas, com a detecção de reescrita | Force push por quem tem escrita |

**Regras do snapshot:**
- **Fonte:** o snapshot só vale se produzido pelo `store snapshot` nesta execução, contra a custódia indicada. O gate recebe também `--custodia` e confere o snapshot contra a âncora atual. Um snapshot de outra execução, mesmo internamente coerente, não vale.
- **Âncora:**
  - snapshot com marca d'água abaixo da âncora, ou com um tip que não descende do tip ancorado: `historico-desatualizado`;
  - manifesto reconstruído depois da remoção de uma tentativa: o SHA-256 do conjunto diverge da âncora, ou falta uma tentativa ancorada: `historico-corrompido`.
- **Ponteiros:** todo ponteiro publicado da série precisa estar no snapshot com o mesmo SHA-256. Se faltar algum, `historico-corrompido`.
- **Sem âncora local** (outra máquina, runner, custódia perdida):
  - Só é `ausente-comprovado`, a primeira rodada, quando não há âncora, nenhum ponteiro publicado da série e, com a política, nenhum envelope no remoto.
  - Com qualquer ponteiro ou envelope remoto e sem âncora, o estado é `sem-ancora`.
  - Com a política e o remoto cobrindo todos os ponteiros, o snapshot remoto pode criar a âncora local, e o estado é `ok-sem-ancora-previa`. Esse estado nunca autoriza a `concordancia` (D39): a âncora guarda que começou sem prova histórica, e nem uma segunda leitura nem as atualizações seguintes o transformam em continuidade comprovada. O bootstrap com evidência remota depende do CA14.
  - A perda do histórico local nunca equivale à primeira rodada.
- **Runner descartável:** sem a política (sem remoto), não tem continuidade comprovável. Em `concordancia`, ele só opera na primeira rodada `ausente-comprovado`; nas outras, `historico-sem-ancora`, e a etapa escala para uma sessão com custódia.
- **Mesmo UID:** a proteção vale contra corrupção, truncamento acidental, corrida e uma coordenação que erra. Não vale contra um processo do mesmo usuário que reescreve, de forma coordenada, a custódia, a âncora e os comentários. Sem banco, assinatura ou serviço novo, esse é o limite declarado.

### Reserva e continuidade (D13)
| Estado | Gravado quando | Interrupção neste estado | Recuperação |
|---|---|---|---|
| `reservada` | A tentativa foi alocada, com escrita exclusiva | O julgador não foi chamado | `store reserve --retomar` reabre a mesma reserva pelo `nonce`, sem nova tentativa (idempotente) |
| `lancada` | Imediatamente antes de chamar o julgador | Não se sabe se a execução aconteceu | Busca o artefato nativo pelo `nonce`: achado com bruto, segue para `concluida`; achado sem bruto e com todas as condições da D43, segue para `concluida` sem bruto; ausente, ambíguo ou sem alguma condição da D43, fica `pendente` e só sai pela reconciliação |
| `concluida` | O bruto foi copiado para a custódia, com o hash e as evidências de D15; com a classificação (D38) e a referência da evidência de execução (D40). Pela D43, o bruto é vazio, e a custódia guarda também a cópia verificada do artefato nativo | O `put` não começou | `store put --reserva <nonce>` refaz a persistência a partir do bruto (ou, pela D43, do registro da falha) e da classificação custodiados, sem chamar o julgador nem refazer o `extract` ou o `classify` |
| `persistindo` | O `put` começou (diário com o SHA-256 do envelope) | Gravação parcial | Repetir o `put` é idempotente: o mesmo conteúdo dá a mesma tentativa |
| `persistida` | Envelope local gravado e, com a política, o push conferido | A reserva não foi fechada | O fechamento é idempotente |
| `fechada` | A reserva aponta para o envelope | — | — |
| `abandonada` | Reconciliação | — | Registro mínimo nas transições da contagem, nunca autorizável |

- **Concorrência:** uma segunda reserva para a mesma `(rodada, tentativa)` sai com 3. Duas coordenações na mesma série seguem a alocação da SPEC-134, e só uma fecha cada tentativa.
- **Fronteira da reconciliação:** a fábrica não distingue tecnicamente o usuário do agente, porque os dois usam a mesma conta e o mesmo UID. A reconciliação, então, tem autoridade limitada:
  - ela só fecha a reserva como `abandonada`;
  - ela não cria resultado, não autoriza e não reinicia orçamento;
  - a série reconciliada exige uma rodada nova completa para qualquer autorização;
  - a próxima projeção e o corpo do PR mostram `reconciliada: <nonce>, <motivo>` em "Para a sua revisão".

  Como camada defensiva, e não garantia, o hook `protect-main.sh` recusa `store reconcile` vindo do agente, e o comando é documentado para o usuário rodar com `!`.
- **Fora desta issue:** a propriedade e o fencing de execução gerais (D1 e D2 da evolução da fábrica).

### Identidade e conclusão do julgador (D15)
| Dimensão | Evidência exigida (Claude Code) | Sem a evidência |
|---|---|---|
| Sessão correta | A transcrição fica sob o diretório da sessão `CLAUDE_CODE_SESSION_ID`, e o `sessionId` de cada linha é igual | `status: null` |
| Atribuição à reserva | A primeira mensagem do subagente contém o `nonce` da reserva `lancada`, e o primeiro `timestamp` é posterior ao `lancada` | `null` |
| Resultado único | Um só subagente com o `nonce`, e um só bloco `review_result` na mensagem final | `null` |
| Conclusão confirmada | Sinais positivos, todos presentes: a mensagem final do assistente com fim de turno normal e o resultado da ferramenta Agent devolvido à sessão pai para aquele `agentId` | `desconhecido`; nunca `succeeded` por ausência de falha |
| Sem truncamento | Nenhum sinal de teto de turnos ou de limite de saída | `parcial` |
| Integridade e custódia | SHA-256 da transcrição e do bruto, gravados na custódia (0600) no `concluida` | `null` |
| Modelo observado | `message.model` das respostas do assistente, como lista com fonte. Divergência fica registrada, sem escolher | `{valor: null, fonte: null}` |

Cada evidência é registrada como `{valor, fonte, natureza, versao, origem}`:
- `natureza` é `nativa-observada`, `sintetica` ou `declarada`;
- `versao` é a do Claude Code, lida da transcrição;
- `origem` é o caminho e o hash.

Formato de transcrição desconhecido dá `status: null`.

| Harness | Fonte nativa proposta | Estado |
|---|---|---|
| Claude Code | A transcrição acima. O leitor é próprio e não reaproveita o `scripts/stage-usage.py` (da #253) | formato observado nesta spec, sem contrato estável; a prova nativa exige captura autorizada (condicionado) |
| OpenCode | Registro da sessão do subagente `fabrica/revisor` | não verificada. Fixtures sintéticas provam só o leitor, não o suporte nativo |
| Antigravity | Artefato do `invoke_subagent` | não verificada; mesma regra |
| Codex | Fora: o executor continua bloqueado | — |

Pelo D3, sem suporte nativo comprovado nos três harnesses, não há `concordancia`.

### Aprovação normativa (D16)
| Conferência | Fonte | Falha |
|---|---|---|
| Aprovação | Evento `labeled` de `spec-aprovada` na timeline da issue (`gh api repos/{dono}/{repo}/issues/<nº>/timeline`), com `actor` e `created_at` | `spec-indeterminada` |
| Aprovador autorizado | `actor` com permissão `admin`, `maintain` ou `write` (`gh api repos/{dono}/{repo}/collaborators/<login>/permission`) | `spec-indeterminada` |
| Pedido aprovado | O último comentário `fabrica:spec` criado antes do evento, com o commit e o blob da spec. Ele é o pedido, não a aprovação. Precisa estar sem edição posterior ao evento (`updated_at` anterior ao `created_at` do evento) | `spec-indeterminada` |
| Blob aprovado | O blob citado nesse pedido, existente no repositório (`git cat-file -e`) | `spec-indeterminada` |
| Blob julgado e blob atual | O `spec.blob` do Review Result e o blob no head atual, os dois iguais ao aprovado | `spec-diverge` |
| Estado | Nenhum `unlabeled` de `spec-aprovada` depois do evento, e nenhum `fabrica:spec` novo depois dele (substituição) | `spec-nao-aprovada` |

O histórico "aprovação humana" dentro da própria spec não é fonte: a branch não atesta a própria aprovação. Um registro histórico insuficiente (aprovação sem pedido com blob, pedido editado depois da aprovação, timeline indisponível) dá `spec-indeterminada`. O processo legado de aprovação não muda: a integração só lê.

### Confidencialidade e publicação (D17)
**Projeção:** toda projeção nova, no PR ou na `fabrica-revisoes`, sai só pelo `render` sanitizado. O Markdown do julgador nunca é publicado pelo núcleo. Em `sombra`, o legado continua publicando o Markdown do revisor como hoje, com o risco já existente.

| Conteúdo | Repositório `private` com política | Sem política, ou repositório não privado |
|---|---|---|
| IDs, estados, severidades, categorias, SHAs, códigos e contagens | publicado | publicado |
| Caminhos do repositório | publicados, em código | publicados, em código |
| Texto livre de achados `seguranca` e trechos que eles citam | publicado | `<restrito>` |
| Texto livre de outros achados, motivos, CAs e expansões | publicado, redigido | publicado, redigido (e-mail, IP, URL externa, caminho absoluto), recusado com padrão de segredo |
| Saída de comando, trecho de log e mensagem de erro | publicada, redigida | só o código de saída, o tamanho e o SHA-256 |
| Referências externas (URL fora do repositório) | redigidas | redigidas |

**Publicação remota (`https`):** todas as condições abaixo são obrigatórias, e qualquer falha deixa a publicação fora (saída 11 ou 6), sem afetar o registro local.
- **Autorização explícita:** `publicar: true` em `.fabrica/revisoes.json` de `origin/main`.
- **Repositório e visibilidade:**
  - `projeto.repo_id` da entrada igual ao `id` do `gh api repos/{dono}/{repo}`, lido no momento do push, e `visibility` igual a `private` nesse mesmo instante;
  - erro de leitura não vale como `private`.
- **Destino:**
  - o `remote.origin.url` normalizado é `https://github.com/<full_name>(.git)`;
  - um `full_name` diferente do caminho do `origin` (renomeação ou redirecionamento) recusa;
  - o protocolo é só `https` e `http.followRedirects=false`;
  - o push vai para o refspec único `refs/heads/fabrica-revisoes`, sem force e sem tags.
- **Git controlado:**
  - `GIT_CONFIG_NOSYSTEM=1` e `GIT_CONFIG_GLOBAL=/dev/null`;
  - a custódia sem hooks;
  - só `credential.https://github.com.helper` apontando para o `gh auth git-credential`.
- **Credencial:** é a do `gh` da sessão, ou o marcador do proxy no dispatcher (ADR 0021). A fábrica não consegue limitá-la à `fabrica-revisoes`, e esse limite é declarado.
- **Verificação do destino:** depois do push, `git ls-remote` precisa mostrar o commit no ref. Sem isso, `publicacao-nao-confirmada`, tratada como falha (saída 6).

A recomendação de proteger a `fabrica-revisoes` contra force push vai para o guia. Os testes provam isso só sinteticamente, com `origin` bare local e `gh` falso. A prova operacional real, que publica dados de revisão num repositório real, exige autorização específica (condicionado).

### Janela da label (D18)
A releitura antes da label não é atômica. O mecanismo reduz a janela sem dar garantia de fencing:
1. **Revalidação imediatamente anterior:**
   - relê o head do PR (`gh pr view --json headRefOid`), as labels, os pedidos, o CI e o `base-drift.sh`;
   - recalcula o gate com essa observação;
   - aplica só se `avaliado_em_head` for igual ao head relido e não houver bloqueio.
2. **Aplicação:** `pronto-revisao`, e o comentário `fabrica:revisar` registra o head autorizado e o instante.
3. **Verificação imediatamente posterior:** relê o head, as labels e os pedidos.
4. **Compensação:** com qualquer divergência (head novo, label impeditiva, pedido novo), remove `pronto-revisao` e comenta o motivo. Em `concordancia`, a próxima execução recomeça do passo 1 do fluxo.
5. **Risco residual:**
   - entre os passos 1 e 3, uma mudança concorrente pode coexistir com a label por alguns segundos;
   - depois do passo 3, uma mudança só é detectada na próxima execução ou pelo `/fabrica:status`.

   A garantia definitiva de propriedade e concorrência fica em D1 e D2 da evolução da fábrica.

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
| CA4 | B, C | **Histórico verificado e âncora (D12).** O gate só aceita um snapshot do `store snapshot` desta execução, conferido contra a âncora da custódia (`--custodia`) e contra os `ponteiros_publicados`. Os bloqueios são:<br>- `historico-nao-verificado`: pasta sem manifesto, ou snapshot de outra execução;<br>- `historico-corrompido`: manifesto divergente; arquivo a mais ou a menos; **manifesto reconstruído depois da remoção de uma tentativa** (o SHA-256 do conjunto ou a tentativa ancorada não conferem); ponteiro publicado ausente do snapshot;<br>- `historico-desatualizado`: **snapshot antigo internamente consistente**, com marca d'água abaixo da âncora, ou **rollback** do tip remoto para um ancestral do tip ancorado;<br>- `historico-sem-ancora`: sem âncora local, com ponteiro ou envelope remoto (**a perda do histórico local não equivale à primeira rodada**);<br>- `historico-inacessivel`, `historico-reescrito`, `historico-ambiguo` e `historico-lacuna`: estados do store;<br>- `tentativa-pendente`: reserva aberta;<br>- `resultado-nao-registrado`: envelope fora do snapshot.<br>Só é `ausente-comprovado` a série sem âncora, sem ponteiro e, com a política, sem envelope remoto. Um teste documenta o limite do mesmo UID: reescrever de forma coordenada a custódia, a âncora e os ponteiros não é detectado.<br>O `store snapshot` sai com 12 (`pendente`), 13 (`desatualizado`) e 14 (`sem-ancora`), pela D19. Os ponteiros seguem a D21. | unitário (adversarial) |
| CA5 | B | **Identidade e continuidade.** O gate confere o envelope, o `entrada` dele e o `review_input` atual. Uma fixture por campo, cada uma com exatamente o código esperado:<br>- `projeto` (`repo` ou `repo_id`), `issue`, `serie`, `pr` (não nulo e diferente), `head`, `base` (`ref` ou `merge_base`), `rodada`, `tentativa`;<br>- `entrada-divergente:<campo>` para `cas_esperados`, `execucao`, `arvore`, `ambiente_atual`, `dod_blob`, `motivo_rodada` e `ciclo`.<br>Podem mudar entre o julgamento e o gate, por serem observação fresca, só `base.sha`, `base.drift`, `ci`, `verificacoes_usuario`, `pedidos_pendentes`, `labels`, `politica_publicacao`, `aprovacao` (D20) e `ponteiros_publicados` (D21). O `spec_aprovada` é histórico e não muda (D20). | unitário |
| CA6 | B | **Spec e aprovação (D16).** Com uma timeline falsa (`FABRICA_GH_BIN`), uma fixture por código:<br>- `spec-indeterminada`: sem evento `labeled`; `actor` sem permissão de escrita; nenhum pedido `fabrica:spec` antes do evento; pedido editado depois do evento; blob citado inexistente; timeline indisponível;<br>- `spec-nao-aprovada`: `unlabeled` depois do evento, ou pedido `fabrica:spec` novo depois dele (substituição), ou label ausente;<br>- `spec-diverge`: blob julgado, aprovado e atual não iguais, inclusive a spec editada depois da aprovação;<br>- `cas-incompletos`.<br>Uma linha "aprovação humana" na spec da branch, sem o evento, não aprova.<br>As evidências chegam no campo `aprovacao` do `review_input`, separado do `spec_aprovada` (D20). Uma aprovação posterior para outro blob não valida um julgamento antigo: dá `spec-diverge`. | unitário |
| CA7 | D | **Evidência coerente com a classificação.** O `validate --classificacao <saída do classify>` e o gate recalculam o `classify` da tentativa (entrada histórica e anterior daquele momento). São `classificacao` no `validate` (a tentativa vira `julgamento-invalido`) e `evidencia-incompativel` no gate:<br>- evidência com `reaproveitada_de` numa rodada `completa`;<br>- `evidencias_invalidadas` com IDs ou regras diferentes das `invalidada` do `classify`;<br>- `evidencias_nao_reutilizadas` com IDs ou motivos diferentes;<br>- CA ou achado que cita como prova atual uma evidência anterior não reutilizável.<br>`resultado.modo` diferente de `completa` dá `modo-nao-suportado`: a incremental é da #263.<br>Pela D22, o `store put` com a classificação registra a tentativa incompatível como `julgamento-invalido`, e o gate recalcula de novo. Uma tentativa incompatível nunca é persistida ou recuperada como válida, nem selecionada como anterior válida. | unitário |
| CA8 | E | **Catálogo fechado.** `review-result.py gate --catalogo` imprime a lista versionada da seção "Catálogo de bloqueios", igual ao golden `scripts/fixtures/review-result/gate-catalogo.json`.<br>- Todo código emitido em qualquer caso de teste está no catálogo.<br>- Todo código do catálogo tem uma fixture que o produz sozinho, ou com os códigos que ele implica pela tabela de implicação.<br>- Os únicos parametrizados são `entrada-incompleta:<campo>` e `entrada-divergente:<campo>`, com campos das listas fixas.<br>- Nenhum código sai do texto da entrada: um rótulo fora do conjunto fechado é erro de esquema (`tipo`). | unitário |
| CA9 | F | **Invariantes como conjunto.** Para as propriedades P1–P8 da "Matriz de invariantes":<br>- P1, pronto ⟺ sem bloqueio;<br>- P2, fechamento;<br>- P3, determinismo byte a byte em duas execuções;<br>- P5 (D24), alterar `estado`, `validade`, `gate`, `conta_como_correcao`, `medicao` ou `pronto_revisao` gravados não concede autoridade, não reinicia o orçamento e não muda fatos do git nem transições verificadas. A saída só muda pelo `resultado-invalido` ou pelo `limite-correcoes` que o recálculo dos fatos exigir;<br>- P6, composição: para cada par de condições impeditivas da matriz (todas as combinações de duas), os bloqueios contêm a união dos códigos de cada uma;<br>- P7 (D25), `gate` sai com 0 sempre que conclui a avaliação, com 2 só por uso e com 6 só por falha interna que impeça concluir. O erro de leitura previsto vira código do catálogo, nunca exceção nem saída 6.<br>P4 está no CA3, e P8 no CA20. | unitário (propriedade e combinatório) |
| CA10 | F | **Fluxo e orçamento no gate.**<br>- `precisa-info`, `escalonado` e `acao-externa` em `labels` dão o código de mesmo nome;<br>- `entrada-incoerente`: `motivo_rodada` ou `ciclo` contra os fatos (D14);<br>- `limite-correcoes` com `escalonar: true`: duas correções automáticas consumidas no ciclo atual e achado `bloqueante` ou `importante` aberto, ou resultado inválido ou ausente (D23). O código impede uma nova correção automática, mas não uma nova tentativa de julgamento do mesmo candidato dentro do limite de tentativas;<br>- `entrada-incompleta:<campo>` para `base.drift`, `pedidos_pendentes`, `ciclo` e `labels` nulos.<br>A saída do gate traz separados `correcoes_total_issue`, `correcoes_ciclo`, `ciclo.id` e `ciclo.fonte`. Os códigos de CI, base, piso e DoD do CA8 da SPEC-134 continuam iguais. | unitário |
| **262.2 — Coordenação** | | | |
| CA11 | B | **`review_input` por fontes determinísticas.** `scripts/review-input.py build` monta cada campo pela tabela "Fontes do `review_input`", com `FABRICA_GH_BIN` falso, um repositório temporário e as saídas gravadas do `base-drift.sh` e do `ci-wait.sh`. Uma fonte que falha deixa o campo `null`, e o gate bloqueia pelo código correspondente: nunca há valor adivinhado. A política vem de `origin/main`: uma política na branch do PR é ignorada. | `bash scripts/test-review-input.sh` |
| CA12 | B, G | **Identidade e conclusão do julgador (Claude Code, D15).** `scripts/review-execution.py extract --harness claude-code --nonce <n>` devolve cada dimensão da tabela de D15 como `{valor, fonte, natureza, versao, origem}` e o `status`. Fixtures sintéticas, uma por linha da tabela:<br>- `succeeded` só com todos os sinais positivos;<br>- `status: null` para outra sessão, `nonce` ausente, primeiro `timestamp` anterior ao `lancada`, dois subagentes ou dois blocos;<br>- `desconhecido` sem o fim de turno normal ou sem o resultado devolvido à sessão pai, inclusive com a última mensagem presente;<br>- `parcial` com o teto;<br>- formato ou versão desconhecidos: `null`.<br>O bruto vem da transcrição, e os hashes da transcrição e do bruto ficam na custódia. `modelo_configurado` vem do `stage-model.sh`, e `modelo_observado` só da transcrição, como lista. As fixtures são `natureza: sintetica`: a prova nativa é condicionada (tabela "Demonstração"). | `bash scripts/test-review-execution.sh` |
| CA13 | B, G | **OpenCode e Antigravity.** A mesma interface tem leitores com fixtures sintéticas, que provam só o leitor. Sem uma evidência `nativa-observada`, capturada com autorização, o harness fica `suporte: nao-comprovado` na matriz de conformidade (CA25), e o `status` é `null`. Pelo D3, isso impede a ativação. | `bash scripts/test-review-execution.sh` e condicionado |
| CA14 | C | **Máquina de estados da reserva (D13, D26, D14 da SPEC-134).** Para cada estado da tabela de D13, um teste interrompe a coordenação nele (`_falha_injetada`) e confere a recuperação da tabela:<br>- `reservada` e `lancada` com artefato achado retomam sem nova tentativa;<br>- `lancada` sem artefato ou com artefato ambíguo fica `pendente` (saída 12, nova) e dá `tentativa-pendente` no gate;<br>- `concluida` e `persistindo` refazem o `put` pelo bruto custodiado, sem chamar o julgador, de forma idempotente;<br>- `persistida` fecha de forma idempotente.<br>Uma segunda reserva para a mesma `(rodada, tentativa)` sai com 3, e duas coordenações concorrentes nunca fecham a mesma tentativa. A reserva segue a política de publicação dos envelopes, porque só tem identidades.<br>A recuperação de `concluida` e `persistindo` usa a classificação custodiada da tentativa (D38), também com o histórico já avançado. Classificação adulterada, de outra tentativa ou incompleta falha fechada; uma tentativa superada não recupera autoridade.<br>A publicação remota das reservas e a leitura delas por outro clone como `pendente` continuam obrigatórias (D30, D33, D41). | unitário |
| CA15 | C | **Reconciliação de autoridade limitada (D13).** `store reconcile --nonce <n> --motivo <texto>` só fecha a reserva como `abandonada`: um registro mínimo que entra nas transições da contagem.<br>- Depois dele, nenhuma tentativa anterior da série volta a ser autorizada (D27, D42): uma tentativa posterior na mesma rodada dá `tentativa-superada`; numa rodada posterior, `rodada-superada`; com uma reserva aberta, `tentativa-pendente`. Só uma rodada nova completa pode ser autorizada. O abandono não concede nem restaura autorização (I1, P4);<br>- a reconciliação não muda `correcoes_total_issue` nem o ciclo;<br>- a projeção seguinte mostra `reconciliada`;<br>- o `protect-main.sh` recusa `store reconcile` vindo do agente (teste no `test-protect-main.sh`). Essa recusa é camada defensiva, não garantia: a fábrica não distingue o usuário do agente. | unitário |
| CA16 | C | **Decisão por modo e falha (D11).** `review-input.py decide --modo <modo>` cobre cada linha da matriz por modo e tipo de falha, com cada saída do `store put` (0, 3, 5 com e sem registro, 6, 7, 8, 10 e 11) injetada pelo `_falha_injetada`.<br>- Em `sombra`, nenhuma decisão altera label, `escalonado`, orçamento ou rodada do legado: a saída tem `efeitos_legado: []` para todas as falhas, e o legado decide sozinho;<br>- em `concordancia`, nenhum caminho de falha leva a `pronto-revisao` nem a uma rodada nova;<br>- em nenhum modo uma falha de política ou de sanitização publica algo. | `bash scripts/test-review-input.sh` |
| CA17 | — | **Ciclos e orçamento (D14).** Com comentários falsos do PR:<br>- a rodada que só traz o CI pendente sobre o mesmo head e a mesma spec não conta (pendência 3 do PR #261), nem a criada só por merge limpo da base;<br>- duas invalidezes seguidas na rodada escalam;<br>- só uma solicitação válida pelas regras de D14 abre um ciclo;<br>- não abrem ciclo: comentário com marcador `fabrica:`, autor sem permissão de escrita, anterior à referência da âncora, sem resposta registrada, já usado noutro ciclo, editado para virar pedido depois da âncora, apagado antes da abertura, repetido com o mesmo SHA-256 de corpo ou classificado como `nao-procede` ou `mudanca-de-escopo`;<br>- abrir o mesmo ciclo de novo é idempotente;<br>- um `ciclo` que diminui, que não corresponde ao histórico ou que a coordenação declara sem solicitação válida dá `entrada-incoerente`;<br>- a abertura de um ciclo zera só `correcoes_ciclo`: `correcoes_total_issue` e o histórico diagnóstico ficam. | unitário |
| CA18 | — | **Confidencialidade e publicação (D17).**<br>- O `render` aplica a tabela de D17 a todo texto (achados de qualquer categoria, evidências, saídas de comando, mensagens de erro e referências). Fixtures adversariais, em repositório não privado:<br>  - trecho com e-mail, IP ou URL externa num achado `correcao`;<br>  - saída de comando com caminho absoluto;<br>  - segredo numa mensagem de erro;<br>  - Markdown do julgador com HTML ativo.<br>- Nenhuma projeção nova contém o Markdown do julgador.<br>- Sem política, ou com visibilidade diferente de `private` ou ilegível, nada vai para a `fabrica-revisoes`, conferido com `origin` bare local.<br>- O bruto nunca sai da custódia.<br>- Publicação `https`, sintética, com `gh` falso e transporte simulado: recusa `repo_id` divergente, `full_name` diferente do `origin` (redirecionamento), protocolo diferente de `https`, ref diferente de `refs/heads/fabrica-revisoes`, configuração global presente e verificação do destino que falha (`publicacao-nao-confirmada`, saída 6).<br>- A prova operacional real é condicionada. | unitário |
| **262.3 — Integração operacional** | | | |
| CA19 | — | **Julgador.** O `revisor` devolve um bloco `` ```json `` com `"kind": "review_result"` e o Markdown de hoje.<br>- `agents/revisor.md` e `agy-agents/revisor.md` mantêm o corpo igual;<br>- o `test-revisor-agent.sh` confere o bloco, os campos da coordenação como `null` e a instrução de manter os IDs do anterior;<br>- o julgador recebe o anterior válido só como leitura e continua sem `Write` nem `Edit`. | `bash scripts/test-revisor-agent.sh` |
| CA20 | — | **Skill `revisar` por modo (D11, D18).** A skill segue o "Fluxo de uma rodada", a matriz por modo e a janela da label.<br>- **Sombra:** o legado decide label, orçamento e escalonamento sem consultar o núcleo, e o comentário traz o núcleo como informativo ou indisponível.<br>- **Concordância:** `pronto-revisao` só com o gate sem bloqueio e a regra atual satisfeita, nesta ordem:<br>  - revalidação imediatamente anterior;<br>  - aplicação;<br>  - verificação imediatamente posterior;<br>  - compensação (remove a label e comenta) quando há divergência.<br>- **Arquivo do modo:** `modo-gate.txt` só aceita `desligado`, `sombra` ou `concordancia`, e o PR desta issue o entrega em `sombra`.<br>- **Desligado:** a skill não chama o `review-result.py`.<br>- **Revogação posterior ao julgamento (cenário obrigatório):** uma aprovação válida na construção inicial da entrada não substitui a releitura antes de qualquer efeito operacional. O teste cobre a sequência inteira, sem o efeito: aprovação, julgamento, persistência, revogação, releitura e bloqueio. | `bash scripts/test-revisar-coordenacao.sh` (offline: texto da skill, modo e a sequência de D18 com `gh` falso) e condicionado: `claude --plugin-dir <clone>` numa issue e num PR de teste, fechados no fim com o comentário de que eram teste |
| CA21 | — | **Segunda rodada completa.** Na rodada 2, cada achado da rodada 1 aparece com o mesmo ID e o estado atual (o `validate` já recusa `achado-sumiu` e `achado-id-alterado`). O corpo do PR mostra os achados com ID, estado e SHA, pela projeção do `render`. | unitário (fixture de duas rodadas, offline) e condicionado: o mesmo manual do CA20 |
| CA22 | — | **Ponteiro e estados.** O comentário `fabrica:revisar` traz a linha `**Review Result:** <caminho> (sha256 <hash>, local|publicado)`. O `skills/status/estados.md` a descreve e diz que ela não muda o estado da issue. Nenhuma label nova. | `bash scripts/test-regras-etapas.sh` ou inspeção por teste novo |
| CA23 | G | **Base com sobreposição em `concordancia`.** Depois do merge da base, a coordenação faz uma nova rodada completa sobre o head do merge, que não conta como correção (fatos do CA9 da SPEC-134). Em `sombra`, a regra atual vale, e a divergência fica registrada. | unitário (decisão da coordenação) |
| CA24 | — | **Codex, documentação e versão.**<br>- `codex/build-plugin.py` regera o plugin com os arquivos novos, e `python3 codex/test-codex.py` passa sem o executor real, que continua bloqueado;<br>- `docs/guias/revisar-pr.md` e o guia novo `docs/guias/review-result.md` (modos, política, reconciliação, proteção da branch, limites de confiança) estão atualizados;<br>- o `AGENTS.md` cita os scripts e testes novos;<br>- a `version` sobe um minor a partir da `version` da `main` efetiva no portão de publicação, não necessariamente para 0.69.0, com o mesmo valor nos manifestos do Claude e do Codex. | `python3 codex/test-codex.py` e inspeção do diff |
| **262.4 — Conformidade e ativação** | | | |
| CA25 | G | **Matriz de conformidade com o ADR 0024.** `scripts/fixtures/review-result/conformidade.json` lista cada item normativo:<br>- do ADR 0024: seção 1 (papéis, árvore, independência), seção 2 (âncora, proveniência, spec), seção 5 (só `completa`), seções 7 e 9 e os cenários adversariais;<br>- do ADR 0027: continuidade, D14 da SPEC-134 e confidencialidade.<br>Cada item tem os testes que o provam, ou `fora: #263`, `fora: B3` ou `condicionado: <autorização>`, com motivo. Cada harness tem `suporte: comprovado` ou `nao-comprovado`, com a natureza da evidência. O `test-review-result.sh` falha com um item sem teste nem marcação, ou com um teste citado que não existe. | unitário |
| CA26 | — | **Regressões e qualidade.**<br>- Todas as suítes `scripts/test-*.sh` do CI passam (offline);<br>- o eval `bash scripts/test-revisor-quality.sh` acha os 3 defeitos plantados e aprova o controle limpo, e o Review Result das duas branches é `valido`. Ele só roda com autorização específica do usuário, registrada na issue. | CI do PR e condicionado (eval sob demanda) |
| CA27 | G | **Ativação em PR separado.** O PR desta issue entrega `sombra` e não contém a ativação. A `concordancia` só chega num **PR de ativação separado**, que:<br>- muda só `modo-gate.txt` (e a `version`);<br>- cita o SHA do head do PR desta issue já integrado, com CA1–CA26 evidenciados;<br>- tem a matriz de conformidade com os três harnesses `suporte: comprovado`;<br>- tem um comentário de autorização do usuário na issue que cita esse SHA.<br>A aprovação da SPEC-262 não autoriza a ativação. O rollback é um PR que volta o modo para `sombra` ou `desligado`, sem migração: a custódia, a âncora e a `fabrica-revisoes` ficam. | manual (diff do PR de ativação e comentário de autorização) |
| **Correção do aceite manual** | | | |
| CA28 | B, C | **Tentativa inválida sem bruto (D43).** Usa fixtures sintéticas de transcrição e as interfaces reais (`extract`, `build`, `classify`, `store reserve`, `put`, `snapshot`, `gate` e `decide`), offline.<br>- **Positivo,** para cada motivo da lista fechada (`formato-desconhecido`, `bloco-ausente`, `blocos-multiplos`):<br>  - a reserva passa a `concluida` sem bruto;<br>  - o `put` grava `malformado` com `execucao-sem-bruto`, `resultado: null`, `tamanho_bruto: 0` e o hash de zero bytes, e fecha a reserva;<br>  - o snapshot seguinte sai `ok`, e a rodada seguinte reserva e persiste normalmente;<br>  - o gate dá `resultado-invalido` e `execucao-nao-confirmada`, e o `decide` em `sombra` dá `efeitos_legado: []`.<br>- **Negativos:** cada um deixa a reserva `lancada`, o snapshot `pendente` e o `--retomar` em `reconciliar` (12):<br>  - artefato ausente;<br>  - dois candidatos com o `nonce`;<br>  - candidato ilegível;<br>  - sem retorno à sessão pai;<br>  - `timestamp` da primeira mensagem anterior ao `lancada`;<br>  - outra sessão;<br>  - artefato truncado;<br>  - `fonte-indisponivel`;<br>  - motivo fora da lista;<br>  - execução com bruto ou com `status` diferente de `null`;<br>  - execução de outro `nonce` ou de outra tentativa;<br>  - cópia custodiada ausente ou com SHA-256 diferente.<br>  A reconciliação continua sendo a única saída nesses casos (CA15).<br>- **Idempotência:**<br>  - repetir a passagem a `concluida`, o `put` e a retomada dá o mesmo estado e o mesmo SHA-256 de envelope;<br>  - a interrupção em `concluida`, `persistindo` ou `persistida` recupera sem chamar o julgador nem o `extract`;<br>  - outro conteúdo para a mesma tentativa sai com 3.<br>- **Sem autoridade:**<br>  - com uma tentativa válida anterior que aprova, a tentativa da D43 dá ao gate da anterior `tentativa-superada` ou `rodada-superada` (I1, P4);<br>  - o envelope nunca é anterior válido;<br>  - `correcoes_total_issue`, `correcoes_ciclo` e o ciclo não mudam;<br>  - em `concordancia`, nenhum caminho leva a `pronto-revisao`, e a repetição segue a linha do julgador inválido.<br>- **Esquema:** o envelope passa no esquema `review_attempt` atual, sem campo novo, e o `gate --catalogo` continua igual ao golden. | `bash scripts/test-review-result.sh`, `bash scripts/test-review-execution.sh` e `bash scripts/test-review-input.sh` |

**Casos adversariais não aplicáveis:** todos — a spec não tem CA verificado por `e2e`. Os casos adversariais do contrato estão nos CAs 1–8, 12, 14, 15, 17, 18 e 28.

**Demonstração:**

| Forma | CAs |
|---|---|
| Offline, no CI ou localmente, sem autenticação nem publicação real | CA1–CA12, CA14–CA19, CA22–CA25, CA28, a parte por script do CA20 e do CA21, a parte por suíte do CA26 e o leitor sintético do CA13 |
| Condicionado a autorização específica do usuário | prova nativa do Claude Code, do OpenCode e do Antigravity (CA12 e CA13, captura de artefato real); manual com `--plugin-dir` numa issue e num PR de teste (CA20 e CA21); eval autenticado (CA26); prova operacional de publicação `https` real (CA18); ativação (CA27, PR separado) |

**Aceite parcial da 262.1 (candidato `e80fc23`, sem publicação):**

| CA ou propriedade | Estado | Parcela pendente e etapa |
|---|---|---|
| CA1, CA2, CA3, CA5, CA8, CA9 (P1–P7), CA10 | atendido no núcleo | a R3 válida sobre a R2 aprovadora só tem prova sintética (propriedades) |
| CA4 | parcial | ponteiros monotônicos contra a âncora (D21) e trava da âncora (D26), na 262.2; `historico-lacuna` e `resultado-nao-registrado` só provados no núcleo, não pela linha de comando |
| CA6 | parcial | avaliação determinística feita sobre `aprovacao` estruturado; leitura da timeline com `FABRICA_GH_BIN`, permissão do aprovador e ligação ao pedido, na 262.2 |
| CA7 | parcial, **não atendido integralmente** | `store put --classificacao` registrando `julgamento-invalido` (D22), na 262.2 |
| P5 | atendido no núcleo | reconferir pela D24 quando o `put` passar a registrar a classificação (262.2) |
| P8 | só a parte determinística (`avaliado_em_head`) | revalidação, verificação e compensação da label (D18), na 262.3 |

**Situação dos critérios no portão normativo de 2026-11-30 (candidato local `938ac57`, sem publicação):**

D38, D39 e D40 estão aprovadas e entram no complemento técnico seguinte a este commit; a tabela diz onde cada uma muda a situação.

Categorias:
- **demonstrado offline:** implementado e demonstrado no CI ou localmente, sem autenticação nem publicação real;
- **parcial:** uma parcela obrigatória ainda falta;
- **sintético:** a evidência só prova o leitor ou o contrato, não o suporte nativo;
- **condicionado:** depende de autorização específica do usuário;
- **não implementado:** etapa ainda não iniciada.

| CA | Categoria | Situação e parcela pendente |
|---|---|---|
| CA1–CA3, CA5, CA8–CA10 | demonstrado offline | a R3 válida sobre a R2 aprovadora só tem prova sintética (propriedades) |
| CA4 | demonstrado offline | ponteiros monotônicos (D21, D29) e trava (D26, D28) na 262.2. A continuidade entre clones depende do CA14 |
| CA6 | demonstrado offline, com uma parcela na 262.3 | cadeia integrada pelas interfaces reais (D32). A revogação posterior ao julgamento, com releitura antes do efeito, não tem prova integrada e é cenário obrigatório da 262.3 (CA20) |
| CA7 | demonstrado offline | `store put --classificacao` (D22). A classificação custodiada na reserva (D38) entra no complemento técnico |
| CA11 | demonstrado offline | `aprovacao` pelo comentário `fabrica:spec` com commit, blob e permalink (D37): o produtor é da 262.3; os comentários históricos insuficientes ficam `spec-indeterminada` |
| CA12, CA13 | sintético; prova nativa condicionada | leitores sintéticos nos três harnesses, todos `suporte: nao-comprovado`; conformidade nativa não demonstrada. A referência da evidência de execução (D40) entra no complemento técnico |
| CA14 | parcial | máquina de estados e trava feitas; a recuperação pela classificação custodiada (D38) entra no complemento técnico. Falta a publicação remota das reservas e a leitura delas por outro clone (D30, D33, D41) |
| CA15 | demonstrado offline | texto corrigido pela D42; comportamento da D27 |
| CA16 | demonstrado offline | D39 e D40 no `decide` entram no complemento técnico. Os efeitos são executados pela skill da 262.3 |
| CA17 | demonstrado offline no `build` | o produtor da linha `Pedido processado` é da 262.3 (D36); os registros históricos sem a linha não abrem ciclo |
| CA18 | demonstrado offline; publicação real condicionada | `render` sanitizado e `https` com transporte simulado. A prova operacional com HTTPS real depende de autorização |
| CA19–CA24 | não implementado | 262.3, inclusive os produtores de D36 e D37 e o cenário de revogação do CA20 |
| CA25–CA27 | não implementado | 262.4; a ativação continua num PR separado e dependente do CA14 quando o escopo exige continuidade entre clones |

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
| `scripts/review-result.py` | 262.1, 262.2 | gate (catálogo, invariantes I1–I21, `--catalogo`, snapshot com âncora); `validate --classificacao`; `store snapshot`, `reserve` (estados de D13) e `reconcile`; âncora; saída 12; contagem por ciclo com o total da issue; destino `https` controlado; `render` com a tabela de D17 |
| `scripts/test-review-result.sh`, `scripts/test-review-gate-properties.py` (novo, chamado pelo `.sh`) | 262.1 | CAs 1–10, 14, 15, 17, 18, 21, 25. O `.py` importa o script por `importlib`, sem rede, e roda em processo |
| `scripts/fixtures/review-result/` | 262.1 | fixtures novas, `gate-catalogo.json`, `conformidade.json`, `README.md` atualizado |
| `scripts/review-input.py` e `scripts/test-review-input.sh` (novos) | 262.2 | `build` (inclusive a aprovação de D16, os ciclos de D14 e os ponteiros de D12) e `decide` por modo (CA11, CA16, CA23) |
| `hooks/protect-main.sh` e `scripts/test-protect-main.sh` | 262.2 | recusa de `store reconcile` vindo do agente (CA15), camada defensiva |
| `scripts/review-execution.py`, `scripts/test-review-execution.sh` e `scripts/fixtures/review-execution/` (novos) | 262.2 | CA12 e CA13 |
| `skills/revisar/SKILL.md`, `skills/revisar/modo-gate.txt` e `skills/revisar/coordenacao.md` (novos; o `SKILL.md` remete a eles para não crescer) | 262.3 | CA20–CA23 |
| `scripts/test-revisar-coordenacao.sh` (novo) | 262.3 | CA20 |
| `agents/revisor.md`, `agy-agents/revisor.md`, `scripts/test-revisor-agent.sh` | 262.3 | CA19 |
| `skills/status/estados.md`, `docs/guias/revisar-pr.md`, `docs/guias/review-result.md` (novo), `docs/README.md` | 262.3 | CA22 e CA24 |
| `codex/resources.json` e o plugin gerado | 262.3 | CA24, só se o build exigir os arquivos novos |
| `docs/adr/0024-…`, `docs/adr/0027-…` | 262.1–262.3 | só o "Ajuste proposto aos ADRs", aprovado com esta spec; os dois continuam `proposto` |
| `AGENTS.md`, `.claude-plugin/plugin.json` e o manifesto do Codex (mesma `version`, um minor acima da `main` efetiva no portão de publicação) | 262.3 | CA24 |
| `skills/revisar/modo-gate.txt` (`concordancia`) | PR de ativação separado | CA27 |

**Dados:** sem banco, sem assinatura e sem serviço novo. Há três novidades:
- a reserva, com os estados de D13, guardada na custódia local (`<git common dir>/fabrica/revisoes/…/reservas/`) e publicada só com a política;
- a âncora por série (D12), só local;
- o arquivo de política do projeto, `.fabrica/revisoes.json` (`{"publicar": bool, "entradas_nao_sensiveis": [glob]}`), lido de `origin/main`.

### Catálogo de bloqueios (versão 1)
| Grupo | Códigos |
|---|---|
| Resultado e execução | `resultado-invalido`, `execucao-nao-confirmada`, `veredito`, `modo-nao-suportado` |
| Rodada e histórico | `rodada`, `tentativa`, `rodada-superada`, `tentativa-superada`, `tentativa-pendente`, `resultado-nao-registrado`, `historico-nao-verificado`, `historico-inacessivel`, `historico-corrompido`, `historico-reescrito`, `historico-ambiguo`, `historico-lacuna`, `historico-desatualizado`, `historico-sem-ancora` |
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

Fora dessas implicações, cada condição dá só o próprio código. O catálogo é só do gate. Os estados da coordenação (`publicacao-nao-confirmada`, `indisponivel` em `sombra`) e as saídas do `store` não são códigos do gate.

### Matriz de invariantes
| ID | Invariante | Estado válido | Estado impeditivo | Código | Req. | CA |
|---|---|---|---|---|---|---|
| I1 | Só a última tentativa autoriza | o envelope é o maior `(rodada, tentativa)` do snapshot | há tentativa posterior em qualquer estado | `rodada-superada`, `tentativa-superada` | A | 1–3 |
| I2 | Rodada esperada | `env.rodada == entrada.rodada == max` | diferente | `rodada` | A, B | 1, 5 |
| I3 | Tentativa esperada | `env.tentativa == entrada.tentativa`, não nula | diferente ou nula | `tentativa` | B | 5 |
| I4 | Envelope registrado | o envelope está no snapshot (mesmo SHA-256) | fora | `resultado-nao-registrado` | B, C | 4 |
| I5 | Histórico íntegro e atual | snapshot desta execução, manifesto e âncora conferem, todos os ponteiros presentes, `estado` `ok` ou `ausente-comprovado` | sem manifesto, de outra execução, divergente, abaixo da âncora, com rollback, sem âncora com histórico conhecido, inacessível, reescrito ou ambíguo | `historico-*` | B | 4 |
| I6 | Continuidade | rodadas de 1 até a maior, sem reserva aberta | buraco, ou reserva `reservada` ou `lancada` sem artefato | `historico-lacuna`, `tentativa-pendente` | C | 4, 14 |
| I7 | Validade recalculada | `_recalcular == valido` | qualquer outro estado | `resultado-invalido` | F | 9 |
| I8 | Execução confirmada | mesma `fonte` e `id` no envelope e na entrada, `status: succeeded`, fonte aceita | ausente, divergente ou não `succeeded` | `execucao-nao-confirmada`, `entrada-divergente:execucao` | B, G | 5, 12, 13 |
| I9 | Identidade | `projeto`, `issue`, `serie`, `pr`, `head` e `base` coerentes | divergente | código do campo | B | 5 |
| I10 | Entrada estável | campos não frescos iguais | divergente | `entrada-divergente:<campo>` | B | 5 |
| I11 | Spec aprovada | evento `labeled` por aprovador autorizado, ligado a um pedido sem edição posterior, sem revogação nem substituição; blobs julgado, aprovado e atual iguais; CAs esperados | qualquer falha, ou registro insuficiente | `spec-*`, `cas-incompletos` | B | 6 |
| I12 | Veredito no head | `aprovar` sobre o head atual | outro veredito ou outro head | `veredito`, `head` | F | 9 |
| I13 | Modo suportado | `completa` | `incremental` | `modo-nao-suportado` | D | 7 |
| I14 | Evidência coerente | igual ao `classify` | divergente | `evidencia-incompativel` | D | 7 |
| I15 | CI do head | verde, ou sem CI comprovado com verificação do usuário | as seis situações | `ci-*`, `sem-ci-sem-verificacao` | F | 10 |
| I16 | Base | `em-dia` ou `atras-sem-sobreposicao` | `sobreposicao` ou `conflito` | `base-*` | F | 10 |
| I17 | Portões humanos | sem pedido, sem `escalonado`, `acao-externa` ou `precisa-info` | presente | código de mesmo nome | F | 10 |
| I18 | Piso e DoD | todos atendidos | falta | `piso`, `dod` | F | 10 |
| I19 | Orçamento (D23) | menos de 2 correções automáticas no ciclo, ou sem achado grave aberto e com resultado válido | 2 ou mais, com achado `bloqueante` ou `importante` aberto, ou com resultado inválido ou ausente | `limite-correcoes` | F | 10, 17 |
| I20 | Motivo e ciclo coerentes | `motivo_rodada` bate com os fatos; o ciclo só abre por solicitação válida (D14) e nunca diminui | contradição, ou ciclo sem solicitação válida | `entrada-incoerente` | F | 10, 17 |
| I21 | Completude | todo campo indispensável presente | `null` | `entrada-incompleta:<campo>` | F | 10 |

**Propriedades globais:**
- **P1:** `pronto_revisao` ⟺ `bloqueios == []`.
- **P2, fechamento:** `bloqueios` ⊆ catálogo.
- **P3, determinismo:** as mesmas entradas dão a mesma saída, byte a byte.
- **P4, monotonicidade:** nenhuma tentativa posterior, válida ou não, leva uma autorização anterior de `false` para `true`.
- **P5, independência do gravado (D24):** alterar os valores gravados não concede autoridade, não reinicia o orçamento e não muda fatos do git nem transições verificadas. A saída só muda pelo `resultado-invalido` ou pelo `limite-correcoes` que o recálculo dos fatos exigir.
- **P6, composição:** num par de condições impeditivas, os bloqueios contêm a união dos códigos de cada uma.
- **P7, falha fechada (D25):** erro de leitura previsto vira código; falha interna que impede concluir sai com 6. Para a coordenação, não autorizam: saída diferente de 0, JSON ausente ou inválido, e resultado sem identidade verificável.
- **P8, sem transferência:** a label só é aplicada com `avaliado_em_head` igual ao head do PR relido logo antes da aplicação, e é removida se a verificação logo depois divergir (D18). P8 reduz a janela, mas não é fencing nem atomicidade.

**Coerência entre as partes:** a matriz de invariantes só usa códigos do catálogo; cada código do catálogo tem uma invariante; a matriz por modo diz o que a coordenação faz com cada bloqueio; os CAs citam a invariante ou a decisão; e a ativação e o rollback só mudam o `modo-gate.txt`, sem mudar o catálogo nem as invariantes.

**Interfaces:**
- **`gate --snapshot <pasta> --custodia <dir> --resultado <envelope> --entrada <review_input> --repo <wt> [--catalogo]`:** devolve `{pronto_revisao, avaliado_em_head, rodada, tentativa, bloqueios, escalonar, correcoes_total_issue, correcoes_ciclo, ciclo: {id, fonte}, catalogo_versao}`. O `--historico` antigo continua para os testes da #134, mas sempre acrescenta `historico-nao-verificado`.
- **`store snapshot --custodia … --issue … --serie … [--remoto …] --saida <pasta>`:** `estado` é `ok`, `ok-sem-ancora-previa`, `ausente-comprovado`, `inacessivel`, `corrompido`, `reescrito`, `ambiguo`, `lacuna`, `pendente`, `desatualizado` ou `sem-ancora`. O manifesto registra a execução que o produziu, a custódia, o remoto, o tip, a marca d'água e o SHA-256 de cada arquivo e do conjunto.
- **`store reserve [--retomar]`, `store put --reserva <nonce> [--classificacao <saída do classify>]`, `store reconcile`;** saídas 12 (`pendente`), 13 (`desatualizado`) e 14 (`sem-ancora`), pela D19.
- **`store reserve --marcar concluida --bruto <arquivo> [--execucao <saída do extract>] [--entrada <review_input> --classificacao <saída do classify> --repo <wt>] [--remoto <url>]` (D38, D40):** custodia, além do bruto, a classificação e a referência da evidência de execução da tentativa. O `put --reserva` usa o que foi custodiado, sem novo `classify`.
- **`store reserve --marcar concluida --sem-bruto --execucao <saída do extract> --artefato <transcrição> --entrada <review_input> --classificacao <saída do classify> --repo <wt>` (D43):** só passa a reserva a `concluida` com todas as condições da D43; sem alguma delas, recusa e a reserva fica `lancada`. O `put --reserva` seguinte grava o envelope `malformado` com `execucao-sem-bruto`.
- **`review-input.py build --issue <n> --wt <wt> [--pr <n>] --saida <arquivo>`;** `review-input.py decide --put-saida <código> --gate <arquivo> --modo <modo> --regra-atual <pronto|nao>`, que devolve `{acao, efeitos_legado}`; `efeitos_legado` é sempre `[]` em `sombra`.
- **`review-execution.py extract --harness <h> --nonce <n> --saida-bruto <arquivo> --saida-execucao <arquivo>`.**
- **`review_input` v1 (aditivo, sem mudar a `version`):** `ciclo` (`{id, abertura: {comentario_id, autor, criado_em, sha256_corpo} | null, fonte}`, opcional no esquema histórico e exigido pelo gate); `ponteiros_publicados`; `labels` aceita também `precisa-info` e `spec-aprovada`, e `null` quando a leitura falha; `execucao` ganha as dimensões de D15 como `{valor, fonte, natureza, versao, origem}`; `nonce`; `aprovacao` (D20: `{evento: {id, ator, criado_em} | null, aprovador_permissao, pedido: {comentario_id, criado_em, atualizado_em, commit, blob} | null, blob_existe, revogada, substituida}`, cada `null` uma leitura que falhou); `execucao.evidencia` (D40: `{sha256, artefato_sha256, bruto_sha256, nonce, sessao, rodada, tentativa}`, opcional no esquema e exigida pelo `decide` para a `concordancia`).
- **Arquivos de custódia fixados na 262.1:** reserva em `…/issue-N/serie-<cod>/reservas/<nonce>.json` (`{kind: "review_reserva", version: 1, nonce, issue, serie, rodada, tentativa, estado, envelope_sha256}`); âncora em `<custódia>/fabrica/revisoes/ancora-<issue>-<serie>.json`, com sufixo `-origem-<hash>` para o remoto; registro do snapshot vigente em `snapshot-<issue>-<serie>-<destino>.json`.
- **Extensões fixadas no portão de 2026-11-30:**
  - arquivos laterais da reserva, fora do formato publicado dela: `<nonce>.classificacao` (D38) e `<nonce>.execucao` (D40), gravados com escrita exclusiva;
  - arquivo lateral `<nonce>.artefato` (D43): a cópia do artefato nativo, com escrita exclusiva e permissão 0600. Ele nunca é publicado nem entra no envelope ou na projeção;
  - campo `inicio` da âncora (D39): `ausente-comprovado` ou `sem-ancora-previa`; a âncora antiga sem o campo é tratada como `sem-ancora-previa`.

### Decisões
- **D1, divisão interna (recomendação da triagem):** quatro etapas numa branch e num PR, com revisão preventiva do desenho ao fim da 262.1, antes de qualquer integração. Alternativa descartada: quatro issues, que multiplicariam ciclos de spec e revisão.
- **D2, modos do gate (recomendação da triagem):** `sombra` no PR de implementação e `concordancia` só num PR de ativação separado (CA27; refinado por D11). Alternativa descartada: ativar no PR de implementação, o que viola o D15 da SPEC-134.
- **D3, ativação global:** um único modo para os três harnesses. A `concordancia` exige o suporte nativo comprovado em todos (D15), e fixtures sintéticas não bastam. A paridade é preservada: nenhum harness fica com um portão mais fraco que outro. Alternativa descartada: ativação por harness, que criaria comportamentos diferentes para o mesmo contrato.
- **D4, contagem por ciclo (detalhada por D14):** os ciclos separam os pedidos humanos das correções automáticas. A contagem do CA9 da SPEC-134 vale dentro do ciclo, e o ciclo só aumenta. Os pedidos humanos continuam sem consumir o orçamento das correções automáticas, como no passo 2 do `revisar`. Alternativa descartada: só os fatos, que faria os ajustes pedidos pelo usuário consumirem o orçamento e mudaria o comportamento atual (G10).
- **D5, publicação remota real (detalhada por D17):** `https` só para o `origin` do próprio repositório, com o credential helper do `gh` passado explicitamente pelo script e o resto do git ainda sem configuração global. O push vai só para `refs/heads/fabrica-revisoes` e é conferido depois. Isso ajusta o "Destino efetivo" do ADR 0027. Alternativa descartada: liberar a configuração global do git, que reabriria hooks e redirecionamentos.
- **D6, reserva e reconciliação (detalhada por D13):** a reserva é gravada antes do lançamento e fechada pelo `put`. Uma reserva aberta bloqueia, e a reconciliação tem autoridade limitada. Isso torna detectável a tentativa que nunca chegou ao núcleo (a lacuna declarada no D14 da SPEC-134). Alternativa descartada: confiar só na disciplina da coordenação.
- **D7, projeção em repositório não privado (ampliada por D17 a todo texto, não só a `seguranca`):** o texto livre de `seguranca` vai como `<restrito>` também no PR, mesmo critério da `fabrica-revisoes`. É mais restritivo que hoje, em que o `revisor` publica tudo no PR. Alternativa descartada: manter, o que exporia vulnerabilidades ainda não corrigidas em repositório público, como a própria fábrica.
- **D8, bruto pelo artefato nativo (detalhado por D15):** o bruto e a identidade saem da transcrição do subagente, e não do texto que o modelo coordenador repassa. Isso impede a coordenação de fabricar o resultado. Alternativa descartada: o modelo grava a resposta do subagente num arquivo.
- **D9, política lida da `main` (recomendação da triagem).** Alternativa descartada: ler da branch do PR, que deixaria o próprio PR liberar a publicação.
- **D10, `review_input` aditivo na `version` 1:** não há consumidor operacional ainda, e os envelopes históricos revalidam com a própria entrada. Alternativa descartada: `version` 2, que exigiria migração sem ganho.
- **D11, sombra sem autoridade:** em `sombra`, o núcleo só observa, guarda, projeta e registra. Nenhuma falha dele muda label, orçamento, `escalonado` ou rodada do legado, mas a confidencialidade vale igual. Em `concordancia`, a falha é fechada e o gate só restringe. Ver a matriz por modo e tipo de falha. Alternativa descartada: a sombra que escala em falha, o que daria autoridade ao núcleo antes da comprovação.
- **D12, âncora e ponteiros:** a atualidade do histórico se ancora na marca d'água local e nos ponteiros publicados nos comentários. Sem âncora e com histórico conhecido, o estado é `sem-ancora`, e a perda local nunca vira primeira rodada. O runner sem publicação não opera em `concordancia` depois da primeira rodada. O limite do mesmo UID é declarado. Alternativas descartadas: assinatura digital ou banco, sem necessidade demonstrada diante do limite do mesmo UID, que eles também não resolveriam sem uma chave fora do alcance do agente.
- **D13, estados da reserva:** a reserva passa por `reservada`, `lancada`, `concluida`, `persistindo`, `persistida`, `fechada` ou `abandonada`, com recuperação idempotente onde há artefato. A reconciliação só abandona, nunca autoriza nem reinicia orçamento, e é sinalizada no PR. Um hook a recusa vindo do agente, como camada defensiva. Alternativa descartada: confiar na ausência do comando no texto da skill.
- **D14, ciclos:** uma **solicitação humana válida** é um comentário ou review do PR que:
  - é "comentário do usuário" pelo `estados.md` (sem marcador `fabrica:`) e é posterior à referência da âncora `fabrica:revisar` anterior;
  - tem autor com permissão `admin`, `maintain` ou `write`;
  - foi classificado como **ajuste** pelo passo 2 do `revisar` e registrado como processado na resposta `fabrica:revisar` seguinte (ID do comentário, SHA-256 do corpo, ação e commit);
  - não foi usado por outro ciclo.

  O ciclo abre na primeira rodada depois desse registro, e:
  - a abertura é idempotente (mesmo comentário, mesmo ciclo);
  - comentário editado vale pelo `created_at` e pelo corpo registrado no processamento;
  - comentário apagado depois do registro não desfaz o ciclo;
  - comentário repetido (mesmo SHA-256 de corpo) não abre ciclo novo;
  - pedido `nao-procede` ou `mudanca-de-escopo` não abre ciclo;
  - a coordenação não abre ciclo sem essa cadeia, e o gate confere (`entrada-incoerente`).

  O total acumulado de correções da issue, as correções automáticas do ciclo, a identidade do ciclo e a fonte da autorização ficam separados, e o histórico diagnóstico nunca é apagado. Limite declarado: a mesma conta pode escrever um comentário que parece do usuário. Alternativa descartada: o último comentário do usuário como reinício.
- **D15, conclusão do julgador:** a identidade, a atribuição, a conclusão, a integridade e a validade são dimensões separadas, cada uma com evidência própria (tabela de D15). `succeeded` exige sinais positivos, nunca a ausência de falha. Cada evidência registra a natureza, a versão e a origem. Fixtures sintéticas não comprovam suporte nativo. Alternativa descartada: o `nonce` mais a última mensagem como prova de conclusão.
- **D16, aprovação pela timeline:** a aprovação é o evento `labeled` de `spec-aprovada` por um aprovador autorizado, ligado ao último pedido `fabrica:spec` sem edição posterior. O pedido não é a aprovação, e a branch não atesta a própria aprovação. Revogação ou substituição posterior derrubam a aprovação, e um registro insuficiente dá `spec-indeterminada`. O processo legado de aprovação não muda. Alternativa descartada: ler a aprovação do histórico da spec na branch.
- **D17, projeção única sanitizada e `https` controlado:** toda projeção nova passa pelo `render` com a tabela de D17, para todo texto. O Markdown do julgador nunca é publicado pelo núcleo. A publicação `https` exige todas as condições de D17, e a prova real é condicionada. Alternativa descartada: restringir só `seguranca`.
- **D18, janela da label:** revalidação imediatamente anterior, verificação imediatamente posterior e compensação, com o risco residual declarado. Sem fencing, que fica para D1 e D2 da evolução da fábrica. Alternativa descartada: tratar a releitura como atômica.

- **D19, códigos de saída 13 e 14:** o `store snapshot` sai com 12 (`pendente`), 13 (`desatualizado`) e 14 (`sem-ancora`). O `store get`, `latest` e `put` que leem o histórico ancorado usam os mesmos códigos quando o estado se aplica.
  - Esses números são códigos de saída do processo, não códigos do catálogo do gate. O gate sempre traduz o estado do snapshot no código do catálogo (`tentativa-pendente`, `historico-desatualizado`, `historico-sem-ancora`) e sai com 0.
  - A coordenação (262.2) trata 12, 13 e 14 como "não autorizado": em `sombra`, registra a observação como indisponível (D11); em `concordancia`, não aplica label nem abre rodada nova. Só o `reconcile` (D13) muda o estado 12.
- **D20, `spec_aprovada` e `aprovacao` separados:**
  - **Histórico:** o `spec_aprovada` guarda a identidade normativa ligada ao julgamento (path, commit, blob e CAs). Ele não muda entre o julgamento e o gate e é comparado com o `resultado.spec.aprovada`.
  - **Atualizável:** o `aprovacao` traz as evidências de aprovação e o estado verificável delas (evento, aprovador, pedido, blob, revogação e substituição). É observação fresca, relida no gate.
  - Uma aprovação posterior para outro blob não valida um julgamento antigo (`spec-diverge`). Revogação, substituição ou evidência insuficiente bloqueiam (`spec-nao-aprovada` ou `spec-indeterminada`).
- **D21, `ponteiros_publicados` atualizável e monotônico:** os ponteiros são observação fresca, mas a nova observação nunca apaga a anterior. A âncora guarda os ponteiros já vistos, e o gate detecta:
  - ponteiro desaparecido (estava na âncora e não está mais): `historico-corrompido`;
  - ponteiro conflitante (mesmo caminho com outro SHA-256): `historico-corrompido`;
  - histórico omitido (ponteiro sem o envelope no snapshot): `historico-corrompido`;
  - atualização incompleta (leitura parcial ou `null`): `historico-nao-verificado`;
  - regressão da referência observada (menos tentativas ou tip anterior): `historico-desatualizado`.
- **D22, classificação no `store put`:** confirma o CA7 original. O `store put --classificacao` registra como `julgamento-invalido` a tentativa incompatível com o `classify` determinístico, e o gate recalcula e verifica de novo.
  - Uma tentativa conhecida como incompatível nunca é persistida ou recuperada como julgamento válido, nem selecionada como anterior válida.
  - O `put`, o `validate` e o gate usam a mesma função `classificar`, sem segunda implementação.
  - A integração entra na 262.2. Alternativa descartada: barrar só no gate, porque deixaria a tentativa incompatível valer como anterior.
- **D23, limite de correções conservador:** `limite-correcoes` também vale quando o resultado é inválido ou ausente. Ficam distintos:
  - **correção automática do candidato:** é o que o orçamento esgotado impede;
  - **nova tentativa de julgamento do mesmo candidato:** não é impedida pelo orçamento, só pelo limite de tentativas inválidas (duas invalidezes seguidas na rodada escalam, CA17), contado à parte;
  - **escalonamento:** `escalonar: true` só pede a decisão humana e não fabrica achado, severidade nem veredito;
  - **ausência de julgamento válido:** bloqueia por `resultado-invalido`, com ou sem `limite-correcoes`.
- **D24, P5 sem enfraquecimento:** os valores gravados não concedem autoridade, não reiniciam o orçamento e não mudam fatos do git nem transições verificadas. Só o recálculo dos fatos pode produzir `limite-correcoes`. A propriedade compara a saída com a do recálculo sobre os mesmos fatos, nunca com a gravada.
- **D25, saídas do gate:** 0 é avaliação concluída, qualquer que seja a decisão; 2 é uso incorreto; 6 é falha interna que impede concluir.
  - Falhas previstas pelo catálogo (leitura ilegível, campo ausente, store indisponível) continuam como avaliação concluída com bloqueio, nunca como 6.
  - Para a coordenação, não autorizam: saída diferente de 0, JSON ausente ou inválido, e resultado sem identidade verificável (`avaliado_em_head`, `rodada`, `tentativa` e `catalogo_versao` coerentes com a entrada).
- **D26, concorrência e monotonicidade da âncora:** a substituição atômica sozinha não impede a perda de uma atualização concorrente. Na 262.2, a atualização da âncora e das reservas passa por uma trava local por série (arquivo de trava exclusivo na custódia, ou mecanismo equivalente), com leitura, união e gravação dentro da trava. A 262.2 demonstra que:
  - duas atualizações concorrentes não eliminam observações já registradas;
  - a âncora não regride;
  - uma atualização antiga não sobrescreve uma mais recente;
  - uma interrupção não restaura autorização anterior;
  - a continuidade incerta bloqueia;
  - as reservas concorrentes respeitam D13 e a D14 da SPEC-134.

  O limite é declarado: a trava vale entre processos do mesmo clone e da mesma custódia. Entre clones, máquinas e runners, a convergência depende dos ponteiros publicados e do `put` remoto (D12), sem fencing. O fencing distribuído fica para D1 e D2 da evolução da fábrica.

- **D27, superação depois da reconciliação:** fica o comportamento do gate. Uma tentativa posterior na mesma rodada dá `tentativa-superada`; numa rodada posterior, `rodada-superada`; uma reserva aberta, `tentativa-pendente`. O gate não muda só para emitir `tentativa-superada` onde `rodada-superada` é o correto. O abandono de reserva não concede nem restaura autorização. I1 e P4 ficam. O texto do CA15 segue esta decisão (D42).
- **D28, trava ocupada:** a falha de aquisição da trava sai com 6, sem código de saída novo. O diagnóstico separa contenção, prazo esgotado, acesso negado e falha interna. Nada espera sem limite, nada prossegue sem exclusividade e nenhuma trava de outro processo é removida. A coordenação trata a falha como não autorização; em `sombra`, só registra.
- **D29, regressão dos ponteiros:** confirma a leitura da D21. Ponteiro desaparecido, conflitante ou sem envelope dá `historico-corrompido`; marca d'água ou tip abaixo da âncora, `historico-desatualizado`; coleta parcial, `historico-nao-verificado`. Uma observação mais recente nunca apaga evidência anterior.
- **D30, publicação de reservas:** o HTTPS real continua proibido. O contrato de publicação das reservas da D13 é demonstrado offline, com transporte simulado e repositório local. A parcela que faltar fica registrada como pendência do CA14, sem declarar o requisito atendido e sem transferi-lo em silêncio para a 262.3. Nenhum clone, máquina ou runner sem continuidade comprovável opera em `concordancia`: a continuidade não informada é `incerta`.
- **D31, confidencialidade sem regra artificial:** o regex de segredos de produção não leva prefixos só para os testes. Os testes plantam valores sintéticos sem prefixo reconhecido, em campos não autorizados, chaves, textos livres e estruturas aninhadas, nas oito projeções. A ausência desses valores vem da classificação por campo, tipo e política de exposição, e um controle com o regex desligado mostra isso. Os controles positivos (códigos, enums, SHAs, IDs e caminhos permitidos) ficam.
- **D32, CA6 integrado:** o CA6 também é demonstrado pelas interfaces reais, offline e na ordem existente (`build`, reserva, custódia, `classify`, `put`, `snapshot`, `gate` e `decide`), com `gh` simulado e repositório temporário: controle positivo, revogação, divergência do blob normativo e continuidade insuficiente. A execução é declarada sintética e não prova conformidade nativa.
- **D33, CA14 pendente:** a publicação remota das reservas é obrigação explícita e pendente. A trava local não é garantia distribuída. Continuidade incerta não autoriza `concordancia`; a ausência de evidência remota não vale como ausência de reservas; nenhum clone ou runner declara continuidade comprovada pela trava de outro clone; a `sombra` não ganha autoridade. Fechar o CA14 é pré-requisito de qualquer ativação cujo escopo dependa de continuidade entre clones ou máquinas.
- **D34, decisões do handoff da 262.3:** as sete propostas pendentes (linha `Pedido processado`, identidade do `fabrica:spec`, classificação custodiada, `ok-sem-ancora-previa`, evidência de execução, CA14 e texto do CA15) foram apresentadas e decididas pelas D36–D42. Nenhuma ausência de evidência vale como autorização, e nenhum marcador é inventado.
- **D35, referência normativa:** a referência normativa consolidada é publicada sem a implementação. O commit normativo fica antes dos commits de implementação, a branch remota avança só por fast-forward e sem force push, os checkpoints antigos ficam, e o comentário `fabrica:spec` novo cita o commit e o blob desse commit. A estratégia de integração com a baseline nova é aprovada à parte, num portão próprio.
- **D36, `Pedido processado`:** o registro estruturado é a linha do `RE_PROCESSADO` do `review-input.py` (`**Pedido processado:** <comentario|review|linha>#<id> sha256 <hex64> acao <ajuste|nao-procede|mudanca-de-escopo> commit <sha|->`), escrita no comentário `fabrica:revisar`. A linha `Pedidos lidos até` e a semântica dela ficam.
  - O registro não basta como prova de autorização: só um ajuste que cumpre todas as condições da D14 abre um ciclo novo.
  - `nao-procede`, `mudanca-de-escopo`, pedido ausente, editado, sem identidade suficiente ou já usado não abrem ciclo.
  - Os registros históricos sem a linha ficam conservadores: não abrem ciclo.
  - O produtor é da 262.3.
- **D37, identidade normativa no `fabrica:spec`:** o comentário passa a trazer o commit completo, o blob completo e o permalink da spec naquele commit.
  - Identidades explícitas incompatíveis entre si bloqueiam.
  - Nenhuma identidade é deduzida depois, pelo horário ou pelo link da branch; os comentários históricos insuficientes ficam `spec-indeterminada`.
  - Revogação, substituição, edição e divergência seguem a D16 e a D20.
  - O produtor é da 262.3.
- **D38, classificação custodiada:** a classificação fica ligada à reserva da tentativa.
  - **Momento:** a classificação só é fixada quando as entradas dela existem, isto é, depois do `review_input` com a execução e do `classify`. Na sequência real, isso é a passagem a `concluida` (`store reserve --marcar concluida`), antes de qualquer `put`.
  - **O que fica custodiado:** a classificação canônica, o SHA-256 dela, o SHA-256 da entrada canônica e o contexto (o conjunto das tentativas anteriores à reservada, com o SHA-256 de cada uma e do conjunto), ligados ao `nonce`, à rodada e à tentativa.
  - **Recuperação:** o `put --reserva` usa a classificação custodiada, sem novo julgamento e sem novo `classify` da coordenação. Ele confere a entrada e o contexto; o histórico posterior à tentativa pode ter avançado.
  - **Sem confiar no hash:** o `put` recalcula pela mesma função `classificar`, sobre o contexto fixado, e a divergência registra `julgamento-invalido` (D22). O hash prova só a custódia, não a correção. P5 fica.
  - **Falha fechada:** classificação adulterada, de outra tentativa ou incompleta, ou contexto anterior alterado, sai com 4. Uma entrada diferente, ou uma `--classificacao` informada diferente da custodiada, sai com 3. Nos dois casos a reserva fica aberta.
  - **Reserva antiga:** sem a classificação custodiada, vale a D22 como antes; nada é tratado como recuperado.
  - A autoridade atual continua dependendo da continuidade e do estado atual, recalculados pelo gate.
- **D39, âncora inicial:** `ok-sem-ancora-previa` não autoriza a `concordancia`, nem com `--continuidade comprovada` declarada pela coordenação.
  - Em `sombra`, só registro: `efeitos_legado: []` e `autoriza: false`.
  - A âncora guarda o `inicio`: `ausente-comprovado` quando a série começou sem histórico, ou `sem-ancora-previa` quando foi criada sobre um histórico já existente. As atualizações preservam o `inicio`, e a âncora antiga sem o campo é tratada como `sem-ancora-previa`.
  - Enquanto o `inicio` não for `ausente-comprovado`, todo snapshot da série sai `ok-sem-ancora-previa`. Uma segunda leitura, um `put` seguinte ou a recriação da âncora não transformam ausência de prova histórica em continuidade comprovada.
  - O catálogo do gate não muda: a restrição vale no `decide`, que é onde a `concordancia` autoriza.
  - O bootstrap com evidência remota continua dependente do CA14.
- **D40, evidência de execução:** o `review_input.execucao` ganha uma referência compacta à evidência custodiada, `evidencia`, sem copiar as dimensões da D15. Ela separa:
  - o hash do artefato nativo (`artefato_sha256`) e o do bruto extraído (`bruto_sha256`);
  - a identidade criptográfica da evidência estruturada (`sha256`, o SHA-256 canônico da saída do `extract`, calculado pelo `build` a partir do arquivo lido, e não declarado pelo produtor);
  - a ligação com a reserva, a sessão e a tentativa (`nonce`, `sessao`, `rodada`, `tentativa`).

  Fonte, `id` e `status` sozinhos não bastam. Regras:
  - o `build` só preenche `evidencia` com a reserva e com o `nonce` do arquivo igual ao dela;
  - a passagem a `concluida` custodia a referência, e o `put --reserva` recusa (3) uma entrada cuja referência diverge da custodiada;
  - o gate confere a referência presente contra o envelope e a entrada: o `bruto_sha256` contra o `sha256_bruto` do envelope, o `nonce`, a rodada e a tentativa. A inconsistência dá `execucao-nao-confirmada`, e a diferença entre a entrada julgada e a atual, `entrada-divergente:execucao`;
  - o `decide` só autoriza a `concordancia` com a referência completa e coerente com o `review_input`;
  - os envelopes antigos sem o campo continuam legíveis, mas não ganham autoridade retroativa;
  - os três harnesses continuam `suporte: nao-comprovado`, e nenhuma prova nativa é feita.
- **D41, CA14 na #262:** a publicação remota das reservas continua pendente e obrigatória nesta issue. A continuidade distribuída não é declarada comprovada, e o transporte HTTPS real não é implementado. A conformidade operacional depende do fechamento do CA14 quando o escopo exige continuidade entre clones, máquinas ou runners.
- **D42, texto do CA15:** o CA15 segue a D27. O gate não muda só para trocar um código já correto.
- **D43, tentativa inválida sem bruto:** a reserva `lancada` cujo `extract` não produziu bruto pode ser registrada e encerrada como tentativa inválida, sem reconciliação, só quando todas as condições abaixo valem juntas. A decisão vem do aceite manual CA20/CA21 de 2026-11-30: um formato de transcrição não reconhecido deixou a reserva aberta, e o núcleo ficou indisponível no resto da série.
  - **Condições (todas):**
    1. **Atribuição inequívoca à sessão, à reserva, ao `nonce`, à rodada e à tentativa:**
       - o artefato fica sob o diretório da sessão `CLAUDE_CODE_SESSION_ID`;
       - a primeira mensagem do usuário no subagente contém o `nonce` da reserva `lancada`, e o `timestamp` dela é posterior ao `lancada_em`;
       - todas as linhas que trazem `sessionId` ou `agentId` têm a mesma sessão e um só agente;
       - a rodada e a tentativa são as da reserva, e o `review_input` foi montado com ela (`build --reserva`, D40).
    2. **Encerramento positivo da execução:** o resultado da ferramenta Agent foi devolvido à sessão pai para aquele `agentId`, sem erro (sinal de D15). A ausência de falha não basta.
    3. **Artefato custodiado e verificável:**
       - a cópia do artefato nativo fica na custódia;
       - o SHA-256 dela é igual ao `sha256_transcricao` da execução e ao `artefato_sha256` da referência de D40;
       - a releitura da cópia pelo mesmo leitor reproduz a mesma atribuição e o mesmo motivo de falha.
    4. **Nenhum candidato conflitante:** um único subagente da sessão tem o `nonce`, e todos os candidatos foram lidos, sem nenhum ilegível.
    5. **Falha de extração registrada:**
       - a saída do `extract` tem `status: null` e nenhum bruto;
       - os motivos de falha vêm só da lista fechada `formato-desconhecido`, `bloco-ausente` e `blocos-multiplos`, que são falhas determinísticas sobre um artefato completo;
       - qualquer outro motivo derruba a condição.
    6. **Recuperação idempotente:**
       - repetir qualquer passo dá o mesmo estado e o mesmo envelope;
       - a retomada em `concluida`, `persistindo` ou `persistida` refaz o `put` pelo que foi custodiado, sem chamar o julgador nem o `extract` de novo;
       - outro conteúdo para a mesma tentativa sai com 3.
  - **Continuam pendentes até a reconciliação humana (D13):**
    - artefato ausente ou ambíguo;
    - subagente ainda ativo ou sem retorno à sessão pai;
    - leitura que falha ou transitória (`fonte-indisponivel` ou candidato ilegível);
    - artefato truncado;
    - sessão, reserva ou atribuição divergentes;
    - custódia não comprovada (cópia ausente ou SHA-256 diferente).

    Nenhuma dessas situações é presumida como falha de extração.
  - **Registro:**
    - pela `store reserve --marcar concluida --sem-bruto`, a reserva passa a `concluida` com a cópia do artefato, a evidência de execução (D40) e a classificação (D38);
    - o `store put --reserva <nonce>` grava um envelope `review_attempt` com estes campos:
      - `estado: malformado`;
      - `motivos: ["execucao-sem-bruto", <motivo do extract>]`;
      - `resultado: null`;
      - `falha: {codigos: <os mesmos>, tamanho_bruto: 0}`;
      - `sha256_bruto` igual ao SHA-256 de zero bytes.
    - depois, o `put` fecha a reserva (`persistindo`, `persistida` e `fechada`).
  - **Por que `malformado` e `execucao-sem-bruto`:**
    - o bruto que chega ao `store` é a sequência vazia, que não é JSON. Esse é exatamente o `malformado` do ADR 0027 ("JSON inválido ou fora do esquema", com registro de falha) e do CA7 da SPEC-134;
    - os outros estados não cabem:
      - `valido` e `julgamento-invalido` exigem um Review Result estruturalmente válido;
      - `parcial` afirmaria um teto que não foi observado;
      - `versao-desconhecida` exige um objeto lido com `kind` ou `version` desconhecidos;
      - `recusado-confidencialidade` é só do segredo (D12) e tem esquema fechado;
    - o envelope atual já comporta o registro: o `estado` está no enum, `motivos` e `falha.codigos` são listas de texto, `tamanho_bruto` aceita 0, e o hash de zero bytes tem o formato exigido;
    - o leitor recalcula `malformado` como `malformado`, porque o estado gravado só restringe (P5);
    - `execucao-sem-bruto` separa, na auditoria, a falha da extração do JSON inválido escrito pelo julgador. É motivo do envelope, não código do catálogo do gate, que não muda;
    - **sem mudança de esquema:** o envelope, a reserva publicada, o `review_input` e a saída do `extract` ficam como estão. O único acréscimo é o arquivo lateral `<nonce>.artefato`, fora do formato publicado, como os de D38 e D40.
  - **Sem autoridade e sem efeito novo:**
    - **Autoridade:**
      - o envelope nunca é `valido` e nunca é selecionado como anterior válido. Não fornece IDs nem evidência (D22, ADR 0027);
      - o gate dá `resultado-invalido` e `execucao-nao-confirmada` (I7, I8), e a evidência sem bruto não é coerente (D40);
      - como tentativa posterior, ela supera as anteriores (`tentativa-superada` ou `rodada-superada`; D27, I1, P4). Nenhum julgamento anterior é restaurado ou volta a autorizar.
    - **Contagem:**
      - a tentativa entra no histórico, na âncora e nas transições de head da contagem, como qualquer tentativa;
      - não conta como correção, não abre ciclo nem rodada e não reinicia orçamento (D14, D23).
    - **Por modo:**
      - em `sombra`, `efeitos_legado: []`. O legado não muda, e o núcleo não chama o julgador de novo (D11);
      - em `concordancia`, vale a linha já existente do julgador inválido: repete na mesma rodada na 1ª vez e vai a `escalonado` na 2ª, sem `pronto-revisao`.
  - **Não é reconciliação:**
    - a D43 não usa `abandonada` nem `store reconcile` e não amplia a autoridade do agente;
    - sem todas as condições, a reserva fica como está;
    - limite declarado: com o mesmo UID, um processo pode fabricar artefato e custódia de forma coordenada (D12, D13).
  - **Alcance:**
    - vale para o leitor do Claude Code;
    - os leitores sintéticos do OpenCode e do Antigravity (CA13) ficam fora, porque não têm o sinal positivo de encerramento;
    - o reconhecimento de formatos novos continua sendo um ajuste do leitor (D15), e a D43 não o substitui.

Nesta spec, `Dn` sem qualificação é uma decisão desta spec. As decisões da SPEC-134 aparecem como "D14 da SPEC-134" e "D15 da SPEC-134".

### Ajuste proposto aos ADRs (aplicado na implementação, depois da aprovação; os dois seguem `proposto`)
1. **ADR 0024, seção 9 (gate):** o catálogo de bloqueios versão 1 substitui a referência à lista do CA8 da SPEC-134, acrescido de I1 (só a última tentativa autoriza), P4 (sem restauração), P8 (sem transferência) e dos modos `sombra` e `concordancia`.
2. **ADR 0024, seção 2:** as dimensões de identidade e conclusão da execução por harness (D15), o bruto pelo artefato nativo (D8) e a fonte da aprovação (D16).
4. **ADR 0024, seção 9:** a matriz por modo (D11) e a janela da label (D18).
3. **ADR 0027:** o snapshot verificado com âncora e ponteiros (D12), os estados da reserva e a reconciliação de autoridade limitada (D13), o destino `https` controlado (D17), a política em `.fabrica/revisoes.json` lida da `main` (D9), a saída 12 e a remoção da frase "Até a #262, o script só aceita um remoto local de teste".
5. **ADR 0027 (D38, D39, D41):** a classificação custodiada na reserva, o `inicio` da âncora e a pendência da publicação remota das reservas.
6. **ADR 0024, seção 9 (D40):** a referência compacta da evidência de execução, além de fonte, `id` e `status`.
7. **ADR 0027 (D43):** a passagem de `lancada` a `concluida` sem bruto, com as condições da D43, e o motivo `execucao-sem-bruto` no estado `malformado`.

**Relação com os ADRs no portão de 2026-11-30 (D35):** este portão não altera o ADR 0024 nem o ADR 0027, e os dois seguem `proposto`. As D27–D42 não contradizem o texto vigente deles:
- a D40 só restringe a seção 9 do ADR 0024 (execução sem evidência vinculada não autoriza);
- a D37 preenche o ponto deixado em aberto na seção 2 do ADR 0024 (quem registra a identidade aprovada);
- a D38 e a D39 detalham a idempotência e a continuidade do ADR 0027 sem mudar o formato publicado dos envelopes;
- a D43 usa o estado `malformado` do ADR 0027 como ele está (JSON inválido, com registro de falha) e acrescenta uma transição à reserva, sem mudar o formato publicado dela nem o dos envelopes.

Os itens 1–6 acima são aplicados com a 262.3, e o item 7 com a implementação da D43, cada um depois de aprovação própria.

**Fontes da documentação:**
- `gh 2.105.0`: `gh api --help` (`--jq`, `--method`) e `gh pr view --help` (`comments`, `headRefOid`, `number`).
- Formato da transcrição de subagente do Claude Code: observado num arquivo local desta máquina (`agentId`, `isSidechain`, `message`, `sessionId`), não verificado como contrato estável.
- OpenCode e Antigravity: não verificada (CA13).

**ADR:** nenhum novo; só o ajuste aos ADRs 0024 e 0027.

## Testes
- **Unitários e de propriedade (262.1):** `bash scripts/test-review-result.sh`. Ele chama `python3 scripts/test-review-gate-properties.py`, que enumera as 1.728 séries, roda as 10.000 aleatórias com semente fixa e testa todos os pares da matriz em processo, sem `git` nem rede para o núcleo da propriedade. Alvo: menos de 60 s no CI.
- **Coordenação (262.2):** `bash scripts/test-review-input.sh` e `bash scripts/test-review-execution.sh`, com o `gh` falso (`FABRICA_GH_BIN`), repositórios e `origin` bare temporários e as fixtures de transcrição.
- **Integração (262.3):** `bash scripts/test-revisor-agent.sh`, `bash scripts/test-revisar-coordenacao.sh` e `python3 codex/test-codex.py`, offline. A verificação manual com `claude --plugin-dir` numa issue e num PR de teste é condicionada.
- **Sintético × real:** os testes de publicação `https`, de transcrição e de timeline usam `gh` falso e fixtures `natureza: sintetica`. Nenhum teste publica dados reais de revisão.
- **Conformidade (262.4):** o `conformidade.json` conferido pelo `test-review-result.sh`. O eval `test-revisor-quality.sh` só roda com autorização.
- **Reuso:** um teste só cita como evidência uma fixture produzida no mesmo head. As fixtures da #134 continuam valendo, e as que mudam ganham o motivo no `README.md` delas.

## Checklist de revisão preventiva (ao fim da 262.1, antes de integrar)
Para revisão proporcional e sem julgamento autenticado novo, salvo autorização:
1. Cada código do catálogo tem fixture isolada, e nenhum código sai do texto da entrada.
2. CA1 e CA2 passam, e o teste de regressão de G1 falha no `1bcd977` (prova de que testa o defeito).
3. A propriedade P4 cobre todas as séries de até 3 tentativas, e a semente aleatória aparece na saída.
4. O snapshot recusa uma pasta adulterada (apagar, acrescentar ou alterar um arquivo), o manifesto reconstruído, o snapshot antigo coerente e o rollback do tip.
5. Nenhum caminho do gate lança exceção não tratada (P7); o `--historico` antigo sempre bloqueia.
6. O `entrada-divergente` cobre todos os campos não frescos, e a lista dos frescos está fechada.
7. O `classify` recalculado no gate é o mesmo do `store`, sem segunda implementação.
8. O diff da 262.1 só toca `scripts/review-result.py`, os testes e as fixtures.
9. Nenhum arquivo da #253 está no diff (`git diff --name-only origin/main... -- scripts/stage-usage.py skills/metricas`).
10. Em `sombra`, o `decide` devolve `efeitos_legado: []` para toda falha (D11).
11. O consumo da etapa está registrado na linha de custo do handoff.

## Passos de produção
nenhum

## Riscos e dúvidas
- **Formato da transcrição do Claude Code:** não é contrato público. Uma mudança faz o gate bloquear (fechado), sem autorizar indevidamente, e exige ajuste do leitor.
- **OpenCode e Antigravity sem fonte nativa:** pelo D3, impedem a ativação. Nesse caso, a issue termina em `sombra`, e a ativação espera a B3.
- **Dispatcher sem publicação:** o runner é descartável, e a custódia, a âncora e as reservas somem no fim do job. Em `concordancia`, ele só opera na primeira rodada comprovadamente ausente e escala nas outras (D12).
- **Limites de confiança (residuais):**
  - **mesmo UID e mesma conta:** um processo do usuário pode reescrever a custódia, a âncora e os comentários, e escrever um comentário que parece do usuário. A fábrica detecta erro e acidente, não adulteração coordenada (D12, D13, D14);
  - **credencial do `gh`:** não é limitada à `fabrica-revisoes` (D17);
  - **janela da label:** segundos entre a revalidação e a verificação, e depois disso até a próxima execução (D18);
  - **sombra:** o legado continua publicando o Markdown do revisor no PR, com o risco de hoje (D17).
- **Mais escalonamentos em `concordancia`:** a sobreposição da base passa a exigir julgamento (G12), e a falta de fonte bloqueia.
- **Conflitos com a #253:**
  - `AGENTS.md` e `version` (conflito textual trivial, resolvido por merge da `main`);
  - leitura dos logs de sessão do Claude Code, também feita pelo `stage-usage.py`;
  - semântica de "modelo observado" e "modelo configurado", também usada na linha de custo.

  A #262 não altera os arquivos da #253, e os leitores de logs não são unificados nesta entrega (nota de interface abaixo).
- **Conflito com a #258:** `codex/resources.json`, que só muda se o build exigir.
- **Versão:** a #253 corre em paralelo, então o incremento é decidido pela `main` efetiva no portão de publicação (CA24).
- **Tamanho:** G, acima de 2 dias. As quatro etapas mantêm o desenho conferível, mas o PR é grande, e a revisão preventiva da 262.1 reduz o risco de ciclos extras.

## Nota de interface para a #253 (contrato futuro opcional, sem instrumentação nesta issue)
O envelope e a saída do gate já carregam, ou passam a carregar, os campos abaixo. A #253 pode lê-los no futuro sem mudar arquivos da coordenação:

| Campo | Onde | Fonte |
|---|---|---|
| projeto (`repo`, `repo_id`), issue, PR | envelope | coordenação (`gh`) |
| série, ciclo (`id`, `fonte`), rodada, tentativa | envelope e gate | `store` e D14 |
| runtime e modelo configurados | `entrada.execucao` | `stage-model.sh` (`natureza: declarada`) |
| runtime e modelo observados | `entrada.execucao` | artefato nativo (`nativa-observada`) ou `null` |
| fonte, natureza, versão e origem da identidade | `entrada.execucao` | D15 |
| tempo de execução e coleta | `medicao.duracao` e `stats` | SPEC-134, CA13 |
| correções acumuladas e do ciclo | saída do gate | `correcoes_total_issue`, `correcoes_ciclo` |
| completude do histórico | `estado` do snapshot | D12 |
| escopo das medições | `stats` | por série, sem economia de tokens |

O Execution Result v1 e o Usage Record v1 não mudam. A linha de custo continua com a #253.

## Histórico
- 2026-11-29: criação, a partir da triagem de 2026-11-29, dos requisitos A–G (D15 da SPEC-134) e da divisão interna pedida pelo usuário. G1 e G2 reproduzidos na `main` `1bcd977`.
- 2026-11-29: revisão documental pedida pelo usuário (R01–R08), sobre o commit `81c78c9` (spec blob `b557b8f`). A direção arquitetural foi aprovada conceitualmente, sem `spec-aprovada`.
  - **Decisões incluídas:**
    - D11, sombra sem autoridade, com a matriz por modo e falha;
    - D12, âncora e ponteiros;
    - D13, estados da reserva e reconciliação limitada;
    - D14, ciclos;
    - D15, conclusão do julgador;
    - D16, aprovação pela timeline;
    - D17, projeção sanitizada e `https`;
    - D18, janela da label.
  - **Decisões refinadas:** D2, D3, D4, D5, D6, D7 e D8.
  - **CAs alterados:** 4, 6, 10, 12–18, 20, 21, 24–27. A ativação passa a um PR separado, e a versão sai da `main` efetiva.
  - **Catálogo:** entram `historico-desatualizado` e `historico-sem-ancora`.
  - **Novas seções:** "Demonstração" e a nota de interface para a #253.
  - Sem código na branch.
- 2026-11-29: aprovação normativa do commit `59fa596` (spec blob `e65f79a`), autorizando só a 262.1. O candidato local `e80fc23` implementou a 262.1.
- 2026-11-29: consolidação normativa pedida pelo usuário depois do portão técnico da 262.1. Não houve mudança de código.
  - **Decisões incluídas:**
    - D19, códigos de saída 13 e 14;
    - D20, `spec_aprovada` e `aprovacao` separados;
    - D21, ponteiros monotônicos;
    - D22, classificação no `store put` (rejeitada a proposta de barrar só no gate);
    - D23, limite de correções conservador;
    - D24, P5 sem enfraquecimento;
    - D25, saídas do gate;
    - D26, trava e monotonicidade da âncora.
  - **Textos ajustados:** CA4, CA5, CA6, CA7, CA9, CA10, CA14, I19, P5, P7 e as interfaces.
  - **Nova tabela:** "Aceite parcial da 262.1".
  - **Ressalva do item 2 do checklist:** o teste de G1 não roda no `1bcd977`, porque a interface do núcleo mudou. A prova na baseline continua sendo a reprodução registrada no "Diagnóstico", e os testes de controle mostram que o bloqueio vem da tentativa posterior.
- 2026-11-30: consolidação normativa pedida pelo usuário no portão de fechamento da 262.2 (candidato `938ac57`). Sem mudança de código neste commit.
  - **Decisões incluídas:** D27–D30 (decididas durante a 262.2), D31–D35 (portão da 262.2) e D36–D42 (respostas às propostas do handoff da 262.3).
  - **Textos ajustados:** D12 (`ok-sem-ancora-previa`), D13 (`concluida`), CA14 (acréscimos da D38 e da pendência remota, sem retirar nada), CA15 (D42), CA20 (cenário obrigatório de revogação posterior ao julgamento), as interfaces e o "Ajuste proposto aos ADRs".
  - **Nova tabela:** "Situação dos critérios no portão normativo de 2026-11-30". D1–D26, os critérios anteriores, I1–I21, P1–P8 e os requisitos A–G ficam.
- 2026-11-30: revisão normativa pedida pelo usuário depois do aceite manual CA20/CA21, que terminou sem aceite do CA21 e com aceite parcial do CA20. Feita sobre o commit `bbd3ea5`, sem mudança de código.
  - **Decisão incluída:** D43, tentativa inválida sem bruto. É a única correção do diagnóstico da campanha que exige revisão normativa.
  - **Textos ajustados:**
    - duas linhas na matriz por modo e falha;
    - o passo 5 do fluxo de uma rodada;
    - a tabela de D13 (`lancada` e `concluida`);
    - as interfaces e as extensões da custódia;
    - a relação com os ADRs e o item 7 do ajuste ao ADR 0027.
  - **CA novo:** CA28.
  - **O que fica:** CA1–CA27, D1–D42, I1–I21, P1–P8, o catálogo do gate e os esquemas do envelope, da reserva publicada, do `review_input` e da saída do `extract`.
  - **Fora desta revisão:** a correção do leitor do Claude Code 2.1.332 e a dos comandos da coordenação, que não exigem revisão normativa.
