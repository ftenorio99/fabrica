# SPEC-134: feat: revisão incremental sobre o Review Result v1 — núcleo determinístico e persistência

**Issue:** #134 · **PRD:** nenhuma funcionalidade direta (apoia F5 e a medição da F9) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G (primeira subentrega; o escopo integral está dividido em "Divisão da entrega")
**Status:** rascunho · **Atualizada em:** 2026-11-29

## Contexto
O ADR 0024 (`proposto`, integrado no `f3296c0` pela #254) define o Review Result v1. Ele cobre:
- os papéis de julgador, verificador e coordenação;
- a âncora das evidências no head, na base e no ambiente;
- a invalidação acumulativa I1–I11;
- as rodadas completa e incremental;
- o piso de severidade e as categorias protegidas;
- a separação entre veredito, validade e gate.

O armazenamento ficou para a #134 e a B3.

Hoje nada disso está implementado:
- O `/fabrica:revisar` chama o `revisor` do zero a cada rodada (`skills/revisar/SKILL.md`, passo 4), e ele responde em Markdown livre (`agents/revisor.md`, "Resposta"). Só os CAs têm ID estável.
- O gate de `pronto-revisao` é texto da skill, aplicado pelo modelo ("CI, labels e resposta no PR" e "Conferir a base").
- Não há onde guardar uma rodada para a seguinte ler.
- O PR #261 deixou quatro pendências para a #134 e a B3, que exigem um ajuste normativo do ADR 0024.

O escopo integral da #134 passa de 2 dias (comentário de triagem). Esta spec traz o desenho de toda a #134, para que as subentregas não se contradigam, mas tem CAs **só da primeira subentrega**:
- o núcleo determinístico e a persistência;
- o ajuste do ADR 0024;
- o ADR da persistência.

Tudo isso sem mudar o comportamento atual do `revisar` nem do `revisor`. As subentregas seguintes viram issues próprias depois da aprovação ("Divisão da entrega").

## Objetivo
A fábrica passa a ter, testado no CI, o código que valida, classifica, guarda, recupera, projeta e avalia um Review Result v1 sem nenhum julgamento de modelo. O ADR 0024 passa a ter o ajuste aprovado das quatro pendências, e o fluxo de revisão de hoje continua exatamente igual.

## Comportamento esperado
- **Arquitetura** (as oito partes pedidas, com o responsável de cada uma):

  | Parte | O que faz | Responsável | Natureza | Subentrega |
  |---|---|---|---|---|
  | A. Contrato | Esquema do Review Result v1 e da entrada da coordenação (`review_input`) | ADR 0024 (ajustado) | normativa | #134 |
  | B. Validação | Estrutura, IDs, referências, coerência com o resultado anterior, categorias protegidas, veredito recalculado e gate recalculado | `review-result.py validate` | determinística | #134 |
  | C. Persistência | Gravação exclusiva e atômica, recuperação, integridade e histórico | `review-result.py store` e ADR 0027 | determinística | #134 |
  | D. Intervalo | Ancestralidade (I3), intervalo e `arquivos_do_intervalo` (`git diff --name-status -M`) | `review-result.py interval` | determinística | #134 |
  | E. Invalidação e reaproveitamento | Classifica cada evidência anterior (I1–I11) e decide o modo, o motivo e o escopo base | `review-result.py classify` | determinística, com escopo declarado pelo julgador | #134 |
  | F. Julgamento | CA por CA, achados, severidade, resolução, escopo das dependências, impacto transitivo e expansões | `revisor` (modelo) | semântica | 134b (completa) e 134c (incremental) |
  | G. Projeção | Markdown do PR a partir do objeto | `review-result.py render` | determinística | #134 (ligação ao PR na 134b) |
  | H. Gate | `pronto_revisao` e `bloqueios` com códigos fixos | `review-result.py gate` | determinística | #134 (ligação ao fluxo na 134b) |

- **Só o modelo faz:**
  - decidir se um CA está atendido;
  - abrir, manter, resolver ou retirar um achado e escolher a severidade;
  - declarar o escopo das dependências de uma afirmação e o impacto transitivo;
  - justificar uma expansão;
  - identificar o CA da prova do bug.
- **Todo o resto é código:** ancestralidade, intervalo, cruzamento de escopo com globs, comparação de ambiente, de spec e de DoD, conferência de referências e de IDs, recálculo do veredito a partir dos estados, gate, contagem de rodadas, integridade e projeção.
- **Autoridade da coordenação:** as ferramentas só *leem* o julgamento. Nenhum subcomando altera a severidade, o estado, a categoria ou o veredito de um objeto do julgador.
  - Um objeto incoerente é declarado `invalido`, com o motivo.
  - O `render` projeta o que está no objeto.
  - O `gate` só calcula a autorização.
- **Estado intermediário seguro:** nesta subentrega, nenhuma skill, agente ou workflow chama o `review-result.py`. O `revisar`, o `revisor`, os gates atuais, o limite de duas rodadas e o merge humano ficam como estão.

## Telas
nenhuma (Interface: não)

## Critérios de aceite
| ID | Critério | Verificação |
|---|---|---|
| CA1 | **Validação.** `review-result.py validate <resultado> [--anterior <resultado>] [--entrada <review_input>]`:<br>- sai com 0 e imprime `valido` para as duas rodadas dos exemplos do ADR 0024 (extraídas como fixtures);<br>- sai com 1 e imprime uma linha `invalido: <codigo> <detalhe>` por violação, com os códigos `esquema`, `versao`, `ref-evidencia`, `ref-expansao`, `ref-ambiente`, `ref-invalidada` (fora do `resultado_anterior`), `ref-reaproveitada` (rodada errada ou evidência não idêntica), `id-duplicado` (evidência, achado, CA, expansão, ambiente ou entrada ignorada), `achado-sumiu`, `achado-id-alterado`, `historico-alterado`, `head-divergente`, `arvore` e `veredito-incoerente` (o veredito difere do recalculado pela ordem da seção 9);<br>- sai com 2 com argumento errado ou arquivo ilegível. | unitário (`bash scripts/test-review-result.sh`, um caso por código) |
| CA2 | **Categorias protegidas** (`seguranca` e `correcao`), na validação. O resultado é `invalido` com o código `protegido` quando um achado protegido:<br>- muda de categoria;<br>- desce a `sugestao` enquanto `aberto`;<br>- é rebaixado sem `evidencias`;<br>- passa a `resolvido` ou `retirado` sem `evidencias` no evento (pendência 1);<br>- passa a `resolvido` só com evidência de um head anterior ao da rodada.<br>Retirar um achado protegido com evidência e abrir outro, com ID novo e outra categoria, citando o anterior, é `valido`. Em qualquer categoria, `resolvido` ou `retirado` sem `evidencias` é `invalido` com o código `resolucao-sem-evidencia`. | unitário |
| CA3 | **Intervalo.** Num repositório git temporário, `review-result.py interval --anterior <sha> --head <sha>` imprime JSON com `ancestral`, `intervalo` e `arquivos_do_intervalo` (saída de `git diff --name-status -M`, com renomeação e exclusão):<br>- histórico linear: `ancestral: true`, com os arquivos do intervalo;<br>- head reescrito (rebase ou commit amend) dá `ancestral: false`, e o `classify` correspondente devolve `modo: completa`, `motivo_modo: I3`;<br>- heads iguais dão o intervalo vazio. | unitário |
| CA4 | **Invalidação.** `review-result.py classify --anterior <resultado> --entrada <review_input>` devolve JSON com a classe de cada evidência anterior:<br>- uma fixture por causa I1–I11 dá `invalidada` com exatamente as regras esperadas;<br>- uma fixture com I5, I8 e I9 ao mesmo tempo lista as três (acumulativa);<br>- uma evidência `comando` de suíte (`make test`, `make lint`, `make e2e`) com escopo menor que `["**"]` é tratada como `["**"]`;<br>- os arquivos de configuração do conjunto mínimo (`Makefile`, manifesto e lockfile do projeto, configuração de lint e de teste, `.tool-versions`, `.github/workflows/`) entram no escopo de toda evidência `comando` e `ci`;<br>- sem causa, numa rodada incremental, a evidência é `reutilizavel`;<br>- sem causa, numa rodada completa, é `nao-reutilizada` com o motivo `rodada-completa` (pendência 4);<br>- evidência de um resultado `invalido` é `de-resultado-invalido` (I10). | unitário |
| CA5 | **Modo e escopo base.** O `classify` devolve `modo: completa`, com o motivo, nestes casos: sem anterior válido (`sem-anterior`), `version` diferente de 1 (`versao`), I3, I4 (blob ou hash da spec mudou), conflito resolvido por merge (`conflito-base`) e anterior `incompleta` por teto de turnos (`teto-anterior`). Fora deles, devolve `incremental`, com o `escopo_base`, que é a união de:<br>- os arquivos do intervalo;<br>- os locais dos achados `aberto`;<br>- os escopos das evidências invalidadas dos CAs.<br>Anterior ausente dá `indisponivel` e rodada completa. Anterior corrompido (JSON inválido, SHA-256 diferente do registrado ou `kind` errado) faz o `classify` sair com 4 (`anterior-corrompido`), sem classificar nada. | unitário |
| CA6 | **Gate.** `review-result.py gate --resultado <r> --entrada <review_input>` imprime `{pronto_revisao, avaliado_em_head, bloqueios}`, com `pronto_revisao: true` só quando `bloqueios` está vazio. Os códigos de bloqueio são:<br>- `resultado-invalido` e `veredito` (diferente de `aprovar`, ou de outro head);<br>- `spec-diverge` e `spec-indeterminada`;<br>- `ci-ausente` (pendência 2), `ci-pendente`, `ci-vermelho` e `ci-outro-head`;<br>- `base-sobreposicao` e `base-conflito`;<br>- `pedido-pendente`, `escalonado`, `acao-externa` e `limite-correcoes`.<br>Uma fixture por código e uma sem bloqueio. O subcomando não chama `gh` nem `git push`. | unitário |
| CA7 | **Contagem de rodadas.** O `classify` calcula `conta_como_correcao`:<br>- `false` quando o head e a identidade da spec são os do anterior válido e só entrou evidência de CI (pendência 3);<br>- `false` na repetição por resultado inválido ou por teto de turnos e no head criado só pelo merge da base;<br>- `true` quando o head mudou por commits que não são o merge da base.<br>O gate devolve `limite-correcoes` quando a soma das rodadas com `true` no histórico guardado passa de 2. | unitário |
| CA8 | **Persistência.** Contra um `origin` bare temporário, `review-result.py store put`:<br>- cria a branch órfã `fabrica-revisoes`, grava `issue-<nº>/r<NNN>-t<N>-<head de 12>.json` em JSON canônico, faz push sem force e imprime o commit e o SHA-256;<br>- regravar o mesmo conteúdo é idempotente (sai com 0);<br>- conteúdo diferente num caminho existente sai com 3 (`conflito`), sem sobrescrever;<br>- com o `origin` avançado noutro caminho, repete até 3 vezes e grava;<br>- não muda o `HEAD`, o índice nem a cópia de trabalho (`git status --porcelain` e `git rev-parse HEAD` iguais antes e depois).<br>`store latest --issue <nº>` devolve a maior rodada com `validade.resultado` `valido` e confere o SHA-256. Um objeto com padrão de segredo (`ghp_`, `github_pat_`, `sk-ant-`, `AKIA`, `-----BEGIN`) ou com um trecho acima de 2000 caracteres é recusado com 5, sem push. | unitário |
| CA9 | **Projeção.** `review-result.py render <resultado>` gera um Markdown determinístico, igual ao golden da fixture, com:<br>- a tabela de CAs (ID, estado, evidências, head);<br>- os achados com ID, severidade, categoria, estado e o head do último evento;<br>- as expansões com o motivo;<br>- as contagens de evidências reaproveitadas, invalidadas por regra e não reutilizadas.<br>O texto vindo do repositório não pode abrir nem fechar comentário HTML (`<!--` e `-->` são neutralizados) nem formar uma linha de marcador `fabrica:` (ADR 0008). | unitário |
| CA10 | **Medição.** `review-result.py stats <resultado> [--anterior <r>]` deriva do objeto as evidências reaproveitadas, invalidadas por regra e não reutilizadas, as verificações executadas e evitadas, o tamanho do escopo base e do expandido e as chamadas do julgador. A duração sai como `{inicio, fim, duracao_s, coleta, fonte}`, com `inicio: null` e `duracao_s: null` quando o início não foi registrado. O horário de coleta nunca vira início, e a falta de medida nunca vira zero. Os tokens saem `null` sem fonte. | unitário |
| CA11 | **ADRs.**<br>- O ADR 0024 recebe só o texto da seção "Ajuste proposto ao ADR 0024" aprovado com esta spec e continua `proposto`;<br>- os dois exemplos dele passam no `validate`;<br>- `docs/adr/0027-review-results-numa-branch-orfa.md` nasce `proposto`;<br>- nenhum outro ADR muda (`git diff --name-only origin/main...HEAD -- docs/adr/`). | unitário (o teste roda o `validate` nos exemplos extraídos do ADR) e manual (`git diff`) |
| CA12 | **Sem mudança de comportamento.**<br>- `git diff --name-only origin/main...HEAD` não toca `skills/`, `agents/`, `agy-agents/`, `codex/`, `opencode/`, `hooks/`, `githooks/`, `templates/` nem `.github/`;<br>- `bash scripts/test-revisor-agent.sh` passa sem alteração;<br>- o CI roda o `scripts/test-review-result.sh` (padrão `scripts/test-*.sh`);<br>- o `AGENTS.md` cita o script e o teste em "Estrutura";<br>- a `version` do plugin não muda. | manual (`git diff`) e CI do PR |

**Casos adversariais não aplicáveis:** todos — a spec não tem CA verificado por `e2e`.

## Fora de escopo
- Mudar o `revisar`, o `revisor`, o `agy-agents/revisor.md`, o `estados.md` ou o build do plugin Codex. Isso fica para as subentregas 134b e 134c.
- A garantia técnica de isolamento por runtime, a conformidade nativa de cada runtime e a promoção do ADR 0024 a `aceito` (B3).
- As issues #133, #139, #211 e #253 e o diagnóstico consolidado de consumo. A #253 lê o `stats`, mas a apresentação agregada, o dashboard e o orçamento não entram.
- Mudar o Execution Result V1 ou o Usage Record v1.
- Desbloquear ou exigir o executor Codex real.
- Limpeza automática da `fabrica-revisoes` (retenção na ADR 0027).
- Mudar o limite de duas rodadas de correção ou a escolha do modelo do revisor (#120).

## Desenho técnico
**Arquivos e módulos:**
- `scripts/review-result.py` (novo): um script Python 3 só com a biblioteca padrão, com os subcomandos `validate`, `interval`, `classify`, `gate`, `render`, `stats` e `store {put,get,latest,list}`. Os dados vêm de arquivos JSON passados por caminho, nunca do argumento como texto (ADR 0008).
- `scripts/test-review-result.sh` (novo): monta os repositórios git temporários e o `origin` bare e roda as fixtures. Usa o mesmo `check` dos outros testes.
- `scripts/fixtures/review-result/` (novo):
  - `adr-0024-r1.json` e `adr-0024-r2.json`, extraídos dos exemplos;
  - uma fixture por código de invalidez, por causa I1–I11 e por bloqueio do gate;
  - os goldens do `render`;
  - um `README.md` com a origem de cada fixture.
- `docs/adr/0027-review-results-numa-branch-orfa.md` (novo, `proposto`): a persistência descrita em "Persistência".
- `docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md`: só o ajuste aprovado.
- `AGENTS.md`: uma frase em "Estrutura" sobre o script e o teste.

**Dados:** não há banco. A persistência é a branch órfã `fabrica-revisoes` do projeto (ADR 0027).

**Interfaces:**
- **`review_input`:** a entrada da coordenação, em JSON, montada pela coordenação na 134b. Campos:
  - `issue`, `pr`, `rodada`, `head`, `head_anterior`;
  - `base` (`ref`, `sha`, `merge_base`, `drift`, a saída literal do `base-drift.sh`);
  - `spec` e `spec_aprovada`, com a identidade da seção 2 do ADR 0024 (blob ou `comentario_id` com `hash_conteudo`). Indeterminada fica `null`;
  - `ambiente_atual` (`executor`, `isolamento`, `ferramentas` com versões, `entradas_ignoradas` com integridade, `dependencias_externas`);
  - `dod_blob`;
  - `evidencias_ci`, com `run_url`, `head_sha` e `conclusao`, do `ci-wait.sh`;
  - `pedidos_pendentes` (inteiro) e `labels` (`escalonado`, `acao-externa`);
  - `motivo_rodada`: `correcao`, `ci-pendente`, `base`, `repeticao-invalido` ou `repeticao-teto`.
- **Códigos de saída comuns:**
  - 0: ok ou `valido`;
  - 1: `invalido`;
  - 2: uso;
  - 3: `conflito` na persistência;
  - 4: anterior corrompido;
  - 5: segredo ou limite de tamanho;
  - 6: erro do git, ou push recusado 3 vezes.
- **Saídas:** JSON no stdout e motivos legíveis no stderr, em português.

**Persistência** (ADR 0027, proposta):

| Requisito | Decisão |
|---|---|
| Onde | Branch órfã `fabrica-revisoes` no repositório do projeto, ao lado da `fabrica-telas` (ADR 0020). |
| Identidade | Caminho `issue-<nº>/r<rodada, 3 dígitos>-t<tentativa>-<head, 12 caracteres>.json`. O objeto traz `issue`, `pr` (`null` na primeira rodada, que roda antes do PR), `head`, `base`, `spec` e `spec.aprovada`. O ID do projeto é o próprio repositório. |
| Integridade | JSON canônico (chaves ordenadas, UTF-8, `\n` final), com o SHA-256 dos bytes no commit (`review-result: issue <n> rodada <k> tentativa <t> head <sha> sha256 <hash>`) e, a partir da 134b, no ponteiro do comentário `fabrica:revisar`. Na leitura, um hash divergente é `anterior-corrompido`. Isso protege contra corrupção e troca acidental, não contra quem tem escrita no repositório (registrado nas limitações). |
| Escrita exclusiva e atômica | Comandos de baixo nível do git com índice temporário (como no `publish-screenshots.sh`): um commit por arquivo, com push `<commit>:refs/heads/fabrica-revisoes` sem force. A recusa *non-fast-forward* é o compare-and-swap: refaz sobre o `origin` novo, até 3 vezes. Um caminho existente nunca é sobrescrito. |
| Concorrência | O grupo de concorrência por issue do dispatcher (`templates/workflows/agente.yml`) já evita duas etapas na mesma issue. O compare-and-swap cobre a sessão local contra o job. Duas tentativas na mesma rodada ganham `t` diferentes. Mesmo caminho com conteúdo diferente é `conflito`, e a coordenação escala. |
| Parciais e inválidos | São guardados (o histórico preserva tudo) com `validade.resultado: invalido` e o motivo (`teto-de-turnos`, `esquema`…). Nunca são escolhidos como anterior (I10). |
| Recuperação | `git fetch origin fabrica-revisoes`. O anterior é a maior rodada com tentativa `valido` da issue. Funciona numa sessão nova, em outra máquina e no dispatcher, sem a conversa. |
| Histórico | Só acrescenta: nenhum arquivo é editado ou apagado pela fábrica. O histórico dos achados vive dentro de cada objeto, e o de tentativas, na árvore. |
| Retenção | Mantida após o merge, para auditoria e para a #253. A limpeza por issue fechada fica para depois, como na `fabrica-telas`. |
| Segredos | Recusa por padrões de segredo e por trecho acima de 2000 caracteres. Variáveis de ambiente nunca entram. Das entradas ignoradas (ex.: `.env`) entra só a integridade (SHA-256), nunca o conteúdo. Num repositório público, a branch é pública como o código. |
| Sem serviço novo | Usa só o `git` e o token que a etapa já tem para empurrar a branch da issue. O push para fora da `main` já é liberado pelo proxy do job (ADR 0021). |

**Matriz de invalidação** (classe de cada evidência anterior no `classify`):

| Classe | Quando | Onde aparece no objeto novo | Determinístico? |
|---|---|---|---|
| `reutilizavel` | Rodada incremental e nenhuma causa I1–I11 | Em `evidencias`, com `reaproveitada_de` e o `head` original | sim, dado o escopo declarado |
| `invalidada` | Uma ou mais causas I1–I11 | `evidencias_invalidadas`, com **todas** as regras | sim |
| `nao-reutilizada` | Sem causa, mas a rodada é completa, ou o julgador produziu evidência nova para a mesma afirmação | `evidencias_nao_reutilizadas`, com o motivo (`rodada-completa` ou `substituida`) | sim |
| `indisponivel` | Não há anterior guardado (PR anterior ao rollout, ou nunca gravado) | Nada é listado. `resultado_anterior: null`, rodada completa, `motivo_modo: sem-anterior` | sim |
| `de-resultado-invalido` | A evidência vem de uma tentativa `invalido` (I10) | `evidencias_invalidadas`, com `I10` | sim |

| Causa | Verificação | Quem fornece o dado |
|---|---|---|
| I1 `anotacao-implementar` fora da prova do bug | código, pela marca `prova_do_bug` | o julgador marca o CA da prova do bug |
| I2 CI de outro head | código | verificador (`ci-wait.sh`) |
| I3 head reescrito | código (`git merge-base --is-ancestor`) | coordenação |
| I4 spec mudou | código (blob ou hash) | coordenação |
| I5 intervalo cruza o escopo | código (globs da seção 3) | o escopo é do julgador; o conjunto mínimo de configuração e o `["**"]` das suítes são impostos pelo código |
| I6 escopo ausente ou incompleto | código | julgador |
| I7 base com sobreposição no escopo | código (arquivos do `base-drift.sh`) | coordenação |
| I8 ambiente diferente | código (comparação campo a campo) | verificador |
| I9 DoD mudou | código (blob) | coordenação |
| I10 de resultado inválido | código | persistência |
| I11 entrada ou dependência não verificável | código (flags) | verificador e julgador |

- **Arquivo não tocado não prova nada.** O que não é determinístico é a *completude* do escopo declarado:
  - as dependências transitivas, as fixtures e os helpers que o julgador não enumerou;
  - um serviço externo.
- O código mitiga isso de três formas:
  - impõe `["**"]` às suítes e o conjunto mínimo de configuração;
  - derruba a cada head a evidência sem escopo ou com `escopo_completo: false` (I6);
  - nunca reaproveita o que depende de entrada ou dependência não verificável (I11).
- O resto é limitação declarada (ADR 0024, "Limitações conhecidas").

**Julgamento incremental** (desenho para a 134c, preservando o ADR 0024):
- A primeira rodada é sempre completa.
- Nas seguintes, a coordenação roda o `interval` e o `classify` e entrega ao julgador:
  - o head anterior e o atual, o intervalo e os `arquivos_do_intervalo`;
  - os achados anteriores com a ação tomada (`corrigido em <sha>` ou `discordancia: <motivo>`);
  - as evidências reutilizáveis e as invalidadas;
  - os CAs afetados;
  - os arquivos sensíveis do intervalo;
  - o `escopo_base`.
- O julgador acrescenta as expansões (`X<n>`, com tipo, motivo, origem e alvos) e cumpre o piso: todos os CAs, os achados abertos, a varredura de segurança e os sinais de atalho no intervalo. O arquivo sensível tocado leva à varredura dele por inteiro.
- O `validate` recusa:
  - achado novo fora do intervalo sem `expansao`;
  - expansão sem motivo ou sem origem no intervalo.
- **Volta à rodada completa:** sem anterior válido, `version` diferente, I3, I4, conflito resolvido por merge e anterior `incompleta` por teto. Uma `sobreposicao` resolvida por merge exige rodada incremental, mais rigoroso que hoje (seção 5 do ADR).
- A severidade, a resolução e o veredito continuam sendo do julgador. A coordenação só valida, invalida e calcula o gate.

**Pendências do PR #261:**

| Pendência | Tratamento |
|---|---|
| 1. Evidência para resolver ou retirar achado protegido | CA2: a regra de validade e o teste. |
| 2. CI ausente como bloqueio | CA6: o código `ci-ausente` e o exemplo corrigido no ADR. |
| 3. Evidência de CI pendente sem consumir rodada | CA7: `conta_como_correcao: false` com o head e a spec iguais. |
| 4. Destino das evidências anteriores na rodada completa | CA4: a anterior com causa vai para `evidencias_invalidadas`; a sem causa vai para `evidencias_nao_reutilizadas`. Nenhuma entra em `evidencias`, e o histórico continua no objeto anterior guardado, sem aparecer como prova atual. |

**Ajuste proposto ao ADR 0024** (texto normativo; aplicado no `implementar` só se aprovado com esta spec; o ADR continua `proposto`):
1. **Seção 7**, tabela de estados: `resolvido` e `retirado` passam a exigir `evidencias` no evento. Na categoria protegida, `resolvido` exige ao menos uma evidência produzida no `head` da rodada.
2. **Seção 9**, lista de validade: acrescentar "um evento `resolvido` ou `retirado` sem `evidencias`, ou, num achado protegido, `resolvido` sem evidência do head da rodada".
3. **Seção 9**, gate:
   - `gate.bloqueios` passa a usar os códigos fixos do CA6, entre eles `ci-ausente` quando não há evidência `ci` do head;
   - no exemplo da primeira rodada, `bloqueios` ganha `ci-ausente`.
4. **Seção 4**:
   - nova frase: "Numa rodada completa, a evidência anterior com causa vai para `evidencias_invalidadas`, com as causas, e a sem causa vai para `evidencias_nao_reutilizadas`, com o motivo. Nenhuma das duas entra em `evidencias`";
   - nova linha no esquema: `evidencias_nao_reutilizadas`, uma lista de `{id, motivo}` preenchida pelo julgador, com o motivo `rodada-completa` ou `substituida`.
5. **Compatibilidade**, linha "Limite de duas rodadas": acrescentar "nem a rodada de julgamento que só acrescenta a evidência de CI pendente, sobre o mesmo head e a mesma spec (`conta_como_correcao: false`), nem a rodada criada só pelo merge da base".
6. **Esquema:** novo campo opcional `medicao`, preenchido pela coordenação, com:
   - `chamadas_julgador`;
   - `duracao`: `{inicio, fim, duracao_s, coleta, fonte}`, com `null` quando desconhecido e a regra de que a coleta não substitui o início;
   - `tokens`: `{valor, fonte}`.

   O campo continua na `version` 1 porque nenhum consumidor existe ainda.
7. **Esquema:** campo `conta_como_correcao` (booleano, coordenação).

**Compatibilidade e conformidade:**

| Runtime | Nesta subentrega | Na 134b e na 134c | Conformidade que pode ser declarada |
|---|---|---|---|
| Claude Code | Nada muda | `fabrica:revisor` emite o objeto, e a skill chama o script | Comprovada só por execução real validada pelo `validate`, ou seja, pelo eval sob demanda, com autorização |
| OpenCode | Nada muda | Mesma skill e mesmo `agents/revisor.md` (`fabrica/revisor`) | Por inspeção e fixtures, até uma execução real validada |
| Antigravity | Nada muda | `agy-agents/revisor.md` com o corpo igual (`test-revisor-agent.sh`) | Por inspeção e fixtures |
| Codex (componentes integrados) | Nada muda: `codex/` intocado | O build (`codex/build-plugin.py`, `resources.json`) é regenerado e testado (`codex/test-codex.py`) sem o executor real, que continua bloqueado | Só por fixtures. Não há execução nativa |

- O Review Result não depende de runtime: o `review-result.py` lê arquivos e o `git`, e não chama nenhum modelo.
- Compatível com o contrato não quer dizer conforme. O ADR 0024 só vai a `aceito` com a implementação completa (134c) e a conformidade demonstrada por runtime (B3). Um consumidor parcial não basta.

**Gates e aprovação humana:** estes itens continuam como estão:
- o vínculo com a spec efetivamente aprovada (o gate bloqueia `spec-diverge` e `spec-indeterminada`);
- o limite de duas rodadas (CA7);
- a independência do julgador;
- o `base-drift.sh`;
- o CI do head;
- o escalonamento;
- o portão `pronto-revisao`;
- o merge exclusivamente humano.

**Medição:** o `stats` (CA10) é a fonte para a #253. A #253 continua dona do diagnóstico consolidado, e esta issue não muda a linha de custo nem o Usage Record v1.

**Decisões:**
- **Persistência:** branch órfã `fabrica-revisoes` (recomendação da triagem). Segue a ADR 0020, sobrevive à sessão e ao dispatcher e não exige serviço. Alternativas descartadas: commit na branch da issue, só o comentário do PR e artefato do Actions.
- **Linguagem:** Python só com a biblioteca padrão (recomendação da triagem), pela convenção do `issue-state.py`, do `stage-usage.py` e do `normalize-result.py`. Alternativa descartada: bash com `jq`.
- **Ferramenta:** um script com subcomandos em vez de um por parte, pelo esquema e pelo parser de globs compartilhados. Alternativa descartada: oito scripts.
- **ADR da persistência:** o número é o 0027, porque o 0026 está reservado na branch da SPEC-258 (`docs/adr/0026-via-privada-de-aceite-codex.md`). Alternativa descartada: 0026.
- **Versão do plugin:** não sobe nesta subentrega, porque nada muda de comportamento (`AGENTS.md`: sobe a cada mudança que altere comportamento). A 134b sobe. Alternativa descartada: subir já.
- **Anterior corrompido:** escala (saída 4), em vez de seguir com rodada completa, porque a corrupção pode ser adulteração do histórico dos achados. O anterior ausente segue com rodada completa sem histórico. Alternativa descartada: tratar os dois como ausência.
- **Ajustes ao ADR 0024:** em texto explícito nesta spec, para aprovação (recomendação da triagem). Alternativa descartada: só o validador, sem mudar o ADR, o que deixaria o código divergente do contrato.

**Fontes da documentação:**
- `gh 2.105.0`: `gh pr view --help` (campos `comments`, `reviews`, `headRefOid`) e `gh api --help`. Esta subentrega não chama o `gh`; os campos valem para a 134b.
- Git: o `publish-screenshots.sh` existente como referência dos comandos de baixo nível. Não há biblioteca nova.

**ADR:** `docs/adr/0027-review-results-numa-branch-orfa.md` (novo, `proposto`) e o ajuste ao `docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md`.

## Testes
- `bash scripts/test-review-result.sh`, no CI, cobre:
  - resultado válido e inválido; referências inexistentes; IDs duplicados ou alterados;
  - evidências reutilizadas, invalidadas e não reutilizadas;
  - head reescrito; mudança de ambiente, de spec e de base;
  - achado protegido indevidamente rebaixado ou retirado sem evidência;
  - CI ausente ou de outro head;
  - recuperação entre sessões, por um clone novo do `origin` bare que lê o `store latest`;
  - corrupção e ausência do resultado anterior;
  - expansão injustificada;
  - retorno à rodada completa; limite de correções;
  - segredo e tamanho;
  - concorrência no push.
- `bash scripts/test-revisor-agent.sh` continua passando: paridade dos agentes.
- **Aceitação das subentregas seguintes:** a 134b e a 134c rodam o eval sob demanda `bash scripts/test-revisor-quality.sh`. Ele exige `claude -p` autenticado, só roda com autorização específica do usuário e precisa continuar achando os 3 defeitos plantados na primeira rodada e aprovando o controle limpo. Nesta subentrega ele não roda, porque o `revisor` não muda.

## Passos de produção
nenhum

## Riscos e dúvidas
- **Escopo declarado incompleto:** é o risco residual do reaproveitamento. A mitigação é conservadora (I6, I11, `["**"]` nas suítes, conjunto mínimo de configuração), mas não elimina uma dependência que ninguém declarou.
- **Integridade sem proteção contra quem tem escrita:** o SHA-256 detecta corrupção e troca acidental. Quem pode empurrar para o repositório pode reescrever as duas pontas.
- **Hash de entrada ignorada:** o SHA-256 de um arquivo curto (ex.: um `.env` pequeno) pode ser atacado por força bruta numa branch pública. A dúvida para o usuário é se basta registrar presença e tamanho para essas entradas.
- **Build do Codex na 134b:** mudar o `revisar` e o `revisor` exige regenerar e testar o plugin Codex. O risco é quebrar `codex/test-codex.py` sem o executor real disponível.
- **Divisão:** a 134b ainda não economiza (todas as rodadas completas). O benefício operacional da #134 só chega na 134c.

## Divisão da entrega
| Subentrega | Escopo | Depende de | Critérios de aceite | Benefício operacional | Estado intermediário seguro |
|---|---|---|---|---|---|
| **#134 (esta spec)** | Núcleo determinístico (B, D, E, G, H), persistência (C, ADR 0027) e ajuste do ADR 0024 | #254 | CA1–CA12 acima | Regras objetivas saem do modelo e ficam testadas no CI. As quatro pendências são resolvidas no contrato | Nada consome o script, e o fluxo é idêntico |
| **134b (issue nova)** | O `revisor` emite Review Result v1 junto do Markdown, com paridade `agents/` × `agy-agents/`. O `revisar` valida, guarda, publica a projeção com o ponteiro e repete na invalidez. O gate determinístico só aplica `pronto-revisao` quando ele e a regra atual concordam. IDs estáveis entre rodadas, todas ainda completas. `pendente-ci` sem consumir rodada. Build do Codex regenerado; `estados.md` e manual atualizados; `version` sobe | #134 | IDs estáveis e estado por ID no PR; resultado inválido repetido sem contar rodada; gate igual ao atual nas fixtures do fluxo; `test-revisor-agent.sh`; `codex/test-codex.py`; eval sob demanda com autorização | Achados com identidade e histórico entre sessões; gate auditável; base para a economia | Rodadas completas como hoje, com o gate mais conservador que o atual |
| **134c (issue nova)** | Rodada incremental: `interval` e `classify` na coordenação, escopo base e expansões no julgador, volta à completa, `sobreposicao` com rodada incremental e `medicao` gravada | 134b | Segunda rodada com o intervalo e o estado de cada ID; achado fora do intervalo só com expansão; evidência reaproveitada só sem causa; eval sob demanda com autorização | Menos releitura e menos verificação repetida, medidas pelo `stats` | O retorno à completa é o padrão em qualquer dúvida |
| **B3 (fora da #134)** | Garantia técnica de isolamento por runtime, conformidade nativa e promoção do ADR 0024 a `aceito` | 134c | Definidos na B3 | Contrato comprovado em cada runtime | — |

## Histórico
- 2026-11-29: criada a partir da triagem de 2026-11-29 (escopo reformulado da #134, ADR 0024 integrado no `f3296c0` e as quatro pendências do PR #261). A divisão foi apresentada para decisão no portão `spec-aprovada`, por instrução do usuário.
