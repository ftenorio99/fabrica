"""Verifica os contratos B2.4 offline, sem abrir nenhum runtime de modelo."""

import concurrent.futures
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import tracemalloc
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PYTHON = sys.executable
MODULE_PATH = HERE / "normalize-result.py"
SPEC = importlib.util.spec_from_file_location("codex_result", MODULE_PATH)
normalizer = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = normalizer
sys.dont_write_bytecode = True
SPEC.loader.exec_module(normalizer)

RUN_ID = "a" * 32
SECRET = "FIXTURE_PRIVADA_NUNCA_PUBLICAR"
START = ({"type": "thread.started", "thread_id": SECRET}, {"type": "turn.started"})
USAGE = dict(zip(normalizer.COUNTERS, (100, 10, 3, 20, 2)))
DONE = {"type": "turn.completed", "usage": USAGE}
FAILED = {"type": "turn.failed", "error": {"message": SECRET}}
LEGACY_GOLDEN = "dd1de2471aad0f8bf66cdc419503fa0a2736b34a83a67bf93ccdbab2bdbc552d"


def item(kind="item.completed", text=SECRET):
    return {"type": kind, "item": {"id": "item_1", "type": "agent_message", "text": text}}


def encoded(*events):
    return b"".join(json.dumps(event, ensure_ascii=False).encode() + b"\n" for event in events)


def observed_stop(trigger, outcome="sent", at=9, signum=15):
    return {"trigger": trigger, "observed_ms": at, "received_signal": 2 if trigger == "cancellation" else None,
            "actions": [{"signal": signum, "observed_ms": at, "outcome": outcome}]}


class Lab:
    def __init__(self, root):
        self.path = root / RUN_ID
        self.path.mkdir(mode=0o700)

    @property
    def usage(self):
        return self.path / "usage-v1.json"

    def write(self, name, content):
        path = self.path / name
        path.write_bytes(content)
        path.chmod(0o600)
        return path

    def receipt(self, **changes):
        receipt = {
            "version": 1, "runtime": "codex", "run_id": RUN_ID, "issue": 256,
            "stage": "triagem", "duration_ms": 10, "started": True, "exit_code": 0,
            "signal": None, "capture": "complete", "supervisor_event": None, "local_error": None,
        }
        receipt.update(changes)
        self.write("observation.json", encoded(receipt))

    def input(self, stream=None, **receipt_changes):
        self.receipt(**receipt_changes)
        self.write("stdout.jsonl", encoded(*START, DONE) if stream is None else stream)
        self.write("stderr.log", (SECRET + " quota auth permission denied\n").encode() + b"\xff")

    def argv(self):
        return ["--run-dir", str(self.path), "--protocol", normalizer.PROTOCOL]

    def run(self, **limits):
        if limits:
            with patch.object(normalizer, "Limits", return_value=replace(normalizer.Limits(), **limits)):
                return self.run()
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = normalizer.main(self.argv())
        text = stdout.getvalue()
        usage = json.loads(self.usage.read_bytes()) if self.usage.exists() else None
        return code, json.loads(text) if text else None, stderr.getvalue(), usage


class TestResult(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="fabrica-normalize-")))
        self.lab = Lab(self.root)

    def new_lab(self):
        return Lab(Path(self.enterContext(tempfile.TemporaryDirectory(prefix="fabrica-normalize-"))))

    def project(self, state, reason, origin, result, *, code=0, duration=10):
        expected = {"version": 1, "runtime": "codex", "status": state, "reason": reason,
                    "exit_code": code, "origin": origin}
        if duration is not None:
            expected["metadata"] = {"duration_ms": duration}
        self.assertEqual(expected, result)

    def test_resultado_e_consumo_completo_byte_a_byte(self):
        messages = ({"type": "error", "message": SECRET},
                    {"type": "item.completed", "item": {
                        "id": SECRET, "type": "command_execution", "command": SECRET, "arguments": [SECRET]}},
                    {"type": "future.type", "ignored": SECRET})
        self.lab.input(encoded(*START, *messages, DONE))
        original = {name: (self.lab.path / name).read_bytes() for name in normalizer.RAW_NAMES}
        (code, result, stderr, usage) = self.lab.run()
        self.assertEqual(0, code)
        self.assertEqual("", stderr)
        self.project("succeeded", None, "executor", result)
        self.assertEqual("complete", usage["measurement"])
        self.assertEqual(USAGE, usage["tokens"])
        self.assertEqual({"configured": None, "observed": None}, usage["model"])
        self.assertEqual({"started": 1, "completed": 1, "accepted_snapshots": 1}, usage["turns"])
        self.assertEqual([], usage["reasons"])
        self.assertEqual(6, usage["source"]["line"])
        self.assertIsNone(usage["source"]["cli_version"])
        for name, content in original.items():
            self.assertEqual(content, (self.lab.path / name).read_bytes())
            self.assertEqual({"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()},
                             usage["source"]["artifacts"][name])
        self.assertNotIn(SECRET, self.lab.usage.read_text())
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertEqual(0o600, stat.S_IMODE(self.lab.usage.stat().st_mode))

    def test_recibo_ausente_invalido_ou_contraditorio(self):
        examples = (None, b"{}", b'{"version": true}', b'{"a":1,"a":2}', b"{\xff")
        for contents in examples:
            with self.subTest(contents=contents):
                lab = self.new_lab()
                if contents is not None:
                    lab.write("observation.json", contents)
                code, result, _, usage = lab.run()
                self.assertEqual(0, code)
                self.project("failed", "invalid_result", None, result, code=None, duration=None)
                self.assertIsNone(usage)
        for changes in ({"run_id": "b"*32}, {"signal": 15}, {"issue": True}, {"exit_code": -1},
                        {"exit_code": 256}, {"duration_ms": True}, {"capture": "not_started"},
                        {"started": 1}, {"stage": []}, {"local_error": "invalid_configuration"},
                        {"supervisor_event": {"trigger": "timeout"}},
                        {"supervisor_event": observed_stop("timeout", "error")},
                        {"supervisor_event": observed_stop("capture_failure")},
                        {"supervisor_event": observed_stop("timeout") | {"received_signal": 2}},
                        {"supervisor_event": observed_stop("cancellation", at=9) | {"observed_ms": 15}}):
            with self.subTest(changes=changes):
                lab = self.new_lab()
                lab.input(**changes)
                self.project("failed", "invalid_result", None, lab.run()[1], code=None, duration=None)
                self.assertFalse(lab.usage.exists())

    def test_falhas_pre_spawn_e_brutos_impossiveis(self):
        for error, reason in (("invalid_configuration", "configuration"), ("unsupported_profile", "configuration"),
                              ("spawn_failed", "execution"), ("capture_failed", "execution")):
            with self.subTest(error=error):
                lab = self.new_lab()
                lab.receipt(local_error=error, started=False, duration_ms=None, exit_code=None,
                            capture="not_started")
                _, result, _, usage = lab.run()
                self.project("failed", reason, "pre_exec", result, code=None, duration=None)
                self.assertEqual("unavailable", usage["measurement"])
                self.assertIsNone(usage["source"]["artifacts"]["stdout.jsonl"])
        lab = self.new_lab()
        lab.input(started=False, duration_ms=None, exit_code=None,
                  capture="not_started", local_error="spawn_failed")
        self.project("failed", "invalid_result", None, lab.run()[1], code=None, duration=None)
        self.assertFalse(lab.usage.exists())

    def test_falhas_locais_tem_precedencia(self):
        for changes, origin in (({"capture": "partial"}, None),
                                ({"capture": "partial", "local_error": "capture_failed"}, "observer"),
                                ({"capture": "complete", "local_error": "supervision_failed"}, "observer")):
            with self.subTest(changes=changes):
                lab = self.new_lab()
                lab.input(exit_code=17, **changes)
                self.project("failed", "execution", origin, lab.run()[1], code=17)

    def test_termino_nativo_e_mensagens_nao_provam_causa(self):
        messages = {"type": "turn.failed", "error": {"message":
                    "permission denied HTTP 429 rate_limit exhausted auth " + SECRET}}
        for code in (2, 124, 130, 143):
            with self.subTest(code=code):
                lab = self.new_lab()
                lab.input(encoded(*START, messages), exit_code=code)
                self.project("failed", "execution", "executor", lab.run()[1], code=code)
        for trigger in (None, "timeout", "cancellation"):
            with self.subTest(trigger=trigger):
                lab = self.new_lab()
                stop = observed_stop(trigger) if trigger else None
                lab.input(exit_code=None, signal=15, supervisor_event=stop)
                self.project("failed", "execution", "executor", lab.run()[1], code=None)

    def test_disputa_de_termino_e_saida_natural(self):
        for trigger in ("timeout", "cancellation"):
            for outcome, at, expected in (("sent", 9, "failed"), ("sent", 10, "failed"),
                                           ("sent", 11, "succeeded"), ("no_target", 9, "succeeded")):
                with self.subTest(trigger=trigger, outcome=outcome, at=at):
                    lab = self.new_lab()
                    lab.input(supervisor_event=observed_stop(trigger, outcome, at))
                    self.project(expected, None, None if expected == "failed" else "executor", lab.run()[1])
            lab = self.new_lab()
            lab.input(supervisor_event=observed_stop(trigger, "error"), local_error="supervision_failed")
            self.project("failed", "execution", "observer", lab.run()[1])

    def test_regra_de_falha_sem_codigo_e_sem_evidencia_suficiente(self):
        self.lab.input(encoded(*START, FAILED), exit_code=None)
        self.project("failed", "execution", None, self.lab.run()[1], code=None)
        lab = self.new_lab()
        lab.input(exit_code=None)
        self.project("failed", None, None, lab.run()[1], code=None)

    def test_stream_invalido_vazio_incompativel_e_sem_terminal(self):
        for stream in (b"", b"{\xff}\n", b"{\n", b"\n", encoded(*START),
                       encoded(*START, FAILED), encoded(*START[1:], DONE),
                       encoded(DONE, *START), encoded(*START, DONE) + b"truncado",
                       encoded(*START, DONE) + b'{"type":"x","type":"y"}\n',
                       encoded(*START, DONE) + b'{"type":"x","value":NaN}\n',
                       encoded(*START, {"type": "error"}, DONE),
                       encoded(*START, DONE) + b'{"type":"x","value":1e99999}\n',
                       encoded(*START, DONE) + b'{"type":"x","v":{"x":1,"x":2}}\n'):
            with self.subTest(stream=stream):
                lab = self.new_lab()
                lab.input(stream)
                self.project("failed", "invalid_result", "executor", lab.run()[1])
        lab = self.new_lab()
        lab.input(cli_version="0.173.0")
        code, result, _, usage = lab.run()
        self.assertEqual(0, code)
        self.project("failed", "invalid_result", "executor", result)
        self.assertEqual("unavailable", usage["measurement"])
        self.assertIn("unsupported_protocol", usage["reasons"])
        self.assertEqual("0.173.0", usage["source"]["cli_version"])
        lab = self.new_lab()
        lab.input()
        (lab.path / "stderr.log").unlink()
        self.project("failed", "invalid_result", "executor", lab.run()[1])

    def test_rejeita_versao_livre_no_recibo_sem_expor_valor(self):
        for sample in ("fixture-private-version-secret", "0.172.0-private-token", "0.0172.0", "0.172"):
            with self.subTest(sample=sample):
                lab = self.new_lab()
                lab.input(cli_version=sample)
                code, result, stderr, usage = lab.run()
                self.assertEqual(0, code)
                self.project("failed", "invalid_result", None, result, code=None, duration=None)
                self.assertIsNone(usage)
                self.assertNotIn(sample, stderr)
                self.assertNotIn(sample, json.dumps(result))

    def test_envelopes_conhecidos_invalidos_e_eventos_tardios(self):
        error = {"type": "error", "message": SECRET}
        sequences = [(*START, DONE, error)]
        for kind in normalizer.ITEM_EVENTS:
            sequences.extend((
                (*START, {"type": kind, "item": False}, DONE),
                (*START, {"type": kind, "item": {"id": 1, "type": "agent_message"}}, DONE),
                (*START, {"type": kind, "item": {"id": "item_1"}}, DONE),
                (*START, DONE, item(kind)),
            ))
        for sequence in sequences:
            with self.subTest(sequence=sequence):
                lab = self.new_lab()
                lab.input(encoded(*sequence))
                _, result, _, usage = lab.run()
                self.project("failed", "invalid_result", "executor", result)
                self.assertEqual("unavailable", usage["measurement"])
                self.assertIn("stream_invalid", usage["reasons"])
        self.lab.input(encoded(*START, item("item.started"), error, DONE, {"type": "future.event"}))
        self.project("succeeded", None, "executor", self.lab.run()[1])

    def test_nativo_incompativel_com_completo_nao_altera_cobertura(self):
        self.lab.input(exit_code=7, cli_version="0.172.0")
        _, result, _, usage = self.lab.run()
        self.project("failed", "execution", "executor", result, code=7)
        self.assertEqual("complete", usage["measurement"])
        self.assertEqual("0.172.0", usage["source"]["cli_version"])

    def test_contadores_ausentes_zeros_ambiguos_comprovados_e_invalidos(self):
        counters = {"input_tokens": 0, "cached_input_tokens": 0,
                    "output_tokens": 9, "reasoning_output_tokens": True}
        self.lab.input(encoded(*START, {"type": "turn.completed", "usage": counters}))
        _, result, _, usage = self.lab.run()
        self.project("succeeded", None, "executor", result)
        self.assertEqual("partial", usage["measurement"])
        self.assertEqual(dict(zip(normalizer.COUNTERS, (0, None, None, 9, None))), usage["tokens"])
        self.assertEqual(dict(zip(normalizer.COUNTERS, (
            "reported", "ambiguous_default", "missing", "reported", "invalid"))), usage["field_state"])
        self.assertEqual(dict(zip(normalizer.COUNTERS, (
            "complete", "unavailable", "unavailable", "complete", "unavailable"))), usage["counter_coverage"])
        for sample in (-1, 2**63, False, 1.5, "2", None):
            for field in normalizer.COUNTERS:
                with self.subTest(sample=sample, field=field):
                    lab = self.new_lab()
                    event = DONE | {"usage": USAGE | {field: sample}}
                    lab.input(encoded(*START, event))
                    _, result, _, usage = lab.run()
                    self.project("succeeded", None, "executor", result)
                    self.assertEqual("partial", usage["measurement"])
                    self.assertEqual("invalid", usage["field_state"][field])

    def test_default_zero_sem_uso_e_semantica_de_provedor_nao_presumida(self):
        for event in ({"type": "turn.completed"}, DONE | {"usage": dict.fromkeys(normalizer.COUNTERS, 0)}):
            lab = self.new_lab()
            lab.input(encoded(*START, event))
            _, result, _, usage = lab.run()
            self.project("succeeded", None, "executor", result)
            self.assertEqual("unavailable", usage["measurement"])
            self.assertTrue(all(amount is None for amount in usage["tokens"].values()))
        self.lab.input(encoded(*START, DONE | {"usage": USAGE | {"input_tokens": 8, "output_tokens": 1}}))
        _, _, _, usage = self.lab.run()
        self.assertEqual(10, usage["tokens"]["cached_input_tokens"])
        self.assertEqual(2, usage["tokens"]["reasoning_output_tokens"])
        self.assertEqual("complete", usage["measurement"])

    def test_snapshots_duplicados_ou_contraditorios_nunca_sao_somados(self):
        for tail, measurement in (((DONE,), "partial"),
                                  ((DONE | {"usage": USAGE | {"input_tokens": 150}},), "unavailable"),
                                  ((FAILED,), "unavailable"), (({"type": "turn.started"},), "unavailable"),
                                  (({"type": "thread.started", "thread_id": "outra"},), "unavailable")):
            with self.subTest(tail=tail):
                lab = self.new_lab()
                lab.input(encoded(*START, DONE, *tail))
                _, result, _, usage = lab.run()
                self.project("failed", "invalid_result", "executor", result)
                self.assertEqual(measurement, usage["measurement"])
                self.assertEqual(100 if measurement == "partial" else None, usage["tokens"]["input_tokens"])

    def test_interrupcao_preserva_snapshot_em_prefixo_atribuivel(self):
        self.lab.input(encoded(*START, DONE) + b'{"type":"item.', exit_code=None, signal=15,
                       capture="partial", supervisor_event=observed_stop("cancellation"))
        _, result, _, usage = self.lab.run()
        self.project("failed", "execution", None, result, code=None)
        self.assertEqual("partial", usage["measurement"])
        self.assertEqual(USAGE, usage["tokens"])
        self.assertEqual({"capture_incomplete", "stream_truncated"}, set(usage["reasons"]))
        lab = self.new_lab()
        lab.input(encoded(*START, FAILED), exit_code=1)
        self.assertEqual("unavailable", lab.run()[3]["measurement"])

    def test_limites_estruturais_com_hash_integral_r01(self):
        tail = encoded(item("item.updated", "x" * 128))
        payload = encoded(*START, DONE) + tail
        dimensions = (
            ({"line": len(tail) - 1}, payload),
            ({"events": 3}, payload),
            ({"depth": 2}, encoded(*START, DONE) + b'{"type":"x","v":{"a":{}}}\n'),
            ({"elements": 30}, encoded(*START, DONE) + b'{"type":"x","v":[' + b'1,' * 50 + b'0]}\n'),
            ({"number": 10}, encoded(*START, DONE) + b'{"type":"x","v":12345678901}\n'),
        )
        for limits, data in dimensions:
            with self.subTest(limits=limits):
                lab = self.new_lab()
                lab.input(data)
                _, result, _, usage = lab.run(**limits)
                self.project("failed", "invalid_result", "executor", result)
                self.assertEqual("unavailable", usage["measurement"])
                self.assertIn("stream_limit", usage["reasons"])
                self.assertEqual({"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()},
                                 usage["source"]["artifacts"]["stdout.jsonl"])
                self.assertTrue(all(value is None for value in usage["tokens"].values()))

    def test_limites_fisicos_omitem_sidecar_r01(self):
        for option, name in zip(("receipt", "stdout", "stderr"), normalizer.RAW_NAMES):
            with self.subTest(option=option):
                lab = self.new_lab()
                lab.input()
                size = (lab.path / name).stat().st_size
                code, result, _, usage = lab.run(**{option: size - 1})
                self.assertEqual(0, code)
                self.assertEqual("invalid_result", result["reason"])
                self.assertIsNone(usage)
                self.assertFalse(lab.usage.exists())
                self.assertEqual("succeeded", lab.run(**{option: size})[1]["status"])
        self.lab.input()
        self.assertEqual("succeeded", self.lab.run(events=3,
                                                  line=max(map(len, encoded(*START, DONE).splitlines(True))))[1]["status"])

    def test_buffer_de_leitura_fisica_so_consulta_um_byte_adicional(self):
        original = io.BytesIO(b"a" * 200000)
        raw = normalizer.BoundedRaw(original, 23)
        with io.BufferedReader(raw, 65536) as reader:
            self.assertEqual(24, len(reader.readline()))
            self.assertEqual(24, original.tell())

    def test_fluxo_grande_nao_acumula_eventos(self):
        self.lab.input(encoded(*START) + encoded(item("item.updated", "x"*256)) * 6000 + encoded(DONE))
        tracemalloc.start()
        try:
            self.assertEqual("succeeded", self.lab.run()[1]["status"])
            _, maximum = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(maximum, 1024 * 1024)

    def test_rejeita_symlink_fifo_hardlink_e_diretorio_sem_bloqueio(self):
        for attack in ("symlink", "fifo", "hardlink", "directory"):
            with self.subTest(attack=attack):
                lab = self.new_lab()
                lab.input()
                target = lab.path / "stdout.jsonl"
                external = lab.path.parent / SECRET
                external.write_bytes(b"preservado")
                target.unlink()
                if attack == "symlink":
                    target.symlink_to(external)
                elif attack == "fifo":
                    os.mkfifo(target, 0o600)
                elif attack == "hardlink":
                    target.hardlink_to(external)
                else:
                    target.mkdir()
                process = subprocess.run([PYTHON, "-I", str(MODULE_PATH), *lab.argv()],
                                         timeout=3, capture_output=True)
                self.assertEqual(1, process.returncode)
                self.assertEqual(b"", process.stdout)
                self.assertNotIn(SECRET.encode(), process.stderr)
                self.assertFalse(lab.usage.exists())
                self.assertEqual(b"preservado", external.read_bytes())

    def test_ancestral_simbolico_e_tentativa_nao_privada(self):
        self.lab.input()
        alias = self.root.parent / (self.root.name + "-alias")
        alias.symlink_to(self.root, target_is_directory=True)
        self.addCleanup(alias.unlink)
        self.assertEqual(1, subprocess.run([PYTHON, "-I", str(MODULE_PATH), "--run-dir",
                         str(alias / RUN_ID), "--protocol", normalizer.PROTOCOL],
                         capture_output=True, timeout=3).returncode)
        self.lab.path.chmod(0o755)
        self.assertEqual(1, self.lab.run()[0])
        self.assertFalse(self.lab.usage.exists())

    def test_substituicao_durante_leitura_aborta(self):
        self.lab.input()
        original = normalizer.Source.read
        replaced = False

        def swap(source, *args, **kwargs):
            nonlocal replaced
            data = original(source, *args, **kwargs)
            if source.name == "stdout.jsonl" and not replaced:
                target = self.lab.path / source.name
                target.rename(target.with_suffix(".anterior"))
                self.lab.write(source.name, encoded(*START, DONE))
                replaced = True
            return data

        with patch.object(normalizer.Source, "read", swap):
            code, result, stderr, sidecar = self.lab.run()
        self.assertEqual((1, None, None), (code, result, sidecar))
        self.assertNotIn(str(self.root), stderr)

    def test_concorrencia_publica_uma_vez_e_reutiliza(self):
        self.lab.input()
        ready = threading.Barrier(2, timeout=3)
        rename = normalizer.rename_once

        def simultaneously(*args):
            ready.wait()
            return rename(*args)

        with patch.object(normalizer, "rename_once", simultaneously):
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: normalizer.process_run(self.lab.path, normalizer.Limits()), range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual([self.lab.usage], list(self.lab.path.glob("*usage-v1*")))

    def test_r04_interrupcao_entre_sidecar_e_v1_reusa_bytes(self):
        self.lab.input()
        runner = """import importlib.util, os, sys
spec = importlib.util.spec_from_file_location('result', sys.argv[1])
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
sys.dont_write_bytecode = True
spec.loader.exec_module(module)
module.emit = lambda _: os._exit(77)
sys.exit(module.main(sys.argv[2:]))
"""
        process = subprocess.run([PYTHON, "-I", "-c", runner, str(MODULE_PATH), *self.lab.argv()],
                                 capture_output=True, timeout=4)
        self.assertEqual((77, b""), (process.returncode, process.stdout))
        previous, attrs = self.lab.usage.read_bytes(), self.lab.usage.stat()
        first = subprocess.run([PYTHON, "-I", str(MODULE_PATH), *self.lab.argv()], capture_output=True, timeout=4)
        second = subprocess.run([PYTHON, "-I", str(MODULE_PATH), *self.lab.argv()], capture_output=True, timeout=4)
        self.assertEqual((0, first.stdout, first.stderr), (second.returncode, second.stdout, second.stderr))
        self.assertEqual(0, first.returncode)
        self.project("succeeded", None, "executor", json.loads(second.stdout))
        self.assertEqual(previous, self.lab.usage.read_bytes())
        self.assertEqual((attrs.st_ino, attrs.st_mtime_ns),
                         (self.lab.usage.stat().st_ino, self.lab.usage.stat().st_mtime_ns))

    def test_falha_de_publicacao_e_sidecar_divergente(self):
        self.lab.input()
        with patch.object(normalizer, "rename_once", side_effect=OSError(28, SECRET)):
            code, result, stderr, usage = self.lab.run()
        self.assertEqual((1, None, None), (code, result, usage))
        self.assertNotIn(SECRET, stderr)
        self.assertEqual([], list(self.lab.path.glob(".usage-v1-*")))
        self.assertEqual(0, self.lab.run()[0])
        original = self.lab.usage.read_bytes()
        self.lab.write("stderr.log", b"alterado")
        code, result, _, _ = self.lab.run()
        self.assertEqual((1, None), (code, result))
        self.assertEqual(original, self.lab.usage.read_bytes())

    def test_claude_byte_a_byte_nas_fixtures_anteriores(self):
        # Execute apenas o trecho Python da suíte legada confiável, sem mudá-la.
        scripts = HERE.parent / "scripts"
        source = (scripts / "test-claude-result.sh").read_text()
        program = source.split("<<'PY'\n", 1)[1].rsplit("\nPY\n", 1)[0]
        calls = []
        run = subprocess.run

        def tracked(*args, **kwargs):
            process = run(*args, timeout=3, **kwargs)
            calls.append([process.returncode, process.stdout.hex(), process.stderr.hex()])
            return process

        with patch.object(sys, "argv", ["fixture", str(scripts / "claude-result.py")]), patch.object(
            subprocess, "run", tracked
        ), contextlib.redirect_stdout(io.StringIO()):
            exec(compile(program, "fixture Claude da baseline", "exec"), {})
        self.assertEqual(38, len(calls))
        self.assertEqual(LEGACY_GOLDEN, hashlib.sha256(json.dumps(calls, separators=(",", ":")).encode()).hexdigest())

    def test_executor_publico_continua_bloqueado(self):
        command = [PYTHON, "-I", str(HERE / "exec-stage.py"), "--runtime", "codex", "--stage", "triagem",
                   "--issue", "256", "--clone", "/fixture", "--worktree", "/fixture/.worktrees/256",
                   "--artifacts-root", "/fixture-runs", "--timeout-seconds", "1"]
        result = subprocess.run(command, env={"CLAUDECODE": "1", "FABRICA_HARNESS": "codex"},
                                capture_output=True, timeout=3)
        self.assertEqual((2, b""), (result.returncode, result.stdout))
        self.assertIn("contenção real não comprovada".encode(), result.stderr)


if __name__ == "__main__":
    unittest.main()
