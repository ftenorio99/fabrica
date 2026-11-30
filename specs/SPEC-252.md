# SPEC-252 · Estabiliza a CA7 do teste de espera do CI

[Issue #252](https://github.com/ftenorio99/fabrica/issues/252)

A CA7 mede a fatia de 3 s e o intervalo de 2 s com um relógio controlado. O prazo parte do segundo de abertura da fatia, e o próximo horário de consulta parte do início da consulta anterior.

| ID | Critério | Verificação |
|---|---|---|
| CA1 | Primeira consulta no segundo de abertura. Três consultas em 0, 2 e 3 s, incluindo o prazo final. Resultado `continua` e exit 6. | `bash scripts/test-ci-wait.sh --ca7-slice` |
| CA2 | Primeira consulta após a virada do segundo. Duas consultas em 1 e 3 s, incluindo o prazo final. Resultado `continua` e exit 6. | Mesmo comando, com asserções próprias para o cenário B. |
| CA3 | Os dois cenários passam em 50 execuções isoladas consecutivas. A suíte completa preserva as verificações existentes. | Repetir o comando isolado 50 vezes e rodar `bash scripts/test-ci-wait.sh`. |
| CA4 | O script de produção é byte a byte idêntico à baseline. O CI continua executando a suíte. | Comparar os blobs de `scripts/ci-wait.sh` e conferir o workflow. |

O `date` e o `sleep` falsos são restritos a esses dois cenários da CA7. A mudança tem escopo de teste.
