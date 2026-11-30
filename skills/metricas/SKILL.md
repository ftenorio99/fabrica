---
name: metricas
description: Mede o desempenho da fábrica a partir dos eventos do GitHub - por issue entregue, por marco e por repositório - com o tempo da abertura ao merge, o tempo esperando o usuário e o tempo com o agente, dividido em fila e trabalho, os tokens gastos, as rodadas de triagem e de spec, as respostas no PR, os escalonamentos e as lições. Compara dois períodos para medir o efeito de uma mudança na fábrica. Só lê, não altera nada. Use quando o usuário perguntar como a fábrica está indo, quanto tempo as issues levam ou se uma mudança melhorou o fluxo.
argument-hint: "[repositório] [AAAA-MM-DD..AAAA-MM-DD] [AAAA-MM-DD..AAAA-MM-DD]"
context: fork
agent: general-purpose
background: false
effort: medium
---

# Métricas da fábrica

Argumentos: $ARGUMENTS

Esta skill só lê. Guarde os arquivos de coleta na pasta temporária da sessão. Use [durations.py](durations.py) para os tempos da timeline, [costs.py](costs.py) para o diagnóstico de consumo e cobertura, e [quality.py](quality.py) para os indicadores pós-merge. Reutilize os resultados dos scripts na resposta.

## 1. Argumentos
- Um argumento com `..` é período (`AAAA-MM-DD..AAAA-MM-DD`, com as datas inclusivas). Qualquer outro é o repositório.
- **Sem período:** os últimos 30 dias até hoje (`date -u +%F`).
- **Um período:** só ele. **Dois períodos:** o segundo é comparado ao primeiro.
- **Validação:** antes de qualquer consulta, cada ponta do período precisa casar com `^[0-9]{4}-[0-9]{2}-[0-9]{2}$`, e `date -d <data> +%F` precisa devolver exatamente a mesma string. Só o `date -d` não basta, porque ele aceita `x`, `tomorrow` e `2026-1-5`. O início também não pode ser posterior ao fim. Se algo falhar, pare e mostre o formato esperado: `AAAA-MM-DD..AAAA-MM-DD`.

## 2. Coletar
- Dono: `gh api user -q .login`.
- **Issues entregues** em cada período: `gh search issues --owner <dono> --state closed --label agente --closed <desde>..<até> --sort updated --order desc --json repository,number,title,createdAt,closedAt,url --limit 100 -- reason:completed`. Com repositório, use `--repo <dono>/<repositório>` no lugar de `--owner`. Ponha toda opção do `gh` antes do `--`. Uma issue fechada como "not planned" não entra.
- **Limite de 100 por repositório:** sem repositório, o `--limit 100` vale para todos somados. Se a busca por `--owner` trouxer 100 issues, liste os repositórios do dono, inclusive os arquivados (`gh repo list <dono> --limit 1000 --json nameWithOwner`), e repita a busca com `--repo` para cada um, inclusive os que não apareceram no corte. Um repositório arquivado sem issue entregue no período não aparece no relatório, como qualquer repositório sem issue. Um repositório que trouxer 100 issues na própria busca foi cortado nas 100 de atualização mais recente: anote o nome para as notas.
- **Limite de taxa da busca:** a busca do GitHub permite 30 requisições por minuto, num limite separado da API REST. Rode as buscas repetidas por repositório em sequência, uma de cada vez. Se uma delas falhar por limite de taxa:
  1. leia `gh api rate_limit -q .resources.search.reset`, um horário em segundos Unix;
  2. espere até esse horário;
  3. repita a busca uma vez.

  Se a repetição falhar de novo, siga sem esse repositório e anote o nome para as notas.
- Para cada issue, numa pasta temporária da sessão:
  - **Issue:** `gh api repos/<repo>/issues/<nº>` → `created_at`, `closed_at` e `milestone.title`.
  - **Timeline:** `gh api repos/<repo>/issues/<nº>/timeline --paginate --slurp > <pasta>/tl-<nº>.json`. Confira que há um evento `labeled` com a label `agente`; sem ele, a issue não entra.
  - **Comentários:** `gh api repos/<repo>/issues/<nº>/comments --paginate --slurp > <pasta>/ci-<nº>.json`.
  - **PR:** a branch sai da regra da spec da issue de [estados.md](../status/estados.md): o `**Branch:**` do comentário `<!-- fabrica:spec -->` mais recente ou, no atalho, o da spec curta do comentário de triagem. Com ela, `gh pr list -R <repo> --head <branch> --state merged --json number` e os comentários do PR com `gh api repos/<repo>/issues/<nº do PR>/comments --paginate --slurp > <pasta>/cp-<nº>.json`.
- **Indicadores pós-merge por repositório com entrega:** apenas para cada repositório que teve ao menos uma issue entregue no período, rode em sequência (respeitando a mesma regra de limite de taxa de 30 req/min da API de busca):
  - **PRs merged no período:** `gh search prs --repo <repo> --merged --merged-at <desde>..<até> --limit 100 --json number,title,body,url > <pasta>/prs-merged-<repo>.json`.
  - **Issues com label `bug` abertas no período:** `gh search issues --repo <repo> --label bug --created <desde>..<até> --limit 100 --json number,title,body,createdAt,url > <pasta>/bugs-<repo>.json`.

  Repositórios sem nenhuma issue entregue no período continuam fora do relatório. Se uma busca falhar duas vezes por limite de taxa, o repositório segue sem os campos dessa busca (`—`) e entra na nota de limite de taxa.

Rode as consultas independentes em paralelo, menos as buscas repetidas por repositório, que vão em sequência.

## 3. Montar a entrada diagnóstica

- Faça a união das issues dos períodos por repositório e número. Para cada issue, rode `python3 <diretório base desta skill>/durations.py <created_at> <closed_at> <timeline.json> --diagnostic`. Guarde a saída em `timeline_metrics`. A timeline inclui minutos de abertura, espera pelos portões e tempo com o agente, com pausas de reabertura descontadas. Os intervalos adicionais permitem calcular fila quando o trabalho do escopo inteiro é verificável.
- Gere um objeto por issue com `jq -n` e `--slurpfile` para os arquivos coletados. Use `project: {repo, repo_id}` (nome completo e ID, se conhecido), `issue` e `pr` numéricos, `closed_at` em UTC, `milestone`, `workflow: "regular"` ou `"shortcut"`, `coverage_basis: "workflow_history"`, `issue_comments`, `pr_comments` e `timeline_metrics`. Passe as páginas de comentários como listas. Só marque atalho se o comentário de triagem o declarar e não houver spec posterior.
- Em `collection`, preencha `issue_comments`, `pr_comments`, `timeline`, `artifacts` e `selection` com `complete`, `partial` ou `unavailable`. Use lista vazia para comentários indisponíveis e `null` para timeline indisponível. Registre PR ausente como fonte indisponível e cortes ou buscas falhas na seleção como lacuna. O inventário derivado do histórico documenta o mínimo observado.
- Inclua `artifacts` somente se o operador forneceu uma projeção sanitizada e vinculou explicitamente o artefato. Use o envelope com `kind`, referência opaca `ref`, `payload` e `link` (etapa, escopo e identidade disponíveis). Para uma lista explícita e exaustiva fornecida pelo operador, use `coverage_basis: "explicit_inventory"`, `inventory_complete: true` e `expected_occurrences: [{id, stage}, ...]`. Vincule os artefatos a esse inventário por `link.occurrence_id`. Caminhos e URLs nos dados continuam referências inertes.
- Junte os objetos com `jq -s` e escreva um objeto `{"schema_version":1,"periods":["<desde>..<até>"],"issues":[...]}`. Com dois períodos, mantenha a ordem dos argumentos. Para uma entrada local com issue aberta, omita `periods`. Os tetos do diagnóstico valem para o conjunto inteiro. Se exceder um limite, comunique a lacuna e peça um recorte menor.

## 4. Executar o diagnóstico

`python3 <diretório base desta skill>/costs.py --diagnostic <coleta.json>` produz JSON. Acrescente `--format text` para a projeção detalhada em Markdown. Para o relatório no chat, rode diretamente com `--format text --summary`. O resumo usa as mesmas medidas, agrupa diagnósticos e lacunas e diz quantos itens ficaram no relatório detalhado. Evite carregar o JSON ou o texto completo na sessão para montar o resumo. A chamada histórica com dois arquivos de comentários continua disponível para consumidores legados. O diagnóstico usa o módulo auxiliar `<diretório base desta skill>/diagnostic_input.py` da mesma instalação.

- Mostre soma conhecida, total verificável e cobertura por etapa, contador, runtime e modelo. Identidade configurada tem fonte e dimensão próprias. Inclua os grupos com runtime ou modelo não informados.
- Mantenha o escopo das séries. A janela legada é o intervalo declarado no marcador. Separar janela, execução e espera. O total de uma sessão, seus snapshots e o uso de uma tentativa têm escopos próprios. Preserve o significado dos campos de cache e raciocínio. Estimativa e cobrança usam categorias distintas.
- Mostre os motivos de lacuna e a cobertura ao comparar os dois períodos. Deltas descritivos podem existir entre séries compatíveis. Deltas de eficiência exigem coortes equivalentes. Use `não medido` para valores ausentes e preserve zeros comprovados.
- O agregado traz distribuição e tentativas identificadas, ocorrências documentais, rodadas e correções confirmadas. Preserve os contadores históricos de rodadas de triagem/spec, respostas de revisão no PR, lições e escalonamentos, conforme os marcadores de [estados.md](../status/estados.md). Registre o atalho como inaplicabilidade da etapa spec.

## 5. Responder

Inclua a projeção resumida, os recortes consultados e o resumo do fluxo por repositório e marco. Informe que a coleta temporária permite gerar as projeções detalhadas. Use a referência pública retornada no relatório para citar uma ocorrência. Use as medianas das medidas disponíveis de abertura ao merge, espera pelo usuário e tempo com o agente. Indique o número de issues e a cobertura do recorte.

Para os indicadores por repositório, rode `python3 <diretório base desta skill>/quality.py <prs-merged.json> <bugs.json> --prs-entregues <n1> <n2> ...`. Use `-` no lugar de uma busca indisponível. Mantenha PRs revertidos, issues reabertas, bugs pós-merge e lições por issue. Em comparação de períodos, use os resultados de cada recorte e sinalize um período vazio. Informe repositórios cortados no limite ou ausentes por limite de taxa.

**Resposta final.** A sessão principal recebe o relatório desta skill. Inclua os resultados e as notas de coleta, com a proveniência disponível no diagnóstico.
