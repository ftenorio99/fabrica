# ADR 0027: Review Results sob custódia local e publicação autorizada numa branch órfã

**Transição NEXT-005.** A Next delega a execução e o julgamento à sessão do harness. As decisões abaixo documentam o contexto histórico e os contratos preservados. Consulte a [distribuição da Next](../guias/distribuicao-next.md).

**Status:** proposto · **Data:** 2026-11-29 · **Origem:** issue #134

## Contexto
O [ADR 0024](0024-contrato-de-revisao-agnostico-de-runtime.md) define o Review Result v1 e deixa o armazenamento para a #134 e a B3. Ele exige:
- **integridade:** o objeto guardado é o que o julgador devolveu, com a validade e o gate da coordenação;
- **rastreabilidade:** cada rodada liga-se ao head e ao PR;
- **recuperação:** a rodada seguinte acha o anterior em outra sessão, em outra máquina ou no dispatcher.

Nenhum banco ou serviço novo entra sem necessidade.

Restrições que pesam:
- A primeira rodada roda antes do PR.
- O que entra na branch da issue muda o head revisado e vai para a `main` no squash.
- O dispatcher só empurra para fora da `main` ([ADR 0021](0021-push-na-main-barrado-pelo-proxy-do-job.md)).
- A fábrica já usa uma branch órfã para os screenshots ([ADR 0020](0020-screenshots-das-telas-numa-branch-orfa.md)).
- O resultado de uma revisão pode conter informação sensível: vulnerabilidade ainda não corrigida, log, caminho interno, dado do usuário, configuração, serviço. Um padrão de segredo e um limite de tamanho não bastam para garantir que ela não sai.

## Decisão
**Três camadas, separadas:**
1. **Custódia local de brutos:**
   - guarda a saída bruta do julgador, os logs e as saídas de comando;
   - fica em `<git common dir>/fabrica/revisoes-brutos/`, com permissão 0700/0600;
   - nunca é enviada. No runner descartável do dispatcher, ela termina com o job.
2. **Registro estruturado e sanitizado:** um envelope `review_attempt` por tentativa, guardado localmente em `<git common dir>/fabrica/revisoes/`. A sanitização:
   - recusa padrões de segredo;
   - aplica os limites do contrato;
   - redige e-mails, IPs, URLs fora do próprio repositório e caminhos absolutos fora da worktree;
   - nunca inclui variáveis de ambiente.
3. **Publicação remota autorizada:** o mesmo envelope vai para a branch órfã `fabrica-revisoes` do `origin` **só** com uma política explícita do projeto (`publicar: true`) e a visibilidade `private` determinada pela coordenação.
   - Um repositório público, ou de visibilidade desconhecida, recusa por padrão.
   - O texto livre dos achados `seguranca` e os trechos que eles citam são publicados como `<restrito>`.
   - O destino `https` é controlado (ajuste da SPEC-262, abaixo). Até a prova operacional autorizada, o transporte `https` real é recusado (saída 11), e a linha de comando só publica num remoto local.

**Envelope `review_attempt`:**
- **Campos:** `kind`, `version`, `projeto` (`repo` e `repo_id`), `issue`, `pr`, `serie` (a branch), `rodada`, `tentativa`, `head` (completo), `estado`, `motivos`, `sha256_bruto`, `entrada` (o `review_input` sanitizado daquela tentativa), `sanitizacao` (os campos alterados) e, conforme o estado, `resultado` ou `falha`. A exceção é o registro mínimo `recusado-confidencialidade`, que tem campos próprios (abaixo).
- **Estados:**

  | `estado` | Quando | Conteúdo |
  |---|---|---|
  | `valido` | O Review Result passa na estrutura e na coerência | o Review Result sanitizado |
  | `julgamento-invalido` | Estrutura válida, coerência violada | o Review Result sanitizado, para auditoria |
  | `parcial` | O teto de turnos foi atingido | registro de falha |
  | `malformado` | JSON inválido ou fora do esquema | registro de falha |
  | `versao-desconhecida` | `version` ou `kind` desconhecidos | registro de falha |
  | `recusado-confidencialidade` | O bruto ou o `review_input` têm um padrão de segredo (D12) | só o registro mínimo |

- **Registro mínimo `recusado-confidencialidade` (D12):**
  - **Semântica:** prova só que a tentativa existiu, em que candidato e em que rodada. Não diz nada sobre o julgamento.
  - **Campos obrigatórios, e só eles:**
    - `kind`, `version`, `projeto`, `issue`, `pr`, `serie`, `rodada`, `tentativa`, `head`;
    - `estado`: `recusado-confidencialidade`;
    - `motivos`: `["segredo"]`;
    - `ocorrencia`: `fonte` e `id` da execução e a `tentativa_coordenacao` do `review_input`, ou `null`.

    Tudo vem do `review_input` da coordenação, em formato fechado: a série e os identificadores só com letras, dígitos e `._/:-`, e nenhum valor com padrão de segredo ou e-mail.
  - **Campos proibidos:** `entrada`, `resultado`, `falha`, `sha256_bruto` e `sanitizacao`. Também ficam fora o conteúdo recusado, o trecho, o hash ou o tamanho do bruto e qualquer mensagem que reproduza o dado. O bruto não vai para a custódia.
  - **Identidades insuficientes:** sem execução identificada, ou com uma identidade fora do formato ou com padrão de segredo, nada é registrado. O registro não é fabricado.
  - **Contagem:** a tentativa entra nas transições de head da contagem de correções como qualquer outra. Repetir o julgamento no mesmo head não consome correção.
  - **Recuperação:** o registro nunca é `valido`, nunca serve de anterior e nunca fornece evidência reutilizável, nem como I10. O anterior de uma rodada seguinte continua sendo o válido da maior rodada menor, e o Review Result dela pode ter rodada maior que a do anterior mais um.
  - **`stats`:** a tentativa conta como chamada do julgador da rodada.
  - **Gate:** um registro mínimo como resultado dá `resultado-invalido`.
  - **Saída:** o `store put` sai com 5, com `registrado` e, quando não registrou, `motivo_nao_registrado` (`identidades-insuficientes`, `lacuna` ou `persistencia-<código>`). Repetir com as mesmas identidades é idempotente; outra execução vira outra tentativa.
  - **Publicação:** segue a política das outras tentativas. Nesta subentrega, só em `origin` bare temporário.
- **Continuidade das rodadas (D12):**
  - as rodadas guardadas da série vão de 1 até a maior, sem buraco;
  - uma tentativa nova é da maior rodada ou da seguinte;
  - fora disso, `store put` e `classify` saem com 3 sem guardar nada, e o gate devolve `historico-lacuna`.

  Uma tentativa que não pôde ser registrada bloqueia assim o avanço para a rodada seguinte até ser registrada.

  No gate, a rodada do envelope julgado tem de ser a do `review_input`: se não for, os bloqueios são `rodada` e `resultado-invalido`. A continuidade é conferida a partir da rodada do envelope, sobre o histórico mais o próprio envelope. Rodadas com tentativas não válidas ou recusadas preenchem o intervalo.
- **Continuidade sob responsabilidade da coordenação (D14):**
  - **Obrigação:** quando a persistência de uma tentativa é recusada ou falha, a coordenação preserva a identidade da rodada, a do candidato e a ocorrência da tentativa.
  - **Proibições:** a coordenação não renumera rodadas, não omite transições de candidato e não inicia uma nova correção enquanto houver uma lacuna de histórico não reconciliada.
  - **Impasse:** sem poder estabelecer a continuidade, a coordenação bloqueia o avanço e pede intervenção humana.

  O núcleo só detecta a lacuna entre rodadas que lhe foram informadas. Uma tentativa cuja existência nunca chegou a ele não é detectável. A implementação operacional desta obrigação pertence à #262.
- **`gate` preparatório (D15):**
  - **Estado:** na #134, o `gate` é uma implementação preparatória e experimental, sem autoridade operacional. Ninguém o consome: nem skill, nem agente, nem dispatcher, nem a coordenação.
  - **Limitação conhecida:** ele aceita uma entrada com rodada menor que a maior do histórico. O risco de autorizar uma rodada superada foi apontado por raciocínio do revisor, sem reprodução determinística.
  - **Transferência:** a conclusão e a ativação passam para a #262, que só pode ativá-lo depois de demonstrar os requisitos A–G da SPEC-134 (D15):
    - não autorizar com rodada abaixo da maior guardada;
    - identidade e continuidade completas;
    - preservação das tentativas recusadas (D14);
    - não reutilizar evidência que contradiz a classificação;
    - códigos de bloqueio formalizados;
    - invariantes revisadas como conjunto;
    - conformidade com o ADR 0024.

  Os critérios de segurança e correção continuam valendo.

- **O que o envelope não é:**
  - não muda o Review Result v1;
  - o `estado` gravado é informativo: quem lê recalcula a validade com a `entrada` daquela tentativa e o anterior válido daquele momento, e só um envelope recalculado como `valido` serve de anterior ou fornece evidência reutilizável;
  - a validade histórica não é elegibilidade no head novo: a classificação das evidências continua valendo;
  - uma evidência cujo texto a sanitização alterou não é reaproveitada (motivo `sanitizada`);
  - o bruto malformado nunca vira Review Result.

**Identidade e caminho:**
- O caminho é `issue-<nº>/serie-<branch normalizada>/r<NNN>/t<NNN>-<head completo>.json`, em JSON canônico (chaves ordenadas, UTF-8, `\n` final).
- O SHA-256 dos bytes vai na mensagem do commit (`review-result: issue <n> serie <s> rodada <k> tentativa <t> head <sha> sha256 <hash>`).
- Caminho e conteúdo com identidade divergente dão `corrompido`.
- O head completo no caminho elimina a colisão por prefixo.

**Escrita e concorrência:**
- Cada tentativa é um commit com um único arquivo novo, feito com índice temporário. A branch atual, o índice e a cópia de trabalho não mudam.
- O push é sem force.
- O número da tentativa é o maior número da rodada no `origin` recém-lido, mais 1.
- **Repetição:** só na recusa *non-fast-forward* com o `origin` comprovadamente avançado num novo `fetch`, até 3 vezes. No transporte local, a mesma corrida aparece como `reference already exists` ou `incorrect old value provided`. Erro de rede, de autenticação ou de hook falha sem repetir.
- **Destino efetivo:** o script roda o git sem configuração de sistema nem global e só com o protocolo `file`. A configuração local da custódia só pode ter as chaves do `git init`, e a custódia não pode ter hooks. Depois do push, o script confere que o commit está no destino.
- **Idempotência:** conteúdo idêntico já presente na rodada não cria tentativa nova.
- **Conflito:** um caminho existente com conteúdo diferente é conflito e nunca é sobrescrito.

**Recuperação:**
- `git fetch origin fabrica-revisoes`.
- O anterior de uma tentativa da rodada *k* é o envelope recalculado como `valido` da maior rodada menor que *k*.
- Dois `valido` diferentes na mesma rodada são `ambiguo` e escalam; iguais, vale o menor número de tentativa.
- O histórico pode estar:
  - `ausente` (sem branch ou série): rodada completa;
  - `inacessivel` (o `fetch` falhou): para sem decidir;
  - `corrompido` (hash, JSON ou identidade divergente): escala;
  - reescrito (o último tip visto, registrado na custódia local, não é ancestral do remoto): escala.

**Imutabilidade:** o push sem force impede a fábrica de reescrever a branch, mas não impede quem tem escrita de forçá-la. A fábrica não promete imutabilidade absoluta. Ela detecta a reescrita e a corrupção e recomenda proteger a branch contra force push.

**Entradas ignoradas sensíveis:** `.env` e outras de sensibilidade `sensivel` ou `desconhecida` não têm hash, conteúdo nem tamanho em nenhum registro.
- A conferência antes e depois da rodada usa um hash só em memória e na custódia local, e o registro guarda apenas `igual` ou `diferente`.
- Entre sessões, elas são `verificavel: false`, e as evidências que dependem delas caem pela I11.
- Só as entradas declaradas `nao-sensivel` pelo projeto têm SHA-256.
- Não há gerenciamento de chaves.

**Ajuste da SPEC-262:**
- **Snapshot verificado com âncora e ponteiros (D12):** o gate só aceita um snapshot do `store snapshot` da própria execução, conferido contra a âncora da custódia local (a marca d'água da série) e contra os ponteiros `**Review Result:**` publicados nos comentários. Sem âncora e com histórico conhecido, o estado é `sem-ancora`, e a perda local nunca vira primeira rodada. O runner sem publicação não opera em `concordancia` depois da primeira rodada. O limite do mesmo UID é declarado.
- **Estados da reserva (D13):** uma reserva é gravada antes de chamar o julgador e passa por `reservada`, `lancada`, `concluida`, `persistindo`, `persistida`, `fechada` ou `abandonada`, com recuperação idempotente onde há artefato. Uma reserva aberta bloqueia a série.
- **Reconciliação de autoridade limitada (D13):** o `store reconcile` só fecha uma reserva como `abandonada`, um registro mínimo que entra nas transições da contagem e nunca autoriza nem reinicia o orçamento. Ela é sinalizada no PR, e um hook a recusa vinda do agente.
- **Saída 12:** o `store snapshot` sai com 12 (`pendente`) quando há reserva aberta na série, e o gate devolve `tentativa-pendente`.
- **Política lida da `main` (D9):** a política é a de `.fabrica/revisoes.json` em `origin/main`; a da branch do PR é ignorada, para que o próprio PR não libere a publicação.
- **Destino `https` controlado (D17):** além da política e da visibilidade `private` lidas no momento do push, com o `repo_id` igual ao da entrada, o `remote.origin.url` normalizado tem de ser `https://github.com/<full_name>(.git)`, sem renomeação nem redirecionamento (`http.followRedirects=false`). O git roda sem configuração de sistema nem global, só com o protocolo `https`, sem hooks e só com o credential helper do `gh` para o `github.com`. O push vai só para `refs/heads/fabrica-revisoes`, sem force e sem tags, e o `git ls-remote` precisa confirmar o commit no ref (`publicacao-nao-confirmada`, saída 6). Isso ajusta o "Destino efetivo" acima. A credencial é a do `gh` da sessão e não fica limitada à `fabrica-revisoes`, limite declarado. A prova real é condicionada a autorização própria.
- **Classificação custodiada (D38):** ao passar a `concluida`, a reserva custodia a classificação canônica, o SHA-256 dela, o da entrada e o contexto das tentativas anteriores. O `put --reserva` recalcula a classificação sobre o contexto fixado, sem novo julgamento, e falha fechado diante de adulteração, de outra tentativa ou de custódia incompleta. O formato publicado dos envelopes não muda.
- **Início da âncora (D39):** a âncora guarda o `inicio`, `ausente-comprovado` (a série começou sem histórico) ou `sem-ancora-previa` (criada sobre um histórico existente), preservado nas atualizações. Enquanto o `inicio` não for `ausente-comprovado`, o snapshot sai `ok-sem-ancora-previa`, que nunca autoriza a `concordancia`.
- **Tentativa inválida sem bruto (D43):** a reserva `lancada` cujo leitor do Claude Code não extraiu bruto passa a `concluida` sem bruto só com todas as condições da D43: atribuição inequívoca à sessão, à reserva, ao nonce, à rodada e à tentativa; retorno positivo à sessão pai; artefato custodiado (0600, escrita exclusiva) e relido pelo mesmo leitor; candidato único, sem candidato ilegível; falha de extração da lista fechada (`formato-desconhecido`, `bloco-ausente`, `blocos-multiplos`); e recuperação idempotente. O envelope fica `malformado` (JSON inválido, com registro de falha), com os motivos `execucao-sem-bruto` e o da extração, `resultado` nulo, `tamanho_bruto` 0 e o SHA-256 da sequência vazia. Ele não tem autoridade: supera as tentativas anteriores sem restaurá-las, não é correção nem abre ciclo, e em `sombra` não tem efeito no legado. Sem alguma das condições (artefato ausente, ambíguo, ainda ativo, leitura transitória que falha, truncado, divergente ou custódia não comprovada), a reserva fica `lancada` e só a reconciliação a fecha. O formato publicado da reserva e o dos envelopes não mudam.
- **Publicação remota das reservas (D41):** pendente. As reservas ficam só na custódia local, então outro clone, máquina ou runner não vê uma tentativa em andamento, e a continuidade distribuída não é declarada comprovada.

**Acesso:** o `scripts/review-result.py` (`store put|get|latest|list`) é o único que lê e escreve as camadas. Sem publicação, a tentativa é alocada no registro local, com escrita exclusiva. Os diretórios são abertos sem seguir links, e as permissões 0700/0600 protegem contra outros usuários, não contra processos do mesmo usuário.

## Alternativas consideradas
| Alternativa | Por que não |
|---|---|
| Publicar sempre na branch órfã, com redação | A redação não garante a ausência de informação sensível, e num repositório público tudo fica exposto. |
| Arquivo na branch da issue | Muda o head revisado e entra na `main` pelo squash. |
| Só o comentário `fabrica:revisar` | Não existe na primeira rodada, tem limite de tamanho e é editável sem versão. |
| Artefato do GitHub Actions | Expira e não existe numa sessão local. |
| Só a custódia local | Não chega ao dispatcher nem a outra máquina. Fica como o modo padrão quando a publicação não é autorizada, com a recuperação limitada à máquina. |
| Prefixo do head no caminho | Exigiria tratar colisões. O head completo é curto o bastante. |
| Presença e tamanho para entradas sensíveis | Não provam integridade. |
| HMAC ou cifra das entradas sensíveis | Exigiria gerenciamento de chaves. |
| Banco, serviço ou bucket | Credencial e operação novas, sem necessidade comprovada. |

## Consequências
- Sem política de publicação, a recuperação entre sessões só funciona na mesma máquina. No dispatcher, toda rodada sem histórico local é completa. Isso é seguro, mas sem economia.
- Com a política, a rodada seguinte, o `/fabrica:status` e a #253 leem o histórico sem a conversa e em qualquer runtime com `git`.
- A `fabrica-revisoes` cresce a cada tentativa. A limpeza fica para depois, como na `fabrica-telas`.
- Entradas sensíveis reduzem o reaproveitamento, porque a I11 derruba as evidências que dependem delas.
- O ponteiro no comentário `fabrica:revisar` e a política do projeto entram na #262, com o `skills/status/estados.md` e o manual.
