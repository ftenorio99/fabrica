#!/usr/bin/env python3
"""Exercita o executor local sem instalar a CLI nem consumir modelos."""

import contextlib
import hashlib
import importlib.util
import io
import itertools
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("exec_stage", HERE / "exec-stage.py")
executor = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = executor
sys.dont_write_bytecode = True
SPEC.loader.exec_module(executor)

FAKE = """#!/usr/bin/python3
import json, os, signal, sys, time
from pathlib import Path
prompt = sys.stdin.buffer.read()
assert os.path.samefile(sys.argv[sys.argv.index('--cd') + 1], '.')
MODE
"""
REPORT = """print(json.dumps(dict(argv=sys.argv[1:], cwd=os.getcwd(),
    env=dict(os.environ), prompt=prompt.decode(), pid=os.getpid(), pgid=os.getpgrp())))
"""


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Fixture:
    def __init__(self, root):
        self.root = root
        self.clone = root / "clone"
        self.worktree = self.clone / ".worktrees/13"
        self.package = root / "package"
        self.home = root / "codex-home"
        self.artifacts = root / "runs"
        self.binary = root / "bin/codex"
        for path in (self.home, self.artifacts, self.binary.parent, self.package / "codex"):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.git("init", "-q", "-b", "main", self.clone, cwd=root)
        self.git("-c", "user.name=Teste", "-c", "user.email=teste@example.invalid",
                 "commit", "-q", "--allow-empty", "-m", "fixture")
        self.git("worktree", "add", "-q", "-b", "fixture-13", self.worktree)
        self.config = self.worktree / ".fabrica/codex-models.json"
        self.config.parent.mkdir()
        self.models()
        shutil.copyfile(HERE / "resolve-stage.py", self.package / "codex/resolve-stage.py")
        for name in executor.STAGES:
            skill = self.package / "skills" / name / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text(f"Fonte canônica de {name}.\n")
        self.fake(REPORT)

    def git(self, *args, cwd=None):
        return subprocess.check_output(
            ["/usr/bin/git", *args],
            cwd=cwd or self.clone, env={"HOME": str(self.home), "PATH": "/usr/bin:/bin",
                                        "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C.UTF-8"})

    def models(self, *, effort=None, model="codex-model-synthetic"):
        config = {"version": 1}
        for stage in executor.STAGES:
            config[stage] = {"runtime": "codex", "model": model}
            if effort is not None:
                config[stage]["reasoning_effort"] = effort
        self.config.write_text(json.dumps(config))

    def fake(self, content):
        self.binary.write_text(FAKE.replace("MODE", content))

    def profile(self):
        digests = {str(path.relative_to(self.package)): sha(path)
                   for path in self.package.rglob("*") if path.is_file()}
        digests["binary"] = sha(self.binary)
        return executor.FixtureProfile(self.package, self.binary, self.home, digests)

    def argv(self, **changes):
        fields = {"runtime": "codex", "stage": "triagem", "issue": "13",
                  "clone": self.clone, "worktree": self.worktree,
                  "artifacts-root": self.artifacts, "timeout-seconds": "10"}
        fields.update(changes)
        return [part for key, value in fields.items() if value is not None
                for part in (f"--{key}", str(value))]

    def run(self, profile=None, **changes):
        before = set(self.artifacts.iterdir())
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                code = executor.main(self.argv(**changes), fixture=profile or self.profile())
            except SystemExit as error:
                code = error.code
        new = set(self.artifacts.iterdir()) - before
        (directory,) = new if new else (None,)
        receipt = directory / "observation.json" if directory else None
        return code, stdout.getvalue(), stderr.getvalue(), directory, (
            json.loads(receipt.read_bytes()) if receipt and receipt.exists() else None)


class TestExecutor(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="fabrica-exec-")))
        self.lab = Fixture(self.root)

    def assert_refused(self, **args):
        code, stdout, stderr, _, receipt = self.lab.run(**args)
        self.assertEqual(2, code)
        self.assertEqual("", stdout)
        self.assertTrue(stderr.startswith("codex:"))
        self.assertNotIn(str(self.root), stderr)
        if receipt is not None:
            self.assertFalse(receipt["started"])
            self.assertEqual("not_started", receipt["capture"])

    def test_gate_publico_sem_override(self):
        launcher = [sys.executable, "-I", str(HERE / "exec-stage.py"), *self.lab.argv()]
        for injected in ({}, {"FABRICA_HARNESS": "codex", "FABRICA_CODEX_BIN": str(self.lab.binary),
                              "CLAUDECODE": "1", "PATH": str(self.lab.binary.parent)}):
            with self.subTest(injected=injected):
                result = subprocess.run(launcher, env=injected, capture_output=True, timeout=5)
                self.assertEqual(2, result.returncode)
                self.assertEqual(b"", result.stdout)
                self.assertIn("contenção real".encode(), result.stderr)
                self.assertEqual([], list(self.lab.artifacts.iterdir()))

    def test_selecao_argumentos_e_prompt_das_quatro_etapas(self):
        original = self.lab.git("worktree", "list", "--porcelain", "-z")
        shadow = self.lab.worktree / "skills/triagem"
        shadow.mkdir(parents=True)
        (shadow / "SKILL.md").write_text("TEXTO_EXTERNO_SOMBRA")
        spoof = self.lab.binary.parent / "claude"
        spoof.write_text("#!/bin/sh\nexit 99\n")
        spoof.chmod(0o755)
        with patch.dict(os.environ, {"CLAUDECODE": "1", "FABRICA_CLAUDE_BIN": str(spoof),
                                    "OPENCODE_SESSION_ID": "x", "ANTIGRAVITY_AGENT": "y",
                                    "GH_TOKEN": "credencial-fixture", "GIT_DIR": "/inválido",
                                    "BASH_ENV": "/não-ler", "PATH": str(spoof.parent)}):
            for stage in executor.STAGES:
                with self.subTest(stage=stage):
                    code, stdout, stderr, directory, receipt = self.lab.run(stage=stage)
                    self.assertEqual((0, directory.name + "\n", ""), (code, stdout, stderr))
                    self.assertEqual(("codex", stage, 13, 1, True, 0, None, "complete"),
                                     tuple(receipt[key] for key in (
                                         "runtime", "stage", "issue", "version", "started",
                                         "exit_code", "signal", "capture")))
                    data = json.loads((directory / "stdout.jsonl").read_bytes())
                    self.assertEqual(str(self.lab.worktree), data["cwd"])
                    self.assertEqual(data["pid"], data["pgid"])
                    self.assertEqual(executor.fixture_environment(self.lab.profile()), data["env"])
                    self.assertIn(f"Issue #13", data["prompt"])
                    self.assertIn(f"Fonte canônica de {stage}", data["prompt"])
                    self.assertNotIn("TEXTO_EXTERNO_SOMBRA", data["prompt"])
                    self.assertEqual(
                        ["-a", "never", "exec", "--json", "--color", "never", "--sandbox", "read-only",
                         "--cd", "/proc/self/cwd", "--model=codex-model-synthetic", "-"], data["argv"])
        self.assertEqual(original, self.lab.git("worktree", "list", "--porcelain", "-z"))

    def test_rejeita_uso_e_configuracao_invalidos(self):
        for values in ({"runtime": None}, {"runtime": "claude"}, {"stage": "avancar"},
                       {"issue": "01"}, {"issue": "3;false"}, {"timeout-seconds": None},
                       {"timeout-seconds": "0"}, {"timeout-seconds": "0.1"}):
            with self.subTest(values=values):
                self.assert_refused(**values)
        with self.subTest(values="configuração v1"):
            self.lab.config.write_text('{"version":2}')
            self.assert_refused()

    def test_modelo_e_esforco_sao_operandos(self):
        model = '-x"\\modelo'
        effort = 'alto"\\\n\x7f\0[tipo]=x é'
        self.lab.models(model=model, effort=effort)
        code, _, _, directory, _ = self.lab.run()
        self.assertEqual(0, code)
        argv = json.loads((directory / "stdout.jsonl").read_bytes())["argv"]
        self.assertEqual("--model=" + model, argv[-4])
        self.assertEqual("-c", argv[-3])
        self.assertEqual({"model_reasoning_effort": effort}, tomllib.loads(argv[-2]))
        self.assertEqual("-", argv[-1])

    def test_worktree_divergente_subpasta_e_symlink(self):
        self.assert_refused(worktree=self.lab.clone)
        folder = self.lab.worktree / "sub"
        folder.mkdir()
        self.assert_refused(worktree=folder)
        self.assert_refused(issue="14")
        moved = self.lab.worktree.with_name("moved")
        self.lab.worktree.rename(moved)
        self.lab.worktree.symlink_to(moved, target_is_directory=True)
        self.assert_refused()

    def test_common_dir_e_troca_entre_resolucao_e_spawn(self):
        moved = self.lab.worktree.with_name("moved")
        self.lab.worktree.rename(moved)
        self.lab.git("init", "-q", "-b", "main", self.lab.worktree)
        self.assert_refused()
        shutil.rmtree(self.lab.worktree)
        moved.rename(self.lab.worktree)
        actual_resolve = executor.resolve

        def replace(*args):
            config = actual_resolve(*args)
            self.lab.worktree.rename(moved)
            self.lab.git("init", "-q", "-b", "main", self.lab.worktree)
            return config

        with patch.object(executor, "resolve", replace):
            self.assert_refused()

    def test_skill_resolvedor_e_binario_confiaveis(self):
        profile = self.lab.profile()
        for path in (self.lab.package / "skills/triagem/SKILL.md",
                     self.lab.package / "codex/resolve-stage.py", self.lab.binary):
            old = path.read_bytes()
            with self.subTest(path=path.name):
                path.write_bytes(old + b"modificado")
                self.assert_refused(profile=profile)
                path.write_bytes(old)
        self.lab.binary.unlink()
        self.lab.binary.symlink_to("/usr/bin/true")
        self.assert_refused(profile=profile)
        self.lab.binary.unlink()
        self.assert_refused(profile=profile)
        with self.subTest("FIFO não bloqueia"):
            os.mkfifo(self.lab.binary)
            self.assert_refused(profile=profile)

    def test_bytes_fixados_apos_validacao(self):
        resolver = self.lab.package / "codex/resolve-stage.py"
        skill = self.lab.package / "skills/triagem/SKILL.md"
        actual_resolve = executor.resolve

        def replace(*args):
            resolver.write_text("raise SystemExit(91)")
            self.lab.binary.write_text("substituído")
            skill.write_text("substituída")
            return actual_resolve(*args)

        with patch.object(executor, "resolve", replace):
            code, _, _, directory, _ = self.lab.run()
        self.assertEqual(0, code)
        self.assertIn("Fonte canônica de triagem",
                      json.loads((directory / "stdout.jsonl").read_bytes())["prompt"])

    def test_troca_do_nome_no_spawn_nao_redireciona_cwd(self):
        original = self.lab.worktree.stat()
        moved = self.lab.worktree.with_name("original")
        popen = subprocess.Popen
        self.lab.fake("print(os.stat('.').st_ino)")

        def swap(*args, **kwargs):
            if kwargs.get("start_new_session") is True:
                self.lab.worktree.rename(moved)
                self.lab.worktree.mkdir()
            return popen(*args, **kwargs)

        with patch.object(executor.subprocess, "Popen", swap):
            code, _, _, directory, _ = self.lab.run()
        self.assertEqual(0, code)
        self.assertNotEqual(original.st_ino, self.lab.worktree.stat().st_ino)
        self.assertEqual(original.st_ino, int((directory / "stdout.jsonl").read_text()))

    def test_preserva_fluxos_simultaneos_e_invalidos(self):
        self.lab.fake("""if os.fork() == 0:
    os.write(2, b'\\xff' * 350000)
    os._exit(0)
os.write(1, b'{truncado\\x00' * 45000)
os.wait()
""")
        code, _, _, directory, receipt = self.lab.run()
        self.assertEqual(0, code)
        self.assertEqual("complete", receipt["capture"])
        self.assertEqual(b"{truncado\x00" * 45000, (directory / "stdout.jsonl").read_bytes())
        self.assertEqual(b"\xff" * 350000, (directory / "stderr.log").read_bytes())
        self.assertEqual(0o700, stat.S_IMODE(directory.stat().st_mode))
        for path in directory.iterdir():
            self.assertEqual(0o600, stat.S_IMODE(path.stat().st_mode))

    def test_codigos_nativos_cota_e_sinal_do_filho(self):
        for native in (2, 124, 130, 143):
            with self.subTest(native=native):
                self.lab.fake(f"os.write(2, b'quota exceeded'); raise SystemExit({native})")
                code, _, stderr, directory, receipt = self.lab.run()
                self.assertEqual((0, "", native, None, None), (
                    code, stderr, receipt["exit_code"], receipt["signal"], receipt["supervisor_event"]))
                self.assertEqual(b"", (directory / "stdout.jsonl").read_bytes())
                self.assertEqual(b"quota exceeded", (directory / "stderr.log").read_bytes())
        self.lab.fake("os.kill(os.getpid(), signal.SIGTERM)")
        code, _, _, _, receipt = self.lab.run()
        self.assertEqual((0, None, signal.SIGTERM, None),
                         (code, receipt["exit_code"], receipt["signal"], receipt["supervisor_event"]))

    def test_inicializacao_e_captura_incompleta(self):
        self.lab.binary.write_bytes(b"invalid executable")
        code, stdout, _, _, receipt = self.lab.run()
        self.assertEqual((1, "", "spawn_failed", False, None, "not_started"),
                         (code, stdout, receipt["local_error"], receipt["started"],
                          receipt["exit_code"], receipt["capture"]))

        self.lab.fake(REPORT)
        actual = executor.sync

        # A injeção identifica o FD pelo descritor real, sem substituir o canal.
        def reject_stdout(stream):
            if os.readlink(f"/proc/self/fd/{stream.fileno()}").endswith("/stdout.jsonl"):
                raise OSError(28, "simulação")
            actual(stream)

        with patch.object(executor, "sync", reject_stdout):
            code, stdout, stderr, directory, receipt = self.lab.run()
        self.assertEqual((1, "", "capture_failed", "partial"),
                         (code, stdout, receipt["local_error"], receipt["capture"]))
        self.assertNotIn(str(self.root), stderr)
        self.assertTrue((directory / "stdout.jsonl").stat().st_size)

    def test_publicacao_sem_sobrescrever(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            artifact = executor.Artifact(stack, self.lab.artifacts, self.lab.clone, self.lab.package)
            final = self.lab.artifacts / artifact.run_id / "observation.json"
            final.write_text("anterior")
            with self.assertRaises(FileExistsError):
                artifact.publish({"capture": "complete"})
            self.assertEqual("anterior", final.read_text())
            with patch.object(executor.uuid, "uuid4", return_value=type("ID", (), {"hex": artifact.run_id})()):
                with self.assertRaises(FileExistsError):
                    executor.Artifact(stack, self.lab.artifacts, self.lab.clone, self.lab.package)

    def test_falha_na_publicacao_preserva_brutos_sem_recibo(self):
        with patch.object(executor.os, "link", side_effect=OSError(28, "sem espaço")):
            code, stdout, _, directory, receipt = self.lab.run()
        self.assertEqual((1, "", None), (code, stdout, receipt))
        self.assertTrue((directory / "stdout.jsonl").stat().st_size)
        self.assertTrue((directory / "stderr.log").exists())

    def test_saida_natural_observada_tem_precedencia_sobre_prazo(self):
        with subprocess.Popen(["/usr/bin/true"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, start_new_session=True) as process:
            os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT)
            receipt = dict(capture="partial", supervisor_event=None, local_error=None)
            with patch.object(executor, "send_group") as stop, patch.object(
                executor.time, "monotonic_ns", side_effect=[0, 2 * executor.NS] + [2 * executor.NS] * 20
            ):
                executor.supervise(process, b"\n", io.BytesIO(), io.BytesIO(), 1, [], receipt)
            self.assertEqual((0, None, "complete"), (
                receipt["exit_code"], receipt["supervisor_event"], receipt["capture"]))
            stop.assert_not_called()

    def test_grupo_persistente_apos_kill_nao_finaliza_com_sucesso(self):
        with subprocess.Popen(["/usr/bin/true"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, start_new_session=True) as process:
            result = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT)
            receipt = dict(capture="partial", supervisor_event=None, local_error=None)
            clock = itertools.count(step=2 * executor.NS)
            observations = itertools.chain((None,), itertools.repeat(result))
            with patch.object(executor.time, "monotonic_ns", side_effect=clock), patch.object(
                executor, "observe_exit", side_effect=observations
            ), patch.object(executor, "group_alive", return_value=True), patch.object(
                executor, "send_group", return_value="sent"
            ) as sent:
                executor.supervise(process, b"\n", io.BytesIO(), io.BytesIO(), 1, [], receipt)
            self.assertEqual([signal.SIGTERM, signal.SIGKILL],
                             [call.args[1] for call in sent.call_args_list])
            self.assertEqual(("timeout", "complete", "supervision_failed", 0), (
                receipt["supervisor_event"]["trigger"], receipt["capture"],
                receipt["local_error"], receipt["exit_code"]))

    def test_timeout_e_escalonamento_para_grupo(self):
        self.lab.fake("""signal.signal(signal.SIGTERM, signal.SIG_IGN)
pid = os.fork()
if pid == 0:
    time.sleep(20)
    os._exit(0)
os.write(1, (str(pid) + '\\n').encode())
time.sleep(20)
""")
        code, _, _, directory, receipt = self.lab.run(**{"timeout-seconds": "1"})
        self.assertEqual(0, code)
        self.assertEqual(signal.SIGKILL, receipt["signal"])
        self.assertEqual("timeout", receipt["supervisor_event"]["trigger"])
        self.assertEqual([(signal.SIGTERM, "sent"), (signal.SIGKILL, "sent")],
                         [(entry["signal"], entry["outcome"])
                          for entry in receipt["supervisor_event"]["actions"]])
        child = int((directory / "stdout.jsonl").read_text())
        for _ in range(100):
            try:
                if executor.process_stat(child)[0] == b"Z":
                    break
            except FileNotFoundError:
                break
            time.sleep(0.01)
        else:
            self.fail("descendente permaneceu vivo após o encerramento do grupo")

    def test_descendente_desacoplado_deixa_captura_parcial(self):
        marker = self.root / "descendant"
        self.lab.fake(f"""read_fd, write_fd = os.pipe()
pid = os.fork()
if pid == 0:
    os.close(read_fd)
    os.setsid()
    Path({str(marker)!r}).write_text(str(os.getpid()))
    os.write(write_fd, b'1')
    time.sleep(15)
    os._exit(0)
os.close(write_fd)
os.read(read_fd, 1)
os.write(1, b'preservado')
""")
        try:
            code, stdout, _, directory, receipt = self.lab.run()
            self.assertEqual((1, "", "partial", "capture_failed", 0, None), (
                code, stdout, receipt["capture"], receipt["local_error"], receipt["exit_code"],
                receipt["supervisor_event"]))
            self.assertEqual(b"preservado", (directory / "stdout.jsonl").read_bytes())
        finally:
            if marker.exists():
                pid = int(marker.read_text())
                try:
                    if executor.process_stat(pid)[1:] == (pid, pid):
                        os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                except FileNotFoundError:
                    pass

    def test_interrupcao_do_supervisor(self):
        self.lab.fake("""signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
os.kill(os.getppid(), signal.SIGINT)
time.sleep(10)
""")
        code, _, _, _, receipt = self.lab.run()
        self.assertEqual((0, 0, None, "cancellation", signal.SIGINT),
                         (code, receipt["exit_code"], receipt["signal"],
                          receipt["supervisor_event"]["trigger"], receipt["supervisor_event"]["received_signal"]))

    def test_grupo_sem_identidade_nunca_recebe_sinal(self):
        with patch.object(executor.os, "killpg") as kill, patch.object(
                executor, "observe_exit", return_value=None), patch.object(
                executor, "process_stat", return_value=(b"S", 42, 43)):
            self.assertEqual("error", executor.send_group(42, signal.SIGTERM))
            kill.assert_not_called()

    def test_sigchld_ignorado_herdado_preserva_codigo_observado(self):
        self.lab.fake("raise SystemExit(77)")
        previous = signal.signal(signal.SIGCHLD, signal.SIG_IGN)
        try:
            with patch.object(executor, "send_group", return_value="no_target") as sent:
                code, _, _, _, receipt = self.lab.run()
            self.assertIs(signal.getsignal(signal.SIGCHLD), signal.SIG_IGN)
        finally:
            signal.signal(signal.SIGCHLD, previous)
        self.assertEqual((0, 77, "complete", None), (
            code, receipt["exit_code"], receipt["capture"], receipt["local_error"]))
        sent.assert_not_called()

    def test_echild_nao_permite_sinal_nem_codigo_sintetico(self):
        receipt = dict(exit_code=None, signal=None)
        process = Mock(pid=42)
        with patch.object(executor, "observe_exit", side_effect=ChildProcessError), patch.object(
            executor.os, "killpg"
        ) as kill, patch.object(executor, "process_stat") as stat_probe:
            self.assertEqual("error", executor.send_group(process.pid, signal.SIGKILL))
            executor.recover_process(process, receipt, started_ns=0)
            kill.assert_not_called()
            stat_probe.assert_not_called()
            process.wait.assert_not_called()
        self.assertEqual(dict(exit_code=None, signal=None), receipt)

    def test_recuperacao_registra_sinal_no_evento_sem_inventar_gatilho(self):
        observed = Mock(si_code=os.CLD_KILLED, si_status=signal.SIGKILL)
        for trigger in ("timeout", "cancellation", None):
            with self.subTest(trigger=trigger):
                event = None if trigger is None else dict(
                    trigger=trigger, observed_ms=900, received_signal=None,
                    actions=[{"signal": signal.SIGTERM, "observed_ms": 900, "outcome": "sent"}])
                receipt = dict(supervisor_event=event, local_error="supervision_failed",
                               capture="partial", exit_code=None, signal=None)
                process = Mock(pid=42)
                with patch.object(executor, "observe_exit", side_effect=[None, observed]), patch.object(
                    executor, "send_group", return_value="sent"
                ) as send, patch.object(executor.time, "monotonic_ns", return_value=4 * executor.NS):
                    executor.recover_process(process, receipt, started_ns=3 * executor.NS)
                    send.assert_called_once_with(42, signal.SIGKILL)
                self.assertEqual((None, signal.SIGKILL, "partial", "supervision_failed"),
                                 (receipt["exit_code"], receipt["signal"], receipt["capture"],
                                  receipt["local_error"]))
                if event is None:
                    self.assertIsNone(receipt["supervisor_event"])
                else:
                    self.assertEqual(2, len(event["actions"]))
                    self.assertEqual({"signal": signal.SIGKILL, "observed_ms": 1000, "outcome": "sent"},
                                     event["actions"][1])

    def test_raiz_de_artefatos_restrita(self):
        self.lab.artifacts.chmod(0o755)
        self.assert_refused()
        self.lab.artifacts.chmod(0o700)
        self.assert_refused(**{"artifacts-root": self.lab.worktree})


if __name__ == "__main__":
    unittest.main()
