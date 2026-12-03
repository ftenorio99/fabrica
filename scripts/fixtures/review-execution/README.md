# Fixtures do `review-execution.py` (SPEC-262, CA12, CA13 e C262-01)

Todas as fixtures são **sintéticas**: foram escritas à mão (pelo gerador do PR, sem nenhuma sessão real) para exercitar o leitor. Nenhuma vem de `~/.claude/projects` nem de outra transcrição real. Os ids, o `nonce` (`0123456789abcdef0123456789abcdef`), a sessão (`5e55a110-0000-4000-8000-000000000001`) e os modelos (`claude-opus-sint`) são inventados.

## O que elas provam e o que não provam

- **Provam** que o leitor aplica a tabela de D15 sobre um formato jsonl com os campos que a spec cita (`agentId`, `sessionId`, `timestamp`, `version`, `type`, `message.model`, `message.stop_reason`) e que cada caso de falha vira `null` ou o estado explícito, nunca um valor inventado.
- **Não provam** que o Claude Code grava esse formato, que a versão `2.x` é a de uma execução real, nem que o OpenCode e o Antigravity têm uma fonte nativa. A prova nativa exige captura autorizada (CA12 e CA13, "condicionado"). Pelo D3, isso mantém o `suporte: nao-comprovado` e impede a `concordancia`.

## Suposições sintéticas (a spec não define)

Todas valem como `natureza: sintetica`.

| Suposição | Onde entra |
|---|---|
| Layout `<sessao>/subagents/agent-<id>.jsonl` para o subagente e `<sessao>.jsonl` para a sessão pai | localização dos arquivos (`--dir` e `--transcricao`) |
| Linhas reconhecidas só com `type`, `sessionId`, `agentId`, `timestamp` (ISO 8601 com fuso) e `version` (`x.y.z`); só a linha `2.` é reconhecida | "formato desconhecido" dá `status: null` |
| Exceção fechada, observada na estrutura de uma transcrição do Claude Code 2.1.332 (C262-01): os registros `data-flow-records` e `api-request-blob` podem vir sem `timestamp` e sem `version`, mas exigem `sessionId` e `agentId`. Entram nas checagens de sessão e de agente único e saem da conclusão, do teto, dos modelos e do bloco. Qualquer outro tipo sem os campos continua desconhecido | `TIPOS_AUXILIARES` |
| A mensagem final do assistente com `message.stop_reason == "end_turn"` é o fim de turno normal | conclusão |
| O resultado da ferramenta Agent devolvido à sessão pai é uma linha `type: "user"` do pai com `toolUseResult.agentId` igual ao do subagente e um `tool_result` com `is_error: false`, ou sem o campo quando o retorno Agent tem `status: "completed"` | conclusão |
| Teto de saída: `message.stop_reason == "max_tokens"`. Teto de turnos: uma linha `type: "system"` com `subtype: "error_max_turns"` | `parcial` |
| A reserva (`--reserva`) traz `nonce`, `estado: lancada` e `lancada_em` (ISO 8601). O formato final é o do `store reserve` | atribuição à reserva |
| O bruto é o único bloco ` ```json ` da mensagem final com `"kind": "review_result"` | bruto e unicidade |
| OpenCode e Antigravity: um JSON único `{formato: sintetico-<harness>, versao: "1", agente, resultado_devolvido, mensagens[{papel, timestamp, texto, modelo, fim}]}`, inventado só para o leitor | CA13 |

## Casos

Cada pasta de caso tem `<sessao>/subagents/*.jsonl`, `<sessao>.jsonl` (pai, quando o caso usa) e `reserva.json`.

| Caso | Esperado (Claude Code) |
|---|---|
| `feliz` | `succeeded`, bruto extraído |
| `sessao-divergente` | `null` (o `sessionId` das linhas difere) |
| `nonce-ausente` | `null` |
| `nonce-duplicado` | `null` (dois subagentes com o `nonce`) |
| `anterior-ao-lancamento` | `null` (primeiro `timestamp` antes do `lancada`) |
| `sem-reserva` | `null` (a reserva não é passada ao `extract`) |
| `dois-blocos`, `sem-bloco` | `null` |
| `truncado` | `desconhecido` (última linha JSON cortada) |
| `sem-fim-de-turno` | `desconhecido` (última mensagem presente, sem `end_turn`) |
| `sem-retorno-ao-pai`, `retorno-com-erro` | `desconhecido` |
| `parcial-teto-de-saida`, `parcial-teto-de-turnos` | `parcial` |
| `formato-desconhecido` | `null` (versão `99.0.0`) |
| `cc-2.1.332` | `succeeded`: estrutura da 2.1.332 (registros auxiliares sem `timestamp` nem `version`, mensagem final em dois pedaços com o mesmo `message.id`, sessão pai com tipos novos), com valores inventados e nenhuma linha copiada de uma sessão real. As variantes positivas e negativas saem de cópias no próprio teste |
| `modelo-multiplo` | `succeeded`, lista com dois modelos e `modelo-divergente` |
| `modelo-nao-observavel` | `succeeded`, `modelo_observado` null |
| `bruto-nao-json` | `succeeded`, `validade: false` (a validação do esquema é do `review-result.py`) |
| `opencode-feliz`, `antigravity-feliz` | `status: null` e `status_leitor: succeeded` (suporte não comprovado) |
| `opencode-formato-desconhecido` | `null` |

A fonte indisponível (arquivo inexistente) e o Codex são testados direto no `test-review-execution.sh`, sem fixture.
