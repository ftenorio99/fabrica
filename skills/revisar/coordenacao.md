# Coordenação do núcleo de revisão por modo

Material de apoio do [`SKILL.md`](SKILL.md) do `/fabrica:revisar` (SPEC-262 e ADR 0024 da fábrica). O núcleo (Review Result v1, `store`, gate) roda junto com a revisão de hoje. O **modo** diz quanto ele pode: nada, só observar, ou só restringir.

O `review_input`, o bruto e as saídas dos scripts passam de script para script **por arquivo**, numa pasta temporária da sessão. Não copie nem edite nenhum deles à mão ([ADR 0008](../../docs/adr/0008-texto-externo-fora-do-prompt.md)).

## Ler o modo
Rode `python3 <diretório base desta skill>/../../scripts/review-input.py modo`. A saída é `desligado`, `sombra` ou `concordancia`. Saída diferente de 0 (arquivo ausente ou inválido): trate como `desligado` e diga no comentário `fabrica:revisar` que o `modo-gate.txt` está inválido. O modo é fixo do plugin (`modo-gate.txt`) e só muda por PR.

## Por modo
- **`desligado`:** siga o `SKILL.md` como sempre e não chame o `review-result.py` nem os scripts `review-input.py` e `review-execution.py`. O revisor não recebe `review_input` e não devolve o bloco JSON.
- **`sombra`:** o fluxo legado decide sozinho, sem consultar o núcleo: label, orçamento de rodadas, `escalonado`, base e respostas seguem o `SKILL.md`, como se o núcleo não existisse. O núcleo só observa, guarda e registra:
  - a falha do núcleo vira, no comentário `fabrica:revisar`, a linha `**Núcleo (sombra):** indisponível — <estado ou código>`, e o legado segue sem mudança;
  - o gate vira a linha `**Gate (sombra):** pronto` ou `**Gate (sombra):** <códigos>`, mais "divergência com a regra atual" quando o gate e o legado discordam;
  - o julgador inválido não é chamado de novo por causa do núcleo: as rodadas do legado não mudam.
- **`concordancia`:** o núcleo só restringe. `pronto-revisao` só sai quando o gate e a regra atual concordam, pela janela da label abaixo. É falha fechada: qualquer fonte indisponível, identidade incoerente ou leitura que falha não autoriza. Este modo só chega por um PR de ativação separado.

## Fluxo de uma rodada com o núcleo (`sombra` e `concordancia`)
O núcleo usa a mesma chamada do revisor do passo 3 do `SKILL.md`; a ordem do legado (revisor, correções, CI, base, label) não muda. Rode os blocos abaixo como estão, na ordem, numa mesma sessão de shell. Só o primeiro bloco tem valores a preencher, além do `<diretório base desta skill>` nos comandos; um passo que sai com código diferente de 0 interrompe os seguintes e segue a tabela "Falha por passo".

**Valores da rodada** (preencha):
```bash
cd "<worktree da issue>"
ISSUE=<nº da issue>; PR=<nº do PR>; REPO=<dono>/<repo>
MOTIVO=<vazio na primeira rodada da série; senão correcao, ci-pendente, base, repeticao-invalido ou repeticao-teto>
REGRA=<pronto se a regra atual do SKILL.md aplicaria pronto-revisao; senão nao>
```

**Preparação** (custódia do clone, pasta temporária da sessão, modo e transporte). O `REMOTO` não é preenchido à mão: ele é o `origin` só quando a configuração do projeto em `origin/main` (`.fabrica/revisoes.json`, nunca a da branch do PR) pede a publicação. Essa configuração é só o pedido: quem autoriza é a política resolvida, no passo 3. O único transporte suportado é o remoto bare local (um caminho absoluto ou uma URL do esquema file). Com o pedido e um `origin` `https`, ou com a configuração presente mas fora do formato, a preparação sai com 11 e nada segue: o núcleo não troca a publicação pedida pelo registro local em silêncio.
```bash
SERIE="$(git rev-parse --abbrev-ref HEAD)"
CUSTODIA="$(git rev-parse --path-format=absolute --git-common-dir)"
T="$(mktemp -d)"
python3 <diretório base desta skill>/../../scripts/review-input.py modo >"$T/modo"
MODO="$(cat "$T/modo")"
PEDIDO=nao
if git cat-file -e origin/main:.fabrica/revisoes.json 2>/dev/null; then
  PEDIDO="$(git show origin/main:.fabrica/revisoes.json | jq -r 'if type == "object" and (.publicar | type) == "boolean" then (if .publicar then "sim" else "nao" end) else "invalido" end' 2>/dev/null || echo invalido)"
fi
REMOTO=""
if [ "$PEDIDO" = sim ]; then REMOTO="$(git remote get-url origin 2>/dev/null || true)"; fi
case "$PEDIDO:$REMOTO" in
  nao:|sim:file:///*|sim:/*) ;;
  sim:*) echo "a main pede publicação, mas o origin não é um remoto bare local: o transporte https não publica nesta versão; nada segue (11)" >&2; (exit 11) ;;
  *) echo "a configuração de publicação em origin/main está fora do formato: nada segue (11)" >&2; (exit 11) ;;
esac
```

1. **Snapshot** (o estado diferente de `ok`, `ok-sem-ancora-previa` e `ausente-comprovado` sai com código diferente de 0) e o Review Result anterior válido, que o revisor lê do snapshot (vazio na primeira rodada):
   ```bash
   python3 <diretório base desta skill>/../../scripts/review-result.py store snapshot --issue "$ISSUE" --serie "$SERIE" --custodia "$CUSTODIA" ${REMOTO:+--remoto "$REMOTO"} --saida "$T/snap0" >"$T/snap0.json"
   python3 <diretório base desta skill>/../../scripts/review-result.py store latest --issue "$ISSUE" --serie "$SERIE" --custodia "$CUSTODIA" ${REMOTO:+--remoto "$REMOTO"} >"$T/latest.json"
   ANTERIOR="$(jq -r 'if .situacao == "valido" then "r\(.rodada + 1000 | tostring | .[1:])-t\(.tentativa + 1000 | tostring | .[1:])-\(.head).json" else "" end' "$T/latest.json")"
   ANTERIOR="${ANTERIOR:+$T/snap0/$ANTERIOR}"
   ```
2. **Entrada:**
   ```bash
   python3 <diretório base desta skill>/../../scripts/review-input.py build --issue "$ISSUE" --wt "$PWD" --repo "$REPO" --pr "$PR" --custodia "$CUSTODIA" ${REMOTO:+--remoto "$REMOTO"} \
     ${MOTIVO:+--motivo-rodada "$MOTIVO"} --saida "$T/i0.json"
   ```
3. **Política e reserva.** A política resolvida é a `politica_publicacao` da entrada (o `publicar` de `origin/main` com a visibilidade lida do `gh`, ou `null`). Ela precisa concordar com o `REMOTO` antes de qualquer reserva: com o remoto, ela autoriza a publicação (`publicar: true` e `visibilidade: private`); sem o remoto, ela não pede publicação. Se não concordar, o passo sai com 11 e nada é reservado nem publicado. Depois, a reserva (o `arquivo` da saída é o caminho da reserva que o `extract` lê) e, logo antes de chamar o revisor, o lançamento:
   ```bash
   jq '.politica_publicacao' "$T/i0.json" >"$T/politica0.json"
   PUBLICA="$(jq -r 'if type == "object" and .publicar == true and .visibilidade == "private" then "sim" else "nao" end' "$T/politica0.json")"
   if [ -n "$REMOTO" ] && [ "$PUBLICA" != sim ]; then
     echo "a política resolvida da entrada não autoriza publicar no remoto: nada é reservado (11)" >&2; (exit 11)
   elif [ -z "$REMOTO" ] && [ "$PUBLICA" = sim ]; then
     echo "a política resolvida pede publicação, mas não há transporte suportado: nada é reservado (11)" >&2; (exit 11)
   else
     python3 <diretório base desta skill>/../../scripts/review-result.py store reserve --entrada "$T/i0.json" --custodia "$CUSTODIA" ${REMOTO:+--remoto "$REMOTO"} >"$T/res.json"
     NONCE="$(jq -r .nonce "$T/res.json")"; RESERVA="$(jq -r .arquivo "$T/res.json")"
     python3 <diretório base desta skill>/../../scripts/review-result.py store reserve --marcar lancada --issue "$ISSUE" --serie "$SERIE" --nonce "$NONCE" --custodia "$CUSTODIA"
   fi
   ```
4. **Revisor:** passe a ele o caminho `$T/i0.json`, o caminho do esquema (`<diretório base desta skill>/review-result-v1.md`), o Review Result anterior válido em `$ANTERIOR` (só leitura, para manter os IDs; vazio na primeira rodada) e o `$NONCE` no prompt. A rodada é sempre completa.
5. **Execução, entrada atualizada, classificação e conclusão.** No Claude Code, o `extract` lê a sessão pelo `CLAUDE_CODE_SESSION_ID`, com a natureza `nativa-observada`. No OpenCode e no Antigravity, troque `--harness claude-code` por `--harness opencode` ou `--harness antigravity`, e `--dir "${PAI%.jsonl}" --natureza nativa-observada` por `--transcricao "<artefato nativo da chamada>" --natureza sintetica`; para eles, a conclusão sem bruto (D43) não se aplica e sai com 12. No Codex, o `extract` recusa o harness (D15), e o passo segue a tabela abaixo. O suporte continua `nao-comprovado` nos três harnesses.
   ```bash
   PAI="$(find "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects" -mindepth 2 -maxdepth 2 -name "$CLAUDE_CODE_SESSION_ID.jsonl")"
   python3 <diretório base desta skill>/../../scripts/review-execution.py extract --harness claude-code --nonce "$NONCE" --dir "${PAI%.jsonl}" --natureza nativa-observada \
     --reserva "$RESERVA" --saida-bruto "$T/bruto" --saida-execucao "$T/exec.json"
   python3 <diretório base desta skill>/../../scripts/review-input.py build --issue "$ISSUE" --wt "$PWD" --repo "$REPO" --pr "$PR" --custodia "$CUSTODIA" ${REMOTO:+--remoto "$REMOTO"} \
     ${MOTIVO:+--motivo-rodada "$MOTIVO"} --reserva "$NONCE" --execucao "$T/exec.json" --saida "$T/in.json"
   python3 <diretório base desta skill>/../../scripts/review-result.py store get --issue "$ISSUE" --serie "$SERIE" --custodia "$CUSTODIA" ${REMOTO:+--remoto "$REMOTO"} --destino "$T/hist" >/dev/null
   python3 <diretório base desta skill>/../../scripts/review-result.py classify --entrada "$T/in.json" --historico "$T/hist" --repo "$PWD" >"$T/class.json"
   if [ -f "$T/bruto" ]; then
     python3 <diretório base desta skill>/../../scripts/review-result.py store reserve --marcar concluida --issue "$ISSUE" --serie "$SERIE" --nonce "$NONCE" --custodia "$CUSTODIA" \
       --bruto "$T/bruto" --execucao "$T/exec.json" --entrada "$T/in.json" --classificacao "$T/class.json" --repo "$PWD"
   else
     python3 <diretório base desta skill>/../../scripts/review-result.py store reserve --marcar concluida --sem-bruto --issue "$ISSUE" --serie "$SERIE" --nonce "$NONCE" --custodia "$CUSTODIA" \
       --artefato "$(grep -l -- "$NONCE" "${PAI%.jsonl}"/subagents/*.jsonl)" --execucao "$T/exec.json" --entrada "$T/in.json" \
       --classificacao "$T/class.json" --repo "$PWD"
   fi
   ```
   Sem bruto, a conclusão só passa com todas as condições da D43 (tentativa inválida registrada como `malformado`, motivo `execucao-sem-bruto`). Faltando alguma, ela sai com 12 sem efeito, a reserva fica `lancada` e só a reconciliação humana a fecha. Em nenhum caso chame o revisor de novo por causa do núcleo.
6. **Persistência** (o bruto vem da custódia da reserva; a publicação remota só acontece pela política). Com o remoto, o `--politica` é a `politica_publicacao` da mesma `$T/in.json` que o `put` recebe, nunca um arquivo montado à parte: se ela mudou desde o passo 3 e não autoriza mais, o `put` sai com 11 sem publicar. Com o remoto, o envelope só é gravado no clone depois do push conferido: se o push falha (6), nada fica no registro local, a reserva fica `persistindo` e a série fica `pendente`. Resolvida a causa, repetir este mesmo comando é idempotente e fecha a reserva:
   ```bash
   jq '.politica_publicacao' "$T/in.json" >"$T/politica.json"
   python3 <diretório base desta skill>/../../scripts/review-result.py store put --reserva "$NONCE" --entrada "$T/in.json" --custodia "$CUSTODIA" ${REMOTO:+--remoto "$REMOTO" --politica "$T/politica.json"} --repo "$PWD" >"$T/put.json"
   ```
7. **Gate**, sobre um snapshot novo. O gate registra o `entrada_sha256` da entrada que avaliou:
   ```bash
   python3 <diretório base desta skill>/../../scripts/review-result.py store snapshot --issue "$ISSUE" --serie "$SERIE" --custodia "$CUSTODIA" ${REMOTO:+--remoto "$REMOTO"} --saida "$T/snap1" >"$T/snap1.json"
   python3 <diretório base desta skill>/../../scripts/review-result.py gate --snapshot "$T/snap1" --custodia "$CUSTODIA" --resultado "$T/snap1/$(basename "$(jq -r .local "$T/put.json")")" \
     --entrada "$T/in.json" --repo "$PWD" >"$T/gate.json"
   ```
8. **Decisão**, com a **mesma** `$T/in.json` do gate (o `decide` recusa o gate de outra entrada). Em `sombra`, o `decide` só devolve o registro (`efeitos_legado: []`):
   ```bash
   python3 <diretório base desta skill>/../../scripts/review-input.py decide --modo "$MODO" --gate "$T/gate.json" --gate-saida 0 --entrada "$T/in.json" --regra-atual "$REGRA" \
     --put-saida 0 --put-estado "$(jq -r .estado "$T/put.json")" --snapshot-estado "$(jq -r .estado "$T/snap1.json")" >"$T/dec.json"
   ```
9. **Base com sobreposição (CA23):** `python3 <diretório base desta skill>/../../scripts/review-input.py base --modo "$MODO" --drift "<linha do base-drift.sh>"`. Em `sombra`, vale a ação do legado do passo "Conferir a base", e o registro da divergência vai no comentário. Em `concordancia`, `merge-e-nova-rodada-completa`: depois do merge, uma rodada completa nova sobre o head do merge, com `MOTIVO=base`, que não conta como correção pelos fatos.

### Falha por passo
Um passo que sai com código diferente de 0 interrompe os seguintes. A decisão continua pelo `decide`, com o código do passo que falhou e o `--gate "$T/gate.json"` mesmo que o gate não tenha rodado. A matriz por modo e tipo de falha (D11) e a D43 da SPEC-262 valem por trás de cada linha. Em `sombra`, a linha de `registro` vai para o comentário e o legado segue sem mudança. Em `concordancia`, execute os `efeitos_legado`.

| Passo que falhou | Decisão |
|---|---|
| Preparação, 1 ou 3 com 11 (publicação pedida sem transporte suportado, remoto recusado pelo snapshot, ou política resolvida que não concorda com o `REMOTO`), antes de qualquer reserva | `python3 <diretório base desta skill>/../../scripts/review-input.py decide --modo "$MODO" --gate "$T/gate.json" --regra-atual "$REGRA" --put-saida 11 --politica indeterminada`. Nada foi reservado nem publicado; ponha também no comentário a mensagem do passo, que diz qual limitação apareceu |
| 1 ou 7, snapshot com código diferente de 0 (`pendente`, `desatualizado`, `sem-ancora`, `corrompido`, `reescrito`, `ambiguo`, `lacuna` ou `inacessivel`) | `python3 <diretório base desta skill>/../../scripts/review-input.py decide --modo "$MODO" --gate "$T/gate.json" --regra-atual "$REGRA" --put-saida 0 --snapshot-estado "$(jq -r .estado "$T/snap0.json")"` (no passo 7, `snap1.json`) |
| 2, 3 ou 5, antes da conclusão (`build`, `reserve`, `extract`, `store get`, `classify`), ou a conclusão que sai com 12 (sem as condições da D43) | `python3 <diretório base desta skill>/../../scripts/review-input.py decide --modo "$MODO" --gate "$T/gate.json" --regra-atual "$REGRA" --put-saida <código do passo>`. A reserva aberta deixa o próximo snapshot `pendente` até a reconciliação |
| 6, `store put` (3, 5, 6, 7, 8, 10 ou 11) | `python3 <diretório base desta skill>/../../scripts/review-input.py decide --modo "$MODO" --gate "$T/gate.json" --regra-atual "$REGRA" --put-saida <código>`, com `--put-registrado "$(jq -r 'if .registrado then "sim" else "nao" end' "$T/put.json")"` na saída 5 |
| 7, `gate` | `python3 <diretório base desta skill>/../../scripts/review-input.py decide --modo "$MODO" --gate "$T/gate.json" --gate-saida <código> --entrada "$T/in.json" --regra-atual "$REGRA" --put-saida 0 --put-estado "$(jq -r .estado "$T/put.json")"` |

O `store reconcile` não está nesta tabela: ele é só do usuário, e o hook `protect-main.sh` o recusa vindo do agente (D13).

## Janela da label em `concordancia` (D18)
Com a regra atual em `pronto`, rode, com as variáveis do fluxo acima:
```bash
python3 <diretório base desta skill>/../../scripts/review-input.py janela --modo concordancia --entrada "$T/in.json" --wt "$PWD" --custodia "$CUSTODIA" \
  --resultado "$T/snap1/$(basename "$(jq -r .local "$T/put.json")")" --dir "$T/janela" --regra-atual pronto --continuidade <comprovada|incerta> >"$T/janela.json"
```
Ele faz, nesta ordem:
1. **revalidação imediatamente anterior:** relê a observação fresca (head do PR, labels, pedidos, CI, base e a aprovação da spec), tira um snapshot novo e recalcula o gate e o `decide` sobre a mesma entrada revalidada;
2. **aplicação de `pronto-revisao`**, só com o `decide` em `permitir-pronto-revisao` e o head relido igual ao `avaliado_em_head`;
3. **verificação imediatamente posterior:** relê o head, as labels, os pedidos e a aprovação;
4. **compensação (remove `pronto-revisao`)** quando a verificação diverge.

Aja pelo campo `acao` da saída:

| `acao` | O que fazer |
|---|---|
| `aplicado` | O comentário `fabrica:revisar` registra o `head_autorizado` e o `instante` da saída. |
| `bloqueado` | Não aplique `pronto-revisao`. Execute os `efeitos_legado` da `decisao` (por exemplo, `escalonado` e o comentário com o `motivo`). |
| `compensado` | A label já foi removida. Comente o `motivo` (a divergência). A próxima execução recomeça do passo 1. |
| `compensacao-falhou` | Remova `pronto-revisao` à mão (`gh issue edit <nº> --remove-label pronto-revisao`), aplique `escalonado` e comente o motivo. |

**Revogação depois do julgamento (cenário obrigatório):** a aprovação válida quando a entrada foi montada não substitui a releitura antes de qualquer efeito. Se o usuário remover `spec-aprovada` (revogação) ou publicar um `fabrica:spec` novo depois do julgamento e da persistência, a revalidação lê a revogação, o gate dá `spec-nao-aprovada` e a janela sai `bloqueado`, sem efeito.

**Risco residual:** entre a revalidação e a verificação, uma mudança concorrente pode coexistir com a label por alguns segundos; depois da verificação, uma mudança só é vista na próxima execução ou pelo `/fabrica:status`.

## O que vai no comentário `fabrica:revisar`
- **Ponteiro (CA22):** `python3 <diretório base desta skill>/../../scripts/review-input.py ponteiro --put "$T/put.json" --custodia "$CUSTODIA" --issue "$ISSUE" --serie "$SERIE"` imprime a linha `**Review Result:** <caminho> (sha256 <hash>, local|publicado)`; cole-a sem mudar. Ela não muda o estado da issue.
- **Pedidos tratados (D36):** para cada pedido do passo 2 do `SKILL.md`, `python3 <diretório base desta skill>/../../scripts/review-input.py processado --repo "$REPO" --pr "$PR" --tipo <comentario|review|linha> --id <id> --acao <ajuste|nao-procede|mudanca-de-escopo> --commit <sha da correção|->` imprime a linha `**Pedido processado:** …`; cole-a sem mudar, junto da linha `**Pedidos lidos até:**`. O registro sozinho não autoriza nada.
- Em `sombra`, as linhas `**Gate (sombra):**` ou `**Núcleo (sombra):**` do `decide`.
- A projeção nova do Review Result só sai pelo `python3 <diretório base desta skill>/../../scripts/review-result.py render "$T/snap1/$(basename "$(jq -r .local "$T/put.json")")" --snapshot "$T/snap1" --custodia "$CUSTODIA"` (sanitizado), nunca do bruto do revisor. Com o `--snapshot` e a `--custodia`, ele confere o snapshot (o vigente da custódia, íntegro, da série do envelope e com o histórico em ordem) contra as reservas e acrescenta, em **Para a sua revisão**, uma linha `reconciliada: <nonce>, <motivo>` para cada reserva que o usuário fechou com `store reconcile`, com o motivo redigido (D13, D17). Em `concordancia`, depois da janela, o snapshot vigente é o da revalidação: troque o `--snapshot "$T/snap1"` por `--snapshot "$T/janela/snapshot-revalidado"`. Saída diferente de 0 (snapshot adulterado, desatualizado, de outra série ou custódia, ou reconciliação posterior a ele): não publique a projeção nova nem a linha `reconciliada` e registre o código no comentário; o legado segue. O Markdown do revisor continua indo como hoje.

## O que vai no corpo do PR
No passo 5 do `SKILL.md`, em `sombra` e `concordancia`, acrescente ao fim da seção "Revisão automática" a saída do `python3 <diretório base desta skill>/../../scripts/review-result.py render "$T/snap1/$(basename "$(jq -r .local "$T/put.json")")"` (sem `--snapshot`): os critérios e os achados com ID, estado e SHA. Os IDs se mantêm entre rodadas (o revisor recebe o resultado anterior só para isso, e o `validate` recusa `achado-sumiu` e `achado-id-alterado`).

Depois, grave o corpo completo em `$T/corpo.md` e passe-o por `python3 <diretório base desta skill>/../../scripts/review-result.py render "$T/snap1/$(basename "$(jq -r .local "$T/put.json")")" --snapshot "$T/snap1" --custodia "$CUSTODIA" --corpo "$T/corpo.md" >"$T/corpo-final.md"` (o mesmo `--snapshot` do comentário). O corpo do PR é o `$T/corpo-final.md`. Em "Para a sua revisão", ele refaz só o bloco gerado, entre os dois comentários HTML de início e de fim que o próprio comando escreve, com a nota fixa e as linhas `- reconciliada:` da série inteira, verificadas. Sem o bloco, ele o insere no fim do texto direto da seção, antes da primeira subseção. O resto do corpo fica byte a byte: anotações do usuário, subseções, linhas em branco, cercas de código e finais de linha. Títulos, `Fixes #n`, delimitadores e linhas `- reconciliada:` dentro de cercas de código ou de comentários HTML não são estrutura. Reconstruir o corpo a cada rodada não duplica nada. Não escreva no bloco à mão: o interior dele é refeito da custódia, e uma linha `- reconciliada:` fora dele é só texto, que nenhuma etapa lê como reconciliação. Estrutura ambígua (cerca ou comentário sem fechamento, nenhuma ou mais de uma seção, bloco incompleto, repetido ou fora da seção) sai com 2 e nada é alterado. Saída diferente de 0: use o corpo sem a reconciliação e registre o código no comentário.

Uma reconciliação numa série sem envelope (a única tentativa caiu antes de qualquer resultado) não tem projeção própria: ela fica na custódia e aparece na primeira projeção posterior que tiver um envelope elegível.

A linha `reconciliada` só diz que uma reserva foi fechada como `abandonada` pelo usuário. Ela não é um Review Result válido, não resolve achado, não é aprovação humana da spec nem do PR, não restaura resultado anterior, não reinicia orçamento e não muda a decisão do gate. Nenhuma etapa a lê como autorização.
