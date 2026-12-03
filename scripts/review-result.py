#!/usr/bin/env python3
"""Núcleo determinístico do Review Result v1 (SPEC-134, ADR 0024 e ADR 0027).

Valida, classifica, guarda, recupera, projeta e avalia o gate de um Review
Result sem nenhum julgamento de modelo. Só usa a biblioteca padrão.

Subcomandos:
  validate  <resultado> [--entrada <review_input>] [--anterior <envelope>] [--fase julgador|coordenacao] [--repo <worktree>] [--classificacao <saída do classify>]
  interval  --anterior <sha> --head <sha> [--repo <dir>]
  classify  --entrada <review_input> --historico <pasta> [--anterior <envelope>] [--repo <dir>]
  gate      --snapshot <pasta> --custodia <dir> --resultado <envelope> --entrada <review_input> [--repo <dir>]
  gate      --catalogo
  gate      --historico <pasta> --resultado <envelope> --entrada <review_input> [--repo <dir>]  (legado da #134: sempre historico-nao-verificado)
  render    <envelope|resultado> [--politica <arquivo>] [--detalhes]   (projeção sanitizada, D17)
  render    <envelope do snapshot> --snapshot <pasta> --custodia <dir> [--corpo <corpo do PR>]
            (com a reconciliação verificada, D13: `reconciliada: <nonce>, <motivo>`; com --corpo, devolve o corpo
            com o bloco gerado da reconciliação em "## Para a sua revisão" refeito; o resto do corpo fica igual)
  stats     <envelope> [--historico <pasta>] [--inicio <ts>] [--fim <ts>] [--coleta <ts>] [--tokens <n> --fonte-tokens <s>]
  store put     --entrada <review_input> --bruto <arquivo> [--parcial] [--remoto <url> --politica <arquivo>] [--classificacao <saída do classify> --repo <wt>] [--custodia <dir>]
  store latest  --issue <n> --serie <branch> [--remoto <url>] [--custodia <dir>]
  store get     --issue <n> --serie <branch> --destino <pasta> [--remoto <url>] [--custodia <dir>]
  store list    --issue <n> --serie <branch> [--remoto <url>] [--custodia <dir>]
  store snapshot --issue <n> --serie <branch> --saida <pasta> [--remoto <url>] [--custodia <dir>]
  store reserve --entrada <review_input> [--remoto <url>] [--custodia <dir>]
  store reserve --marcar lancada|concluida --issue <n> --serie <branch> --nonce <n> [--bruto <arquivo>]
                [--execucao <saída do extract>] [--entrada <review_input> --classificacao <saída do classify>] [--remoto <url>]
  store reserve --marcar concluida --sem-bruto --issue <n> --serie <branch> --nonce <n> --execucao <saída do extract>
                --artefato <transcrição> --entrada <review_input> --classificacao <saída do classify> [--repo <wt>]   (D43)
  store reserve --retomar --issue <n> --serie <branch> --nonce <n> [--artefato achado|ausente|ambiguo --bruto <arquivo>]
  store put --reserva <nonce> --entrada <review_input> [--bruto <arquivo>]   (a reserva precisa estar concluida)
  store reconcile --issue <n> --serie <branch> --nonce <n> --motivo <texto>   (só o usuário: o hook protect-main.sh a recusa ao agente)
  store destino --issue <n> --serie <branch> [--remoto <url do origin>] [--custodia <dir>]
                (onde a série nasceu; não reserva, não publica e não muda âncora nem registro: ler o origin
                atualiza só o cache de observação dele na custódia, que nunca autoriza nada)
  store destino --fatos <saída da preparação> --politica <politica_publicacao> --issue <n> --serie <branch>
                [--remoto <url do origin>] [--repo <wt>] [--custodia <dir>]   (passo 3: o destino da tentativa)
  store destino --fatos <saída do passo 3> --politica <politica_publicacao> --issue <n> --serie <branch>
                --reserva <nonce> [--remoto <url do origin>] [--repo <wt>] [--custodia <dir>]   (persistência)
                (a saída anterior precisa ser da mesma issue, série, origin e operação, e da fase anterior)

Sem --remoto, o store usa só o registro local da custódia (<git common dir>/fabrica).
Com --remoto, nesta subentrega, só aceita um repositório bare local (file:// ou caminho). A publicação
`https` controlada (D17) existe só como contrato offline (`publicar_https`, com transporte injetado); a
linha de comando a recusa (11).

`store put --classificacao` recalcula o `classify` da tentativa pela mesma função `classificar` do gate
e registra a tentativa incompatível como `julgamento-invalido` (motivo `classificacao`, D22). Sem a opção
o put não confere, e o gate recalcula de qualquer modo.

`store reserve --marcar concluida --entrada --classificacao` custodia a classificação na reserva, com o
SHA-256 da entrada e o contexto das tentativas anteriores (D38); `--execucao` custodia a referência da
evidência de execução (D40). O `put --reserva` usa a classificação custodiada sem novo `classify` (uma
`--classificacao` informada precisa ser igual) e recalcula sobre o contexto fixado. Custódia adulterada,
de outra tentativa ou incompleta, ou contexto anterior alterado: 4; entrada ou referência diferente: 3.

O `inicio` da âncora (D39) separa a série que começou sem histórico (`ausente-comprovado`) da âncora criada
sobre histórico existente; enquanto não for `ausente-comprovado`, o snapshot sai `ok-sem-ancora-previa`.

Os dados entram por arquivo JSON, nunca como texto de argumento (ADR 0008).

Saídas: 0 ok ou valido; 1 invalido; 2 uso; 3 conflito; 4 corrompido;
5 segredo ou limite; 6 erro do git, de rede, de autenticação, de hook ou da
custódia; 7 inacessivel; 8 histórico remoto reescrito; 9 limite-correcoes;
10 ambiguo; 11 publicação não autorizada; 12 pendente (reserva aberta);
13 desatualizado; 14 sem-ancora (D19: o `store snapshot`, o `put`, o `get`, o `latest` e o `list`).
A falha da trava da série sai com 6 e traz a causa em `diagnostico:` na saída de erro (D28).
"""

import argparse
import contextlib
import errno
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata

EXIT_OK, EXIT_INVALIDO, EXIT_USO, EXIT_CONFLITO, EXIT_CORROMPIDO = 0, 1, 2, 3, 4
EXIT_LIMITE, EXIT_GIT, EXIT_INACESSIVEL, EXIT_REESCRITO = 5, 6, 7, 8
EXIT_LIMITE_CORRECOES, EXIT_AMBIGUO, EXIT_NAO_AUTORIZADO = 9, 10, 11
EXIT_PENDENTE, EXIT_DESATUALIZADO, EXIT_SEM_ANCORA = 12, 13, 14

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

    def __init__(self, codigo, motivo, diagnostico=None):
        super().__init__(motivo)
        self.codigo = codigo
        self.motivo = motivo
        # causa separada da falha de custódia (D28): `trava-contencao`, `trava-prazo-esgotado`,
        # `trava-acesso-negado` ou `trava-falha-interna`; None nas demais
        self.diagnostico = diagnostico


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


def ler_bytes(caminho, limite):
    try:
        with open(caminho, "rb") as f:
            dados = f.read(limite + 1)
    except OSError as e:
        raise Falha(EXIT_USO, f"não consegui ler {caminho}: {e.strerror}")
    return dados


def carregar_arquivo(caminho, limite=MAX_OBJETO):
    return carregar_bytes(ler_bytes(caminho, limite), limite)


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
    def lista(item, nulo=False):
        return ("lista", item, nulo)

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
    nulo = regra[-1] if tipo in ("texto", "ident", "sha", "int", "bool", "enum", "obj", "caminho", "lista") else False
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
    opcionais = {"ca": S.ident(r"^CA[1-9][0-9]{0,3}$"), "caso": S.texto(),
                 "observado": S.texto()} if tipo == "ci" else {}
    checar(ev, S.obj(campos, opcionais), onde, erros)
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
SHA256 = S.ident(r"^[0-9a-f]{64}$")
MODALIDADES = ("automatizada", "manual", "leitura", "depois-do-merge")
FONTE_CA = S.obj({"tipo": S.enum("leitura", "observacao", "executar", "adiada"), "sha256": SHA256})
PREPARO = S.obj({"harness": S.enum("claude-code", "opencode", "antigravity"),
                 "fontes_sha256": SHA256,
                 "cas": S.mapa(S.obj({"verificacao": S.enum(*MODALIDADES), "fontes": S.lista(FONTE_CA)}))})
OBSERVACAO_EXECUCAO = S.obj({
    "arvore": S.obj({"head": S.sha(), "serie": S.texto(), "limpa": S.booleano()}),
    "pr_confere": S.booleano(),
    "runtime_observado": PROVENIENCIA, "modelo_configurado": PROVENIENCIA,
    "modelo_observado": PROVENIENCIA, "sintetica": S.booleano(),
}, {"comandos": S.lista(SHA256), "consumo": S.qualquer(), "politica_previa": S.qualquer()})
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
# Ciclo de correções (D14): `id` 1 é o ciclo inicial, sem abertura; os seguintes
# só existem por uma solicitação humana válida, registrada em `abertura`.
CICLO = S.obj({"id": S.inteiro(1, 999),
               "abertura": S.obj({"comentario_id": S.inteiro(1, 2**53), "autor": S.texto(),
                                  "criado_em": S.texto(),
                                  "sha256_corpo": S.ident(r"^[0-9a-f]{64}$")}, nulo=True),
               "fonte": S.enum("inicial", "solicitacao-humana")}, nulo=True)
# Linhas `**Review Result:**` dos comentários `fabrica:revisar` (D12).
PONTEIROS = S.lista(S.obj({"caminho": S.texto(), "sha256": S.ident(r"^[0-9a-f]{64}$")}), nulo=True)
# Aprovação da spec lida da timeline (D16). Cada campo `null` é uma leitura que falhou.
APROVACAO = S.obj({"evento": S.obj({"id": S.inteiro(1, 2**63, nulo=True), "ator": S.texto(),
                                    "criado_em": S.texto()}, nulo=True),
                   "aprovador_permissao": S.enum("admin", "maintain", "write", "triage", "read",
                                                 "none", nulo=True),
                   "pedido": S.obj({"comentario_id": S.inteiro(1, 2**53), "criado_em": S.texto(),
                                    "atualizado_em": S.texto(), "commit": S.sha(nulo=True),
                                    "blob": S.sha(nulo=True)}, nulo=True),
                   "blob_existe": S.booleano(nulo=True),
                   "revogada": S.booleano(nulo=True),
                   "substituida": S.booleano(nulo=True)}, nulo=True)
LABELS_FECHADAS = ("escalonado", "acao-externa", "precisa-info", "spec-aprovada")
# Referência compacta à evidência de execução custodiada (D40 da SPEC-262). Aditiva e
# opcional no esquema: os envelopes antigos continuam legíveis, sem autoridade retroativa.
EVIDENCIA_EXECUCAO = S.obj({"sha256": S.ident(r"^[0-9a-f]{64}$"),
                            "artefato_sha256": S.ident(r"^[0-9a-f]{64}$", nulo=True),
                            "bruto_sha256": S.ident(r"^[0-9a-f]{64}$", nulo=True),
                            "nonce": S.ident(r"^[0-9a-f]{32}$"),
                            "sessao": S.ident(r"^[A-Za-z0-9._:-]{1,128}$", nulo=True),
                            "rodada": S.inteiro(1, 999), "tentativa": S.inteiro(1, 999)},
                           {"entrada_sha256": SHA256}, nulo=True)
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
                        "status": S.texto(nulo=True)}, {"evidencia": EVIDENCIA_EXECUCAO}, nulo=True),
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
     "labels": S.lista(S.texto(), nulo=True),
     "motivo_rodada": S.enum("correcao", "ci-pendente", "base", "repeticao-invalido",
                             "repeticao-teto", "primeira"),
     "politica_publicacao": S.qualquer()},
    # Campos aditivos da 262.1 (D10 da SPEC-262): opcionais no esquema, para os
    # envelopes históricos da #134 continuarem válidos, e exigidos pelo gate.
    # Quem os preenche é a coordenação (262.2); aqui só se descreve o formato.
    {"ciclo": CICLO, "ponteiros_publicados": PONTEIROS, "aprovacao": APROVACAO,
     "nonce": S.ident(r"^[0-9a-f]{32}$", nulo=True),
     "preparo": PREPARO, "entrada_sha256": SHA256,
     "observacao_execucao": OBSERVACAO_EXECUCAO})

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
                                              "tamanho_bruto": S.inteiro(0, 2**40)}, nulo=True)},
    {"coordenacao": S.obj({"validade": VALIDADE_CAMPO, "gate": GATE_CAMPO,
                          "conta_como_correcao": S.booleano(nulo=True), "medicao": MEDICAO,
                          "julgador": RESULTADO[1]["julgador"]})})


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
    labels = ent.get("labels")
    if isinstance(labels, list):
        for i, lb in enumerate(labels):
            if lb not in LABELS_FECHADAS:
                # nenhum código do gate sai do texto da entrada (CA8)
                erros.add("tipo", f"entrada.labels[{i}]: rótulo fora do conjunto fechado")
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


# Campos que a coordenação pode acrescentar ao resultado bruto. Os campos da
# árvore e da spec continuam sujeitos à comparação com a entrada vinculada.
CAMPOS_COORDENACAO = ("validade", "gate", "conta_como_correcao", "medicao")
CAMPOS_COMPLEMENTO = (*CAMPOS_COORDENACAO, "julgador")


def complementar_resultado(bruto, entrada, conta):
    """Materializa só os fatos disponíveis antes do store, a partir do bruto validado."""
    dados = entrada.get("observacao_execucao") or {}
    proveniencia = {"valor": None, "fonte": None}
    julgador = {campo: dados.get(campo, proveniencia)
                for campo in ("runtime_observado", "modelo_configurado", "modelo_observado")}
    julgador["isolamento"] = {"garantia": "regra", "mecanismo": "conferência da árvore"}
    uso = dados.get("consumo") or {}
    medicao = None
    if uso:
        medicao = {"chamadas_julgador": 1, "duracao": dict.fromkeys(("inicio", "fim", "duracao_s", "coleta", "fonte")),
                   "tokens": {"valor": uso.get("total_derivado"), "fonte": uso.get("fonte")}}
    return dict(bruto, validade={"resultado": "valido", "execucao": "succeeded", "motivo": None},
                gate=None, conta_como_correcao=conta, medicao=medicao, julgador=julgador)


def conferir_complemento(bruto, coordenado, entrada, conta, erros):
    """Checa a preservação do julgamento e recalcula os campos da coordenação."""
    esperado = complementar_resultado(bruto, entrada, conta)
    for campo in sorted(set(esperado) | set(coordenado)):
        if campo not in esperado or campo not in coordenado or canonico(esperado[campo]) != canonico(coordenado[campo]):
            codigo = "coordenacao-divergente" if campo in CAMPOS_COMPLEMENTO else "julgamento-alterado"
            erros.add(codigo, f"resultado.{campo}")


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


def validar_coerencia(rr, entrada, anterior_rr, fase, erros, conferir_anterior=True, repo=None):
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
        for campo in CAMPOS_COORDENACAO:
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
        _validar_contra_entrada(rr, entrada, erros, repo)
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


MARCADORES_MODALIDADE = {
    "leitura": r"leitura",
    "manual": r"(?:verificaç(?:ão|ao) )?manual",
    "automatizada": (r"automatizad[ao]|unitári[ao]|unitari[ao]|e2e|integração|integracao|"
                     r"ponta a ponta|testes?|cli|regressão|regressao"),
    "depois-do-merge": r"depois(?: do |-do-)merge",
}


def _modalidade_da_celula(celula):
    tipo = re.sub(r"[*`_]", "", celula).strip().casefold()
    adiamento = MARCADORES_MODALIDADE["depois-do-merge"]
    if re.match(rf"^{adiamento}\s*[—–:]\s*\S", tipo):
        return "depois-do-merge"
    partes = re.split(r"\s*(?::|[—–])\s*", tipo, maxsplit=1)
    rotulo = partes[0]
    if len(partes) == 2 and re.match(r"^leitura\b", rotulo):
        # Uma descrição depois de "leitura" ainda pode anunciar outra modalidade.
        rotulo += " (" + partes[1]

    padroes = "|".join(MARCADORES_MODALIDADE.values())
    rotulo = re.sub(rf"^({padroes})/", r"\1 / ", rotulo)
    segmentos = re.split(r"\s*([,;+&(]|(?<=\s)/|/(?=\s)|\b(?:e/ou|ou|e|com|também)\b)\s*", rotulo)
    modos = set()
    rotulo_simples = any(re.fullmatch(padrao, segmentos[0]) for padrao in MARCADORES_MODALIDADE.values())
    for i in range(0, len(segmentos), 2):
        segmento = segmentos[i]
        achou = False
        while marcadores := [(modo, m.end()) for modo, padrao in MARCADORES_MODALIDADE.items()
                              if (m := re.match(rf"^(?:{padrao})\b", segmento))]:
            achou = True
            modos.update(modo for modo, _ in marcadores)
            segmento = segmento[max(fim for _, fim in marcadores):].lstrip()
        separador = segmentos[i - 1] if i else None
        if not achou and (separador is None or rotulo_simples and separador in {"e/ou", "ou", "+", "&"}
                          or modos == {"leitura"} and separador in {"e/ou", "ou", "e", "com", "também", "/", "+", "&", ";", ","}):
            return None
    if len(modos) != 1 or "depois-do-merge" in modos:
        return None
    return next(iter(modos))


def modalidades_da_spec(texto):
    """Lê as linhas normativas, excluindo blocos de código e subseções de exemplos."""
    cas = {}
    em_cas = exemplo = False
    cerca = None
    largura = 3
    for linha in texto.splitlines():
        bloco = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", linha)
        if cerca:
            if bloco and bloco[1].startswith(cerca) and not bloco[2].strip():
                cerca = None
            continue
        if bloco:
            cerca = bloco[1]
            continue
        titulo = re.match(r"^ {0,3}(#{1,6})[ \t]+(.+)", linha)
        if titulo:
            nivel, nome = len(titulo[1]), titulo[2].casefold()
            if nivel <= 2:
                if em_cas:
                    break
                em_cas = nivel == 2 and bool(re.match(r"^crit[eé]rios de aceite\b", nome))
                exemplo = False
            elif nivel == 3 and em_cas:
                exemplo = bool(re.match(r"^exemplos?\b", nome))
            continue
        if not em_cas or exemplo:
            continue
        if not re.match(r"^ {0,3}\|", linha):
            continue
        colunas = re.split(r"(?<!\\)\|", linha.strip().strip("|"))
        ca = colunas[0].strip()
        if ca.casefold() in ("id", "ca", "#", "nº") and colunas[-1].strip().casefold() in ("verificação", "verificacao"):
            largura = len(colunas)
        if not re.fullmatch(r"CA[1-9][0-9]{0,3}", ca):
            continue
        modo = _modalidade_da_celula(colunas[-1]) if len(colunas) == largura >= 3 else None
        cas[ca] = None if ca in cas else modo
    return cas


def modalidades_normativas(entrada, repo):
    """Lê o blob aprovado através do caminho do candidato, com o objeto fixado."""
    spec = entrada["spec"]
    if spec.get("tipo") != "completa" or not spec.get("blob") or not spec.get("caminho"):
        return {}
    atual = git(["rev-parse", "--verify", f"{entrada['head']}:{spec['caminho']}"],
               cwd=repo, ok=(0, 128))
    if atual.returncode or atual.stdout.decode().strip() != spec["blob"]:
        return {}
    if (entrada.get("spec_aprovada") or {}).get("blob") != spec["blob"]:
        return {}
    dados = git(["cat-file", "blob", spec["blob"]], cwd=repo).stdout
    if len(dados) > MAX_OBJETO:
        return {}
    try:
        return modalidades_da_spec(dados.decode("utf-8"))
    except UnicodeDecodeError:
        return {}


def conferir_modalidades(entrada, repo):
    modos = modalidades_normativas(entrada, repo)
    plano = entrada["preparo"]["cas"]
    if (not modos or None in modos.values() or set(modos) != set(entrada["cas_esperados"])
            or set(modos) != set(plano)
            or any(item["verificacao"] != modos[ca] or not item["fontes"] for ca, item in plano.items())):
        raise Falha(EXIT_CONFLITO, "modalidade-normativa: preparo diverge da spec aprovada")


def comando_sha256(comando):
    return sha256_hex(comando.encode("utf-8"))


def blob_regular(repo, head, caminho):
    if not isinstance(caminho, str) or not re.fullmatch(r"[A-Za-z0-9._/-]+", caminho):
        return None
    if any(parte in ("", ".", "..") for parte in caminho.split("/")):
        return None
    proc = git(["ls-tree", "-z", head, "--", caminho], cwd=repo, ok=(0, 128))
    linha = re.fullmatch(rb"100(?:644|755) blob ([0-9a-f]+)\t" + re.escape(caminho.encode()) + rb"\x00", proc.stdout)
    return linha[1].decode() if linha else None


def leitura_com_referencia(ev, repo=None, head=None):
    local, trecho = ev.get("local", ""), ev.get("trecho", "")
    ref = re.fullmatch(r"([^:\r\n]+):([1-9][0-9]{0,8})(?:-([1-9][0-9]{0,8}))?", local)
    if not ref or not trecho.strip() or int(ref[2]) > int(ref[3] or ref[2]):
        return False
    if repo is None:
        return True
    blob = blob_regular(repo, head, ref[1])
    if blob is None or int(git(["cat-file", "-s", blob], cwd=repo).stdout) > MAX_BRUTO:
        return False
    conteudo = git(["cat-file", "blob", blob], cwd=repo).stdout
    linhas = conteudo.count(b"\n") + bool(conteudo and not conteudo.endswith(b"\n"))
    return b"\x00" not in conteudo and int(ref[3] or ref[2]) <= linhas


def evidencia_do_ca(ev, ca, entrada, repo=None):
    if ev["reaproveitada_de"] is not None or ev["head"] != entrada["head"]:
        return False
    if ev["tipo"] == "leitura":
        return ca["verificacao"] == "leitura" and leitura_com_referencia(ev, repo, entrada["head"])
    if ca["verificacao"] not in ("automatizada", "manual"):
        return False
    if ev["tipo"] == "usuario":
        return ev["produzida_por"] == "usuario" and bool(ev["comando"].strip() and ev["saida"].strip())
    if ev["tipo"] == "comando":
        return (ev["exit_code"] == 0 and ev["assinatura_ambiente"] is None
                and bool(ev["comando"].strip() and ev["resumo"].strip()))
    if ev["tipo"] == "ci":
        return (ev["head_sha"] == entrada["head"] and ev["conclusao"] == "success"
                and ev.get("ca") == ca["id"] and bool(ev.get("caso", "").strip() and ev.get("observado", "").strip())
                and any(run["head_sha"] == entrada["head"] and run["run_url"] == ev["run_url"]
                        and run["status"] == "completed" and run["conclusao"] == "success"
                        for run in (entrada.get("ci") or {}).get("runs", [])))
    return False


def _fonte_do_ca(ev, fontes, entrada):
    tipo = ev["tipo"]
    comandos = (entrada.get("observacao_execucao") or {}).get("comandos", [])
    for fonte in fontes:
        if fonte["tipo"] == "observacao" and fonte["sha256"] == sha_objeto(ev):
            return True
        if fonte["tipo"] == "leitura" and tipo == "leitura":
            if fonte["sha256"] == sha_objeto(_arquivo_do_local(ev["local"])):
                return True
        if fonte["tipo"] == "executar" and tipo == "comando":
            sha = comando_sha256(ev["comando"])
            if fonte["sha256"] == sha and sha in comandos:
                return True
    return False


def _ambiente_da_evidencia(ev, ambientes, entrada):
    if ev["tipo"] == "ci":
        amb = ambientes.get(ev["ambiente"], {})
        return amb.get("executor") == "ci" and amb.get("run_url") == ev["run_url"]
    if ev["tipo"] == "comando":
        atual, amb = entrada["ambiente_atual"], ambientes.get(ev["ambiente"], {})
        return all(amb.get(campo) == atual[campo] for campo in ("executor", "isolamento"))
    return True


def validar_cas_formais(rr, entrada, erros, repo=None):
    plano = entrada["preparo"]["cas"]
    if rr["modo"] != "completa" or any(e["reaproveitada_de"] is not None for e in rr["evidencias"]):
        erros.add("classificacao", "o fluxo formal exige rodada completa com evidência atual")
    if not plano or set(plano) != set(entrada["cas_esperados"]):
        erros.add("modalidade-normativa", "mapa de CAs incompleto")
    evidencias = {ev["id"]: ev for ev in rr["evidencias"]}
    ambientes = {amb["id"]: amb for amb in rr["ambientes"]}
    for ca in rr["cas"]:
        cid = ca["id"]
        esperado = plano.get(cid)
        if esperado is None or esperado["verificacao"] != ca["verificacao"]:
            erros.add("modalidade-normativa", cid)
            continue
        if ca["estado"] == "depois-do-merge" and ca["verificacao"] != "depois-do-merge":
            erros.add("ca-incoerente", f"{cid} adiado sem previsão normativa")
        if ca["estado"] == "depois-do-merge-injustificado" and not any(
                ach["estado"] == "aberto" and ach["severidade"] in ("bloqueante", "importante")
                and cid in ach["afeta"] for ach in rr["achados"]):
            erros.add("ca-incoerente", f"{cid} adiado injustificadamente sem achado")
        if ca["estado"] == "atendido":
            citadas = (evidencias[e] for e in ca["evidencias"] if e in evidencias)
            if not any(evidencia_do_ca(ev, ca, entrada, repo) and _fonte_do_ca(ev, esperado["fontes"], entrada)
                       and _ambiente_da_evidencia(ev, ambientes, entrada) for ev in citadas):
                erros.add("evidencia-insuficiente", f"{cid}: prova atual e vinculada à fonte")


def _validar_contra_entrada(rr, ent, erros, repo=None):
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
    if ent.get("preparo"):
        if repo is not None:
            try:
                conferir_modalidades(ent, repo)
            except Falha:
                erros.add("modalidade-normativa", "preparo diverge da spec aprovada")
        validar_cas_formais(rr, ent, erros, repo)
        obs = ent.get("observacao_execucao") or {}
        if obs.get("arvore") != {"head": ent["head"], "serie": ent["serie"], "limpa": True}:
            erros.add("arvore-divergente", "observação após a execução")
        if obs.get("pr_confere") is not True:
            erros.add("pr-divergente", "identidade observada depois da execução")
        ev = (ent.get("execucao") or {}).get("evidencia") or {}
        if not ent.get("entrada_sha256") or ev.get("entrada_sha256") != ent["entrada_sha256"]:
            erros.add("entrada-divergente", "execução sem vínculo à entrada entregue")
    if not execucao_confirmada(ent):
        erros.add("execucao", "identidade da execução ausente ou status diferente de succeeded")


def execucao_confirmada(ent):
    ex = ent.get("execucao") if isinstance(ent, dict) else None
    return bool(ex and ex.get("fonte") and ex.get("id") and ex.get("status") == "succeeded")


RE_SESSAO = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def referencia_evidencia(ext, reserva):
    """Referência compacta da evidência de execução (D40), ou None. `ext` é a saída do
    `review-execution.py extract` e `reserva`, a reserva da tentativa: a referência só existe
    com o `nonce` do arquivo igual ao da reserva. O `sha256` é calculado aqui, sobre o arquivo
    canônico lido, e não declarado pelo produtor. Uma única implementação, usada pelo `build`
    e pela custódia da reserva."""
    if not isinstance(ext, dict) or not isinstance(reserva, dict) or ext.get("kind") != "review_execucao" \
            or not RE_NONCE.match(str(ext.get("nonce") or "")) or ext.get("nonce") != reserva.get("nonce"):
        return None
    try:
        sha = sha256_hex(canonico(ext))
    except (TypeError, ValueError):
        return None
    dims = ext.get("dimensoes") if isinstance(ext.get("dimensoes"), dict) else {}

    def valor(nome):
        d = dims.get(nome)
        return d.get("valor") if isinstance(d, dict) else None

    cust = valor("custodia") if isinstance(valor("custodia"), dict) else {}
    hexa = lambda v: v if isinstance(v, str) and RE_HEX64.match(v) else None
    sessao = valor("sessao")
    ref = {"sha256": sha, "artefato_sha256": hexa(cust.get("sha256_transcricao")),
            "bruto_sha256": hexa(cust.get("sha256_bruto")), "nonce": reserva["nonce"],
            "sessao": sessao if isinstance(sessao, str) and RE_SESSAO.match(sessao) else None,
            "rodada": reserva["rodada"], "tentativa": reserva["tentativa"]}
    if hexa(ext.get("entrada_sha256")):
        ref["entrada_sha256"] = ext["entrada_sha256"]
    return ref


def evidencia_completa(ev, entrada):
    """A referência existe, sem campo nulo, e é coerente com o review_input (nonce, rodada e
    tentativa). É o que o `decide` exige para autorizar a concordância (D40)."""
    if not isinstance(ev, dict) or not isinstance(entrada, dict):
        return False
    erros = Erros()
    checar(ev, EVIDENCIA_EXECUCAO, "evidencia", erros)
    if erros or any(ev.get(k) is None for k in ("artefato_sha256", "bruto_sha256", "sessao")):
        return False
    return (ev["nonce"] == entrada.get("nonce") and ev["rodada"] == entrada.get("rodada")
            and ev["tentativa"] == entrada.get("tentativa")
            and (not entrada.get("preparo") or ev.get("entrada_sha256") == entrada.get("entrada_sha256")))


def evidencia_vinculada(env, entrada, hist_e):
    """Conferência da referência de D40 pelo gate, quando ela aparece na entrada atual ou na
    julgada: completa, coerente com a entrada e ligada ao envelope (bruto, rodada e
    tentativa). A referência é obrigatória quando há preparo formal."""
    ev = ((entrada or {}).get("execucao") or {}).get("evidencia")
    ev_hist = ((hist_e or {}).get("execucao") or {}).get("evidencia")
    if ev is None and ev_hist is None:
        return not ((entrada or {}).get("preparo") or (hist_e or {}).get("preparo"))
    return (evidencia_completa(ev, entrada) and evidencia_completa(ev_hist, hist_e) and ev == ev_hist
            and ev["bruto_sha256"] == env.get("sha256_bruto")
            and (ev["rodada"], ev["tentativa"]) == (env.get("rodada"), env.get("tentativa")))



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


def validar_resultado(rr, entrada=None, anterior_rr=None, fase="julgador", conferir_anterior=True, repo=None):
    erros = Erros()
    checar_esquema_resultado(rr, erros)
    if erros:
        return erros, False
    validar_coerencia(rr, entrada, anterior_rr, fase, erros, conferir_anterior, repo)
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


def julgamento_custodiado_confere(env, bruto):
    """Confere o julgamento armazenado com a projeção permitida do bruto local."""
    if bruto is None or sha256_hex(bruto) != env.get("sha256_bruto"):
        return False
    try:
        julgado = carregar_bytes(bruto, MAX_OBJETO)
    except ErroJson:
        return False
    erros = Erros()
    checar_esquema_resultado(julgado, erros)
    if erros or procurar_segredo(julgado):
        return False
    entrada = env["entrada"]
    remover_integridade_sensivel(julgado, "/resultado", [], declaradas_nao_sensiveis(entrada))
    repo = entrada["projeto"]["repo"]
    restritos = _restritos_de_seguranca(julgado)
    projecao = env["resultado"]
    return (projecao == sanitizar(julgado, repo, "/resultado", [])
            or projecao == sanitizar(julgado, repo, "/resultado", [], restritos))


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


def construir_envelope(bruto, entrada, anterior_rr, parcial, publicar, classificacao=None, sem_bruto=None, repo=None):
    # o segredo é procurado antes de qualquer redação, no bruto e na entrada
    if SEGREDOS.search(bruto.decode("utf-8", "replace")) or procurar_segredo(entrada):
        raise SegredoEncontrado()
    motivos, estado, resultado = [], None, None
    if sem_bruto is not None:
        # D43: o bruto que chega é a sequência vazia (JSON inválido): `malformado` do ADR 0027,
        # com o motivo que separa a falha da extração do JSON inválido escrito pelo julgador
        if bruto:
            raise Falha(EXIT_CONFLITO, "tentativa sem bruto (D43) com bruto não vazio")
        estado, motivos = "malformado", [MOTIVO_SEM_BRUTO, sem_bruto]
    elif parcial:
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
                erros, estrutural = validar_resultado(rr, entrada, anterior_rr, "julgador", repo=repo)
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
    if entrada.get("preparo") and estado == "valido":
        conta = (classificacao or {}).get("arquivo", {}).get("conta_como_correcao")
        coordenado = complementar_resultado(resultado, entrada, conta)
        erros = Erros()
        checar_esquema_resultado(coordenado, erros)
        conferir_complemento(resultado, coordenado, entrada, conta, erros)
        if erros:
            raise Falha(EXIT_LIMITE, "complementação fora do contrato")
        env["coordenacao"] = {k: coordenado[k] for k in CAMPOS_COMPLEMENTO}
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
        # D22: a evidência tem de ser coerente com o `classify` recalculado aqui, pela mesma função
        # `classificar` do gate. Incompatível: `julgamento-invalido` com o motivo `classificacao`;
        # a identidade e a continuidade ficam, e o gate recalcula de novo.
        if classificacao is not None and divergencia_de_classificacao(env, entrada, classificacao):
            env["estado"], env["motivos"] = "julgamento-invalido", [MOTIVO_CLASSIFICACAO]
            env.pop("coordenacao", None)
    if len(canonico(env)) > MAX_ENVELOPE:
        raise Falha(EXIT_LIMITE, "envelope acima do limite")
    return env


MOTIVO_CLASSIFICACAO = "classificacao"
MOTIVO_SEM_BRUTO = "execucao-sem-bruto"


def divergencia_de_classificacao(env, entrada, classificacao):
    """Motivo da incompatibilidade com o `classify` (D22, CA7), ou None. `classificacao` é
    `{"arquivo": <saída do classify fornecida>, "historico": [envelopes antes da tentativa],
    "repo": <worktree>}`. O `classify` é recalculado aqui com a entrada histórica e o histórico
    daquele momento; o arquivo só vale se for igual ao recalculado, e a decisão usa o recalculado."""
    recalc, _ = classificar(entrada, classificacao["historico"], classificacao["repo"])
    dado = classificacao["arquivo"]
    if not isinstance(dado, dict) or canonico(json.loads(json.dumps(recalc))) != canonico(dado):
        return "o arquivo não corresponde ao classify recalculado desta tentativa"
    # como no gate: a mesma função, sobre a entrada já sanitizada do envelope
    recalc_env, _ = classificar(env["entrada"], classificacao["historico"], classificacao["repo"])
    if recalc_env.get("entrada_incoerente") or recalc_env.get("modo") == "bloqueado":
        return None  # o gate decide (entrada-incoerente e o orçamento)
    if conferir_classificacao(env["resultado"], recalc_env):
        return "a evidência é incompatível com o classify"
    return None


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
    if env["estado"] == "julgamento-invalido" and MOTIVO_CLASSIFICACAO in env["motivos"]:
        # D22: o `put` registrou a incompatibilidade com o `classify`. O valor gravado só restringe:
        # a tentativa nunca volta a valer, nem como anterior válido (o gate ainda recalcula)
        return "julgamento-invalido", list(env["motivos"])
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
    _conferir_serie(envs)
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
CATALOGO_VERSAO = 1
CATALOGO_GRUPOS = (
    ("resultado-e-execucao", ("resultado-invalido", "execucao-nao-confirmada", "veredito", "modo-nao-suportado")),
    ("rodada-e-historico", ("rodada", "tentativa", "rodada-superada", "tentativa-superada",
                            "tentativa-pendente", "resultado-nao-registrado", "historico-nao-verificado",
                            "historico-inacessivel", "historico-corrompido", "historico-reescrito",
                            "historico-ambiguo", "historico-lacuna", "historico-desatualizado",
                            "historico-sem-ancora")),
    ("identidade", ("projeto", "issue", "serie", "pr", "head", "base")),
    ("spec", ("spec-nao-aprovada", "spec-indeterminada", "spec-diverge", "cas-incompletos")),
    ("evidencia", ("evidencia-incompativel",)),
    ("ci", ("ci-ausente", "ci-pendente", "ci-vermelho", "ci-outro-head", "ci-indeterminado",
            "sem-ci-sem-verificacao")),
    ("base", ("base-sobreposicao", "base-conflito")),
    ("fluxo", ("piso", "dod", "pedido-pendente", "escalonado", "acao-externa", "precisa-info",
               "limite-correcoes", "entrada-incoerente")),
)
# Campos da entrada que não mudam entre o julgamento e o gate (o resto da
# observação é fresca: base.sha, base.drift, ci, verificacoes_usuario,
# pedidos_pendentes, labels, politica_publicacao e ponteiros_publicados).
CAMPOS_DIVERGENTES = ("cas_esperados", "execucao", "arvore", "ambiente_atual", "dod_blob",
                      "motivo_rodada", "ciclo")
CAMPOS_INCOMPLETOS = ("base.drift", "pedidos_pendentes", "ciclo", "labels")
CATALOGO_CODIGOS = frozenset(
    [c for _, cs in CATALOGO_GRUPOS for c in cs]
    + [f"entrada-divergente:{c}" for c in CAMPOS_DIVERGENTES]
    + [f"entrada-incompleta:{c}" for c in CAMPOS_INCOMPLETOS])
IMPLICACOES = (("rodada", ("resultado-invalido",)),
               ("resultado-nao-registrado", ("resultado-invalido",)),
               ("historico-*", ("resultado-invalido",)))
# Códigos de bloqueio fora do catálogo que a composição descartou (só os testes leem)
FORA_DO_CATALOGO = []


def catalogo():
    return {"versao": CATALOGO_VERSAO,
            "grupos": [{"grupo": g, "codigos": list(cs)} for g, cs in CATALOGO_GRUPOS],
            "parametrizados": {"entrada-divergente": list(CAMPOS_DIVERGENTES),
                               "entrada-incompleta": list(CAMPOS_INCOMPLETOS)},
            "implicacoes": [{"codigo": c, "implica": list(i)} for c, i in IMPLICACOES]}


def compor_bloqueios(codigos):
    """Composição final: implicações fixas e fechamento no catálogo. Um código
    fora do catálogo nunca sai (falha fechada: vira resultado-invalido)."""
    saida = set()
    for c in codigos:
        if c in CATALOGO_CODIGOS:
            saida.add(c)
        else:
            FORA_DO_CATALOGO.append(c)
            saida.add("resultado-invalido")
    if any(c.startswith("historico-") or c in ("rodada", "resultado-nao-registrado") for c in saida):
        saida.add("resultado-invalido")
    return sorted(saida)


def _sha_env(env):
    return sha256_hex(canonico(env))


def _chave(env):
    return (env["rodada"], env["tentativa"])


def _entrada_comparavel(entrada, hist_e):
    """A entrada atual passada pela mesma sanitização do envelope, para comparar
    com a `entrada` gravada nele."""
    ent = json.loads(json.dumps(entrada))
    remover_integridade_sensivel(ent, "", [], declaradas_nao_sensiveis(hist_e))
    return sanitizar(ent, hist_e.get("projeto", {}).get("repo") or entrada["projeto"]["repo"], "", [])


def _ciclo_de(env):
    ent = env.get("entrada") if isinstance(env, dict) else None
    ciclo = ent.get("ciclo") if isinstance(ent, dict) else None
    if isinstance(ciclo, dict) and isinstance(ciclo.get("id"), int):
        return ciclo
    return {"id": 1, "abertura": None, "fonte": "inicial"}


def _ciclo_incoerente(ciclo, anteriores):
    """Motivo da incoerência do ciclo declarado contra o histórico (D14), ou None.
    O gate confere a forma e a coerência com o histórico: só a coordenação
    (262.2) tem como provar a solicitação humana."""
    if ciclo["fonte"] == "inicial" and (ciclo["id"] != 1 or ciclo["abertura"] is not None):
        return "ciclo inicial com id diferente de 1 ou com abertura"
    if ciclo["fonte"] == "solicitacao-humana" and (ciclo["id"] < 2 or ciclo["abertura"] is None):
        return "ciclo aberto sem solicitação válida registrada"
    ciclos = [_ciclo_de(e) for e in anteriores]
    ids = [c["id"] for c in ciclos]
    if ids != sorted(ids):
        return "o histórico tem ciclo que diminui"
    maior = ids[-1] if ids else 1
    if not ids and ciclo["id"] != 1:
        return "ciclo sem correspondência no histórico vazio"
    if ciclo["id"] < maior:
        return "o ciclo diminuiu"
    if ciclo["id"] > maior + 1:
        return "o ciclo pula números"
    usados = [c["abertura"] for c in ciclos if c["abertura"]]
    if ciclo["id"] == maior:
        atual = next((c["abertura"] for c in ciclos if c["id"] == maior), None) if ids else None
        if ids and atual != ciclo["abertura"]:
            return "a abertura do ciclo difere da registrada no histórico"
    else:
        ab = ciclo["abertura"]
        if ab is None:
            return "ciclo novo sem solicitação registrada"
        if any(u["comentario_id"] == ab["comentario_id"] or u["sha256_corpo"] == ab["sha256_corpo"]
               for u in usados):
            return "solicitação já usada por outro ciclo ou com corpo repetido"
    return None


def contar_correcoes_ciclos(repo, saida, entrada):
    """Transições de head entre todas as tentativas (D1 da SPEC-134), por ciclo
    (D14 da SPEC-262): cada transição pertence ao ciclo da primeira tentativa
    do head novo. Devolve (total, por_ciclo, atual, nao_demonstradas)."""
    heads = []
    for env, _, _ in saida:
        if not heads or heads[-1][0] != env["head"]:
            heads.append((env["head"], _ciclo_de(env)["id"]))
    total, nao_dem, por_ciclo = 0, 0, {}
    for (a, _), (b, cid) in zip(heads, heads[1:]):
        conta, _, dem = fatos_da_transicao(repo, a, b, entrada["base"]["sha"])
        total += int(conta)
        por_ciclo[cid] = por_ciclo.get(cid, 0) + int(conta)
        nao_dem += int(not dem)
    atual = None
    if heads:
        atual = fatos_da_transicao(repo, heads[-1][0], entrada["head"], entrada["base"]["sha"])
    return total, por_ciclo, atual, nao_dem


def contar_correcoes(repo, saida, entrada):
    """Conta as transições de head entre todas as tentativas guardadas, em
    qualquer estado, e a transição para o head atual (D1)."""
    total, _, atual, nao_dem = contar_correcoes_ciclos(repo, saida, entrada)
    return total, atual, nao_dem


def _expectativa_da_classificacao(rr, classif):
    """Listas de evidências invalidadas e não reutilizadas que o `classify`
    exige do resultado, dado o modo dele. Ignora as evidências de tentativas
    inválidas (informativas)."""
    inval, naoreut = {}, {}
    for ev in classif.get("evidencias") or []:
        classe = ev.get("classe")
        if classe == "de-resultado-invalido":
            continue
        if classe == "invalidada":
            inval[ev["id"]] = sorted(set(ev.get("regras") or []), key=lambda r: int(r[1:]))
        elif classe == "reutilizavel":
            if rr.get("modo") == "completa":
                naoreut[ev["id"]] = "rodada-completa"
        else:
            naoreut[ev["id"]] = ev.get("motivo")
    return inval, naoreut


def conferir_classificacao(rr, classif):
    """Confere a evidência do resultado contra a saída do `classify` (CA7).
    Devolve a lista de divergências; vazia quando coerente."""
    if not isinstance(classif, dict) or not isinstance(classif.get("evidencias"), list):
        return ["a classificação não é a saída do classify"]
    div = []
    inval, naoreut = _expectativa_da_classificacao(rr, classif)
    atuais = {i["id"]: sorted(set(i["regras"]), key=lambda r: int(r[1:])) for i in rr["evidencias_invalidadas"]}
    if atuais != inval:
        div.append("evidencias_invalidadas diferem das invalidadas pelo classify")
    atuais_n = {i["id"]: i["motivo"] for i in rr["evidencias_nao_reutilizadas"]}
    if atuais_n != naoreut:
        div.append("evidencias_nao_reutilizadas diferem das do classify")
    if rr["modo"] == "completa" and any(e.get("reaproveitada_de") is not None for e in rr["evidencias"]):
        div.append("evidência reaproveitada numa rodada completa")
    proibidas = set(inval) | set(naoreut)
    citadas = set()
    for c in rr["cas"]:
        citadas |= set(c["evidencias"])
    for d in rr["dod"]:
        citadas |= set(d["evidencias"])
    for a in rr["achados"]:
        citadas |= set(a["evidencias"])
        for h in a["historico"]:
            if h["rodada"] == rr["rodada"]:
                citadas |= set(h.get("evidencias") or [])
    if citadas & proibidas:
        div.append("prova atual cita evidência anterior invalidada ou não reutilizável")
    return div


def _historico_antes(serie_envs, env):
    return [e for e in serie_envs if _chave(e) < _chave(env)]


def _codigos_classificacao(env, serie_envs, repo):
    """Recalcula o `classify` da tentativa (entrada histórica e o histórico
    anterior a ela; é o mesmo `classificar` do store, sem segunda
    implementação) e devolve os códigos do gate."""
    cod = set()
    try:
        classif, _ = classificar(env["entrada"], _historico_antes(serie_envs, env), repo)
    except Falha as f:
        if f.codigo == EXIT_AMBIGUO:
            cod.add("historico-ambiguo")
        elif f.codigo == EXIT_CONFLITO:
            cod.add("historico-lacuna")
        else:
            cod.add("resultado-invalido")
        return cod
    if env["entrada"].get("preparo"):
        esperado = complementar_resultado(env["resultado"], env["entrada"], classif.get("conta_como_correcao"))
        campos = {k: esperado[k] for k in CAMPOS_COMPLEMENTO}
        if canonico(env.get("coordenacao")) != canonico(campos):
            cod.add("resultado-invalido")
    if classif.get("entrada_incoerente"):
        cod.add("entrada-incoerente")
        return cod
    if classif.get("modo") == "bloqueado":
        # a rodada julgada seria a terceira correção do ciclo: o orçamento do gate decide
        return cod
    if conferir_classificacao(env["resultado"], classif):
        cod.add("evidencia-incompativel")
    return cod


RE_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
PERMISSOES_APROVADOR = ("admin", "maintain", "write")


def _codigos_spec(rr, entrada, hist_e, labels):
    """Aprovação normativa (D16), só a avaliação determinística. A label nunca
    basta, a branch candidata nunca é fonte, e registro insuficiente bloqueia.
    A permissão de escrita só diz que o login pode escrever; não prova que ele
    seja uma pessoa."""
    aprovada = entrada["spec_aprovada"]
    if aprovada is None or not aprovada.get("fonte"):
        return {"spec-indeterminada"}
    ap = entrada.get("aprovacao")
    spec_julgada = rr["spec"] if rr is not None else (hist_e or {}).get("spec")
    spec_atual = dict(entrada["spec"])
    spec_atual.pop("aprovada", None)
    diverge = False
    if isinstance(spec_julgada, dict):
        julg = dict(spec_julgada)
        julg.pop("aprovada", None)
        if _identidade_spec(julg) != _identidade_spec(spec_atual):
            diverge = True
        if rr is not None and not _aprovada_confere(rr["spec"], aprovada):
            diverge = True
    if not _aprovada_confere(spec_atual, aprovada):
        diverge = True
    # D16: cada conferência que falha por falta de registro dá spec-indeterminada
    if not isinstance(ap, dict):
        return {"spec-indeterminada"} | ({"spec-diverge"} if diverge else set())
    ev, ped = ap.get("evento"), ap.get("pedido")
    indet = False
    if not isinstance(ev, dict) or not RE_TS.match(ev.get("criado_em") or "") or not ev.get("ator"):
        indet = True
    if ap.get("aprovador_permissao") not in PERMISSOES_APROVADOR:
        indet = True
    if not isinstance(ped, dict) or not RE_TS.match(ped.get("criado_em") or "") \
            or not RE_TS.match(ped.get("atualizado_em") or ""):
        indet = True
    if not indet:
        # pedido anterior ao evento e sem edição posterior a ele
        if not ped["criado_em"] < ev["criado_em"] or not ped["atualizado_em"] < ev["criado_em"]:
            indet = True
        if aprovada["blob"] is None and entrada["spec"].get("tipo") == "completa":
            indet = True
        if entrada["spec"].get("tipo") == "completa":
            if ped.get("commit") is None:
                indet = True
            if ped.get("blob") != aprovada.get("blob"):
                diverge = True  # o blob do pedido é o aprovado; o declarado difere dele
        elif ped.get("comentario_id") != aprovada.get("comentario_id"):
            indet = True
    if ap.get("blob_existe") is not True and entrada["spec"].get("tipo") == "completa":
        indet = True
    cod = set()
    if indet:
        cod.add("spec-indeterminada")
    if ap.get("revogada") is None or ap.get("substituida") is None:
        cod.add("spec-indeterminada")
    elif ap["revogada"] or ap["substituida"]:
        cod.add("spec-nao-aprovada")
    if labels is not None and "spec-aprovada" not in labels:
        cod.add("spec-nao-aprovada")
    if diverge:
        cod.add("spec-diverge")
    return cod


def _por_rodada_ambiguo(saida):
    """Dois válidos diferentes na mesma rodada são ambíguos (qualquer rodada)."""
    por = {}
    for e, est, _ in saida:
        if est == "valido":
            por.setdefault(e["rodada"], set()).add(sha256_hex(canonico(dict(e, tentativa=0))))
    return any(len(v) > 1 for v in por.values())


def avaliar_gate(env, entrada, envelopes, repo, verificacao=None, bruto=None):
    """Decisão do gate. `verificacao` é o resultado da verificação do snapshot
    ({"codigos": {...}, "abandonadas": [(rodada, tentativa)]}); sem ela (o
    `--historico` antigo), o histórico é `nao-verificado`."""
    if verificacao is None:
        verificacao = {"codigos": {"historico-nao-verificado"}, "abandonadas": []}
    b = set(verificacao["codigos"])
    falta = lambda campo: b.add(f"entrada-incompleta:{campo}")
    hist_e = env.get("entrada") if isinstance(env.get("entrada"), dict) else None
    rr = env.get("resultado")

    # --- continuidade e posição do envelope na série ---------------------------
    alvo = _sha_env(env)
    no_historico = any(_sha_env(e) == alvo for e in envelopes)
    mesma_chave = [e for e in envelopes if _chave(e) == _chave(env) and _sha_env(e) != alvo]
    serie_envs = list(envelopes) if (no_historico or mesma_chave) else list(envelopes) + [env]
    if not no_historico:
        b.add("resultado-nao-registrado")
    if mesma_chave:
        b.add("historico-ambiguo")
    if lacuna_de_rodadas(serie_envs, env["rodada"]) or lacuna_de_rodadas(envelopes, entrada["rodada"]):
        b.add("historico-lacuna")
    saida, validos = revalidar_serie(serie_envs)
    if _por_rodada_ambiguo(saida):
        b.add("historico-ambiguo")
    # só a última tentativa autoriza (I1): rodada e tentativa superadas
    chaves = [_chave(e) for e in serie_envs] + [_chave(env)] + [tuple(c) for c in verificacao["abandonadas"]]
    maxima = max(chaves)
    if env["rodada"] < maxima[0]:
        b.add("rodada-superada")
    elif env["rodada"] == maxima[0] and env["tentativa"] < maxima[1]:
        b.add("tentativa-superada")

    # --- identidade (I2, I3, I9, I10) ------------------------------------------
    if env["rodada"] != entrada["rodada"]:
        b.add("rodada")
    if entrada["tentativa"] is None or env["tentativa"] != entrada["tentativa"]:
        b.add("tentativa")
    if env["projeto"] != entrada["projeto"]:
        b.add("projeto")
    if env["issue"] != entrada["issue"]:
        b.add("issue")
    if env["serie"] != entrada["serie"]:
        b.add("serie")
    if entrada["pr"] is None:
        b.add("pr")
    elif env["pr"] not in (None, entrada["pr"]):
        b.add("pr")
    if env["head"] != entrada["head"]:
        b.add("head")
    if hist_e is not None:
        base_julgada = hist_e.get("base") or {}
        if base_julgada.get("ref") != entrada["base"]["ref"] or \
                base_julgada.get("merge_base") != entrada["base"]["merge_base"]:
            b.add("base")
        comp = _entrada_comparavel(entrada, hist_e)
        for campo in CAMPOS_DIVERGENTES:
            if canonico(hist_e.get(campo)) != canonico(comp.get(campo)):
                b.add(f"entrada-divergente:{campo}")
    else:
        b.add("base")

    formal = bool((hist_e or {}).get("preparo") and entrada.get("preparo"))
    if formal:
        if any(hist_e.get(k) != entrada.get(k)
               for k in ("preparo", "entrada_sha256", "observacao_execucao", "nonce")):
            b.add("execucao-nao-confirmada")
        if identidade_arvore(repo) != {"head": entrada["head"], "serie": entrada["serie"], "limpa": True}:
            b.add("head")

    # --- validade recalculada (I7) ---------------------------------------------
    estado_atual = None
    for e, est, _ in saida:
        if _chave(e) == _chave(env) and _sha_env(e) == alvo:
            estado_atual = est
    if estado_atual is None:
        try:
            ant = selecionar_anterior(saida, validos_antes(validos, env["rodada"]))
        except Falha:
            ant = None
            b.add("historico-ambiguo")
        estado_atual, _ = _recalcular(env, ant)
    valido = estado_atual == "valido" and rr is not None
    if not valido:
        b.add("resultado-invalido")

    # --- execução (I8) ---------------------------------------------------------
    exec_hist = (hist_e or {}).get("execucao")
    if not execucao_confirmada(hist_e) or not execucao_confirmada(entrada):
        b.add("execucao-nao-confirmada")
    elif (exec_hist["fonte"], exec_hist["id"]) != (entrada["execucao"]["fonte"], entrada["execucao"]["id"]):
        b.add("execucao-nao-confirmada")
    if not evidencia_vinculada(env, entrada, hist_e):
        b.add("execucao-nao-confirmada")  # D40: referência incompleta, incoerente ou de outro bruto

    # --- resultado: veredito, modo, piso, DoD, CAs (I12, I13, I18) -------------
    labels = entrada["labels"]
    if rr is not None:
        if rr["veredito"] != "aprovar" or rr["head"] != entrada["head"]:
            b.add("veredito")
        if rr["modo"] != "completa":
            b.add("modo-nao-suportado")
        if any(c["estado"] == "atendido" and not c["evidencias"] for c in rr["cas"]):
            b.add("evidencia-incompativel")
        if not all(rr["piso"].values()):
            b.add("piso")
        if any(d["estado"] not in ("atendido", "excecao-aprovada", "nao-se-aplica") for d in rr["dod"]):
            b.add("dod")
        if sorted(_ids(rr["cas"])) != sorted(entrada["cas_esperados"]):
            b.add("cas-incompletos")
    else:
        b.add("veredito")
    b |= _codigos_spec(rr, entrada, hist_e, labels)

    # --- classificação e coerência do ciclo (I14, I20) -------------------------
    if valido and hist_e is not None:
        b |= _codigos_classificacao(env, serie_envs, repo)
        if formal:
            erros = Erros()
            _validar_contra_entrada(rr, hist_e, erros, repo)
            if erros or not julgamento_custodiado_confere(env, bruto):
                b.add("resultado-invalido")
    ciclo = entrada.get("ciclo")
    if ciclo is None:
        falta("ciclo")
    else:
        motivo = _ciclo_incoerente(ciclo, _historico_antes(serie_envs, env))
        if motivo:
            b.add("entrada-incoerente")

    # --- restrições operacionais (I15 a I18) -----------------------------------
    ci = entrada["ci"]
    if ci is None:
        b.add("ci-indeterminado")
    else:
        sit = ci["situacao"]
        if sit == "indeterminado":
            b.add("ci-indeterminado")
        elif sit == "obrigatorio":
            do_head = [r for r in ci["runs"] if r["head_sha"] == entrada["head"]]
            if not do_head:
                b.add("ci-outro-head" if ci["runs"] else "ci-ausente")
            elif any(r["status"] != "completed" for r in do_head):
                b.add("ci-pendente")
            elif any(r["conclusao"] not in VERDE for r in do_head):
                b.add("ci-vermelho")
        elif sit == "sem-ci":
            # projeto comprovadamente sem CI: como no fluxo atual, só o CA que
            # esperava o CI precisa da verificação do usuário no head
            pendente = rr is not None and any(c["estado"] == "pendente-ci" for c in rr["cas"])
            usuario = [v for v in entrada["verificacoes_usuario"]
                       if v.get("tipo") == "usuario" and v.get("head") == entrada["head"]]
            if pendente and not usuario:
                b.add("sem-ci-sem-verificacao")
    drift = entrada["base"]["drift"]
    tipo_drift = drift.split()[0] if drift.split() else ""
    if tipo_drift == "sobreposicao":
        b.add("base-sobreposicao")
    elif tipo_drift == "conflito":
        b.add("base-conflito")
    elif tipo_drift not in ("em-dia", "atras-sem-sobreposicao"):
        falta("base.drift")
    if entrada["pedidos_pendentes"] is None:
        falta("pedidos_pendentes")
    elif entrada["pedidos_pendentes"] > 0:
        b.add("pedido-pendente")
    if labels is None:
        falta("labels")
    else:
        for lb in ("escalonado", "acao-externa", "precisa-info"):
            if lb in labels:
                b.add(lb)

    # --- orçamento: total da issue e do ciclo, separados (I19) -----------------
    total, por_ciclo, _, _ = contar_correcoes_ciclos(repo, saida, entrada)
    cid = ciclo["id"] if ciclo is not None else _ciclo_de(env)["id"]
    no_ciclo = por_ciclo.get(cid, 0)
    escalonar = False
    abertos = rr is not None and any(a["estado"] == "aberto" and a["severidade"] in ("bloqueante", "importante")
                                     for a in rr["achados"])
    if no_ciclo >= MAX_CORRECOES and (abertos or rr is None or estado_atual != "valido"):
        b.add("limite-correcoes")
        escalonar = True

    if not b and not formal:
        # O leitor histórico mantém a decisão registrada. Mesmo um registro legado
        # íntegro e válido não basta para emitir uma nova prontidão.
        b.add("execucao-nao-confirmada")
    bloqueios = compor_bloqueios(b)
    return {"pronto_revisao": not bloqueios, "avaliado_em_head": entrada["head"],
            "rodada": env["rodada"], "tentativa": env["tentativa"],
            "bloqueios": bloqueios, "escalonar": escalonar,
            "correcoes_total_issue": total, "correcoes_ciclo": no_ciclo,
            "ciclo": {"id": cid, "fonte": ciclo["fonte"] if ciclo is not None else None},
            "catalogo_versao": CATALOGO_VERSAO}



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


# ---------------------------------------------------------------------------
# Projeção sanitizada (D17, CA18)
#
# Toda projeção nova sai só por aqui, e o Markdown do julgador nunca é publicado. A saída
# é montada campo a campo, por TIPO de campo, com lista de permissão: cada valor passa por
# um filtro do seu tipo (enum canônico, identidade tipada, número, caminho do repositório,
# código, texto livre ou saída de comando). O que o filtro não reconhece vira um marcador,
# nunca o valor. Não há lista de prefixos de credenciais como única defesa: um campo que
# não está na lista de permissão não é lido, e uma chave estruturada nunca é impressa.
# ---------------------------------------------------------------------------

RE_ID_ACHADO = r"^A[1-9][0-9]{0,5}$"
RE_ID_CA = r"^CA[1-9][0-9]{0,3}$"
RE_ID_EVIDENCIA = r"^E[1-9][0-9]{0,5}$"
RE_ID_EXPANSAO = r"^X[1-9][0-9]{0,5}$"
RE_ID_DOD = r"^D[1-9][0-9]{0,3}$"
RE_CODIGO = re.compile(r"^[a-z0-9][a-z0-9:._-]{0,63}$")
RE_CAMINHO_PROJETO = re.compile(r"^[A-Za-z0-9._@+-][A-Za-z0-9._@+ /-]{0,299}(?::[0-9]{1,7}(?:[-:][0-9]{1,7})?)?$")
RE_ABS_GERAL = re.compile(r"(?<![A-Za-z0-9_.~/-])/(?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]*")
RE_WWW = re.compile(r"(?i)\bwww\.[^\s\"'<>`]+")
RE_TOKEN_LONGO = re.compile(r"(?<![A-Za-z0-9+=])[A-Za-z0-9+=]{32,}(?![A-Za-z0-9+=])")
ENUM_ESTADO_CA = ("atendido", "nao-atendido", "parcial", "depois-do-merge", "depois-do-merge-injustificado", "pendente-ci")
ENUM_ESTADO_ACHADO = ("aberto", "resolvido", "retirado")
ENUM_SEVERIDADE = ("bloqueante", "importante", "sugestao")
ENUM_VEREDITO = ("aprovar", "corrigir", "incompleta")
ENUM_MODO = ("completa", "incremental")
ENUM_TIPO_EXPANSAO = ("impacto-transitivo", "mudanca-de-contrato", "risco-de-seguranca", "ca-indireto", "base")
ENUM_TIPO_EVIDENCIA = tuple(_EV_TIPOS)
ENUM_NATUREZA = ("existencia", "comportamento")
ENUM_ESTADO_TENTATIVA = ESTADOS_TENTATIVA + (ESTADO_RECUSADO,)
SEM_VALOR = "<valor-invalido>"


def _f_enum(v, validos):
    return v if isinstance(v, str) and v in validos else SEM_VALOR


def _f_id(v, regex):
    return v if isinstance(v, str) and re.match(regex, v) and not SEGREDOS.search(v) else "<id-invalido>"


def _f_int(v):
    return str(v) if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 10**12 else "<n-invalido>"


def _f_sha(v, n=None):
    if isinstance(v, str) and RE_SHA.match(v):
        return v[:n] if n else v
    return "<sha-invalido>"


def _f_codigo(v):
    return v if isinstance(v, str) and RE_CODIGO.match(v) and not SEGREDOS.search(v) else "<codigo-redigido>"


def _f_caminho(v):
    """Caminho do repositório (publicado em código): relativo, sem `..`, sem URL e sem segredo."""
    if (isinstance(v, str) and RE_CAMINHO_PROJETO.match(v) and not SEGREDOS.search(v) and "://" not in v
            and ".." not in v.split(":")[0].split("/") and not v.startswith(("/", "~"))):
        if not any(_token_suspeito(t.group(0)) for t in RE_TOKEN_LONGO.finditer(v)):
            return v
    return "<caminho-redigido>"


def _token_suspeito(t):
    return not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", t) and bool(re.search(r"[A-Za-z]", t) and re.search(r"\d", t))


def redigir_livre(s, repo=None):
    """Texto livre publicável: com padrão de segredo, recusado; senão sem e-mail, IP, URL externa,
    caminho absoluto nem token longo (a tabela de D17)."""
    if not isinstance(s, str):
        return SEM_VALOR
    if SEGREDOS.search(s):
        return "<recusado-segredo>"
    s = _redigir_texto(s, repo)
    s = RE_WWW.sub("<url-redigida>", s)
    s = RE_ABS_GERAL.sub("<caminho-externo>", s)
    s = RE_TOKEN_LONGO.sub(lambda m: "<token-redigido>" if _token_suspeito(m.group(0)) else m.group(0), s)
    return s


def _f_texto(v, restrito, repo=None):
    if restrito:
        return "<restrito>"
    return redigir_livre(v, repo)


def _f_saida(v, privado, repo=None):
    """Saída de comando, trecho de log e mensagem de erro: só o tamanho e o SHA-256 fora de um
    repositório private com política; dentro dele, redigida e truncada."""
    if not isinstance(v, str):
        return SEM_VALOR
    dados = v.encode("utf-8", "replace")
    if not privado:
        return f"saída omitida ({len(dados)} bytes, sha256 {sha256_hex(dados)})"
    return redigir_livre(v[:500], repo) + ("…" if len(v) > 500 else "")


def _f_url(v, repo):
    return v if isinstance(v, str) and repo and v.startswith(f"https://github.com/{repo}/") \
        and not SEGREDOS.search(v) and RE_URL.fullmatch(v) else "<url-redigida>"


def mensagem_segura(texto, limite=300):
    """Mensagem de erro ou diagnóstico para uma saída nova: sem segredo, sem URL, e-mail, IP nem
    caminho absoluto, e curta."""
    return redigir_livre(str(texto))[:limite]


def contexto_privado(caminho):
    """True só com a política legível, válida, `publicar: true` e `visibilidade: private`. Qualquer
    outra coisa (ausente, ilegível, público, desconhecido) é o lado restritivo da tabela de D17."""
    if not caminho:
        return False
    try:
        validar_politica_publicacao(carregar_arquivo(caminho, 64 * 1024))
        return True
    except (Falha, ErroJson):
        return False


def projetar(env_ou_rr, privado=False, repo=None, detalhes=False):
    """Projeção Markdown sanitizada (D17). `privado` é o resultado de `contexto_privado`."""
    ehenv = isinstance(env_ou_rr, dict) and env_ou_rr.get("kind") == "review_attempt"
    rr = env_ou_rr.get("resultado") if ehenv else env_ou_rr
    if repo is None and ehenv and isinstance(env_ou_rr.get("projeto"), dict):
        repo = env_ou_rr["projeto"].get("repo")
    linhas = []
    if rr is None:
        falha = env_ou_rr.get("falha") if isinstance(env_ou_rr.get("falha"), dict) else {}
        motivos = ", ".join(_f_codigo(m) for m in (env_ou_rr.get("motivos") or []) if isinstance(m, str))
        linhas += ["### Revisão automática", "",
                   f"Tentativa sem resultado válido: {md_texto(_f_enum(env_ou_rr.get('estado'), ENUM_ESTADO_TENTATIVA))} "
                   f"({md_texto(motivos)})."]
        if isinstance(falha.get("tamanho_bruto"), int) and not isinstance(falha.get("tamanho_bruto"), bool):
            linhas.append(f"Tamanho do bruto: {_f_int(falha['tamanho_bruto'])} bytes (o conteúdo não é publicado).")
        return "\n".join(linhas) + "\n"
    restritos = set() if privado else _restritos_de_seguranca(rr)
    # a projeção usa os ponteiros do envelope (`/resultado/...`); o texto livre de `seguranca` e o
    # que ele cita só sai com a política em repositório private (D17)
    txt = lambda v, ptr: md_texto(_f_texto(v, ptr in restritos, repo))
    cod = lambda v: md_codigo(v)
    linhas += ["### Revisão automática", "",
               f"Rodada {_f_int(rr['rodada'])} ({md_texto(_f_enum(rr['modo'], ENUM_MODO))}) no head "
               f"{cod(_f_sha(rr['head']))}. Veredito: **{md_texto(_f_enum(rr['veredito'], ENUM_VEREDITO))}**.", ""]
    linhas += ["| ID | Estado | Evidências | Head |", "|---|---|---|---|"]
    for c in rr["cas"]:
        evs = ", ".join(_f_id(e, RE_ID_EVIDENCIA) for e in c["evidencias"])
        linhas.append(f"| {md_texto(_f_id(c['id'], RE_ID_CA))} | {md_texto(_f_enum(c['estado'], ENUM_ESTADO_CA))} | "
                      f"{md_texto(evs)} | {cod(_f_sha(c['head'], 12))} |")
    linhas += ["", "| Achado | Severidade | Categoria | Estado | Local | Head do último evento |",
               "|---|---|---|---|---|---|"]
    for a in rr["achados"]:
        ultimo = a["historico"][-1]["head"] if a["historico"] else rr["head"]
        linhas.append(f"| {md_texto(_f_id(a['id'], RE_ID_ACHADO))} | "
                      f"{md_texto(_f_enum(a['severidade'], ENUM_SEVERIDADE))} | "
                      f"{md_texto(_f_enum(a['categoria'], CATEGORIAS))} | "
                      f"{md_texto(_f_enum(a['estado'], ENUM_ESTADO_ACHADO))} | {cod(_f_caminho(a['local']))} | "
                      f"{cod(_f_sha(ultimo, 12))} |")
    if rr["expansoes"]:
        linhas += ["", "**Expansões:**"]
        for i, x in enumerate(rr["expansoes"]):
            linhas.append(f"- {md_texto(_f_id(x['id'], RE_ID_EXPANSAO))} "
                          f"({md_texto(_f_enum(x['tipo'], ENUM_TIPO_EXPANSAO))}): "
                          f"{txt(x['motivo'], f'/resultado/expansoes/{i}/motivo')}")
    reap = sum(1 for e in rr["evidencias"] if e["reaproveitada_de"] is not None)
    por_regra = {}
    for i in rr["evidencias_invalidadas"]:
        for r in i["regras"]:
            if isinstance(r, str) and re.fullmatch(r"I[1-9][0-9]?", r):
                por_regra[r] = por_regra.get(r, 0) + 1
    regras = ", ".join(f"{r}: {n}" for r, n in sorted(por_regra.items(), key=lambda kv: int(kv[0][1:]))) or "nenhuma"
    linhas += ["", f"Evidências reaproveitadas: {reap}. Invalidadas por regra: {md_texto(regras)}. "
                   f"Não reutilizadas: {len(rr['evidencias_nao_reutilizadas'])}."]
    if detalhes:
        linhas += _projetar_detalhes(rr, privado, repo, restritos)
    return "\n".join(linhas) + "\n"


def _projetar_detalhes(rr, privado, repo, restritos):
    """Texto livre, evidências e saídas, cada um pelo filtro do seu tipo (D17)."""
    linhas = ["", "#### Achados: motivo do último evento", "", "| Achado | Categoria | Motivo |", "|---|---|---|"]
    for i, a in enumerate(rr["achados"]):
        if a["historico"]:
            j = len(a["historico"]) - 1
            motivo = md_texto(_f_texto(a["historico"][-1]["motivo"], f"/resultado/achados/{i}/historico/{j}/motivo" in restritos, repo))
        else:
            motivo = ""
        linhas.append(f"| {md_texto(_f_id(a['id'], RE_ID_ACHADO))} | {md_texto(_f_enum(a['categoria'], CATEGORIAS))} | {motivo} |")
    linhas += ["", "#### Evidências", "", "| ID | Tipo | Natureza | Escopo | Resultado |", "|---|---|---|---|---|"]
    for i, ev in enumerate(rr["evidencias"]):
        ptr = lambda campo: f"/resultado/evidencias/{i}/{campo}" in restritos
        tipo = ev.get("tipo")
        if tipo == "comando":
            res = (f"exit {_f_int(ev['exit_code'])}; comando {md_codigo(_f_texto(ev['comando'], ptr('comando'), repo))}; "
                   f"{md_texto(_f_saida(ev['resumo'], privado and not ptr('resumo'), repo))}")
        elif tipo == "ci":
            res = (f"conclusão {md_texto(_f_codigo(ev['conclusao']))}; {md_texto(_f_url(ev['run_url'], repo))}")
        elif tipo == "usuario":
            res = (f"comando {md_codigo(_f_texto(ev['comando'], ptr('comando'), repo))}; "
                   f"{md_texto(_f_saida(ev['saida'], privado and not ptr('saida'), repo))}")
        elif tipo == "leitura":
            res = f"{md_codigo(_f_caminho(ev['local']))}; {md_texto(_f_texto(ev['trecho'], ptr('trecho'), repo))}"
        elif tipo == "anotacao-implementar":
            res = (f"teste {md_codigo(_f_texto(ev['teste'], ptr('teste'), repo))}; "
                   f"{md_texto(_f_saida(ev['erro'], privado and not ptr('erro'), repo))}")
        else:
            res = SEM_VALOR
        esc = ", ".join(_f_caminho(c) for c in ev.get("escopo") or [])
        linhas.append(f"| {md_texto(_f_id(ev['id'], RE_ID_EVIDENCIA))} | {md_texto(_f_enum(tipo, ENUM_TIPO_EVIDENCIA))} | "
                      f"{md_texto(_f_enum(ev['natureza'], ENUM_NATUREZA))} | {md_texto(esc)} | {res} |")
    for titulo, campo in (("Pendências", "pendencias"), ("Não encontrado", "nao_encontrado")):
        if rr.get(campo):
            linhas += ["", f"**{titulo}:**"]
            linhas += [f"- {md_texto(_f_texto(t, False, repo))}" for t in rr[campo]]
    return linhas


# ---------------------------------------------------------------------------
# Projeção da reconciliação (D13, CA15)
#
# A reconciliação aparece na projeção seguinte e na seção "Para a sua revisão" do corpo do PR
# como `reconciliada: <nonce>, <motivo>`. A lista só sai de um snapshot verificado contra a
# custódia (o vigente, íntegro, da série do envelope projetado e com o histórico em ordem) e
# conferido contra as reservas `abandonada` e os motivos atuais da custódia. O arquivo
# `<nonce>.motivo` nunca é publicado: só o motivo redigido pela tabela de D17. A linha é
# informativa: não é resultado válido, não resolve achado, não é aprovação, não muda orçamento
# nem gate, e nenhum leitor da fábrica a usa como autorização.
# ---------------------------------------------------------------------------

TITULO_PARA_REVISAO = "## Para a sua revisão"
PREFIXO_RECONCILIADA = "- reconciliada: "
NOTA_RECONCILIADAS = ("Reservas fechadas como abandonadas pela reconciliação humana (D13): não são resultado "
                      "válido, não resolvem achado, não são aprovação e não mudam o orçamento nem o gate.")
SNAPSHOT_PROJETAVEL = ("ok", "ok-sem-ancora-previa")
RE_FONTE_SNAPSHOT = re.compile(r"^(?:local|origem-[0-9a-f]{16})$")
RE_FECHA_ISSUE = re.compile(r"(?i)^(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?) #[0-9]")
# Delimitadores do bloco gerado no corpo do PR. São só a fronteira do texto que o `render --corpo`
# reescreve: não têm o prefixo dos marcadores da fábrica, nenhum leitor os usa como autorização e o
# conteúdo entre eles é sempre refeito a partir da custódia verificada.
INICIO_BLOCO_RECONCILIADAS = "<!-- reconciliadas: início do bloco gerado pelo review-result.py -->"
FIM_BLOCO_RECONCILIADAS = "<!-- reconciliadas: fim do bloco gerado pelo review-result.py -->"
RE_TITULO_PARA_REVISAO = re.compile(r"^ {0,3}## Para a sua revisão[ \t]*$")
RE_TITULO_ATE_2 = re.compile(r"^ {0,3}#{1,2}(?:[ \t]|$)")
RE_SUBTITULO = re.compile(r"^ {0,3}#{3,6}(?:[ \t]|$)")
RE_CERCA = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
MAX_CORPO = 1024 * 1024
MAX_MOTIVO = 500


def _inteiro(v, maximo):
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= maximo


def reconciliadas_verificadas(pasta, custodia, dados_env, env):
    """As reconciliações da série, só de um snapshot que vale para uso operacional. Falha
    fechada, sem projetar nada: 4 (manifesto, arquivos, custódia ou reservas que não conferem),
    3 (envelope de outra série ou fora do snapshot), 13 (snapshot que não é o vigente da
    custódia, ou reconciliação posterior a ele) e o código do estado do snapshot quando o
    histórico não está em ordem. Devolve a lista ordenada por rodada e tentativa."""
    raiz = raiz_custodia(custodia)
    try:
        nomes = sorted(os.listdir(pasta))
        with open(os.path.join(pasta, MANIFESTO), "rb") as f:
            dados_m = f.read(MAX_OBJETO + 1)
        man = carregar_bytes(dados_m, MAX_OBJETO)
    except (OSError, ErroJson):
        raise Falha(EXIT_CORROMPIDO, "snapshot sem manifesto legível: nenhuma reconciliação é projetada")
    if not (isinstance(man, dict) and man.get("kind") == "review_snapshot" and man.get("version") == 1
            and _inteiro(man.get("issue"), 10**9) and isinstance(man.get("serie"), str)
            and isinstance(man.get("fonte"), str) and RE_FONTE_SNAPSHOT.match(man["fonte"])
            and isinstance(man.get("execucao"), dict) and isinstance(man["execucao"].get("id"), str)
            and isinstance(man.get("custodia"), dict) and isinstance(man.get("arquivos"), dict)
            and isinstance(man.get("reconciliadas"), list) and isinstance(man.get("abandonadas"), list)):
        raise Falha(EXIT_CORROMPIDO, "manifesto do snapshot fora do formato: nenhuma reconciliação é projetada")
    issue, serie, destino = man["issue"], man["serie"], man["fonte"]
    if env.get("issue") != issue or env.get("serie") != serie:
        raise Falha(EXIT_CONFLITO, "o envelope projetado é de outra série que a do snapshot")
    if sha256_hex(dados_env) not in man["arquivos"].values():
        raise Falha(EXIT_CONFLITO, "o envelope projetado não está no snapshot")
    # integridade: os envelopes da pasta são exatamente os do manifesto, sem arquivo a mais
    hashes = {}
    try:
        for nome in nomes:
            if nome == MANIFESTO:
                continue
            if not NOME_ARQUIVO.match(nome):
                raise Falha(EXIT_CORROMPIDO, "arquivo a mais no snapshot: nenhuma reconciliação é projetada")
            with open(os.path.join(pasta, nome), "rb") as f:
                hashes[nome] = sha256_hex(f.read(MAX_ENVELOPE + 1))
    except OSError:
        raise Falha(EXIT_CORROMPIDO, "envelope do snapshot ilegível: nenhuma reconciliação é projetada")
    if hashes != man["arquivos"]:
        raise Falha(EXIT_CORROMPIDO, "os envelopes do snapshot não conferem com o manifesto")
    with trava_serie(raiz, issue, serie):
        # fonte e atualidade: a custódia indicada é a do snapshot, e ele é o vigente dela
        if man["custodia"].get("sha256") != sha256_hex(os.path.realpath(raiz).encode()):
            raise Falha(EXIT_CORROMPIDO, "o snapshot é de outra custódia")
        fdr = _abrir_dir_seguro(raiz, ["fabrica", "revisoes"])
        try:
            reg = ler_relativo(fdr, _nome_registro_snapshot(issue, serie, destino), MAX_OBJETO)
        finally:
            os.close(fdr)
        try:
            reg = carregar_bytes(reg, MAX_OBJETO) if reg is not None else None
        except ErroJson:
            reg = None
        if not isinstance(reg, dict) or reg.get("id") != man["execucao"]["id"]:
            raise Falha(EXIT_DESATUALIZADO, "o snapshot não é o vigente da custódia (outra execução ou mais antigo)")
        if reg.get("sha256_manifesto") != sha256_hex(dados_m):
            raise Falha(EXIT_CORROMPIDO, "o manifesto difere do que a custódia registrou")
        if man.get("estado") not in SNAPSHOT_PROJETAVEL:
            raise Falha(SAIDA_DO_ESTADO.get(man.get("estado")) or EXIT_CORROMPIDO,
                        f"snapshot {_f_codigo(man.get('estado'))}: nenhuma reconciliação é projetada")
        # as reservas abandonadas e os motivos atuais da custódia
        atuais = {}
        for r in ler_reservas(raiz, issue, serie):
            if r["estado"] == "abandonada":
                atuais[r["nonce"]] = (r["rodada"], r["tentativa"],
                                      _ler_lateral(raiz, issue, serie, f"{r['nonce']}.motivo"))
    vistas = {}
    for c in man["reconciliadas"]:
        if not (isinstance(c, dict) and set(c) == {"nonce", "rodada", "tentativa", "motivo"}
                and isinstance(c["nonce"], str) and RE_NONCE.match(c["nonce"]) and c["nonce"] not in vistas
                and _inteiro(c["rodada"], 999) and _inteiro(c["tentativa"], 999)
                and isinstance(c["motivo"], str) and 0 < len(c["motivo"]) <= MAX_MOTIVO):
            raise Falha(EXIT_CORROMPIDO, "reconciliada fora do formato ou repetida no manifesto")
        vistas[c["nonce"]] = (c["rodada"], c["tentativa"], c["motivo"])
    if sorted([r, t] for r, t, _ in vistas.values()) != sorted(man["abandonadas"]):
        raise Falha(EXIT_CORROMPIDO, "as reconciliadas do manifesto divergem das abandonadas")
    for nonce, valor in vistas.items():
        if atuais.get(nonce) != valor:
            raise Falha(EXIT_CORROMPIDO, "uma reconciliada do manifesto não confere com a reserva abandonada da custódia")
    if set(atuais) - set(vistas):
        raise Falha(EXIT_DESATUALIZADO, "há reconciliação posterior ao snapshot: tire um snapshot novo")
    return [{"nonce": n, "rodada": v[0], "tentativa": v[1], "motivo": v[2]}
            for n, v in sorted(vistas.items(), key=lambda kv: (kv[1][0], kv[1][1], kv[0]))]


def linhas_reconciliadas(lista, repo=None):
    """`reconciliada: <nonce>, <motivo>`, com o motivo redigido pela tabela de D17 (sem e-mail,
    IP, URL externa, caminho absoluto nem token; recusado com padrão de segredo) e escapado
    para não abrir HTML, estrutura Markdown, menção, referência nem marcador da fábrica."""
    if not lista:
        return []
    linhas = [NOTA_RECONCILIADAS, ""]
    for c in lista:
        motivo = md_texto(redigir_livre(c["motivo"], repo)) or SEM_VALOR
        linhas.append(f"{PREFIXO_RECONCILIADA}{md_codigo(_f_id(c['nonce'], RE_NONCE.pattern))}, {motivo}")
    return linhas


def _estrutura_markdown(linhas):
    """Para cada linha, se ela é texto estrutural (fora de cerca de código e de comentário HTML).
    Cerca: 3 ou mais crases ou tils, com até 3 espaços; fecha com o mesmo caractere, pelo menos
    o mesmo comprimento e nada depois. Cerca ou comentário sem fechamento torna a estrutura
    ambígua: devolve None."""
    estrutural, cerca, comentario = [], None, False
    for linha in linhas:
        if cerca is not None:
            m = RE_CERCA.match(linha)
            estrutural.append(False)
            if m and m.group(2)[0] == cerca[0] and len(m.group(2)) >= len(cerca) and not m.group(3).strip():
                cerca = None
            continue
        if comentario:
            estrutural.append(False)
            comentario = "-->" not in linha
            continue
        m = RE_CERCA.match(linha)
        if m and not (m.group(2)[0] == "`" and "`" in m.group(3)):
            cerca = m.group(2)
            estrutural.append(False)
            continue
        t = linha.strip()
        if t.startswith("<!--") and "-->" not in t[4:] and len(linha) - len(linha.lstrip(" ")) <= 3:
            comentario = True
            estrutural.append(False)
            continue
        estrutural.append(True)
    if cerca is not None or comentario:
        return None
    return estrutural


def reescrever_para_revisao(corpo, linhas):
    """Corpo do PR com o bloco gerado das reconciliações, em "## Para a sua revisão", refeito a
    partir das linhas verificadas. Só o texto entre os delimitadores do bloco muda; sem bloco, ele
    é inserido no fim do texto direto da seção (antes da primeira subseção). Títulos, `Fixes #n`,
    delimitadores e linhas `- reconciliada:` dentro de cercas de código ou comentários HTML não
    são estrutura. Linhas em branco, finais de linha e o texto do mantenedor fora do bloco ficam
    como estão, e o texto manual nunca vale como reconciliação. Estrutura ambígua (cerca aberta,
    nenhuma ou mais de uma seção, delimitador fora da seção, repetido ou fora de ordem): saída 2,
    nada alterado. Sem mudança a fazer, o corpo volta byte a byte igual."""
    final_nl = corpo.endswith("\n")
    texto = (corpo[:-1] if final_nl else corpo).split("\n")
    nucleo = [l[:-1] if l.endswith("\r") else l for l in texto]
    cr = "\r" if any(l.endswith("\r") for l in texto) else ""
    estrutural = _estrutura_markdown(nucleo)
    if estrutural is None:
        raise Falha(EXIT_USO, "o corpo tem uma cerca de código ou um comentário HTML sem fechamento; nada foi alterado")
    idx = [i for i, l in enumerate(nucleo) if estrutural[i] and RE_TITULO_PARA_REVISAO.match(l)]
    if len(idx) != 1:
        raise Falha(EXIT_USO, "o corpo precisa ter exatamente uma seção '## Para a sua revisão'; nada foi alterado")
    ini = idx[0] + 1
    fim = next((j for j in range(ini, len(nucleo)) if estrutural[j]
                and (RE_TITULO_ATE_2.match(nucleo[j]) or RE_FECHA_ISSUE.match(nucleo[j]))), len(nucleo))
    inicios = [i for i, l in enumerate(nucleo) if estrutural[i] and l.strip() == INICIO_BLOCO_RECONCILIADAS]
    fins = [i for i, l in enumerate(nucleo) if estrutural[i] and l.strip() == FIM_BLOCO_RECONCILIADAS]
    if len(inicios) > 1 or len(fins) > 1 or len(inicios) != len(fins):
        raise Falha(EXIT_USO, "o bloco gerado das reconciliações está incompleto ou repetido; nada foi alterado")
    if inicios and not (ini <= inicios[0] < fins[0] < fim):
        raise Falha(EXIT_USO, "o bloco gerado das reconciliações está fora de 'Para a sua revisão' ou fora de ordem; "
                              "nada foi alterado")
    novas = [l + cr for l in linhas]
    if inicios:
        a, b = inicios[0], fins[0]
        if texto[a + 1:b] == novas:
            return corpo
        texto = texto[:a + 1] + novas + texto[b:]
    else:
        if not linhas:
            return corpo
        limite = next((j for j in range(ini, fim) if estrutural[j] and RE_SUBTITULO.match(nucleo[j])), fim)
        p = limite
        while p > ini and not nucleo[p - 1].strip():
            p -= 1
        bloco = [cr, INICIO_BLOCO_RECONCILIADAS + cr] + novas + [FIM_BLOCO_RECONCILIADAS + cr]
        if p < len(texto) and nucleo[p].strip():
            bloco.append(cr)
        texto = texto[:p] + bloco + texto[p:]
    return "\n".join(texto) + ("\n" if final_nl else "")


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


class _RedeLocal:
    """Os comandos de rede do git contra um remoto bare local (a única forma real nesta etapa)."""
    alvo = None

    def rodar(self, args):
        return subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env_git())


REDE_LOCAL = _RedeLocal()


def buscar_remoto(trabalho, real, rede=REDE_LOCAL):
    """Busca a branch. Devolve o tip ou None (ausente). Erro: inacessível."""
    ls = rede.rodar(["--git-dir", trabalho, "ls-remote", real, f"refs/heads/{BRANCH_REMOTA}"])
    if ls.returncode != 0:
        raise Falha(EXIT_INACESSIVEL, f"não consegui ler o remoto: {ls.stderr.decode('utf-8', 'replace').strip()[:200]}")
    if not ls.stdout.strip():
        return None
    ref = _ref_local(real)
    fe = rede.rodar(["--git-dir", trabalho, "fetch", "--quiet", "--no-tags", real,
                     f"+refs/heads/{BRANCH_REMOTA}:{ref}"])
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


def _gravar_tip(raiz, trabalho, real, tip):
    """Grava o tip visto do remoto dentro da trava do destino (D26/D28), relendo o valor
    vigente: o tip só anda para a frente, e uma gravação antiga (ancestral do vigente)
    ou sem prova de descendência não o substitui."""
    nome = sha256_hex(real.encode()) + ".tip"
    with trava_destino(raiz, real):
        fd, visto = _tip_visto(raiz, real)
        try:
            if visto and visto != tip:
                if not (git_existe(trabalho, visto) and git_existe(trabalho, tip)
                        and git_ancestral(trabalho, visto, tip) is True):
                    return False
            tmp = f".{nome}.{os.getpid()}.{os.urandom(6).hex()}"
            fdw = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600, dir_fd=fd)
            with os.fdopen(fdw, "w") as f:
                f.write(tip + "\n")
            os.replace(tmp, nome, src_dir_fd=fd, dst_dir_fd=fd)
            return True
        finally:
            os.close(fd)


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


def abrir_remoto(raiz, url, rede=REDE_LOCAL):
    """Lê e confere a branch do remoto. Não é leitura pura: atualiza o cache de observação na
    custódia (o repositório de trabalho, a ref local buscada e o `remotos/<hash>.tip`, este sob a
    trava do destino e só para a frente). O cache só restringe (rollback e reescrita); não reserva,
    não publica, não muda âncora nem registro e não autoriza nenhum destino."""
    real = validar_remoto(url) if rede is REDE_LOCAL else rede.alvo
    trabalho = _repo_trabalho(raiz)
    fd, visto = _tip_visto(raiz, real)
    os.close(fd)
    tip = buscar_remoto(trabalho, real, rede)
    if visto:
        if tip is None:
            raise Falha(EXIT_REESCRITO, "a branch remota sumiu depois de vista")
        if not git_existe(trabalho, visto) or git_ancestral(trabalho, visto, tip) is not True:
            # rollback para um ancestral do tip visto: desatualizado (D19); outra coisa: reescrito
            if git_existe(trabalho, visto) and git_ancestral(trabalho, tip, visto) is True:
                raise Falha(EXIT_DESATUALIZADO, "o remoto voltou para um ancestral do tip visto (desatualizado)")
            raise Falha(EXIT_REESCRITO, "o histórico remoto foi reescrito desde a última leitura")
    arquivos = verificar_cadeia(trabalho, tip)
    if tip:
        _gravar_tip(raiz, trabalho, real, tip)
    return real, trabalho, tip, arquivos


def _falha_injetada(ponto):
    # só para os testes: simula uma interrupção num ponto da publicação
    if os.environ.get("REVIEW_RESULT_TESTE_INTERROMPER") == ponto:
        raise Falha(EXIT_GIT, f"interrompido (teste) {ponto}")


REFSPEC_DESTINO = f"refs/heads/{BRANCH_REMOTA}"
RE_REFSPEC = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64}):" + re.escape(REFSPEC_DESTINO) + r"$")


def validar_refspec(refspec):
    """O push vai para um único refspec `<commit>:refs/heads/fabrica-revisoes`: sem `+`
    (force), sem tags, sem outra ref e sem apagar (D17)."""
    if not isinstance(refspec, str) or not RE_REFSPEC.match(refspec):
        raise Falha(EXIT_NAO_AUTORIZADO, f"refspec fora de {REFSPEC_DESTINO}: o push foi recusado", "ref-incorreta")
    return refspec


def publicar(raiz, url, env, rede=REDE_LOCAL, antes_do_push=None):
    for tentativa_push in range(3):
        real, trabalho, tip, arquivos = abrir_remoto(raiz, url, rede)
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
        refspec = validar_refspec(f"{commit}:{REFSPEC_DESTINO}")
        if antes_do_push is not None:
            antes_do_push()  # D17: identidade e visibilidade lidas no instante do push
        push = rede.rodar(["--git-dir", trabalho, "push", "--quiet", "--porcelain", real, refspec])
        if push.returncode == 0:
            # a verificação posterior lê o destino de novo: sem o commit no ref, não foi publicado
            efetivo = rede.rodar(["--git-dir", trabalho, "ls-remote", real, REFSPEC_DESTINO])
            lido = efetivo.stdout.decode("utf-8", "replace").split()[:1] if efetivo.returncode == 0 else []
            if lido != [commit]:
                raise Falha(EXIT_GIT, "publicacao-nao-confirmada: o destino efetivo do push não tem o commit gravado",
                            "publicacao-nao-confirmada")
            _falha_injetada("apos-push")
            _gravar_tip(raiz, trabalho, real, commit)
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
        novo = buscar_remoto(trabalho, real, rede)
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


# ---------------------------------------------------------------------------
# Publicação `https` controlada (D5, D17, D30)
#
# Nesta etapa o `https` só existe como contrato offline: o transporte é injetado
# (os testes usam um simulado, com um `gh` falso e remotos bare locais) e o
# transporte real recusa. A linha de comando continua só com remoto local. Nenhuma
# rede, nenhuma credencial e nenhum push real acontecem aqui; a prova operacional é
# condicionada à autorização específica do usuário.
# ---------------------------------------------------------------------------

RE_ORIGEM_HTTPS = re.compile(r"^https://github\.com/([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?$")
PREFIXO_HTTPS = ["-c", "http.followRedirects=false", "-c", "protocol.allow=never",
                 "-c", "protocol.https.allow=always", "-c", "core.hooksPath=/dev/null",
                 "-c", "push.followTags=false", "-c", "credential.helper=",
                 "-c", "credential.https://github.com.helper=!gh auth git-credential"]
# chaves de configuração do clone do projeto que desviariam o destino, o proxy ou a credencial
RE_CONFIG_PROIBIDA = re.compile(
    r"^(url\..*\.(insteadof|pushinsteadof)|http(\..*)?\.proxy|http\.followredirects|core\.sshcommand|"
    r"core\.gitproxy|core\.hookspath|credential(\..*)?\.helper|remote\.[^.]*\.(pushurl|proxy)|"
    r"protocol(\..*)?\.allow)$", re.I)
AMBIENTE_PROIBIDO = ("GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_CONFIG_SYSTEM", "GIT_SSH", "GIT_SSH_COMMAND",
                     "GIT_PROXY_COMMAND", "GIT_ASKPASS", "GIT_EXEC_PATH", "GIT_TEMPLATE_DIR", "GIT_ALLOW_PROTOCOL")


def env_https():
    """Ambiente do git na publicação `https`: sem configuração global nem de sistema, sem prompt
    e só o protocolo https. O proxy do dispatcher (ADR 0021), se houver, vem do ambiente e não do git."""
    return env_git({"GIT_ALLOW_PROTOCOL": "https"})


def _transporte_https_real(cmd, env):
    raise Falha(EXIT_NAO_AUTORIZADO, "o transporte https real está fora desta etapa (262.2): "
                "a prova operacional exige autorização específica", "https-real-proibido")


class RedeHttps:
    """Os comandos de rede do git por um transporte injetado, com a configuração fixa de D17:
    só https, sem redirecionamento, sem hooks e só o credential helper do `gh` para o github.com.
    Confere cada comando antes de entregá-lo ao transporte: o push é um único refspec, sem force,
    sem tags, sem `--all`, `--mirror` ou `--delete`, para o destino já validado."""

    def __init__(self, alvo, transporte=None):
        self.alvo = alvo
        self.transporte = transporte or _transporte_https_real

    def rodar(self, args):
        args = list(args)
        i = 2 if args[:1] == ["--git-dir"] else 0
        cmd, resto = args[:i], args[i:]
        if not resto or resto[0] not in ("ls-remote", "fetch", "push"):
            raise Falha(EXIT_NAO_AUTORIZADO, "comando git fora do permitido na rede https", "comando-nao-permitido")
        pos = [x for x in resto[1:] if not x.startswith("-")]
        opcoes = [x for x in resto[1:] if x.startswith("-")]
        if resto[0] == "push":
            if set(opcoes) - {"--quiet", "--porcelain"} or len(pos) != 2 or pos[0] != self.alvo:
                raise Falha(EXIT_NAO_AUTORIZADO, "push https só com um destino e um refspec, sem force nem tags",
                            "push-nao-permitido")
            validar_refspec(pos[1])
        elif resto[0] == "fetch":
            if set(opcoes) - {"--quiet", "--no-tags"} or len(pos) != 2 or pos[0] != self.alvo \
                    or not pos[1].startswith(f"+{REFSPEC_DESTINO}:refs/fabrica/"):
                raise Falha(EXIT_NAO_AUTORIZADO, "fetch https fora do permitido", "fetch-nao-permitido")
        else:
            if opcoes or len(pos) != 2 or pos[0] != self.alvo or pos[1] != REFSPEC_DESTINO:
                raise Falha(EXIT_NAO_AUTORIZADO, "ls-remote https fora do permitido", "ls-remote-nao-permitido")
        return self.transporte(["git", *cmd, *PREFIXO_HTTPS, *resto], env_https())


def validar_politica_publicacao(pol):
    """A política precisa autorizar explicitamente (`publicar: true` e `visibilidade: private`
    declaradas em `.fabrica/revisoes.json` de `origin/main`); ausente ou diferente, não publica."""
    erros = Erros()
    if isinstance(pol, dict):
        checar(pol, POLITICA, "politica", erros)
    if not isinstance(pol, dict) or erros or pol.get("publicar") is not True or pol.get("visibilidade") != "private":
        raise Falha(EXIT_NAO_AUTORIZADO, "publicação não autorizada: exige publicar: true e visibilidade private",
                    "politica")
    return pol


def origem_https(wt):
    """`full_name` do `origin` do clone, só se o `remote.origin.url` for exatamente
    `https://github.com/<dono>/<repo>(.git)` e nenhuma regra de reescrita o desviar."""
    bruto = git(["config", "--get", "remote.origin.url"], cwd=wt, ok=(0, 1)).stdout.decode().strip()
    efetivo = git(["remote", "get-url", "origin"], cwd=wt, ok=(0, 1, 2, 128)).stdout.decode().strip()
    m = RE_ORIGEM_HTTPS.match(bruto)
    if not m:
        raise Falha(EXIT_NAO_AUTORIZADO, "o origin não é https://github.com/<dono>/<repo>", "destino")
    if efetivo != bruto:
        raise Falha(EXIT_NAO_AUTORIZADO, "uma regra de reescrita (url.*.insteadOf) desvia o origin", "config-git")
    return m.group(1)


def conferir_git_controlado(raiz, wt, ambiente=None):
    """Nada herdado desvia o destino, o proxy do git ou a credencial (D17): a configuração
    local do clone, o ambiente e a custódia (sem hooks, só as chaves do `git init`)."""
    ambiente = os.environ if ambiente is None else ambiente
    ruins = sorted(k for k in ambiente if k in AMBIENTE_PROIBIDO or k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")))
    if ruins:
        raise Falha(EXIT_NAO_AUTORIZADO, f"configuração git no ambiente: {', '.join(ruins)}", "config-git")
    chaves = git(["config", "--local", "--name-only", "--list"], cwd=wt, ok=(0, 1)).stdout.decode().split()
    ruins = sorted({k for k in chaves if RE_CONFIG_PROIBIDA.match(k)})
    if ruins:
        raise Falha(EXIT_NAO_AUTORIZADO, f"configuração git não permitida no clone: {', '.join(ruins)}", "config-git")
    _repo_trabalho(raiz)  # a custódia: só as chaves do `git init` e sem hooks (exit 6)


def conferir_repositorio(env, full_name, gh_bin=None):
    """Lê `gh api repos/<dono>/<repo>` no instante do push: o `id` tem de ser o `repo_id` da
    entrada, o `full_name` o do origin e a `visibility` exatamente `private`. Erro de leitura
    ou valor desconhecido nunca vale como `private`."""
    binario = gh_bin or os.environ.get("FABRICA_GH_BIN", "gh")
    try:
        proc = subprocess.run([binario, "api", f"repos/{full_name}"], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=30)
        info = json.loads(proc.stdout.decode("utf-8")) if proc.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        info = None
    if not isinstance(info, dict) or not isinstance(info.get("visibility"), str):
        raise Falha(EXIT_NAO_AUTORIZADO, "visibilidade do repositório desconhecida: nada é publicado", "visibilidade")
    if info["visibility"] != "private":
        raise Falha(EXIT_NAO_AUTORIZADO, f"repositório {info['visibility']}: só um repositório private recebe a publicação",
                    "visibilidade")
    if isinstance(info.get("id"), bool) or info.get("id") != env["projeto"]["repo_id"]:
        raise Falha(EXIT_NAO_AUTORIZADO, "o id do repositório difere do repo_id da entrada", "identidade")
    nome = info.get("full_name")
    if not isinstance(nome, str) or nome.lower() != full_name.lower() or nome.lower() != env["projeto"]["repo"].lower():
        raise Falha(EXIT_NAO_AUTORIZADO, "o full_name do repositório difere do origin (renomeado ou redirecionado)",
                    "destino")


def publicar_https(raiz, wt, env, politica, transporte=None, gh_bin=None, ambiente=None):
    """Publica o envelope na `fabrica-revisoes` do `origin` https do projeto. Todas as condições
    de D17 valem, e qualquer falha deixa a publicação fora (11, ou 6 na verificação posterior),
    sem afetar o registro local: política, identidade e visibilidade lidas agora, destino, só
    https sem redirecionamento, um único refspec, git controlado e verificação do destino."""
    validar_politica_publicacao(politica)
    conferir_git_controlado(raiz, wt, ambiente)
    nome = origem_https(wt)
    url = f"https://github.com/{nome}.git"
    rede = RedeHttps(url, transporte)
    return publicar(raiz, url, env, rede, antes_do_push=lambda: conferir_repositorio(env, nome, gh_bin))


def reserva_para_publicacao(res, politica):
    """Contrato offline da publicação de reservas (D13, D30): a reserva só tem identidades e
    segue a política dos envelopes. Devolve só os campos do formato fixado: nunca o bruto
    custodiado nem o motivo da reconciliação, que ficam em arquivos laterais locais."""
    validar_politica_publicacao(politica)
    erros = Erros()
    checar(res, RESERVA, "reserva", erros)
    if erros or res.get("version") != 1:
        raise Falha(EXIT_CORROMPIDO, "reserva fora do formato")
    campos = ("kind", "version", "nonce", "issue", "serie", "rodada", "tentativa", "estado", "envelope_sha256")
    pub = {k: res[k] for k in campos}
    if res.get("lancada_em"):
        pub["lancada_em"] = res["lancada_em"]
    return pub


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
    próxima da rodada com escrita exclusiva; conteúdo idêntico é idempotente.
    Sempre dentro da trava da série (D26)."""
    _exigir_trava(raiz, env["issue"], env["serie"])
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
# Trava local por série (D26 da SPEC-262)
#
# A substituição atômica da âncora não impede que duas atualizações
# concorrentes percam uma observação (lê, une, grava: a segunda grava por cima
# da primeira). Toda leitura-união-gravação da âncora e das reservas de uma
# série acontece dentro de `trava_serie`: um `flock` exclusivo num arquivo da
# custódia (`revisoes/trava-<issue>-<série>.lock`).
#
# - Aquisição: tenta sem bloquear e repete até o tempo limite
#   (`REVIEW_RESULT_TRAVA_TEMPO`, em segundos; padrão 60). Esgotado, sai com
#   EXIT_GIT (6, falha da custódia) e a mensagem "trava da série ocupada".
#   O diagnóstico (D28) separa `trava-contencao` (tempo 0, sem espera),
#   `trava-prazo-esgotado`, `trava-acesso-negado` e `trava-falha-interna`
#   (inclusive escrever fora da trava); a saída continua 6.
# - Liberação: o `finally` fecha o descritor, e o sistema operacional também
#   libera o `flock` quando o processo morre (`kill -9`, queda, SIGTERM). Não
#   existe trava órfã: o arquivo fica na custódia, vazio e sem efeito, e não
#   guarda dono nem prazo.
# - Reentrância: o mesmo processo pode pedir a trava de novo (`put` chama
#   `atualizar_ancora`); só a primeira aquisição toca o arquivo.
# - Escopo: processos do mesmo clone e da mesma custódia, em sistema de
#   arquivos local. Entre clones, máquinas e runners não há exclusão (D12 e
#   D26): a convergência depende dos ponteiros publicados e do `put` remoto.
# ---------------------------------------------------------------------------

TRAVA_TEMPO_PADRAO = 60.0
_TRAVAS_NA_MAO = {}


def _tempo_da_trava():
    bruto = os.environ.get("REVIEW_RESULT_TRAVA_TEMPO")
    if bruto is None:
        return TRAVA_TEMPO_PADRAO
    try:
        tempo = float(bruto)
    except ValueError:
        tempo = -1.0
    if not (0.0 <= tempo <= 3600.0):
        raise Falha(EXIT_USO, "REVIEW_RESULT_TRAVA_TEMPO deve ser um número de segundos entre 0 e 3600")
    return tempo


def _falha_trava(erro, nome):
    """Separa a causa da falha ao abrir o arquivo da trava (D28): acesso negado ou falha interna."""
    if erro.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return Falha(EXIT_GIT, f"acesso negado à trava da série ({nome}): {erro.strerror}",
                     "trava-acesso-negado")
    return Falha(EXIT_GIT, f"falha interna ao abrir a trava da série ({nome}): {erro.strerror}",
                 "trava-falha-interna")


@contextlib.contextmanager
def _trava_arquivo(raiz, chave, nome):
    """Trava exclusiva por `flock` num arquivo da custódia (D26). A identidade é o caminho
    resolvido da custódia mais a chave; só a primeira aquisição no processo toca o arquivo.
    Nunca espera sem limite e nunca remove a trava de outro processo (D28)."""
    chave = (os.path.realpath(raiz),) + tuple(chave)
    if chave in _TRAVAS_NA_MAO:
        _TRAVAS_NA_MAO[chave] += 1
        try:
            yield
        finally:
            _TRAVAS_NA_MAO[chave] -= 1
        return
    tempo = _tempo_da_trava()
    fdd = _abrir_dir_seguro(raiz, ["fabrica", "revisoes"])
    try:
        try:
            fd = os.open(nome, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0),
                         0o600, dir_fd=fdd)
        except OSError as e:
            raise _falha_trava(e, nome)
    finally:
        os.close(fdd)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
            raise Falha(EXIT_GIT, f"custódia insegura: {nome} não é um arquivo do usuário", "trava-acesso-negado")
        limite = time.monotonic() + tempo
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as e:
                if e.errno not in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
                    raise Falha(EXIT_GIT, f"falha interna ao obter a trava da série: {e.strerror}",
                                "trava-falha-interna")
                if time.monotonic() >= limite:
                    if tempo == 0:
                        raise Falha(EXIT_GIT, "trava da série ocupada por outro processo (sem espera); "
                                              "nada foi alterado", "trava-contencao")
                    raise Falha(EXIT_GIT, f"trava da série ocupada (esperei {tempo:g} s; prazo esgotado); "
                                          "nada foi alterado", "trava-prazo-esgotado")
                time.sleep(0.005 + 0.01 * (os.getpid() % 5))
        _TRAVAS_NA_MAO[chave] = 1
        try:
            yield
        finally:
            _TRAVAS_NA_MAO.pop(chave, None)
    finally:
        os.close(fd)


def trava_serie(raiz, issue, serie):
    return _trava_arquivo(raiz, ("serie", issue, serie), f"trava-{issue}-{codificar_serie(serie)}.lock")


def trava_destino(raiz, real):
    """Trava do `.tip` do remoto (D26/D28): por destino, sempre depois da trava da série."""
    return _trava_arquivo(raiz, ("destino", real), f"trava-destino-{sha256_hex(real.encode())[:32]}.lock")


def _exigir_trava(raiz, issue, serie):
    """Toda escrita da âncora, das reservas e do registro do snapshot acontece dentro da
    trava da série (D26). Fora dela é erro interno: nada é gravado."""
    if (os.path.realpath(raiz), "serie", issue, serie) not in _TRAVAS_NA_MAO:
        raise Falha(EXIT_GIT, "escrita fora da trava da série (erro interno); nada foi alterado",
                    "trava-falha-interna")


# ---------------------------------------------------------------------------
# Snapshot verificado, âncora local e reservas (D12 e D13 da SPEC-262)
#
# O manifesto e os hashes internos provam só a coerência interna de um
# snapshot. A atualidade se ancora na âncora local (marca d'água por série,
# gravada só pelo store), nos ponteiros publicados e no tip remoto. A proteção
# vale contra corrupção, truncamento acidental, corrida e uma coordenação que
# erra; não vale contra um processo do mesmo UID que reescreve, de forma
# coordenada, a custódia, a âncora e os comentários (limite declarado).
# ---------------------------------------------------------------------------

ESTADOS_SNAPSHOT = ("ok", "ok-sem-ancora-previa", "ausente-comprovado", "inacessivel", "corrompido",
                    "reescrito", "ambiguo", "lacuna", "pendente", "desatualizado", "sem-ancora")
SNAPSHOT_AUTORIZAVEIS = ("ok", "ok-sem-ancora-previa", "ausente-comprovado")
CODIGO_DO_ESTADO = {"inacessivel": "historico-inacessivel", "corrompido": "historico-corrompido",
                    "reescrito": "historico-reescrito", "ambiguo": "historico-ambiguo",
                    "lacuna": "historico-lacuna", "pendente": "tentativa-pendente",
                    "desatualizado": "historico-desatualizado", "sem-ancora": "historico-sem-ancora"}
SAIDA_DO_ESTADO = {"ok": EXIT_OK, "ok-sem-ancora-previa": EXIT_OK, "ausente-comprovado": EXIT_OK,
                   "inacessivel": EXIT_INACESSIVEL, "corrompido": EXIT_CORROMPIDO,
                   "reescrito": EXIT_REESCRITO, "ambiguo": EXIT_AMBIGUO, "lacuna": EXIT_CONFLITO,
                   "pendente": EXIT_PENDENTE, "desatualizado": EXIT_DESATUALIZADO,
                   "sem-ancora": EXIT_SEM_ANCORA}
# prioridade quando mais de um estado se aplica (o mais grave primeiro)
PRIORIDADE_ESTADO = ("inacessivel", "reescrito", "corrompido", "desatualizado", "ambiguo", "lacuna",
                     "pendente", "sem-ancora")
ESTADOS_RESERVA = ("reservada", "lancada", "concluida", "persistindo", "persistida", "fechada", "abandonada")
RESERVA_ABERTA = ("reservada", "lancada", "concluida", "persistindo", "persistida")
# Formato mínimo do arquivo de reserva que o snapshot reconhece. Quem grava e
# transita os estados é o `store reserve` (262.2); aqui só se lê.
RESERVA = S.obj({"kind": S.enum("review_reserva"), "version": S.qualquer(),
                 "nonce": S.ident(r"^[0-9a-f]{32}$"),
                 "issue": S.inteiro(1, 10**9), "serie": S.texto(),
                 "rodada": S.inteiro(1, 999), "tentativa": S.inteiro(1, 999),
                 "estado": S.enum(*ESTADOS_RESERVA),
                 "envelope_sha256": S.ident(r"^[0-9a-f]{64}$", nulo=True)},
                # aditivo (parte C): instante UTC em que a reserva passou a `lancada`
                {"lancada_em": S.ident(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$", nulo=True),
                 "preparo_sha256": SHA256, "entrada_sha256": SHA256})
NOME_ARQUIVO = re.compile(r"^r([0-9]{3})-t([0-9]{3})-([0-9a-f]{40}|[0-9a-f]{64})\.json$")
RE_PONTEIRO = re.compile(r"(?:^|/)(?:r([0-9]{3})-t([0-9]{3})-|r([0-9]{3})/t([0-9]{3})-)([0-9a-f]{40}|[0-9a-f]{64})\.json$")
MANIFESTO = "manifesto.json"


def _sha_conjunto(pares):
    """SHA-256 do conjunto: lista ordenada de [rodada, tentativa, sha256 do arquivo]."""
    return sha256_hex(canonico(sorted([list(p) for p in pares])))


def _gravar_atomico(fd, nome, dados):
    """Substituição atômica: temporário exclusivo e rename."""
    tmp = f".{nome}.{os.getpid()}.{os.urandom(6).hex()}.tmp"
    fdw = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600, dir_fd=fd)
    try:
        with os.fdopen(fdw, "wb") as f:
            f.write(dados)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, nome, src_dir_fd=fd, dst_dir_fd=fd)
    except BaseException:
        try:
            os.unlink(tmp, dir_fd=fd)
        except FileNotFoundError:
            pass
        raise


def _nome_ancora(issue, serie, destino):
    base = f"ancora-{issue}-{codificar_serie(serie)}"
    return f"{base}.json" if destino == "local" else f"{base}-{destino}.json"


def _nome_registro_snapshot(issue, serie, destino):
    return f"snapshot-{issue}-{codificar_serie(serie)}-{destino}.json"


def ler_ancora(raiz, issue, serie, destino="local"):
    """(âncora, bytes) ou (None, None). Âncora ilegível ou fora do formato: corrompido."""
    fd = _abrir_dir_seguro(raiz, ["fabrica", "revisoes"])
    try:
        dados = ler_relativo(fd, _nome_ancora(issue, serie, destino), MAX_OBJETO)
    finally:
        os.close(fd)
    if dados is None:
        return None, None
    try:
        anc = carregar_bytes(dados, MAX_OBJETO)
        ok = (isinstance(anc, dict) and anc.get("kind") == "review_ancora" and anc.get("version") == 1
              and anc.get("issue") == issue and anc.get("serie") == serie
              and isinstance(anc.get("maior"), dict) and isinstance(anc.get("tentativas"), list)
              and all(isinstance(t, list) and len(t) == 3 and isinstance(t[0], int) and isinstance(t[1], int)
                      and isinstance(t[2], str) for t in anc["tentativas"])
              and anc.get("sha256_conjunto") == _sha_conjunto([tuple(t) for t in anc["tentativas"]])
              and isinstance(anc.get("ponteiros", []), list)
              and all(isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p)
                      for p in anc.get("ponteiros", []))
              and anc.get("inicio", INICIO_SEM_PROVA) in INICIOS_ANCORA)
    except ErroJson:
        ok = False
    if not ok:
        raise Falha(EXIT_CORROMPIDO, "âncora ilegível ou fora do formato")
    return anc, dados


def _tip_avanca(raiz, antigo, novo):
    """O tip da âncora só anda para a frente: vale o novo se não havia antigo,
    se é o mesmo ou se descende do antigo. Atualização antiga (ancestral) ou
    sem prova de descendência mantém o antigo (a dúvida não regride a âncora)."""
    if novo is None or antigo is None or novo == antigo:
        return novo if novo is not None else antigo
    try:
        trabalho = _repo_trabalho(raiz)
        if git_existe(trabalho, antigo) and git_existe(trabalho, novo) \
                and git_ancestral(trabalho, antigo, novo) is True:
            return novo
    except Falha:
        pass
    return antigo


# Início da âncora (D39 da SPEC-262): `ausente-comprovado` quando a série começou sem
# histórico; `sem-ancora-previa` quando a âncora foi criada sobre um histórico já existente.
# A âncora antiga sem o campo vale como `sem-ancora-previa` (conservador), e as atualizações
# preservam o início: nem uma segunda leitura nem um `put` seguinte o tornam comprovado.
INICIO_COMPROVADO, INICIO_SEM_PROVA = "ausente-comprovado", "sem-ancora-previa"
INICIOS_ANCORA = (INICIO_COMPROVADO, INICIO_SEM_PROVA)


def inicio_da_ancora(anc):
    return (anc or {}).get("inicio", INICIO_SEM_PROVA)


def _montar_ancora(issue, serie, destino, atuais, anterior, tip, ponteiros=None, raiz=None, inicio=None):
    """Âncora = união das tentativas e dos ponteiros já vistos e dos presentes:
    uma tentativa ancorada nunca sai dela, a marca d'água nunca diminui e o
    tip nunca recua. Um ponteiro com o mesmo caminho e outro SHA-256 não
    substitui o visto primeiro (o conflito aparece na comparação do gate).
    O `inicio` vem da âncora anterior; só a primeira gravação o recebe (D39)."""
    tent = {(r, t): sha for r, t, sha in (anterior["tentativas"] if anterior else [])}
    for chave, sha in atuais.items():
        if tent.setdefault(chave, sha) != sha:
            raise Falha(EXIT_CORROMPIDO, f"a tentativa r{chave[0]}t{chave[1]} ancorada tem outro conteúdo")
    pares = sorted((r, t, sha) for (r, t), sha in tent.items())
    maior = max(tent) if tent else None
    pont = {c: sh for c, sh in ((anterior or {}).get("ponteiros") or [])}
    for p in ponteiros or []:
        pont.setdefault(p["caminho"], p["sha256"])
    antigo = (anterior or {}).get("tip")
    return {"kind": "review_ancora", "version": 1, "issue": issue, "serie": serie, "fonte": destino,
            "maior": {"rodada": maior[0], "tentativa": maior[1]} if maior else None,
            "envelopes": len(pares), "tentativas": [list(p) for p in pares],
            "sha256_conjunto": _sha_conjunto(pares),
            "ponteiros": [[c, sh] for c, sh in sorted(pont.items())],
            "tip": _tip_avanca(raiz, antigo, tip) if raiz else (tip if tip is not None else antigo),
            "inicio": inicio_da_ancora(anterior) if anterior else (inicio or INICIO_SEM_PROVA)}


def atualizar_ancora(raiz, issue, serie, destino, envs, tip=None, ponteiros=None, inicio=None):
    """Grava a âncora da série (só o store escreve). Leitura, união e gravação
    dentro da trava da série (D26); a gravação é uma substituição atômica."""
    with trava_serie(raiz, issue, serie):
        anterior, _ = ler_ancora(raiz, issue, serie, destino)
        atuais = {_chave(e): sha256_hex(canonico(e)) for e in envs}
        nova = _montar_ancora(issue, serie, destino, atuais, anterior, tip, ponteiros, raiz, inicio)
        _exigir_trava(raiz, issue, serie)
        fd = _abrir_dir_seguro(raiz, ["fabrica", "revisoes"])
        try:
            _gravar_atomico(fd, _nome_ancora(issue, serie, destino), canonico(nova))
        finally:
            os.close(fd)
        return nova


def ler_reservas(raiz, issue, serie):
    """Reservas da série. Arquivo fora do formato: corrompido."""
    fd = _abrir_dir_seguro(raiz, ["fabrica", "revisoes", f"issue-{issue}", f"serie-{codificar_serie(serie)}",
                                  "reservas"])
    try:
        saida = []
        for nome in sorted(os.listdir(fd)):
            if not nome.endswith(".json") or nome.startswith("."):
                continue
            dados = ler_relativo(fd, nome, MAX_OBJETO)
            erros = Erros()
            try:
                res = carregar_bytes(dados, MAX_OBJETO)
                checar(res, RESERVA, "reserva", erros)
            except ErroJson:
                erros.add("json", "reserva ilegível")
            if erros or res.get("version") != 1 or res["nonce"] + ".json" != nome \
                    or res["issue"] != issue or res["serie"] != serie:
                raise Falha(EXIT_CORROMPIDO, f"reserva fora do formato: {nome}")
            saida.append(res)
        return saida
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# Reservas e máquina de estados (D13 da SPEC-262, D14 da SPEC-134)
#
#   reservada -> lancada -> concluida -> persistindo -> persistida -> fechada
#   qualquer estado aberto -> abandonada (só `store reconcile`)
#
# Toda mudança acontece dentro da trava da série, com substituição atômica do
# arquivo da reserva. Repetir o estado atual é um no-op; pular, voltar ou sair
# de `fechada` e `abandonada` é erro (EXIT_CONFLITO). Uma interrupção deixa a
# reserva no último estado gravado, sempre aberto (pendente), então nunca
# restaura uma autorização anterior. Arquivos laterais, fora do formato fixado
# da reserva: `<nonce>.bruto` (SHA-256 do bruto custodiado) e `<nonce>.motivo`.
# ---------------------------------------------------------------------------

ORDEM_RESERVA = ("reservada", "lancada", "concluida", "persistindo", "persistida", "fechada")
RE_NONCE = re.compile(r"^[0-9a-f]{32}$")


def _dir_reservas(raiz, issue, serie):
    return _abrir_dir_seguro(raiz, ["fabrica", "revisoes", f"issue-{issue}",
                                    f"serie-{codificar_serie(serie)}", "reservas"])


def _agora_utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _ler_lateral(raiz, issue, serie, nome):
    fd = _dir_reservas(raiz, issue, serie)
    try:
        dados = ler_relativo(fd, nome, 4096)
    finally:
        os.close(fd)
    return dados.decode("utf-8", "replace").strip() if dados is not None else None


def _gravar_lateral(raiz, issue, serie, nome, texto):
    """Escrita exclusiva e idempotente; conteúdo diferente é conflito."""
    _exigir_trava(raiz, issue, serie)
    fd = _dir_reservas(raiz, issue, serie)
    try:
        escrever_exclusivo(fd, nome, (texto + "\n").encode())
    finally:
        os.close(fd)


def reserva_por_nonce(raiz, issue, serie, nonce):
    if not RE_NONCE.match(nonce or ""):
        raise Falha(EXIT_USO, "nonce deve ter 32 hexadecimais minúsculos")
    for r in ler_reservas(raiz, issue, serie):
        if r["nonce"] == nonce:
            return r
    raise Falha(EXIT_USO, f"não há reserva {nonce} na série")


def sha_objeto(obj):
    return sha256_hex(canonico(obj))


def hash_previo(entrada):
    previa = {k: v for k, v in entrada.items() if k not in ("entrada_sha256", "observacao_execucao")}
    previa["execucao"] = None
    observacao = entrada.get("observacao_execucao") or {}
    if "politica_previa" in observacao:
        previa["politica_publicacao"] = observacao["politica_previa"]
    return sha_objeto(previa)


def identidade_arvore(repo):
    def ler(args):
        return git(args, cwd=repo).stdout.decode().strip()

    return {"head": ler(["rev-parse", "HEAD"]), "serie": ler(["branch", "--show-current"]),
            "limpa": not ler(["status", "--porcelain=v1", "--untracked-files=all"])}


def vincular_entrada(reserva, preparo):
    if reserva.get("preparo_sha256") != sha_objeto(preparo):
        raise Falha(EXIT_CONFLITO, "preparo divergente da reserva")
    return dict(preparo, nonce=reserva["nonce"], rodada=reserva["rodada"], tentativa=reserva["tentativa"])


def conferir_vinculo(reserva, entrada, previa=False):
    if entrada is None or any(entrada.get(k) != reserva[k] for k in
                              ("nonce", "issue", "serie", "rodada", "tentativa")):
        raise Falha(EXIT_CONFLITO, "entrada-divergente: identidade da reserva")
    if previa:
        preparo = dict(entrada, nonce=None, tentativa=None)
        if entrada["execucao"] is not None or reserva.get("preparo_sha256") != sha_objeto(preparo):
            raise Falha(EXIT_CONFLITO, "entrada-divergente: conteúdo preparado")
    elif (not reserva.get("entrada_sha256") or
          reserva["entrada_sha256"] != entrada.get("entrada_sha256") or
          reserva["entrada_sha256"] != hash_previo(entrada)):
        raise Falha(EXIT_CONFLITO, "entrada-divergente: conteúdo entregue ao julgador")


def projecao_execucao(ext, reserva):
    ref = referencia_evidencia(ext, reserva)
    ee = ext.get("entrada_execucao") if isinstance(ext, dict) else None
    if (ref is None or not isinstance(ee, dict) or set(ee) != {"fonte", "id", "status"}
            or ext.get("status") != ee["status"] or ext.get("entrada_sha256") != reserva.get("entrada_sha256")):
        raise Falha(EXIT_CONFLITO, "execucao-inconsistente: status, reserva ou entrada entregue")
    dims = ext.get("dimensoes")
    if not isinstance(dims, dict):
        raise Falha(EXIT_CONFLITO, "execucao-inconsistente: dimensões ausentes")
    identidade = dims.get("identidade")
    if ee["status"] is None:
        esperados = (None, None)
    else:
        id_observado = identidade.get("valor") if isinstance(identidade, dict) else None
        esperados = (id_observado, f"{ext.get('harness')}:artefato-nativo")
    if (ee["id"], ee["fonte"]) != esperados:
        raise Falha(EXIT_CONFLITO, "execucao-inconsistente: agente ou fonte divergem da observação")
    if (not ref["sessao"] or not ref["artefato_sha256"] or
            (ee["status"] == "succeeded" and (not ee["id"] or not ee["fonte"] or not ref["bruto_sha256"]))):
        raise Falha(EXIT_CONFLITO, "execucao-inconsistente: prova de conclusão incompleta")
    return dict(ee, evidencia=ref)


def fatos_execucao(ext, arvore, politica_previa, pr_confere):
    dims = ext["dimensoes"]
    obs = {"arvore": arvore, "pr_confere": pr_confere,
           "sintetica": dims["sessao"]["natureza"] != "nativa-observada",
           "politica_previa": politica_previa}
    for nome in ("runtime_observado", "modelo_configurado", "modelo_observado"):
        dim = dims.get(nome)
        dim = dim if isinstance(dim, dict) else {}
        valor = dim.get("valor")
        if isinstance(valor, list):
            valor = valor[0] if len(valor) == 1 else None
        obs[nome] = {"valor": valor, "fonte": dim.get("fonte") if valor is not None else None}
    if "comandos" in ext:
        obs["comandos"] = ext["comandos"]
    if "consumo" in ext:
        obs["consumo"] = ext["consumo"]
    return obs


def _conferir_transicao(res, novo, envelope_sha256=None, entrada_sha256=None):
    atual = res["estado"]
    if envelope_sha256 and res.get("envelope_sha256") not in (None, envelope_sha256):
        raise Falha(EXIT_CONFLITO, "a reserva já aponta para outro envelope")
    if atual == novo:
        if entrada_sha256 and entrada_sha256 != res.get("entrada_sha256"):
            raise Falha(EXIT_CONFLITO, "a reserva já foi lançada com outra entrada")
        return
    if novo == "abandonada":
        ok = atual in RESERVA_ABERTA
    else:
        ok = atual in ORDEM_RESERVA and novo in ORDEM_RESERVA \
            and ORDEM_RESERVA.index(novo) == ORDEM_RESERVA.index(atual) + 1
    if not ok:
        raise Falha(EXIT_CONFLITO, f"transição inválida da reserva: {atual} -> {novo}")


def _transitar(raiz, res, novo, envelope_sha256=None, entrada_sha256=None):
    """Uma transição da tabela de D13, dentro da trava. Devolve a reserva."""
    _conferir_transicao(res, novo, envelope_sha256, entrada_sha256)
    if res["estado"] == novo:
        return res
    nova = dict(res, estado=novo)
    if novo == "lancada":
        nova["lancada_em"] = _agora_utc()
        if entrada_sha256:
            nova["entrada_sha256"] = entrada_sha256
    if envelope_sha256:
        nova["envelope_sha256"] = envelope_sha256
    _exigir_trava(raiz, res["issue"], res["serie"])
    fd = _dir_reservas(raiz, res["issue"], res["serie"])
    try:
        _gravar_atomico(fd, f"{res['nonce']}.json", canonico(nova))
    finally:
        os.close(fd)
    _falha_injetada(f"reserva-apos-{novo}")
    return nova


def _avancar(raiz, res, alvo, envelope_sha256=None):
    """Passo do `put`: avança até `alvo`; se a reserva já está nele ou além (repetição
    idempotente), só confere que o envelope declarado é o mesmo."""
    if ORDEM_RESERVA.index(res["estado"]) >= ORDEM_RESERVA.index(alvo):
        if envelope_sha256 and res.get("envelope_sha256") not in (None, envelope_sha256):
            raise Falha(EXIT_CONFLITO, "a reserva já aponta para outro envelope")
        return res
    return _transitar(raiz, res, alvo, envelope_sha256)


def _proxima_tentativa(envs, reservas, rodada):
    return max([e["tentativa"] for e in envs if e["rodada"] == rodada]
               + [r["tentativa"] for r in reservas if r["rodada"] == rodada], default=0) + 1


def _envelopes_para_reserva(raiz, remoto, issue, serie):
    if remoto:
        _, _, _, arquivos = abrir_remoto(raiz, remoto)
        return envelopes_da_serie(arquivos, issue, serie)
    return ler_locais(raiz, issue, serie)


def reservar(raiz, entrada, remoto=None, repo=None):
    """`store reserve`: aloca a tentativa com escrita exclusiva e grava `reservada`."""
    issue, serie, rodada = entrada["issue"], entrada["serie"], entrada["rodada"]
    with trava_serie(raiz, issue, serie):
        ler_ancora(raiz, issue, serie, destino_local(validar_remoto(remoto) if remoto else None))
        envs = _envelopes_para_reserva(raiz, remoto, issue, serie)
        reservas = ler_reservas(raiz, issue, serie)
        _conferir_serie(envs)
        nonce = entrada.get("nonce") or os.urandom(16).hex()
        if any(r["nonce"] == nonce for r in reservas):
            raise Falha(EXIT_CONFLITO, "já existe uma reserva com este nonce (use --retomar)")
        if any(e["projeto"] != entrada["projeto"] for e in envs):
            raise Falha(EXIT_CONFLITO, "a série pertence a outro projeto")
        if lacuna_de_rodadas(envs, rodada):
            raise Falha(EXIT_CONFLITO, f"lacuna nas rodadas: {lacuna_de_rodadas(envs, rodada)}")
        if envs and rodada < max(e["rodada"] for e in envs):
            raise Falha(EXIT_CONFLITO, f"rodada {rodada} abaixo da maior já guardada")
        proxima = _proxima_tentativa(envs, reservas, rodada)
        pedida = entrada.get("tentativa")
        if pedida is not None and (any(_chave(e) == (rodada, pedida) for e in envs)
                                   or any((r["rodada"], r["tentativa"]) == (rodada, pedida) for r in reservas)):
            raise Falha(EXIT_CONFLITO, f"a tentativa r{rodada}t{pedida} já foi reservada ou guardada")
        abertas = [r for r in reservas if r["estado"] in RESERVA_ABERTA]
        if abertas:
            raise Falha(EXIT_PENDENTE, f"reserva aberta ({abertas[0]['nonce']}): só a reconciliação a fecha")
        if pedida is not None and pedida != proxima:
            raise Falha(EXIT_CONFLITO, f"a próxima tentativa da rodada {rodada} é {proxima}, não {pedida}")
        if proxima > 999:
            raise Falha(EXIT_LIMITE, "tentativas demais na rodada")
        res = {"kind": "review_reserva", "version": 1, "nonce": nonce, "issue": issue, "serie": serie,
               "rodada": rodada, "tentativa": proxima, "estado": "reservada", "envelope_sha256": None}
        if entrada.get("preparo"):
            conferir_modalidades(entrada, repo)
            if identidade_arvore(repo) != {"head": entrada["head"], "serie": serie, "limpa": True}:
                raise Falha(EXIT_CONFLITO, "arvore-divergente: antes da reserva")
            if any(entrada.get(k) is not None for k in ("nonce", "tentativa", "execucao", "entrada_sha256")):
                raise Falha(EXIT_CONFLITO, "reserve recebe o preparo antes da vinculação")
            res["preparo_sha256"] = sha_objeto(entrada)
        _exigir_trava(raiz, issue, serie)
        fd = _dir_reservas(raiz, issue, serie)
        try:
            escrever_exclusivo(fd, f"{nonce}.json", canonico(res))
        finally:
            os.close(fd)
        _falha_injetada("reserva-apos-reservada")
        return res


def _custodiar_bruto(raiz, issue, serie, nonce, bruto):
    """Copia o bruto para a custódia local (nunca enviado). Com padrão de segredo,
    só o SHA-256 fica, marcado `segredo`: o bruto não é guardado (D17) e o `put`
    recebe o bruto de novo para registrar a recusa."""
    sha = sha256_hex(bruto)
    segredo = bool(SEGREDOS.search(bruto.decode("utf-8", "replace")))
    if not segredo:
        guardar_bruto(raiz, {"issue": issue, "sha256_bruto": sha}, bruto)
    _falha_injetada("reserva-apos-bruto")
    _gravar_lateral(raiz, issue, serie, f"{nonce}.bruto", f"{sha} segredo" if segredo else sha)
    return sha


def bruto_da_reserva(raiz, res):
    """(sha, segredo, bytes|None) do bruto custodiado, ou None sem custódia."""
    txt = _ler_lateral(raiz, res["issue"], res["serie"], f"{res['nonce']}.bruto")
    if txt is None:
        return None
    sha, _, marca = txt.partition(" ")
    if not RE_HEX64.match(sha):
        raise Falha(EXIT_CORROMPIDO, "registro do bruto da reserva fora do formato")
    if marca == "segredo":
        return sha, True, None
    fd = _abrir_dir_seguro(raiz, ["fabrica", "revisoes-brutos", f"issue-{res['issue']}"])
    try:
        dados = ler_relativo(fd, f"{sha}.bruto", MAX_BRUTO)
    finally:
        os.close(fd)
    if dados is None or sha256_hex(dados) != sha:
        raise Falha(EXIT_CORROMPIDO, "o bruto custodiado da reserva sumiu ou mudou")
    return sha, False, dados


# ---------------------------------------------------------------------------
# Classificação e evidência de execução custodiadas na reserva (D38 e D40)
#
# Na passagem a `concluida`, as entradas da classificação já existem (o review_input
# com a execução e a saída do `classify`). A custódia guarda, em arquivos laterais
# fora do formato publicado da reserva e com escrita exclusiva:
#   <nonce>.classificacao  classificação canônica e SHA-256, SHA-256 da entrada
#                          canônica e o contexto (tentativas anteriores à reservada);
#   <nonce>.execucao       a referência compacta da evidência de execução (D40).
# O `put --reserva` usa o que foi custodiado, sem novo julgamento nem novo `classify`,
# e recalcula a classificação sobre o contexto fixado (o hash prova só a custódia).
# ---------------------------------------------------------------------------

CAMPOS_CLASSIFICACAO_CUSTODIADA = {"kind", "version", "nonce", "issue", "serie", "rodada", "tentativa",
                                   "entrada_sha256", "contexto", "classificacao", "classificacao_sha256"}


def contexto_da_tentativa(envs, rodada, tentativa):
    """Tentativas anteriores à `(rodada, tentativa)`, com o SHA-256 de cada envelope e do conjunto."""
    pares = sorted((e["rodada"], e["tentativa"], sha256_hex(canonico(e))) for e in envs
                   if _chave(e) < (rodada, tentativa))
    return {"tentativas": [list(p) for p in pares], "sha256_conjunto": _sha_conjunto(pares)}


def _ler_lateral_json(raiz, issue, serie, nome):
    fd = _dir_reservas(raiz, issue, serie)
    try:
        dados = ler_relativo(fd, nome, MAX_OBJETO)
    finally:
        os.close(fd)
    if dados is None:
        return None
    try:
        return carregar_bytes(dados, MAX_OBJETO)
    except ErroJson:
        raise Falha(EXIT_CORROMPIDO, f"custódia ilegível: {nome}")


def _gravar_lateral_json(raiz, issue, serie, nome, obj):
    """Escrita exclusiva e idempotente (mesmo conteúdo canônico); diferente é conflito."""
    _exigir_trava(raiz, issue, serie)
    fd = _dir_reservas(raiz, issue, serie)
    try:
        escrever_exclusivo(fd, nome, canonico(obj))
    finally:
        os.close(fd)


def ler_classificacao_custodiada(raiz, res):
    """A classificação custodiada da reserva (D38), ou None se a reserva não tem. Adulterada,
    incompleta ou de outra tentativa: corrompida (4), e a reserva fica aberta."""
    doc = _ler_lateral_json(raiz, res["issue"], res["serie"], f"{res['nonce']}.classificacao")
    if doc is None:
        return None
    ctx = doc.get("contexto") if isinstance(doc, dict) else None
    try:
        ok = (isinstance(doc, dict) and set(doc) == CAMPOS_CLASSIFICACAO_CUSTODIADA
              and doc["kind"] == "review_classificacao_custodiada" and doc["version"] == 1
              and all(doc[k] == res[k] for k in ("nonce", "issue", "serie", "rodada", "tentativa"))
              and isinstance(doc["entrada_sha256"], str) and bool(RE_HEX64.match(doc["entrada_sha256"]))
              and isinstance(ctx, dict) and set(ctx) == {"tentativas", "sha256_conjunto"}
              and isinstance(ctx["tentativas"], list)
              and all(isinstance(t, list) and len(t) == 3 and isinstance(t[0], int) and isinstance(t[1], int)
                      and isinstance(t[2], str) for t in ctx["tentativas"])
              and ctx["sha256_conjunto"] == _sha_conjunto([tuple(t) for t in ctx["tentativas"]])
              and isinstance(doc["classificacao"], dict)
              and doc["classificacao_sha256"] == sha256_hex(canonico(doc["classificacao"])))
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise Falha(EXIT_CORROMPIDO, "a classificação custodiada da reserva está adulterada, incompleta "
                                     "ou é de outra tentativa")
    return doc


def ler_execucao_custodiada(raiz, res):
    """A referência da evidência de execução custodiada (D40), ou None. Fora do formato ou de
    outra tentativa: corrompida (4)."""
    doc = _ler_lateral_json(raiz, res["issue"], res["serie"], f"{res['nonce']}.execucao")
    if doc is None:
        return None
    ref = doc.get("referencia") if isinstance(doc, dict) else None
    erros = Erros()
    if isinstance(ref, dict):
        checar(ref, EVIDENCIA_EXECUCAO, "referencia", erros)
    ok = (isinstance(doc, dict) and set(doc) == {"kind", "version", "referencia"}
          and doc["kind"] == "review_execucao_custodiada" and doc["version"] == 1
          and isinstance(ref, dict) and not erros
          and (ref["nonce"], ref["rodada"], ref["tentativa"]) == (res["nonce"], res["rodada"], res["tentativa"]))
    if not ok:
        raise Falha(EXIT_CORROMPIDO, "a evidência de execução custodiada da reserva está adulterada, incompleta "
                                     "ou é de outra tentativa")
    return ref


def _custodias_da_conclusao(raiz, res, bruto, entrada, classificacao, execucao, remoto):
    """Monta (sem gravar) os arquivos laterais de D38 e D40. Tudo é conferido antes da primeira
    escrita: uma recusa não deixa custódia parcial nova."""
    docs, ref = [], None
    if execucao is not None:
        ref = referencia_evidencia(execucao, res)
        if ref is None:
            raise Falha(EXIT_CONFLITO, "a evidência de execução não é desta reserva (nonce) ou está fora do formato")
        if ref["bruto_sha256"] is not None and ref["bruto_sha256"] != sha256_hex(bruto):
            raise Falha(EXIT_CONFLITO, "a evidência de execução cita outro bruto que o custodiado")
        docs.append((f"{res['nonce']}.execucao", {"kind": "review_execucao_custodiada", "version": 1,
                                                    "referencia": ref}))
    if classificacao is not None:
        if entrada is None:
            raise Falha(EXIT_USO, "--classificacao na custódia exige --entrada")
        if (entrada["issue"], entrada["serie"], entrada["rodada"]) != (res["issue"], res["serie"], res["rodada"]) \
                or entrada.get("tentativa") not in (None, res["tentativa"]) \
                or entrada.get("nonce") not in (None, res["nonce"]):
            raise Falha(EXIT_CONFLITO, "a entrada não corresponde à reserva (série, rodada, tentativa ou nonce)")
        ev = (entrada.get("execucao") or {}).get("evidencia")
        if (ref is not None or ev is not None) and canonico(ev) != canonico(ref):
            raise Falha(EXIT_CONFLITO, "a referência da evidência de execução da entrada difere da custodiada")
        envs = _envelopes_para_reserva(raiz, remoto, res["issue"], res["serie"])
        docs.append((f"{res['nonce']}.classificacao", {
            "kind": "review_classificacao_custodiada", "version": 1, "nonce": res["nonce"],
            "issue": res["issue"], "serie": res["serie"], "rodada": res["rodada"], "tentativa": res["tentativa"],
            "entrada_sha256": sha256_hex(canonico(entrada)),
            "contexto": contexto_da_tentativa(envs, res["rodada"], res["tentativa"]),
            "classificacao": classificacao, "classificacao_sha256": sha256_hex(canonico(classificacao))}))
    return docs


# ---------------------------------------------------------------------------
# Tentativa inválida sem bruto (D43)
#
# A reserva `lancada` cujo `extract` não produziu bruto só passa a `concluida` com todas as
# condições da D43: atribuição inequívoca, retorno positivo à sessão pai, artefato custodiado
# e relido pelo mesmo leitor, candidato único, falha da lista fechada e recuperação idempotente.
# A custódia guarda o bruto vazio, a referência D40 (`<nonce>.execucao`, com o SHA-256 do
# artefato e sem bruto) e, fora do formato publicado, `<nonce>.artefato`: a cópia do artefato
# nativo (0600, escrita exclusiva, nunca publicada). O motivo não é guardado: o `put --reserva`
# relê a cópia pelo mesmo leitor e grava o envelope `malformado` com `execucao-sem-bruto`.
# Sem alguma condição, a reserva fica `lancada` e só a reconciliação humana a fecha.
# ---------------------------------------------------------------------------

SHA256_VAZIO = hashlib.sha256(b"").hexdigest()
_LEITOR_EXECUCAO = []


def leitor_execucao():
    """O módulo `review-execution.py` ao lado deste script: a D43 relê o artefato com o mesmo
    leitor do `extract` (uma implementação só)."""
    if not _LEITOR_EXECUCAO:
        caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "review-execution.py")
        spec = importlib.util.spec_from_file_location("fabrica_review_execution", caminho)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _LEITOR_EXECUCAO.append(mod)
    return _LEITOR_EXECUCAO[0]


def _nao_d43(motivo):
    return Falha(EXIT_PENDENTE, f"a D43 não se aplica: {motivo}; a reserva fica lancada e só a reconciliação a fecha")


def verificar_d43(res, execucao, artefato):
    """Confere as condições da D43 sobre a saída do `extract` e os bytes do artefato nativo.
    Devolve o motivo. Execução de outro nonce ou que não é do `extract`: 3.
    Qualquer condição ausente: 12, sem efeito."""
    rx = leitor_execucao()
    if not isinstance(execucao, dict) or execucao.get("kind") != "review_execucao":
        raise Falha(EXIT_CONFLITO, "--execucao não é a saída do extract")
    if execucao.get("nonce") != res["nonce"]:
        raise Falha(EXIT_CONFLITO, "a execução é de outro nonce que o da reserva")
    if execucao.get("harness") != "claude-code":
        raise _nao_d43("a D43 vale só para o leitor do Claude Code")
    if execucao.get("status") is not None:
        raise _nao_d43("o status da execução não é null")
    motivos = execucao.get("motivos")
    if not (isinstance(motivos, list) and motivos and all(isinstance(m, str) for m in motivos)
            and set(motivos) <= set(rx.MOTIVOS_SEM_BRUTO)):
        raise _nao_d43("os motivos da execução não são só da lista fechada")
    dims = execucao.get("dimensoes") if isinstance(execucao.get("dimensoes"), dict) else {}

    def valor(nome):
        d = dims.get(nome)
        return d.get("valor") if isinstance(d, dict) else None

    cust = valor("custodia") if isinstance(valor("custodia"), dict) else {}
    sha_t = cust.get("sha256_transcricao")
    if cust.get("sha256_bruto") is not None or not (isinstance(sha_t, str) and RE_HEX64.match(sha_t)):
        raise _nao_d43("a execução não tem o hash do artefato, ou tem bruto")
    agente, sessao, atrib = valor("identidade"), valor("sessao"), valor("reserva")
    if not (isinstance(agente, str) and agente and isinstance(sessao, str) and sessao):
        raise _nao_d43("atribuição ao agente ou à sessão não comprovada")
    lanc = rx.instante(res.get("lancada_em"))
    prim = rx.instante(atrib.get("primeiro_timestamp")) if isinstance(atrib, dict) else None
    if not (isinstance(atrib, dict) and atrib.get("nonce") == res["nonce"] and lanc is not None
            and atrib.get("lancada_em") == res["lancada_em"] and prim is not None and prim > lanc):
        raise _nao_d43("atribuição à reserva lancada não comprovada")
    uni, conc, trunc = valor("unicidade"), valor("conclusao"), valor("truncamento")
    if not (isinstance(uni, dict) and uni.get("subagentes") == 1):
        raise _nao_d43("candidato único não comprovado")
    if not (isinstance(conc, dict) and conc.get("retorno_ao_pai") is True):
        raise _nao_d43("sem encerramento positivo (retorno à sessão pai)")
    if not (isinstance(trunc, dict) and trunc.get("artefato_truncado") is False):
        raise _nao_d43("completude do artefato não comprovada")
    if len(artefato) > MAX_BRUTO:
        raise _nao_d43("artefato acima do limite da custódia")
    if sha256_hex(artefato) != sha_t:
        raise _nao_d43("o artefato informado não é o da execução (SHA-256 diferente)")
    at = rx.atribuicao_do_artefato(artefato, res["nonce"])
    if at is None or at["motivo"] is None or set(motivos) != {at["motivo"]} or at["agente"] != agente \
            or at["sessao"] != sessao or at["primeiro_timestamp"] != atrib.get("primeiro_timestamp"):
        raise _nao_d43("a releitura do artefato não reproduz a atribuição e o motivo da execução")
    return at["motivo"]


def _custodiar_artefato(raiz, issue, serie, nonce, artefato):
    _exigir_trava(raiz, issue, serie)
    fd = _dir_reservas(raiz, issue, serie)
    try:
        escrever_exclusivo(fd, f"{nonce}.artefato", artefato)
    finally:
        os.close(fd)
    _falha_injetada("reserva-apos-artefato")


def _artefato_custodiado(raiz, res):
    fd = _dir_reservas(raiz, res["issue"], res["serie"])
    try:
        return ler_relativo(fd, f"{res['nonce']}.artefato", MAX_BRUTO)
    finally:
        os.close(fd)


def ler_sem_bruto(raiz, res):
    """O motivo da tentativa sem bruto da reserva (D43), ou None se ela não tem a cópia do
    artefato. A cópia vale só com a referência D40 custodiada sem bruto e com o mesmo SHA-256,
    e com a releitura pelo mesmo leitor reproduzindo uma falha da lista fechada; senão,
    corrompida (4), e a reserva fica aberta."""
    dados = _artefato_custodiado(raiz, res)
    if dados is None:
        return None
    ref = ler_execucao_custodiada(raiz, res)
    if ref is None or ref["bruto_sha256"] is not None or ref["artefato_sha256"] != sha256_hex(dados):
        raise Falha(EXIT_CORROMPIDO, "a cópia custodiada do artefato não é a da evidência de execução da reserva")
    at = leitor_execucao().atribuicao_do_artefato(dados, res["nonce"])
    if at is None or at["motivo"] is None:
        raise Falha(EXIT_CORROMPIDO, "a releitura da cópia custodiada não reproduz a tentativa sem bruto")
    return at["motivo"]


def marcar_reserva(raiz, issue, serie, nonce, estado, bruto=None, entrada=None, classificacao=None,
                   execucao=None, remoto=None, artefato=None, repo=None):
    """`store reserve --marcar lancada|concluida`. Na passagem a `concluida`, custodia
    também a classificação (D38) e a referência da evidência de execução (D40), se dadas.
    Com `artefato` (`--sem-bruto`), é a passagem da D43: sem bruto, só com todas as condições."""
    with trava_serie(raiz, issue, serie):
        res = reserva_por_nonce(raiz, issue, serie, nonce)
        extras = classificacao is not None or execucao is not None or artefato is not None
        if extras and estado != "concluida":
            raise Falha(EXIT_USO, "a classificação e a evidência de execução só são custodiadas em --marcar concluida")
        if extras and res["estado"] not in ("lancada", "concluida"):
            raise Falha(EXIT_CONFLITO, f"a custódia da classificação vale só antes do put (reserva {res['estado']})")
        _conferir_transicao(res, estado)
        sha_entrada = None
        if res.get("preparo_sha256"):
            conferir_vinculo(res, entrada, previa=estado == "lancada")
            if estado == "lancada":
                arvore = identidade_arvore(repo)
                if arvore != {"head": entrada["head"], "serie": serie, "limpa": True}:
                    raise Falha(EXIT_CONFLITO, "arvore-divergente: antes do lançamento")
                if procurar_segredo(entrada):
                    raise SegredoEncontrado()
                sha_entrada = sha_objeto(entrada)
                _conferir_transicao(res, estado, entrada_sha256=sha_entrada)
                _gravar_lateral_json(raiz, issue, serie, f"{nonce}.entrada-previa", entrada)
            else:
                if not classificacao or not execucao or entrada.get("execucao") != projecao_execucao(execucao, res):
                    raise Falha(EXIT_CONFLITO, "execucao-inconsistente: falta extração ou classificação vinculada")
                obs = entrada.get("observacao_execucao") or {}
                previa = _ler_lateral_json(raiz, issue, serie, f"{nonce}.entrada-previa")
                if not previa or sha_objeto(previa) != res["entrada_sha256"]:
                    raise Falha(EXIT_CORROMPIDO, "entrada entregue ausente ou alterada na custódia")
                if (not obs.get("arvore") or fatos_execucao(execucao, obs["arvore"], previa["politica_publicacao"], obs.get("pr_confere")) != obs
                        or entrada["preparo"]["harness"] != execucao.get("harness")):
                    raise Falha(EXIT_CONFLITO, "execucao-inconsistente: observação pós-execução divergente")
                if procurar_segredo(entrada):
                    raise SegredoEncontrado()
        elif entrada and entrada.get("preparo"):
            raise Falha(EXIT_CONFLITO, "tentativa formal exige reserva formal")
        if estado == "concluida":
            sem_bruto = artefato is not None
            if sem_bruto:
                if bruto is not None:
                    raise Falha(EXIT_USO, "--sem-bruto não aceita --bruto")
                if execucao is None or entrada is None or classificacao is None:
                    raise Falha(EXIT_USO, "--sem-bruto exige --execucao, --artefato, --entrada e --classificacao")
                verificar_d43(res, execucao, artefato)
                bruto = b""
            if bruto is None:
                raise Falha(EXIT_USO, "--marcar concluida exige --bruto")
            docs = _custodias_da_conclusao(raiz, res, bruto, entrada, classificacao, execucao, remoto)
            if res["estado"] == "concluida" and sem_bruto != (ler_sem_bruto(raiz, res) is not None):
                raise Falha(EXIT_CONFLITO, "a reserva já foi concluída de outro modo (com ou sem bruto)")
            if not sem_bruto and _artefato_custodiado(raiz, res) is not None:
                raise Falha(EXIT_CONFLITO, "a reserva já começou a passagem sem bruto (D43): repita-a ou reconcilie")
            if sem_bruto:
                _custodiar_artefato(raiz, issue, serie, nonce, artefato)
            if res["estado"] == "lancada":
                _custodiar_bruto(raiz, issue, serie, nonce, bruto)
            elif res["estado"] == "concluida":
                custodiado = bruto_da_reserva(raiz, res)
                if custodiado is None or custodiado[0] != sha256_hex(bruto):
                    raise Falha(EXIT_CONFLITO, "a reserva já tem outro bruto custodiado")
            if res.get("preparo_sha256"):
                docs.append((f"{nonce}.entrada-final", entrada))
            for nome, doc in docs:
                _gravar_lateral_json(raiz, issue, serie, nome, doc)
                _falha_injetada(f"reserva-apos-{nome.split('.')[-1]}")
        return _transitar(raiz, res, estado, entrada_sha256=sha_entrada)


def retomar_reserva(raiz, issue, serie, nonce, artefato=None, bruto=None):
    """`store reserve --retomar`: recuperação da tabela de D13. Devolve (reserva, ação, saída)."""
    with trava_serie(raiz, issue, serie):
        res = reserva_por_nonce(raiz, issue, serie, nonce)
        est = res["estado"]
        if est == "reservada":
            return res, "lancar", EXIT_OK
        if est == "lancada":
            if artefato == "achado" and res.get("preparo_sha256"):
                return res, "extrair-e-concluir", EXIT_PENDENTE
            if artefato == "achado":
                if bruto is None:
                    raise Falha(EXIT_USO, "--artefato achado exige --bruto")
                return marcar_reserva(raiz, issue, serie, nonce, "concluida", bruto), "put", EXIT_OK
            return res, "reconciliar", EXIT_PENDENTE
        if est == "concluida":
            if bruto_da_reserva(raiz, res) is None:
                raise Falha(EXIT_CORROMPIDO, "reserva concluida sem bruto custodiado")
            return res, "put", EXIT_OK
        if est in ("persistindo", "persistida"):
            return res, "put", EXIT_OK
        if est == "fechada":
            return res, "nenhuma", EXIT_OK
        raise Falha(EXIT_CONFLITO, "reserva abandonada: reserve de novo")


def reconciliar(raiz, issue, serie, nonce, motivo):
    """`store reconcile`: só fecha a reserva como `abandonada`. Não cria resultado,
    não autoriza, não reinicia orçamento: nenhum envelope nem a âncora mudam; o
    registro mínimo é a própria reserva, que entra nas transições do gate."""
    if not motivo or len(motivo) > 500 or RE_CONTROLE_ESTRITO.search(motivo) or not motivo.strip():
        raise Falha(EXIT_USO, "--motivo deve ter de 1 a 500 caracteres, sem controle")
    if SEGREDOS.search(motivo):
        raise Falha(EXIT_LIMITE, "o motivo contém um padrão de segredo")
    with trava_serie(raiz, issue, serie):
        res = reserva_por_nonce(raiz, issue, serie, nonce)
        if res["estado"] == "fechada":
            raise Falha(EXIT_CONFLITO, "a reserva já está fechada: não há o que reconciliar")
        _conferir_transicao(res, "abandonada")
        _gravar_lateral(raiz, issue, serie, f"{nonce}.motivo", motivo.strip())
        return _transitar(raiz, res, "abandonada")


def _conferir_serie(envs):
    """Consistência interna da série lida (várias séries, PRs ou chaves repetidas)."""
    series = {(e["projeto"]["repo_id"], e["issue"], e["serie"]) for e in envs}
    if len(series) > 1:
        raise Falha(EXIT_CORROMPIDO, "o histórico mistura séries diferentes")
    prs = {e["pr"] for e in envs if e["pr"] is not None}
    if len(prs) > 1:
        raise Falha(EXIT_CORROMPIDO, "a série tem mais de um PR")
    chaves = [_chave(e) for e in envs]
    if len(set(chaves)) != len(chaves):
        raise Falha(EXIT_CORROMPIDO, "tentativas repetidas no histórico")


def _abrir_remoto_snapshot(raiz, url, tip_ancorado):
    """Como `abrir_remoto`, mas devolve o estado em vez de falhar quando o tip
    voltou para um ancestral (rollback: desatualizado) ou foi reescrito."""
    real = validar_remoto(url)
    trabalho = _repo_trabalho(raiz)
    fd, visto = _tip_visto(raiz, real)
    os.close(fd)
    tip = buscar_remoto(trabalho, real)
    estado = None
    for ref in sorted({r for r in (visto, tip_ancorado) if r}):
        if tip is None:
            estado = "reescrito"
        elif ref != tip:
            if git_existe(trabalho, ref) and git_ancestral(trabalho, tip, ref) is True:
                estado = estado or "desatualizado"
            elif not git_existe(trabalho, ref) or git_ancestral(trabalho, ref, tip) is not True:
                estado = "reescrito"
    arquivos = verificar_cadeia(trabalho, tip)
    if tip and estado is None:
        _gravar_tip(raiz, trabalho, real, tip)
    return real, tip, arquivos, estado


def conferir_historico_ancorado(raiz, issue, serie, destino, envs, tip=None, remoto=False):
    """Confere o histórico lido pelo `store put`, `get` e `latest` contra a âncora (D19),
    com os mesmos estados do snapshot: tentativa ancorada ausente ou diferente é
    `corrompido` (4); tip remoto atrás do ancorado, `desatualizado` (13); tip fora da
    descendência, `reescrito` (8); histórico local sem âncora, `sem-ancora` (14). Um remoto
    sem âncora local não é `sem-ancora` (o snapshot a cria: `ok-sem-ancora-previa`)."""
    anc, _ = ler_ancora(raiz, issue, serie, destino)
    if anc is None:
        if envs and not remoto:
            raise Falha(EXIT_SEM_ANCORA, "o histórico local não tem âncora: só o `store snapshot` a reconstrói")
        return None
    if remoto and anc.get("tip") and tip != anc["tip"]:
        trabalho = _repo_trabalho(raiz)
        if tip is None or not git_existe(trabalho, anc["tip"]):
            raise Falha(EXIT_REESCRITO, "o tip remoto não contém o tip ancorado")
        if git_ancestral(trabalho, tip, anc["tip"]) is True:
            raise Falha(EXIT_DESATUALIZADO, "o remoto está atrás do tip ancorado (desatualizado)")
        if git_ancestral(trabalho, anc["tip"], tip) is not True:
            raise Falha(EXIT_REESCRITO, "o tip remoto não descende do tip ancorado")
    atuais = {_chave(e): sha256_hex(canonico(e)) for e in envs}
    ancorado = {(r, t): sha for r, t, sha in anc["tentativas"]}
    maior = (anc["maior"]["rodada"], anc["maior"]["tentativa"]) if anc["maior"] else None
    for chave, sha in ancorado.items():
        if atuais.get(chave) != sha:
            raise Falha(EXIT_CORROMPIDO, f"a tentativa ancorada r{chave[0]}t{chave[1]} falta ou foi alterada")
    for chave in atuais:
        if chave not in ancorado and maior and chave <= maior:
            raise Falha(EXIT_CORROMPIDO, f"a tentativa r{chave[0]}t{chave[1]} está fora da âncora")
    return anc


def produzir_snapshot(raiz, issue, serie, remoto, saida):
    with trava_serie(raiz, issue, serie):
        return _produzir_snapshot(raiz, issue, serie, remoto, saida)


def _produzir_snapshot(raiz, issue, serie, remoto, saida):
    """`store snapshot` (dentro da trava da série, D26): lê o histórico da série (registro local ou remoto), confere
    contra a âncora e as reservas, grava os envelopes e o manifesto em `saida` e
    registra na custódia qual execução produziu o snapshot vigente. Devolve o manifesto."""
    destino, tip, real, estados, motivos, envs = "local", None, None, set(), [], []
    anc, anc_bytes = None, None
    try:
        if remoto:
            real = validar_remoto(remoto)
            destino = destino_local(real)
        anc, anc_bytes = ler_ancora(raiz, issue, serie, destino)
        if remoto:
            real, tip, arquivos, est_remoto = _abrir_remoto_snapshot(raiz, remoto, (anc or {}).get("tip"))
            if est_remoto:
                estados.add(est_remoto)
                motivos.append(f"remoto-{est_remoto}")
            envs = envelopes_da_serie(arquivos, issue, serie)
        else:
            envs = ler_locais(raiz, issue, serie)
        _conferir_serie(envs)
    except Falha as f:
        if f.codigo == EXIT_NAO_AUTORIZADO:
            raise
        estados.add({EXIT_CORROMPIDO: "corrompido", EXIT_REESCRITO: "reescrito"}.get(f.codigo, "inacessivel"))
        motivos.append(f"leitura-{f.codigo}")
        envs = []
    atuais = {_chave(e): sha256_hex(canonico(e)) for e in envs}
    pendente_abandonadas = []
    reconciliadas = []
    if not estados:
        if anc is not None:
            ancorado = {(r, t): sha for r, t, sha in anc["tentativas"]}
            maior_anc = (anc["maior"]["rodada"], anc["maior"]["tentativa"]) if anc["maior"] else None
            for chave, sha in ancorado.items():
                if atuais.get(chave) != sha:
                    estados.add("corrompido")
                    motivos.append(f"ancorada-ausente-ou-diferente-r{chave[0]}t{chave[1]}")
            for chave in atuais:
                if chave not in ancorado and maior_anc and chave <= maior_anc:
                    estados.add("corrompido")
                    motivos.append(f"fora-da-ancora-r{chave[0]}t{chave[1]}")
            if _sha_conjunto([(r, t, s) for (r, t), s in atuais.items()]) != anc["sha256_conjunto"] \
                    and "corrompido" not in estados and not (set(atuais) - set(ancorado)):
                estados.add("corrompido")
                motivos.append("sha256-do-conjunto-diverge")
        saida_envs, validos = revalidar_serie(envs)
        if _por_rodada_ambiguo(saida_envs):
            estados.add("ambiguo")
        if lacuna_de_rodadas(envs):
            estados.add("lacuna")
        try:
            reservas = ler_reservas(raiz, issue, serie)
        except Falha:
            estados.add("corrompido")
            motivos.append("reserva-fora-do-formato")
            reservas = []
        if any(r["estado"] in RESERVA_ABERTA for r in reservas):
            estados.add("pendente")
        # reserva fechada com envelope declarado: o envelope precisa estar no histórico
        for r in reservas:
            if r["estado"] == "fechada" and r["envelope_sha256"] and r["envelope_sha256"] not in atuais.values():
                estados.add("corrompido")
                motivos.append(f"reserva-fechada-sem-envelope-{r['nonce'][:8]}")
        # ponteiros já vistos (D21): cada um precisa ter o envelope, com o mesmo SHA-256
        if anc is not None:
            for caminho, sha in anc.get("ponteiros", []):
                m = RE_PONTEIRO.search(caminho)
                if not m:
                    estados.add("corrompido")
                    motivos.append("ponteiro-ancorado-fora-do-formato")
                    continue
                chave = (int(m.group(1) or m.group(3)), int(m.group(2) or m.group(4)))
                if chave not in atuais:
                    estados.add("corrompido")
                    motivos.append(f"ponteiro-ancorado-sem-envelope-r{chave[0]}t{chave[1]}")
                elif atuais[chave] != sha:
                    estados.add("corrompido")
                    motivos.append(f"ponteiro-ancorado-conflitante-r{chave[0]}t{chave[1]}")
        pendente_abandonadas = sorted((r["rodada"], r["tentativa"]) for r in reservas if r["estado"] == "abandonada")
        for r in sorted(reservas, key=lambda x: (x["rodada"], x["tentativa"])):
            if r["estado"] == "abandonada":
                reconciliadas.append({"nonce": r["nonce"], "rodada": r["rodada"], "tentativa": r["tentativa"],
                                      "motivo": _ler_lateral(raiz, issue, serie, f"{r['nonce']}.motivo")})
        if anc is None and envs:
            if remoto and not estados:
                anc = atualizar_ancora(raiz, issue, serie, destino, envs, tip, inicio=INICIO_SEM_PROVA)
                anc_bytes = canonico(anc)
                estados.add("ok-sem-ancora-previa")
            else:
                estados.add("sem-ancora")
    estado = next((e for e in PRIORIDADE_ESTADO if e in estados), None)
    if estado is None:
        estado = "ok-sem-ancora-previa" if "ok-sem-ancora-previa" in estados else (
            "ausente-comprovado" if not envs and anc is None else "ok")
    if estado == "ok" and anc is not None and inicio_da_ancora(anc) != INICIO_COMPROVADO:
        # D39: a âncora começou sem prova histórica; continua assim em toda leitura seguinte
        estado = "ok-sem-ancora-previa"
        motivos.append("ancora-inicial-sem-prova-historica")
    # saída: pasta nova, só do dono
    pai = os.path.dirname(os.path.abspath(saida)) or "/"
    nome_saida = os.path.basename(os.path.abspath(saida))
    fd = _abrir_dir_seguro(pai, [nome_saida])
    try:
        if os.listdir(fd):
            raise Falha(EXIT_CONFLITO, "a pasta do snapshot já tem arquivos")
        arquivos = {}
        for e in sorted(envs, key=_chave):
            dados = canonico(e)
            escrever_exclusivo(fd, _nome_local(e), dados)
            arquivos[_nome_local(e)] = sha256_hex(dados)
        marca = max((_chave(e) for e in envs), default=None)
        manifesto = {
            "kind": "review_snapshot", "version": 1, "estado": estado, "motivos": sorted(set(motivos)),
            "execucao": {"id": os.urandom(16).hex(), "produtor": "review-result.py store snapshot"},
            "custodia": {"sha256": sha256_hex(os.path.realpath(raiz).encode())},
            "issue": issue, "serie": serie, "fonte": destino, "tip": tip,
            "remoto": {"url_sha256": sha256_hex(real.encode())} if real else None,
            "marca_dagua": {"rodada": marca[0], "tentativa": marca[1]} if marca else None,
            "arquivos": arquivos,
            "sha256_conjunto": _sha_conjunto([(e["rodada"], e["tentativa"], arquivos[_nome_local(e)]) for e in envs]),
            "ancora_vista": ({"sha256": sha256_hex(anc_bytes), "maior": anc["maior"], "tip": anc.get("tip"),
                              "inicio": inicio_da_ancora(anc)} if anc is not None else None),
            "abandonadas": [list(c) for c in pendente_abandonadas],
            "reconciliadas": reconciliadas}
        dados_m = canonico(manifesto)
        escrever_exclusivo(fd, MANIFESTO, dados_m)
    finally:
        os.close(fd)
    _exigir_trava(raiz, issue, serie)
    fdr = _abrir_dir_seguro(raiz, ["fabrica", "revisoes"])
    try:
        _gravar_atomico(fdr, _nome_registro_snapshot(issue, serie, destino),
                        canonico({"id": manifesto["execucao"]["id"], "sha256_manifesto": sha256_hex(dados_m)}))
    finally:
        os.close(fdr)
    return manifesto


def verificar_snapshot(pasta, custodia, entrada_ponteiros):
    """Verificação do snapshot pelo gate (integridade e atualidade). Nunca lança:
    todo erro de leitura vira código (P7). Devolve (verificacao, envelopes)."""
    cod, envs, abandonadas = set(), [], []

    def nao_verificado():
        return {"codigos": cod | {"historico-nao-verificado"}, "abandonadas": abandonadas}, envs

    try:
        nomes = sorted(os.listdir(pasta))
    except OSError:
        return {"codigos": {"historico-inacessivel"}, "abandonadas": []}, []
    # envelopes legíveis (mesmo com o snapshot suspeito, as outras etapas usam o que há)
    brutos = {}
    for nome in nomes:
        if NOME_ARQUIVO.match(nome):
            try:
                with open(os.path.join(pasta, nome), "rb") as f:
                    brutos[nome] = f.read(MAX_ENVELOPE + 1)
                envs.append(carregar_envelope(brutos[nome]))
            except (OSError, ErroJson):
                cod.add("historico-corrompido")
                brutos.setdefault(nome, b"")
    try:
        _conferir_serie(envs)
    except Falha:
        cod.add("historico-corrompido")
    manifesto = None
    if MANIFESTO not in nomes:
        return nao_verificado()
    try:
        with open(os.path.join(pasta, MANIFESTO), "rb") as f:
            dados_m = f.read(MAX_OBJETO + 1)
        manifesto = carregar_bytes(dados_m, MAX_OBJETO)
        ok = (isinstance(manifesto, dict) and manifesto.get("kind") == "review_snapshot"
              and manifesto.get("version") == 1 and manifesto.get("estado") in ESTADOS_SNAPSHOT
              and isinstance(manifesto.get("arquivos"), dict) and isinstance(manifesto.get("issue"), int)
              and isinstance(manifesto.get("serie"), str) and isinstance(manifesto.get("execucao"), dict)
              and isinstance(manifesto.get("custodia"), dict) and isinstance(manifesto["execucao"].get("id"), str))
    except (OSError, ErroJson):
        ok = False
    if not ok:
        cod.add("historico-corrompido")
        return nao_verificado()
    issue, serie, destino = manifesto["issue"], manifesto["serie"], manifesto.get("fonte") or "local"
    # a custódia indicada é a do snapshot, e ele é o vigente dela (outra execução não vale)
    try:
        raiz = raiz_custodia(custodia)
        if manifesto["custodia"].get("sha256") != sha256_hex(os.path.realpath(raiz).encode()):
            return nao_verificado()
        fdr = _abrir_dir_seguro(raiz, ["fabrica", "revisoes"])
        try:
            reg = ler_relativo(fdr, _nome_registro_snapshot(issue, serie, destino), MAX_OBJETO)
        finally:
            os.close(fdr)
        reg = carregar_bytes(reg, MAX_OBJETO) if reg is not None else None
    except (Falha, ErroJson, OSError):
        return nao_verificado()
    if not isinstance(reg, dict) or reg.get("id") != manifesto["execucao"]["id"]:
        return nao_verificado()
    if reg.get("sha256_manifesto") != sha256_hex(dados_m):
        cod.add("historico-corrompido")
    # manifesto contra os arquivos
    esperado = manifesto["arquivos"]
    if set(esperado) != set(brutos) or any(sha256_hex(brutos[n]) != h for n, h in esperado.items()):
        cod.add("historico-corrompido")
    extras = [n for n in nomes if n != MANIFESTO and not NOME_ARQUIVO.match(n)]
    if extras:
        cod.add("historico-corrompido")
    pares = [(e["rodada"], e["tentativa"], esperado.get(_nome_local(e))) for e in envs]
    if _sha_conjunto(pares) != manifesto.get("sha256_conjunto"):
        cod.add("historico-corrompido")
    abandonadas = [tuple(c) for c in manifesto.get("abandonadas") or []]
    if manifesto["estado"] in CODIGO_DO_ESTADO:
        cod.add(CODIGO_DO_ESTADO[manifesto["estado"]])
    # a âncora atual contra a que o snapshot viu
    try:
        anc, anc_bytes = ler_ancora(raiz, issue, serie, destino)
    except Falha:
        cod.add("historico-corrompido")
        anc = None
        anc_bytes = None
    vista = manifesto.get("ancora_vista")
    marca = manifesto.get("marca_dagua")
    if vista is None and anc is not None:
        cod.add("historico-desatualizado" if manifesto["estado"] in ("ausente-comprovado", "sem-ancora")
                else "historico-corrompido")
    elif vista is not None and anc is None:
        cod.add("historico-sem-ancora")
    elif vista is not None and anc is not None and sha256_hex(anc_bytes) != vista.get("sha256"):
        maior_atual = (anc["maior"]["rodada"], anc["maior"]["tentativa"]) if anc["maior"] else (0, 0)
        maior_snap = (marca["rodada"], marca["tentativa"]) if marca else (0, 0)
        if maior_atual >= maior_snap and anc["envelopes"] >= (len(envs)):
            cod.add("historico-desatualizado")
        else:
            cod.add("historico-corrompido")
    # ponteiros publicados (D12): todo ponteiro da série precisa estar no snapshot com o mesmo SHA-256
    if entrada_ponteiros is None:
        cod.add("historico-nao-verificado")
    else:
        # monotonia (D21): a observação nova nunca apaga nem contradiz a ancorada
        atual_p = {}
        for p in entrada_ponteiros:
            if atual_p.setdefault(p["caminho"], p["sha256"]) != p["sha256"]:
                cod.add("historico-corrompido")
        for caminho, sha in (anc or {}).get("ponteiros", []):
            if caminho not in atual_p or atual_p[caminho] != sha:
                cod.add("historico-corrompido")
        for p in entrada_ponteiros:
            m = RE_PONTEIRO.search(p["caminho"])
            if not m:
                cod.add("historico-nao-verificado")
                continue
            r = int(m.group(1) or m.group(3))
            t = int(m.group(2) or m.group(4))
            achado = [h for n, h in esperado.items() if (NOME_ARQUIVO.match(n).group(1),
                      NOME_ARQUIVO.match(n).group(2)) == (f"{r:03d}", f"{t:03d}")]
            if not achado or achado[0] != p["sha256"]:
                cod.add("historico-sem-ancora" if manifesto["estado"] == "ausente-comprovado"
                        else "historico-corrompido")
    return {"codigos": cod, "abandonadas": abandonadas}, envs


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


def resposta_validacao(a, erros, estrutural):
    if a.diagnostico_json:
        verificacoes = [{"codigo": codigo, "campo_ou_ca": campo_diagnostico(detalhe)}
                        for codigo, detalhe in erros.itens]
        print(json.dumps({"etapa": a.fase, "valido": not erros, "diagnosticos": verificacoes,
                          "coerencia_verificada": estrutural,
                          "acao": "continuar" if not erros else "registrar-tentativa-invalida"}, ensure_ascii=False, sort_keys=True))
    elif erros:
        for codigo, detalhe in erros.itens:
            print(f"invalido: {codigo} {detalhe}")
    else:
        print("valido")
    return EXIT_INVALIDO if erros else EXIT_OK


def campo_diagnostico(detalhe):
    # Retém somente caminhos de esquema ou identificadores conhecidos em diagnósticos externos.
    for padrao in (r"(?:^| )(CA[1-9][0-9]{0,3}|E[1-9][0-9]{0,5}|A[1-9][0-9]{0,5})(?:\b|:)",
                   r"^((?:resultado|entrada)(?:\.[A-Za-z_]+|\[[0-9]+\])*)\b"):
        m = re.search(padrao, detalhe)
        if m:
            return m[1]
    return detalhe if detalhe in CAMPOS_COMPLEMENTO else None


def hash_bruto_confere(entrada, bruto):
    evidencia = (entrada.get("execucao") or {}).get("evidencia") or {}
    return evidencia.get("bruto_sha256") == sha256_hex(bruto)


def cmd_validate(a):
    try:
        dados_resultado = ler_bytes(a.resultado, MAX_OBJETO)
        rr = carregar_bytes(dados_resultado, MAX_OBJETO)
    except ErroJson as e:
        erros = Erros()
        erros.add(e.codigo, e.detalhe)
        return resposta_validacao(a, erros, False)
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
    erros, estrutural = validar_resultado(rr, entrada, anterior, a.fase, repo=a.repo)
    formal = entrada is not None and entrada.get("preparo")
    if formal and a.fase == "coordenacao" and not a.bruto:
        erros.add("bruto-ausente", "resultado")
    if formal and a.fase == "julgador" and not hash_bruto_confere(entrada, dados_resultado):
        erros.add("bruto-divergente", "resultado")
    if a.bruto:
        if a.fase != "coordenacao" or entrada is None:
            raise Falha(EXIT_USO, "--bruto exige --fase coordenacao e --entrada")
        try:
            dados_bruto = ler_bytes(a.bruto, MAX_OBJETO)
            bruto = carregar_bytes(dados_bruto, MAX_OBJETO)
        except ErroJson as e:
            raise Falha(EXIT_INVALIDO, f"bruto: {e.codigo}")
        iniciais, _ = validar_resultado(bruto, entrada, anterior, "julgador", repo=a.repo)
        if formal and not hash_bruto_confere(entrada, dados_bruto):
            iniciais.add("bruto-divergente", "resultado")
        if iniciais:
            for codigo, detalhe in iniciais.itens:
                erros.add(codigo, detalhe)
        elif estrutural:
            conta = None
            if a.classificacao:
                try:
                    dados = carregar_arquivo(a.classificacao, MAX_OBJETO)
                except ErroJson as e:
                    raise Falha(EXIT_INVALIDO, f"classificacao: {e.codigo}")
                conta = dados.get("conta_como_correcao") if isinstance(dados, dict) else None
            conferir_complemento(bruto, rr, entrada, conta, erros)
    if a.classificacao and estrutural:
        try:
            classif = carregar_arquivo(a.classificacao, MAX_OBJETO)
        except ErroJson as e:
            raise Falha(EXIT_INVALIDO, f"classificacao: {e.codigo} {e.detalhe}")
        for d in conferir_classificacao(rr, classif):
            erros.add("classificacao", d)
    return resposta_validacao(a, erros, estrutural)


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


def bruto_formal_do_gate(custodia, env):
    entrada = env.get("entrada") or {}
    if not entrada.get("preparo") or not entrada.get("nonce"):
        return None
    try:
        raiz = raiz_custodia(custodia)
        res = reserva_por_nonce(raiz, env["issue"], env["serie"], entrada["nonce"])
        if (res["estado"] != "fechada" or not res.get("preparo_sha256")
                or res["envelope_sha256"] != _sha_env(env)
                or res.get("entrada_sha256") != entrada.get("entrada_sha256")):
            return None
        final = _ler_lateral_json(raiz, res["issue"], res["serie"], f"{res['nonce']}.entrada-final")
        if not final:
            return None
        conferir_vinculo(res, final)
        if ler_execucao_custodiada(raiz, res) != final["execucao"]["evidencia"]:
            return None
        remover_integridade_sensivel(final, "/entrada", [], declaradas_nao_sensiveis(final))
        if sanitizar(final, entrada["projeto"]["repo"], "/entrada", []) != entrada:
            return None
        bruto = bruto_da_reserva(raiz, res)
        return bruto[2] if bruto else None
    except Falha:
        return None


def cmd_gate(a):
    if a.catalogo:
        print(json.dumps(catalogo(), ensure_ascii=False, indent=2))
        return EXIT_OK
    if not (a.resultado and a.entrada) or bool(a.snapshot) == bool(a.historico) \
            or (a.snapshot and not a.custodia):
        say("gate exige --resultado, --entrada e (--snapshot com --custodia | --historico), ou --catalogo")
        return EXIT_USO
    env = _ler_envelope_arquivo(a.resultado)
    entrada = _ler_entrada(a.entrada)
    try:
        if a.snapshot:
            verif, envs = verificar_snapshot(a.snapshot, a.custodia, entrada.get("ponteiros_publicados"))
        else:
            verif = None
            try:
                envs = carregar_historico(a.historico)
            except Falha as f:
                # erro de leitura do histórico antigo vira código (P7): nada autoriza
                envs = []
                verif = {"codigos": {"historico-nao-verificado", {EXIT_INACESSIVEL: "historico-inacessivel"}.get(
                    f.codigo, "historico-corrompido")}, "abandonadas": []}
        bruto = bruto_formal_do_gate(a.custodia, env) if a.snapshot else None
        res = avaliar_gate(env, entrada, envs, a.repo, verif, bruto)
    except Exception as e:  # noqa: BLE001  falha fechada: nunca uma exceção sem tratamento
        say(f"erro interno do gate ({type(e).__name__}); não autorizado")
        return EXIT_GIT
    # vinculação com o decide (262.3): o SHA-256 canônico da entrada que este gate avaliou;
    # o decide só aceita o gate da mesma entrada que ele recebe
    res["entrada_sha256"] = sha256_hex(canonico(entrada))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_render(a):
    privado = contexto_privado(a.politica)
    if bool(a.snapshot) != bool(a.custodia):
        raise Falha(EXIT_USO, "--snapshot e --custodia vão juntos")
    if a.corpo and not a.snapshot:
        raise Falha(EXIT_USO, "--corpo exige --snapshot e --custodia")
    try:
        with open(a.arquivo, "rb") as f:
            dados = f.read(MAX_ENVELOPE + 1)
    except OSError as e:
        raise Falha(EXIT_USO, f"não consegui ler o arquivo: {mensagem_segura(e.strerror)}")
    # as mensagens de erro só levam códigos: nunca o conteúdo do arquivo (D17)
    try:
        obj = carregar_bytes(dados, MAX_ENVELOPE)
    except ErroJson as e:
        raise Falha(EXIT_INVALIDO, f"o arquivo não é um JSON válido ({_f_codigo(e.codigo)}); nada foi projetado")
    if not isinstance(obj, dict):
        raise Falha(EXIT_INVALIDO, "o JSON não é um objeto; nada foi projetado")
    if obj.get("kind") == "review_attempt":
        try:
            obj = carregar_envelope(dados)
        except ErroJson as e:
            raise Falha(EXIT_INVALIDO, f"envelope fora do formato ({_f_codigo(e.codigo)}); nada foi projetado")
    else:
        erros, ok = validar_resultado(obj, None, None, "coordenacao")
        if not ok:
            raise Falha(EXIT_INVALIDO, "resultado fora do esquema: "
                        + ", ".join(sorted({_f_codigo(c) for c in erros.codigos()})))
    if not a.snapshot:
        sys.stdout.write(projetar(obj, privado, None, a.detalhes))
        return EXIT_OK
    # D13: a reconciliação só sai de um snapshot verificado, e só para um envelope dele
    if obj.get("kind") != "review_attempt":
        raise Falha(EXIT_USO, "--snapshot projeta só um envelope do snapshot")
    repo = obj["projeto"].get("repo") if isinstance(obj.get("projeto"), dict) else None
    linhas = linhas_reconciliadas(reconciliadas_verificadas(a.snapshot, a.custodia, dados, obj), repo)
    if a.corpo:
        try:
            with open(a.corpo, "rb") as f:
                bruto_corpo = f.read(MAX_CORPO + 1)
            if len(bruto_corpo) > MAX_CORPO:
                raise Falha(EXIT_LIMITE, f"corpo acima de {MAX_CORPO} bytes; nada foi alterado")
            corpo = bruto_corpo.decode("utf-8")
        except OSError as e:
            raise Falha(EXIT_USO, f"não consegui ler o corpo: {mensagem_segura(e.strerror)}")
        except UnicodeDecodeError:
            raise Falha(EXIT_USO, "o corpo não é UTF-8; nada foi alterado")
        sys.stdout.write(reescrever_para_revisao(corpo, linhas))
        return EXIT_OK
    saida = projetar(obj, privado, None, a.detalhes)
    if linhas:
        saida += "\n**Para a sua revisão:**\n\n" + "\n".join(linhas) + "\n"
    sys.stdout.write(saida)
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
    return validar_politica_publicacao(pol)


def _historico_store(raiz, a):
    """Lê a série do remoto (com --remoto) ou do registro local."""
    if a.remoto:
        real, _, tip, arquivos = abrir_remoto(raiz, a.remoto)
        envs = envelopes_da_serie(arquivos, a.issue, a.serie)
        conferir_historico_ancorado(raiz, a.issue, a.serie, destino_local(real), envs, tip, True)
        return envs, tip
    envs = ler_locais(raiz, a.issue, a.serie)
    conferir_historico_ancorado(raiz, a.issue, a.serie, "local", envs)
    return envs, None


# ---------------------------------------------------------------------------
# Destino da série (D11, D17 da SPEC-262): onde a série nasceu e onde a tentativa vai
#
# Uma série continua no destino em que nasceu: o registro local (`local`) ou o remoto
# (o espelho `origem-<hex>` guarda a numeração dele). As provas são só as que a custódia
# já guarda: envelopes do registro local (conferidos contra a âncora), envelopes do
# espelho, reservas e a leitura do remoto. Uma reserva não diz o destino (ela é da série);
# a ausência de envelope não é ausência de histórico; a falha de leitura do remoto não
# prova nada, nem presença nem ausência. A decisão não dá autoridade nem posse: ela só
# escolhe onde a tentativa deste clone é registrada, e a dúvida interrompe ou restringe.
# ---------------------------------------------------------------------------

ORIGENS_SERIE = ("nova", "local", "local-sem-envelope", "remoto", "indeterminada", "conflito",
                 "destino-incompativel", "pendente", "invalida")
SITUACOES_REMOTO = ("ausente", "presente", "inacessivel", "invalido", "transporte-indisponivel", "recusado")
FASES_DESTINO = ("historico", "reserva", "persistencia")
RE_ESPELHO = re.compile(r"^origem-[0-9a-f]{16}$")


def _estado_do_codigo(codigo):
    return {EXIT_CORROMPIDO: "corrompido", EXIT_REESCRITO: "reescrito", EXIT_DESATUALIZADO: "desatualizado",
            EXIT_SEM_ANCORA: "sem-ancora"}.get(codigo, "inacessivel")


def _espelhos_da_serie(raiz, issue, serie):
    """{destino: envelopes} de cada espelho `origem-<hex>` da série no registro local."""
    fd = _abrir_dir_seguro(raiz, ["fabrica", "revisoes", f"issue-{issue}", f"serie-{codificar_serie(serie)}"])
    try:
        nomes = sorted(n for n in os.listdir(fd) if RE_ESPELHO.match(n))
    finally:
        os.close(fd)
    return {n: ler_locais(raiz, issue, serie, n) for n in nomes}


def ler_fatos_destino(raiz, issue, serie, url):
    """Os fatos que decidem o destino (dentro da trava da série). Não reserva, não publica e não muda
    âncora nem registro local; ler o origin passa por `abrir_remoto`, que só atualiza o cache de
    observação dele na custódia (objetos e ref de trabalho buscados e o `remotos/<hash>.tip`, que só
    anda para a frente e só serve para recusar rollback ou reescrita, nunca para autorizar)."""
    fatos = {"local": {"envelopes": 0, "codigo": None}, "espelho": {"atual": 0, "outros": 0},
             "reservas": {"total": 0, "abertas": 0}, "remoto": {"situacao": None, "codigo": None}}
    with trava_serie(raiz, issue, serie):
        real, envs_remoto = None, []
        if not url or not (url.startswith("file://") or url.startswith("/")):
            fatos["remoto"]["situacao"] = "transporte-indisponivel"
        else:
            try:
                real = validar_remoto(url)
                _, _, tip, arquivos = abrir_remoto(raiz, url)
                envs_remoto = envelopes_da_serie(arquivos, issue, serie)
                conferir_historico_ancorado(raiz, issue, serie, destino_local(real), envs_remoto, tip, True)
                fatos["remoto"]["situacao"] = "presente" if envs_remoto else "ausente"
            except Falha as f:
                sit = {EXIT_NAO_AUTORIZADO: "recusado", EXIT_INACESSIVEL: "inacessivel",
                       EXIT_GIT: "inacessivel"}.get(f.codigo, "invalido")
                fatos["remoto"] = {"situacao": sit, "codigo": f.codigo}
                if real is None and sit != "recusado":
                    # o espelho deste origin tem a mesma chave do validar_remoto, mesmo sem acesso a ele
                    real = os.path.realpath(url[len("file://"):] if url.startswith("file://") else url)
        try:
            locais = ler_locais(raiz, issue, serie)
            conferir_historico_ancorado(raiz, issue, serie, "local", locais)
            espelhos = _espelhos_da_serie(raiz, issue, serie)
            reservas = ler_reservas(raiz, issue, serie)
        except Falha as f:
            fatos["local"]["codigo"] = f.codigo
            return fatos
        atual = destino_local(real) if real else None
        fatos["local"]["envelopes"] = len(locais)
        fatos["espelho"]["atual"] = len(espelhos.get(atual, []))
        fatos["espelho"]["outros"] = sum(len(v) for k, v in espelhos.items() if k != atual)
        fatos["reservas"]["total"] = len(reservas)
        fatos["reservas"]["abertas"] = sum(1 for r in reservas if r["estado"] in RESERVA_ABERTA)
        # reserva fechada com envelope declarado: o envelope precisa estar no registro local ou num espelho
        guardados = {sha256_hex(canonico(e)) for e in locais + [e for v in espelhos.values() for e in v]}
        if any(r["estado"] == "fechada" and r["envelope_sha256"] and r["envelope_sha256"] not in guardados
               for r in reservas):
            fatos["local"]["codigo"] = EXIT_CORROMPIDO
    return fatos


def origem_da_serie(fatos):
    """Função pura: de onde a série é, pelos fatos. Só envelope prova destino; a reserva
    sozinha prova histórico (a numeração continua) e não o destino."""
    loc, esp, res, rem = fatos["local"], fatos["espelho"], fatos["reservas"], fatos["remoto"]["situacao"]
    if loc["codigo"] is not None:
        return "invalida"
    if loc["envelopes"] and (esp["atual"] or esp["outros"] or rem == "presente"):
        return "conflito"
    if loc["envelopes"]:
        return "local"
    if esp["outros"]:
        return "destino-incompativel"
    if esp["atual"]:
        # o remoto que perdeu a série que o espelho guarda não concorda com ele; sem leitura, vale o espelho
        return "conflito" if rem == "ausente" else "remoto"
    if res["abertas"]:
        return "pendente"
    if res["total"]:
        if rem == "presente":
            return "conflito"
        return "indeterminada" if rem in ("inacessivel", "invalido") else "local-sem-envelope"
    if rem == "presente":
        return "remoto"
    return "indeterminada" if rem in ("inacessivel", "invalido") else "nova"


def classificar_politica(pol, config_existe):
    """(classe, causa) da politica_publicacao resolvida: `nao-pedida`, `autorizada`,
    `incompativel` ou `indeterminada` (D11: configuração presente e fora do formato, ou
    visibilidade que o gh não informou)."""
    if isinstance(pol, dict):
        if pol.get("publicar") is not True:
            return "nao-pedida", None
        vis = pol.get("visibilidade")
        if vis == "private":
            return "autorizada", None
        if vis == "desconhecida":
            return "indeterminada", "visibilidade-desconhecida"
        return "incompativel", "visibilidade-incompativel"
    if config_existe:
        return "indeterminada", "configuracao-ilegivel"
    return "nao-pedida", None


def _decisao(destino, remoto, politica, autoriza, diagnostico, estado=None, saida=EXIT_OK):
    return {"destino": destino, "remoto": remoto, "politica": politica, "autoriza": autoriza,
            "diagnostico": diagnostico, "estado": estado, "saida": saida}


def decidir_destino(origem, fatos, url, classe=None, causa=None, anterior=None):
    """Função pura. Sem política (preparação): o destino da leitura dos passos 1 e 2.
    Com política (passo 3): o destino da tentativa. Com a decisão do passo 3 (`anterior`,
    persistência): a mesma tentativa, que só pode trocar o remoto pelo registro local."""
    rem = fatos["remoto"]["situacao"]
    politica = "indeterminada" if classe == "indeterminada" else "ok"
    autoriza = classe == "autorizada"
    if origem in ("invalida", "conflito", "destino-incompativel", "pendente"):
        estado, diag = {"invalida": (_estado_do_codigo(fatos["local"]["codigo"]), "custodia-invalida"),
                        "conflito": ("ambiguo", "conflito-de-historico"),
                        "destino-incompativel": ("ambiguo", "destino-incompativel"),
                        "pendente": ("pendente", "reserva-aberta")}[origem]
        return _decisao("interromper", None, politica, autoriza, diag, estado, SAIDA_DO_ESTADO[estado])
    if classe is None:
        return _decisao("remoto", url, politica, False, None) if origem == "remoto" \
            else _decisao("local", None, politica, False, None)
    if anterior is not None:
        return _decidir_na_persistencia(origem, url, politica, autoriza, causa, anterior)
    if origem == "remoto":
        if autoriza:
            return _decisao("remoto", url, politica, True, None)
        return _decisao("interromper", None, politica, False, "serie-publicada-sem-autorizacao",
                        None, EXIT_NAO_AUTORIZADO)
    if origem in ("local", "local-sem-envelope"):
        return _decisao("local", None, politica, autoriza, "serie-iniciada-no-registro-local" if autoriza else causa)
    if origem == "nova":
        if not autoriza:
            return _decisao("local", None, politica, False, causa)
        if rem == "ausente":
            return _decisao("remoto", url, politica, True, None)
        return _decisao("local", None, politica, True,
                        "destino-recusado" if rem == "recusado" else "transporte-indisponivel")
    # indeterminada: nem o registro local nem o remoto provam a origem
    diag_remoto = "remoto-inacessivel" if rem == "inacessivel" else "remoto-invalido"
    if autoriza:
        codigo = fatos["remoto"]["codigo"]
        estado = "inacessivel" if rem == "inacessivel" else _estado_do_codigo(codigo)
        return _decisao("interromper", None, politica, True, diag_remoto, estado, SAIDA_DO_ESTADO[estado])
    return _decisao("local", None, politica, False, causa or diag_remoto)


def _decidir_na_persistencia(origem, url, politica, autoriza, causa, ant):
    """A política da entrada do `put` só restringe: o remoto da tentativa vira registro
    local quando a autorização caiu (série nova), a autorização nova não publica esta
    tentativa, e a política indeterminada vale para o resto da rodada."""
    diag, transicao = ant["diagnostico"], None
    destino, remoto = ant["destino"], ant["remoto"]
    if destino == "remoto" and origem != "remoto" and not autoriza:
        destino, remoto, transicao = "local", None, "politica-revogada-na-rodada"
    elif destino == "local" and autoriza and not ant["autoriza"]:
        transicao = "politica-autorizada-na-rodada" if origem in ("nova", "indeterminada") \
            else "serie-iniciada-no-registro-local"
    if ant["politica"] == "indeterminada":
        politica = "indeterminada"
    elif politica == "indeterminada":
        diag = causa
    return _decisao(destino, remoto, politica, autoriza, transicao or diag)


def _config_publicacao_existe(repo):
    proc = subprocess.run(["git", "-C", repo, "cat-file", "-e", "origin/main:.fabrica/revisoes.json"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env_git())
    return proc.returncode == 0


def _transporte_suportado(url):
    """O único transporte de publicação desta versão: o remoto bare local (file:// ou caminho absoluto)."""
    return isinstance(url, str) and (url.startswith("file://") or url.startswith("/"))


# As saídas possíveis de `classificar_politica`: a decisão gravada na fase `reserva` saiu de uma delas.
CLASSES_POLITICA = (("nao-pedida", None), ("autorizada", None), ("incompativel", "visibilidade-incompativel"),
                    ("indeterminada", "configuracao-ilegivel"), ("indeterminada", "visibilidade-desconhecida"))
# Estados em que o `put --reserva` aceita persistir (o mesmo conjunto que ele confere).
RESERVA_PERSISTIVEL = ("concluida", "persistindo", "persistida", "fechada")


def _contagem(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _fatos_no_formato(fat):
    loc, esp, res, rem = fat["local"], fat["espelho"], fat["reservas"], fat["remoto"]
    return (_contagem(loc["envelopes"]) and (loc["codigo"] is None or _contagem(loc["codigo"]))
            and _contagem(esp["atual"]) and _contagem(esp["outros"])
            and _contagem(res["total"]) and _contagem(res["abertas"]) and res["abertas"] <= res["total"]
            and rem["situacao"] in SITUACOES_REMOTO and (rem["codigo"] is None or _contagem(rem["codigo"])))


def _incoerencia_da_decisao(d):
    """As invariantes da decisão gravada, pela própria função de decisão (nenhuma regra nova):
    local não tem remoto; remoto é o origin da preparação, num transporte suportado; a situação
    do remoto bate com a URL lida; e a decisão é uma das que `decidir_destino` produz com estes
    fatos (na fase `historico`, a sem política; na `reserva`, a de alguma classe de política).
    Devolve o motivo da recusa, ou None."""
    fat, dec, url = d["fatos"], d["decisao"], d["origem_url"]
    if dec["destino"] == "local" and dec["remoto"] is not None:
        return "decisão local com remoto"
    if dec["destino"] == "remoto" and dec["remoto"] is None:
        return "decisão remota sem remoto"
    if dec["destino"] == "remoto" and (dec["remoto"] != url or not _transporte_suportado(url)):
        return "decisão remota fora do origin da preparação ou num transporte que não publica"
    if (fat["remoto"]["situacao"] == "transporte-indisponivel") == _transporte_suportado(url):
        return "situação do remoto que não corresponde à URL do origin"
    if d["fase"] == "historico":
        possiveis = [decidir_destino(d["origem"], fat, url)]
    else:
        possiveis = [decidir_destino(d["origem"], fat, url, c, k) for c, k in CLASSES_POLITICA]
    if dec not in possiveis:
        return "decisão que estes fatos não produzem"
    return None


def _ler_saida_destino(caminho):
    """A saída anterior do `store destino` (arquivo da sessão). Fora do formato, com campos
    incompatíveis entre si, ou com a decisão interrompida: uso."""
    try:
        d = carregar_arquivo(caminho, MAX_OBJETO)
    except ErroJson as e:
        raise Falha(EXIT_USO, f"--fatos: {e.codigo}")
    try:
        fat, dec = d["fatos"], d["decisao"]
        ok = (d["kind"] == "review_destino" and d["version"] == 1 and d["fase"] in ("historico", "reserva")
              and _contagem(d["issue"]) and d["issue"] > 0 and isinstance(d["serie"], str) and d["serie"]
              and (d["origem_url"] is None or isinstance(d["origem_url"], str))
              and _fatos_no_formato(fat)
              and d["origem"] in ORIGENS_SERIE and d["origem"] == origem_da_serie(fat)
              and dec["destino"] in ("local", "remoto", "interromper") and dec["politica"] in ("ok", "indeterminada")
              and isinstance(dec["autoriza"], bool) and (dec["remoto"] is None or isinstance(dec["remoto"], str)))
        if ok and dec["destino"] == "interromper":
            raise Falha(EXIT_USO, "--fatos: a decisão anterior interrompeu a rodada")
        motivo = _incoerencia_da_decisao(d) if ok else None
    except (KeyError, TypeError, AttributeError):
        ok, motivo = False, None
    if not ok:
        raise Falha(EXIT_USO, "--fatos não é uma saída do store destino")
    if motivo:
        raise Falha(EXIT_USO, f"--fatos com campos incompatíveis: {motivo}")
    return d


def _vincular_contexto(d, a, raiz):
    """O consumidor compara a saída anterior com o contexto que ele mesmo conhece, sem confiar
    só no que o arquivo declara (nenhuma posse nova nem registro novo; um processo com o mesmo
    UID que reescreve a custódia de forma coordenada continua fora do alcance):
    - issue, série e origin: os da chamada (`--issue`, `--serie`, `--remoto`), iguais aos da preparação;
    - fase: sem `--reserva` é o passo 3, que lê só a saída da preparação (`historico`); com
      `--reserva` é a persistência, que lê só a saída do passo 3 (`reserva`);
    - operação: as reservas da série na custódia. No passo 3 elas são as que a preparação contou
      (nada foi reservado entre os dois); na persistência, a reserva do `--reserva` é a mais
      recente da série, está num estado que o `put` persiste, e as outras são as que a
      preparação contou. Fatos de outra operação (antes ou depois de outra reserva) não passam."""
    issue, serie, fat = d["issue"], d["serie"], d["fatos"]["reservas"]
    if a.issue != issue or a.serie != serie:
        raise Falha(EXIT_USO, "--fatos de outra issue ou série: os fatos não são os desta chamada")
    if (a.remoto or None) != d["origem_url"]:
        raise Falha(EXIT_USO, "--fatos de outro origin: o --remoto difere do origin da preparação")
    if a.reserva is None and d["fase"] != "historico":
        raise Falha(EXIT_USO, "--fatos: o passo 3 lê a saída da preparação; a do passo 3 só vale na persistência, "
                              "com --reserva")
    if a.reserva is not None and d["fase"] != "reserva":
        raise Falha(EXIT_USO, "--fatos: a persistência (--reserva) lê a saída do passo 3, não a da preparação")
    reservas = ler_reservas(raiz, issue, serie)
    if a.reserva is not None:
        if not RE_NONCE.match(a.reserva):
            raise Falha(EXIT_USO, "nonce deve ter 32 hexadecimais minúsculos")
        propria = [r for r in reservas if r["nonce"] == a.reserva]
        if not propria:
            raise Falha(EXIT_USO, f"não há reserva {a.reserva} na série")
        res = propria[0]
        if res["estado"] not in RESERVA_PERSISTIVEL:
            raise Falha(EXIT_USO, f"--reserva {a.reserva}: a reserva está {res['estado']}, fora da persistência")
        reservas = [r for r in reservas if r["nonce"] != a.reserva]
        if any((r["rodada"], r["tentativa"]) > (res["rodada"], res["tentativa"]) for r in reservas):
            raise Falha(EXIT_USO, "--fatos de outra operação: a reserva não é a mais recente da série")
    if len(reservas) != fat["total"] or sum(r["estado"] in RESERVA_ABERTA for r in reservas) != fat["abertas"]:
        raise Falha(EXIT_USO, "--fatos de outra operação: as reservas da série não são as que a preparação contou")


def _store_destino(a, raiz):
    if a.fatos:
        if not a.politica:
            raise Falha(EXIT_USO, "store destino --fatos pede --politica")
        ant = _ler_saida_destino(a.fatos)
        _vincular_contexto(ant, a, raiz)
        try:
            pol = carregar_bytes(open(a.politica, "rb").read(MAX_OBJETO + 1), MAX_OBJETO)
        except (OSError, ErroJson):
            raise Falha(EXIT_USO, "--politica ilegível")
        if pol is not None and not isinstance(pol, dict):
            raise Falha(EXIT_USO, "--politica deve ser a politica_publicacao (objeto ou null)")
        classe, causa = classificar_politica(pol, _config_publicacao_existe(a.repo))
        issue, serie, url, fatos, origem = ant["issue"], ant["serie"], ant["origem_url"], ant["fatos"], ant["origem"]
        fase = "reserva" if ant["fase"] == "historico" else "persistencia"
        dec = decidir_destino(origem, fatos, url, classe, causa, ant["decisao"] if fase == "persistencia" else None)
    else:
        if a.issue is None or not a.serie:
            raise Falha(EXIT_USO, "store destino pede --issue e --serie (ou --fatos)")
        if a.reserva is not None:
            raise Falha(EXIT_USO, "store destino --reserva só vale com --fatos (persistência)")
        issue, serie, url, fase = a.issue, a.serie, a.remoto or None, "historico"
        fatos = ler_fatos_destino(raiz, issue, serie, url)
        origem = origem_da_serie(fatos)
        dec = decidir_destino(origem, fatos, url)
    print(json.dumps({"kind": "review_destino", "version": 1, "fase": fase, "issue": issue, "serie": serie,
                      "origem_url": url, "origem": origem, "fatos": fatos, "decisao": dec},
                     ensure_ascii=False, indent=2))
    if dec["destino"] == "interromper":
        print({"serie-publicada-sem-autorizacao": "a série já foi publicada no origin e a política resolvida não "
               "autoriza publicar: o registro local não continua a série sem misturar as numerações; nada é "
               "reservado nem publicado (11)",
               "conflito-de-historico": "a série tem histórico em mais de um destino: nada escolhe um deles; os "
               "registros ficam como estão",
               "destino-incompativel": "a série foi publicada num remoto que não é o origin configurado: nada "
               "continua a série em outro destino",
               "reserva-aberta": "a série tem reserva aberta: só a recuperação da reserva ou a reconciliação "
               "humana a fecha",
               "custodia-invalida": "a custódia da série não passou na conferência",
               "remoto-inacessivel": "a política autoriza publicar, mas o remoto não pôde ser lido: sem prova de "
               "que a série não existe nele, nada é reservado",
               "remoto-invalido": "a política autoriza publicar, mas o histórico do remoto não passou na "
               "conferência: nada é reservado"}[dec["diagnostico"]], file=sys.stderr)
    return dec["saida"]


def _guardar_recusado(raiz, entrada, remoto, real, lacuna, tentativa=None, inicio=None):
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
            if tentativa and not remoto:
                rec = dict(rec, tentativa=tentativa)
            gravado = guardar_local(raiz, rec, destino_local(real))
            atualizar_ancora(raiz, rec["issue"], rec["serie"], destino_local(real),
                             ler_locais(raiz, rec["issue"], rec["serie"], destino_local(real)),
                             res.get("commit"), entrada.get("ponteiros_publicados"), inicio)
            res.update({"registrado": True, "tentativa": gravado["tentativa"],
                        "local": f"{destino_local(real)}/{_nome_local(gravado)}"})
        except Falha as f:
            # a mensagem de f não reproduz dado recusado (só identidades e caminhos)
            res["motivo_nao_registrado"] = f"persistencia-{f.codigo}"
    print(json.dumps(res, ensure_ascii=False, indent=2))
    say("a tentativa contém um padrão de segredo; o conteúdo não foi guardado"
        + ("" if res["registrado"] else " e o registro mínimo também não"))
    return EXIT_LIMITE, res


def _store_put(a, raiz):
    entrada = _ler_entrada(a.entrada)
    with trava_serie(raiz, entrada["issue"], entrada["serie"]):
        return _store_put_travado(a, raiz, entrada)


def _store_put_travado(a, raiz, entrada):
    issue, serie = entrada["issue"], entrada["serie"]
    publicar_remoto = bool(a.remoto)
    real = None
    if publicar_remoto:
        real = validar_remoto(a.remoto)
        _politica(a.politica)
    elif a.politica:
        raise Falha(EXIT_USO, "--politica só faz sentido com --remoto")
    reserva = None
    bruto = None
    class_cust = None
    sem_bruto = None
    ev_exec = (entrada.get("execucao") or {}).get("evidencia")
    if a.reserva:
        reserva = reserva_por_nonce(raiz, issue, serie, a.reserva)
        if reserva["rodada"] != entrada["rodada"] or entrada["tentativa"] not in (None, reserva["tentativa"]):
            raise Falha(EXIT_CONFLITO, "a entrada não corresponde à rodada e à tentativa da reserva")
        if reserva["estado"] not in ("concluida", "persistindo", "persistida", "fechada"):
            raise Falha(EXIT_CONFLITO, f"transição inválida da reserva: {reserva['estado']} -> persistindo")
        if reserva.get("preparo_sha256"):
            conferir_vinculo(reserva, entrada)
            previa = _ler_lateral_json(raiz, issue, serie, f"{a.reserva}.entrada-previa")
            final = _ler_lateral_json(raiz, issue, serie, f"{a.reserva}.entrada-final")
            if not previa or sha_objeto(previa) != reserva["entrada_sha256"] or final != entrada:
                raise Falha(EXIT_CORROMPIDO, "entrada custodiada ausente ou alterada")
        elif entrada.get("preparo"):
            raise Falha(EXIT_CONFLITO, "tentativa formal exige reserva formal")
        custodiado = bruto_da_reserva(raiz, reserva)
        if custodiado is None:
            raise Falha(EXIT_CORROMPIDO, "reserva sem bruto custodiado")
        bruto = custodiado[2]
        if a.bruto:
            try:
                with open(a.bruto, "rb") as f:
                    dado = f.read(MAX_BRUTO + 1)
            except OSError as e:
                raise Falha(EXIT_USO, f"não consegui ler o bruto: {e.strerror}")
            if sha256_hex(dado) != custodiado[0]:
                raise Falha(EXIT_CONFLITO, "o bruto informado difere do custodiado na reserva")
            bruto = dado
        if bruto is None:  # bruto com segredo: não foi guardado, precisa vir de novo
            raise Falha(EXIT_USO, "o bruto da reserva tem padrão de segredo e não foi guardado: informe --bruto")
        # D43: a tentativa sem bruto vale só com o registro e a cópia do artefato conferidos
        sem_bruto = ler_sem_bruto(raiz, reserva)
        if sem_bruto is not None and custodiado[0] != SHA256_VAZIO:
            raise Falha(EXIT_CORROMPIDO, "a tentativa sem bruto da reserva tem um bruto custodiado")
        if sem_bruto is None and custodiado[0] == SHA256_VAZIO:
            ref_sb = ler_execucao_custodiada(raiz, reserva)
            if ref_sb is not None and ref_sb["bruto_sha256"] is None:
                raise Falha(EXIT_CORROMPIDO, "a tentativa sem bruto da reserva perdeu a cópia custodiada do artefato")
        # D40: a referência da evidência de execução da entrada é a custodiada na reserva
        ref_exec = ler_execucao_custodiada(raiz, reserva)
        if canonico(ref_exec) != canonico(ev_exec):
            raise Falha(EXIT_CONFLITO, "a referência da evidência de execução da entrada difere da custodiada "
                                       "na reserva" if ref_exec is not None else
                        "a entrada cita uma evidência de execução que a reserva não custodiou")
        # D38: a recuperação usa a classificação custodiada, ligada a esta entrada
        class_cust = ler_classificacao_custodiada(raiz, reserva)
        if class_cust is not None:
            if sha256_hex(canonico(entrada)) != class_cust["entrada_sha256"]:
                raise Falha(EXIT_CONFLITO, "a entrada difere da custodiada com a classificação da reserva")
            if a.classificacao:
                try:
                    informada = carregar_arquivo(a.classificacao, MAX_OBJETO)
                except ErroJson:
                    informada = None
                if canonico(informada) != canonico(class_cust["classificacao"]):
                    raise Falha(EXIT_CONFLITO, "a --classificacao informada difere da custodiada na reserva")
    else:
        if ev_exec is not None or entrada.get("preparo"):
            raise Falha(EXIT_CONFLITO, "a entrada cita uma evidência de execução sem reserva que a custodie")
        if not a.bruto:
            raise Falha(EXIT_USO, "store put exige --entrada e --bruto")
        if any(r["estado"] in RESERVA_ABERTA for r in ler_reservas(raiz, issue, serie)):
            raise Falha(EXIT_PENDENTE, "há reserva aberta na série: só a reconciliação ou o put dela segue")
        try:
            with open(a.bruto, "rb") as f:
                bruto = f.read(MAX_BRUTO + 1)
        except OSError as e:
            raise Falha(EXIT_USO, f"não consegui ler o bruto: {e.strerror}")
    if len(bruto) > MAX_BRUTO:
        raise Falha(EXIT_LIMITE, f"bruto acima de {MAX_BRUTO} bytes; nada foi guardado")
    if publicar_remoto:
        _, _, tip_remoto, arquivos = abrir_remoto(raiz, a.remoto)
        envs = envelopes_da_serie(arquivos, issue, serie)
        conferir_historico_ancorado(raiz, issue, serie, destino_local(real), envs, tip_remoto, True)
    else:
        envs = ler_locais(raiz, issue, serie)
        if not _so_o_proprio_envelope(raiz, issue, serie, envs, reserva):
            conferir_historico_ancorado(raiz, issue, serie, "local", envs)
    lacuna = lacuna_de_rodadas(envs, entrada["rodada"])
    # D39: a âncora criada por este put só começa comprovada se não havia histórico antes dele
    # (o envelope desta própria reserva, gravado antes de uma interrupção, não conta)
    proprio = (reserva or {}).get("envelope_sha256")
    outros = [e for e in envs if not (proprio and sha256_hex(canonico(e)) == proprio)]
    inicio = INICIO_COMPROVADO if not outros else INICIO_SEM_PROVA
    saida, validos = revalidar_serie(envs)
    try:
        if lacuna:
            # o segredo vem antes: a recusa por confidencialidade mantém a saída 5
            if SEGREDOS.search(bruto.decode("utf-8", "replace")) or procurar_segredo(entrada):
                raise SegredoEncontrado()
            raise Falha(EXIT_CONFLITO, f"lacuna nas rodadas: {lacuna}; nada foi guardado")
        ant = selecionar_anterior(saida, validos_antes(validos, entrada["rodada"]))
        anterior_rr = ant["resultado"] if ant else None
        classif = None
        if class_cust is not None:
            # D38: o contexto fixado na custódia; o histórico posterior à tentativa pode ter avançado
            ctx = contexto_da_tentativa(envs, entrada["rodada"], reserva["tentativa"])
            if ctx["sha256_conjunto"] != class_cust["contexto"]["sha256_conjunto"]:
                raise Falha(EXIT_CORROMPIDO, "o histórico anterior à tentativa mudou desde a custódia da classificação")
            classif = {"arquivo": class_cust["classificacao"], "repo": a.repo,
                       "historico": [e for e in envs if _chave(e) < (entrada["rodada"], reserva["tentativa"])]}
        elif a.classificacao:
            # D22: o histórico daquele momento é o anterior à tentativa (a da reserva, ou a nova)
            limite = (entrada["rodada"], reserva["tentativa"]) if reserva else (entrada["rodada"], 10**6)
            try:
                dado = carregar_arquivo(a.classificacao, MAX_OBJETO)
            except ErroJson:
                dado = None  # não é a saída do classify: a tentativa vira julgamento-invalido
            classif = {"arquivo": dado, "repo": a.repo,
                       "historico": [e for e in envs if _chave(e) < limite]}
        parcial = a.parcial or (entrada.get("preparo") and (entrada.get("execucao") or {}).get("status") == "parcial")
        env = construir_envelope(bruto, entrada, anterior_rr, parcial, publicar_remoto, classif, sem_bruto, repo=a.repo)
    except SegredoEncontrado:
        del bruto
        if reserva:
            reserva = _avancar(raiz, reserva, "persistindo")
        codigo, rec = _guardar_recusado(raiz, entrada, a.remoto if publicar_remoto else None, real, lacuna,
                                        reserva["tentativa"] if reserva else None, inicio)
        if reserva and rec["registrado"] and rec.get("tentativa") == reserva["tentativa"]:
            sha = _sha_registro_local(raiz, entrada, real, reserva["tentativa"])
            if sha:
                reserva = _avancar(raiz, reserva, "persistida", sha)
                _avancar(raiz, reserva, "fechada", sha)
        return codigo
    guardar_bruto(raiz, env, bruto)
    res = {"estado": env["estado"], "motivos": env["motivos"], "publicado": False}
    if reserva:
        t = reserva["tentativa"]
        env = dict(env, tentativa=t)
        sha_env = sha256_hex(canonico(env))
        if envs and any(sha256_hex(canonico(dict(e, tentativa=0))) == sha256_hex(canonico(dict(env, tentativa=0)))
                        and e["rodada"] == env["rodada"] and e["tentativa"] != t for e in envs):
            raise Falha(EXIT_CONFLITO, "conteúdo idêntico a outra tentativa da rodada")
        if publicar_remoto:
            existente = any(_chave(e) == (env["rodada"], t) for e in envs)
            if not existente and t != max((e["tentativa"] for e in envs if e["rodada"] == env["rodada"]), default=0) + 1:
                raise Falha(EXIT_CONFLITO, "a tentativa reservada difere da próxima do remoto")
        reserva = _avancar(raiz, reserva, "persistindo", sha_env)
    if publicar_remoto:
        pub = publicar(raiz, a.remoto, env)
        if reserva and pub["tentativa"] != reserva["tentativa"]:
            raise Falha(EXIT_CONFLITO, "o remoto alocou outra tentativa que a reservada")
        env = dict(env, tentativa=pub["tentativa"])
        res.update(pub)
        res["publicado"] = True
    gravado = guardar_local(raiz, env, destino_local(real))
    if reserva and gravado["tentativa"] != reserva["tentativa"]:
        raise Falha(EXIT_CONFLITO, "o envelope gravado tem outra tentativa que a reservada")
    _falha_injetada("reserva-apos-envelope")
    atualizar_ancora(raiz, issue, serie, destino_local(real), ler_locais(raiz, issue, serie, destino_local(real)),
                     res.get("commit"), entrada.get("ponteiros_publicados"), inicio)
    if reserva:
        reserva = _avancar(raiz, reserva, "persistida", sha256_hex(canonico(gravado)))
        reserva = _avancar(raiz, reserva, "fechada", sha256_hex(canonico(gravado)))
        res["reserva"] = {"nonce": reserva["nonce"], "estado": reserva["estado"]}
    res["tentativa"] = gravado["tentativa"]
    res["local"] = f"{destino_local(real)}/{_nome_local(gravado)}"
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return EXIT_OK


def _so_o_proprio_envelope(raiz, issue, serie, envs, reserva):
    """D38: a interrupção entre a gravação do envelope e a da âncora, na primeira rodada, deixa
    o histórico local só com o envelope da própria reserva e sem âncora. A recuperação desse
    caso não é `sem-ancora`: o envelope é o declarado pela reserva em `persistindo`, e a âncora
    nasce neste put. Qualquer outro envelope, ou uma âncora existente, segue a conferência."""
    proprio = (reserva or {}).get("envelope_sha256")
    if not proprio or reserva["estado"] not in ("persistindo", "persistida") or not envs:
        return False
    if ler_ancora(raiz, issue, serie, "local")[0] is not None:
        return False
    return all(sha256_hex(canonico(e)) == proprio and _chave(e) == (reserva["rodada"], reserva["tentativa"])
               for e in envs)


def _sha_registro_local(raiz, entrada, real, tentativa):
    for e in ler_locais(raiz, entrada["issue"], entrada["serie"], destino_local(real)):
        if _chave(e) == (entrada["rodada"], tentativa):
            return sha256_hex(canonico(e))
    return None


def _store_reserva(a, raiz):
    if a.acao == "reconcile":
        res = reconciliar(raiz, a.issue, a.serie, a.nonce, a.motivo)
        print(json.dumps({"nonce": res["nonce"], "estado": res["estado"], "rodada": res["rodada"],
                          "tentativa": res["tentativa"]}, indent=2))
        return EXIT_OK
    bruto = None
    if a.bruto:
        try:
            with open(a.bruto, "rb") as f:
                bruto = f.read(MAX_BRUTO + 1)
        except OSError as e:
            raise Falha(EXIT_USO, f"não consegui ler o bruto: {e.strerror}")
        if len(bruto) > MAX_BRUTO:
            raise Falha(EXIT_LIMITE, f"bruto acima de {MAX_BRUTO} bytes")
    artefato = None
    if a.sem_bruto:
        if a.marcar != "concluida" or a.retomar:
            raise Falha(EXIT_USO, "--sem-bruto só vale com --marcar concluida")
        if not a.artefato:
            raise Falha(EXIT_USO, "--sem-bruto exige --artefato <transcrição>")
        try:
            with open(a.artefato, "rb") as f:
                artefato = f.read(MAX_BRUTO + 1)
        except OSError as e:
            raise Falha(EXIT_PENDENTE, f"a D43 não se aplica: não consegui ler o artefato ({e.strerror}); "
                                       "a reserva fica lancada e só a reconciliação a fecha")
    elif a.artefato is not None and not (a.retomar and a.artefato in ("achado", "ausente", "ambiguo")):
        raise Falha(EXIT_USO, "--artefato vale com --retomar (achado|ausente|ambiguo) ou com --sem-bruto")
    if a.retomar:
        res, acao, saida = retomar_reserva(raiz, a.issue, a.serie, a.nonce, a.artefato, bruto)
    elif a.marcar:
        entrada = _ler_entrada(a.entrada) if a.entrada else None
        classificacao = execucao = None
        if a.classificacao:
            try:
                classificacao = carregar_arquivo(a.classificacao, MAX_OBJETO)
            except ErroJson as e:
                raise Falha(EXIT_USO, f"--classificacao ilegível: {e.codigo}")
            if not isinstance(classificacao, dict):
                raise Falha(EXIT_USO, "--classificacao não é a saída do classify")
        if a.execucao:
            try:
                execucao = carregar_arquivo(a.execucao, MAX_OBJETO)
            except ErroJson as e:
                raise Falha(EXIT_USO, f"--execucao ilegível: {e.codigo}")
        res = marcar_reserva(raiz, a.issue, a.serie, a.nonce, a.marcar, bruto, entrada, classificacao,
                             execucao, a.remoto, artefato, a.repo)
        acao, saida = "ok", EXIT_OK
    else:
        res, acao, saida = reservar(raiz, _ler_entrada(a.entrada), a.remoto, a.repo), "lancar", EXIT_OK
    # `arquivo` (aditivo): o caminho da reserva na custódia, que o `extract --reserva` lê
    arquivo = os.path.join(raiz, "fabrica", "revisoes", f"issue-{res['issue']}",
                           f"serie-{codificar_serie(res['serie'])}", "reservas", f"{res['nonce']}.json")
    saida_reserva = {"nonce": res["nonce"], "estado": res["estado"], "rodada": res["rodada"],
                      "tentativa": res["tentativa"], "acao": acao, "arquivo": arquivo}
    if res.get("entrada_sha256"):
        saida_reserva["entrada_sha256"] = res["entrada_sha256"]
        if acao == "put":
            saida_reserva["entrada"] = os.path.join(os.path.dirname(arquivo), f"{res['nonce']}.entrada-final")
    print(json.dumps(saida_reserva, ensure_ascii=False, indent=2))
    return saida


def cmd_store(a):
    raiz = raiz_custodia(a.custodia)
    if a.acao == "put":
        return _store_put(a, raiz)
    if a.acao in ("reserve", "reconcile"):
        return _store_reserva(a, raiz)
    if a.acao == "destino":
        return _store_destino(a, raiz)
    if a.acao == "snapshot":
        man = produzir_snapshot(raiz, a.issue, a.serie, a.remoto, a.saida)
        print(json.dumps({"estado": man["estado"], "motivos": man["motivos"], "marca_dagua": man["marca_dagua"],
                          "tip": man["tip"], "envelopes": len(man["arquivos"]),
                          "execucao": man["execucao"]["id"]}, ensure_ascii=False, indent=2))
        return SAIDA_DO_ESTADO[man["estado"]]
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
    v.add_argument("--repo", default=".")
    v.add_argument("--classificacao")
    v.add_argument("--diagnostico-json", action="store_true")
    v.add_argument("--bruto", help="valida a complementação contra o julgamento extraído")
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
    g.add_argument("--resultado")
    g.add_argument("--entrada")
    g.add_argument("--snapshot")
    g.add_argument("--custodia")
    g.add_argument("--historico")
    g.add_argument("--catalogo", action="store_true")
    g.add_argument("--repo", default=".")
    r = sub.add_parser("render")
    r.add_argument("arquivo")
    r.add_argument("--politica")
    r.add_argument("--detalhes", action="store_true")
    r.add_argument("--snapshot")
    r.add_argument("--custodia")
    r.add_argument("--corpo")
    s = sub.add_parser("stats")
    s.add_argument("envelope")
    s.add_argument("--historico")
    s.add_argument("--inicio")
    s.add_argument("--fim")
    s.add_argument("--coleta")
    s.add_argument("--tokens", type=int)
    s.add_argument("--fonte-tokens")
    st = sub.add_parser("store")
    st.add_argument("acao", choices=("put", "get", "latest", "list", "snapshot", "reserve", "reconcile",
                                       "destino"))
    st.add_argument("--fatos")
    st.add_argument("--entrada")
    st.add_argument("--bruto")
    st.add_argument("--parcial", action="store_true")
    st.add_argument("--remoto")
    st.add_argument("--politica")
    st.add_argument("--custodia")
    st.add_argument("--issue", type=int)
    st.add_argument("--serie")
    st.add_argument("--destino")
    st.add_argument("--saida")
    st.add_argument("--reserva")
    st.add_argument("--retomar", action="store_true")
    st.add_argument("--nonce")
    st.add_argument("--motivo")
    st.add_argument("--marcar", choices=("lancada", "concluida"))
    st.add_argument("--artefato")  # com --retomar: achado|ausente|ambiguo; com --sem-bruto: a transcrição (D43)
    st.add_argument("--sem-bruto", dest="sem_bruto", action="store_true")
    st.add_argument("--classificacao")
    st.add_argument("--execucao")
    st.add_argument("--repo", default=".")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return EXIT_USO if e.code else EXIT_OK
    if a.cmd == "store":
        if a.acao == "put" and not (a.entrada and (a.bruto or a.reserva)):
            say("store put exige --entrada e --bruto (ou --reserva)")
            return EXIT_USO
        if a.acao == "reconcile" and not (a.issue and a.serie and a.nonce and a.motivo):
            say("store reconcile exige --issue, --serie, --nonce e --motivo")
            return EXIT_USO
        if a.acao == "reserve":
            if a.retomar or a.marcar:
                if not (a.issue and a.serie and a.nonce) or (a.retomar and a.marcar):
                    say("store reserve --retomar|--marcar exige --issue, --serie e --nonce (um modo só)")
                    return EXIT_USO
            elif not a.entrada:
                say("store reserve exige --entrada (ou --retomar/--marcar com --nonce)")
                return EXIT_USO
        if a.acao == "destino" and not (a.issue and a.serie and (a.politica or not a.fatos)):
            say("store destino exige --issue e --serie, e com --fatos também --politica")
            return EXIT_USO
        if a.acao not in ("put", "reserve", "reconcile", "destino") and not (a.issue and a.serie):
            say("store latest|get|list|snapshot exigem --issue e --serie")
            return EXIT_USO
        if a.acao == "snapshot" and not a.saida:
            say("store snapshot exige --saida")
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
        if e.diagnostico:
            say(f"diagnostico: {e.diagnostico}")
        return e.codigo


if __name__ == "__main__":
    sys.exit(main())
