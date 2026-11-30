# Review Result e o gate da revisão

O `/fabrica:revisar` passou a ter um núcleo determinístico ao lado da revisão de sempre (SPEC-262, ADR 0024 e ADR 0027, no repositório da fábrica). O revisor, além do relatório em Markdown, devolve o **Review Result v1**: um bloco JSON com os critérios, os achados e as evidências. O núcleo valida esse bloco, guarda cada rodada e calcula um **gate**: a resposta, sem julgamento de modelo, à pergunta "este head pode ir para `pronto-revisao`?".

Este guia explica o que muda para você. As regras ficam na [coordenação do revisar](../../skills/revisar/coordenacao.md), no [revisor](../../agents/revisor.md) e no [esquema](../../skills/revisar/review-result-v1.md).

## Os três modos
O modo é uma linha do plugin, em `skills/revisar/modo-gate.txt`, e só muda por PR na fábrica.

| Modo | O que o núcleo pode | Para você |
|---|---|---|
| `desligado` | Nada: o `revisar` não chama o núcleo. | A revisão é a de antes. |
| `sombra` (o modo entregue) | Só observar, guardar e registrar. Label, rodadas, escalonamento e base seguem a regra de antes, sem consultar o núcleo. | O comentário da revisão ganha as linhas do núcleo, abaixo. Nada mais muda. |
| `concordancia` | Só restringir: `pronto-revisao` só sai quando o gate e a regra de antes concordam. Qualquer fonte que falta bloqueia. | Chega por um PR de ativação separado, depois de a sombra mostrar que o gate concorda com a revisão. |

Um `modo-gate.txt` ausente ou com outro texto vale como `desligado`, e o comentário da revisão avisa.

## As linhas no comentário da revisão
Em `sombra` e `concordancia`, o comentário `<!-- fabrica:revisar -->` traz linhas geradas por script. Nenhuma delas muda o estado da issue nem pede ação sua ([estados](../../skills/status/estados.md#estados)).
- **`**Review Result:** <caminho> (sha256 <hash>, local|publicado)`:** onde a rodada foi guardada e o hash do registro. `local` fica só no seu clone; `publicado` está na branch órfã `fabrica-revisoes`, e isso só acontece quando a política do projeto permite.
- **`**Pedido processado:** …`:** um pedido seu no PR que a revisão tratou, com a ação (`ajuste`, `nao-procede` ou `mudanca-de-escopo`) e o commit da correção. É registro, não autorização.
- **`**Gate (sombra):** …`:** o que o gate decidiria, e se isso diverge da regra de antes. Em `sombra`, a divergência é só informação, mas é ela que mostra se a `concordancia` está pronta.
- **`**Núcleo (sombra):** indisponível — …`:** o núcleo falhou nesta rodada. A revisão segue como antes.

Quando o revisor termina mas o bloco JSON não pode ser extraído da transcrição (formato não reconhecido, bloco ausente ou repetido), o núcleo registra a tentativa como inválida (`malformado`, motivo `execucao-sem-bruto`), desde que a execução esteja comprovada: a sessão, a rodada e o encerramento da chamada. Essa tentativa não autoriza nada e não chama o revisor de novo. Sem a comprovação, a rodada fica pendente e o núcleo fica indisponível na série até a reconciliação, que só você pode fazer (`review-result.py store reconcile`; o agente é barrado).

O corpo do PR mostra os achados com ID, estado e SHA, pela projeção sanitizada do Review Result. Os IDs se mantêm entre rodadas: o `A2` da rodada 1 é o mesmo `A2` da rodada 2, agora `resolvido` ou ainda `aberto`.

## Na `concordancia`: a janela da label
Antes de aplicar `pronto-revisao`, a revisão relê o que pode ter mudado depois do julgamento: o head do PR, as labels, os pedidos novos, o CI, a base e a aprovação da spec. Se você remover `spec-aprovada` depois do julgamento, a label não sai. Logo depois de aplicar, ela relê de novo e remove a label se algo divergiu, com um comentário explicando o motivo.

Uma mudança feita nos segundos entre essas duas leituras pode conviver com a label até a próxima execução. Confira o `/fabrica:status` antes do merge, como sempre ([Revisar um PR](revisar-pr.md#antes-do-merge)).

## Limites
- Os três harnesses (Claude Code, OpenCode e Antigravity) continuam com o suporte da evidência de execução `nao-comprovado`: as provas nativas autenticadas ainda não foram feitas.
- As reservas de rodada ficam só no clone local. A publicação delas, que deixaria outro clone ver uma rodada em andamento, está pendente.
- A `concordancia` não está ligada em nenhum projeto.
