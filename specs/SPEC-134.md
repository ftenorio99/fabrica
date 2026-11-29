# SPEC-134: feat: revisão incremental sobre o Review Result v1 — núcleo determinístico e persistência

**Issue:** #134 · **PRD:** nenhuma funcionalidade direta (apoia F5 e a medição da F9) · **Fonte do escopo:** — · **Classe:** implementacao-complexa · **Tamanho:** G (primeira de três subentregas: #134, #262 e #263)
**Status:** rascunho · **Atualizada em:** 2026-11-29

## Contexto
O ADR 0024 (`proposto`, integrado no `f3296c0` pela #254) define o Review Result v1:
- os papéis de julgador, verificador e coordenação;
- a âncora das evidências no head, na base e no ambiente;
- a invalidação acumulativa I1–I11;
- as rodadas completa e incremental;
- o piso, as categorias protegidas;
- a separação entre veredito, validade e gate.

O armazenamento ficou para a #134 e a B3. Hoje nada disso está implementado:
- o `/fabrica:revisar` chama o `revisor` do zero a cada rodada, e ele responde em Markdown livre;
- só os CAs têm ID estável;
- o gate de `pronto-revisao` é texto da skill;
- não há onde guardar uma rodada para a seguinte.

O PR #261 deixou quatro pendências que exigem um ajuste normativo do ADR 0024.

O usuário aprovou em 2026-11-29 a arquitetura, a divisão e os ajustes conceituais do ADR 0024, com os requisitos R01–R08. A divisão é:
- **#134 (esta spec):** núcleo determinístico e persistência;
- **#262:** integração operacional, com rodadas completas;
- **#263:** revisão incremental;
- **B3:** conformidade por runtime.

Esta spec descreve a arquitetura da #134 inteira, para as três subentregas não se contradizerem, mas tem CAs só da primeira.

## Objetivo
A fábrica passa a ter, testado no CI, o código que valida, classifica, guarda, recupera, projeta e avalia um Review Result v1 sem nenhum julgamento de modelo. A persistência remota é provada só contra um `origin` bare temporário. O fluxo de revisão atual continua exatamente igual.

## Comportamento esperado
- **Arquitetura:**

  | Parte | O que faz | Responsável | Natureza | Subentrega |
  |---|---|---|---|---|
  | A. Contrato | Review Result v1 (ADR 0024 ajustado), `review_input` e envelope de tentativa (ADR 0027) | ADRs | normativa | #134 |
  | B. Validação | Estrutura e limites, coerência com a entrada e com o anterior, categorias protegidas, veredito recalculado | `review-result.py validate` | determinística | #134 |
  | C. Persistência | Custódia local, registro sanitizado, publicação autorizada, recuperação, concorrência | `review-result.py store` e ADR 0027 | determinística | #134 (só origin de teste); publicação real na #262 |
  | D. Intervalo | Ancestralidade, intervalo e arquivos com `-z` | `review-result.py interval` | determinística | #134 |
  | E. Invalidação e reaproveitamento | Classe de cada evidência anterior, modo, escopo base e `conta_como_correcao` | `review-result.py classify` | determinística, sobre o escopo declarado pelo julgador | #134 |
  | F. Julgamento | CAs, achados, severidade, resolução, escopo das dependências, impacto transitivo, expansões | `revisor` (modelo) | semântica | #262 (completa) e #263 (incremental) |
  | G. Projeção | Markdown seguro para o PR | `review-result.py render` | determinística | #134 (ligação ao PR na #262) |
  | H. Gate | Recalcula a validade e avalia a autorização com códigos fixos | `review-result.py gate` | determinística | #134 (ligação ao fluxo na #262) |

- **Só o modelo faz:**
  - decidir se um CA está atendido;
  - abrir, manter, resolver ou retirar um achado e escolher a severidade;
  - declarar o escopo das dependências e o impacto transitivo;
  - justificar uma expansão;
  - marcar o CA da prova do bug.

  Todo o resto é código.
- **Fronteira de confiança:** o gate nunca confia no que o julgador declara sobre a coordenação.
  - Os campos `validade`, `gate`, `conta_como_correcao` e `medicao` saem do julgador como `null`. Preenchidos, tornam a tentativa `julgamento-invalido` (`campo-da-coordenacao`).
  - O `gate` recalcula a validade com o `validate` a cada chamada e consome só o `review_input` da coordenação.
  - Nenhum subcomando altera a severidade, o estado, a categoria ou o veredito do julgador.
- **Estado intermediário seguro:** nenhuma skill, agente ou workflow chama o `review-result.py`. O `revisar`, o `revisor`, os gates, o limite de duas rodadas e o merge humano ficam como estão, e nenhum dado de revisão sai da máquina.

## Telas
nenhuma (Interface: não)

## Critérios de aceite
Cada CA é verificado por casos de `bash scripts/test-review-result.sh` (unitário), salvo indicação.

| ID | Critério | Verificação |
|---|---|---|
| CA1 | **Estrutura e limites (R08).** `validate` sai com 1 e um código por violação para:<br>- JSON malformado (`json-malformado`) e chave duplicada em qualquer nível (`chave-duplicada`);<br>- tipo errado (`tipo`), com booleano estrito: `0`/`1` não valem como booleano e `true` não vale como inteiro;<br>- inteiro fora do intervalo (`intervalo`): `rodada` e tentativa de 1 a 999, `exit_code` de 0 a 255;<br>- `NaN` ou `Infinity` (`numero`);<br>- Unicode inválido, com surrogate isolado (`unicode`);<br>- caractere de controle (`controle`): em texto livre só `\n` e `\t` passam; em IDs, caminhos e SHAs, nenhum;<br>- `version` diferente de 1 ou `kind` errado (`versao`).<br>Os limites são 4 MiB por objeto (`limite-tamanho`), profundidade 64 (`limite-profundidade`), 100.000 elementos estruturais (`limite-elementos`) e 2.000 caracteres por texto livre (`limite-texto`). Os mesmos limites valem para o `review_input`. O caso no limite exato passa, e o limite mais um falha. | unitário |
| CA2 | **Coerência (R05).** `validate <resultado> --entrada <review_input> [--anterior <envelope>]` sai com 0 e `valido` para as duas rodadas dos exemplos do ADR 0024 (com o ajuste proposto). Sai com 1, um código por violação, para:<br>- referência inexistente: `ref-evidencia`, `ref-expansao`, `ref-ambiente`, `ref-invalidada` e `ref-reaproveitada` (rodada errada, evidência não idêntica ou tentativa não `valido`);<br>- `id-duplicado`, `achado-sumiu`, `achado-id-alterado` e `historico-alterado`;<br>- divergência com a entrada: `projeto`, `issue`, `pr`, `head`, `base` e `spec`;<br>- CAs diferentes de `cas_esperados`, faltando ou sobrando (`cas-incompletos`);<br>- `arvore`;<br>- veredito diferente do recalculado pela ordem da seção 9 (`veredito-incoerente`);<br>- campo da coordenação preenchido pelo julgador (`campo-da-coordenacao`);<br>- achado novo fora do intervalo sem `expansao`, ou expansão sem motivo ou sem origem no intervalo (`expansao`). | unitário |
| CA3 | **Categorias protegidas.** É `invalido` (`protegido`) o achado `seguranca` ou `correcao` que:<br>- muda de categoria;<br>- desce a `sugestao` enquanto `aberto`;<br>- é rebaixado sem `evidencias`;<br>- passa a `resolvido` ou `retirado` sem `evidencias` no evento;<br>- passa a `resolvido` só com evidência de head anterior ao da rodada.<br>Retirar um achado protegido com evidência e abrir outro, com ID novo e outra categoria, citando o anterior, é `valido`. Em qualquer categoria, `resolvido` ou `retirado` sem `evidencias` dá `resolucao-sem-evidencia`. | unitário |
| CA4 | **Intervalo (R08).** Num repositório temporário, `interval --anterior <sha> --head <sha>` lê `git diff --name-status -M -z` (separado por NUL) e devolve `ancestral`, `intervalo` e `arquivos_do_intervalo`, cada um com `status`, `caminho` e `caminho_anterior`. Cobre:<br>- renomeação, cópia, exclusão e troca de tipo;<br>- submódulo (gitlink, `submodulo: true`);<br>- nomes com espaço, quebra de linha e aspas;<br>- nome que não é UTF-8, que vira `caminho_invalido: true` e cruza qualquer escopo;<br>- head reescrito: `ancestral: false`;<br>- heads iguais: intervalo vazio. | unitário |
| CA5 | **Invalidação (R02).** `classify --anterior <envelope> --entrada <review_input>` devolve a classe de cada evidência anterior:<br>- uma fixture por causa I1–I11 dá `invalidada`, com exatamente as regras esperadas;<br>- uma fixture com I5, I8 e I9 lista as três;<br>- a evidência `ci` histórica cai pela I8, também no mesmo head e no mesmo run, porque não há ambiente atual de CI comparável (D13);<br>- suíte (`make test`, `make lint`, `make e2e`) com escopo menor é tratada como `["**"]`;<br>- o conjunto mínimo de configuração entra no escopo de `comando` e `ci`;<br>- sem causa, a evidência é `reutilizavel` na incremental e `nao-reutilizada` (`rodada-completa`) na completa;<br>- sem causa, mas com texto alterado pela sanitização do registro, é `nao-reutilizada` (`sanitizada`), porque a informação de que ela dependia não está mais no registro;<br>- de tentativa não `valido`, é `de-resultado-invalido` (I10).<br>Entradas ignoradas com sensibilidade `sensivel` ou `desconhecida` não têm hash, conteúdo nem tamanho no registro, saem com `verificavel: false` e invalidam pela I11 as evidências que dependem delas. Só a entrada que o projeto declarou `nao-sensivel` tem SHA-256. | unitário |
| CA6 | **Modo e escopo base.** `classify` devolve `modo: completa`, com o motivo, nestes casos:<br>- sem anterior (`sem-anterior`);<br>- `version` diferente (`versao`);<br>- I3 e I4;<br>- conflito resolvido por merge (`conflito-base`);<br>- anterior `incompleta` por teto (`teto-anterior`).<br>Senão, devolve `incremental`, com `escopo_base` igual à união dos arquivos do intervalo, dos locais dos achados `aberto` e dos escopos das evidências invalidadas dos CAs. | unitário |
| CA7 | **Tentativas (R04).** Toda tentativa vira um envelope `review_attempt` com um destes `estado`:<br>- `valido`: o objeto passa na estrutura e na coerência;<br>- `julgamento-invalido`: passa na estrutura e falha na coerência;<br>- `parcial`: saída marcada como parcial pelo teto de turnos;<br>- `malformado`: JSON inválido, ou fora do esquema;<br>- `versao-desconhecida`;<br>- `recusado-confidencialidade`: o bruto ou o `review_input` têm um padrão de segredo. A saída é 5, e só o registro mínimo do ADR 0027 é guardado: identidades da coordenação, sem conteúdo, hash ou tamanho. Sem identidades seguras, nada é registrado (D12).<br>Todo envelope leva `entrada`: o `review_input` sanitizado daquela tentativa. A revalidação histórica usa essa entrada e o anterior válido daquele momento (o válido da maior rodada menor que a da tentativa), sem confundir a validade histórica com a elegibilidade no head novo. Só `valido` e `julgamento-invalido` carregam o Review Result sanitizado. Os outros três carregam um registro de falha sanitizado: códigos, tamanho e SHA-256 do bruto, que fica só na custódia local. O `classify` só escolhe como anterior um envelope `valido` recalculado pelo próprio script, nunca pelo `estado` gravado. Uma tentativa não `valido` nunca fornece evidência reutilizável. | unitário |
| CA8 | **Gate (R05, R06).** `gate --resultado <envelope> --entrada <review_input> --historico <pasta>`:<br>- recalcula a validade e ignora `pronto_revisao`, `validade` e contagens gravados;<br>- devolve `{pronto_revisao, avaliado_em_head, bloqueios}`, com `true` só sem bloqueio.<br>Códigos de bloqueio:<br>- resultado e execução: `resultado-invalido`; `execucao-nao-confirmada` (identidade ou status da execução técnica ausente ou diferente de `succeeded`); `veredito` (diferente de `aprovar` ou de outro head);<br>- identidade: `projeto`, `issue`, `pr`, `head`, `base`; `spec-diverge`; `spec-indeterminada`; `cas-incompletos`;<br>- CI: `ci-ausente` (CI obrigatório sem run do head); `ci-pendente`; `ci-vermelho`; `ci-outro-head`; `ci-indeterminado` (erro de consulta, que nunca vale como ausência); `sem-ci-sem-verificacao` (projeto comprovadamente sem CI, com CA `pendente-ci` e sem evidência `usuario` válida do head);<br>- base: `base-sobreposicao` e `base-conflito`;<br>- fluxo: `piso`; `dod`; `pedido-pendente`; `escalonado`; `acao-externa`; `limite-correcoes`;<br>- entrada: `entrada-incompleta:<campo>`.<br>O projeto comprovadamente sem CI e sem CA `pendente-ci` não bloqueia por CI. O subcomando não chama `gh` nem a rede. | unitário (uma fixture por código e uma sem bloqueio) |
| CA9 | **Rodadas (R07).** O `classify` calcula `conta_como_correcao` pelos fatos do git, sem usar o `motivo_rodada`:<br>- `false` com o head e a spec iguais aos do anterior válido (só entrou CI);<br>- `false` quando o intervalo só tem merges da base cuja árvore é igual ao merge automático dos pais (`git merge-tree --write-tree`);<br>- `true` com qualquer commit que não é merge, ou com merge que carrega mudança além da base;<br>- um `motivo_rodada` que contradiz os fatos dá `entrada-incoerente`.<br>A contagem é recalculada a partir das transições de head entre todas as tentativas guardadas da série, em qualquer estado, e não só das válidas: uma correção consome orçamento mesmo que o julgamento seguinte seja inválido, e julgar de novo o mesmo candidato não consome. Nenhum valor gravado entra na conta, o que vale entre sessões. A tentativa `recusado-confidencialidade` também entra nas transições. As rodadas guardadas não têm buraco, e uma tentativa nova é da maior rodada ou da seguinte; fora disso, `store put` e `classify` saem com 3, e o gate devolve `historico-lacuna` (D12). O script percorre só a linha de primeiros pais da branch; um merge não conta quando o segundo pai é ancestral da base e a árvore é igual ao merge automático. Com 2 correções consumidas:<br>- o `classify` recusa uma nova rodada que contaria como correção (saída 9, `limite-correcoes`);<br>- o `gate` devolve `limite-correcoes` e `escalonar: true` enquanto houver achado `bloqueante` ou `importante` aberto.<br>**Estado nesta subentrega (D15): parcial, com a conclusão transferida para a #262.** O `gate` existe como implementação preparatória e experimental, sem autoridade operacional. Este CA não é declarado integralmente atendido: a limitação conhecida da rodada superada (D15) e as invariantes do gate como conjunto ficam para a #262. Nenhuma skill, agente, dispatcher ou coordenação consome o `gate`.<br>**Estado nesta subentrega (D15):** a contagem e a recusa do `classify` estão atendidas. A parte do `gate` (`limite-correcoes` e `escalonar`) é preparatória e segue a transferência do CA8 para a #262. | unitário |
| CA10 | **Persistência, recuperação e concorrência (R01, R03).** Contra `origin` bare temporários:<br>- `store put` grava o envelope sanitizado em `fabrica-revisoes:issue-<nº>/serie-<branch>/r<NNN>/t<NNN>-<head completo>.json`, com push sem force;<br>- o número da tentativa é alocado depois do `fetch`, e duas gravações concorrentes ficam com `t` diferentes;<br>- conteúdo idêntico já guardado na mesma rodada é idempotente;<br>- a repetição só acontece na recusa *non-fast-forward* com o `origin` comprovadamente avançado, até 3 vezes. No transporte local, a mesma corrida perdida aparece como `reference already exists` ou `incorrect old value provided` e recebe o mesmo tratamento, sempre com a prova do novo `fetch`;<br>- recusa por hook, por autenticação (remoto sem permissão) ou por rede sai com 6, sem repetir.<br>Sem `--remoto`, `store latest`, `get` e `list` leem o registro local da custódia, e o `put` aloca a tentativa ali com escrita exclusiva. `store latest`:<br>- distingue `ausente` (sem branch ou série; rodada completa), `inacessivel` (o `fetch` falhou; saída 7, nunca vale como ausente) e `corrompido` (hash, identidade do caminho ou JSON divergente; saída 4);<br>- detecta branch reescrita, quando o último tip visto na custódia local não é ancestral do remoto (saída 8);<br>- devolve `ambiguo` (saída 10) com dois `valido` diferentes na mesma rodada. Iguais, escolhe o menor `t`.<br>Nesta subentrega, o `store put` remoto só aceita um remoto local (`file://` ou caminho), e o teste prova a recusa de um remoto `https://`. Nenhum comando muda o `HEAD`, o índice ou a cópia de trabalho. | unitário (inclui um clone novo lendo o `latest`, para a recuperação entre sessões) |
| CA11 | **Custódia e publicação (R01).** `store` separa três camadas:<br>- a custódia local dos brutos, em `<git common dir>/fabrica/revisoes-brutos/` com permissão 0700/0600, nunca enviada;<br>- o registro sanitizado, guardado localmente;<br>- a publicação remota, que só acontece com `--politica <arquivo>` dizendo `publicar: true` e `visibilidade: private`.<br>Visibilidade `public`, `internal` sem a política, ausente ou desconhecida recusa com 11. O registro publicado:<br>- substitui por `<restrito>` o texto livre dos achados `seguranca` e os trechos das evidências que eles citam;<br>- redige e-mails, IPs, URLs fora do próprio repositório no GitHub e caminhos absolutos fora da worktree;<br>- nunca leva variáveis de ambiente;<br>- recusa com 5 os padrões de segredo (`ghp_`, `github_pat_`, `sk-ant-`, `AKIA`, `-----BEGIN`). | unitário |
| CA12 | **Projeção (R08).** `render <envelope>` gera Markdown determinístico, igual ao golden, com:<br>- a tabela de CAs;<br>- os achados com ID, severidade, categoria, estado e head do último evento;<br>- as expansões;<br>- as contagens de evidências.<br>Todo texto vindo do repositório ou do julgador é neutralizado:<br>- `<`, `>` e `&` viram entidades HTML; `|`, crase e os caracteres de ênfase são escapados;<br>- quebras de linha viram espaço;<br>- `@` e `#` seguidos de nome ou número ganham U+2060 (sem menção nem referência);<br>- caminhos vão em código com cerca de crases maior que a maior sequência interna.<br>Assim, nenhuma saída forma `<!--`, `-->`, uma linha `fabrica:`, HTML ativo ou menção. | unitário (inclui fixtures adversariais) |
| CA13 | **Medição.** `stats <envelope> [--historico <pasta>]` deriva (o histórico dá as chamadas do julgador na rodada):<br>- as evidências reaproveitadas, invalidadas por regra e não reutilizadas;<br>- as verificações executadas e evitadas;<br>- o escopo base e o expandido;<br>- as chamadas do julgador.<br>A duração sai como `{inicio, fim, duracao_s, coleta, fonte}`, com `inicio` e `duracao_s` `null` quando o início não foi registrado; a coleta nunca vira início. Tokens só saem com fonte; senão, `null`. A saída não tem campo de economia de tokens: evidência reaproveitada não é apresentada como tokens poupados. | unitário |
| CA14 | **ADRs.**<br>- O ADR 0024 recebe só o texto da seção "Ajuste proposto ao ADR 0024" aprovado com esta spec e continua `proposto`;<br>- os exemplos ajustados passam no `validate`;<br>- o ADR 0027 continua `proposto`;<br>- nenhum outro ADR muda. | unitário (o `validate` roda nos exemplos extraídos) e manual (`git diff --name-only origin/main...HEAD -- docs/adr/`) |
| CA15 | **Sem mudança de comportamento.**<br>- O diff não toca `skills/`, `agents/`, `agy-agents/`, `codex/`, `opencode/`, `hooks/`, `githooks/`, `templates/` nem `.github/`;<br>- `bash scripts/test-revisor-agent.sh` passa sem alteração;<br>- o CI roda o `scripts/test-review-result.sh`;<br>- o `AGENTS.md` cita o script e o teste;<br>- a `version` não muda;<br>- nenhum teste empurra para um remoto que não seja temporário. | manual (`git diff`) e CI do PR |

**Casos adversariais não aplicáveis:** todos — a spec não tem CA verificado por `e2e`. Os casos adversariais do contrato (limites, Unicode, nomes de arquivo, injeção na projeção, concorrência) estão nos CAs 1, 4, 10, 11 e 12.

## Fora de escopo
- Mudar o `revisar`, o `revisor`, o `agy-agents/revisor.md`, o `estados.md` ou o build do plugin Codex (#262 e #263).
- Publicar dados de revisão num repositório real e definir onde fica a política de publicação do projeto (#262).
- Gerenciamento de chaves, HMAC ou cifra de entradas sensíveis.
- A garantia técnica de isolamento, a conformidade nativa por runtime e o ADR 0024 a `aceito` (B3).
- As issues #133, #139, #211 e #253; dashboard, agregação e orçamento.
- Mudar o Execution Result V1 ou o Usage Record v1.
- Desbloquear ou exigir o executor Codex real.
- Limpar a `fabrica-revisoes`.
- Mudar o limite de duas rodadas ou o modelo do revisor (#120).

## Desenho técnico
**Arquivos e módulos:**
- `scripts/review-result.py` (novo): Python 3, só biblioteca padrão. Subcomandos: `validate`, `interval`, `classify`, `gate`, `render`, `stats` e `store {put,get,latest,list}`. Os dados entram por arquivo JSON, nunca como texto de argumento (ADR 0008).
- `scripts/test-review-result.sh` (novo): monta os repositórios e os `origin` bare temporários.
- `scripts/fixtures/review-result/` (novo): os exemplos do ADR, uma fixture por código, os goldens do `render`, um `review_input` de referência e um `README.md`.
- `docs/adr/0027-review-results-numa-branch-orfa.md` (`proposto`, atualizado nesta revisão).
- `docs/adr/0024-…`: só o ajuste aprovado.
- `AGENTS.md`: uma frase em "Estrutura".

**Dados:** sem banco. A custódia local fica no diretório comum do git, e a publicação na branch órfã `fabrica-revisoes` (ADR 0027).

**Interfaces — `review_input` (R05):** produzido só pela coordenação, a partir de fontes determinísticas. O julgador nunca o escreve.

| Campo | Conteúdo | Fonte (preenchida pela coordenação na #262) | Ausente |
|---|---|---|---|
| `kind`, `version` | `"review_input"`, `1` | — | `malformado` |
| `projeto` | `{repo: "dono/nome", repo_id}` | `gh api repos/{dono}/{repo}` (`id`) | bloqueia |
| `issue`, `pr`, `serie` | inteiro; inteiro ou `null` antes do PR; nome da branch | `gh`, `git` | `issue`/`serie` bloqueiam |
| `rodada`, `tentativa` | inteiros 1–999 | `store` (alocação) | bloqueia |
| `head`, `head_anterior` | SHA completo | `git rev-parse` | bloqueia |
| `base` | `{ref, sha, merge_base, drift}` | `git` e a saída literal do `base-drift.sh` | bloqueia |
| `spec`, `spec_aprovada` | identidade da seção 2 do ADR 0024, com `fonte` | `git` (blob) ou `gh api` (comentário e SHA-256); a aprovação vem da label e do registro de aprovação | `spec-indeterminada` |
| `cas_esperados` | lista de IDs | extraída da tabela da spec aprovada | bloqueia |
| `execucao` | `{fonte, id, status}`; `fonte` é `execution_result_v1` ou o identificador do runtime | Execution Result ou o equivalente do runtime (#262) | `execucao-nao-confirmada` |
| `arvore` | antes e depois, com os temporários permitidos | `git` | bloqueia |
| `ambiente_atual` | `executor`, `isolamento`, `ferramentas` com versões, `entradas_ignoradas` (classe, sensibilidade, verificável, integridade só das `nao-sensivel`), `dependencias_externas` | verificador | I8 e I11 conservadoras |
| `dod_blob` | blob ou `null` sem DoD | `git` | — |
| `ci` | `{situacao, runs}`; `situacao` é `obrigatorio`, `sem-ci` ou `indeterminado`; `runs` com `run_url`, `head_sha`, `conclusao` e `status` | `obrigatorio`: há workflow com `pull_request` na árvore do head; `sem-ci`: comprovadamente não há; `indeterminado`: erro de leitura; runs pelo `ci-wait.sh` | `ci-indeterminado` |
| `verificacoes_usuario` | evidências `usuario` repassadas | fluxo atual do `revisar` | — |
| `pedidos_pendentes`, `labels` | inteiro; `escalonado` e `acao-externa` | `gh` | bloqueia |
| `motivo_rodada` | `primeira` (só sem histórico), `correcao`, `ci-pendente`, `base`, `repeticao-invalido` ou `repeticao-teto` | coordenação; conferido contra os fatos (CA9) | bloqueia |
| `politica_publicacao` | `{publicar, visibilidade, entradas_nao_sensiveis}` | #262 | não publica |

**Códigos de saída:**

| Código | Significado |
|---|---|
| 0 | ok ou `valido` |
| 1 | `invalido` |
| 2 | uso |
| 3 | conflito de conteúdo, ou lacuna nas rodadas (D12) |
| 4 | `corrompido` |
| 5 | segredo (com o registro mínimo, quando possível; D12) ou limite |
| 6 | erro do git, de rede, de autenticação ou de hook |
| 7 | `inacessivel` |
| 8 | histórico remoto reescrito |
| 9 | `limite-correcoes` |
| 10 | `ambiguo` |
| 11 | publicação não autorizada |

Saída JSON no stdout e motivos em português no stderr.

**Persistência e publicação (R01–R04; ADR 0027):**

| Camada | O que guarda | Onde | Quem lê |
|---|---|---|---|
| Custódia local de brutos | Saída bruta do julgador, logs e saídas de comando | `<git common dir>/fabrica/revisoes-brutos/issue-<nº>/…`, com 0700/0600 e fora de qualquer push | Só a máquina que executou. O runner do dispatcher é descartável, e os brutos dele somem no fim do job (aceito) |
| Registro sanitizado | Envelope `review_attempt` com o Review Result ou o registro de falha, depois da sanitização do CA11 | `<git common dir>/fabrica/revisoes/` | A coordenação local |
| Publicação remota autorizada | O mesmo envelope sanitizado | `fabrica-revisoes` no `origin`, só com a política (`publicar: true`, `visibilidade: private`). Público ou de visibilidade desconhecida recusa por padrão. Na #134, só remoto local de teste | Rodadas seguintes, outras sessões, o dispatcher e a #253 |

- **Sanitização:** os padrões de segredo, os limites e as redações são defesa complementar. Eles não garantem a ausência de informação sensível, como uma vulnerabilidade ainda não corrigida, um log, um caminho interno, um dado do usuário, uma configuração ou um serviço. Por isso, o texto livre de achados `seguranca` nunca é publicado, e a publicação exige a política explícita.
- **Entradas ignoradas (R02):**

  | Sensibilidade | O que é registrado | Entre sessões |
  |---|---|---|
  | `nao-sensivel`, declarada pelo projeto | SHA-256 | verificável |
  | `sensivel` (ex.: `.env`) | só a classe e o resultado `igual` ou `diferente` da conferência antes e depois da rodada, feita com hash mantido só na memória do processo e na custódia local | `verificavel: false`, e I11 invalida os dependentes |
  | `desconhecida` | o mesmo tratamento de `sensivel` | `verificavel: false` |

  Presença e tamanho nunca contam como integridade.
- **Identidade (R03):**
  - O caminho é `issue-<nº>/serie-<branch normalizada>/r<NNN>/t<NNN>-<head completo>.json`.
  - O envelope repete `projeto` (com o `repo_id`), `issue`, `pr`, `serie`, `rodada`, `tentativa` e `head`.
  - Caminho e conteúdo divergentes dão `corrompido`.
  - Dentro de uma série, todo `pr` não nulo é o mesmo.
  - O head completo no caminho elimina a colisão entre heads com o mesmo prefixo.
- **Alocação e concorrência:**
  - `t` é o maior `t` da rodada no `origin` recém-lido, mais 1.
  - O commit leva um único arquivo novo e vai num push sem force.
  - Só a recusa *non-fast-forward* com o `origin` avançado no novo `fetch` repete a alocação, até 3 vezes. Qualquer outro erro sai com 6.
  - Conteúdo idêntico já presente na rodada (mesmo SHA-256) é idempotente.
  - O grupo de concorrência por issue do dispatcher reduz as corridas, mas não é usado como garantia.
- **Imutabilidade:** o push sem force impede a fábrica de reescrever, mas não impede quem tem escrita de forçar a branch. A detecção é pelo último tip visto (saída 8) e pelo SHA-256. A #262 deve recomendar a proteção da branch contra force push. A imutabilidade absoluta não é prometida.
- **Seleção do anterior:**
  - a maior rodada da série com algum envelope que o script, ao reler, recalcula como `valido`;
  - dois `valido` com conteúdo diferente na mesma rodada dão `ambiguo` e escalonamento; iguais, vale o menor `t`;
  - histórico `ausente` leva à rodada completa;
  - `inacessivel`, `corrompido`, `ambiguo` e reescrito param a coordenação, sem decidir.

**Matriz de invalidação:**

| Classe | Quando | Onde aparece |
|---|---|---|
| `reutilizavel` | Incremental, sem causa I1–I11 | `evidencias`, com `reaproveitada_de` |
| `invalidada` | Uma ou mais causas | `evidencias_invalidadas`, com todas as regras |
| `nao-reutilizada` | Sem causa, mas a rodada é completa, a evidência foi substituída ou a sanitização alterou o texto dela | `evidencias_nao_reutilizadas`, com o motivo (`rodada-completa`, `substituida` ou `sanitizada`) |
| `indisponivel` | Histórico `ausente` | Nada listado; `resultado_anterior: null`, `motivo_modo: sem-anterior` |
| `de-resultado-invalido` | Vem de envelope não `valido` (I10) | `evidencias_invalidadas` com `I10` |

| Causa | Verificação | Dado |
|---|---|---|
| I1 | código (marca `prova_do_bug`) | julgador marca o CA |
| I2 | código | verificador (`ci-wait.sh`) |
| I3 | código (`git merge-base --is-ancestor`) | coordenação |
| I4 | código (blob ou hash) | coordenação |
| I5 | código (globs da seção 3, nomes com `-z`) | escopo do julgador, mais o `["**"]` das suítes e o conjunto mínimo de configuração impostos pelo código |
| I6 | código | julgador |
| I7 | código (arquivos do `base-drift.sh`) | coordenação |
| I8 | código, campo a campo | verificador |
| I9 | código (blob) | coordenação |
| I10 | código (estado recalculado do envelope) | persistência |
| I11 | código (flags, inclusive entradas `sensivel` e `desconhecida`) | verificador e julgador |

Arquivo não tocado não prova nada. A completude do escopo declarado (dependências transitivas, fixtures e helpers não enumerados, serviços) não é determinística. O código mitiga:
- com o `["**"]` nas suítes e o conjunto mínimo de configuração;
- com a I6 a cada head;
- com a I11 para o que não se verifica.

O resto é limitação declarada.

**Julgamento incremental (desenho para a #263):**
- A primeira rodada é sempre completa.
- Nas seguintes, o julgador recebe:
  - os heads e o intervalo;
  - os achados com a ação tomada;
  - as evidências reutilizáveis e as invalidadas;
  - os CAs afetados;
  - os arquivos sensíveis;
  - o escopo base.
- Ele acrescenta as expansões justificadas e cumpre o piso. O arquivo sensível tocado é varrido por inteiro.
- A rodada volta a ser completa nos casos do CA6.
- A severidade, a resolução e o veredito continuam sendo do julgador.

**Pendências do PR #261:**

| Pendência | CA |
|---|---|
| 1. Evidência para resolver ou retirar achado protegido | CA3 |
| 2. CI ausente como bloqueio | CA8 (`ci-ausente`, com as outras situações de CI do R06) |
| 3. Evidência de CI pendente sem consumir rodada | CA9, por fatos |
| 4. Evidências anteriores na rodada completa | CA5 (`invalidada` × `nao-reutilizada`); o histórico continua no envelope anterior, sem virar prova atual |

**Ajuste proposto ao ADR 0024** (texto normativo aprovado em 2026-11-29 e aplicado na implementação, com D3; o Review Result continua na `version` 1; o ADR continua `proposto`):
1. **Seção 7, estados:** `resolvido` e `retirado` exigem `evidencias` no evento. Num achado protegido, `resolvido` exige evidência produzida no head da rodada.
2. **Seção 9, validade:** acrescentar:
   - evento `resolvido` ou `retirado` sem `evidencias`, ou, protegido, sem evidência do head;
   - campo da coordenação (`validade`, `gate`, `conta_como_correcao`, `medicao`) preenchido pelo julgador;
   - `cas` diferente dos CAs esperados da spec aprovada;
   - identidade da execução técnica ausente ou com status diferente de `succeeded`. A integração de um runtime sem Execution Result declara a fonte equivalente, e a omissão nunca vale como `succeeded`.
3. **Seção 9, gate:**
   - o gate recalcula a validade e não confia em valores declarados pelo julgador;
   - `gate.bloqueios` usa os códigos fixos do CA8;
   - o CI distingue o CI obrigatório ausente, pendente, vermelho, de outro head, o projeto comprovadamente sem CI e a disponibilidade indeterminada;
   - o erro de consulta não vale como ausência de CI;
   - o projeto comprovadamente sem CI usa a verificação válida do usuário, como no fluxo atual;
   - a falta de informação indispensável bloqueia;
   - o exemplo da primeira rodada ganha `ci-ausente`.
4. **Seção 4:** na rodada completa, a evidência anterior com causa vai para `evidencias_invalidadas` e a sem causa vai para `evidencias_nao_reutilizadas` (`{id, motivo}`, com `rodada-completa`, `substituida` ou `sanitizada`; a sanitizada é a evidência sem causa cujo texto a sanitização do registro alterou). Nenhuma entra em `evidencias`. O esquema ganha a linha correspondente.
5. **Compatibilidade, "Limite de duas rodadas":**
   - não contam como correção a rodada que só acrescenta a evidência de CI sobre o mesmo head e a mesma spec, nem a rodada criada só por merge limpo da base;
   - `conta_como_correcao` é calculado pelos fatos do git, e não pelo motivo declarado;
   - um merge da base que carrega mudança conta como correção;
   - com duas correções consumidas e achado `bloqueante` ou `importante` aberto, a coordenação escala, sem terceira correção automática.
6. **Esquema:** campo opcional `medicao`, da coordenação, com `chamadas_julgador`, `duracao` (`{inicio, fim, duracao_s, coleta, fonte}`, desconhecido como `null` e coleta sem substituir o início) e `tokens` (`{valor, fonte}`). Evidência reaproveitada não é medida de economia de tokens.
7. **Esquema:** campo `conta_como_correcao` (booleano, da coordenação).
8. **Seção 3, entradas ignoradas:**
   - cada entrada relevante declara `sensibilidade` (`nao-sensivel`, `sensivel` ou `desconhecida`);
   - só a `nao-sensivel` registra SHA-256;
   - `sensivel` e `desconhecida` registram só o resultado da conferência antes e depois da rodada, sem hash, conteúdo ou tamanho, e são `verificavel: false` entre rodadas, com a I11;
   - presença e tamanho nunca contam como integridade.
9. **Exemplos:**
   - a entrada `IG1` (`.env`, com SHA-256) dos dois exemplos passa a ser um arquivo gerado declarado `nao-sensivel`, para que eles continuem coerentes com o item 8;
   - o gate da primeira rodada ganha `ci-ausente`, e os `bloqueios` dos dois exemplos passam aos códigos fixos;
   - os eventos `resolvido` da rodada 2 ganham as `evidencias` exigidas pelo item 1;
   - os dois exemplos ganham `evidencias_nao_reutilizadas: []`;
   - os campos da coordenação continuam preenchidos só pela coordenação.
10. **Esquema, "Armazenamento":** remete ao ADR 0027.

**Compatibilidade e conformidade:**

| Runtime | Nesta subentrega | Na #262 e na #263 | Conformidade declarável |
|---|---|---|---|
| Claude Code | nada muda | `fabrica:revisor` emite o objeto, e a skill chama o script | Só por execução real validada (eval sob demanda, com autorização) |
| OpenCode | nada muda | Mesma skill e mesmo `agents/revisor.md` | Inspeção e fixtures |
| Antigravity | nada muda | `agy-agents/revisor.md` com o corpo igual | Inspeção e fixtures |
| Codex | `codex/` intocado | Build regenerado e testado sem o executor real, que continua bloqueado | Só fixtures; sem conformidade nativa |

Ser compatível com o contrato não é ter conformidade comprovada. O ADR 0024 só vai a `aceito` com a #263 e com a conformidade por runtime demonstrada (B3).

**Gates e aprovação humana preservados:**
- o vínculo com a spec aprovada (`spec-diverge` e `spec-indeterminada`);
- o limite de duas correções, com escalonamento;
- a independência do julgador;
- o `base-drift.sh`;
- o CI do head;
- o escalonamento;
- o portão `pronto-revisao`;
- o merge exclusivamente humano.

**Medição:** o `stats` é fonte para a #253, que continua dona do diagnóstico. Nada muda na linha de custo nem no Usage Record v1.

**Decisões:**
- **Armazenamento:** branch órfã `fabrica-revisoes`, condicionada à política de publicação (aprovada pelo usuário, R01). Alternativas descartadas: branch da issue, comentário do PR, artefato do Actions e serviço.
- **Camadas:** três camadas, com brutos só na custódia local. Alternativa descartada: publicar o bruto com redação, porque a redação não garante a ausência de informação sensível.
- **Remoto nesta subentrega:** só remoto local de teste, imposto pelo próprio script. Alternativa descartada: depender só da disciplina do teste.
- **Entradas sensíveis:** sem hash publicado, `verificavel: false` entre sessões e I11 (R02). Alternativas descartadas: presença e tamanho, ou HMAC com chave, que exigiria gerenciamento de chaves.
- **Identidade:** head completo no caminho e série pela branch. Alternativa descartada: prefixo de 12 caracteres com tratamento de colisão.
- **Tentativas:** envelope `review_attempt` com cinco estados e registro de falha sanitizado (R04). Alternativa descartada: guardar o bruto malformado no remoto.
- **Linguagem:** Python só com a biblioteca padrão, num script com subcomandos (recomendação da triagem).
- **ADR da persistência:** 0027, porque o 0026 está reservado na branch da SPEC-258.
- **Versão:** a `version` não sobe nesta subentrega; a #262 sobe.
- **Limites:** os do R08 são propostas de engenharia, não limites de provedor.

**Fontes da documentação:**
- `gh 2.105.0`: `gh pr view --help` (`comments`, `reviews`, `headRefOid`) e `gh api --help`. Valem para a #262; esta subentrega não chama o `gh`.
- Git: `git diff -z` e `git merge-tree --write-tree`, conferidos na versão instalada quando a implementação começar.

**ADR:** `docs/adr/0027-review-results-numa-branch-orfa.md` (`proposto`) e o ajuste proposto ao `docs/adr/0024-contrato-de-revisao-agnostico-de-runtime.md`.

## Testes
- `bash scripts/test-review-result.sh`, no CI. Um ou mais casos para cada item:
  - **validação:** resultado válido e inválido; referências inexistentes; IDs duplicados ou alterados;
  - **evidências:** reutilizadas, invalidadas e não reutilizadas;
  - **mudanças:** head reescrito; mudança de ambiente, de spec e de base;
  - **achados protegidos:** rebaixamento indevido e retirada sem evidência;
  - **CI:** ausente, pendente, vermelho, de outro head, sem CI comprovado, indeterminado;
  - **persistência:** recuperação entre sessões; histórico ausente, inacessível, corrompido, reescrito e ambíguo;
  - **rodadas:** expansão injustificada; retorno à rodada completa; limite de correções e merge da base com correção;
  - **entrada e projeção:** chaves duplicadas, tipos, booleanos, intervalos, Unicode, controle e tamanho; nomes de arquivo com NUL, renomeação, exclusão e submódulo; injeção na projeção;
  - **publicação e concorrência:** publicação recusada (pública, desconhecida, remoto real); concorrência com repetição só em corrida comprovada; erro de hook ou de autenticação sem repetir.
- `bash scripts/test-revisor-agent.sh` continua passando (paridade dos agentes).
- **Aceitação da #262 e da #263:** o eval sob demanda `bash scripts/test-revisor-quality.sh` precisa continuar achando os 3 defeitos plantados e aprovando o controle limpo. Ele exige `claude -p` autenticado e só roda com autorização específica do usuário. Nesta subentrega não roda, porque o `revisor` não muda.

## Passos de produção
nenhum

## Riscos e dúvidas
- **Escopo declarado incompleto:** é o risco residual do reaproveitamento, mitigado e não eliminado.
- **Integridade e imutabilidade:** valem contra corrupção e corrida, não contra quem tem escrita (force push). A detecção do tip ajuda só a partir da primeira leitura de cada máquina.
- **Redação incompleta:** a política fechada por padrão e o `<restrito>` dos achados de segurança reduzem o risco, mas o texto livre de outras categorias pode citar algo sensível num repositório privado.
- **Entradas sensíveis:** a I11 derruba toda evidência que depende delas a cada rodada, o que reduz o reaproveitamento em projetos com `.env`.
- **Execução sem Execution Result:** a #262 precisa definir a fonte da identidade da execução do subagente no Claude Code, no OpenCode e no Antigravity. Sem ela, o gate bloqueia (`execucao-nao-confirmada`).
- **Build do Codex na #262:** pode quebrar `codex/test-codex.py`.
- **Economia:** só chega na #263 e não é medida em tokens poupados.

## Divisão da entrega
| Subentrega | Escopo | Depende de | Critérios de aceite | Benefício operacional | Estado intermediário seguro |
|---|---|---|---|---|---|
| #134 (esta spec) | Núcleo determinístico, persistência só contra origin de teste, ADR 0027 e ajuste do ADR 0024; o `gate` só como implementação preparatória (D15) | #254 | CA1–CA7 e CA10–CA15; CA8 parcial e CA9 parcial na parte do `gate`, com a conclusão transferida para a #262 (D15) | Regras objetivas fora do modelo e testadas no CI; pendências resolvidas no contrato | Nada consome o script, e nenhum dado sai da máquina |
| [#262](https://github.com/ftenorio99/fabrica/issues/262) | O revisor emite o Review Result; o `revisar` monta o `review_input`, valida, guarda, publica conforme a política, projeta e aplica o gate em concordância com a regra atual; rodadas completas; build do Codex; `version` sobe; conclusão e ativação operacional do `gate` (D15) | #134 | Na issue, mais os requisitos obrigatórios A–G do D15 | IDs e histórico entre sessões; gate auditável | Rodadas completas como hoje, com o gate mais conservador |
| [#263](https://github.com/ftenorio99/fabrica/issues/263) | Rodada incremental | #262 | Na issue | Menos releitura e menos verificação repetida | Volta à completa em qualquer dúvida |
| B3 | Isolamento técnico, conformidade por runtime e ADR 0024 a `aceito` | #263 | Na B3 | Contrato comprovado | — |

## Histórico
- 2026-11-29: criada a partir da triagem de 2026-11-29 (escopo reformulado da #134, ADR 0024 integrado no `f3296c0` e as quatro pendências do PR #261).
- 2026-11-29: ajuste pedido pelo usuário. Ele aprovou a arquitetura, a divisão (issues #262 e #263) e os ajustes conceituais do ADR 0024, e pediu R01–R08:
  - **R01, publicação:** três camadas, com publicação fechada por padrão e remoto só de teste nesta subentrega;
  - **R02, entradas ignoradas:** sem hash das sensíveis e com a I11;
  - **R03, identidade e concorrência:** head completo, alocação de tentativa, ausente, inacessível, corrompido, reescrito e ambíguo, e repetição só em corrida comprovada;
  - **R04, tentativas:** envelope com cinco estados;
  - **R05, `review_input` e gate:** esquema do `review_input` e gate que recalcula a validade;
  - **R06, CI:** as seis situações de CI;
  - **R07, rodadas:** contagem por fatos e escalonamento no limite;
  - **R08, limites e projeção:** limites, projeção segura e nomes com `-z`.

  CAs: incluídos CA1 (estrutura e limites), CA7 (tentativas), CA11 (custódia e publicação) e CA15 (renumerado); alterados todos os demais, que foram renumerados. O ajuste do ADR 0024 passou de 7 para 10 itens. Sem código na branch.
- 2026-11-29: aprovação humana registrada na issue para o commit `b433021` (spec blob `fe88f65`, ADR 0027 blob `9678283`), com a label `spec-aprovada`.
- 2026-11-29: na implementação, o usuário aprovou três divergências (D1–D3), e o texto foi atualizado para reaprovação:
  - **D1, contagem:** as correções são contadas pelas transições de head entre todas as tentativas guardadas, em qualquer estado, e não só entre as válidas (CA9);
  - **D2, entrada histórica:** o envelope ganha `entrada`, o `review_input` sanitizado da tentativa, usado na revalidação histórica (CA7 e ADR 0027);
  - **D3, evidência sanitizada:** o motivo `sanitizada` em `evidencias_nao_reutilizadas` (CA5, item 4 do ajuste do ADR 0024).

  Detalhes da implementação incluídos para a mesma reaprovação:
  - **D4:** `motivo_rodada: primeira`;
  - **D5:** a forma local da recusa por corrida (CA10);
  - **D6:** `stats --historico` (CA13);
  - **D7:** `store` sem `--remoto` usa o registro local; e, no item 9 do ajuste, as evidências dos eventos `resolvido` e os `bloqueios` em códigos.

  Removida do CA9 a frase sobre `conta_como_correcao` gravado divergente, porque nenhum valor gravado entra na conta.
- 2026-11-29: o parecer independente do candidato `5927dd2` apontou mais texto para a mesma reaprovação:
  - **D8, ADR 0027:** entram três textos:
    - o parágrafo "Destino efetivo": git sem configuração de sistema nem global, só o protocolo `file`, a configuração da custódia limitada às chaves do `git init`, sem hooks, e a conferência depois do push;
    - em "Acesso", a abertura dos diretórios sem seguir links e a ressalva das permissões 0700/0600;
    - o campo `sanitizacao` do envelope.

    A custódia também passa a recusar, em vez de corrigir, um diretório próprio com acesso de grupo ou de outros, e não toca a raiz. Um remoto local com `%` no caminho é recusado.
  - **D9, códigos do CA2:** o `validate` emite `head` para head e rodada divergentes. O `projeto` é conferido pelo envelope e pelo gate, porque o Review Result não tem esse campo.
  - **D10, I1 e I8:**
    - a I1 é barrada já na validação (`ca-incoerente`), então um anterior válido nunca a carrega;
    - na I8, a evidência `ci` não tem ambiente atual para comparar: o run de outro head cai pela I2, e no mesmo head o run é o mesmo.
  - **D11, detalhes:**
    - nome com quebra de linha ou que não é UTF-8 vira `caminho_invalido` (conservador);
    - `nao-sensivel` vale só para os caminhos de `politica_publicacao.entradas_nao_sensiveis` do `review_input`; fora deles, a entrada vira `desconhecida`;
    - o registro local separa a numeração local da do espelho de cada remoto;
    - `store latest` pode devolver `sem-valido`;
    - o bruto tem limite de 64 MiB na custódia (saída 5), para o hash e o tamanho serem exatos.
- 2026-11-29: o terceiro ciclo de correção, autorizado pelo usuário, trouxe duas decisões novas para reaprovação:
  - **D12, tentativa recusada por confidencialidade e continuidade:**
    - a tentativa com segredo vira o registro mínimo `recusado-confidencialidade` do ADR 0027 (esquema, campos proibidos e efeitos lá), em vez de sumir do histórico, e conta nas transições da contagem (CA7 e CA9);
    - as rodadas guardadas não podem ter buraco;
    - o Review Result de uma rodada pode ter rodada maior que a do anterior mais um, quando as rodadas intermediárias só têm tentativas não válidas; antes, `historico-alterado` exigia exatamente o anterior mais um, o que impedia um resultado válido depois de uma rodada recusada.
  - **D13, I8 para `ci`:** substitui o item da I8 do D10. A evidência `ci` histórica cai sempre pela I8, porque o `review_input` não traz o ambiente do CI atual e nem o mesmo head nem o mesmo run provam equivalência. As causas I1–I11 continuam acumulativas, e o CI do head atual continua chegando pelo `review_input` ao gate. Nenhum campo novo foi criado.
- 2026-11-29: o quarto ciclo de correção, autorizado pelo usuário, traz o seguinte:
  - **D12, complemento sobre o gate:**
    - a rodada do envelope julgado tem de ser a do `review_input`; se não for, os bloqueios são `rodada` e `resultado-invalido`, sem depender do veredito;
    - a continuidade é conferida a partir da rodada do envelope, sobre o histórico mais o próprio envelope;
    - rodadas só com tentativas não válidas ou recusadas preenchem o intervalo.
  - **D14:** a continuidade fica sob responsabilidade da coordenação (ADR 0027).
    - Quando a persistência de uma tentativa é recusada ou falha, ela preserva a rodada, o candidato e a ocorrência.
    - Ela não renumera rodadas, não omite transições e não inicia nova correção com lacuna não reconciliada.
    - Sem poder estabelecer a continuidade, ela bloqueia o avanço e pede intervenção humana.

    A implementação operacional é da #262. O núcleo não detecta uma tentativa que nunca lhe foi informada.
  - **Requisito registrado para a #262 e a #263:** hoje o `validate` e o gate não conferem a classificação do `classify`. Antes de ativar a revisão incremental, a integração deve impedir a reutilização de uma evidência incompatível com a classificação determinística.
- 2026-11-29: **D15, divisão da entrega**, por decisão do usuário (alternativa C), sem quinto ciclo de correção.
  - **Escopo concluído nesta subentrega:**
    - validação, classificação, invalidação de evidências, persistência, recuperação e confidencialidade;
    - registro mínimo de tentativas e contagem de correções;
    - projeção e estatísticas.
  - **Estado do `gate`:** implementação preparatória e experimental, sem autoridade operacional. Não se declara conformidade integral do `gate`, nem o CA8 integralmente atendido. O parecer favorável à correção do ciclo 4 cobre só aquela correção.
  - **Limitação conhecida:** o `gate` aceita uma entrada com rodada menor que a maior do histórico. Foi apontada pelo revisor do ciclo 4 (importante, anterior ao ciclo e não regressão).
    - **Cenário dele:** o histórico tem R1, R2 válida que aprova e R3 `julgamento-invalido` no mesmo head. O `gate` com o envelope e a entrada da R2 dá `pronto: true`.
    - O `store` e o `classify` recusam esse caso com saída 3.
    - O risco de uma autorização de rodada superada passar foi apontado **por raciocínio do revisor, sem reprodução determinística nesta rodada**.
  - **Transferência:** a conclusão operacional do `gate` passa para a #262, com os requisitos obrigatórios de aceite A–G. Eles são requisitos, não sugestões:
    - **A:** impedir autorização baseada em rodada inferior à maior já guardada. O cenário obrigatório é R1 válida, R2 válida que aprova e R3 inválida; o `gate` com o envelope e a entrada da R2 dá `pronto: false`. Uma rodada inválida posterior não restaura uma autorização anterior.
    - **B:** garantir identidade e continuidade entre o `review_input`, o envelope, o histórico, a rodada atual, o head, o projeto, a issue, o PR e a spec aprovada.
    - **C:** a coordenação preserva as tentativas cuja persistência foi recusada ou falhou (D14).
    - **D:** impedir a reutilização de evidência incompatível com a classificação determinística.
    - **E:** formalizar os códigos de bloqueio do `gate`, incluindo `rodada`.
    - **F:** revisar as invariantes do `gate` como conjunto antes da integração operacional.
    - **G:** comprovar conformidade com o ADR 0024 antes de permitir efeitos operacionais.
  - **Proibição de ativação:** nenhuma skill, agente, dispatcher ou coordenação consome o `gate` antes de a #262 demonstrar esses requisitos.
  - **Segurança e correção:** os critérios continuam valendo. Nenhum requisito foi removido, e um requisito transferido não conta como atendido.
  - **Decisões anteriores:** D12, D13 e D14 ficam como estão.
