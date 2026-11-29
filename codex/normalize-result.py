#!/usr/bin/env python3
"""Normaliza uma tentativa encerrada do Codex sem executar a CLI."""

import argparse
import ctypes
import hashlib
import io
import json
import math
import os
import re
import stat
import sys
import uuid
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

PROTOCOL = "codex-exec-0.172.0"
CLI_VERSION = "0.172.0"
STABLE_VERSION = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")
RAW_NAMES = ("observation.json", "stdout.jsonl", "stderr.log")
USAGE_NAME = "usage-v1.json"
STAGES = ("triagem", "spec", "implementar", "revisar")
ITEM_EVENTS = ("item.started", "item.updated", "item.completed")
COUNTERS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens",
            "output_tokens", "reasoning_output_tokens")
TOTALS = {"input_tokens", "output_tokens"}
MAX_COUNTER = 2**63 - 1
PRE_EXEC = ("invalid_configuration", "unsupported_profile", "spawn_failed", "capture_failed")
POST_EXEC = ("supervision_failed", "capture_failed")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
BLOCK = 65536


@dataclass(frozen=True)
class Limits:
    receipt: int = 64 * 1024
    stdout: int = 256 * 1024 * 1024
    stderr: int = 64 * 1024 * 1024
    line: int = 8 * 1024 * 1024
    events: int = 1_000_000
    depth: int = 64
    elements: int = 100_000
    number: int = 128


class Invalid(ValueError):
    """Dados fora do perfil."""


class StructuralLimit(Invalid):
    """O hash integral pode ser encerrado sem interpretar a origem inteira."""


class PhysicalLimit(Invalid):
    """O orçamento físico de leitura impediu a identidade integral."""


class Unsafe(OSError):
    """A operação local não pode entregar um resultado íntegro."""


def integer(value, minimum=0, maximum=MAX_COUNTER):
    return type(value) is int and minimum <= value <= maximum


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Invalid
        result[key] = value
    return result


def finite(lexeme):
    value = float(lexeme)
    if not math.isfinite(value):
        raise Invalid
    return value


def non_finite(_lexeme):
    raise Invalid


STRING_SPECIAL = re.compile(rb'["\\\x00-\x1f]')
OUTSIDE = re.compile(rb'[ \t\r\n]+|[\[\]{}:,"]|[^ \t\r\n\[\]{}:,"]+')


def check_structure(raw, limits):
    """Limita trabalho antes de materializar o JSON. O decoder valida a gramática."""
    offset = depth = elements = 0
    while offset < len(raw):
        token = OUTSIDE.match(raw, offset)
        first = raw[offset]
        offset = token.end()
        if first in b' \t\r\n:,':
            continue
        if first in b']}':
            depth -= 1
            if depth < 0:
                raise Invalid
            continue
        elements += 1
        if elements > limits.elements:
            raise StructuralLimit
        if first in b'[{':
            depth += 1
            if depth > limits.depth:
                raise StructuralLimit
        elif first == ord('"'):
            while True:
                special = STRING_SPECIAL.search(raw, offset)
                if special is None:
                    raise Invalid
                offset = special.end()
                character = raw[special.start()]
                if character == ord('"'):
                    break
                if character != ord('\\'):
                    raise Invalid
                offset += 1
        elif first in b"-0123456789" and token.end() - token.start() > limits.number:
            raise StructuralLimit


def decode(raw, limits):
    check_structure(raw, limits)
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys,
                          parse_float=finite, parse_constant=non_finite)
    except (ValueError, RecursionError) as error:
        raise Invalid from error


def stamp(attrs):
    return (attrs.st_dev, attrs.st_ino, attrs.st_mode, attrs.st_uid, attrs.st_nlink,
            attrs.st_size, attrs.st_mtime_ns, attrs.st_ctime_ns)


def directory_identity(fd):
    attrs = os.fstat(fd)
    return attrs.st_dev, attrs.st_ino


@contextmanager
def open_run_directory(path):
    if path.anchor != "/" or ".." in path.parts or not re.fullmatch("[a-f0-9]{32}", path.name):
        raise Unsafe
    with ExitStack() as close:
        fd = os.open("/", DIRECTORY)
        close.callback(os.close, fd)
        for part in path.parts[1:]:
            fd = os.open(part, DIRECTORY, dir_fd=fd)
            close.callback(os.close, fd)
            attrs = os.fstat(fd)
            if attrs.st_uid not in {0, os.geteuid()}:
                raise Unsafe
            if attrs.st_mode & 0o022 and not attrs.st_mode & stat.S_ISVTX:
                raise Unsafe
        if attrs.st_uid != os.geteuid() or stat.S_IMODE(attrs.st_mode) != 0o700:
            raise Unsafe
        yield fd


def stat_name(directory, name):
    try:
        return stamp(os.stat(name, dir_fd=directory, follow_symlinks=False))
    except FileNotFoundError:
        return None


class BoundedRaw(io.RawIOBase):
    def __init__(self, file, limit):
        self.file = file
        self.remaining = limit + 1

    def readable(self):
        return True

    def readinto(self, buffer):
        size = self.file.readinto(memoryview(buffer)[:self.remaining])
        self.remaining -= size
        return size


class Source:
    def __init__(self, stack, directory, name, limit):
        self.signature = self.reader = None
        self.limit = limit
        self.name = name
        self.bytes = 0
        self.digest = hashlib.sha256()
        try:
            fd = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=directory)
        except FileNotFoundError:
            return
        stack.callback(os.close, fd)
        attrs = os.fstat(fd)
        if not stat.S_ISREG(attrs.st_mode) or attrs.st_nlink != 1:
            raise Unsafe
        if attrs.st_uid != os.geteuid() or attrs.st_mode & 0o077:
            raise Unsafe
        self.signature = stamp(attrs)
        self.size = attrs.st_size
        if stat_name(directory, name) != self.signature:
            raise Unsafe
        # Fixar o objeto antes de abrir para leitura evita FIFO e troca de nome.
        self.file = stack.enter_context(open(f"/proc/self/fd/{fd}", "rb", buffering=0))
        if stamp(os.fstat(self.file.fileno())) != self.signature:
            raise Unsafe
        self.reader = stack.enter_context(io.BufferedReader(BoundedRaw(self.file, limit), BLOCK))

    @property
    def present(self):
        return self.reader is not None

    def read(self, count, *, line=False):
        if self.size > self.limit:
            raise PhysicalLimit
        count = min(count, self.limit - self.bytes + 1)
        data = self.reader.readline(count) if line else self.reader.read(count)
        self.bytes += len(data)
        if self.bytes > self.limit:
            raise PhysicalLimit
        self.digest.update(data)
        return data

    def drain(self):
        while self.read(BLOCK):
            pass

    def verify(self, directory):
        if stat_name(directory, self.name) != self.signature:
            raise Unsafe
        if self.present and stamp(os.fstat(self.file.fileno())) != self.signature:
            raise Unsafe

    def describe(self):
        if not self.present:
            return None
        if self.bytes != self.size:
            raise Unsafe
        return {"sha256": self.digest.hexdigest(), "bytes": self.bytes}


def event_is_valid(event):
    if event is None:
        return True
    if not isinstance(event, dict) or set(event) != {"trigger", "observed_ms", "received_signal", "actions"}:
        return False
    trigger = event["trigger"]
    if trigger not in ("timeout", "cancellation", "capture_failure"):
        return False
    received = event["received_signal"]
    if trigger == "cancellation":
        if not integer(received, 1, 64) or received not in (2, 15):
            return False
    elif received is not None:
        return False
    instant, actions = event["observed_ms"], event["actions"]
    if not integer(instant) or not isinstance(actions, list) or len(actions) > 3:
        return False
    for index, action in enumerate(actions):
        if not isinstance(action, dict) or set(action) != {"signal", "observed_ms", "outcome"}:
            return False
        if not integer(action["signal"], 1, 64) or action["signal"] not in (9, 15):
            return False
        if index != 0 and action["signal"] == 15:
            return False
        if not integer(action["observed_ms"], instant) or action["outcome"] not in ("sent", "error", "no_target"):
            return False
        instant = action["observed_ms"]
    return True


def valid_receipt(receipt, run_id):
    required = {"version", "run_id", "runtime", "stage", "issue", "duration_ms", "started",
                "exit_code", "signal", "supervisor_event", "local_error", "capture"}
    if not isinstance(receipt, dict) or not required <= receipt.keys():
        return False
    if set(receipt) - required - {"cli_version", "cli_sha256"}:
        return False
    if not integer(receipt["version"], 1, 1) or receipt["run_id"] != run_id or receipt["runtime"] != "codex":
        return False
    if receipt["stage"] not in STAGES or not integer(receipt["issue"], 1, 10**19 - 1):
        return False
    if "cli_sha256" in receipt and (
        not isinstance(receipt["cli_sha256"], str) or not re.fullmatch("[a-f0-9]{64}", receipt["cli_sha256"])
    ):
        return False
    if "cli_version" in receipt and (
        not isinstance(receipt["cli_version"], str) or not STABLE_VERSION.fullmatch(receipt["cli_version"])
    ):
        return False
    code, signum, duration = (receipt[name] for name in ("exit_code", "signal", "duration_ms"))
    if code is not None and (not integer(code, 0, 255) or signum is not None):
        return False
    if signum is not None and not integer(signum, 1, 64):
        return False
    if duration is not None and not integer(duration):
        return False
    error, capture, event = (receipt[name] for name in ("local_error", "capture", "supervisor_event"))
    if receipt["started"] is False:
        return (capture == "not_started" and error in PRE_EXEC
                and all(value is None for value in (code, signum, duration, event)))
    if receipt["started"] is not True:
        return False
    if capture not in ("partial", "complete") or (error is not None and error not in POST_EXEC):
        return False
    if error == "capture_failed" and capture == "complete":
        return False
    if not event_is_valid(event):
        return False
    if event is not None and error is None:
        return (event["trigger"] != "capture_failure"
                and all(action["outcome"] != "error" for action in event["actions"]))
    return True


def read_receipt(source, run_id, limits):
    if not source.present:
        return None
    try:
        receipt = decode(source.read(limits.receipt + 1), limits)
        if valid_receipt(receipt, run_id):
            return receipt
    except Invalid:
        pass
    return None


def counter_fields(event):
    if "usage" not in event:
        return tuple((None, "missing") for _ in COUNTERS)
    usage = event["usage"]
    if not isinstance(usage, dict):
        return tuple((None, "invalid") for _ in COUNTERS)
    measured = any(integer(usage.get(name), 1) for name in COUNTERS)
    fields = []
    for name in COUNTERS:
        value = usage.get(name)
        if name not in usage:
            fields.append((None, "missing"))
        elif not integer(value):
            fields.append((None, "invalid"))
        elif value == 0 and (not measured or name not in TOTALS):
            fields.append((None, "ambiguous_default"))
        else:
            fields.append((value, "reported"))
    return tuple(fields)


@dataclass
class Stream:
    has_thread: bool = False
    started: int = 0
    completed: int = 0
    terminal: str | None = None
    fields: tuple | None = None
    line: int | None = None
    duplicate: bool = False
    ambiguous: bool = False
    problem: str | None = None

    def accept(self, event, line):
        if not isinstance(event, dict) or not isinstance(kind := event.get("type"), str) or not kind:
            raise Invalid
        if kind == "thread.started":
            if self.has_thread or not isinstance(event.get("thread_id"), str) or not event["thread_id"]:
                self.ambiguous = True
            self.has_thread = True
        elif kind == "turn.started":
            self.started += 1
            if not self.has_thread or self.started != 1:
                self.ambiguous = True
        elif kind in ("turn.completed", "turn.failed"):
            self.accept_terminal(kind, event, line)
        elif kind in ITEM_EVENTS:
            item = event.get("item")
            if self.terminal is not None or not isinstance(item, dict):
                raise Invalid
            if not all(isinstance(item.get(key), str) and item[key] for key in ("id", "type")):
                raise Invalid
        elif kind == "error":
            if self.terminal is not None or not isinstance(event.get("message"), str):
                raise Invalid

    def accept_terminal(self, kind, event, line):
        completed = kind == "turn.completed"
        self.completed += int(completed)
        if self.started != 1:
            self.ambiguous = True
        fields = counter_fields(event) if completed else None
        if not completed and not (isinstance(event.get("error"), dict)
                                  and isinstance(event["error"].get("message"), str)):
            raise Invalid
        if self.terminal is None:
            self.terminal, self.fields, self.line = kind, fields, line
        elif completed and self.terminal == kind and fields == self.fields and all(
            state != "invalid" for _, state in fields
        ):
            self.duplicate = True
        else:
            self.ambiguous = True

    @property
    def valid(self):
        return self.terminal is not None and not (self.ambiguous or self.duplicate or self.problem)

    @property
    def attributable(self):
        return (self.fields is not None and not self.ambiguous
                and self.problem in (None, "stream_truncated"))


def read_jsonl(source, limits, parse):
    result = Stream()
    if not source.present:
        result.problem = "missing_artifact"
        return result
    if not parse:
        source.drain()
        return result
    line = 0
    while raw := source.read(limits.line + 1, line=True):
        line += 1
        if len(raw) > limits.line or line > limits.events:
            result.problem = "stream_limit"
            break
        if not raw.endswith(b"\n"):
            result.problem = "stream_truncated"
            break
        try:
            result.accept(decode(raw, limits), line)
        except StructuralLimit:
            result.problem = "stream_limit"
            break
        except Invalid:
            result.problem = "stream_invalid"
            break
    if result.problem:
        source.drain()
    return result


def native_origin(receipt):
    return "executor" if receipt["exit_code"] is not None or receipt["signal"] is not None else None


def competing_stop(receipt):
    event = receipt["supervisor_event"]
    if event is None or event["trigger"] not in ("timeout", "cancellation"):
        return False
    duration = receipt["duration_ms"]
    return any(action["outcome"] == "sent" and (duration is None or action["observed_ms"] <= duration)
               for action in event["actions"])


def classify(receipt, stream, *, incompatible):
    if receipt is None:
        return "failed", "invalid_result", None
    error = receipt["local_error"]
    if not receipt["started"]:
        reason = "configuration" if error in ("invalid_configuration", "unsupported_profile") else "execution"
        return "failed", reason, "pre_exec"
    # Os estados causais e de permissão reservados não são observáveis neste perfil.
    if error in POST_EXEC or receipt["capture"] == "partial":
        return "failed", "execution", "observer" if error is not None else None
    origin = native_origin(receipt)
    code = receipt["exit_code"]
    if receipt["signal"] is not None or code not in (None, 0):
        return "failed", "execution", origin
    if incompatible or not stream.valid or (code == 0 and stream.terminal == "turn.failed"):
        return "failed", "invalid_result", origin
    if code == 0 and competing_stop(receipt):
        return "failed", None, None
    if stream.terminal == "turn.failed":
        return "failed", "execution", None
    if code == 0:
        return "succeeded", None, origin
    return "failed", None, None


def normalize(receipt, stream, *, incompatible):
    status, reason, origin = classify(receipt, stream, incompatible=incompatible)
    result = {"version": 1, "runtime": "codex", "status": status, "reason": reason,
              "exit_code": receipt["exit_code"] if receipt else None, "origin": origin}
    if receipt and receipt["duration_ms"] is not None:
        result["metadata"] = {"duration_ms": receipt["duration_ms"]}
    return result


def usage_record(receipt, stream, artifacts, *, unsupported):
    reasons = set()
    if stream.problem is not None:
        reasons.add(stream.problem)
    if stream.ambiguous:
        reasons.add("ambiguous_snapshot")
    if stream.duplicate:
        reasons.add("stream_invalid")
    if receipt["capture"] == "partial":
        reasons.add("capture_incomplete")
    if any(identity is None for identity in artifacts.values()):
        reasons.add("missing_artifact")
    if unsupported:
        reasons.add("unsupported_protocol")
    attributable = not unsupported and stream.attributable
    if not attributable:
        reasons.add("no_completed_snapshot")
    covered = (attributable and stream.valid and receipt["capture"] == "complete"
               and all(identity is not None for identity in artifacts.values()))
    tokens, states, coverage = {}, {}, {}
    for index, name in enumerate(COUNTERS):
        value, state = stream.fields[index] if attributable else (None, "unattributed")
        tokens[name], states[name] = value, state
        coverage[name] = "unavailable" if value is None else "complete" if covered else "partial"
        if state == "missing":
            reasons.add("missing_counter")
        elif state == "ambiguous_default":
            reasons.add("ambiguous_zero")
        elif state == "invalid":
            reasons.add("invalid_counter")
    if all(value == "complete" for value in coverage.values()):
        measurement = "complete"
    elif any(value is not None for value in tokens.values()):
        measurement = "partial"
    else:
        measurement = "unavailable"
    return {
        "version": 1, "runtime": "codex",
        **{name: receipt[name] for name in ("run_id", "stage", "issue", "duration_ms")},
        "model": {"configured": None, "observed": None},
        "source": {"profile": PROTOCOL, "cli_version": receipt.get("cli_version"),
                   "event": "turn.completed", "scope": "primary_thread_snapshot",
                   "line": stream.line if attributable else None, "artifacts": artifacts},
        "measurement": measurement, "tokens": tokens, "field_state": states,
        "counter_coverage": coverage, "reasons": sorted(reasons),
        "turns": {"started": stream.started, "completed": stream.completed,
                  "accepted_snapshots": int(attributable)},
    }


def rename_once(directory, temp, final):
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        renameat2 = libc.renameat2
    except AttributeError as error:
        raise Unsafe from error
    renameat2.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    if renameat2(directory, os.fsencode(temp), directory, os.fsencode(final), 1) != 0:
        raise OSError(ctypes.get_errno(), "publicação exclusiva falhou")


def existing_usage(directory, payload):
    with ExitStack() as close:
        existing = Source(close, directory, USAGE_NAME, len(payload))
        if not existing.present:
            return False
        try:
            if existing.read(len(payload) + 1) != payload:
                raise Unsafe
        except PhysicalLimit as error:
            raise Unsafe from error
        existing.verify(directory)
        return True


def publish_usage(directory, payload, verify_sources):
    verify_sources()
    if existing_usage(directory, payload):
        verify_sources()
        os.fsync(directory)
        return
    temp = ".usage-v1-" + uuid.uuid4().hex
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(temp, flags, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        verify_sources()
        try:
            rename_once(directory, temp, USAGE_NAME)
        except FileExistsError:
            if not existing_usage(directory, payload):
                raise Unsafe from None
            verify_sources()
        os.fsync(directory)
    finally:
        try:
            os.unlink(temp, dir_fd=directory)
        except FileNotFoundError:
            pass


def process_run(path, limits):
    with open_run_directory(path) as directory, ExitStack() as close:
        inputs = {name: Source(close, directory, name, budget)
                  for name, budget in zip(RAW_NAMES, (limits.receipt, limits.stdout, limits.stderr))}

        def verify_sources():
            with open_run_directory(path) as current:
                if directory_identity(directory) != directory_identity(current):
                    raise Unsafe
            for source in inputs.values():
                source.verify(directory)

        receipt = read_receipt(inputs["observation.json"], path.name, limits)
        if receipt is None:
            verify_sources()
            return normalize(None, Stream(), incompatible=True), "recibo indisponível ou inválido"
        unsupported = receipt.get("cli_version", CLI_VERSION) != CLI_VERSION
        stdout, stderr = inputs["stdout.jsonl"], inputs["stderr.log"]
        if not receipt["started"] and any(item.present and item.size for item in (stdout, stderr)):
            verify_sources()
            return normalize(None, Stream(), incompatible=True), "recibo contraditório"
        try:
            stream = read_jsonl(stdout, limits, receipt["started"] and not unsupported)
            if stderr.present:
                stderr.drain()
        except PhysicalLimit:
            verify_sources()
            return normalize(receipt, Stream(), incompatible=True), "limite físico de leitura"
        artifacts = {name: item.describe() for name, item in inputs.items()}
        record = usage_record(receipt, stream, artifacts, unsupported=unsupported)
        payload = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
        publish_usage(directory, payload, verify_sources)
        verify_sources()
        incompatible = unsupported or not stderr.present
        return normalize(receipt, stream, incompatible=incompatible), None


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "codex-result: argumentos inválidos, consulte --help.\n")


def emit(result):
    print(json.dumps(result), flush=True)


def main(argv=None):
    parser = Parser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--protocol", choices=(PROTOCOL,), required=True)
    args = parser.parse_args(argv)
    if sys.platform != "linux":
        print("codex-result: perfil local requer Linux.", file=sys.stderr)
        return 1
    try:
        result, diagnostic = process_run(args.run_dir, Limits())
        if diagnostic:
            print(f"codex-result: {diagnostic}.", file=sys.stderr)
        emit(result)
    except OSError:
        print("codex-result: falha local ao ler a tentativa ou publicar o registro.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
