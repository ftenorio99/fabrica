#!/usr/bin/env python3
"""Extrai a identidade e a conclusão do julgador de um artefato nativo (SPEC-262, D15).

Subcomando:
  extract --harness <claude-code|opencode|antigravity> --nonce <n>
          [--transcricao <arquivo> | --dir <dir>] [--reserva <arquivo>]
          [--configurado-modelo <m>] [--natureza <sintetica|nativa-observada>]
          --saida-bruto <arquivo> --saida-execucao <arquivo>

Lê o artefato, nunca o texto que a coordenação repassa (D8). Cada dimensão de D15
sai como {valor, fonte, natureza, versao, origem}; uma fonte indisponível vira
null, nunca um valor inventado. `succeeded` exige todos os sinais positivos de
conclusão. Sem rede, sem modelo, só a biblioteca padrão.

Layout do Claude Code assumido (sem contrato estável, ver o README das fixtures):
  <dir-da-sessao>/subagents/agent-<id>.jsonl   transcrição de cada subagente
  <dir-da-sessao>.jsonl                        transcrição da sessão pai

Registros auxiliares (lista fechada TIPOS_AUXILIARES, observada no Claude Code 2.1.332):
podem vir sem `timestamp` e sem `version`, mas exigem `sessionId` e `agentId`, que entram
nas checagens de sessão e de agente único. Depois de validados, saem da conclusão, do teto,
dos modelos e do bloco; o hash da transcrição continua sobre o arquivo inteiro. Qualquer
outro tipo sem os campos obrigatórios continua `formato-desconhecido`.

O OpenCode e o Antigravity só têm leitores sobre fixtures sintéticas (CA13): a
saída tem sempre `suporte: nao-comprovado` e `status: null`. O Codex é recusado.

Saídas: 0 extraído (mesmo com status diferente de succeeded); 2 uso; 7 artefato
inacessível (a saída de execução ainda é gravada, com tudo null).
"""

import argparse
import datetime
import hashlib
import json
import math
import os
import re
import sys

EXIT_OK, EXIT_USO, EXIT_INACESSIVEL = 0, 2, 7

HARNESSES = ("claude-code", "opencode", "antigravity")
NATUREZAS = ("sintetica", "nativa-observada")
RE_NONCE = re.compile(r"^[0-9a-f]{32}$")
RE_VERSAO = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
# Suposição sintética: só se reconhece a linha 2.x do Claude Code (a das fixtures).
VERSOES_RECONHECIDAS = ("2.",)
# Registros que a 2.1.332 grava na transcrição do subagente sem `timestamp` nem `version`
# (C262-01). Lista fechada: um tipo novo fica de fora até ser observado e testado.
TIPOS_AUXILIARES = ("data-flow-records", "api-request-blob")
# Falhas de extração determinísticas sobre um artefato completo, as únicas que a D43 aceita
# para registrar e encerrar a tentativa sem bruto. Qualquer outro motivo deixa a reserva pendente.
MOTIVOS_SEM_BRUTO = ("formato-desconhecido", "bloco-ausente", "blocos-multiplos")
RE_BLOCO = re.compile(r"```json[ \t]*\r?\n(.*?)```", re.S)
RE_KIND = re.compile(r'"kind"\s*:\s*"review_result"')

FORMATO_SINTETICO = {
    "opencode": ("sintetico-opencode", "registro-sessao-opencode-sintetico"),
    "antigravity": ("sintetico-antigravity", "artefato-invoke_subagent-sintetico"),
}


class Falha(Exception):
    def __init__(self, codigo, motivo):
        super().__init__(motivo)
        self.codigo = codigo
        self.motivo = motivo


def say(msg):
    print(f"review-execution: {msg}", file=sys.stderr)


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def ev(valor, fonte, natureza, versao, origem):
    return {"valor": valor, "fonte": fonte, "natureza": natureza, "versao": versao, "origem": origem}


def nulo():
    return ev(None, None, None, None, None)


def origem_de(caminho, sha):
    return {"caminho": caminho, "sha256": sha}


def instante(texto):
    """Interpreta um timestamp ISO 8601 com fuso; devolve None se inválido."""
    if not isinstance(texto, str):
        return None
    try:
        t = datetime.datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else None


def texto_da(msg):
    """Texto de uma mensagem: string ou lista de partes de texto."""
    c = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(p.get("text", "") for p in c
                         if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str))
    return ""


def blocos_review_result(texto):
    """Blocos ```json da mensagem que declaram o review_result."""
    return [m for m in RE_BLOCO.findall(texto) if RE_KIND.search(m)]


def ler_jsonl(caminho):
    """(linhas, truncado, formato_invalido, sha256). Falha 7 se o arquivo não abre."""
    try:
        with open(caminho, "rb") as f:
            dados = f.read()
    except OSError as e:
        raise Falha(EXIT_INACESSIVEL, f"não consegui ler {caminho}: {e.strerror}")
    linhas, truncado, invalido = analisar_jsonl(dados)
    return linhas, truncado, invalido, sha256_bytes(dados)


def analisar_jsonl(dados):
    """(linhas, truncado, formato_invalido) dos bytes de um jsonl."""
    try:
        texto = dados.decode("utf-8")
    except UnicodeDecodeError:
        return [], False, True
    brutas = [l for l in texto.split("\n") if l.strip()]
    linhas, truncado, invalido = [], False, False
    for i, l in enumerate(brutas):
        try:
            obj = json.loads(l)
        except ValueError:
            if i == len(brutas) - 1:
                truncado = True
            else:
                invalido = True
            continue
        if not isinstance(obj, dict):
            invalido = True
            continue
        linhas.append(obj)
    return linhas, truncado, invalido


def primeira_mensagem_usuario(linhas):
    for l in linhas:
        if l.get("type") == "user":
            return texto_da(l.get("message"))
    return ""


class Resultado:
    """Acumula evidências e motivos; o status sai das dimensões, nunca de um campo."""

    def __init__(self, harness):
        self.harness = harness
        self.motivos = set()
        self.dim = {k: nulo() for k in (
            "identidade", "sessao", "reserva", "unicidade", "conclusao", "truncamento",
            "custodia", "validade", "modelo_observado", "modelo_configurado",
            "runtime_configurado", "runtime_observado")}
        self.status = None
        self.status_leitor = None
        self.bruto = None
        self.entrada_sha256 = None
        self.comandos = []
        self.consumo = None
        self.agente = None


# ---------------------------------------------------------------------------
# Leitor do Claude Code
# ---------------------------------------------------------------------------
def candidatos_claude(a):
    """(arquivos candidatos, diretório da sessão ou None)."""
    if a.dir:
        d = os.path.normpath(a.dir)
        sub = os.path.join(d, "subagents")
        try:
            arqs = sorted(os.path.join(sub, n) for n in os.listdir(sub) if n.endswith(".jsonl"))
        except OSError:
            arqs = None
        return arqs, d
    t = a.transcricao
    pai = os.path.dirname(os.path.abspath(t))
    if os.path.basename(pai) == "subagents":
        d = os.path.dirname(pai)
        try:
            arqs = sorted(os.path.join(pai, n) for n in os.listdir(pai) if n.endswith(".jsonl"))
        except OSError:
            arqs = None
        return arqs, d
    return [t], None


def auxiliar(linha):
    return linha.get("type") in TIPOS_AUXILIARES


def validar_formato(linhas):
    """Devolve a versão do Claude Code se TODAS as linhas têm o formato reconhecido.

    Linha principal: `type`, `sessionId`, `timestamp`, `agentId` e `version` obrigatórios.
    Linha auxiliar (TIPOS_AUXILIARES): `sessionId` e `agentId` obrigatórios; `timestamp` e
    `version` opcionais, mas válidos e iguais aos das outras linhas quando presentes. Um
    arquivo sem nenhuma linha principal não é reconhecido."""
    if not linhas:
        return None
    versoes, principais = set(), 0
    for l in linhas:
        if not (isinstance(l.get("type"), str) and isinstance(l.get("sessionId"), str)
                and isinstance(l.get("agentId"), str)):
            return None
        if auxiliar(l):
            if "timestamp" in l and not instante(l["timestamp"]):
                return None
            if "version" in l:
                if not (isinstance(l["version"], str) and RE_VERSAO.match(l["version"])):
                    return None
                versoes.add(l["version"])
            continue
        if not (instante(l.get("timestamp")) and isinstance(l.get("version"), str)
                and RE_VERSAO.match(l["version"])):
            return None
        if l["type"] == "assistant" and not isinstance(l.get("message"), dict):
            return None
        versoes.add(l["version"])
        principais += 1
    if not principais or len(versoes) != 1:
        return None
    v = versoes.pop()
    return v if v.startswith(VERSOES_RECONHECIDAS) else None


def atribuicao(linhas, truncado, invalido, nonce):
    """Releitura determinística do próprio artefato (D43), independente da falha de extração.

    Devolve {agente, sessao, primeiro_timestamp, motivo} quando o artefato está completo
    (sem linha truncada ou inválida), todas as linhas que trazem `agentId` ou `sessionId`
    têm um só agente e uma só sessão, e a primeira mensagem do usuário tem o `nonce` e um
    `timestamp` válido; senão, None. `motivo` é a falha de extração da lista fechada
    MOTIVOS_SEM_BRUTO que o artefato produz, ou None se ele tem exatamente um bloco.
    É a única implementação: o `extract` a usa com o formato não reconhecido, e o
    `store reserve --marcar concluida --sem-bruto` relê com ela a cópia custodiada."""
    if truncado or invalido or not linhas:
        return None
    agentes = [l["agentId"] for l in linhas if "agentId" in l]
    sessoes = [l["sessionId"] for l in linhas if "sessionId" in l]
    if not agentes or not sessoes or not all(isinstance(x, str) and x for x in agentes + sessoes) \
            or len(set(agentes)) != 1 or len(set(sessoes)) != 1:
        return None
    primeira = next((l for l in linhas if l.get("type") == "user"), None)
    if primeira is None or nonce not in texto_da(primeira.get("message")) or not instante(primeira.get("timestamp")):
        return None
    if validar_formato(linhas) is None:
        motivo = "formato-desconhecido"
    else:
        principais = [l for l in linhas if not auxiliar(l)]
        final = principais[-1] if principais[-1].get("type") == "assistant" else None
        n = len(blocos_review_result(texto_da(final["message"]))) if final else 0
        motivo = "bloco-ausente" if n == 0 else ("blocos-multiplos" if n > 1 else None)
    return {"agente": agentes[0], "sessao": sessoes[0], "primeiro_timestamp": primeira["timestamp"], "motivo": motivo}


def atribuicao_do_artefato(dados, nonce):
    """`atribuicao` sobre os bytes do artefato (a cópia custodiada pelo store)."""
    linhas, truncado, invalido = analisar_jsonl(dados)
    return atribuicao(linhas, truncado, invalido, nonce)


def retorno_ao_pai(pai, sessao, agent_id):
    """Resultado da ferramenta Agent devolvido à sessão pai para aquele agentId."""
    if not pai:
        return False
    try:
        linhas, _, _, _ = ler_jsonl(pai)
    except Falha:
        return False
    for l in linhas:
        if l.get("type") != "user" or l.get("sessionId") != sessao:
            continue
        r = l.get("toolUseResult")
        if not (isinstance(r, dict) and r.get("agentId") == agent_id):
            continue
        c = (l.get("message") or {}).get("content")
        if isinstance(c, list) and any(isinstance(p, dict) and p.get("type") == "tool_result"
                                       and (p.get("is_error") is False or
                                            ("is_error" not in p and r.get("status") == "completed")) for p in c):
            return True
    return False


def _atribuicao_sem_formato(r, a, nat, linhas, truncado, invalido, escolhido, origem, sessao_env, reserva,
                            sdir, n_sub):
    """D43: com o formato não reconhecido, comprova a atribuição, o encerramento e a completude
    pelas linhas que trazem os campos, independentemente da falha. Dimensão sem prova fica nula;
    a versão fica nula (o formato não foi reconhecido); o status continua null e os motivos não
    mudam. Quem decide se a tentativa pode ser encerrada sem bruto é o store."""
    at = atribuicao(linhas, truncado, invalido, a.nonce)
    if at is None:
        return
    sufixo = " (formato nao reconhecido)"

    def E(valor, fonte):
        return ev(valor, fonte + sufixo, nat, None, origem)

    r.agente = at["agente"]
    r.dim["identidade"] = E(at["agente"], "transcricao:agentId")
    partes = set(os.path.normpath(os.path.abspath(escolhido)).split(os.sep))
    if sessao_env and at["sessao"] == sessao_env and sessao_env in partes:
        r.dim["sessao"] = E(sessao_env, "CLAUDE_CODE_SESSION_ID+transcricao:sessionId")
    lanc = instante(reserva.get("lancada_em")) if isinstance(reserva, dict) else None
    if lanc is not None and reserva.get("nonce") == a.nonce and reserva.get("estado") == "lancada" \
            and instante(at["primeiro_timestamp"]) > lanc:
        r.dim["reserva"] = E({"nonce": a.nonce, "primeiro_timestamp": at["primeiro_timestamp"],
                              "lancada_em": reserva["lancada_em"]}, "transcricao:primeira-mensagem+timestamp")
    pai = os.path.join(os.path.dirname(sdir), os.path.basename(sdir) + ".jsonl") if sdir else None
    pai_ok = bool(sessao_env) and retorno_ao_pai(pai, sessao_env, at["agente"])
    r.dim["conclusao"] = E({"fim_de_turno": None, "retorno_ao_pai": pai_ok}, "sessao-pai:toolUseResult")
    r.dim["truncamento"] = E({"artefato_truncado": False, "teto": None}, "linhas")
    if n_sub is not None:
        r.dim["unicidade"] = E({"subagentes": n_sub, "blocos": None}, "varredura-do-diretorio")


def vinculo_da_mensagem(r, a, reserva, texto):
    esperado = (reserva or {}).get("entrada_sha256")
    if esperado is None:
        return True
    marcadores = re.findall(r"(?m)^review_input_sha256=([0-9a-f]{64})[ \t]*$", texto)
    nonces = re.findall(r"(?<![A-Za-z0-9_])nonce=([0-9a-f]{32})(?![A-Za-z0-9_])", texto)
    declarados = {}
    for chave, esperado_caminho in (("review_input_path", a.entrada), ("review_sources_path", a.fontes)):
        caminhos = re.findall(rf"(?m)^{chave}=([^\r\n]+)$", texto)
        declarados[chave] = caminhos == [os.path.abspath(esperado_caminho)] if esperado_caminho else False
    if marcadores != [esperado] or nonces != [reserva.get("nonce")] or not all(declarados.values()):
        r.motivos.add("entrada-divergente")
        return False
    r.entrada_sha256 = esperado
    return True


def conferir_entrada_entregue(a, reserva):
    esperado = (reserva or {}).get("entrada_sha256")
    if esperado is None and not a.entrada:
        return
    if not esperado or not a.entrada:
        raise Falha(EXIT_USO, "extract: entrada vinculada e reserva formal obrigatórias")
    try:
        with open(a.entrada, "rb") as f:
            dados = f.read(4 * 1024 * 1024 + 1)
    except OSError:
        raise Falha(EXIT_USO, "extract: entrada vinculada ilegível")
    if sha256_bytes(dados) != esperado:
        raise Falha(EXIT_USO, "extract: entrada-divergente da reserva")
    preparo = json.loads(dados)["preparo"]
    if not a.fontes:
        raise Falha(EXIT_USO, "extract: manifesto de fontes obrigatório")
    try:
        with open(a.fontes, "rb") as f:
            manifesto = f.read(4 * 1024 * 1024 + 1)
    except OSError:
        raise Falha(EXIT_USO, "extract: manifesto de fontes ilegível")
    if sha256_bytes(manifesto) != preparo["fontes_sha256"]:
        raise Falha(EXIT_USO, "extract: manifesto divergente da entrada entregue")


CONTADORES_USO = {
    "entrada_sem_cache": "input_tokens", "criacao_cache": "cache_creation_input_tokens",
    "leitura_cache": "cache_read_input_tokens", "saida": "output_tokens",
}


def resumir_consumo(linhas, pai, agente, completo=True, teto=None):
    """Contadores por mensagem do próprio revisor; os eventos repetidos são a mesma resposta."""
    mensagens = {}
    sem_id = False
    for linha in linhas:
        if linha.get("type") != "assistant":
            continue
        mensagem = linha.get("message") or {}
        identificador = mensagem.get("id")
        if not isinstance(identificador, str) or not identificador:
            sem_id = True
            continue
        atual = mensagens.setdefault(identificador, {})
        uso = mensagem.get("usage")
        if isinstance(uso, dict):
            for chave in CONTADORES_USO.values():
                valor = uso.get(chave)
                if type(valor) is int and 0 <= valor <= 10**12:
                    atual[chave] = max(valor, atual.get(chave, 0))
    contadores = {}
    for nome, chave in CONTADORES_USO.items():
        valores = [m[chave] for m in mensagens.values() if chave in m]
        contadores[nome] = sum(valores) if valores else None
    cobertas = {nome: sum(chave in m for m in mensagens.values())
                for nome, chave in CONTADORES_USO.items()}
    observacao_completa = bool(mensagens) and not sem_id and completo
    integral = observacao_completa and all(n == len(mensagens) for n in cobertas.values())
    total = sum(contadores.values()) if integral else None
    sem_cache = None
    if observacao_completa and cobertas["entrada_sem_cache"] == cobertas["saida"] == len(mensagens):
        sem_cache = contadores["entrada_sem_cache"] + contadores["saida"]
    custo = None
    if pai and agente:
        try:
            pais, _, _, _ = ler_jsonl(pai)
            custos = []
            for linha in pais:
                retorno = linha.get("toolUseResult")
                if not isinstance(retorno, dict) or retorno.get("agentId") != agente:
                    continue
                valor = retorno.get("total_cost_usd")
                if type(valor) in (int, float) and math.isfinite(valor) and 0 <= valor <= 10**9:
                    custos.append(valor)
            if custos and len(set(custos)) == 1:
                custo = custos[0]
        except Falha:
            pass
    return dict(contadores, subtotal_sem_cache=sem_cache, total_derivado=total,
                fonte="claude-code:message.usage", cobertura="completa" if integral else
                ("parcial" if any(v is not None for v in contadores.values()) else "nao-medida"),
                mensagens_observadas=len(mensagens), mensagens_por_contador=cobertas,
                custo_usd_informado=custo,
                fonte_custo="claude-code:toolUseResult.total_cost_usd" if custo is not None else None,
                cota_plano=None, limites_tecnicos={"teto_observado": teto}, teto_configurado=None)


def comandos_observados(linhas):
    """Hashes de comandos Bash com retorno confirmado na mesma transcrição."""
    comandos, usos, retornos, ambiguos = {}, set(), {}, set()
    for linha in linhas:
        mensagem = linha.get("message")
        if not isinstance(mensagem, dict) or mensagem.get("role", linha.get("type")) != linha.get("type"):
            continue
        itens = mensagem.get("content")
        if not isinstance(itens, list):
            continue
        for item in itens:
            if not isinstance(item, dict):
                continue
            if linha["type"] == "assistant" and item.get("type") == "tool_use":
                chave = item.get("id")
                if not isinstance(chave, str) or not chave:
                    continue
                if chave in usos:
                    ambiguos.add(chave)
                usos.add(chave)
                dados = item.get("input")
                comando = dados.get("command") if isinstance(dados, dict) else None
                if item.get("name") == "Bash" and isinstance(comando, str) and comando.strip():
                    comandos[chave] = comando
            if linha["type"] == "user" and item.get("type") == "tool_result":
                chave = item.get("tool_use_id")
                if isinstance(chave, str):
                    if chave in retornos or chave not in comandos:
                        ambiguos.add(chave)
                    # O formato observado não dá sucesso de Bash pela mera omissão de is_error.
                    retornos[chave] = item.get("is_error") is False
    return sorted({sha256_bytes(cmd.encode("utf-8")) for chave, cmd in comandos.items()
                   if chave not in ambiguos and retornos.get(chave)})


def extrair_claude(a, nat, reserva):
    r = Resultado("claude-code")
    sessao_env = os.environ.get("CLAUDE_CODE_SESSION_ID") or None
    arqs, sdir = candidatos_claude(a)
    alvo = a.transcricao if a.transcricao else None

    if arqs is None or (alvo and not os.path.isfile(alvo)):
        r.motivos.add("fonte-indisponivel")
        return r, EXIT_INACESSIVEL

    # varre os candidatos: quem tem o nonce na primeira mensagem do usuário
    achados, ilegivel = [], False
    for c in arqs:
        try:
            linhas, _, _, _ = ler_jsonl(c)
        except Falha:
            ilegivel = True
            continue
        if a.nonce in primeira_mensagem_usuario(linhas):
            achados.append(c)
    verificavel = sdir is not None and not ilegivel

    abs_achados = [os.path.abspath(x) for x in achados]
    if alvo:
        escolhido = alvo if os.path.abspath(alvo) in abs_achados else None
    else:
        escolhido = achados[0] if len(achados) == 1 else None
    if not achados or (alvo and escolhido is None):
        r.motivos.add("nonce-ausente")
    if len(achados) > 1:
        r.motivos.add("nonce-duplicado")

    # unicidade do subagente (a do bloco vem depois)
    n_sub = len(achados) if verificavel else None
    if not verificavel:
        r.motivos.add("unicidade-nao-verificavel")
    elif len(achados) > 1:
        r.dim["unicidade"] = ev({"subagentes": n_sub, "blocos": None}, "varredura-do-diretorio", nat, None,
                                origem_de(sdir, None))
    if escolhido is None:
        return r, EXIT_OK

    linhas, truncado, invalido, sha_t = ler_jsonl(escolhido)
    if not vinculo_da_mensagem(r, a, reserva, primeira_mensagem_usuario(linhas)):
        return r, EXIT_OK
    origem = origem_de(escolhido, sha_t)
    r.dim["custodia"] = ev({"sha256_transcricao": sha_t, "sha256_bruto": None}, "sha256-do-arquivo", nat, None, origem)

    versao = validar_formato(linhas)
    if invalido or versao is None:
        r.motivos.add("formato-desconhecido")
        _atribuicao_sem_formato(r, a, nat, linhas, truncado, invalido, escolhido, origem, sessao_env,
                                reserva, sdir, n_sub)
        return r, EXIT_OK
    r.dim["runtime_observado"] = ev("claude-code", "transcricao:version", nat, versao, origem)
    r.dim["custodia"]["versao"] = versao

    def E(valor, fonte):
        return ev(valor, fonte, nat, versao, origem)

    # agente e sessão: sobre todas as linhas, inclusive as auxiliares
    agentes = {l["agentId"] for l in linhas}
    sessoes = {l["sessionId"] for l in linhas}
    # daqui em diante, só as linhas principais (conclusão, teto, modelos e bloco)
    linhas = [l for l in linhas if not auxiliar(l)]
    if len(agentes) != 1:
        r.motivos.add("agentes-multiplos-no-arquivo")
        return r, EXIT_OK
    aid = agentes.pop()
    r.agente = aid
    r.dim["identidade"] = E(aid, "transcricao:agentId")

    # sessão correta
    partes = set(os.path.normpath(os.path.abspath(escolhido)).split(os.sep))
    if sessao_env is None:
        r.motivos.add("sessao-nao-informada")
    elif sessoes != {sessao_env} or sessao_env not in partes:
        r.motivos.add("sessao-divergente")
    else:
        r.dim["sessao"] = E(sessao_env, "CLAUDE_CODE_SESSION_ID+transcricao:sessionId")

    # atribuição à reserva lancada
    lanc = None
    if reserva is None:
        r.motivos.add("reserva-ausente")
    elif reserva.get("nonce") != a.nonce or reserva.get("estado") != "lancada" or not instante(reserva.get("lancada_em")):
        r.motivos.add("reserva-divergente")
    else:
        lanc = instante(reserva["lancada_em"])
    primeiro = instante(linhas[0]["timestamp"])
    if lanc is not None:
        if primeiro > lanc:
            r.dim["reserva"] = E({"nonce": a.nonce, "primeiro_timestamp": linhas[0]["timestamp"],
                                  "lancada_em": reserva["lancada_em"]}, "transcricao:primeira-mensagem+timestamp")
        else:
            r.motivos.add("anterior-ao-lancamento")

    # truncamento e conclusão
    final = linhas[-1] if linhas[-1].get("type") == "assistant" else None
    fmsg = final["message"] if final else {}
    teto_saida = any(l.get("type") == "assistant" and l["message"].get("stop_reason") == "max_tokens" for l in linhas)
    teto_turnos = any(l.get("type") == "system" and l.get("subtype") == "error_max_turns" for l in linhas)
    teto = teto_saida or teto_turnos
    if truncado:
        r.motivos.add("artefato-truncado")
    if teto:
        r.motivos.add("teto")
    r.dim["truncamento"] = E({"artefato_truncado": truncado, "teto": teto}, "transcricao:stop_reason+linhas")
    fim = bool(final and fmsg.get("stop_reason") == "end_turn" and not truncado)
    pai = os.path.join(os.path.dirname(sdir), os.path.basename(sdir) + ".jsonl") if sdir else None
    pai_ok = bool(sessao_env) and retorno_ao_pai(pai, sessao_env, aid)
    r.dim["conclusao"] = E({"fim_de_turno": fim, "retorno_ao_pai": pai_ok}, "transcricao:stop_reason+sessao-pai:toolUseResult")
    if not fim:
        r.motivos.add("sem-fim-de-turno")
    if not pai_ok:
        r.motivos.add("sem-retorno-ao-pai")

    if r.entrada_sha256:
        r.comandos = comandos_observados(linhas)
        r.consumo = resumir_consumo(linhas, pai, aid, completo=fim and pai_ok and not truncado, teto=teto)
        r.consumo["limites_tecnicos"].update(saida_observada=teto_saida, turnos_observados=teto_turnos)

    # modelos observados
    modelos = sorted({l["message"]["model"] for l in linhas if l.get("type") == "assistant"
                      and isinstance(l["message"].get("model"), str) and l["message"]["model"]})
    if modelos:
        r.dim["modelo_observado"] = E(modelos, "transcricao:message.model")
        if len(modelos) > 1:
            r.motivos.add("modelo-multiplo")
    else:
        r.motivos.add("modelo-nao-observavel")

    # bloco único na mensagem final (o resto do Markdown do julgador não sai)
    blocos = blocos_review_result(texto_da(fmsg)) if final else []
    r.dim["unicidade"] = E({"subagentes": n_sub, "blocos": len(blocos)}, "varredura-do-diretorio+mensagem-final") \
        if n_sub is not None else nulo()
    if len(blocos) > 1:
        r.motivos.add("blocos-multiplos")
    elif not blocos:
        r.motivos.add("bloco-ausente")
    if len(blocos) == 1:
        bruto = blocos[0].encode("utf-8") if r.entrada_sha256 else blocos[0].strip("\n").encode("utf-8")
        r.bruto = bruto
        r.dim["custodia"]["valor"]["sha256_bruto"] = sha256_bytes(bruto)
        try:
            obj = json.loads(bruto)
            ok = isinstance(obj, dict) and obj.get("kind") == "review_result"
        except ValueError:
            ok = False
        r.dim["validade"] = E(ok, "bloco-json-da-mensagem-final")
        if not ok:
            r.motivos.add("bruto-nao-json")

    # status: nulo se a identidade ou a unicidade falham; parcial; desconhecido; succeeded
    identidade_ok = (r.dim["sessao"]["valor"] is not None and r.dim["reserva"]["valor"] is not None
                     and n_sub == 1 and "nonce-duplicado" not in r.motivos)
    if not identidade_ok or len(blocos) > 1:
        r.status = None
    elif teto:
        r.status = "parcial"
    elif truncado or not fim or not pai_ok:
        r.status = "desconhecido"
    elif len(blocos) != 1:
        r.status = None
    else:
        r.status = "succeeded"
    if r.status is None or truncado:
        r.bruto = None
        r.dim["custodia"]["valor"]["sha256_bruto"] = None
    return r, EXIT_OK


# ---------------------------------------------------------------------------
# Leitores sintéticos do OpenCode e do Antigravity (CA13)
# ---------------------------------------------------------------------------
def extrair_sintetico(a, nat, reserva):
    r = Resultado(a.harness)
    formato, fonte = FORMATO_SINTETICO[a.harness]
    r.motivos.add("suporte-nao-comprovado")
    try:
        with open(a.transcricao, "rb") as f:
            dados = f.read()
    except OSError:
        r.motivos.add("fonte-indisponivel")
        return r, EXIT_INACESSIVEL
    sha = sha256_bytes(dados)
    origem = origem_de(a.transcricao, sha)
    r.dim["custodia"] = ev({"sha256_transcricao": sha, "sha256_bruto": None}, "sha256-do-arquivo", "sintetica", None, origem)
    try:
        doc = json.loads(dados)
    except ValueError:
        doc = None
    if not (isinstance(doc, dict) and doc.get("formato") == formato and doc.get("versao") == "1"
            and isinstance(doc.get("agente"), str) and isinstance(doc.get("mensagens"), list)
            and all(isinstance(m, dict) for m in doc["mensagens"]) and doc["mensagens"]):
        r.motivos.add("formato-desconhecido")
        return r, EXIT_OK
    versao = doc["versao"]
    msgs = doc["mensagens"]
    r.dim["custodia"]["versao"] = versao

    def E(valor, f=fonte):
        return ev(valor, f, "sintetica", versao, origem)

    r.agente = doc["agente"]
    r.dim["identidade"] = E(doc["agente"])
    r.dim["runtime_observado"] = E(a.harness)
    r.dim["sessao"] = nulo()
    r.motivos.add("sessao-nao-verificavel")
    texto = msgs[0].get("texto")
    if not vinculo_da_mensagem(r, a, reserva, texto if isinstance(texto, str) else ""):
        return r, EXIT_OK
    achados = 1 if isinstance(texto, str) and a.nonce in texto else 0
    lanc = instante(reserva.get("lancada_em")) if reserva and reserva.get("nonce") == a.nonce \
        and reserva.get("estado") == "lancada" else None
    if not achados:
        r.motivos.add("nonce-ausente")
    primeiro = instante(msgs[0].get("timestamp"))
    if achados and lanc and primeiro and primeiro > lanc:
        r.dim["reserva"] = E({"nonce": a.nonce, "primeiro_timestamp": msgs[0]["timestamp"],
                              "lancada_em": reserva["lancada_em"]})
    elif achados:
        r.motivos.add("reserva-ausente-ou-anterior")
    final = msgs[-1] if msgs[-1].get("papel") == "assistente" else None
    blocos = blocos_review_result(final.get("texto") or "") if final else []
    r.dim["unicidade"] = E({"subagentes": achados, "blocos": len(blocos)})
    teto = any(m.get("fim") == "teto" for m in msgs)
    fim = bool(final and final.get("fim") == "normal")
    pai_ok = doc.get("resultado_devolvido") is True
    r.dim["truncamento"] = E({"artefato_truncado": False, "teto": teto})
    r.dim["conclusao"] = E({"fim_de_turno": fim, "retorno_ao_pai": pai_ok})
    modelos = sorted({m["modelo"] for m in msgs if m.get("papel") == "assistente" and isinstance(m.get("modelo"), str) and m["modelo"]})
    if modelos:
        r.dim["modelo_observado"] = E(modelos)
        if len(modelos) > 1:
            r.motivos.add("modelo-multiplo")
    else:
        r.motivos.add("modelo-nao-observavel")
    if len(blocos) == 1:
        r.bruto = blocos[0].encode("utf-8") if r.entrada_sha256 else blocos[0].strip("\n").encode("utf-8")
        r.dim["custodia"]["valor"]["sha256_bruto"] = sha256_bytes(r.bruto)
        try:
            obj = json.loads(r.bruto)
            r.dim["validade"] = E(isinstance(obj, dict) and obj.get("kind") == "review_result")
        except ValueError:
            r.dim["validade"] = E(False)
    # o que o leitor concluiria; o status oficial é sempre null (suporte não comprovado)
    if not achados or r.dim["reserva"]["valor"] is None or len(blocos) > 1:
        r.status_leitor = None
    elif teto:
        r.status_leitor = "parcial"
    elif len(blocos) != 1:
        r.status_leitor = None
    elif fim and pai_ok:
        r.status_leitor = "succeeded"
    else:
        r.status_leitor = "desconhecido"
    r.status = None
    if r.status_leitor is None:
        r.bruto = None
    return r, EXIT_OK


# ---------------------------------------------------------------------------
# Saída
# ---------------------------------------------------------------------------
def gravar(caminho, dados):
    fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(dados)
    os.chmod(caminho, 0o600)


def montar_saida(a, r, nat):
    dim = r.dim
    dim["runtime_configurado"] = ev(a.harness, "--harness", "declarada", None, None)
    if a.configurado_modelo:
        dim["modelo_configurado"] = ev(a.configurado_modelo, "--configurado-modelo (stage-model.sh)", "declarada", None, None)
    obs, conf = dim["modelo_observado"]["valor"], dim["modelo_configurado"]["valor"]
    divergente = None if obs is None or conf is None else (obs != [conf])
    if divergente:
        r.motivos.add("modelo-divergente")
    gate_id = r.agente if r.status is not None else None
    saida = {
        "kind": "review_execucao", "version": 1, "harness": a.harness,
        "suporte": "nao-comprovado", "nonce": a.nonce, "status": r.status,
        "motivos": sorted(r.motivos), "modelo_divergente": divergente,
        "entrada_execucao": {"fonte": f"{a.harness}:artefato-nativo" if gate_id else None,
                             "id": gate_id, "status": r.status},
        "dimensoes": {k: dim[k] for k in sorted(dim)},
    }
    if r.entrada_sha256:
        saida["entrada_sha256"] = r.entrada_sha256
        saida["comandos"] = r.comandos
        if r.consumo is not None:
            consumo = r.consumo
            if a.teto_valor is not None:
                observado = consumo[a.teto_metrica]
                consumo["teto_configurado"] = {"metrica": a.teto_metrica, "valor": a.teto_valor,
                                               "imposicao": "observacao",
                                               "excedido": observado > a.teto_valor if observado is not None else None}
            saida["consumo"] = consumo
    if a.harness != "claude-code":
        saida["status_leitor"] = r.status_leitor
    return saida


def cmd_extract(a):
    if a.harness == "codex":
        raise Falha(EXIT_USO, "harness codex recusado: o executor continua bloqueado (SPEC-262, D15)")
    if a.harness not in HARNESSES:
        raise Falha(EXIT_USO, f"harness desconhecido: {a.harness}")
    if not RE_NONCE.match(a.nonce or ""):
        raise Falha(EXIT_USO, "--nonce deve ter 32 caracteres hexadecimais minúsculos")
    if bool(a.transcricao) == bool(a.dir):
        raise Falha(EXIT_USO, "informe exatamente um entre --transcricao e --dir")
    if a.dir and a.harness != "claude-code":
        raise Falha(EXIT_USO, "--dir só vale para o claude-code")
    if (a.teto_valor is None) != (a.teto_metrica is None) or (a.teto_valor is not None and a.teto_valor < 0):
        raise Falha(EXIT_USO, "um teto exige métrica explícita e valor não negativo")
    nat = a.natureza
    if nat == "nativa-observada" and a.harness != "claude-code":
        raise Falha(EXIT_USO, "natureza nativa-observada só vale para o claude-code")
    reserva = None
    if a.reserva:
        try:
            with open(a.reserva, "rb") as f:
                reserva = json.loads(f.read())
            if not isinstance(reserva, dict):
                reserva = {}
        except OSError:
            reserva = None
        except ValueError:
            reserva = {}

    conferir_entrada_entregue(a, reserva)
    leitor = extrair_claude if a.harness == "claude-code" else extrair_sintetico
    r, codigo = leitor(a, nat, reserva)
    saida = montar_saida(a, r, nat)
    for caminho in (a.saida_bruto, a.saida_execucao):
        d = os.path.dirname(os.path.abspath(caminho))
        if not os.path.isdir(d):
            raise Falha(EXIT_USO, f"diretório de saída inexistente: {d}")
    try:
        if os.path.lexists(a.saida_bruto):
            os.unlink(a.saida_bruto)
        if r.bruto is not None:
            gravar(a.saida_bruto, r.bruto)
        gravar(a.saida_execucao, (json.dumps(saida, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    except OSError as e:
        raise Falha(EXIT_USO, f"não consegui gravar a saída: {e.strerror}")
    return codigo


def main(argv=None):
    p = argparse.ArgumentParser(prog="review-execution.py", add_help=True)
    sub = p.add_subparsers(dest="cmd")
    e = sub.add_parser("extract")
    e.add_argument("--harness", required=True)
    e.add_argument("--nonce", required=True)
    e.add_argument("--transcricao")
    e.add_argument("--dir")
    e.add_argument("--reserva")
    e.add_argument("--entrada", help="arquivo efetivamente entregue ao julgador")
    e.add_argument("--fontes", help="manifesto de fontes efetivamente entregue ao julgador")
    e.add_argument("--teto-metrica", choices=("total_derivado", "subtotal_sem_cache", "saida",
                                             "entrada_sem_cache", "criacao_cache", "leitura_cache"))
    e.add_argument("--teto-valor", type=int)
    e.add_argument("--configurado-modelo", dest="configurado_modelo")
    e.add_argument("--natureza", choices=NATUREZAS, default="sintetica")
    e.add_argument("--saida-bruto", dest="saida_bruto", required=True)
    e.add_argument("--saida-execucao", dest="saida_execucao", required=True)
    try:
        a = p.parse_args(argv)
    except SystemExit as s:
        return EXIT_OK if s.code in (0, None) else EXIT_USO
    if a.cmd != "extract":
        say("uso: review-execution.py extract ...")
        return EXIT_USO
    try:
        return cmd_extract(a)
    except Falha as f:
        say(f.motivo)
        return f.codigo


if __name__ == "__main__":
    sys.exit(main())
