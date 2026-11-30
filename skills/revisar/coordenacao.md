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
O núcleo usa a mesma chamada do revisor do passo 3 do `SKILL.md`; a ordem do legado (revisor, correções, CI, base, label) não muda.
1. **Snapshot:** `python3 <diretório base desta skill>/../../scripts/review-result.py store snapshot --issue <nº> --serie <branch> --saida <pasta nova>` (com `--remoto <url>` quando a política publica). Estado diferente de `ok` e `ausente-comprovado` segue a matriz de falhas da SPEC-262 (em `sombra`, só a linha "indisponível").
2. **Entrada:** `python3 <diretório base desta skill>/../../scripts/review-input.py build --issue <nº> --wt <wt> --pr <nº do PR> --saida <i0.json>` (com `--motivo-rodada <motivo>` quando há histórico).
3. **Reserva:** `python3 <diretório base desta skill>/../../scripts/review-result.py store reserve --entrada <i0.json>`; guarde o `nonce`. Logo antes de chamar o revisor, marque `--marcar lancada`.
4. **Revisor:** passe a ele o caminho do `<i0.json>`, o caminho do esquema (`<diretório base desta skill>/review-result-v1.md`), o Review Result anterior válido (só leitura, para manter os IDs) e o `nonce` no prompt. A rodada é sempre completa.
5. **Execução:** `python3 <diretório base desta skill>/../../scripts/review-execution.py extract --harness <claude-code|opencode|antigravity> --nonce <nonce> --transcricao <artefato nativo> --reserva <arquivo da reserva> --natureza <natureza> --saida-bruto <bruto> --saida-execucao <exec.json>`, sobre o artefato nativo da chamada. A `<natureza>` é `nativa-observada` só no Claude Code; no OpenCode e no Antigravity, `sintetica`. No Codex, o `extract` recusa o harness (D15): em `sombra`, isso vira a linha `**Núcleo (sombra):** indisponível`, e o legado segue. O suporte continua `nao-comprovado` nos três harnesses; depois, `build` de novo com `--reserva <nonce> --execucao <exec.json>` (a entrada `<in.json>`), `python3 <diretório base desta skill>/../../scripts/review-result.py classify` e `store reserve --marcar concluida --bruto <bruto> --execucao <exec.json> --entrada <in.json> --classificacao <class.json> --repo <wt>`.
6. **Persistência:** `python3 <diretório base desta skill>/../../scripts/review-result.py store put --reserva <nonce> --entrada <in.json> --bruto <bruto> --repo <wt>`; a publicação remota só acontece pela política.
7. **Gate:** sobre um snapshot novo, `python3 <diretório base desta skill>/../../scripts/review-result.py gate --snapshot … --resultado <envelope> --entrada <in.json> --repo <wt>`. O gate registra o `entrada_sha256` da entrada que avaliou.
8. **Decisão:** `python3 <diretório base desta skill>/../../scripts/review-input.py decide --modo <modo> --gate <gate.json> --gate-saida <código> --entrada <in.json> --regra-atual <pronto|nao> --put-saida <código> …`, com a **mesma** `<in.json>` do gate: o `decide` recusa o gate de outra entrada. Em `sombra`, o `decide` só devolve o registro (`efeitos_legado: []`).
9. **Base com sobreposição (CA23):** `python3 <diretório base desta skill>/../../scripts/review-input.py base --modo <modo> --drift "<linha do base-drift.sh>"`. Em `sombra`, vale a ação do legado do passo "Conferir a base", e o registro da divergência vai no comentário. Em `concordancia`, `merge-e-nova-rodada-completa`: depois do merge, uma rodada completa nova sobre o head do merge, com `--motivo-rodada base`, que não conta como correção pelos fatos.

## Janela da label em `concordancia` (D18)
Com a regra atual em `pronto`, rode `python3 <diretório base desta skill>/../../scripts/review-input.py janela --modo concordancia --entrada <in.json> --wt <wt> --custodia <custódia> --resultado <envelope> --dir <pasta nova> --regra-atual pronto --continuidade <comprovada|incerta>`. Ele faz, nesta ordem:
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
- **Ponteiro (CA22):** `python3 <diretório base desta skill>/../../scripts/review-input.py ponteiro --put <saída do put> --custodia <custódia> --issue <nº> --serie <branch>` imprime a linha `**Review Result:** <caminho> (sha256 <hash>, local|publicado)`; cole-a sem mudar. Ela não muda o estado da issue.
- **Pedidos tratados (D36):** para cada pedido do passo 2 do `SKILL.md`, `python3 <diretório base desta skill>/../../scripts/review-input.py processado --repo <dono>/<repo> --pr <nº do PR> --tipo <comentario|review|linha> --id <id> --acao <ajuste|nao-procede|mudanca-de-escopo> --commit <sha da correção|->` imprime a linha `**Pedido processado:** …`; cole-a sem mudar, junto da linha `**Pedidos lidos até:**`. O registro sozinho não autoriza nada.
- Em `sombra`, as linhas `**Gate (sombra):**` ou `**Núcleo (sombra):**` do `decide`.
- A projeção nova do Review Result só sai pelo `python3 <diretório base desta skill>/../../scripts/review-result.py render <envelope>` (sanitizado), nunca do bruto do revisor. O Markdown do revisor continua indo como hoje.

## O que vai no corpo do PR
No passo 5 do `SKILL.md`, em `sombra` e `concordancia`, acrescente ao fim da seção "Revisão automática" a saída de `python3 <diretório base desta skill>/../../scripts/review-result.py render <envelope da última rodada>`: os critérios e os achados com ID, estado e SHA. Os IDs se mantêm entre rodadas (o revisor recebe o resultado anterior só para isso, e o `validate` recusa `achado-sumiu` e `achado-id-alterado`).
