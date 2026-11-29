#!/usr/bin/env python3
"""Propriedades do gate do Review Result v1 (SPEC-262, 262.1: CA3, CA8 e CA9).

Roda em processo: importa scripts/review-result.py por importlib, sem rede, sem
git e sem chamar modelo. A validade das tentativas (que o .sh cobre com o
validador real) e a classificação (idem) são substituídas aqui por funções
sintéticas, para a propriedade medir só a lógica de decisão do gate:

  - `_recalcular`: devolve o estado declarado da tentativa;
  - `_codigos_classificacao`: devolve os códigos marcados na entrada sintética;
  - `fatos_da_transicao`: toda troca de head conta como correção.

Propriedades (matriz de invariantes da SPEC-262):
  P1 pronto <=> sem bloqueio        P5 independência do gravado
  P2 fechamento no catálogo         P6 composição (todos os pares de condições)
  P3 determinismo byte a byte       P7 falha fechada (erro de leitura vira código)
  P4 monotonicidade (sem restauração; só a última tentativa autoriza)
  P8 (parte determinística) avaliado_em_head é o head da entrada

A enumeração exaustiva cobre as séries de 3 tentativas (6 estados x 2 heads por
tentativa = 1.728 séries) em quatro leiautes de (rodada, tentativa), mais as de 1
e 2 tentativas, e a aleatória tem 10.000 séries de até 6 tentativas com semente
fixa (impressa). Uso: python3 scripts/test-review-gate-properties.py [semente]
"""

import copy
import importlib.util
import itertools
import json
import os
import random
import shutil
import sys
import tempfile
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(AQUI, "fixtures", "review-result")
spec = importlib.util.spec_from_file_location("review_result", os.path.join(AQUI, "review-result.py"))
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)

SEMENTE = int(sys.argv[1]) if len(sys.argv) > 1 else 262_001
ESTADOS = ("valido", "julgamento-invalido", "parcial", "malformado", "versao-desconhecida",
           "recusado-confidencialidade")
HEADS = ("1" * 40, "2" * 40, "3" * 40)
total, falhas = 0, []


def check(nome, ok, detalhe=""):
    global total
    total += 1
    if not ok:
        falhas.append(f"{nome}: {detalhe}")
        print(f"FALHOU  {nome}\n        {detalhe}")


# ---------------------------------------------------------------------------
# Construção sintética
# ---------------------------------------------------------------------------
with open(os.path.join(FX, "entrada-r2.json")) as f:
    ENTRADA_BASE = json.load(f)
with open(os.path.join(FX, "adr-0024-r2.json")) as f:
    RESULTADO_BASE = json.load(f)
RESULTADO_BASE["achados"] = [a for a in RESULTADO_BASE["achados"] if a["estado"] != "aberto"]
RESULTADO_BASE.update({"veredito": "aprovar", "modo": "completa"})

_cache_entrada, _cache_env = {}, {}


def entrada_de(head, rodada, tentativa):
    """A entrada de uma tentativa (com a tentativa alocada ou `None`). Instâncias estáveis,
    para o cache por identidade."""
    chave = (head, rodada, tentativa)
    if chave not in _cache_entrada:
        e = copy.deepcopy(ENTRADA_BASE)
        e.update({"head": head, "rodada": rodada, "tentativa": tentativa})
        e["arvore"]["head_antes"] = e["arvore"]["head_depois"] = head
        e["ci"]["runs"][0]["head_sha"] = head
        _cache_entrada[chave] = e
    return _cache_entrada[chave]


def envelope(rodada, tentativa, estado, head):
    chave = (rodada, tentativa, estado, head)
    if chave in _cache_env:
        return _cache_env[chave]
    base = entrada_de(head, rodada, None)
    env = {"kind": "review_attempt", "version": 1, "projeto": base["projeto"], "issue": base["issue"],
           "pr": base["pr"], "serie": base["serie"], "rodada": rodada, "tentativa": tentativa,
           "head": head, "estado": estado, "motivos": []}
    if estado == "recusado-confidencialidade":
        env.update({"motivos": ["segredo"], "ocorrencia": {"fonte": "execution_result_v1", "id": "exec-r2",
                                                           "tentativa_coordenacao": None}})
    else:
        rrx = None
        if estado in ("valido", "julgamento-invalido"):
            rrx = copy.deepcopy(RESULTADO_BASE)
            rrx.update({"head": head, "rodada": rodada})
        env.update({"sha256_bruto": "0" * 64, "entrada": rr._entrada_comparavel(base, base),
                    "sanitizacao": {"alterados": []}, "resultado": rrx,
                    "falha": None if rrx else {"codigos": ["x"], "tamanho_bruto": 1}})
    _cache_env[chave] = env
    return env


# substituições sintéticas (ver o cabeçalho)
rr._recalcular = lambda env, anterior: (env["estado"], [])
rr._codigos_classificacao = lambda env, serie, repo: set(((env.get("entrada") or {}).get("_classif")) or [])
rr.fatos_da_transicao = lambda repo, a, b, base: (a != b, False, True)
_memo_cmp = {}
_orig_cmp = rr._entrada_comparavel


def _cmp(entrada, hist_e):
    k = (id(entrada), id(hist_e))
    if k not in _memo_cmp:  # guarda as referências: o id de um objeto liberado não é reaproveitado
        _memo_cmp[k] = (entrada, hist_e, _orig_cmp(entrada, hist_e))
    return _memo_cmp[k][2]


rr._entrada_comparavel = _cmp
_memo_sha = {}
_orig_sha = rr._sha_env


def _sha(env):
    k = id(env)
    if k not in _memo_sha:
        _memo_sha[k] = (env, _orig_sha(env))
    return _memo_sha[k][1]


rr._sha_env = _sha
OK = {"codigos": set(), "abandonadas": []}


def gate(env, historico, verificacao=None, entrada=None):
    entrada = entrada if entrada is not None else entrada_de(env["head"], env["rodada"], env["tentativa"])
    return rr.avaliar_gate(env, entrada, historico, None, verificacao or OK)


def saida(out):
    return json.dumps(out, sort_keys=True, ensure_ascii=False)


def propriedades_basicas(nome, out, entrada_head):
    """P1, P2 e P8 sobre uma saída."""
    check(f"P1 {nome}", out["pronto_revisao"] == (out["bloqueios"] == []), saida(out))
    check(f"P2 {nome}", set(out["bloqueios"]) <= rr.CATALOGO_CODIGOS, saida(out))
    check(f"P8 {nome}", out["avaliado_em_head"] == entrada_head, saida(out))


# ---------------------------------------------------------------------------
# Séries: enumeração exaustiva e aleatória (P1, P2, P3, P4, P8)
# ---------------------------------------------------------------------------
LEIAUTES = {"3 rodadas": ((1, 1), (2, 1), (3, 1)), "3 tentativas": ((1, 1), (1, 2), (1, 3)),
            "rodada 1 e rodada 2 com 2": ((1, 1), (2, 1), (2, 2)), "2 tentativas e uma rodada": ((1, 1), (1, 2), (2, 1))}


def serie_de(chaves, escolhas):
    return [envelope(r, t, est, head) for (r, t), (est, head) in zip(chaves, escolhas)]


def verificar_serie(serie, rotulo, p3=True):
    """Para cada envelope e cada prefixo que o contém: P1, P2, P3 e P8; e P4 entre os prefixos
    (acrescentar uma tentativa posterior nunca leva de false para true, e só o último autoriza)."""
    n = len(serie)
    for i, env in enumerate(serie):
        flags = []
        for j in range(i, n):
            hist = serie[:j + 1]
            out = gate(env, hist)
            if p3:
                check(f"P3 {rotulo}", saida(gate(env, hist)) == saida(out), "saída diferente na segunda execução")
            propriedades_basicas(f"{rotulo} env{i} hist{j}", out, env["head"])
            if j > i:
                check(f"P4 {rotulo} env{i} hist{j}: com tentativa posterior nunca autoriza", not out["pronto_revisao"], saida(out))
            flags.append(out["pronto_revisao"])
        if not flags[0]:
            check(f"P4 {rotulo} env{i}: false não é restaurado", not any(flags), str(flags))


inicio = time.time()
combos = list(itertools.product(ESTADOS, HEADS[:2]))
n_exaustivas = 0
for nome, chaves in LEIAUTES.items():
    for escolhas in itertools.product(combos, repeat=3):
        verificar_serie(serie_de(chaves, escolhas), f"exaustiva[{nome}]")
        n_exaustivas += 1
for tam in (1, 2):
    for chaves in (((1, 1),), ((1, 1), (2, 1)), ((1, 1), (1, 2))):
        if len(chaves) != tam:
            continue
        for escolhas in itertools.product(combos, repeat=tam):
            verificar_serie(serie_de(chaves, escolhas), "exaustiva[curta]")
            n_exaustivas += 1
t_exaust = time.time() - inicio

rnd = random.Random(SEMENTE)
inicio = time.time()
N_ALEATORIAS = 10_000
for k in range(N_ALEATORIAS):
    n = rnd.randint(1, 6)
    rod, tent, chaves = 1, 0, []
    for _ in range(n):
        if chaves and rnd.random() < 0.5:
            rod, tent = rod + 1, 1
        else:
            tent += 1
        chaves.append((rod, tent))
    escolhas = [(rnd.choice(ESTADOS), rnd.choice(HEADS)) for _ in range(n)]
    verificar_serie(serie_de(chaves, escolhas), f"aleatoria#{k}", p3=(k % 10 == 0))
t_aleat = time.time() - inicio

# ---------------------------------------------------------------------------
# P6 e uma fixture por código: condições impeditivas da matriz
# ---------------------------------------------------------------------------


class Ctx:
    """Cenário-base sem bloqueio: a R3 válida e aprovadora, depois da R1 e da R2 (três heads,
    duas correções no ciclo 1, nenhum achado grave aberto)."""

    def __init__(self):
        self.serie = [envelope(1, 1, "valido", HEADS[0]), envelope(2, 1, "valido", HEADS[1]),
                      envelope(3, 1, "valido", HEADS[2])]
        self.env = self.serie[2]
        self.hist = list(self.serie)
        self.entrada = copy.deepcopy(entrada_de(HEADS[2], 3, 1))
        self.verif = {"codigos": set(), "abandonadas": []}

    def copia(self):
        c = Ctx.__new__(Ctx)
        c.serie = self.serie
        c.env = copy.deepcopy(self.env)
        c.hist = [c.env if e is self.env else e for e in self.hist]
        c.entrada = copy.deepcopy(self.entrada)
        c.verif = {"codigos": set(self.verif["codigos"]), "abandonadas": list(self.verif["abandonadas"])}
        return c

    def rodar(self):
        return rr.avaliar_gate(self.env, self.entrada, self.hist, None, self.verif)


def _lb(c, add=None, rem=None):
    if c.entrada["labels"] is not None:
        if add and add not in c.entrada["labels"]:
            c.entrada["labels"].append(add)
        if rem and rem in c.entrada["labels"]:
            c.entrada["labels"].remove(rem)


def _ci(c, **kw):
    c.entrada["ci"].update(kw)


def _nova(c, r, t, estado, head):
    c.hist.append(envelope(r, t, estado, head))


def _drift(c, valor):
    c.entrada["base"]["drift"] = valor


def _hist_cod(codigo):
    return lambda c: c.verif["codigos"].add(codigo)


def _div(campo, mut):
    """Muda a entrada atual num campo não fresco, e o código esperado."""
    return lambda c: mut(c.entrada)


def _sem_sci(c):
    c.entrada["ci"] = {"situacao": "sem-ci", "runs": []}
    c.env["resultado"]["cas"][0]["estado"] = "pendente-ci"


def _ciclo_incoerente(c):
    for alvo in (c.env["entrada"], c.entrada):
        alvo["ciclo"] = {"id": 2, "abertura": None, "fonte": "inicial"}


def _limite(c):
    c.env["resultado"]["achados"] = [{"id": "A9", "estado": "aberto", "severidade": "bloqueante"}]


def _dod(c):
    c.env["resultado"]["dod"] = [{"id": "D1", "estado": "nao-atendido"}]


def _piso(c):
    c.env["resultado"]["piso"]["cas"] = False


def _g(c, caminho, valor):
    alvo = c.env["resultado"]
    for p in caminho[:-1]:
        alvo = alvo[p]
    alvo[caminho[-1]] = valor


IMP_H = ("resultado-invalido",)
# (código, grupo, mutador, códigos que a condição obrigatoriamente traz)
CONDICOES = [
    ("resultado-invalido", "estado", lambda c: c.env.__setitem__("estado", "parcial"), ("resultado-invalido",)),
    ("execucao-nao-confirmada", "execucao", lambda c: c.entrada["execucao"].__setitem__("status", "failed"),
     ("execucao-nao-confirmada", "entrada-divergente:execucao")),
    ("veredito", "veredito", lambda c: _g(c, ["veredito"], "corrigir"), ("veredito",)),
    ("modo-nao-suportado", "modo", lambda c: _g(c, ["modo"], "incremental"), ("modo-nao-suportado",)),
    ("rodada", "rodada", lambda c: c.entrada.__setitem__("rodada", 4), ("rodada", "resultado-invalido")),
    ("tentativa", "tentativa", lambda c: c.entrada.__setitem__("tentativa", None), ("tentativa",)),
    ("rodada-superada", "serie", lambda c: _nova(c, 4, 1, "parcial", HEADS[0]), ("rodada-superada",)),
    ("tentativa-superada", "serie", lambda c: _nova(c, 3, 2, "parcial", HEADS[2]), ("tentativa-superada",)),
    ("tentativa-pendente", "pendente", _hist_cod("tentativa-pendente"), ("tentativa-pendente",)),
    ("resultado-nao-registrado", "serie", lambda c: c.hist.remove(c.env), ("resultado-nao-registrado", "resultado-invalido")),
    ("historico-ambiguo", "serie", lambda c: _nova(c, 3, 2, "valido", HEADS[0]), ("historico-ambiguo", "tentativa-superada")),
    ("historico-lacuna", "serie", lambda c: c.hist.remove(c.serie[1]), ("historico-lacuna", "resultado-invalido")),
    ("projeto", "projeto", lambda c: c.entrada["projeto"].__setitem__("repo_id", 7), ("projeto",)),
    ("issue", "issue", lambda c: c.entrada.__setitem__("issue", 7), ("issue",)),
    ("serie", "serie-nome", lambda c: c.entrada.__setitem__("serie", "outra"), ("serie",)),
    ("pr", "pr", lambda c: c.entrada.__setitem__("pr", None), ("pr",)),
    ("head", "head", lambda c: c.entrada.__setitem__("head", HEADS[0]), ("head", "veredito")),
    ("base", "base-id", lambda c: c.entrada["base"].__setitem__("ref", "origin/outra"), ("base",)),
    ("entrada-divergente:cas_esperados", "cas", lambda c: c.entrada["cas_esperados"].append("CA9"),
     ("entrada-divergente:cas_esperados", "cas-incompletos")),
    ("entrada-divergente:arvore", "arvore", lambda c: c.entrada["arvore"].__setitem__("status_depois", "?? x"),
     ("entrada-divergente:arvore",)),
    ("entrada-divergente:ambiente_atual", "ambiente", lambda c: c.entrada["ambiente_atual"]["ferramentas"].__setitem__("python", "9"),
     ("entrada-divergente:ambiente_atual",)),
    ("entrada-divergente:dod_blob", "dod_blob", lambda c: c.entrada.__setitem__("dod_blob", "d" * 40),
     ("entrada-divergente:dod_blob",)),
    ("entrada-divergente:motivo_rodada", "motivo", lambda c: c.entrada.__setitem__("motivo_rodada", "base"),
     ("entrada-divergente:motivo_rodada",)),
    ("entrada-divergente:ciclo", "ciclo-div", lambda c: c.entrada.__setitem__(
        "ciclo", {"id": 1, "abertura": None, "fonte": "inicial", "x": 1}), ("entrada-divergente:ciclo",)),
    ("spec-indeterminada", "spec-ind", lambda c: c.entrada["aprovacao"].__setitem__("evento", None), ("spec-indeterminada",)),
    ("spec-nao-aprovada", "spec-nao", lambda c: c.entrada["aprovacao"].__setitem__("revogada", True), ("spec-nao-aprovada",)),
    ("spec-diverge", "spec-div", lambda c: c.entrada["spec"].__setitem__("blob", "9" * 40), ("spec-diverge",)),
    ("evidencia-incompativel", "classif", lambda c: c.env["entrada"].__setitem__("_classif", ["evidencia-incompativel"]),
     ("evidencia-incompativel",)),
    ("entrada-incoerente", "ciclo-inc", _ciclo_incoerente, ("entrada-incoerente",)),
    ("ci-ausente", "ci", lambda c: _ci(c, runs=[]), ("ci-ausente",)),
    ("ci-pendente", "ci", lambda c: c.entrada["ci"]["runs"][0].update(status="in_progress", conclusao=None), ("ci-pendente",)),
    ("ci-vermelho", "ci", lambda c: c.entrada["ci"]["runs"][0].update(conclusao="failure"), ("ci-vermelho",)),
    ("ci-outro-head", "ci", lambda c: c.entrada["ci"]["runs"][0].update(head_sha=HEADS[0]), ("ci-outro-head",)),
    ("ci-indeterminado", "ci", lambda c: _ci(c, situacao="indeterminado"), ("ci-indeterminado",)),
    ("sem-ci-sem-verificacao", "ci", _sem_sci, ("sem-ci-sem-verificacao",)),
    ("base-sobreposicao", "drift", lambda c: _drift(c, "sobreposicao 1 a.py"), ("base-sobreposicao",)),
    ("base-conflito", "drift", lambda c: _drift(c, "conflito 1 a.py"), ("base-conflito",)),
    ("entrada-incompleta:base.drift", "drift", lambda c: _drift(c, "talvez"), ("entrada-incompleta:base.drift",)),
    ("piso", "piso", _piso, ("piso",)),
    ("dod", "dod", _dod, ("dod",)),
    ("pedido-pendente", "pedidos", lambda c: c.entrada.__setitem__("pedidos_pendentes", 1), ("pedido-pendente",)),
    ("entrada-incompleta:pedidos_pendentes", "pedidos", lambda c: c.entrada.__setitem__("pedidos_pendentes", None),
     ("entrada-incompleta:pedidos_pendentes",)),
    ("escalonado", "lb-esc", lambda c: _lb(c, "escalonado"), ("escalonado",)),
    ("acao-externa", "lb-acao", lambda c: _lb(c, "acao-externa"), ("acao-externa",)),
    ("precisa-info", "lb-info", lambda c: _lb(c, "precisa-info"), ("precisa-info",)),
    ("label sem spec-aprovada", "lb-spec", lambda c: _lb(c, rem="spec-aprovada"), ("spec-nao-aprovada",)),
    ("entrada-incompleta:labels", "lb-nulo", lambda c: c.entrada.__setitem__("labels", None), ("entrada-incompleta:labels",)),
    ("entrada-incompleta:ciclo", "ciclo-nulo", lambda c: c.entrada.__setitem__("ciclo", None),
     ("entrada-incompleta:ciclo", "entrada-divergente:ciclo")),
    ("limite-correcoes", "limite", _limite, ("limite-correcoes",)),
]
for cod in ("historico-nao-verificado", "historico-inacessivel", "historico-corrompido", "historico-reescrito",
            "historico-ambiguo", "historico-lacuna", "historico-desatualizado", "historico-sem-ancora"):
    CONDICOES.append((f"{cod} (snapshot)", f"snap-{cod}", _hist_cod(cod), (cod, "resultado-invalido")))
# campos de grupos que não se combinam (a mesma estrutura mutada de dois jeitos)
CONFLITOS = {frozenset(p) for p in [("lb-nulo", "lb-esc"), ("lb-nulo", "lb-acao"), ("lb-nulo", "lb-info"),
                                    ("lb-nulo", "lb-spec"), ("ciclo-nulo", "ciclo-div"), ("ciclo-nulo", "ciclo-inc"),
                                    ("ciclo-div", "ciclo-inc"), ("ci", "ci"), ("estado", "serie"),
                                    ("estado", "classif"), ("estado", "limite"), ("estado", "veredito"),
                                    ("estado", "modo"), ("estado", "piso"), ("estado", "dod"), ("limite", "veredito"),
                                    ("serie", "limite"), ("serie", "classif"), ("serie", "veredito"),
                                    ("serie", "modo"), ("serie", "piso"), ("serie", "dod"),
                                    ("limite", "classif"), ("ciclo-inc", "limite"), ("estado", "rodada"), ("estado", "tentativa"),
                                    ("ciclo-nulo", "ciclo-div"), ("head", "ci"), ("serie", "head"), ("serie", "rodada"),
                                    ("serie", "tentativa"), ("head", "veredito"), ("serie", "estado")]}

base = Ctx()
out_base = base.rodar()
check("cenário-base sem bloqueio", out_base["pronto_revisao"] and out_base["bloqueios"] == [], saida(out_base))
check("cenário-base: correções do ciclo e da issue", (out_base["correcoes_total_issue"], out_base["correcoes_ciclo"]) == (2, 2),
      saida(out_base))
unitarias = {}
for nome, grupo, mut, esperados in CONDICOES:
    c = base.copia()
    mut(c)
    out = c.rodar()
    unitarias[nome] = (grupo, mut, esperados)
    check(f"condição {nome}: traz {', '.join(esperados)}", set(esperados) <= set(out["bloqueios"]) and not out["pronto_revisao"],
          saida(out))
    propriedades_basicas(f"condição {nome}", out, c.entrada["head"])
    check(f"condição {nome}: o código e as implicações são os únicos extras previstos",
          set(out["bloqueios"]) - set(esperados) - {"resultado-invalido"} <= {
              "veredito", "ci-outro-head", "entrada-divergente:ciclo", "tentativa-superada", "cas-incompletos",
              "historico-ambiguo", "resultado-nao-registrado", "historico-lacuna", "rodada-superada",
              "limite-correcoes"}, saida(out))
nomes = list(unitarias)
n_pares = 0
for a, b in itertools.combinations(nomes, 2):
    ga, ma, ea = unitarias[a]
    gb, mb, eb = unitarias[b]
    if ga == gb or frozenset((ga, gb)) in CONFLITOS:
        continue
    c = base.copia()
    ma(c)
    mb(c)
    out = c.rodar()
    n_pares += 1
    check(f"P6 par ({a}, {b})", set(ea) | set(eb) <= set(out["bloqueios"]), saida(out))
    propriedades_basicas(f"par ({a}, {b})", out, c.entrada["head"])
# o fechamento: nenhum código foi descartado pela composição
check("P2: nenhum código fora do catálogo foi emitido pelo gate", rr.FORA_DO_CATALOGO == [], str(rr.FORA_DO_CATALOGO))
# P2: o catálogo inteiro está coberto por uma condição (uma fixture por código)
cobertos = set()
for nome, grupo, mut, esperados in CONDICOES:
    cobertos |= set(esperados)
cobertos |= {"resultado-invalido"}
faltam = sorted(rr.CATALOGO_CODIGOS - cobertos)
check("cada código do catálogo tem uma fixture sintética (ou a do .sh: ver README)", set(faltam) <= {
    "entrada-incompleta:ciclo"} | set(), f"sem fixture: {faltam}")

# ---------------------------------------------------------------------------
# P5: o valor gravado não entra na decisão
# ---------------------------------------------------------------------------
orig = base.rodar()
for nome, mut in {
        "estado gravado": lambda c: c.env.__setitem__("estado", "julgamento-invalido"),
        "validade gravada": lambda c: c.env["resultado"].__setitem__("validade", {"resultado": "invalido", "execucao": None, "motivo": "x"}),
        "gate gravado": lambda c: c.env["resultado"].__setitem__("gate", {"pronto_revisao": False, "avaliado_em_head": HEADS[0],
                                                                         "spec_aprovada_confere": False, "evidencias_ci": [], "bloqueios": ["x"]}),
        "pronto_revisao gravado": lambda c: c.env["resultado"].__setitem__("gate", {"pronto_revisao": True, "bloqueios": []}),
        "conta_como_correcao gravado": lambda c: c.env["resultado"].__setitem__("conta_como_correcao", True),
        "medicao gravada": lambda c: c.env["resultado"].__setitem__("medicao", {"chamadas_julgador": 99})}.items():
    c = base.copia()
    mut(c)
    out = c.rodar()
    # a única mudança admitida vem do recálculo da validade: resultado-invalido e, como no #134,
    # o limite-correcoes que um resultado inválido com duas correções no ciclo faz valer
    check(f"P5 {nome}", out["bloqueios"] == orig["bloqueios"] or (
        set(orig["bloqueios"]) <= set(out["bloqueios"])
        and set(out["bloqueios"]) - set(orig["bloqueios"]) <= {"resultado-invalido", "limite-correcoes"}),
        saida(out))

# ---------------------------------------------------------------------------
# P7: erro de leitura do snapshot vira código, nunca exceção
# ---------------------------------------------------------------------------
rnd7 = random.Random(SEMENTE + 7)
tmp = tempfile.mkdtemp(prefix="gate-p7-")
try:
    custodia = os.path.join(tmp, "custodia")
    os.makedirs(custodia, mode=0o700)
    lixos = [b"", b"{", b"[]", b"null", b'{"kind":"review_snapshot"}', b'{"kind":"review_snapshot","version":1}',
             b'{"kind":"review_snapshot","version":1,"estado":"ok","arquivos":[],"issue":1,"serie":"a","execucao":{},"custodia":{}}',
             b'{"kind":"review_snapshot","version":1,"estado":"x","arquivos":{},"issue":"1","serie":3,"execucao":null,"custodia":3}',
             bytes(rnd7.randrange(256) for _ in range(300)), '{"a":"\ud800"}'.encode("utf-8", "surrogatepass")]
    for i, lixo in enumerate(lixos):
        pasta = os.path.join(tmp, f"s{i}")
        os.makedirs(pasta)
        with open(os.path.join(pasta, "manifesto.json"), "wb") as f:
            f.write(lixo)
        try:
            verif, envs = rr.verificar_snapshot(pasta, custodia, [])
            ok = isinstance(verif["codigos"], set) and bool(verif["codigos"]) and not (verif["codigos"] - rr.CATALOGO_CODIGOS)
            check(f"P7 manifesto ilegível #{i} vira código", ok, str(verif))
        except Exception as e:  # noqa: BLE001
            check(f"P7 manifesto ilegível #{i} vira código", False, f"exceção {type(e).__name__}: {e}")
    for caminho in (os.path.join(tmp, "nao-existe"), os.path.join(tmp, "s0", "manifesto.json")):
        try:
            verif, _ = rr.verificar_snapshot(caminho, custodia, None)
            check(f"P7 pasta inacessível {os.path.basename(caminho)}", bool(verif["codigos"]), str(verif))
        except Exception as e:  # noqa: BLE001
            check(f"P7 pasta inacessível {os.path.basename(caminho)}", False, f"exceção {type(e).__name__}")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

duracao = t_exaust + t_aleat
print(f"semente={SEMENTE} series_exaustivas={n_exaustivas} (1.728 por leiaute de 3 tentativas, 4 leiautes) "
      f"series_aleatorias={N_ALEATORIAS} condicoes={len(CONDICOES)} pares_P6={n_pares} verificacoes={total} "
      f"duracao_exaustiva={t_exaust:.1f}s duracao_aleatoria={t_aleat:.1f}s duracao_total={duracao:.1f}s")
if falhas:
    print(f"{len(falhas)} falhas (de {total} verificações)")
    sys.exit(1)
print(f"{total}/{total} verificações das propriedades passaram")
