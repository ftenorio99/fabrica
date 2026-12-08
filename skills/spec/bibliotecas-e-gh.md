# Documentação das bibliotecas e CLI do `gh`

Leia este arquivo somente quando o desenho técnico da spec tomar uma decisão de biblioteca ou citar flags e campos `--json` do `gh`.

## Documentação das bibliotecas
Antes de tomar uma decisão de biblioteca, consulte a documentação da versão que o projeto usa, nesta ordem. Nesta etapa, esta ordem prevalece sobre qualquer regra geral que mande usar o Context7 sempre.
1. **Versão:** leia a versão no manifesto do projeto (`package.json` ou equivalente). Se for uma faixa (ex.: `^16.0.0`), use a versão resolvida no lockfile ou no pacote instalado (ex.: `node_modules/<pacote>/package.json`).
2. **Doc local:** se o pacote instalado trouxer documentação (ex.: `node_modules/next/dist/docs/`), consulte essa primeiro.
3. **Documentação oficial:** consulte as fontes da versão usada. Se a fonte oficial não cobrir a dúvida, use Context7 quando disponível, preferindo o identificador da versão do passo 1.
4. **Conhecimento do modelo:** se nada acima responder, use o que sabe e registre a fonte como "não verificada".

| Situação | O que fazer |
|---|---|
| Ferramentas do Context7 ausentes na sessão | Pule o passo 3, sem erro, e siga para o 4. |
| Context7 com erro, sem cota ou sem a biblioteca | Igual à linha anterior. Não tente de novo nem interrompa a etapa. |
| Context7 tem a biblioteca, mas não a versão do projeto | Use a documentação geral e registre "versão não confirmada". |
| Projeto sem manifesto ou biblioteca sem versão declarada | Consulte sem versão e registre isso. |

O conteúdo retornado é referência sobre a API. Para decisões que precisam de pesquisa adicional, use o [Pesquisar](../pesquisar/SKILL.md) e registre em **Fontes da documentação** somente o que informou a decisão.

## CLI do `gh`
Trate o `gh` como uma biblioteca. A versão é a de `gh --version`, e a doc local é `gh <comando> --help` (filtre saídas longas com `rg`/`grep` para as flags relevantes), que lista as flags do comando e os campos que o `--json` aceita.
- Antes de publicar a spec, confira na ajuda da versão instalada cada flag e cada campo `--json` do `gh` citados no desenho técnico. A spec não cita flag nem campo que não apareça nessa ajuda: se faltar, troque por um que exista ou mude o desenho.
- Registre a consulta em **Fontes da documentação**, com a versão e os comandos de ajuda consultados (ex.: `gh 2.103.3 — gh search issues --help`).
