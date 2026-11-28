#!/usr/bin/env python3
"""Prepara e observa uma tentativa local do executor Codex da Fabrica."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import selectors
import signal
import stat
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

STAGES = ("triagem", "spec", "implementar", "revisar")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
GRACE = 5
DRAIN = 2
CHUNK = 65536
NS = 1_000_000_000


class Refused(Exception):
    """Pedido ou perfil recusado antes de executar o Codex."""


class SpawnFailed(OSError):
    """O executável não chegou a iniciar."""


class CaptureFailed(OSError):
    """Não foi possível abrir um canal de captura."""


@dataclass(frozen=True)
class FixtureProfile:
    """Injeção privada dos testes. A interface pública não materializa este perfil."""

    package: Path
    binary: Path
    codex_home: Path
    digests: dict


def absolute(value):
    path = Path(value)
    if not path.is_absolute() or path.anchor != "/" or ".." in path.parts:
        raise Refused("é obrigatório um caminho absoluto sem travessia")
    return path


def own(stack, fd):
    stack.callback(os.close, fd)
    return fd


def open_dir(stack, path):
    path = absolute(path)
    with ExitStack() as parents:
        fd = own(parents, os.open("/", DIRECTORY))
        for part in path.parts[1:]:
            fd = own(parents, os.open(part, DIRECTORY, dir_fd=fd))
        return own(stack, os.dup(fd))


def identity(fd):
    info = os.fstat(fd)
    return info.st_dev, info.st_ino


def fd_path(fd):
    return f"/proc/{os.getpid()}/fd/{fd}"


def read_verified(path, digest):
    # O_PATH verifica o tipo antes de abrir para leitura, inclusive para FIFOs.
    with ExitStack() as held:
        parent = open_dir(held, path.parent)
        fd = own(held, os.open(path.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent))
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Refused("recurso confiável indisponível")
        with open(fd_path(fd), "rb") as stream:
            content = stream.read()
        if hashlib.sha256(content).hexdigest() != digest:
            raise Refused("integridade do recurso confiável divergente")
        return content


def seal(stack, name, content):
    # A leitura verificada e o uso compartilham exatamente os mesmos bytes.
    fd = own(stack, os.memfd_create(name, os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING))
    with os.fdopen(os.dup(fd), "wb") as stream:
        stream.write(content)
    os.fchmod(fd, 0o500)
    fcntl.fcntl(fd, fcntl.F_ADD_SEALS,
                fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL)
    return fd


def fixture_environment(profile):
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": str(profile.codex_home),
        "CODEX_HOME": str(profile.codex_home),
        "XDG_CONFIG_HOME": str(profile.codex_home / ".config"),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "LC_ALL": "C.UTF-8",
    }


def git(cwd, env, *args):
    result = subprocess.run(["/usr/bin/git", *args], cwd=cwd, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=5, check=True)
    return result.stdout


def verified_worktree(stack, clone, worktree, issue, env):
    if worktree != clone / ".worktrees" / str(issue):
        raise Refused("worktree não corresponde à issue")
    clone_fd = open_dir(stack, clone)
    worktree_fd = open_dir(stack, worktree)
    records = git(fd_path(clone_fd), env, "worktree", "list", "--porcelain", "-z").split(b"\0\0")
    roots = [row.split(b"\0", 1)[0].removeprefix(b"worktree ") for row in records if row]
    if not roots or roots[0] != os.fsencode(clone) or os.fsencode(worktree) not in roots[1:]:
        raise Refused("worktree não registrada no clone esperado")
    common_ids = []
    for path, fd in ((clone, clone_fd), (worktree, worktree_fd)):
        data = git(fd_path(fd), env, "rev-parse", "--path-format=absolute",
                   "--show-toplevel", "--git-common-dir")
        # A primeira linha tem tamanho conhecido, mesmo se o caminho tiver newline.
        root = os.fsencode(path) + b"\n"
        if not data.startswith(root) or not data.endswith(b"\n"):
            raise Refused("diretório Git diferente do pedido")
        common = Path(os.fsdecode(data[len(root):-1]))
        common_ids.append(identity(open_dir(stack, common)))
    if common_ids[0] != common_ids[1]:
        raise Refused("worktree pertence a outro clone")
    return worktree_fd


def resolve(resolver, worktree_fd, stage, env):
    # O resolvedor abre o próprio cwd, fixado por descritor pelo chamador.
    result = subprocess.run(
        [sys.executable, "-I", fd_path(resolver), "--runtime", "codex", "--stage",
         stage, "--project", "."],
        cwd=fd_path(worktree_fd), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=5, check=True)
    config = json.loads(result.stdout)
    if not isinstance(config, dict) or set(config) - {"runtime", "stage", "model", "reasoning_effort"}:
        raise Refused("resposta inválida do resolvedor")
    if config.get("runtime") != "codex" or config.get("stage") != stage:
        raise Refused("resposta incompatível do resolvedor")
    if not isinstance(config.get("model"), str) or not config["model"] or "\0" in config["model"]:
        raise Refused("modelo inválido")
    if "reasoning_effort" in config and (
        not isinstance(config["reasoning_effort"], str) or not config["reasoning_effort"]
    ):
        raise Refused("esforço inválido")
    return config


def command(config):
    args = ["codex", "-a", "never", "exec", "--json", "--color", "never",
            "--sandbox", "read-only", "--cd", "/proc/self/cwd", f"--model={config['model']}"]
    if "reasoning_effort" in config:
        value = json.dumps(config["reasoning_effort"], ensure_ascii=False).replace("\x7f", r"\u007f")
        args += ["-c", "model_reasoning_effort=" + value]
    return args + ["-"]


def bootstrap(args, skill, content):
    header = (
        f"Etapa Fabrica: {args.stage}. Issue #{args.issue}.\n"
        f"Fonte canônica: {skill.as_posix()} na distribuição verificada.\n"
        "Use somente as instruções canônicas abaixo para a etapa. O perfil é somente leitura. "
        "Não execute outro runtime. Não publique nem solicite operações externas.\n\n"
    )
    return header.encode() + content


class Artifact:
    def __init__(self, stack, root, clone, package):
        if root.is_relative_to(clone) or root.is_relative_to(package):
            raise Refused("raiz de artefatos deve ficar fora do clone e do pacote")
        parent = open_dir(stack, root)
        attrs = os.fstat(parent)
        if attrs.st_uid != os.getuid() or stat.S_IMODE(attrs.st_mode) != 0o700:
            raise Refused("a raiz de artefatos deve pertencer ao operador e ter modo 0700")
        self.run_id = uuid.uuid4().hex
        os.mkdir(self.run_id, mode=0o700, dir_fd=parent)
        self.fd = own(stack, os.open(self.run_id, DIRECTORY, dir_fd=parent))
        os.fchmod(self.fd, 0o700)

    def create(self, name):
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=self.fd)
        try:
            os.fchmod(fd, 0o600)
            return os.fdopen(fd, "wb")
        except BaseException:
            os.close(fd)
            raise

    def publish(self, receipt):
        pending = "observation.pending"
        with self.create(pending) as output:
            output.write((json.dumps(receipt, sort_keys=True) + "\n").encode())
            sync(output)
        os.link(pending, "observation.json", src_dir_fd=self.fd, dst_dir_fd=self.fd,
                follow_symlinks=False)
        try:
            os.unlink(pending, dir_fd=self.fd)
        except OSError:
            # A observação final já foi publicada. Preserve a cópia se não puder removê-la.
            pass


def sync(output):
    output.flush()
    os.fsync(output.fileno())


@contextmanager
def interrupts():
    received = []

    def remember(signum, _frame):
        if not received:
            received.append(signum)

    with ExitStack() as restore:
        # SIG_IGN pode colher o filho automaticamente no Linux e liberar seu PID.
        previous = signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        restore.callback(signal.signal, signal.SIGCHLD, previous)
        for signum in (signal.SIGINT, signal.SIGTERM):
            old = signal.signal(signum, remember)
            restore.callback(signal.signal, signum, old)
        yield received


def process_stat(pid):
    value = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()
    return value[0], int(value[2]), int(value[3])


def group_alive(pid):
    for entry in os.scandir("/proc"):
        if not entry.name.isdecimal():
            continue
        try:
            state, group, session = process_stat(entry.name)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if state not in (b"Z", b"X") and group == session == pid:
            return True
    return False


def send_group(pid, signum):
    # Verifique a relação pai/filho sem colher o líder, mesmo no caminho de erro.
    try:
        observe_exit(pid)
        _, group, session = process_stat(pid)
        if group != pid or session != pid:
            return "error"
        os.killpg(pid, signum)
    except (FileNotFoundError, ProcessLookupError):
        return "no_target"
    except OSError:
        return "error"
    return "sent"


def observe_exit(pid):
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)


def signal_attempt(pid, signum, receipt, observed_ms):
    outcome = send_group(pid, signum)
    if receipt["supervisor_event"] is not None:
        receipt["supervisor_event"]["actions"].append(
            {"signal": int(signum), "observed_ms": observed_ms, "outcome": outcome})
    if outcome == "error" and receipt["local_error"] is None:
        receipt["local_error"] = "supervision_failed"


def record_exit(process, observed, receipt):
    if observed.si_code == os.CLD_EXITED:
        receipt["exit_code"] = observed.si_status
    else:
        receipt["signal"] = observed.si_status
    process.wait()


def recover_process(process, receipt, started_ns):
    try:
        observed = observe_exit(process.pid)
        if observed is None or group_alive(process.pid):
            elapsed_ms = (time.monotonic_ns() - started_ns) // 1_000_000
            signal_attempt(process.pid, signal.SIGKILL, receipt, elapsed_ms)
        limit = time.monotonic() + DRAIN
        while observed is None and time.monotonic() < limit:
            time.sleep(0.025)
            observed = observe_exit(process.pid)
    except OSError:
        # ECHILD não prova um exit. Não tente agir sobre um PID sem identidade.
        return
    if observed is not None:
        record_exit(process, observed, receipt)


def transfer(channel, entry, pending, outputs, receipt):
    source = entry.fileobj
    if entry.events == selectors.EVENT_WRITE:
        try:
            pending = pending[os.write(source.fileno(), pending[:CHUNK]):]
        except BrokenPipeError:
            pending = pending[:0]
        if pending:
            return pending
    else:
        data = os.read(source.fileno(), CHUNK)
        if data:
            name = entry.data
            if outputs[name] is not None:
                try:
                    outputs[name].write(data)
                except OSError:
                    receipt.update(local_error="capture_failed", capture="partial")
                    outputs[name] = None
            return pending
    channel.unregister(source)
    source.close()
    return pending


def supervise(process, prompt, stdout, stderr, timeout, received, receipt, *, started_ns=None):
    start = time.monotonic_ns() if started_ns is None else started_ns
    deadline = start + timeout * NS
    phase_end = None
    stopping = False
    drained = False
    exited = None
    outputs = {"stdout": stdout, "stderr": stderr}

    def elapsed(now):
        return (now - start) // 1_000_000

    def stop(signum, now):
        signal_attempt(process.pid, signum, receipt, elapsed(now))

    def register(stream, events, name=None):
        os.set_blocking(stream.fileno(), False)
        channel.register(stream, events, name)

    with selectors.DefaultSelector() as channel:
        register(process.stdin, selectors.EVENT_WRITE)
        register(process.stdout, selectors.EVENT_READ, "stdout")
        register(process.stderr, selectors.EVENT_READ, "stderr")
        pending = memoryview(prompt)
        while True:
            now = time.monotonic_ns()
            if exited is None:
                exited = observe_exit(process.pid)
                if exited is not None:
                    receipt["duration_ms"] = elapsed(now)

            if phase_end is None:
                trigger = None
                if receipt["local_error"] == "capture_failed":
                    trigger = "capture_failure"
                elif exited is None and received:
                    trigger = "cancellation"
                elif exited is None and now >= deadline:
                    trigger = "timeout"
                if trigger is not None:
                    receipt["supervisor_event"] = {
                        "trigger": trigger, "observed_ms": elapsed(now),
                        "received_signal": received[0] if trigger == "cancellation" else None,
                        "actions": [],
                    }
                    stop(signal.SIGTERM, now)
                    stopping, phase_end = True, now + GRACE * NS
                elif exited is not None:
                    if group_alive(process.pid):
                        receipt["local_error"] = "supervision_failed"
                        stop(signal.SIGTERM, now)
                        stopping, phase_end = True, now + GRACE * NS
                    else:
                        phase_end = now + DRAIN * NS

            if stopping and (now >= phase_end or (exited is not None and not group_alive(process.pid))):
                if group_alive(process.pid):
                    stop(signal.SIGKILL, now)
                stopping, phase_end = False, now + DRAIN * NS
            if phase_end is not None and not stopping:
                drained = not any(key.events == selectors.EVENT_READ for key in channel.get_map().values())
                quiescent = exited is not None and not group_alive(process.pid)
                if drained and quiescent:
                    break
                if now >= phase_end:
                    if not quiescent and receipt["local_error"] is None:
                        receipt["local_error"] = "supervision_failed"
                    break

            boundary = phase_end if phase_end is not None else deadline
            delay = min(0.05, max(0, (boundary - time.monotonic_ns()) / NS))
            for entry, _ in channel.select(delay):
                pending = transfer(channel, entry, pending, outputs, receipt)

    if exited is not None:
        record_exit(process, exited, receipt)
    elif receipt["local_error"] is None:
        receipt["local_error"] = "supervision_failed"
    if not drained and receipt["local_error"] is None:
        receipt["local_error"] = "capture_failed"
    if drained and all(stream is not None for stream in outputs.values()):
        receipt["capture"] = "complete"


def attempt(args, profile, artifact, env, stack):
    receipt = dict(version=1, run_id=artifact.run_id, runtime="codex", stage=args.stage,
                   issue=args.issue, duration_ms=None, started=False, exit_code=None, signal=None,
                   supervisor_event=None, local_error=None, capture="not_started")
    result = 1
    try:
        worktree = verified_worktree(stack, args.clone, args.worktree, args.issue, env)
        resolver_name = "codex/resolve-stage.py"
        skill = Path("skills", args.stage, "SKILL.md")
        resolver = read_verified(profile.package / resolver_name, profile.digests[resolver_name])
        content = read_verified(profile.package / skill, profile.digests[skill.as_posix()])
        binary = read_verified(profile.binary, profile.digests["binary"])
        receipt["cli_sha256"] = profile.digests["binary"]
        resolver_fd = seal(stack, "fabrica-resolver", resolver)
        binary_fd = seal(stack, "fabrica-codex", binary)
        config = resolve(resolver_fd, worktree, args.stage, env)
        prompt = bootstrap(args, skill, content)
        with ExitStack() as launch, interrupts() as received:
            try:
                stdout = launch.enter_context(artifact.create("stdout.jsonl"))
                stderr = launch.enter_context(artifact.create("stderr.log"))
            except OSError as error:
                raise CaptureFailed from error
            current = verified_worktree(launch, args.clone, args.worktree, args.issue, env)
            if identity(current) != identity(worktree) or received:
                raise Refused("worktree alterada ou início interrompido")
            try:
                process = subprocess.Popen(command(config), executable=f"/proc/self/fd/{binary_fd}",
                                           cwd=fd_path(worktree), env=env, pass_fds=(binary_fd,),
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, start_new_session=True, bufsize=0)
            except OSError as error:
                raise SpawnFailed from error
            started_ns = time.monotonic_ns()
            receipt.update(started=True, capture="partial")
            for stream in (process.stdin, process.stdout, process.stderr):
                launch.callback(stream.close)
            try:
                supervise(process, prompt, stdout, stderr, args.timeout_seconds, received, receipt,
                          started_ns=started_ns)
            except (OSError, ValueError, IndexError):
                receipt.update(local_error="supervision_failed", capture="partial")
                recover_process(process, receipt, started_ns)
            for stream in (stdout, stderr):
                sync(stream)
        if receipt["local_error"] is None and receipt["capture"] == "complete":
            result = 0
    except (Refused, subprocess.SubprocessError, ValueError, KeyError, OSError) as error:
        if receipt["started"]:
            receipt.update(local_error="capture_failed", capture="partial")
        elif isinstance(error, SpawnFailed):
            receipt["local_error"] = "spawn_failed"
        elif isinstance(error, CaptureFailed):
            receipt["local_error"] = "capture_failed"
        else:
            receipt["local_error"] = "invalid_configuration"
            result = 2
    return result, receipt


def decimal(value):
    if re.fullmatch(r"[1-9][0-9]{0,18}", value) is None:
        raise argparse.ArgumentTypeError("use inteiro positivo")
    return int(value)


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "codex: argumentos inválidos, consulte --help.\n")


def main(argv=None, *, fixture=None):
    parser = Parser(description=__doc__)
    parser.add_argument("--runtime", required=True, choices=("codex",))
    parser.add_argument("--stage", required=True, choices=STAGES)
    parser.add_argument("--issue", required=True, type=decimal)
    for label in ("clone", "worktree", "artifacts-root"):
        parser.add_argument(f"--{label}", required=True, type=Path)
    parser.add_argument("--timeout-seconds", required=True, type=decimal)
    args = parser.parse_args(argv)
    # Nenhuma prova de contenção da CLI real em B2.3. Nem argv, nem ambiente liberam o gate.
    if fixture is None or sys.platform != "linux":
        print("codex: contenção real não comprovada, execução indisponível.", file=sys.stderr)
        return 2
    artifact = None
    result = 1
    try:
        args.clone = absolute(args.clone)
        args.worktree = absolute(args.worktree)
        args.artifacts_root = absolute(args.artifacts_root)
        with ExitStack() as stack:
            artifact = Artifact(stack, args.artifacts_root, args.clone, fixture.package)
            result, receipt = attempt(args, fixture, artifact, fixture_environment(fixture), stack)
            artifact.publish(receipt)
    except Refused:
        result = 2
    except OSError:
        result = 1
    if result == 0:
        print(artifact.run_id)
    else:
        suffix = f" Tentativa {artifact.run_id}." if artifact else ""
        print("codex: tentativa recusada ou captura não finalizada." + suffix, file=sys.stderr)
    return result


if __name__ == "__main__":
    sys.exit(main())
