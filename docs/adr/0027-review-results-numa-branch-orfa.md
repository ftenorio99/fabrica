# ADR 0027: Review Results guardados numa branch órfã do projeto

**Status:** proposto · **Data:** 2026-11-29 · **Origem:** issue #134

## Contexto
O [ADR 0024](0024-contrato-de-revisao-agnostico-de-runtime.md) define o Review Result v1 e deixa o armazenamento para a #134 e a B3. Ele exige três coisas:
- **integridade:** o objeto guardado é o que o julgador devolveu, com a validade e o gate da coordenação;
- **rastreabilidade:** cada rodada liga-se ao head e ao PR;
- **recuperação:** a rodada seguinte acha o objeto anterior em outra sessão, em outra máquina ou no job do dispatcher, sem depender da conversa.

Nenhum banco ou serviço novo entra sem necessidade comprovada.

Restrições que pesam:
- A primeira rodada do revisor roda antes de o PR existir (`skills/revisar/SKILL.md`, passos 3 a 5).
- O que entra na branch da issue muda o head revisado e vai para a `main` no squash.
- O job do dispatcher só empurra para fora da `main` ([ADR 0021](0021-push-na-main-barrado-pelo-proxy-do-job.md)) e não tem credencial nova.
- A fábrica já guarda os screenshots numa branch órfã ([ADR 0020](0020-screenshots-das-telas-numa-branch-orfa.md)), com gravação por comandos de baixo nível do git em `scripts/publish-screenshots.sh`.

## Decisão
Cada tentativa de rodada é um arquivo JSON imutável na branch órfã `fabrica-revisoes` do repositório do projeto.
- **Caminho:** `issue-<nº>/r<rodada, 3 dígitos>-t<tentativa>-<head, 12 caracteres>.json`.
- **Formato:** JSON canônico (chaves ordenadas, UTF-8, `\n` final).
- **Integridade:** o SHA-256 dos bytes vai na mensagem do commit (`review-result: issue <n> rodada <k> tentativa <t> head <sha> sha256 <hash>`) e, quando o fluxo publicar no PR, num ponteiro dentro do comentário `fabrica:revisar`. Na leitura, um hash divergente torna o anterior corrompido, e a coordenação escala em vez de seguir.
- **Escrita:** um commit por arquivo, com índice temporário, sem tocar a branch atual, o índice nem a cópia de trabalho, e push sem force. A recusa *non-fast-forward* é o compare-and-swap: a gravação refaz sobre o `origin` novo, até 3 vezes. Um caminho existente nunca é sobrescrito:
  - o mesmo conteúdo é idempotente;
  - conteúdo diferente é conflito.
- **Tentativas parciais e inválidas:** são guardadas com `validade.resultado: invalido` e nunca são escolhidas como anterior.
- **Recuperação:** `git fetch origin fabrica-revisoes`. O anterior é a maior rodada da issue com uma tentativa `valido`. Sem nenhuma, a rodada é completa.
- **Histórico:** só acrescenta. A fábrica não edita nem apaga arquivos da branch.
- **Segredos:** a gravação recusa padrões de segredo e trechos longos. Variáveis de ambiente nunca entram, e das entradas ignoradas entra só a integridade, nunca o conteúdo.
- **Acesso:** o script `scripts/review-result.py` (`store put|get|latest|list`) é o único que lê e escreve a branch.

## Alternativas consideradas
| Alternativa | Por que não |
|---|---|
| Arquivo na branch da issue | Muda o head revisado, criando um ciclo de invalidação, e entra na `main` pelo squash. |
| Só o comentário `fabrica:revisar` do PR | Não existe na primeira rodada. Tem limite de tamanho, qualquer edição o muda sem rastro de versão, e a leitura depende da API de comentários. |
| Artefato do GitHub Actions | Expira, não existe numa sessão local e exige o `run_id` para ser achado. |
| Pasta local (`.git/fabrica/`) | Não chega ao job do dispatcher nem a outra máquina. |
| Banco, serviço ou bucket | Conta, credencial e operação novas, sem necessidade comprovada. |
| Um arquivo mutável por issue | Perderia o histórico das tentativas e exigiria travas para editar. |

## Consequências
- A rodada seguinte, o `/fabrica:status` e a #253 leem o histórico das revisões sem a conversa e em qualquer runtime que tenha `git`.
- A branch `fabrica-revisoes` cresce a cada tentativa. A limpeza das issues fechadas fica para depois, como na `fabrica-telas`.
- Num repositório público, os resultados são públicos como o código. Eles só trazem dados tirados do próprio repositório, e a recusa de segredos é obrigatória.
- A integridade detecta corrupção e troca acidental. Quem tem escrita no repositório pode reescrever o arquivo e o ponteiro, e esse risco é aceito no mesmo nível da branch da issue.
- O ponteiro no comentário `fabrica:revisar` muda o formato desse comentário. Isso entra no `skills/status/estados.md` na subentrega que ligar o fluxo (134b).
