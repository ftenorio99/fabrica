#!/usr/bin/env python3
"""Núcleo determinístico do Review Result v1 (SPEC-134, ADR 0024 e ADR 0027).

Valida, classifica, guarda, recupera, projeta e avalia o gate de um Review
Result sem nenhum julgamento de modelo. Só usa a biblioteca padrão.

Subcomandos:
  validate  <resultado> [--entrada <review_input>] [--anterior <envelope>] [--fase julgador|coordenacao]
  interval  --anterior <sha> --head <sha> [--repo <dir>]
  classify  --entrada <review_input> --historico <pasta> [--anterior <envelope>] [--repo <dir>]
  gate      --resultado <envelope> --entrada <review_input> --historico <pasta> [--repo <dir>]
  render    <envelope|resultado>
  stats     <envelope> [--historico <pasta>] [--inicio <ts>] [--fim <ts>] [--coleta <ts>] [--tokens <n> --fonte-tokens <s>]
  store put     --entrada <review_input> --bruto <arquivo> [--parcial] [--remoto <url> --politica <arquivo>] [--custodia <dir>]
  store latest  --issue <n> --serie <branch> [--remoto <url>] [--custodia <dir>]
  store get     --issue <n> --serie <branch> --destino <pasta> [--remoto <url>] [--custodia <dir>]
  store list    --issue <n> --serie <branch> [--remoto <url>] [--custodia <dir>]

Sem --remoto, o store usa só o registro local da custódia (<git common dir>/fabrica).
Com --remoto, nesta subentrega, só aceita um repositório bare local (file:// ou caminho).

Os dados entram por arquivo JSON, nunca como texto de argumento (ADR 0008).

Saídas: 0 ok ou valido; 1 invalido; 2 uso; 3 conflito; 4 corrompido;
5 segredo ou limite; 6 erro do git, de rede, de autenticação, de hook ou da
custódia; 7 inacessivel; 8 histórico remoto reescrito; 9 limite-correcoes;
10 ambiguo; 11 publicação não autorizada.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata

EXIT_OK, EXIT_INVALIDO, EXIT_USO, EXIT_CONFLITO, EXIT_CORROMPIDO = 0, 1, 2, 3, 4
EXIT_LIMITE, EXIT_GIT, EXIT_INACESSIVEL, EXIT_REESCRITO = 5, 6, 7, 8
EXIT_LIMITE_CORRECOES, EXIT_AMBIGUO, EXIT_NAO_AUTORIZADO = 9, 10, 11

MAX_OBJETO = 4 * 1024 * 1024          # Review Result e review_input
MAX_ENVELOPE = 9 * 1024 * 1024        # envelope = resultado + entrada + identidade
MAX_BRUTO = 64 * 1024 * 1024          # bruto inteiro na custódia (hash e tamanho exatos)
MAX_PROFUNDIDADE = 64
MAX_ELEMENTOS = 100_000
MAX_TEXTO = 2000
MAX_CORRECOES = 2
BRANCH_REMOTA = "fabrica-revisoes"


class Falha(Exception):
    """Erro com código de saída e motivo legível."""

    def __init__(self, codigo, motivo):
        super().__init__(motivo)
        self.codigo = codigo
        self.motivo = motivo


def say(msg):
    print(f"review-result: {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# JSON estrito e limites (CA1)
# ---------------------------------------------------------------------------

class ErroJson(Exception):
    def __init__(self, codigo, detalhe):
        super().__init__(detalhe)
        self.codigo = codigo
        self.detalhe = detalhe


def _sem_duplicadas(pares):
    obj = {}
    for chave, valor in pares:
        if chave in obj:
            raise ErroJson("chave-duplicada", f"chave repetida: {chave!r}")
        obj[chave] = valor
    return obj


def _sem_constante(nome):
    raise ErroJson("numero", f"constante não permitida: {nome}")


def carregar_bytes(dados, limite=MAX_OBJETO):
    """Lê JSON estrito: tamanho, UTF-8, chaves duplicadas, NaN, profundidade,
    elementos, surrogates e caracteres de controle."""
    if len(dados) > limite:
        raise ErroJson("limite-tamanho", f"{len(dados)} bytes, acima de {limite}")
    try:
        texto = dados.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ErroJson("unicode", f"bytes que não são UTF-8: {e.reason}")
    try:
        obj = json.loads(texto, object_pairs_hook=_sem_duplicadas,
                         parse_constant=_sem_constante)
    except ErroJson:
        raise
    except (ValueError, RecursionError) as e:
        raise ErroJson("json-malformado", str(e)[:200])
    _percorrer(obj)
    return obj


def _percorrer(raiz):
    contagem = 0
    pilha = [(raiz, 1)]
    while pilha:
        valor, prof = pilha.pop()
        contagem += 1
        if contagem > MAX_ELEMENTOS:
            raise ErroJson("limite-elementos", f"mais de {MAX_ELEMENTOS} elementos")
        if prof > MAX_PROFUNDIDADE:
            raise ErroJson("limite-profundidade", f"profundidade acima de {MAX_PROFUNDIDADE}")
        if isinstance(valor, dict):
            for k, v in valor.items():
                _texto_seguro(k)
                pilha.append((v, prof + 1))
        elif isinstance(valor, list):
            for v in valor:
                pilha.append((v, prof + 1))
        elif isinstance(valor, str):
            _texto_seguro(valor)
        elif isinstance(valor, float):
            if valor != valor or valor in (float("inf"), float("-inf")):
                raise ErroJson("numero", "NaN ou infinito")


def _texto_seguro(s):
    try:
        s.encode("utf-8")
    except UnicodeEncodeError:
        raise ErroJson("unicode", "surrogate isolado")


def carregar_arquivo(caminho, limite=MAX_OBJETO):
    try:
        with open(caminho, "rb") as f:
            dados = f.read(limite + 1)
    except OSError as e:
        raise Falha(EXIT_USO, f"não consegui ler {caminho}: {e.strerror}")
    return carregar_bytes(dados, limite)


def canonico(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def sha256_hex(dados):
    return hashlib.sha256(dados).hexdigest()


# ---------------------------------------------------------------------------
# Esquema (CA1, CA2): verificador pequeno e estrito
# ---------------------------------------------------------------------------

RE_SHA = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
RE_HEX64 = re.compile(r"^[0-9a-f]{64}$")
RE_CONTROLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
RE_CONTROLE_ESTRITO = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class Erros:
    def __init__(self):
        self.itens = []

    def add(self, codigo, detalhe):
        self.itens.append((codigo, detalhe))

    def __bool__(self):
        return bool(self.itens)

    def codigos(self):
        return sorted({c for c, _ in self.itens})


def _tipo_ok(valor, tipo):
    if tipo == "bool":
        return isinstance(valor, bool)
    if tipo == "int":
        return isinstance(valor, int) and not isinstance(valor, bool)
    if tipo == "str":
        return isinstance(valor, str)
    return False


class S:
    """Construtores das regras de esquema."""

    @staticmethod
    def texto(nulo=False):
        return ("texto", nulo)

    @staticmethod
    def ident(padrao, nulo=False):
        return ("ident", re.compile(padrao), nulo)

    @staticmethod
    def sha(nulo=False):
        return ("sha", nulo)

    @staticmethod
    def inteiro(minimo, maximo, nulo=False):
        return ("int", minimo, maximo, nulo)

    @staticmethod
    def booleano(nulo=False):
        return ("bool", nulo)

    @staticmethod
    def enum(*valores, nulo=False):
        return ("enum", frozenset(valores), nulo)

    @staticmethod
    def lista(item):
        return ("lista", item)

    @staticmethod
    def obj(campos, opcionais=None, nulo=False):
        return ("obj", campos, opcionais or {}, nulo)

    @staticmethod
    def mapa(valor):
        return ("mapa", valor)

    @staticmethod
    def caminho(nulo=False):
        return ("caminho", nulo)

    @staticmethod
    def qualquer():
        return ("qualquer",)

    @staticmethod
    def uniao(*regras):
        return ("uniao", regras)


def checar(valor, regra, onde, erros):
    tipo = regra[0]
    nulo = regra[-1] if tipo in ("texto", "ident", "sha", "int", "bool", "enum", "obj", "caminho") else False
    if tipo == "qualquer":
        return
    if valor is None:
        if not nulo:
            erros.add("tipo", f"{onde}: nulo não permitido")
        return
    if tipo == "qualquer":
        return
    if tipo == "uniao":
        for r in regra[1]:
            sub = Erros()
            checar(valor, r, onde, sub)
            if not sub:
                return
        erros.add("esquema", f"{onde}: nenhuma forma aceita")
        return
    if tipo == "texto":
        if not _tipo_ok(valor, "str"):
            erros.add("tipo", f"{onde}: esperava texto")
        elif len(valor) > MAX_TEXTO:
            erros.add("limite-texto", f"{onde}: {len(valor)} caracteres")
        elif RE_CONTROLE.search(valor):
            erros.add("controle", f"{onde}: caractere de controle")
        return
    if tipo in ("ident", "sha", "caminho"):
        if not _tipo_ok(valor, "str"):
            erros.add("tipo", f"{onde}: esperava texto")
            return
        if RE_CONTROLE_ESTRITO.search(valor):
            erros.add("controle", f"{onde}: caractere de controle")
            return
        if len(valor) > MAX_TEXTO:
            erros.add("limite-texto", f"{onde}: {len(valor)} caracteres")
            return
        if tipo == "ident" and not regra[1].match(valor):
            erros.add("esquema", f"{onde}: identificador fora do padrão ({valor!r})")
        if tipo == "sha" and not RE_SHA.match(valor):
            erros.add("esquema", f"{onde}: SHA inválido")
        if tipo == "caminho" and (valor.startswith("/") or valor == ""):
            erros.add("esquema", f"{onde}: caminho deve ser relativo e não vazio")
        return
    if tipo == "int":
        if not _tipo_ok(valor, "int"):
            erros.add("tipo", f"{onde}: esperava inteiro")
        elif not (regra[1] <= valor <= regra[2]):
            erros.add("intervalo", f"{onde}: {valor} fora de {regra[1]}..{regra[2]}")
        return
    if tipo == "bool":
        if not _tipo_ok(valor, "bool"):
            erros.add("tipo", f"{onde}: esperava booleano")
        return
    if tipo == "enum":
        if not _tipo_ok(valor, "str") or valor not in regra[1]:
            erros.add("esquema", f"{onde}: valor {valor!r} fora de {sorted(regra[1])}")
        return
    if tipo == "lista":
        if not isinstance(valor, list):
            erros.add("tipo", f"{onde}: esperava lista")
            return
        for i, item in enumerate(valor):
            checar(item, regra[1], f"{onde}[{i}]", erros)
        return
    if tipo == "mapa":
        if not isinstance(valor, dict):
            erros.add("tipo", f"{onde}: esperava objeto")
            return
        for k, v in valor.items():
            if RE_CONTROLE_ESTRITO.search(k):
                erros.add("controle", f"{onde}: chave com caractere de controle")
            checar(v, regra[1], f"{onde}.{k}", erros)
        return
    if tipo == "obj":
        if not isinstance(valor, dict):
            erros.add("tipo", f"{onde}: esperava objeto")
            return
        campos, opcionais = regra[1], regra[2]
        for k in valor:
            if k not in campos and k not in opcionais:
                erros.add("esquema", f"{onde}: campo desconhecido {k!r}")
        for k, r in campos.items():
            if k not in valor:
                erros.add("esquema", f"{onde}: falta o campo {k!r}")
            else:
                checar(valor[k], r, f"{onde}.{k}", erros)
        for k, r in opcionais.items():
            if k in valor:
                checar(valor[k], r, f"{onde}.{k}", erros)
        return
    raise AssertionError(tipo)


PROVENIENCIA = S.obj({"valor": S.texto(nulo=True), "fonte": S.texto(nulo=True)})
INTEGRIDADE = S.obj({"algoritmo": S.enum("sha256"),
                     "valor": S.ident(r"^[0-9a-f]{64}$")}, nulo=True)
ENTRADA_IGNORADA = S.obj(
    {"id": S.ident(r"^IG[1-9][0-9]{0,5}$"), "caminho": S.caminho(),
     "origem": S.texto(), "verificavel": S.booleano(),
     "integridade_antes": INTEGRIDADE, "integridade_depois": INTEGRIDADE,
     "condicao": S.texto()},
    {"sensibilidade": S.enum("nao-sensivel", "sensivel", "desconhecida"),
     "conferencia_rodada": S.enum("igual", "diferente", nulo=True)})
DEPENDENCIA_EXTERNA = S.obj({"descricao": S.texto(), "verificavel": S.booleano()})
AMBIENTE = S.obj(
    {"id": S.ident(r"^AMB[1-9][0-9]{0,5}$"), "executor": S.enum("etapa", "ci"),
     "runtime_observado": PROVENIENCIA,
     "isolamento": S.enum("sbx", "sem-sandbox", "job-dispatcher", "runner-ci"),
     "ferramentas": S.mapa(S.texto()),
     "entradas_ignoradas": S.lista(ENTRADA_IGNORADA),
     "dependencias_externas": S.lista(DEPENDENCIA_EXTERNA),
     "run_url": S.texto(nulo=True)})

_EV_COMUM = {
    "id": S.ident(r"^E[1-9][0-9]{0,5}$"),
    "natureza": S.enum("existencia", "comportamento"),
    "head": S.sha(), "base_sha": S.sha(),
    "escopo": S.lista(S.caminho()), "escopo_completo": S.booleano(),
    "motivo_escopo": S.texto(),
    "produzida_por": S.enum("verificador", "julgador", "ci", "usuario"),
    "reaproveitada_de": S.inteiro(1, 999, nulo=True),
}
_EV_TIPOS = {
    "comando": {"comando": S.texto(), "exit_code": S.inteiro(0, 255),
                "resumo": S.texto(), "ambiente": S.ident(r"^AMB[1-9][0-9]{0,5}$"),
                "assinatura_ambiente": S.texto(nulo=True)},
    "ci": {"run_url": S.texto(), "head_sha": S.sha(), "conclusao": S.texto(),
           "ambiente": S.ident(r"^AMB[1-9][0-9]{0,5}$")},
    "usuario": {"comando": S.texto(), "saida": S.texto()},
    "leitura": {"local": S.texto(), "trecho": S.texto()},
    "anotacao-implementar": {"teste": S.texto(), "erro": S.texto(),
                             "reproduzida": S.booleano()},
}
NATUREZA_POR_TIPO = {"comando": "comportamento", "ci": "comportamento",
                     "usuario": "comportamento", "leitura": "existencia",
                     "anotacao-implementar": "comportamento"}


def checar_evidencia(ev, onde, erros):
    if not isinstance(ev, dict):
        erros.add("tipo", f"{onde}: esperava objeto")
        return
    tipo = ev.get("tipo")
    if tipo not in _EV_TIPOS:
        erros.add("esquema", f"{onde}.tipo: {tipo!r} desconhecido")
        return
    campos = dict(_EV_COMUM)
    campos.update(_EV_TIPOS[tipo])
    campos["tipo"] = S.enum(tipo)
    checar(ev, S.obj(campos), onde, erros)
    if ev.get("natureza") != NATUREZA_POR_TIPO[tipo]:
        erros.add("esquema", f"{onde}: natureza incompatível com o tipo {tipo}")
    if tipo == "anotacao-implementar" and ev.get("reproduzida") is not False:
        erros.add("esquema", f"{onde}: anotacao-implementar tem reproduzida: false")


EVENTO = S.obj(
    {"rodada": S.inteiro(1, 999), "head": S.sha(),
     "evento": S.enum("aberto", "mantido", "resolvido", "retirado", "reaberto", "severidade"),
     "motivo": S.texto(), "acao_coordenacao": S.texto(nulo=True)},
    {"severidade_de": S.enum("bloqueante", "importante", "sugestao"),
     "severidade_para": S.enum("bloqueante", "importante", "sugestao"),
     "evidencias": S.lista(S.ident(r"^E[1-9][0-9]{0,5}$")),
     "categoria_de": S.enum(*("seguranca correcao ca teste escopo regra-do-projeto excesso dod".split())),
     "categoria_para": S.enum(*("seguranca correcao ca teste escopo regra-do-projeto excesso dod".split()))})
CATEGORIAS = "seguranca correcao ca teste escopo regra-do-projeto excesso dod".split()
PROTEGIDAS = {"seguranca", "correcao"}
ACHADO = S.obj(
    {"id": S.ident(r"^A[1-9][0-9]{0,5}$"),
     "severidade": S.enum("bloqueante", "importante", "sugestao"),
     "categoria": S.enum(*CATEGORIAS), "local": S.texto(),
     "afeta": S.lista(S.texto()), "evidencias": S.lista(S.ident(r"^E[1-9][0-9]{0,5}$")),
     "estado": S.enum("aberto", "resolvido", "retirado"),
     "expansao": S.ident(r"^X[1-9][0-9]{0,5}$", nulo=True),
     "historico": S.lista(EVENTO)})
CA = S.obj(
    {"id": S.ident(r"^CA[1-9][0-9]{0,3}$"),
     "verificacao": S.enum("automatizada", "manual", "leitura", "depois-do-merge"),
     "estado": S.enum("atendido", "nao-atendido", "parcial", "depois-do-merge",
                      "depois-do-merge-injustificado", "pendente-ci"),
     "evidencias": S.lista(S.ident(r"^E[1-9][0-9]{0,5}$")), "head": S.sha()},
    {"prova_do_bug": S.booleano()})
DOD = S.obj(
    {"id": S.ident(r"^D[1-9][0-9]{0,3}$"), "tipo": S.enum("deterministico", "julgamento"),
     "check": S.texto(), "evidencias": S.lista(S.ident(r"^E[1-9][0-9]{0,5}$")),
     "estado": S.enum("atendido", "nao-atendido", "excecao-aprovada", "nao-se-aplica")})
EXPANSAO = S.obj(
    {"id": S.ident(r"^X[1-9][0-9]{0,5}$"),
     "tipo": S.enum("impacto-transitivo", "mudanca-de-contrato", "risco-de-seguranca",
                    "ca-indireto", "base"),
     "motivo": S.texto(), "origem": S.caminho(), "alvos": S.lista(S.texto())})
SPEC_ID = S.obj(
    {"tipo": S.enum("completa", "curta"), "caminho": S.caminho(nulo=True),
     "blob": S.sha(nulo=True), "comentario_id": S.inteiro(1, 2**53, nulo=True),
     "hash_conteudo": S.ident(r"^[0-9a-f]{64}$", nulo=True),
     "aprovada": S.obj({"blob": S.sha(nulo=True),
                        "comentario_id": S.inteiro(1, 2**53, nulo=True),
                        "hash_conteudo": S.ident(r"^[0-9a-f]{64}$", nulo=True),
                        "fonte": S.texto(nulo=True)})})
SPEC_ENTRADA = S.obj(
    {"tipo": S.enum("completa", "curta"), "caminho": S.caminho(nulo=True),
     "blob": S.sha(nulo=True), "comentario_id": S.inteiro(1, 2**53, nulo=True),
     "hash_conteudo": S.ident(r"^[0-9a-f]{64}$", nulo=True)})
BASE = S.obj({"ref": S.texto(), "sha": S.sha(), "merge_base": S.sha(), "drift": S.texto()})
DURACAO = S.obj({"inicio": S.texto(nulo=True), "fim": S.texto(nulo=True),
                 "duracao_s": S.inteiro(0, 10**9, nulo=True),
                 "coleta": S.texto(nulo=True), "fonte": S.texto(nulo=True)})
MEDICAO = S.obj({"chamadas_julgador": S.inteiro(0, 10**6, nulo=True), "duracao": DURACAO,
                 "tokens": S.obj({"valor": S.inteiro(0, 10**12, nulo=True),
                                  "fonte": S.texto(nulo=True)})}, nulo=True)
GATE_CAMPO = S.obj(
    {"pronto_revisao": S.booleano(), "avaliado_em_head": S.sha(),
     "spec_aprovada_confere": S.booleano(), "evidencias_ci": S.qualquer(),
     "bloqueios": S.lista(S.texto())}, nulo=True)
VALIDADE_CAMPO = S.obj({"resultado": S.enum("valido", "invalido"),
                        "execucao": S.texto(nulo=True), "motivo": S.texto(nulo=True)}, nulo=True)

RESULTADO = S.obj(
    {"kind": S.enum("review_result"), "version": S.qualquer(),
     "issue": S.inteiro(1, 10**9), "pr": S.inteiro(1, 10**9, nulo=True),
     "rodada": S.inteiro(1, 999), "modo": S.enum("completa", "incremental"),
     "motivo_modo": S.texto(), "head": S.sha(), "head_anterior": S.sha(nulo=True),
     "resultado_anterior": S.obj({"rodada": S.inteiro(1, 999), "head": S.sha()}, nulo=True),
     "intervalo": S.texto(nulo=True), "arquivos_do_intervalo": S.lista(S.caminho()),
     "base": BASE, "spec": SPEC_ID,
     "julgador": S.obj({"runtime_observado": PROVENIENCIA, "modelo_configurado": PROVENIENCIA,
                        "modelo_observado": PROVENIENCIA,
                        "isolamento": S.obj({"garantia": S.enum("regra", "tecnica"),
                                             "mecanismo": S.texto()})}),
     "arvore": S.obj({"head_antes": S.sha(), "head_depois": S.sha(),
                      "status_antes": S.texto(), "status_depois": S.texto(),
                      "temporarios_permitidos": S.lista(S.caminho())}),
     "ambientes": S.lista(AMBIENTE), "evidencias": S.qualquer(),
     "evidencias_invalidadas": S.lista(S.obj({"id": S.ident(r"^E[1-9][0-9]{0,5}$"),
                                              "regras": S.lista(S.enum(*[f"I{i}" for i in range(1, 12)]))})),
     "evidencias_nao_reutilizadas": S.lista(S.obj({"id": S.ident(r"^E[1-9][0-9]{0,5}$"),
                                                   "motivo": S.enum("rodada-completa", "substituida", "sanitizada")})),
     "cas": S.lista(CA), "dod": S.lista(DOD), "achados": S.lista(ACHADO),
     "expansoes": S.lista(EXPANSAO),
     "piso": S.obj({"cas": S.booleano(), "achados_abertos": S.booleano(),
                    "seguranca": S.booleano(), "sinais_de_atalho": S.booleano()}),
     "nao_encontrado": S.lista(S.texto()), "pendencias": S.lista(S.texto()),
     "veredito": S.enum("aprovar", "corrigir", "incompleta"),
     "validade": VALIDADE_CAMPO, "gate": GATE_CAMPO},
    {"conta_como_correcao": S.booleano(nulo=True), "medicao": MEDICAO})

CI_RUN = S.obj({"run_url": S.texto(), "head_sha": S.sha(),
                "status": S.enum("queued", "in_progress", "completed"),
                "conclusao": S.texto(nulo=True)})
ENTRADA = S.obj(
    {"kind": S.enum("review_input"), "version": S.qualquer(),
     "projeto": S.obj({"repo": S.ident(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$"),
                       "repo_id": S.inteiro(1, 2**53)}),
     "issue": S.inteiro(1, 10**9), "pr": S.inteiro(1, 10**9, nulo=True),
     "serie": S.texto(), "rodada": S.inteiro(1, 999), "tentativa": S.inteiro(1, 999, nulo=True),
     "head": S.sha(), "head_anterior": S.sha(nulo=True), "base": BASE,
     "spec": SPEC_ENTRADA, "spec_aprovada": S.obj({"blob": S.sha(nulo=True),
                                              "comentario_id": S.inteiro(1, 2**53, nulo=True),
                                              "hash_conteudo": S.ident(r"^[0-9a-f]{64}$", nulo=True),
                                              "fonte": S.texto(nulo=True)}, nulo=True),
     "cas_esperados": S.lista(S.ident(r"^CA[1-9][0-9]{0,3}$")),
     "execucao": S.obj({"fonte": S.texto(nulo=True), "id": S.texto(nulo=True),
                        "status": S.texto(nulo=True)}, nulo=True),
     "arvore": S.obj({"head_antes": S.sha(), "head_depois": S.sha(),
                      "status_antes": S.texto(), "status_depois": S.texto(),
                      "temporarios_permitidos": S.lista(S.caminho())}),
     "ambiente_atual": S.obj({"executor": S.enum("etapa", "ci"),
                              "isolamento": S.enum("sbx", "sem-sandbox", "job-dispatcher", "runner-ci"),
                              "ferramentas": S.mapa(S.texto()),
                              "entradas_ignoradas": S.lista(ENTRADA_IGNORADA),
                              "dependencias_externas": S.lista(DEPENDENCIA_EXTERNA)}),
     "dod_blob": S.sha(nulo=True),
     "ci": S.obj({"situacao": S.enum("obrigatorio", "sem-ci", "indeterminado"),
                  "runs": S.lista(CI_RUN)}, nulo=True),
     "verificacoes_usuario": S.qualquer(),
     "pedidos_pendentes": S.inteiro(0, 10**6, nulo=True),
     "labels": S.lista(S.enum("escalonado", "acao-externa")),
     "motivo_rodada": S.enum("correcao", "ci-pendente", "base", "repeticao-invalido",
                             "repeticao-teto", "primeira"),
     "politica_publicacao": S.qualquer()})

ESTADO_RECUSADO = "recusado-confidencialidade"
ESTADOS_TENTATIVA = ("valido", "julgamento-invalido", "parcial", "malformado", "versao-desconhecida")
# Registro mínimo de uma tentativa recusada por confidencialidade (D12): só as
# identidades da coordenação, em formato fechado. Nada do conteúdo recusado:
# nem bruto, nem hash, nem tamanho, nem a entrada, nem mensagem de erro.
RE_SERIE_SEGURA = r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$"
RE_ID_SEGURO = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
ENVELOPE_RECUSADO = S.obj(
    {"kind": S.enum("review_attempt"), "version": S.qualquer(),
     "projeto": S.obj({"repo": S.ident(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$"),
                       "repo_id": S.inteiro(1, 2**53)}),
     "issue": S.inteiro(1, 10**9), "pr": S.inteiro(1, 10**9, nulo=True),
     "serie": S.ident(RE_SERIE_SEGURA), "rodada": S.inteiro(1, 999), "tentativa": S.inteiro(0, 999),
     "head": S.sha(), "estado": S.enum(ESTADO_RECUSADO), "motivos": S.lista(S.enum("segredo")),
     "ocorrencia": S.obj({"fonte": S.ident(RE_ID_SEGURO), "id": S.ident(RE_ID_SEGURO),
                          "tentativa_coordenacao": S.inteiro(1, 999, nulo=True)})})
ENVELOPE = S.obj(
    {"kind": S.enum("review_attempt"), "version": S.qualquer(),
     "projeto": S.obj({"repo": S.ident(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$"),
                       "repo_id": S.inteiro(1, 2**53)}),
     "issue": S.inteiro(1, 10**9), "pr": S.inteiro(1, 10**9, nulo=True),
     "serie": S.texto(), "rodada": S.inteiro(1, 999), "tentativa": S.inteiro(0, 999),
     "head": S.sha(), "estado": S.enum(*ESTADOS_TENTATIVA), "motivos": S.lista(S.texto()),
     "sha256_bruto": S.ident(r"^[0-9a-f]{64}$"), "entrada": S.qualquer(),
     "sanitizacao": S.obj({"alterados": S.lista(S.texto())}),
     "resultado": S.qualquer(), "falha": S.obj({"codigos": S.lista(S.texto()),
                                              "tamanho_bruto": S.inteiro(0, 2**40)}, nulo=True)})


def checar_esquema_resultado(rr, erros):
    if not isinstance(rr, dict):
        erros.add("tipo", "o resultado não é um objeto")
        return
    if rr.get("kind") != "review_result" or rr.get("version") != 1 or isinstance(rr.get("version"), bool):
        erros.add("versao", f"kind {rr.get('kind')!r} e version {rr.get('version')!r}")
        return
    checar(rr, RESULTADO, "resultado", erros)
    evs = rr.get("evidencias")
    if not isinstance(evs, list):
        erros.add("tipo", "resultado.evidencias: esperava lista")
    else:
        for i, ev in enumerate(evs):
            checar_evidencia(ev, f"resultado.evidencias[{i}]", erros)
    gate = rr.get("gate")
    if isinstance(gate, dict) and isinstance(gate.get("evidencias_ci"), list):
        for i, ev in enumerate(gate["evidencias_ci"]):
            checar_evidencia(ev, f"resultado.gate.evidencias_ci[{i}]", erros)


def checar_esquema_entrada(ent, erros):
    if not isinstance(ent, dict):
        erros.add("tipo", "a entrada não é um objeto")
        return
    if ent.get("kind") != "review_input" or ent.get("version") != 1 or isinstance(ent.get("version"), bool):
        erros.add("versao", f"kind {ent.get('kind')!r} e version {ent.get('version')!r}")
        return
    checar(ent, ENTRADA, "entrada", erros)
    vu = ent.get("verificacoes_usuario")
    if not isinstance(vu, list):
        erros.add("tipo", "entrada.verificacoes_usuario: esperava lista")
    else:
        for i, ev in enumerate(vu):
            checar_evidencia(ev, f"entrada.verificacoes_usuario[{i}]", erros)
    pol = ent.get("politica_publicacao")
    if pol is not None:
        checar(pol, POLITICA, "entrada.politica_publicacao", erros)


POLITICA = S.obj({"publicar": S.booleano(),
                  "visibilidade": S.enum("private", "public", "internal", "desconhecida"),
                  "entradas_nao_sensiveis": S.lista(S.caminho())})


# ---------------------------------------------------------------------------
# Globs (ADR 0024, seção 3)
# ---------------------------------------------------------------------------

def glob_regex(glob):
    if glob.endswith("/"):
        glob += "**"
    partes = glob.split("/")
    out = ""
    for i, seg in enumerate(partes):
        ultimo = i == len(partes) - 1
        if seg == "**":
            out += ".*" if ultimo else "(?:[^/]+/)*"
            continue
        trecho = "".join("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c) for c in seg)
        out += trecho + ("" if ultimo else "/")
    return re.compile("^" + out + r"\Z", re.S)


def cruza(escopo, caminhos):
    regs = [glob_regex(g) for g in escopo]
    return any(r.match(c) for r in regs for c in caminhos)


SUITES = re.compile(r"^\s*make\s+(test|lint|e2e)\b")
CONFIG_MINIMA = ["Makefile", "package.json", "package-lock.json", "pnpm-lock.yaml",
                 "yarn.lock", "pyproject.toml", "requirements*.txt", "poetry.lock",
                 "uv.lock", "Cargo.toml", "Cargo.lock", "go.mod", "go.sum",
                 ".tool-versions", ".python-version", ".nvmrc", "**/.eslintrc*",
                 "**/eslint.config.*", "**/.prettierrc*", "**/vitest.config.*",
                 "**/playwright.config.*", "**/jest.config.*", "**/pytest.ini",
                 "**/tox.ini", "**/setup.cfg", ".github/workflows/**"]


def escopo_efetivo(ev):
    escopo = list(ev.get("escopo") or [])
    if ev.get("tipo") == "comando" and SUITES.match(ev.get("comando", "")):
        return ["**"]
    if ev.get("tipo") == "ci":
        return ["**"]
    if ev.get("tipo") == "comando":
        escopo += CONFIG_MINIMA
    return escopo


# ---------------------------------------------------------------------------
# Git: ambiente controlado e leitura do intervalo (CA4)
# ---------------------------------------------------------------------------

def env_git(extra=None):
    """Ambiente sem configuração herdada: sem config global e de sistema, sem
    GIT_* do chamador e só o protocolo file."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_NAME": "fabrica-review-result",
        "GIT_AUTHOR_EMAIL": "review-result@fabrica.invalid",
        "GIT_COMMITTER_NAME": "fabrica-review-result",
        "GIT_COMMITTER_EMAIL": "review-result@fabrica.invalid",
        "LC_ALL": "C",
    })
    if extra:
        env.update(extra)
    return env


def git(args, cwd=None, entrada=None, ok=(0,), env_extra=None):
    proc = subprocess.run(["git", *args], cwd=cwd, input=entrada,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=env_git(env_extra))
    if proc.returncode not in ok:
        raise Falha(EXIT_GIT, f"git {' '.join(args[:3])}: {proc.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return proc


def git_existe(repo, sha):
    return git(["cat-file", "-e", f"{sha}^{{commit}}"], cwd=repo, ok=(0, 1, 128)).returncode == 0


def git_ancestral(repo, a, b):
    rc = git(["merge-base", "--is-ancestor", a, b], cwd=repo, ok=(0, 1, 128)).returncode
    if rc == 128:
        return None
    return rc == 0


def ler_intervalo(repo, anterior, head):
    for sha in (anterior, head):
        if not RE_SHA.match(sha or ""):
            raise Falha(EXIT_USO, "SHA inválido")
        if not git_existe(repo, sha):
            raise Falha(EXIT_GIT, f"commit {sha} não existe no repositório")
    anc = git_ancestral(repo, anterior, head)
    saida = git(["diff", "--name-status", "-M", "-C", "-z", "--no-ext-diff",
                 "--no-textconv", "--ignore-submodules=none", anterior, head], cwd=repo).stdout
    campos = saida.split(b"\0")
    if campos and campos[-1] == b"":
        campos.pop()
    arquivos = []
    i = 0
    while i < len(campos):
        st = campos[i].decode("ascii", "replace")
        letra = st[:1]
        if letra in ("R", "C"):
            antigo, novo = campos[i + 1], campos[i + 2]
            i += 3
        else:
            antigo, novo = None, campos[i + 1]
            i += 2
        arquivos.append(_item_arquivo(st, novo, antigo))
    submodulos = _submodulos(repo, anterior, head)
    for item in arquivos:
        if item["caminho"] in submodulos or item.get("caminho_anterior") in submodulos:
            item["submodulo"] = True
    caminhos = []
    for item in arquivos:
        for c in (item.get("caminho_anterior"), item["caminho"]):
            if c is not None and c not in caminhos:
                caminhos.append(c)
    return {"ancestral": anc, "intervalo": f"{anterior}..{head}",
            "arquivos": arquivos, "arquivos_do_intervalo": caminhos,
            "caminho_invalido": any(i.get("caminho_invalido") for i in arquivos)}


def _decodificar_caminho(bruto):
    try:
        texto = bruto.decode("utf-8")
    except UnicodeDecodeError:
        return bruto.decode("utf-8", "backslashreplace"), True
    if RE_CONTROLE_ESTRITO.search(texto):
        return texto.encode("unicode_escape").decode("ascii"), True
    return texto, False


def _item_arquivo(status, novo, antigo):
    caminho, inval = _decodificar_caminho(novo)
    item = {"status": status, "caminho": caminho, "caminho_anterior": None, "submodulo": False}
    if antigo is not None:
        item["caminho_anterior"], inval2 = _decodificar_caminho(antigo)
        inval = inval or inval2
    if inval:
        item["caminho_invalido"] = True
    return item


def _submodulos(repo, *shas):
    nomes = set()
    for sha in shas:
        saida = git(["ls-tree", "-r", "-z", sha], cwd=repo).stdout
        for linha in saida.split(b"\0"):
            if linha.startswith(b"160000 "):
                nomes.add(_decodificar_caminho(linha.split(b"\t", 1)[1])[0])
    return nomes


# ---------------------------------------------------------------------------
# Coerência (CA2, CA3)
# ---------------------------------------------------------------------------

def _ids(lista):
    return [x.get("id") for x in lista if isinstance(x, dict)]


def _duplicados(ids):
    vistos, dup = set(), set()
    for i in ids:
        if i in vistos:
            dup.add(i)
        vistos.add(i)
    return dup


def _arquivo_do_local(local):
    return re.sub(r":[0-9]+(?:-[0-9]+)?$", "", local or "")


def veredito_esperado(rr):
    abertos = [a for a in rr["achados"] if a["estado"] == "aberto"
               and a["severidade"] in ("bloqueante", "importante")]
    cas_ruins = [c for c in rr["cas"] if c["estado"] in ("nao-atendido", "parcial")]
    dod_ruim = [d for d in rr["dod"] if d["estado"] == "nao-atendido"]
    if abertos or cas_ruins or dod_ruim:
        return "corrigir"
    if (any(c["estado"] == "pendente-ci" for c in rr["cas"])
            or not all(rr["piso"].values()) or rr["pendencias"]):
        return "incompleta"
    return "aprovar"


def _estado_pelo_historico(historico):
    estado = None
    for ev in historico:
        if ev["evento"] in ("aberto", "mantido", "reaberto"):
            estado = "aberto"
        elif ev["evento"] in ("resolvido", "retirado"):
            estado = ev["evento"]
    return estado


def _severidade_pelo_historico(historico):
    sev = None
    for ev in historico:
        if "severidade_para" in ev:
            sev = ev["severidade_para"]
    return sev


def _identidade_spec(spec):
    if spec is None:
        return None
    return (spec.get("tipo"), spec.get("caminho"), spec.get("blob"),
            spec.get("comentario_id"), spec.get("hash_conteudo"))


def _aprovada_confere(spec, aprovada):
    if not aprovada or not aprovada.get("fonte"):
        return False
    if spec["tipo"] == "completa":
        return bool(spec.get("blob")) and spec.get("blob") == aprovada.get("blob")
    return (bool(spec.get("hash_conteudo")) and spec.get("comentario_id") == aprovada.get("comentario_id")
            and spec.get("hash_conteudo") == aprovada.get("hash_conteudo"))


def validar_coerencia(rr, entrada, anterior_rr, fase, erros, conferir_anterior=True):
    """Regras da seção 9 do ADR 0024 (com o ajuste aprovado). Não altera nada."""
    head = rr["head"]
    evs = rr["evidencias"]
    ev_ids = _ids(evs)
    for nome, lista in (("evidencias", evs), ("achados", rr["achados"]), ("cas", rr["cas"]),
                        ("expansoes", rr["expansoes"]), ("ambientes", rr["ambientes"]),
                        ("dod", rr["dod"])):
        for d in sorted(_duplicados(_ids(lista))):
            erros.add("id-duplicado", f"{nome}: {d}")
    for amb in rr["ambientes"]:
        for d in sorted(_duplicados(_ids(amb["entradas_ignoradas"]))):
            erros.add("id-duplicado", f"{amb['id']}.entradas_ignoradas: {d}")
    ev_set, amb_set = set(ev_ids), set(_ids(rr["ambientes"]))
    x_set = set(_ids(rr["expansoes"]))
    for grupo, lista in (("cas", rr["cas"]), ("achados", rr["achados"]), ("dod", rr["dod"])):
        for item in lista:
            for r in item["evidencias"]:
                if r not in ev_set:
                    erros.add("ref-evidencia", f"{grupo} {item['id']} cita {r}")
    for a in rr["achados"]:
        if a["expansao"] is not None and a["expansao"] not in x_set:
            erros.add("ref-expansao", f"achado {a['id']} cita {a['expansao']}")
        for ev in a["historico"]:
            if ev["rodada"] == rr["rodada"]:
                for r in ev.get("evidencias", []):
                    if r not in ev_set:
                        erros.add("ref-evidencia", f"evento de {a['id']} cita {r}")
                if ev["head"] != head:
                    erros.add("historico-incoerente", f"evento da rodada {rr['rodada']} de {a['id']} com outro head")
            elif ev["rodada"] > rr["rodada"]:
                erros.add("historico-incoerente", f"evento de {a['id']} de rodada futura")
        if _estado_pelo_historico(a["historico"]) != a["estado"]:
            erros.add("historico-incoerente", f"estado de {a['id']} difere do histórico")
        sev_h = _severidade_pelo_historico(a["historico"])
        if sev_h is not None and sev_h != a["severidade"]:
            erros.add("historico-incoerente", f"severidade de {a['id']} difere do histórico")
    for ev in evs:
        if ev["tipo"] in ("comando", "ci") and ev["ambiente"] not in amb_set:
            erros.add("ref-ambiente", f"{ev['id']} cita {ev['ambiente']}")
        if ev["reaproveitada_de"] is None and ev["head"] != head:
            erros.add("head-divergente", f"{ev['id']} nova com head diferente do da rodada")
    for c in rr["cas"]:
        if c["head"] != head:
            erros.add("head-divergente", f"{c['id']} com head diferente do da rodada")
        if c["estado"] == "atendido" and c["verificacao"] in ("automatizada", "manual"):
            nat = [e for e in evs if e["id"] in c["evidencias"] and e["natureza"] == "comportamento"]
            if not nat:
                erros.add("ca-incoerente", f"{c['id']} atendido sem evidência de comportamento")
    # I1: anotação só como prova do bug
    prova = {c["id"] for c in rr["cas"] if c.get("prova_do_bug")}
    for e in evs:
        if e["tipo"] == "anotacao-implementar":
            usos = {c["id"] for c in rr["cas"] if e["id"] in c["evidencias"]}
            if not usos or not usos <= prova:
                erros.add("ca-incoerente", f"{e['id']} anotação fora da prova do bug (I1)")
    # árvore
    arv = rr["arvore"]
    if not (arv["head_antes"] == arv["head_depois"] == head) or arv["status_antes"] or arv["status_depois"]:
        erros.add("arvore", "a árvore julgada difere do head fixado ou não estava limpa")
    # entradas ignoradas sensíveis nunca expõem integridade
    for amb in rr["ambientes"]:
        for ig in amb["entradas_ignoradas"]:
            sens = ig.get("sensibilidade", "desconhecida")
            if sens != "nao-sensivel" and (ig["integridade_antes"] or ig["integridade_depois"] or ig["verificavel"]):
                erros.add("sensivel-exposta", f"{amb['id']}/{ig['id']} {sens} com integridade ou verificável")
            if ig.get("conferencia_rodada") == "diferente":
                erros.add("arvore", f"{amb['id']}/{ig['id']} mudou durante a rodada")
            if (sens == "nao-sensivel" and ig["verificavel"] and ig["integridade_antes"]
                    and ig["integridade_antes"] != ig["integridade_depois"]):
                erros.add("arvore", f"{amb['id']}/{ig['id']} mudou durante a rodada")
    # campos da coordenação
    if fase == "julgador":
        for campo in ("validade", "gate", "conta_como_correcao", "medicao"):
            if rr.get(campo) is not None:
                erros.add("campo-da-coordenacao", campo)
    # veredito recalculado
    if rr["veredito"] != veredito_esperado(rr):
        erros.add("veredito-incoerente", f"{rr['veredito']} em vez de {veredito_esperado(rr)}")
    # expansões
    intervalo = set(rr["arquivos_do_intervalo"])
    for x in rr["expansoes"]:
        if not x["motivo"].strip() or (rr["modo"] == "incremental" and x["origem"] not in intervalo):
            erros.add("expansao", f"{x['id']} sem motivo ou sem origem no intervalo")
    _validar_protegidos(rr, anterior_rr, erros)
    if entrada is not None:
        _validar_contra_entrada(rr, entrada, erros)
    if conferir_anterior:
        _validar_contra_anterior(rr, anterior_rr, erros)


def _validar_protegidos(rr, anterior_rr, erros):
    anteriores = {a["id"]: a for a in (anterior_rr or {}).get("achados", [])}
    evs = {e["id"]: e for e in rr["evidencias"]}
    for a in rr["achados"]:
        cats = {a["categoria"]}
        for ev in a["historico"]:
            for k in ("categoria_de", "categoria_para"):
                if k in ev:
                    cats.add(ev[k])
        if a["id"] in anteriores:
            cats.add(anteriores[a["id"]]["categoria"])
        protegido = bool(cats & PROTEGIDAS)
        for ev in a["historico"]:
            if ev["evento"] in ("resolvido", "retirado") and not ev.get("evidencias"):
                erros.add("resolucao-sem-evidencia", f"{a['id']} {ev['evento']} sem evidências")
        if not protegido:
            continue
        if len(cats) > 1:
            erros.add("protegido", f"{a['id']} trocou de categoria protegida")
        if a["estado"] == "aberto" and a["severidade"] == "sugestao":
            erros.add("protegido", f"{a['id']} protegido aberto como sugestão")
        for ev in a["historico"]:
            if ev["evento"] == "severidade":
                if not ev.get("evidencias"):
                    erros.add("protegido", f"{a['id']} rebaixado sem evidências")
                if ev.get("severidade_para") == "sugestao":
                    erros.add("protegido", f"{a['id']} rebaixado a sugestão")
            if ev["evento"] == "resolvido" and ev["rodada"] == rr["rodada"]:
                novas = [r for r in ev.get("evidencias", [])
                         if r in evs and evs[r]["head"] == rr["head"] and evs[r]["reaproveitada_de"] is None]
                if not novas:
                    erros.add("protegido", f"{a['id']} resolvido sem evidência do head da rodada")


def _validar_contra_entrada(rr, ent, erros):
    if rr["issue"] != ent["issue"]:
        erros.add("issue", f"{rr['issue']} × {ent['issue']}")
    if rr["pr"] != ent["pr"]:
        erros.add("pr", f"{rr['pr']} × {ent['pr']}")
    if rr["rodada"] != ent["rodada"]:
        erros.add("head", f"rodada {rr['rodada']} × {ent['rodada']}")
    if rr["head"] != ent["head"] or rr["head_anterior"] != ent["head_anterior"]:
        erros.add("head", "head ou head_anterior diferente da entrada")
    if rr["arvore"] != ent["arvore"]:
        erros.add("arvore", "a árvore declarada difere da conferida pela coordenação")
    if rr["base"] != ent["base"]:
        erros.add("base", "base diferente da entrada")
    rspec = dict(rr["spec"])
    aprov = rspec.pop("aprovada")
    espec = dict(ent["spec"])
    espec.pop("aprovada", None)
    if _identidade_spec(rspec) != _identidade_spec(espec) or aprov != ent["spec_aprovada"]:
        erros.add("spec", "spec julgada ou aprovada diferente da entrada")
    if sorted(_ids(rr["cas"])) != sorted(ent["cas_esperados"]) or len(rr["cas"]) != len(ent["cas_esperados"]):
        erros.add("cas-incompletos", f"{sorted(_ids(rr['cas']))} × {sorted(ent['cas_esperados'])}")
    if not execucao_confirmada(ent):
        erros.add("execucao", "identidade da execução ausente ou status diferente de succeeded")


def execucao_confirmada(ent):
    ex = ent.get("execucao") if isinstance(ent, dict) else None
    return bool(ex and ex.get("fonte") and ex.get("id") and ex.get("status") == "succeeded")


def _validar_contra_anterior(rr, ant, erros):
    if ant is None:
        if rr["resultado_anterior"] is not None:
            erros.add("ref-invalidada", "resultado_anterior sem o anterior para conferir")
        if rr["evidencias_invalidadas"] or rr["evidencias_nao_reutilizadas"]:
            erros.add("ref-invalidada", "evidências anteriores citadas sem anterior")
        if any(e["reaproveitada_de"] is not None for e in rr["evidencias"]):
            erros.add("ref-reaproveitada", "evidência reaproveitada sem anterior")
        return
    if rr["resultado_anterior"] != {"rodada": ant["rodada"], "head": ant["head"]}:
        erros.add("ref-invalidada", "resultado_anterior não aponta para o anterior válido")
    # D12: entre o anterior válido e esta rodada pode haver rodadas só com
    # tentativas não válidas (inclusive recusadas por confidencialidade); a
    # continuidade das rodadas é conferida no histórico, não aqui
    if rr["rodada"] <= ant["rodada"]:
        erros.add("historico-alterado", f"rodada {rr['rodada']} depois da {ant['rodada']}")
    if rr["head_anterior"] != ant["head"]:
        erros.add("head-divergente", "head_anterior diferente do head do anterior")
    esperado_int = f"{ant['head']}..{rr['head']}"
    if rr["intervalo"] != esperado_int:
        erros.add("head-divergente", "intervalo diferente de <anterior>..<head>")
    ant_evs = {e["id"]: e for e in ant["evidencias"]}
    inval = [i["id"] for i in rr["evidencias_invalidadas"]]
    naoreut = [i["id"] for i in rr["evidencias_nao_reutilizadas"]]
    for i in inval + naoreut:
        if i not in ant_evs:
            erros.add("ref-invalidada", f"{i} não existe no resultado anterior")
    if set(inval) & set(naoreut):
        erros.add("ref-invalidada", "evidência ao mesmo tempo invalidada e não reutilizada")
    atuais = {e["id"]: e for e in rr["evidencias"]}
    for i in set(inval) | set(naoreut):
        if i in atuais:
            erros.add("ref-invalidada", f"{i} invalidada ou não reutilizada aparece como válida")
    for e in rr["evidencias"]:
        if e["reaproveitada_de"] is None:
            if e["id"] in ant_evs:
                erros.add("id-duplicado", f"{e['id']} nova reutiliza um ID do anterior")
            continue
        orig = ant_evs.get(e["id"])
        if orig is None:
            erros.add("ref-reaproveitada", f"{e['id']} não existe no anterior")
            continue
        esperado = orig["reaproveitada_de"] if orig["reaproveitada_de"] is not None else ant["rodada"]
        sem = {k: v for k, v in e.items() if k != "reaproveitada_de"}
        sem_orig = {k: v for k, v in orig.items() if k != "reaproveitada_de"}
        if e["reaproveitada_de"] != esperado or sem != sem_orig:
            erros.add("ref-reaproveitada", f"{e['id']} não é idêntica à do anterior")
        if rr["modo"] == "completa":
            erros.add("ref-reaproveitada", f"{e['id']} reaproveitada numa rodada completa")
    # toda evidência anterior tem destino (pendência 4)
    destino = set(inval) | set(naoreut) | {e["id"] for e in rr["evidencias"] if e["reaproveitada_de"] is not None}
    for i in ant_evs:
        if i not in destino:
            erros.add("ref-invalidada", f"{i} do anterior sem destino")
    # achados
    atuais_a = {a["id"]: a for a in rr["achados"]}
    for aid, a in ((a["id"], a) for a in ant["achados"]):
        atual = atuais_a.get(aid)
        if atual is None:
            mesmo = [b for b in rr["achados"] if b["historico"][:len(a["historico"])] == a["historico"]]
            if mesmo:
                erros.add("achado-id-alterado", f"{aid} virou {mesmo[0]['id']}")
            else:
                erros.add("achado-sumiu", aid)
            continue
        if atual["historico"][:len(a["historico"])] != a["historico"]:
            erros.add("historico-alterado", aid)
    intervalo = set(rr["arquivos_do_intervalo"])
    if rr["modo"] == "incremental":
        for a in rr["achados"]:
            if a["id"] not in {x["id"] for x in ant["achados"]}:
                if _arquivo_do_local(a["local"]) not in intervalo and a["expansao"] is None:
                    erros.add("expansao", f"{a['id']} novo fora do intervalo sem expansão")


def validar_resultado(rr, entrada=None, anterior_rr=None, fase="julgador", conferir_anterior=True):
    erros = Erros()
    checar_esquema_resultado(rr, erros)
    if erros:
        return erros, False
    validar_coerencia(rr, entrada, anterior_rr, fase, erros, conferir_anterior)
    return erros, True


# ---------------------------------------------------------------------------
# Sanitização (CA11) e entradas sensíveis (CA5)
# ---------------------------------------------------------------------------

SEGREDOS = re.compile(r"(ghp_[A-Za-z0-9]{10,}|gho_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,}"
                      r"|sk-ant-[A-Za-z0-9_-]{6,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{12,}"
                      r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|-----BEGIN)")
RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
RE_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
RE_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>`]+")
RE_ABS = re.compile(r"(?<![A-Za-z0-9_.~-])(?:/(?:home|Users|root|tmp|var|etc|opt|srv|mnt|private)/[^\s\"'`]*|[A-Za-z]:\\[^\s\"'`]*|~/[^\s\"'`]*)")
CAMPOS_ESTRUTURAIS = {"id", "tipo", "natureza", "head", "base_sha", "head_sha", "escopo",
                      "produzida_por", "reaproveitada_de", "ambiente", "estado",
                      "severidade", "categoria", "evento", "rodada", "verificacao",
                      "kind", "version", "modo", "blob", "hash_conteudo", "sha",
                      "merge_base", "head_antes", "head_depois", "valor", "algoritmo",
                      "caminho", "local", "origem", "arquivos_do_intervalo",
                      "temporarios_permitidos", "regras", "motivo_id", "expansao",
                      "severidade_de", "severidade_para", "categoria_de", "categoria_para",
                      "evidencias", "sensibilidade", "executor", "isolamento",
                      "garantia", "veredito", "drift", "ref", "intervalo", "head_anterior",
                      "conclusao", "status", "repo", "serie", "cas_esperados", "labels",
                      "motivo_rodada", "situacao", "comentario_id", "motivos", "codigos",
                      "alterados", "entradas_nao_sensiveis", "visibilidade"}


def procurar_segredo(obj):
    pilha = [obj]
    while pilha:
        v = pilha.pop()
        if isinstance(v, dict):
            pilha.extend(v.keys())
            pilha.extend(v.values())
        elif isinstance(v, list):
            pilha.extend(v)
        elif isinstance(v, str) and SEGREDOS.search(v):
            return True
    return False


def _redigir_texto(s, repo):
    permitido = f"https://github.com/{repo}/" if repo else None

    def url(m):
        u = m.group(0)
        return u if permitido and u.startswith(permitido) else "<url-redigida>"

    s2 = RE_URL.sub(url, s)
    s2 = RE_EMAIL.sub("<email-redigido>", s2)
    s2 = RE_IPV4.sub("<ip-redigido>", s2)
    s2 = RE_ABS.sub("<caminho-externo>", s2)
    return s2


def sanitizar(obj, repo, prefixo, alterados, restritos=frozenset()):
    """Devolve uma cópia sanitizada e acumula os ponteiros alterados."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            ptr = f"{prefixo}/{k}"
            if isinstance(v, str) and k not in CAMPOS_ESTRUTURAIS:
                if ptr in restritos:
                    novo = "<restrito>"
                else:
                    novo = _redigir_texto(v, repo)
                if novo != v:
                    alterados.append(ptr)
                out[k] = novo
            else:
                out[k] = sanitizar(v, repo, ptr, alterados, restritos)
        return out
    if isinstance(obj, list):
        chave = prefixo.rsplit("/", 1)[-1]
        out = []
        for i, v in enumerate(obj):
            ptr = f"{prefixo}/{i}"
            if isinstance(v, str) and chave not in CAMPOS_ESTRUTURAIS:
                novo = "<restrito>" if ptr in restritos else _redigir_texto(v, repo)
                if novo != v:
                    alterados.append(ptr)
                out.append(novo)
            else:
                out.append(sanitizar(v, repo, ptr, alterados, restritos))
        return out
    return obj


def _restritos_de_seguranca(rr):
    """Ponteiros de texto livre de achados `seguranca` e das evidências citadas."""
    ptrs = set()
    if not isinstance(rr, dict):
        return ptrs
    citadas = set()
    for i, a in enumerate(rr.get("achados") or []):
        if isinstance(a, dict) and a.get("categoria") == "seguranca":
            for j, ev in enumerate(a.get("historico") or []):
                ptrs.add(f"/resultado/achados/{i}/historico/{j}/motivo")
                ptrs.add(f"/resultado/achados/{i}/historico/{j}/acao_coordenacao")
            citadas |= set(a.get("evidencias") or [])
            for ev in a.get("historico") or []:
                citadas |= set(ev.get("evidencias") or [])
    expansoes = {a.get("expansao") for a in rr.get("achados") or []
                 if isinstance(a, dict) and a.get("categoria") == "seguranca"}
    for i, x in enumerate(rr.get("expansoes") or []):
        if isinstance(x, dict) and (x.get("id") in expansoes or x.get("tipo") == "risco-de-seguranca"):
            ptrs.add(f"/resultado/expansoes/{i}/motivo")
    for i, e in enumerate(rr.get("evidencias") or []):
        if isinstance(e, dict) and e.get("id") in citadas:
            for campo in ("trecho", "resumo", "saida", "comando", "erro", "teste", "motivo_escopo"):
                ptrs.add(f"/resultado/evidencias/{i}/{campo}")
    return ptrs


def declaradas_nao_sensiveis(entrada):
    pol = entrada.get("politica_publicacao") if isinstance(entrada, dict) else None
    return list((pol or {}).get("entradas_nao_sensiveis") or [])


def remover_integridade_sensivel(obj, prefixo, alterados, declaradas=()):
    """Tira hash e tamanho das entradas ignoradas sensíveis ou desconhecidas.
    Uma entrada só é `nao-sensivel` se o projeto a declarou assim (lista
    `entradas_nao_sensiveis` da política); a autodeclaração vira `desconhecida`."""
    if isinstance(obj, dict):
        if "entradas_ignoradas" in obj and isinstance(obj["entradas_ignoradas"], list):
            for i, ig in enumerate(obj["entradas_ignoradas"]):
                if not isinstance(ig, dict):
                    continue
                if ig.get("sensibilidade") == "nao-sensivel" and not (
                        isinstance(ig.get("caminho"), str) and declaradas and cruza(declaradas, [ig["caminho"]])):
                    ig["sensibilidade"] = "desconhecida"
                    alterados.append(f"{prefixo}/entradas_ignoradas/{i}/sensibilidade")
                if ig.get("sensibilidade", "desconhecida") != "nao-sensivel":
                    for campo in ("integridade_antes", "integridade_depois"):
                        if ig.get(campo) is not None:
                            ig[campo] = None
                            alterados.append(f"{prefixo}/entradas_ignoradas/{i}/{campo}")
                    if ig.get("verificavel"):
                        ig["verificavel"] = False
                        alterados.append(f"{prefixo}/entradas_ignoradas/{i}/verificavel")
                    for campo in [k for k in ig if k in ("tamanho", "bytes", "hash")]:
                        del ig[campo]
                        alterados.append(f"{prefixo}/entradas_ignoradas/{i}/{campo}")
        for k, v in obj.items():
            remover_integridade_sensivel(v, f"{prefixo}/{k}", alterados, declaradas)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            remover_integridade_sensivel(v, f"{prefixo}/{i}", alterados, declaradas)


# ---------------------------------------------------------------------------
# Envelope de tentativa (CA7) e revalidação histórica (D2)
# ---------------------------------------------------------------------------

class SegredoEncontrado(Falha):
    """A tentativa (bruto ou review_input) tem um padrão de segredo."""

    def __init__(self):
        super().__init__(EXIT_LIMITE, "a tentativa contém um padrão de segredo; o conteúdo não foi guardado")


def registro_recusado(entrada):
    """Registro mínimo da tentativa recusada por confidencialidade (D12), só
    com identidades da coordenação em formato fechado. Devolve None quando as
    identidades não bastam ou não são seguras: aí nada é fabricado."""
    exe = entrada.get("execucao") if isinstance(entrada, dict) else None
    if not isinstance(exe, dict):
        return None
    rec = {"kind": "review_attempt", "version": 1,
           "projeto": entrada["projeto"], "issue": entrada["issue"], "pr": entrada["pr"],
           "serie": entrada["serie"], "rodada": entrada["rodada"], "tentativa": 0,
           "head": entrada["head"], "estado": ESTADO_RECUSADO, "motivos": ["segredo"],
           "ocorrencia": {"fonte": exe.get("fonte"), "id": exe.get("id"),
                          "tentativa_coordenacao": entrada.get("tentativa")}}
    erros = Erros()
    checar(rec, ENVELOPE_RECUSADO, "registro", erros)
    if erros or procurar_segredo(rec) or RE_EMAIL.search(canonico(rec).decode()):
        return None
    return json.loads(json.dumps(rec))


def construir_envelope(bruto, entrada, anterior_rr, parcial, publicar):
    # o segredo é procurado antes de qualquer redação, no bruto e na entrada
    if SEGREDOS.search(bruto.decode("utf-8", "replace")) or procurar_segredo(entrada):
        raise SegredoEncontrado()
    motivos, estado, resultado = [], None, None
    if parcial:
        estado, motivos = "parcial", ["teto-de-turnos"]
    else:
        try:
            rr = carregar_bytes(bruto, MAX_OBJETO)
        except ErroJson as e:
            estado, motivos = ("malformado", [e.codigo])
        else:
            if not isinstance(rr, dict) or rr.get("kind") != "review_result" or rr.get("version") != 1 \
                    or isinstance(rr.get("version"), bool):
                estado, motivos = "versao-desconhecida", ["versao"]
            else:
                erros, estrutural = validar_resultado(rr, entrada, anterior_rr, "julgador")
                if not estrutural:
                    estado, motivos = "malformado", erros.codigos()
                elif erros:
                    estado, motivos, resultado = "julgamento-invalido", erros.codigos(), rr
                else:
                    estado, resultado = "valido", rr
    env = {
        "kind": "review_attempt", "version": 1, "projeto": entrada["projeto"],
        "issue": entrada["issue"], "pr": entrada["pr"], "serie": entrada["serie"],
        "rodada": entrada["rodada"], "tentativa": 0, "head": entrada["head"],
        "estado": estado, "motivos": motivos, "sha256_bruto": sha256_hex(bruto),
        "entrada": json.loads(json.dumps(entrada)), "sanitizacao": {"alterados": []},
        "resultado": json.loads(json.dumps(resultado)) if resultado is not None else None,
        "falha": None if resultado is not None else {"codigos": motivos, "tamanho_bruto": len(bruto)},
    }
    alterados = []
    remover_integridade_sensivel(env, "", alterados, declaradas_nao_sensiveis(entrada))
    # o texto livre dos achados de segurança e o que eles citam nunca é publicado
    restritos = _restritos_de_seguranca(env["resultado"]) if publicar else frozenset()
    env = sanitizar(env, entrada["projeto"]["repo"], "", alterados, restritos)
    env["sanitizacao"] = {"alterados": sorted(set(alterados))}
    if procurar_segredo(env):
        raise SegredoEncontrado()
    # revalida a estrutura do envelope sanitizado antes de guardar
    erros = Erros()
    checar(env, ENVELOPE, "envelope", erros)
    if env["resultado"] is not None:
        checar_esquema_resultado(env["resultado"], erros)
    if erros:
        raise Falha(EXIT_LIMITE, f"o envelope sanitizado não é coerente: {erros.codigos()}")
    if env["estado"] == "valido":
        anterior_env = {"resultado": anterior_rr} if anterior_rr is not None else None
        estado2, motivos2 = _recalcular(env, anterior_env)
        if estado2 != "valido":
            raise Falha(EXIT_LIMITE, f"a sanitização deixou o resultado incoerente: {motivos2}")
    if len(canonico(env)) > MAX_ENVELOPE:
        raise Falha(EXIT_LIMITE, "envelope acima do limite")
    return env


def carregar_envelope(dados):
    env = carregar_bytes(dados, MAX_ENVELOPE)
    erros = Erros()
    if not isinstance(env, dict) or env.get("kind") != "review_attempt" or env.get("version") != 1:
        raise ErroJson("versao", "não é um review_attempt v1")
    checar(env, ENVELOPE_RECUSADO if env.get("estado") == ESTADO_RECUSADO else ENVELOPE, "envelope", erros)
    if erros:
        raise ErroJson("esquema", "; ".join(d for _, d in erros.itens[:3]))
    return env


def revalidar_serie(envelopes):
    """Recalcula o estado de cada tentativa, na ordem, com a entrada histórica
    dela e o anterior válido daquele momento. Devolve [(env, estado, motivos)]."""
    ordem = sorted(envelopes, key=lambda e: (e["rodada"], e["tentativa"]))
    saida = []
    validos_por_rodada = {}
    for env in ordem:
        estado, motivos = _recalcular(env, anterior_de(validos_por_rodada, env["rodada"]))
        saida.append((env, estado, motivos))
        if estado == "valido":
            validos_por_rodada.setdefault(env["rodada"], []).append(env)
    return saida, validos_por_rodada


def lacuna_de_rodadas(envelopes, rodada=None):
    """Motivo da lacuna, ou None. As rodadas guardadas vão de 1 até a maior, sem
    buraco; uma nova rodada é a maior (outra tentativa) ou a seguinte."""
    rodadas = sorted({e["rodada"] for e in envelopes})
    maior = rodadas[-1] if rodadas else 0
    faltam = sorted(set(range(1, maior + 1)) - set(rodadas))
    if faltam:
        return f"o histórico não tem a rodada {faltam[0]}"
    if rodada is not None and rodada > maior + 1:
        return f"rodada {rodada} sem a rodada {maior + 1} guardada"
    return None


def anterior_de(validos_por_rodada, rodada):
    """O anterior de uma tentativa da rodada k: o válido da maior rodada menor
    que k (o de menor tentativa; a ambiguidade é tratada na seleção)."""
    menores = [r for r in validos_por_rodada if r < rodada]
    if not menores:
        return None
    return min(validos_por_rodada[max(menores)], key=lambda c: c["tentativa"])


def validos_antes(validos_por_rodada, rodada):
    return {r: v for r, v in validos_por_rodada.items() if r < rodada}


def _recalcular(env, anterior):
    if env["estado"] == ESTADO_RECUSADO:
        return ESTADO_RECUSADO, ["segredo"]
    if env["estado"] in ("parcial", "malformado", "versao-desconhecida") or env.get("resultado") is None:
        return (env["estado"] if env["estado"] != "valido" else "malformado"), env["motivos"]
    entrada = env["entrada"]
    erros_e = Erros()
    checar_esquema_entrada(entrada, erros_e)
    if erros_e:
        return "julgamento-invalido", ["entrada-historica"] + erros_e.codigos()
    rr = env["resultado"]
    if env["head"] != entrada["head"] or env["rodada"] != entrada["rodada"] or env["issue"] != entrada["issue"]:
        return "julgamento-invalido", ["identidade"]
    erros, estrutural = validar_resultado(rr, entrada, anterior["resultado"] if anterior else None, "julgador")
    if not estrutural:
        return "malformado", erros.codigos()
    if erros:
        return "julgamento-invalido", erros.codigos()
    return "valido", []


def selecionar_anterior(saida, validos_por_rodada):
    """O anterior é o válido da maior rodada; dois válidos diferentes na mesma
    rodada são ambíguos."""
    if not validos_por_rodada:
        return None
    r = max(validos_por_rodada)
    cands = validos_por_rodada[r]
    if len({sha256_hex(canonico(dict(c, tentativa=0))) for c in cands}) > 1:
        raise Falha(EXIT_AMBIGUO, f"dois resultados válidos diferentes na rodada {r}")
    return min(cands, key=lambda c: c["tentativa"])


def carregar_historico(pasta):
    envs = []
    if pasta is None:
        return envs
    try:
        nomes = sorted(os.listdir(pasta))
    except OSError as e:
        raise Falha(EXIT_INACESSIVEL, f"histórico inacessível: {e.strerror}")
    for nome in nomes:
        if not nome.endswith(".json"):
            continue
        caminho = os.path.join(pasta, nome)
        with open(caminho, "rb") as f:
            dados = f.read(MAX_ENVELOPE + 1)
        try:
            envs.append(carregar_envelope(dados))
        except ErroJson as e:
            raise Falha(EXIT_CORROMPIDO, f"{nome}: {e.codigo} {e.detalhe}")
    series = {(e["projeto"]["repo_id"], e["issue"], e["serie"]) for e in envs}
    if len(series) > 1:
        raise Falha(EXIT_CORROMPIDO, "o histórico mistura séries diferentes")
    prs = {e["pr"] for e in envs if e["pr"] is not None}
    if len(prs) > 1:
        raise Falha(EXIT_CORROMPIDO, "a série tem mais de um PR")
    chaves = [(e["rodada"], e["tentativa"]) for e in envs]
    if len(set(chaves)) != len(chaves):
        raise Falha(EXIT_CORROMPIDO, "tentativas repetidas no histórico")
    return envs


# ---------------------------------------------------------------------------
# Classificação (CA5, CA6) e contagem de correções (CA9, D1)
# ---------------------------------------------------------------------------

def _ambiente_por_id(rr, aid):
    for a in rr["ambientes"]:
        if a["id"] == aid:
            return a
    return None


def _assinatura_ambiente(amb):
    igs = sorted(((ig["caminho"], ig.get("sensibilidade", "desconhecida"), ig["verificavel"],
                   json.dumps(ig["integridade_depois"], sort_keys=True))
                  for ig in amb["entradas_ignoradas"]))
    return (amb["executor"], amb["isolamento"], json.dumps(amb["ferramentas"], sort_keys=True), igs)


def _nao_verificavel(amb):
    for ig in amb["entradas_ignoradas"]:
        if not ig["verificavel"] or ig.get("sensibilidade", "desconhecida") != "nao-sensivel":
            return True
    return any(not d["verificavel"] for d in amb["dependencias_externas"])


def _drift_arquivos(drift):
    partes = drift.split()
    if partes and partes[0] in ("sobreposicao", "conflito") and len(partes) >= 2:
        return partes[0], partes[2:]
    return (partes[0] if partes else ""), []


def _commit_corrige(repo, sha, base_sha):
    """True se o commit carrega mudança além do merge limpo da base."""
    pais = git(["rev-list", "--parents", "-n", "1", sha], cwd=repo).stdout.decode().split()[1:]
    if len(pais) != 2:
        return True, False
    arvore = git(["rev-parse", f"{sha}^{{tree}}"], cwd=repo).stdout.decode().strip()
    mt = git(["merge-tree", "--write-tree", pais[0], pais[1]], cwd=repo, ok=(0, 1))
    if mt.returncode != 0:
        return True, True  # conflito resolvido: conta, e a rodada é completa
    limpo = mt.stdout.decode().split("\n", 1)[0].strip()
    da_base = git_ancestral(repo, pais[1], base_sha) is True
    return (limpo != arvore or not da_base), False


def fatos_da_transicao(repo, a, b, base_sha):
    """(conta, conflito, demonstrado). Sem os fatos, conta (conservador)."""
    if a == b:
        return False, False, True
    if repo is None or not git_existe(repo, a) or not git_existe(repo, b):
        return True, False, False
    if git_ancestral(repo, a, b) is not True:
        return True, False, True
    # só a linha de primeiros pais é da branch; os commits que um merge traz
    # pelo segundo pai são avaliados no próprio merge
    shas = git(["rev-list", "--first-parent", f"{a}..{b}"], cwd=repo).stdout.decode().split()
    conta = conflito = False
    for sha in shas:
        c, cf = _commit_corrige(repo, sha, base_sha)
        conta = conta or c
        conflito = conflito or cf
    return conta, conflito, True


def contar_correcoes(repo, saida, entrada):
    """Conta as transições de head entre todas as tentativas guardadas, em
    qualquer estado, e a transição para o head atual (D1)."""
    heads = []
    for env, _, _ in saida:
        if not heads or heads[-1] != env["head"]:
            heads.append(env["head"])
    consumidas, nao_demonstradas = 0, 0
    for a, b in zip(heads, heads[1:]):
        conta, _, dem = fatos_da_transicao(repo, a, b, entrada["base"]["sha"])
        consumidas += int(conta)
        nao_demonstradas += int(not dem)
    atual = None
    if heads:
        atual = fatos_da_transicao(repo, heads[-1], entrada["head"], entrada["base"]["sha"])
    return consumidas, atual, nao_demonstradas


def classificar(entrada, envelopes, repo, anterior_explicito=None):
    entrada = json.loads(json.dumps(entrada))
    remover_integridade_sensivel(entrada, "", [], declaradas_nao_sensiveis(entrada))
    lacuna = lacuna_de_rodadas(envelopes, entrada["rodada"])
    if lacuna:
        raise Falha(EXIT_CONFLITO, f"lacuna nas rodadas: {lacuna}")
    saida, validos = revalidar_serie(envelopes)
    anterior = selecionar_anterior(saida, validos_antes(validos, entrada["rodada"]))
    if anterior_explicito is not None and anterior is not None and \
            sha256_hex(canonico(anterior_explicito)) != sha256_hex(canonico(anterior)):
        raise Falha(EXIT_CORROMPIDO, "o anterior informado não é o selecionado pelo histórico")
    consumidas, atual, nao_dem = contar_correcoes(repo, saida, entrada)
    conta_agora = bool(atual[0]) if atual else False
    head_mudou = bool(saida) and saida[-1][0]["head"] != entrada["head"]
    motivo = entrada["motivo_rodada"]
    incoerente = None
    if motivo in ("ci-pendente", "repeticao-invalido", "repeticao-teto") and head_mudou:
        incoerente = f"motivo {motivo} com head alterado"
    if motivo == "correcao" and saida and not head_mudou:
        incoerente = "motivo correcao com o mesmo head"
    if motivo == "primeira" and saida:
        incoerente = "motivo primeira com histórico"
    if motivo != "primeira" and not saida:
        incoerente = f"motivo {motivo} sem histórico"
    if motivo == "base" and conta_agora:
        incoerente = "motivo base, mas o intervalo tem mudança além do merge limpo da base"
    if motivo == "correcao" and head_mudou and atual and atual[2] and not conta_agora:
        incoerente = "motivo correcao, mas o intervalo só tem merge limpo da base"
    res = {"modo": None, "motivo_modo": None, "resultado_anterior": None,
           "evidencias": [], "escopo_base": [], "conta_como_correcao": conta_agora,
           "correcoes_consumidas": consumidas, "transicoes_nao_demonstradas": nao_dem,
           "entrada_incoerente": incoerente, "tentativas": [
               {"rodada": e["rodada"], "tentativa": e["tentativa"], "head": e["head"],
                "estado_gravado": e["estado"], "estado": est, "motivos": m} for e, est, m in saida]}
    if incoerente:
        return res, EXIT_INVALIDO
    if conta_agora and consumidas >= MAX_CORRECOES:
        res["modo"] = "bloqueado"
        res["motivo_modo"] = "limite-correcoes"
        return res, EXIT_LIMITE_CORRECOES
    # tentativas inválidas depois do anterior: I10 informativo
    for env, est, _ in saida:
        if est != "valido" and env.get("resultado") is not None and \
                (anterior is None or (env["rodada"], env["tentativa"]) > (anterior["rodada"], anterior["tentativa"])):
            for ev in env["resultado"].get("evidencias") or []:
                res["evidencias"].append({"id": ev.get("id"), "origem": f"r{env['rodada']}t{env['tentativa']}",
                                          "classe": "de-resultado-invalido", "regras": ["I10"]})
    if anterior is None:
        versao = any(est == "versao-desconhecida" and env["rodada"] < entrada["rodada"] for env, est, _ in saida)
        res["modo"], res["motivo_modo"] = "completa", ("versao" if versao else "sem-anterior")
        return res, EXIT_OK
    rr = anterior["resultado"]
    res["resultado_anterior"] = {"rodada": rr["rodada"], "head": rr["head"]}
    modo, motivo_modo = "incremental", None
    anc = git_ancestral(repo, rr["head"], entrada["head"]) if repo and git_existe(repo, rr["head"]) else None
    i3 = anc is not True and rr["head"] != entrada["head"]
    i4 = _identidade_spec(rr["spec"]) != _identidade_spec(entrada["spec"])
    ultimo = saida[-1]
    teto = ultimo[1] == "parcial" and (ultimo[0]["rodada"], ultimo[0]["tentativa"]) > (anterior["rodada"], anterior["tentativa"])
    conflito = bool(atual and atual[1])
    if i3:
        modo, motivo_modo = "completa", "I3"
    elif i4:
        modo, motivo_modo = "completa", "I4"
    elif conflito or entrada["base"]["drift"].startswith("conflito"):
        modo, motivo_modo = "completa", "conflito-base"
    elif teto:
        modo, motivo_modo = "completa", "teto-anterior"
    res["modo"], res["motivo_modo"] = modo, motivo_modo or "head anterior ancestral, spec igual, anterior válido"
    arquivos, caminho_invalido = [], False
    if rr["head"] != entrada["head"] and not i3:
        iv = ler_intervalo(repo, rr["head"], entrada["head"])
        arquivos, caminho_invalido = iv["arquivos_do_intervalo"], iv["caminho_invalido"]
    drift_tipo, drift_arqs = _drift_arquivos(entrada["base"]["drift"])
    alterados = set(anterior["sanitizacao"]["alterados"])
    ant_entrada = anterior["entrada"]
    dod_ids = {e for d in rr["dod"] for e in d["evidencias"]}
    for idx, ev in enumerate(rr["evidencias"]):
        regras = []
        if ev["tipo"] == "anotacao-implementar":
            prova = {c["id"] for c in rr["cas"] if c.get("prova_do_bug")}
            usos = {c["id"] for c in rr["cas"] if ev["id"] in c["evidencias"]}
            if not usos or not usos <= prova:
                regras.append("I1")
        if ev["tipo"] == "ci" and ev["head_sha"] != entrada["head"]:
            regras.append("I2")
        if i3:
            regras.append("I3")
        if i4:
            regras.append("I4")
        esc = escopo_efetivo(ev)
        if arquivos and (caminho_invalido or cruza(esc, arquivos)):
            regras.append("I5")
        if rr["head"] != entrada["head"] and (not ev["escopo"] or not ev["escopo_completo"]):
            regras.append("I6")
        if drift_tipo in ("sobreposicao", "conflito") and drift_arqs and cruza(esc, drift_arqs):
            regras.append("I7")
        if ev["tipo"] == "comando":
            amb = _ambiente_por_id(rr, ev["ambiente"])
            atual_amb = entrada["ambiente_atual"]
            if amb is None or _assinatura_ambiente(amb) != _assinatura_ambiente(
                    {**atual_amb, "id": "atual", "runtime_observado": None, "run_url": None}):
                regras.append("I8")
        elif ev["tipo"] == "ci":
            # D13: o review_input não traz o ambiente do CI atual, então não há
            # ambiente comparável; o mesmo head ou o mesmo run não provam
            # equivalência. A evidência de CI histórica cai pela I8 (conservador),
            # junto com as outras causas. O CI do head atual chega pelo
            # review_input e é avaliado pelo gate.
            regras.append("I8")
        if ev["id"] in dod_ids and ant_entrada.get("dod_blob") != entrada["dod_blob"]:
            regras.append("I9")
        if ev["tipo"] in ("comando", "ci"):
            amb = _ambiente_por_id(rr, ev["ambiente"])
            if amb is None or _nao_verificavel(amb) or \
                    (ev["tipo"] == "comando" and _nao_verificavel({**entrada["ambiente_atual"]})):
                regras.append("I11")
        sanit = any(p.startswith(f"/resultado/evidencias/{idx}/") for p in alterados)
        if regras:
            classe, motivo_c = "invalidada", None
        elif modo == "completa":
            classe, motivo_c = "nao-reutilizada", "rodada-completa"
        elif sanit:
            classe, motivo_c = "nao-reutilizada", "sanitizada"
        else:
            classe, motivo_c = "reutilizavel", None
        item = {"id": ev["id"], "classe": classe, "regras": sorted(set(regras), key=lambda r: int(r[1:]))}
        if motivo_c:
            item["motivo"] = motivo_c
        res["evidencias"].append(item)
    base = set(arquivos)
    base |= {_arquivo_do_local(a["local"]) for a in rr["achados"] if a["estado"] == "aberto"}
    inval = {e["id"] for e in res["evidencias"] if e["classe"] == "invalidada"}
    for c in rr["cas"]:
        for r in c["evidencias"]:
            if r in inval:
                ev = next(e for e in rr["evidencias"] if e["id"] == r)
                base |= set(escopo_efetivo(ev))
    res["escopo_base"] = sorted(base)
    return res, EXIT_OK


# ---------------------------------------------------------------------------
# Gate (CA8)
# ---------------------------------------------------------------------------

VERDE = {"success", "skipped", "neutral"}


def avaliar_gate(env, entrada, envelopes, repo):
    bloqueios = set()

    def falta(campo):
        bloqueios.add(f"entrada-incompleta:{campo}")

    # identidade da rodada julgada (D12): o envelope tem de ser da rodada que a
    # coordenação espera; a autorização nunca passa de uma rodada para outra
    if env["rodada"] != entrada["rodada"]:
        bloqueios.update(("rodada", "resultado-invalido"))
    # continuidade a partir da identidade do envelope: o histórico mais o
    # próprio envelope, quando ele ainda não está lá, sem buraco até a rodada dele
    alvo_env = sha256_hex(canonico(env))
    no_historico = any(sha256_hex(canonico(e)) == alvo_env for e in envelopes)
    serie_julgada = list(envelopes) if no_historico else list(envelopes) + [env]
    if lacuna_de_rodadas(serie_julgada, env["rodada"]) or lacuna_de_rodadas(envelopes, entrada["rodada"]):
        bloqueios.add("historico-lacuna")
    saida, validos = revalidar_serie(envelopes)
    chave = (env["rodada"], env["tentativa"])
    estado_atual = None
    for e, est, _ in saida:
        if (e["rodada"], e["tentativa"]) == chave and sha256_hex(canonico(e)) == sha256_hex(canonico(env)):
            estado_atual = est
    if estado_atual is None:
        # a tentativa não está no histórico: revalida contra o anterior dela
        try:
            ant = selecionar_anterior(saida, validos_antes(validos, env["rodada"]))
        except Falha:
            ant = None
            bloqueios.add("resultado-invalido")
        estado_atual, _ = _recalcular(env, ant)
    rr = env.get("resultado")
    if estado_atual != "valido" or rr is None:
        bloqueios.add("resultado-invalido")
    hist_entrada = env.get("entrada") or {}
    execucao = hist_entrada.get("execucao") if isinstance(hist_entrada, dict) else None
    if not execucao or not execucao.get("fonte") or not execucao.get("id") or execucao.get("status") != "succeeded":
        bloqueios.add("execucao-nao-confirmada")
    if not execucao_confirmada(entrada):
        bloqueios.add("execucao-nao-confirmada")
    if env["projeto"] != entrada["projeto"]:
        bloqueios.add("projeto")
    if env["issue"] != entrada["issue"]:
        bloqueios.add("issue")
    if entrada["pr"] is None:
        bloqueios.add("pr")
    elif env["pr"] not in (None, entrada["pr"]):
        bloqueios.add("pr")
    if env["head"] != entrada["head"]:
        bloqueios.add("head")
    base_julgada = (env.get("entrada") or {}).get("base") or {}
    if base_julgada.get("ref") != entrada["base"]["ref"] or \
            base_julgada.get("merge_base") != entrada["base"]["merge_base"]:
        bloqueios.add("base")
    if rr is not None:
        if rr["veredito"] != "aprovar" or rr["head"] != entrada["head"]:
            bloqueios.add("veredito")
        if not all(rr["piso"].values()):
            bloqueios.add("piso")
        if any(d["estado"] not in ("atendido", "excecao-aprovada", "nao-se-aplica") for d in rr["dod"]):
            bloqueios.add("dod")
        if sorted(_ids(rr["cas"])) != sorted(entrada["cas_esperados"]):
            bloqueios.add("cas-incompletos")
        aprovada = entrada["spec_aprovada"]
        if aprovada is None or not aprovada.get("fonte"):
            bloqueios.add("spec-indeterminada")
        else:
            spec_atual = dict(entrada["spec"])
            spec_atual.pop("aprovada", None)
            if not _aprovada_confere(rr["spec"], aprovada) or \
                    _identidade_spec(rr["spec"]) != _identidade_spec(spec_atual):
                bloqueios.add("spec-diverge")
    else:
        bloqueios.add("veredito")
    # CI (R06)
    ci = entrada["ci"]
    if ci is None:
        bloqueios.add("ci-indeterminado")
    else:
        sit = ci["situacao"]
        if sit == "indeterminado":
            bloqueios.add("ci-indeterminado")
        elif sit == "obrigatorio":
            do_head = [r for r in ci["runs"] if r["head_sha"] == entrada["head"]]
            if not do_head:
                bloqueios.add("ci-outro-head" if ci["runs"] else "ci-ausente")
            elif any(r["status"] != "completed" for r in do_head):
                bloqueios.add("ci-pendente")
            elif any(r["conclusao"] not in VERDE for r in do_head):
                bloqueios.add("ci-vermelho")
        elif sit == "sem-ci":
            # projeto comprovadamente sem CI: como no fluxo atual, só o CA que
            # esperava o CI precisa da verificação do usuário no head
            pendente = rr is not None and any(c["estado"] == "pendente-ci" for c in rr["cas"])
            usuario = [v for v in entrada["verificacoes_usuario"]
                       if v.get("tipo") == "usuario" and v.get("head") == entrada["head"]]
            if pendente and not usuario:
                bloqueios.add("sem-ci-sem-verificacao")
    drift = entrada["base"]["drift"]
    tipo_drift = drift.split()[0] if drift.split() else ""
    if tipo_drift == "sobreposicao":
        bloqueios.add("base-sobreposicao")
    elif tipo_drift == "conflito":
        bloqueios.add("base-conflito")
    elif tipo_drift not in ("em-dia", "atras-sem-sobreposicao"):
        falta("base.drift")
    if entrada["pedidos_pendentes"] is None:
        falta("pedidos_pendentes")
    elif entrada["pedidos_pendentes"] > 0:
        bloqueios.add("pedido-pendente")
    for lb in entrada["labels"]:
        bloqueios.add(lb)
    # correções já consumidas pelas transições entre as tentativas guardadas;
    # um head atual diferente do julgado já bloqueia por "head"
    consumidas, _, _ = contar_correcoes(repo, saida, entrada)
    escalonar = False
    abertos = rr is not None and any(a["estado"] == "aberto" and a["severidade"] in ("bloqueante", "importante")
                                     for a in rr["achados"])
    if consumidas >= MAX_CORRECOES and (abertos or rr is None or estado_atual != "valido"):
        bloqueios.add("limite-correcoes")
        escalonar = True
    return {"pronto_revisao": not bloqueios, "avaliado_em_head": entrada["head"],
            "bloqueios": sorted(bloqueios), "escalonar": escalonar,
            "correcoes_consumidas": consumidas}


# ---------------------------------------------------------------------------
# Projeção Markdown (CA12)
# ---------------------------------------------------------------------------

WJ = "⁠"


def md_texto(s):
    s = "" if s is None else str(s)
    s = "".join(" " if ch in "\r\n\t  " else ch for ch in s
                if unicodedata.category(ch) not in ("Cc", "Cf") or ch in "\r\n\t")
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    s = re.sub(r"([\\`*_\[\]()!|~{}])", r"\\\1", s)
    s = re.sub(r"@(?=[A-Za-z0-9_-])", "@" + WJ, s)
    s = re.sub(r"#(?=[0-9A-Za-z])", "#" + WJ, s)
    s = re.sub(r"(?i)\b([a-z][a-z0-9+.-]*):(?=//)", r"\1:" + WJ, s)
    s = re.sub(r"(?i)\bwww\.", "www" + WJ + ".", s)
    s = re.sub(r"(?i)fabrica:", "fabrica" + WJ + ":", s)
    s = re.sub(r"^([=\-+>]+)", lambda m: "\\" + m.group(1), s)
    return s.strip()


def md_codigo(s):
    s = "" if s is None else str(s)
    s = "".join(" " if unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") else ch for ch in s)
    s = s.replace("|", "\\|")
    # o code span já é literal; a junção invisível é defesa extra para
    # menções, referências, marcadores e HTML se o span for mal interpretado
    s = re.sub(r"([@#])(?=[0-9A-Za-z_-])", lambda m: m.group(1) + WJ, s)
    s = re.sub(r"<(?=[A-Za-z!/?])", "<" + WJ, s)
    s = re.sub(r"(?i)fabrica:", "fabrica" + WJ + ":", s)
    maior = max((len(m) for m in re.findall(r"`+", s)), default=0)
    cerca = "`" * (maior + 1)
    return f"{cerca} {s} {cerca}"


def projetar(env_ou_rr):
    rr = env_ou_rr.get("resultado") if env_ou_rr.get("kind") == "review_attempt" else env_ou_rr
    linhas = []
    if rr is None:
        linhas.append("### Revisão automática")
        linhas.append("")
        linhas.append(f"Tentativa sem resultado válido: {md_texto(env_ou_rr.get('estado'))} "
                      f"({md_texto(', '.join(env_ou_rr.get('motivos') or []))}).")
        return "\n".join(linhas) + "\n"
    linhas += ["### Revisão automática", "",
               f"Rodada {int(rr['rodada'])} ({md_texto(rr['modo'])}) no head {md_codigo(rr['head'])}. "
               f"Veredito: **{md_texto(rr['veredito'])}**.", ""]
    linhas += ["| ID | Estado | Evidências | Head |", "|---|---|---|---|"]
    for c in rr["cas"]:
        linhas.append(f"| {md_texto(c['id'])} | {md_texto(c['estado'])} | "
                      f"{md_texto(', '.join(c['evidencias']))} | {md_codigo(c['head'][:12])} |")
    linhas += ["", "| Achado | Severidade | Categoria | Estado | Local | Head do último evento |",
               "|---|---|---|---|---|---|"]
    for a in rr["achados"]:
        ultimo = a["historico"][-1]["head"] if a["historico"] else rr["head"]
        linhas.append(f"| {md_texto(a['id'])} | {md_texto(a['severidade'])} | {md_texto(a['categoria'])} | "
                      f"{md_texto(a['estado'])} | {md_codigo(a['local'])} | {md_codigo(ultimo[:12])} |")
    if rr["expansoes"]:
        linhas += ["", "**Expansões:**"]
        for x in rr["expansoes"]:
            linhas.append(f"- {md_texto(x['id'])} ({md_texto(x['tipo'])}): {md_texto(x['motivo'])}")
    reap = sum(1 for e in rr["evidencias"] if e["reaproveitada_de"] is not None)
    por_regra = {}
    for i in rr["evidencias_invalidadas"]:
        for r in i["regras"]:
            por_regra[r] = por_regra.get(r, 0) + 1
    regras = ", ".join(f"{r}: {n}" for r, n in sorted(por_regra.items(), key=lambda kv: int(kv[0][1:]))) or "nenhuma"
    linhas += ["", f"Evidências reaproveitadas: {reap}. Invalidadas por regra: {md_texto(regras)}. "
                   f"Não reutilizadas: {len(rr['evidencias_nao_reutilizadas'])}."]
    return "\n".join(linhas) + "\n"


# ---------------------------------------------------------------------------
# Medição (CA13)
# ---------------------------------------------------------------------------

def medir(env, envelopes, inicio, fim, coleta, tokens, fonte_tokens):
    rr = env.get("resultado")
    out = {"evidencias_reaproveitadas": None, "invalidadas_por_regra": {}, "nao_reutilizadas": None,
           "verificacoes_executadas": None, "verificacoes_evitadas": None,
           "escopo_base": None, "escopo_expandido": None, "chamadas_julgador": None}
    if rr is not None:
        out["evidencias_reaproveitadas"] = sum(1 for e in rr["evidencias"] if e["reaproveitada_de"] is not None)
        for i in rr["evidencias_invalidadas"]:
            for r in i["regras"]:
                out["invalidadas_por_regra"][r] = out["invalidadas_por_regra"].get(r, 0) + 1
        out["nao_reutilizadas"] = len(rr["evidencias_nao_reutilizadas"])
        out["verificacoes_executadas"] = sum(1 for e in rr["evidencias"]
                                             if e["tipo"] == "comando" and e["reaproveitada_de"] is None)
        out["verificacoes_evitadas"] = sum(1 for e in rr["evidencias"]
                                           if e["tipo"] in ("comando", "ci") and e["reaproveitada_de"] is not None)
        out["escopo_base"] = len(rr["arquivos_do_intervalo"])
        out["escopo_expandido"] = sum(len(x["alvos"]) for x in rr["expansoes"])
    if envelopes:
        out["chamadas_julgador"] = sum(1 for e in envelopes if e["rodada"] == env["rodada"])
    duracao = None
    if inicio and fim:
        duracao = _segundos(fim) - _segundos(inicio)
        if duracao < 0:
            duracao = None
    out["duracao"] = {"inicio": inicio or None, "fim": fim or None, "duracao_s": duracao,
                      "coleta": coleta or None, "fonte": "coordenacao" if inicio else None}
    if tokens is not None and fonte_tokens:
        out["tokens"] = {"valor": tokens, "fonte": fonte_tokens}
    else:
        out["tokens"] = {"valor": None, "fonte": None}
    return out


def _segundos(ts):
    import datetime
    if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", ts or ""):
        raise Falha(EXIT_USO, f"instante fora do formato AAAA-MM-DDTHH:MM:SSZ: {ts!r}")
    return int(datetime.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
               .replace(tzinfo=datetime.timezone.utc).timestamp())


# ---------------------------------------------------------------------------
# Custódia local (CA11): diretórios sem symlink e escrita exclusiva
# ---------------------------------------------------------------------------

def _abrir_dir_seguro(raiz, partes):
    """Abre raiz/partes... criando com 0700, recusando symlink e dono diferente.
    Devolve o descritor do último diretório; as operações seguintes usam dir_fd,
    então trocar um componente do caminho depois não desvia a escrita."""
    flags = os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(raiz, flags)
    except OSError as e:
        raise Falha(EXIT_GIT, f"custódia insegura ou inexistente ({raiz}): {e.strerror}")
    try:
        st = os.fstat(fd)
        if not stat.S_ISDIR(st.st_mode):
            raise Falha(EXIT_GIT, f"custódia insegura: {raiz} não é um diretório")
        for p in partes:
            try:
                os.mkdir(p, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
            try:
                novo = os.open(p, flags, dir_fd=fd)
            except OSError as e:
                raise Falha(EXIT_GIT, f"custódia insegura em {p}: {e.strerror}")
            os.close(fd)
            fd = novo
            _conferir_dir(fd, p)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _conferir_dir(fd, nome):
    """Diretório da custódia: do próprio usuário e sem acesso de grupo ou de
    outros. A raiz (o diretório comum do git ou o pai do destino) não é tocada."""
    st = os.fstat(fd)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise Falha(EXIT_GIT, f"custódia insegura: {nome} não é um diretório do usuário")
    if st.st_mode & 0o077:
        raise Falha(EXIT_GIT, f"custódia insegura: {nome} tem acesso de grupo ou de outros")


def escrever_exclusivo(dir_fd, nome, dados):
    """Escreve com O_EXCL num temporário e publica com link: nunca sobrescreve.
    Conteúdo idêntico já presente é idempotente; diferente é conflito."""
    flags_r = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(nome, flags_r, dir_fd=dir_fd)
    except FileNotFoundError:
        fd = None
    except OSError as e:
        raise Falha(EXIT_GIT, f"custódia insegura em {nome}: {e.strerror}")
    if fd is not None:
        with os.fdopen(fd, "rb") as f:
            atual = f.read(len(dados) + 1)
        if atual == dados:
            return False
        raise Falha(EXIT_CONFLITO, f"{nome} já existe com outro conteúdo")
    tmp = f".{nome}.{os.getpid()}.{os.urandom(6).hex()}.tmp"
    fdw = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600, dir_fd=dir_fd)
    try:
        with os.fdopen(fdw, "wb") as f:
            f.write(dados)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, nome, src_dir_fd=dir_fd, dst_dir_fd=dir_fd, follow_symlinks=False)
        except FileExistsError:
            raise Falha(EXIT_CONFLITO, f"{nome} apareceu durante a escrita")
    finally:
        try:
            os.unlink(tmp, dir_fd=dir_fd)
        except FileNotFoundError:
            pass
    return True


def ler_relativo(dir_fd, nome, limite):
    try:
        fd = os.open(nome, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=dir_fd)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        return f.read(limite + 1)


def raiz_custodia(arg):
    if arg:
        raiz = os.path.abspath(arg)
    else:
        proc = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=os.getcwd())
        raiz = proc.stdout.decode().strip()
    if os.path.islink(raiz):
        raise Falha(EXIT_GIT, f"custódia insegura: {raiz} é um link")
    return raiz


# ---------------------------------------------------------------------------
# Persistência remota (CA10): só remoto local nesta subentrega
# ---------------------------------------------------------------------------

def codificar_serie(branch):
    """Codificação injetiva do nome da branch num segmento de caminho."""
    out = []
    for b in branch.encode("utf-8"):
        ch = chr(b)
        if (ch.isascii() and (ch.islower() or ch.isdigit())) or ch in "-.":
            out.append(ch)
        else:
            out.append(f"_{b:02x}")
    s = "".join(out)
    if s.startswith("."):
        s = "_2e" + s[1:]
    return s


def caminho_tentativa(env):
    return (f"issue-{env['issue']}/serie-{codificar_serie(env['serie'])}/"
            f"r{env['rodada']:03d}/t{env['tentativa']:03d}-{env['head']}.json")


RE_CAMINHO = re.compile(r"^issue-([1-9][0-9]*)/serie-([a-z0-9._-]+)/r([0-9]{3})/t([0-9]{3})-([0-9a-f]{40}|[0-9a-f]{64})\.json$")


def validar_remoto(url):
    """Aceita só um repositório bare local: file:///abs ou /abs."""
    if url.startswith("file://"):
        caminho = url[len("file://"):]
    elif url.startswith("/"):
        caminho = url
    else:
        raise Falha(EXIT_NAO_AUTORIZADO, f"remoto não autorizado nesta subentrega: {url!r} (só remoto local de teste)")
    if not caminho.startswith("/") or "\0" in caminho:
        raise Falha(EXIT_NAO_AUTORIZADO, "remoto local deve ser um caminho absoluto")
    if "%" in caminho or "%" in os.path.realpath(caminho):
        raise Falha(EXIT_NAO_AUTORIZADO, "remoto local com % no caminho é recusado (o git o decodificaria)")
    real = os.path.realpath(caminho)
    if not os.path.isdir(real):
        raise Falha(EXIT_INACESSIVEL, f"remoto inacessível: {caminho}")
    proc = subprocess.run(["git", "--git-dir", real, "rev-parse", "--is-bare-repository"],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env_git())
    if proc.returncode != 0 or proc.stdout.strip() != b"true":
        raise Falha(EXIT_INACESSIVEL, f"remoto não é um repositório bare: {caminho}")
    return real


CONFIG_PERMITIDA = {"core.repositoryformatversion", "core.filemode", "core.bare",
                    "core.ignorecase", "core.precomposeunicode", "core.logallrefupdates",
                    "init.defaultbranch", "extensions.objectformat", "extensions.refstorage"}


def _repo_trabalho(raiz):
    """Repositório bare de trabalho na custódia. A configuração local dele só
    pode ter as chaves que o git init cria, e ele não pode ter hooks: nada
    reescreve a URL, troca o destino do push ou roda código no push."""
    fd = _abrir_dir_seguro(raiz, ["fabrica"])
    os.close(fd)
    caminho = os.path.join(raiz, "fabrica", "revisoes-git")
    if os.path.islink(caminho):
        raise Falha(EXIT_GIT, "custódia insegura: revisoes-git é um link")
    if not os.path.isdir(caminho):
        git(["init", "--quiet", "--bare", caminho])
    chaves = git(["--git-dir", caminho, "config", "--local", "--name-only", "--list"]).stdout.decode().split()
    estranhas = sorted({k for k in chaves if k.lower() not in CONFIG_PERMITIDA})
    if estranhas:
        raise Falha(EXIT_GIT, f"configuração inesperada na custódia: {', '.join(estranhas)}")
    pasta_hooks = os.path.join(caminho, "hooks")
    if os.path.islink(pasta_hooks):
        raise Falha(EXIT_GIT, "custódia insegura: a pasta de hooks é um link")
    if os.path.isdir(pasta_hooks):
        ativos = sorted(n for n in os.listdir(pasta_hooks) if not n.endswith(".sample"))
        if ativos:
            raise Falha(EXIT_GIT, f"hooks na custódia: {', '.join(ativos)}")
    return caminho


def _ref_local(real):
    return f"refs/fabrica/{sha256_hex(real.encode())[:16]}"


def buscar_remoto(trabalho, real):
    """Busca a branch. Devolve o tip ou None (ausente). Erro: inacessível."""
    ls = subprocess.run(["git", "--git-dir", trabalho, "ls-remote", real,
                         f"refs/heads/{BRANCH_REMOTA}"], stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, env=env_git())
    if ls.returncode != 0:
        raise Falha(EXIT_INACESSIVEL, f"não consegui ler o remoto: {ls.stderr.decode('utf-8', 'replace').strip()[:200]}")
    if not ls.stdout.strip():
        return None
    ref = _ref_local(real)
    fe = subprocess.run(["git", "--git-dir", trabalho, "fetch", "--quiet", "--no-tags", real,
                         f"+refs/heads/{BRANCH_REMOTA}:{ref}"], stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, env=env_git())
    if fe.returncode != 0:
        raise Falha(EXIT_INACESSIVEL, f"fetch falhou: {fe.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return git(["--git-dir", trabalho, "rev-parse", ref]).stdout.decode().strip()


def _tip_visto(raiz, real):
    fd = _abrir_dir_seguro(raiz, ["fabrica", "revisoes", "remotos"])
    try:
        dados = ler_relativo(fd, sha256_hex(real.encode()) + ".tip", 200)
        return fd, (dados.decode().strip() if dados else None)
    except BaseException:
        os.close(fd)
        raise


def _gravar_tip(fd, real, tip):
    nome = sha256_hex(real.encode()) + ".tip"
    tmp = f".{nome}.{os.getpid()}.{os.urandom(6).hex()}"
    fdw = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600, dir_fd=fd)
    with os.fdopen(fdw, "w") as f:
        f.write(tip + "\n")
    os.replace(tmp, nome, src_dir_fd=fd, dst_dir_fd=fd)


def verificar_cadeia(trabalho, tip):
    """Cada commit da branch acrescenta um único arquivo novo, com o SHA-256
    na mensagem. Devolve {caminho: bytes}. Qualquer desvio: corrompido."""
    if tip is None:
        return {}
    commits = git(["--git-dir", trabalho, "rev-list", "--reverse", "--parents", tip]).stdout.decode().split("\n")
    arquivos = {}
    for linha in filter(None, commits):
        partes = linha.split()
        sha, pais = partes[0], partes[1:]
        if len(pais) > 1:
            raise Falha(EXIT_CORROMPIDO, f"commit {sha[:12]} com mais de um pai")
        mudancas = git(["--git-dir", trabalho, "diff-tree", "--root", "-r", "-z", "--no-commit-id",
                        "--name-status", sha]).stdout.split(b"\0")
        mudancas = [m for m in mudancas if m]
        if len(mudancas) != 2 or mudancas[0] != b"A":
            raise Falha(EXIT_CORROMPIDO, f"commit {sha[:12]} não acrescenta exatamente um arquivo novo")
        caminho = mudancas[1].decode("utf-8", "replace")
        if not RE_CAMINHO.match(caminho):
            raise Falha(EXIT_CORROMPIDO, f"caminho fora do padrão: {caminho!r}")
        dados = git(["--git-dir", trabalho, "show", f"{sha}:{caminho}"]).stdout
        msg = git(["--git-dir", trabalho, "log", "-1", "--format=%B", sha]).stdout.decode()
        m = re.search(r"sha256 ([0-9a-f]{64})", msg)
        if not m or m.group(1) != sha256_hex(dados):
            raise Falha(EXIT_CORROMPIDO, f"{caminho}: SHA-256 diferente do registrado")
        arquivos[caminho] = dados
    return arquivos


def envelopes_da_serie(arquivos, issue, serie):
    prefixo = f"issue-{issue}/serie-{codificar_serie(serie)}/"
    envs = []
    for caminho, dados in sorted(arquivos.items()):
        if not caminho.startswith(prefixo):
            continue
        m = RE_CAMINHO.match(caminho)
        try:
            env = carregar_envelope(dados)
        except ErroJson as e:
            raise Falha(EXIT_CORROMPIDO, f"{caminho}: {e.codigo}")
        if (env["issue"], env["serie"], env["rodada"], env["tentativa"], env["head"]) != \
                (int(m.group(1)), serie, int(m.group(3)), int(m.group(4)), m.group(5)) \
                or codificar_serie(env["serie"]) != m.group(2):
            raise Falha(EXIT_CORROMPIDO, f"{caminho}: identidade do caminho diferente do conteúdo")
        envs.append(env)
    return envs


def abrir_remoto(raiz, url):
    real = validar_remoto(url)
    trabalho = _repo_trabalho(raiz)
    fd, visto = _tip_visto(raiz, real)
    try:
        tip = buscar_remoto(trabalho, real)
        if visto:
            if tip is None:
                raise Falha(EXIT_REESCRITO, "a branch remota sumiu depois de vista")
            if not git_existe(trabalho, visto) or git_ancestral(trabalho, visto, tip) is not True:
                raise Falha(EXIT_REESCRITO, "o histórico remoto foi reescrito desde a última leitura")
        arquivos = verificar_cadeia(trabalho, tip)
        if tip:
            _gravar_tip(fd, real, tip)
    finally:
        os.close(fd)
    return real, trabalho, tip, arquivos


def _falha_injetada(ponto):
    # só para os testes: simula uma interrupção num ponto da publicação
    if os.environ.get("REVIEW_RESULT_TESTE_INTERROMPER") == ponto:
        raise Falha(EXIT_GIT, f"interrompido (teste) {ponto}")


def publicar(raiz, url, env):
    for tentativa_push in range(3):
        real, trabalho, tip, arquivos = abrir_remoto(raiz, url)
        series = envelopes_da_serie(arquivos, env["issue"], env["serie"])
        prs = {e["pr"] for e in series if e["pr"] is not None}
        if env["pr"] is not None and prs and prs != {env["pr"]}:
            raise Falha(EXIT_CONFLITO, "a série já está ligada a outro PR")
        if any(e["projeto"] != env["projeto"] for e in series):
            raise Falha(EXIT_CONFLITO, "a série pertence a outro projeto")
        maior = max((e["rodada"] for e in series), default=0)
        if env["rodada"] < maior:
            raise Falha(EXIT_CONFLITO, f"rodada {env['rodada']} abaixo da maior já guardada ({maior})")
        mesma = [e for e in series if e["rodada"] == env["rodada"]]
        if any(e["head"] != env["head"] for e in mesma):
            raise Falha(EXIT_CONFLITO, "a rodada já tem tentativa em outro head")
        alvo = sha256_hex(canonico(dict(env, tentativa=0)))
        for e in mesma:
            if sha256_hex(canonico(dict(e, tentativa=0))) == alvo:
                return {"caminho": caminho_tentativa(e), "tentativa": e["tentativa"], "idempotente": True,
                        "commit": tip, "sha256": sha256_hex(canonico(e))}
        env = dict(env, tentativa=max((e["tentativa"] for e in mesma), default=0) + 1)
        if env["tentativa"] > 999:
            raise Falha(EXIT_LIMITE, "tentativas demais na rodada")
        dados = canonico(env)
        caminho = caminho_tentativa(env)
        commit = _commit_um_arquivo(trabalho, tip, caminho, dados, env)
        _falha_injetada("apos-commit")
        push = subprocess.run(["git", "--git-dir", trabalho, "push", "--quiet", "--porcelain",
                               real, f"{commit}:refs/heads/{BRANCH_REMOTA}"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env_git())
        if push.returncode == 0:
            efetivo = subprocess.run(["git", "--git-dir", real, "rev-parse", f"refs/heads/{BRANCH_REMOTA}"],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env_git())
            if efetivo.stdout.decode().strip() != commit:
                raise Falha(EXIT_GIT, "o destino efetivo do push não tem o commit gravado")
            _falha_injetada("apos-push")
            fd, _ = _tip_visto(raiz, real)
            try:
                _gravar_tip(fd, real, commit)
            finally:
                os.close(fd)
            return {"caminho": caminho, "tentativa": env["tentativa"], "idempotente": False,
                    "commit": commit, "sha256": sha256_hex(dados)}
        texto = (push.stdout + push.stderr).decode("utf-8", "replace")
        say(f"push recusado; conferindo se o remoto avançou (tentativa {tentativa_push + 1} de 3)")
        # a corrida perdida aparece como non-fast-forward ou, no transporte
        # local, como falha da atualização atômica da ref (a ref mudou ou
        # passou a existir entre a leitura e o push). Recusa de hook, de
        # permissão ou de rede nunca casa aqui, e a repetição ainda exige a
        # prova de que o remoto avançou num novo fetch.
        rejeitado_ff = "!\t" in texto and any(m in texto for m in (
            "(fetch first)", "(non-fast-forward)", "(reference already exists)",
            "(incorrect old value provided)"))
        if not rejeitado_ff:
            raise Falha(EXIT_GIT, f"push recusado sem corrida: {texto.strip()[:300]}")
        novo = buscar_remoto(trabalho, real)
        if novo == tip:
            raise Falha(EXIT_GIT, "push recusado, mas o remoto não avançou")
    raise Falha(EXIT_GIT, "push recusado 3 vezes com o remoto avançando")


def _commit_um_arquivo(trabalho, tip, caminho, dados, env):
    blob = git(["--git-dir", trabalho, "hash-object", "-w", "--stdin"], entrada=dados).stdout.decode().strip()
    with tempfile.TemporaryDirectory() as tmp:
        indice = os.path.join(tmp, "index")
        extra = {"GIT_INDEX_FILE": indice}
        if tip:
            git(["--git-dir", trabalho, "read-tree", tip], env_extra=extra)
        git(["--git-dir", trabalho, "update-index", "--add", "--cacheinfo", f"100644,{blob},{caminho}"],
            env_extra=extra)
        arvore = git(["--git-dir", trabalho, "write-tree"], env_extra=extra).stdout.decode().strip()
    msg = (f"review-result: issue {env['issue']} serie {codificar_serie(env['serie'])} rodada {env['rodada']} "
           f"tentativa {env['tentativa']} head {env['head']} sha256 {sha256_hex(dados)}\n")
    args = ["--git-dir", trabalho, "commit-tree", arvore]
    if tip:
        args += ["-p", tip]
    return git(args, entrada=msg.encode()).stdout.decode().strip()


def guardar_bruto(raiz, env, bruto):
    """Custódia local do bruto: nunca é enviado."""
    fd = _abrir_dir_seguro(raiz, ["fabrica", "revisoes-brutos", f"issue-{env['issue']}"])
    try:
        escrever_exclusivo(fd, f"{env['sha256_bruto']}.bruto", bruto)
    finally:
        os.close(fd)


def destino_local(real=None):
    """Subpasta do registro local: `local` (sem publicação) ou o espelho de um
    remoto, com a numeração dele. As duas numerações nunca se misturam."""
    return "local" if real is None else f"origem-{sha256_hex(real.encode())[:16]}"


def _dir_serie_local(raiz, issue, serie, destino="local"):
    return _abrir_dir_seguro(raiz, ["fabrica", "revisoes", f"issue-{issue}", f"serie-{codificar_serie(serie)}", destino])


def _nome_local(env):
    return f"r{env['rodada']:03d}-t{env['tentativa']:03d}-{env['head']}.json"


def ler_locais(raiz, issue, serie, destino="local"):
    """Envelopes do registro local da série, conferidos como os remotos."""
    fd = _dir_serie_local(raiz, issue, serie, destino)
    try:
        envs = []
        for nome in sorted(os.listdir(fd)):
            m = re.match(r"^r([0-9]{3})-t([0-9]{3})-([0-9a-f]{40}|[0-9a-f]{64})\.json$", nome)
            if not m:
                continue
            dados = ler_relativo(fd, nome, MAX_ENVELOPE)
            try:
                env = carregar_envelope(dados)
            except ErroJson as e:
                raise Falha(EXIT_CORROMPIDO, f"{nome}: {e.codigo}")
            if (env["issue"], env["serie"], env["rodada"], env["tentativa"], env["head"]) != \
                    (issue, serie, int(m.group(1)), int(m.group(2)), m.group(3)):
                raise Falha(EXIT_CORROMPIDO, f"{nome}: identidade do nome diferente do conteúdo")
            envs.append(env)
        return envs
    finally:
        os.close(fd)


def guardar_local(raiz, env, destino="local"):
    """Registro sanitizado local. Sem tentativa (sem publicação), aloca a
    próxima da rodada com escrita exclusiva; conteúdo idêntico é idempotente."""
    existentes = ler_locais(raiz, env["issue"], env["serie"], destino)
    alvo = sha256_hex(canonico(dict(env, tentativa=0)))
    for e in existentes:
        if e["rodada"] == env["rodada"] and sha256_hex(canonico(dict(e, tentativa=0))) == alvo:
            return e
    if any(e["projeto"] != env["projeto"] for e in existentes):
        raise Falha(EXIT_CONFLITO, "a série local pertence a outro projeto")
    fd = _dir_serie_local(raiz, env["issue"], env["serie"], destino)
    try:
        if env["tentativa"]:
            escrever_exclusivo(fd, _nome_local(env), canonico(env))
            return env
        maior = max((e["tentativa"] for e in existentes if e["rodada"] == env["rodada"]), default=0)
        for t in range(maior + 1, 1000):
            cand = dict(env, tentativa=t)
            try:
                escrever_exclusivo(fd, _nome_local(cand), canonico(cand))
                return cand
            except Falha as f:
                if f.codigo != EXIT_CONFLITO:
                    raise
        raise Falha(EXIT_LIMITE, "tentativas demais na rodada")
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# Linha de comando
# ---------------------------------------------------------------------------

def _ler_entrada(caminho):
    try:
        ent = carregar_arquivo(caminho, MAX_OBJETO)
    except ErroJson as e:
        raise Falha(EXIT_INVALIDO, f"review_input: {e.codigo} {e.detalhe}")
    erros = Erros()
    checar_esquema_entrada(ent, erros)
    if erros:
        for c, d in erros.itens:
            print(f"invalido: {c} {d}")
        raise Falha(EXIT_INVALIDO, "review_input fora do esquema")
    return ent


def _ler_envelope_arquivo(caminho):
    try:
        with open(caminho, "rb") as f:
            dados = f.read(MAX_ENVELOPE + 1)
    except OSError as e:
        raise Falha(EXIT_USO, f"não consegui ler {caminho}: {e.strerror}")
    try:
        return carregar_envelope(dados)
    except ErroJson as e:
        raise Falha(EXIT_CORROMPIDO, f"envelope: {e.codigo} {e.detalhe}")


def cmd_validate(a):
    try:
        rr = carregar_arquivo(a.resultado, MAX_OBJETO)
    except ErroJson as e:
        print(f"invalido: {e.codigo} {e.detalhe}")
        return EXIT_INVALIDO
    entrada = _ler_entrada(a.entrada) if a.entrada else None
    anterior = None
    if a.anterior:
        try:
            ant = carregar_arquivo(a.anterior, MAX_ENVELOPE)
        except ErroJson as e:
            raise Falha(EXIT_CORROMPIDO, f"anterior: {e.codigo}")
        if isinstance(ant, dict) and ant.get("kind") == "review_attempt":
            # envelope: vale o estado recalculado com a entrada histórica dele
            # (sem o anterior do anterior, que o validate não recebe)
            anterior = ant.get("resultado")
            ok_ant = ant.get("estado") == "valido" and isinstance(anterior, dict)
            if ok_ant:
                e2, ok = validar_resultado(anterior, ant.get("entrada"), None, "julgador", conferir_anterior=False)
                ok_ant = ok and not e2
        else:
            anterior = ant
            e2, ok = validar_resultado(anterior, None, None, "coordenacao", conferir_anterior=False)
            ok_ant = ok and not e2
        if not ok_ant:
            print("invalido: ref-reaproveitada o anterior informado não é um resultado válido")
            return EXIT_INVALIDO
    erros, _ = validar_resultado(rr, entrada, anterior, a.fase)
    if erros:
        for c, d in erros.itens:
            print(f"invalido: {c} {d}")
        return EXIT_INVALIDO
    print("valido")
    return EXIT_OK


def cmd_interval(a):
    print(json.dumps(ler_intervalo(a.repo, a.anterior, a.head), ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_classify(a):
    entrada = _ler_entrada(a.entrada)
    envs = carregar_historico(a.historico)
    ant = _ler_envelope_arquivo(a.anterior) if a.anterior else None
    res, codigo = classificar(entrada, envs, a.repo, ant)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if res.get("entrada_incoerente"):
        say(f"entrada-incoerente: {res['entrada_incoerente']}")
    return codigo


def cmd_gate(a):
    env = _ler_envelope_arquivo(a.resultado)
    entrada = _ler_entrada(a.entrada)
    envs = carregar_historico(a.historico)
    print(json.dumps(avaliar_gate(env, entrada, envs, a.repo), ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_render(a):
    try:
        obj = carregar_arquivo(a.arquivo, MAX_ENVELOPE)
    except ErroJson as e:
        raise Falha(EXIT_INVALIDO, f"{e.codigo} {e.detalhe}")
    if obj.get("kind") == "review_attempt":
        obj = _ler_envelope_arquivo(a.arquivo)
    else:
        erros, ok = validar_resultado(obj, None, None, "coordenacao")
        if not ok:
            raise Falha(EXIT_INVALIDO, f"resultado fora do esquema: {erros.codigos()}")
    sys.stdout.write(projetar(obj))
    return EXIT_OK


def cmd_stats(a):
    env = _ler_envelope_arquivo(a.envelope)
    envs = carregar_historico(a.historico) if a.historico else []
    if (a.tokens is None) != (a.fonte_tokens is None):
        raise Falha(EXIT_USO, "--tokens e --fonte-tokens vão juntos")
    print(json.dumps(medir(env, envs, a.inicio, a.fim, a.coleta, a.tokens, a.fonte_tokens),
                     ensure_ascii=False, indent=2))
    return EXIT_OK


def _politica(caminho):
    if not caminho:
        raise Falha(EXIT_NAO_AUTORIZADO, "publicação remota exige --politica")
    try:
        pol = carregar_arquivo(caminho, 64 * 1024)
    except ErroJson as e:
        raise Falha(EXIT_NAO_AUTORIZADO, f"política ilegível: {e.codigo}")
    erros = Erros()
    checar(pol, POLITICA, "politica", erros)
    if erros or pol.get("publicar") is not True or pol.get("visibilidade") != "private":
        raise Falha(EXIT_NAO_AUTORIZADO, "publicação não autorizada: exige publicar: true e visibilidade private")
    return pol


def _historico_store(raiz, a):
    """Lê a série do remoto (com --remoto) ou do registro local."""
    if a.remoto:
        _, _, tip, arquivos = abrir_remoto(raiz, a.remoto)
        return envelopes_da_serie(arquivos, a.issue, a.serie), tip
    return ler_locais(raiz, a.issue, a.serie), None


def _guardar_recusado(raiz, entrada, remoto, real, lacuna):
    """Guarda só o registro mínimo (D12) e sai com 5. Sem identidades seguras,
    ou com lacuna, ou se a escrita falhar, nada é fabricado: o avanço fica
    bloqueado pela continuidade das rodadas até haver registro."""
    res = {"estado": ESTADO_RECUSADO, "motivos": ["segredo"], "registrado": False, "publicado": False}
    rec = registro_recusado(entrada)
    if rec is None:
        res["motivo_nao_registrado"] = "identidades-insuficientes"
    elif lacuna:
        res["motivo_nao_registrado"] = "lacuna"
    else:
        try:
            if remoto:
                pub = publicar(raiz, remoto, rec)
                rec = dict(rec, tentativa=pub["tentativa"])
                res.update({"publicado": True, "tentativa": pub["tentativa"],
                            "idempotente": pub["idempotente"], "commit": pub["commit"]})
            gravado = guardar_local(raiz, rec, destino_local(real))
            res.update({"registrado": True, "tentativa": gravado["tentativa"],
                        "local": f"{destino_local(real)}/{_nome_local(gravado)}"})
        except Falha as f:
            # a mensagem de f não reproduz dado recusado (só identidades e caminhos)
            res["motivo_nao_registrado"] = f"persistencia-{f.codigo}"
    print(json.dumps(res, ensure_ascii=False, indent=2))
    say("a tentativa contém um padrão de segredo; o conteúdo não foi guardado"
        + ("" if res["registrado"] else " e o registro mínimo também não"))
    return EXIT_LIMITE


def cmd_store(a):
    raiz = raiz_custodia(a.custodia)
    if a.acao == "put":
        entrada = _ler_entrada(a.entrada)
        publicar_remoto = bool(a.remoto)
        real = None
        if publicar_remoto:
            real = validar_remoto(a.remoto)
            _politica(a.politica)
        elif a.politica:
            raise Falha(EXIT_USO, "--politica só faz sentido com --remoto")
        try:
            with open(a.bruto, "rb") as f:
                bruto = f.read(MAX_BRUTO + 1)
        except OSError as e:
            raise Falha(EXIT_USO, f"não consegui ler o bruto: {e.strerror}")
        if len(bruto) > MAX_BRUTO:
            raise Falha(EXIT_LIMITE, f"bruto acima de {MAX_BRUTO} bytes; nada foi guardado")
        if publicar_remoto:
            _, _, _, arquivos = abrir_remoto(raiz, a.remoto)
            envs = envelopes_da_serie(arquivos, entrada["issue"], entrada["serie"])
        else:
            envs = ler_locais(raiz, entrada["issue"], entrada["serie"])
        lacuna = lacuna_de_rodadas(envs, entrada["rodada"])
        saida, validos = revalidar_serie(envs)
        try:
            if lacuna:
                # o segredo vem antes: a recusa por confidencialidade mantém a saída 5
                if SEGREDOS.search(bruto.decode("utf-8", "replace")) or procurar_segredo(entrada):
                    raise SegredoEncontrado()
                raise Falha(EXIT_CONFLITO, f"lacuna nas rodadas: {lacuna}; nada foi guardado")
            ant = selecionar_anterior(saida, validos_antes(validos, entrada["rodada"]))
            anterior_rr = ant["resultado"] if ant else None
            env = construir_envelope(bruto, entrada, anterior_rr, a.parcial, publicar_remoto)
        except SegredoEncontrado:
            del bruto
            return _guardar_recusado(raiz, entrada, a.remoto if publicar_remoto else None, real, lacuna)
        guardar_bruto(raiz, env, bruto)
        res = {"estado": env["estado"], "motivos": env["motivos"], "publicado": False}
        if publicar_remoto:
            pub = publicar(raiz, a.remoto, env)
            env = dict(env, tentativa=pub["tentativa"])
            res.update(pub)
            res["publicado"] = True
        gravado = guardar_local(raiz, env, destino_local(real))
        res["tentativa"] = gravado["tentativa"]
        res["local"] = f"{destino_local(real)}/{_nome_local(gravado)}"
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return EXIT_OK
    envs, tip = _historico_store(raiz, a)
    if a.acao == "latest":
        if not envs:
            print(json.dumps({"situacao": "ausente", "tip": tip}, indent=2))
            return EXIT_OK
        saida, validos = revalidar_serie(envs)
        ant = selecionar_anterior(saida, validos)
        if ant is None:
            print(json.dumps({"situacao": "sem-valido", "tip": tip}, indent=2))
            return EXIT_OK
        print(json.dumps({"situacao": "valido", "tip": tip, "rodada": ant["rodada"],
                          "tentativa": ant["tentativa"], "head": ant["head"],
                          "sha256": sha256_hex(canonico(ant))}, ensure_ascii=False, indent=2))
        return EXIT_OK
    if a.acao == "list":
        saida, _ = revalidar_serie(envs)
        print(json.dumps([{"rodada": e["rodada"], "tentativa": e["tentativa"], "head": e["head"],
                           "estado_gravado": e["estado"], "estado": est}
                          for e, est, _ in saida], ensure_ascii=False, indent=2))
        return EXIT_OK
    if a.acao == "get":
        fd = _abrir_dir_seguro(os.path.dirname(os.path.abspath(a.destino)) or "/",
                               [os.path.basename(os.path.abspath(a.destino))])
        try:
            for e in envs:
                escrever_exclusivo(fd, _nome_local(e), canonico(e))
        finally:
            os.close(fd)
        print(json.dumps({"exportados": len(envs), "tip": tip}, indent=2))
        return EXIT_OK
    return EXIT_USO


def main(argv=None):
    p = argparse.ArgumentParser(prog="review-result.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate")
    v.add_argument("resultado")
    v.add_argument("--entrada")
    v.add_argument("--anterior")
    v.add_argument("--fase", choices=("julgador", "coordenacao"), default="julgador")
    i = sub.add_parser("interval")
    i.add_argument("--anterior", required=True)
    i.add_argument("--head", required=True)
    i.add_argument("--repo", default=".")
    c = sub.add_parser("classify")
    c.add_argument("--entrada", required=True)
    c.add_argument("--historico", required=True)
    c.add_argument("--anterior")
    c.add_argument("--repo", default=".")
    g = sub.add_parser("gate")
    g.add_argument("--resultado", required=True)
    g.add_argument("--entrada", required=True)
    g.add_argument("--historico", required=True)
    g.add_argument("--repo", default=".")
    r = sub.add_parser("render")
    r.add_argument("arquivo")
    s = sub.add_parser("stats")
    s.add_argument("envelope")
    s.add_argument("--historico")
    s.add_argument("--inicio")
    s.add_argument("--fim")
    s.add_argument("--coleta")
    s.add_argument("--tokens", type=int)
    s.add_argument("--fonte-tokens")
    st = sub.add_parser("store")
    st.add_argument("acao", choices=("put", "get", "latest", "list"))
    st.add_argument("--entrada")
    st.add_argument("--bruto")
    st.add_argument("--parcial", action="store_true")
    st.add_argument("--remoto")
    st.add_argument("--politica")
    st.add_argument("--custodia")
    st.add_argument("--issue", type=int)
    st.add_argument("--serie")
    st.add_argument("--destino")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return EXIT_USO if e.code else EXIT_OK
    if a.cmd == "store":
        if a.acao == "put" and not (a.entrada and a.bruto):
            say("store put exige --entrada e --bruto")
            return EXIT_USO
        if a.acao != "put" and not (a.issue and a.serie):
            say("store latest|get|list exigem --issue e --serie")
            return EXIT_USO
        if a.acao == "get" and not a.destino:
            say("store get exige --destino")
            return EXIT_USO
    funcoes = {"validate": cmd_validate, "interval": cmd_interval, "classify": cmd_classify,
               "gate": cmd_gate, "render": cmd_render, "stats": cmd_stats, "store": cmd_store}
    try:
        return funcoes[a.cmd](a)
    except Falha as e:
        say(e.motivo)
        return e.codigo


if __name__ == "__main__":
    sys.exit(main())
