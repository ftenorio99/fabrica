# Casos adversariais (specs com CA `e2e`)

Leia este arquivo somente quando a spec tiver ao menos um CA verificado por `e2e`. Sem CA de ponta a ponta, a regra não se aplica: a spec não ganha CA nem linha nova por ela.

Com CA de ponta a ponta, para cada fluxo coberto por um deles, escreva um CA próprio, também verificado por `e2e`, para cada caso da lista abaixo que se aplica ao fluxo, dizendo a entrada e o resultado observável (mensagem, status, nada gravado):

| Caso | Aplica-se quando o fluxo |
|---|---|
| ID de outro usuário na URL ou na API | lê ou altera um registro que tem dono |
| entrada vazia ou inválida (inclusive texto malicioso, como HTML ou script num campo) | recebe dado digitado ou enviado pelo usuário |
| sessão expirada ou ausente | exige login |
| duplo envio | cria ou altera dados num envio |
| abuso de limite (acima do tamanho, da quantidade ou da frequência permitidos) | tem uma regra com limite |

- Liste os casos que não se aplicam na linha `**Casos adversariais não aplicáveis:** <caso> — <motivo>; <caso> — <motivo>`, logo abaixo da tabela de CAs, para quem revisa ver que o caso foi pensado. Com todos os casos aplicados, não escreva a linha.
- Um caso adversarial que também é caso de borda de uma regra com limite vira um CA só, que atende as duas regras.
- A lista é a do item P5 do [runbook de lançamento](../lancamento/runbook.md), mais o abuso de limite.
