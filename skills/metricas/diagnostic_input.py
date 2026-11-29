"""Valida a coleta de métricas e adapta fontes para observações com proveniência."""

import hashlib
import json
import os
import re
import stat
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal

MAX_BYTES = 32 * 1024 * 1024
MAX_DEPTH = 48
MAX_ELEMENTS = 250_000
MAX_ISSUES = 1_000
MAX_COMMENTS = 20_000
MAX_ISSUE_COMMENTS = 2_000
MAX_ARTIFACTS = 5_000
MAX_ISSUE_ARTIFACTS = 200
MAX_NUMBER = 64
MAX_INTEGER = 2**63 - 1
MAX_MONEY = Decimal("999999999999.999999999")
STAGES = ("triagem", "spec", "implementar", "revisar")
COVERAGE = ("complete", "partial", "unavailable")
COUNTERS = ("input", "cached_input", "cache_write", "output", "reasoning", "reported_total")
CODEX_COUNTERS = dict(zip(
    ("input_tokens", "cached_input_tokens", "cache_write_input_tokens",
     "output_tokens", "reasoning_output_tokens"), COUNTERS,
))
MARKER_COUNTERS = dict(zip(("entrada", "cache_leitura", "cache_escrita", "saida"), COUNTERS))
CLAUDE_COUNTERS = dict(zip(
    ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"),
    COUNTERS,
))
SNAPSHOT_COUNTERS = {**CODEX_COUNTERS, "total_tokens": "reported_total"}
SCOPES = ("stage_window", "process", "primary_thread_snapshot", "review_judge",
          "review_coordination", "session", "issue_timeline")
SOURCES = ("issue_comments", "pr_comments", "timeline", "artifacts", "selection")
STATUSES = ("succeeded", "failed", "blocked", "cancelled", "timed_out")
REVIEWS = ("valido", "invalido", "julgamento-invalido", "parcial", "malformado",
           "versao-desconhecida", "recusado-confidencialidade")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@+\-]{0,255}", re.ASCII)
SLUG = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", re.ASCII)
SHA = re.compile(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", re.ASCII)
RUN_ID = re.compile(r"[a-f0-9]{32}", re.ASCII)
MONEY = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,9})?", re.ASCII)
UTC = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", re.ASCII)
MARKER = re.compile(r"<!-- fabrica:(custo|medicao-v1) ([^>]*?) -->[ \t]*")
HEADER = re.compile(r"<!-- fabrica:(triagem|spec|implementar|revisar|acao etapa=(?:implementar|revisar)) -->", re.I)
STRING_SPECIAL = re.compile(rb'["\\\x00-\x1f]')
OUTSIDE = re.compile(rb'[ \t\r\n]+|[\[\]{}:,"]|[^ \t\r\n\[\]{}:,"]+')
FIELD_STATES = ("reported", "missing", "ambiguous_default", "invalid", "unattributed")
USAGE_REASONS = ("no_completed_snapshot", "missing_counter", "ambiguous_zero", "invalid_counter",
                 "capture_incomplete", "stream_truncated", "stream_invalid", "ambiguous_snapshot",
                 "stream_limit", "unsupported_protocol", "missing_artifact")


class InputError(ValueError):
    """Falha com código fechado, sem conteúdo de entrada."""


def scan_json(raw):
    """Limita profundidade e número de objetos antes de chamar o decoder."""
    offset = depth = elements = 0
    number_limit = False
    while offset < len(raw):
        token = OUTSIDE.match(raw, offset)
        first = raw[offset]
        offset = token.end()
        if first in b" \t\r\n:,":
            continue
        if first in b"]}":
            depth -= 1
            if depth < 0:
                raise InputError("invalid_json")
            continue
        elements += 1
        if first in b"[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise InputError("input_depth")
        if elements > MAX_ELEMENTS:
            raise InputError("input_elements")
        if first == ord('"'):
            while special := STRING_SPECIAL.search(raw, offset):
                offset = special.end()
                value = raw[special.start()]
                if value == ord('"'):
                    break
                if value != ord("\\"):
                    raise InputError("invalid_json")
                offset += 1
            else:
                raise InputError("invalid_json")
        elif first in b"-0123456789" and token.end() - token.start() > MAX_NUMBER:
            number_limit = True
    if depth:
        raise InputError("invalid_json")
    return number_limit


def read_bundle(path):
    try:
        # O caminho vem da CLI. Tipos especiais são recusados antes da leitura.
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise InputError("invalid_envelope")
            raw = stream.read(MAX_BYTES + 1)
    except OSError:
        raise InputError("invalid_envelope") from None
    return decode_bundle(raw)


def decode_bundle(raw):
    if len(raw) > MAX_BYTES:
        raise InputError("input_bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("invalid_utf8") from None
    long_number = scan_json(raw)
    errors = set()
    overwritten = []

    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                errors.add("duplicate_key")
                overwritten.append(result[key])
            result[key] = value
        return result

    def number(lexeme):
        return int(lexeme) if len(lexeme) <= MAX_NUMBER else None

    def nonfinite(_lexeme):
        errors.add("nonfinite_number")
        return None

    try:
        # Campos inteiros rejeitam frações e expoentes. Nenhum adaptador usa float.
        root = json.loads(text, object_pairs_hook=unique_pairs, parse_int=number,
                          parse_float=lambda lexeme: Decimal(0), parse_constant=nonfinite)
    except (ValueError, RecursionError):
        raise InputError("invalid_json") from None
    validate_limits(root, long_number, errors, overwritten)
    return root


def object_of(value):
    return value if isinstance(value, dict) else {}


def list_of(value):
    return value if isinstance(value, list) else []


def integer(value, minimum=0):
    return value if type(value) is int and minimum <= value <= MAX_INTEGER else None


def identifier(value, pattern=IDENTIFIER):
    return value if isinstance(value, str) and len(value) <= 256 and pattern.fullmatch(value) else None


def selection(value, options):
    return value if isinstance(value, str) and value in options else None


def flatten(value):
    for entry in list_of(value):
        if isinstance(entry, list):
            yield from entry
        else:
            yield entry


def validate_limits(root, long_number, errors, overwritten):
    issues = list_of(object_of(root).get("issues"))
    num_comments = num_artifacts = 0
    bad_count = len(issues) > MAX_ISSUES
    for row in issues:
        issue = object_of(row)
        comments = sum(1 for key in ("issue_comments", "pr_comments")
                       for _ in flatten(issue.get(key)))
        artifacts = len(list_of(issue.get("artifacts")))
        num_comments += comments
        num_artifacts += artifacts
        bad_count |= comments > MAX_ISSUE_COMMENTS or artifacts > MAX_ISSUE_ARTIFACTS

    stack = [(root, 0, False, ""), *((value, 0, False, "") for value in overwritten)]
    bad_text = False
    while stack:
        value, limit, is_comment, parent = stack.pop()
        if isinstance(value, dict):
            for key, item in value.items():
                text_limit = 65_536 if key == "body" and is_comment else 4_096
                if (key in {"ref", "id", "repo", "slug", "serie", "series", "head", "base",
                            "runtime", "model", "spec", "cli_version", "generation",
                            "name", "profile"} or key.endswith(("_id", "_ref"))
                        or key == "value" and parent in {"configured", "observed"}):
                    text_limit = 256
                stack.append((key, 128, False, ""))
                stack.append((item, text_limit, key in {"issue_comments", "pr_comments"}, key))
        elif isinstance(value, list):
            stack.extend((item, limit, is_comment, parent) for item in value)
        elif isinstance(value, str):
            if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
                raise InputError("invalid_json")
            bad_text |= len(value) > limit
    for error in ("duplicate_key", "nonfinite_number"):
        if error in errors:
            raise InputError(error)
    if bad_count or num_comments > MAX_COMMENTS or num_artifacts > MAX_ARTIFACTS:
        raise InputError("input_count")
    if bad_text:
        raise InputError("input_text")
    if long_number:
        raise InputError("input_number_length")

    doc = object_of(root)
    if integer(doc.get("schema_version"), 1) != 1 or not isinstance(doc.get("issues"), list):
        raise InputError("invalid_envelope")
    for issue in doc["issues"]:
        row = object_of(issue)
        if not project_of(row.get("project")) or integer(row.get("issue"), 1) is None:
            raise InputError("invalid_envelope")
        for key in ("issue_comments", "pr_comments"):
            if key in row and not isinstance(row[key], list):
                raise InputError("invalid_envelope")
        if any(key in row and not isinstance(row[key], list)
               for key in ("artifacts", "expected_occurrences", "quality_exceptions")):
            raise InputError("invalid_envelope")
    periods_of(doc)


def project_of(value):
    value = {"repo": value} if isinstance(value, str) else object_of(value)
    repo = identifier(value.get("repo"), SLUG)
    if repo is None:
        return None
    return {"repo": repo.lower(), "repo_id": integer(value.get("repo_id"), 1)}


def project_key(project):
    return f"id:{project['repo_id']}" if project["repo_id"] is not None else project["repo"]


def timestamp(value):
    if isinstance(value, str) and UTC.fullmatch(value):
        try:
            return datetime.fromisoformat(value[:-1] + "+00:00")
        except ValueError:
            pass
    return None


def iso(value):
    return value.isoformat().replace("+00:00", "Z") if value else None


def elapsed_ms(start, end):
    if start is None or end is None or end < start:
        return None
    delta = end - start
    return (delta.days * 86_400 + delta.seconds) * 1000 + delta.microseconds // 1000


def periods_of(doc):
    raw = doc.get("periods", [])
    if not isinstance(raw, list) or len(raw) > 2:
        raise InputError("invalid_envelope")
    periods = []
    for period in raw:
        if not isinstance(period, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.\.[0-9]{4}-[0-9]{2}-[0-9]{2}", period):
            raise InputError("invalid_envelope")
        try:
            start, end = map(date.fromisoformat, period.split(".."))
        except ValueError:
            raise InputError("invalid_envelope") from None
        if end < start:
            raise InputError("invalid_envelope")
        periods.append((period, start, end))
    return periods


def opaque(*parts):
    data = json.dumps(parts, sort_keys=True, ensure_ascii=True, default=str, separators=(",", ":"))
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def provenance(value=None, source=None):
    return {"value": value, "source": source if value is not None else None}


@dataclass(frozen=True)
class Measure:
    name: str
    value: int | Decimal | None
    unit: str
    semantics: str
    scope: str
    source: str
    coverage: str
    state: str
    native_name: str | None = None

    @property
    def key(self):
        return self.name, self.unit, self.semantics, self.scope

    def output(self):
        result = asdict(self)
        if isinstance(self.value, Decimal):
            result["value"] = format(self.value, "f")
        return result


@dataclass
class Observation:
    identity: str
    ref: str
    source: str
    stage: str | None
    scope: str
    execution_id: str | None = None
    run_id: str | None = None
    round: int | None = None
    attempt: int | None = None
    runtime: dict = field(default_factory=dict)
    model: dict = field(default_factory=dict)
    profile: dict = field(default_factory=dict)
    workload: dict = field(default_factory=dict)
    time: dict = field(default_factory=dict)
    measures: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    review: dict = field(default_factory=dict)
    technical_status: str | None = None
    review_status: str | None = None
    snapshot: dict = field(default_factory=dict)
    partition: tuple | None = None
    receipt: str | None = None
    measurement: str | None = None
    attempt_evidence: bool = False
    # Associações explícitas são locais ao conjunto e nunca resolvem caminhos.
    aliases: set = field(default_factory=set)


@dataclass
class Issue:
    project: dict
    number: int
    pr: int | None
    closed_at: str | None
    workflow: str
    basis: str
    inventory_complete: bool
    collection: dict
    timeline: dict | None
    expected: list
    observations: list = field(default_factory=list)
    diagnostics: list = field(default_factory=list)
    shortcut: bool = False
    active_stage: str | None = None
    milestone: str | None = None

    @property
    def key(self):
        return project_key(self.project), self.number


def nonnegative(value):
    literal = value if not isinstance(value, str) else (
        int(value) if len(value) <= 19 and re.fullmatch(r"[0-9]+", value) else None
    )
    return integer(literal)


def metric(name, value, unit, semantics, observation, coverage="complete", state=None, native=None):
    if state is None:
        state = "reported" if value is not None else "missing"
    observation.measures.append(Measure(
        name, value, unit, semantics, observation.scope, observation.source,
        coverage if value is not None else "unavailable", state, native,
    ))


def timer(observation, start=None, end=None, collected=None, duration=None, *, name="execution_duration",
          semantics="wall_clock", unknown_start=False):
    begin, finish, collection = map(timestamp, (start, end, collected))
    observation.time.update(start=iso(begin), end=iso(finish), collected_at=iso(collection))
    if unknown_start:
        begin = None
        observation.time["start"] = None
        observation.reasons.append("collection_is_not_start")
    if duration is None:
        duration = elapsed_ms(begin, finish)
        if semantics == "declared_window" and duration == 0:
            duration = None
            observation.reasons.append("legacy_clock_resolution")
    if begin is not None and finish is not None and finish < begin:
        duration = None
        observation.reasons.append("invalid_time_interval")
    elif any(value not in (None, "desconhecido") and parsed is None
             for value, parsed in ((start, timestamp(start)), (end, finish), (collected, collection))):
        observation.reasons.append("invalid_time")
    metric(name, duration, "ms", semantics, observation)


def artifact_identity(issue, record, kind, stage, scope):
    link = object_of(record.get("link"))
    ref = identifier(record.get("ref"))
    # O relatório só projeta uma referência opaca de artefato.
    locator = f"{kind}:{opaque(ref)[:24]}" if ref else f"{kind}:unidentified"
    execution_id = identifier(link.get("execution_id"))
    alias = identifier(link.get("occurrence_id"))
    identity = f"execution:{execution_id}" if execution_id else (
        f"explicit:{alias}" if alias else locator
    )
    observation = Observation(identity, locator, kind, stage, scope, execution_id=execution_id)
    if alias:
        observation.aliases.add(f"explicit:{alias}")
    method = identifier(link.get("marker_ref"))
    if stage and method and re.fullmatch(r"(?:issue_comments|pr_comments):[0-9]+:[0-9]+", method):
        observation.aliases.add(f"comment:{method}:{stage}")
    repo = project_of(link.get("project")) if link.get("project") is not None else issue.project
    if (repo is None or project_key(repo) != issue.key[0]
            or link.get("issue", issue.number) != issue.number
            or type(link.get("issue", issue.number)) is not int
            or (issue.pr is not None and "pr" in link
                and integer(link["pr"], 1) != issue.pr)):
        raise InputError("identity_mismatch")
    partition = identifier(link.get("disjoint_group")), identifier(link.get("disjoint_id"))
    if all(partition):
        observation.partition = partition
    observation.profile = {key: identifier(object_of(link.get("profile")).get(key))
                           for key in ("mode", "effort", "cli_version", "profile")}
    workload = object_of(link.get("workload"))
    observation.workload = {key: identifier(workload.get(key))
                            for key in ("fabrica_version", "equivalence_key", "scope", "cache", "wait")}
    for key in ("head", "base", "spec"):
        observation.workload[key] = identifier(workload.get(key), SHA)
    for attr in ("runtime", "model"):
        fields = object_of(link.get(attr))
        identity_fields = {}
        for key, allowed in (("configured", ("configuration", "operator")),
                             ("observed", ("native", "receipt", "coordination", "harness_report"))):
            evidence = object_of(fields.get(key))
            source = selection(evidence.get("source"), allowed)
            identity_fields[key] = provenance(identifier(evidence.get("value")) if source else None, source)
        setattr(observation, attr, identity_fields)
    return observation


def marker_fields(text):
    fields = {}
    for item in text.split():
        key, sep, value = item.partition("=")
        if not sep or key in fields:
            return None
        fields[key] = value
    return fields


def marker_lines(body):
    lines = body.rstrip().splitlines()
    footer_start = len(lines)
    while footer_start and (not lines[footer_start - 1].strip()
                            or MARKER.fullmatch(lines[footer_start - 1])):
        footer_start -= 1
    fence = None
    for index, line in enumerate(lines):
        fenced = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)", line)
        if fenced:
            run, suffix = fenced.groups()
            if fence is None:
                fence = run
            elif fence[0] == run[0] and len(run) >= len(fence) and not suffix.strip():
                fence = None
            continue
        if index >= footer_start and fence is None and (match := MARKER.fullmatch(line)):
            yield index, match[1], marker_fields(match[2])


def marker_observation(identity, ref, stage, form, fields, unknown_start):
    obs = Observation(identity, ref, form, stage, "stage_window")
    for attr, tag in (("runtime", "runtime"), ("model", "modelo")):
        setattr(obs, attr, {"configured": provenance(), "observed": provenance(identifier(fields.get(tag)), form)})
    partial = fields.get("parcial") == "sim"
    unavailable = fields.get("tokens") == "nao-medido"
    for native, name in MARKER_COUNTERS.items():
        literal = fields.get(native)
        value = None if unavailable else nonnegative(literal)
        state = "missing" if unavailable or literal is None else "invalid"
        if value == 0 and form == "custo":
            value, state = None, "ambiguous_default"
        elif value is not None:
            state = "reported"
        metric(name, value, "tokens", "legacy_claude_marker", obs,
               "partial" if partial else "complete", state, native)
    values = [m.value for m in obs.measures if m.value is not None]
    usage_coverage = "partial" if partial or len(values) != len(MARKER_COUNTERS) else "complete"
    obs.measurement = "unavailable" if not values else usage_coverage
    timer(obs, fields.get("inicio"), fields.get("fim"), fields.get("coleta"),
          name="legacy_window" if form == "custo" else "execution_duration",
          semantics="declared_window" if form == "custo" else "wall_clock",
          unknown_start=unknown_start)
    return obs


def adapt_comments(issue, rows, location, exceptions):
    for item in flatten(rows):
        comment = object_of(item)
        body = comment.get("body")
        if not isinstance(body, str):
            issue.diagnostics.append({"code": "invalid_comment", "source": location})
            continue
        opening, _, _ = body.lstrip().partition("\n")
        header = HEADER.fullmatch(opening.strip())
        if not header:
            continue
        stage = header[1].lower().split("=")[-1]
        if location == "pr_comments" and stage != "revisar":
            continue
        matches = list(marker_lines(body))
        if stage == "revisar" and location == "issue_comments" and not header[1].startswith("acao"):
            continue
        if stage == "triagem" and location == "issue_comments":
            if re.search(r"^\*\*Atalho:\*\*\s+sim\b", body, re.M | re.I):
                issue.shortcut = True

        external_id = integer(comment.get("id"), 1)
        anchor = str(external_id) if external_id is not None else opaque(
            body, iso(timestamp(comment.get("created_at")))
        )[:24]
        container = issue.pr if location == "pr_comments" else issue.number
        ref = f"{location}:{container}:{anchor}"
        eligible = (stage, "implementar") if location == "pr_comments" else (stage,)
        by_stage = {name: [] for name in eligible}
        for index, form, fields in matches:
            if fields is None:
                issue.diagnostics.append({"code": "invalid_marker", "source": location, "ref": ref})
            elif fields.get("etapa") in by_stage:
                if form == "medicao-v1" and (
                        timestamp(fields.get("coleta")) is None
                        or any(fields.get(key) not in (None, "desconhecido")
                               and timestamp(fields[key]) is None for key in ("inicio", "fim"))):
                    issue.diagnostics.append({"code": "invalid_marker_time", "source": location, "ref": ref})
                else:
                    by_stage[fields["etapa"]].append((index, form, fields))
        for name, markers in by_stage.items():
            if not markers:
                if name == stage:
                    issue.observations.append(Observation(f"{ref}:{name}:0", ref, location,
                                                          name, "stage_window", reasons=["missing_record"]))
                continue
            # Linhas idênticas no mesmo comentário não geram outra tentativa.
            unique = {}
            for index, form, fields in markers:
                unique.setdefault((form, tuple(sorted(fields.items()))), (index, form, fields))
            if len(unique) < len(markers):
                issue.diagnostics.append({"code": "duplicate_marker", "source": location, "ref": ref})
            ordered = sorted(unique.values(), key=lambda item: item[0])
            paired = len(ordered) == 2 and ordered[0][1] != ordered[1][1]
            for slot, (_, form, fields) in enumerate(ordered):
                slot = 0 if paired else slot
                obs = marker_observation(f"{ref}:{name}:{slot}", ref, name, form, fields,
                                         (ref, "start") in exceptions)
                if external_id is None:
                    obs.reasons.append("limited_comment_identity")
                if len(unique) == 1 or paired:
                    obs.aliases.add(f"comment:{ref}:{name}")
                issue.observations.append(obs)


def record_attempt(obs, link):
    obs.attempt_evidence = bool(obs.execution_id or obs.identity.startswith("explicit:"))
    obs.round = integer(link.get("round"), 1)
    obs.attempt = integer(link.get("attempt"), 1)


def validate_usage(payload):
    keys = {"version", "runtime", "run_id", "stage", "issue", "duration_ms", "model",
            "source", "measurement", "tokens", "field_state", "counter_coverage", "reasons", "turns"}
    source = object_of(payload.get("source"))
    hashes = object_of(source.get("artifacts"))
    reasons = payload.get("reasons")
    models = object_of(payload.get("model"))
    counts = object_of(payload.get("turns"))
    if (payload.keys() != keys or payload["runtime"] != "codex"
            or integer(payload["version"], 1) != 1
            or not identifier(payload["run_id"], RUN_ID)
            or selection(payload["stage"], STAGES) is None
            or integer(payload["issue"], 1) is None
            or (payload["duration_ms"] is not None and integer(payload["duration_ms"]) is None)
            or models.keys() != {"configured", "observed"} or any(v is not None for v in models.values())
            or source.keys() != {"profile", "cli_version", "event", "scope", "line", "artifacts"}
            or source["profile"] != "codex-exec-0.172.0"
            or source["cli_version"] not in (None, "0.172.0")
            or source["event"] != "turn.completed" or source["scope"] != "primary_thread_snapshot"
            or (source["line"] is not None and integer(source["line"], 1) is None)
            or not isinstance(reasons, list) or any(selection(r, USAGE_REASONS) is None for r in reasons)
            or reasons != sorted(set(reasons))
            or hashes.keys() != {"observation.json", "stdout.jsonl", "stderr.log"}
            or counts.keys() != {"started", "completed", "accepted_snapshots"}
            or any(integer(number) is None for number in counts.values())
            or counts["accepted_snapshots"] not in (0, 1)):
        raise InputError("invalid_usage_record")
    for key, maximum in (("observation.json", 64*1024), ("stdout.jsonl", 256*1024*1024),
                         ("stderr.log", 64*1024*1024)):
        identity = hashes[key]
        if identity is None and key != "observation.json":
            continue
        if (not isinstance(identity, dict) or identity.keys() != {"sha256", "bytes"}
                or not re.fullmatch(r"[0-9a-f]{64}", str(identity["sha256"]))
                or integer(identity["bytes"]) is None or identity["bytes"] > maximum):
            raise InputError("invalid_usage_record")
    tokens, states, coverage = (
        object_of(payload[field]) for field in ("tokens", "field_state", "counter_coverage")
    )
    if any(row.keys() != CODEX_COUNTERS.keys() for row in (tokens, states, coverage)):
        raise InputError("invalid_usage_record")
    for key, value in tokens.items():
        state, covered = states[key], coverage[key]
        if (selection(state, FIELD_STATES) is None or selection(covered, COVERAGE) is None
                or (value is None) != (covered == "unavailable")
                or (value is None) == (state == "reported")
                or (value is not None and integer(value) is None)
                or (value == 0 and key not in ("input_tokens", "output_tokens"))):
            raise InputError("invalid_usage_record")
    positive = any(type(value) is int and value > 0 for value in tokens.values())
    if not positive and any(value == 0 for value in tokens.values()):
        raise InputError("invalid_usage_record")
    expected = "complete" if all(v == "complete" for v in coverage.values()) else (
        "partial" if any(v is not None for v in tokens.values()) else "unavailable"
    )
    if (payload["measurement"] != expected or (expected == "complete" and reasons)
            or (expected != "unavailable" and (counts["accepted_snapshots"] != 1 or source["line"] is None))):
        raise InputError("invalid_usage_record")
    return source, tokens, states, coverage


def adapt_usage(issue, record, payload, link):
    source, tokens, state, coverage = validate_usage(payload)
    stage = payload["stage"]
    run = payload["run_id"]
    if (payload["issue"] != issue.number or link.get("stage", stage) != stage
            or link.get("run_id", run) != run):
        raise InputError("identity_mismatch")
    obs = artifact_identity(issue, record, "usage_record_v1", stage, "primary_thread_snapshot")
    obs.identity = f"run:codex:{run}"
    obs.run_id = run
    obs.attempt_evidence = True
    obs.runtime["observed"] = provenance("codex", "receipt")
    obs.profile.update(profile=source["profile"], cli_version=source["cli_version"])
    obs.receipt = opaque(source["artifacts"])
    if obs.execution_id:
        obs.aliases.add(f"execution:{obs.execution_id}")
    obs.reasons.extend(payload["reasons"])
    obs.measurement = payload["measurement"]
    for native, name in CODEX_COUNTERS.items():
        metric(name, tokens[native], "tokens", "codex_exec_0.172.0", obs, coverage[native], state[native], native)
    metric("reported_total", None, "tokens", "codex_exec_0.172.0", obs, state="unsupported")
    if payload["duration_ms"] is not None:
        obs.measures.append(Measure("execution_duration", payload["duration_ms"], "ms", "codex_receipt",
                                    "process", obs.source, "complete", "reported", "duration_ms"))
    obs.round, obs.attempt = integer(link.get("round"), 1), integer(link.get("attempt"), 1)
    return obs


def adapt_execution(issue, record, payload, link):
    runtime = selection(payload.get("runtime"), ("codex", "claude-code"))
    status = selection(payload.get("status"), STATUSES)
    optional = {"metadata"}
    if (runtime is None or status is None or integer(payload.get("version"), 1) != 1
            or payload.keys() - optional != {"version", "runtime", "status", "reason", "exit_code", "origin"}
            or (payload["exit_code"] is not None and type(payload["exit_code"]) is not int)
            or (payload["reason"] is not None and selection(payload["reason"], (
                "configuration", "execution", "permission_denied", "invalid_result", "timeout", "cancellation"
            )) is None)
            or (payload["origin"] is not None
                and selection(payload["origin"], ("executor", "observer", "pre_exec")) is None)
            or ("metadata" in payload and (object_of(payload["metadata"]).keys() != {"duration_ms"}
                or integer(payload["metadata"]["duration_ms"]) is None))):
        raise InputError("invalid_execution_result")
    obs = artifact_identity(issue, record, "execution_result_v1", stage_of(link), "process")
    run = identifier(link.get("run_id"), RUN_ID)
    if run and runtime == "codex":
        obs.identity = f"run:codex:{run}"
        obs.run_id = run
    record_attempt(obs, link)
    obs.attempt_evidence |= bool(run)
    obs.technical_status = status
    # Um adaptador selecionado antes do spawn não observa uma execução.
    if payload["origin"] == "executor" or "metadata" in payload:
        obs.runtime["observed"] = provenance(runtime, "execution_result_v1")
    metric("execution_duration", object_of(payload.get("metadata")).get("duration_ms"), "ms",
           "codex_receipt" if runtime == "codex" else "claude_process", obs)
    return obs


def stage_of(link, required=True):
    stage = identifier(link.get("stage"))
    if required and (stage is None or stage == "lancamento"):
        raise InputError("invalid_link")
    return stage


def adapt_claude(issue, record, payload, link):
    scope = selection(link.get("scope"), ("process", "session", "stage_window"))
    if scope is None:
        raise InputError("invalid_link")
    obs = artifact_identity(issue, record, "claude_measurement",
                            stage_of(link, scope != "session"), scope)
    record_attempt(obs, link)
    obs.runtime["observed"] = provenance("claude-code", "native")
    obs.technical_status = selection(link.get("technical_status"), STATUSES)
    if payload.get("mixed_models") is True:
        obs.model["observed"] = provenance()
        obs.reasons.append("mixed_models")
    elif model := identifier(payload.get("model")):
        obs.model["observed"] = provenance(model, "native")
    usage = object_of(payload.get("usage"))
    covered = selection(payload.get("coverage"), COVERAGE) or "partial"
    for native, name in CLAUDE_COUNTERS.items():
        measure_counter(obs, usage, native, name,
                        "claude_native_disjoint" if payload.get("disjoint_input") is True else "claude_native",
                        covered)
    for native, name in (("reasoning_output_tokens", "reasoning"), ("total_tokens", "reported_total")):
        if native in usage:
            measure_counter(obs, usage, native, name, "claude_native", covered)
    if "duration_ms" in payload:
        duration = integer(payload["duration_ms"])
        metric("execution_duration", duration, "ms", "claude_process", obs,
               state="invalid" if duration is None and payload["duration_ms"] is not None else None)
    if "total_cost_usd" in payload:
        amount = money_of(payload["total_cost_usd"])
        metric("runtime_estimate", amount, "USD", "runtime_estimate", obs, covered,
               "invalid" if amount is None else "reported", "total_cost_usd")
    return obs


def measure_counter(obs, usage, native, name, semantics, covered):
    value = integer(usage.get(native))
    state = "missing" if usage.get(native) is None else "invalid"
    if value is not None:
        state = "reported"
    metric(name, None if covered == "unavailable" else value, "tokens", semantics, obs,
           covered, state if covered != "unavailable" else "unattributed", native)


def check_review_identity(issue, payload, link, series, round_, attempt):
    checks = (
        ("issue", issue.number, lambda value: integer(value, 1)),
        ("pr", issue.pr, lambda value: integer(value, 1)),
        ("serie", series, identifier),
        ("series", series, identifier),
        ("rodada", round_, lambda value: integer(value, 1)),
        ("round", round_, lambda value: integer(value, 1)),
        ("tentativa", attempt, integer),
        ("attempt", attempt, integer),
    )
    for key, expected, normalize in checks:
        if key in payload and (payload[key] is not None or expected is not None) and (
                (actual := normalize(payload[key])) is None or actual != expected):
            raise InputError("identity_mismatch")
    for key in ("project", "projeto"):
        if key in payload:
            project = project_of(payload[key])
            if project is None or project_key(project) != issue.key[0]:
                raise InputError("identity_mismatch")
    workload = object_of(link.get("workload"))
    for key in ("head", "spec"):
        if key in payload and payload[key] is not None:
            actual = payload[key]
            if key == "spec" and isinstance(actual, dict):
                actual = actual.get("hash_conteudo")
            if identifier(actual, SHA) is None or actual != workload.get(key):
                raise InputError("identity_mismatch")


def adapt_review(issue, record, payload, link):
    scope = selection(link.get("scope"), ("stage_window", "review_judge", "review_coordination"))
    series = identifier(link.get("series"))
    round_ = integer(link.get("round"), 1)
    attempt = integer(link.get("attempt"))
    alias = identifier(link.get("safe_occurrence_id"))
    if (not scope or not series or round_ is None or round_ > 999 or (
            (attempt is None or attempt == 0) and alias is None)
            or attempt is not None and attempt > 999):
        raise InputError("invalid_link")
    if link.get("stage", "revisar") != "revisar":
        raise InputError("identity_mismatch")
    check_review_identity(issue, payload, link, series, round_, attempt)
    obs = artifact_identity(issue, record, "review_stats", "revisar", scope)
    obs.identity = f"review:{series}:{round_}:{attempt}" if attempt else f"review:{series}:{round_}:ref:{alias}"
    if obs.execution_id:
        obs.aliases.add(f"execution:{obs.execution_id}")
    run_id = identifier(link.get("run_id"), RUN_ID)
    if run_id and obs.runtime["observed"]["value"] == "codex":
        obs.aliases.add(f"run:codex:{run_id}")
    obs.round, obs.attempt, obs.attempt_evidence = round_, attempt, True
    obs.review_status = selection(link.get("review_status"), REVIEWS)
    obs.technical_status = selection(link.get("technical_status"), STATUSES)
    classification = link.get("counts_as_correction", link.get("conta_como_correcao"))
    obs.review = {
        "series": series,
        "counts_as_correction": classification if type(classification) is bool else None,
        "correction_ref": identifier(link.get("correction_ref")),
        "history_complete": link.get("history_complete") is True,
        "calls": integer(payload.get("chamadas_julgador")),
        "scope_base": integer(payload.get("escopo_base")),
        "scope_expanded": integer(payload.get("escopo_expandido")),
    }
    if obs.review["counts_as_correction"] is not None and obs.review["correction_ref"] is None:
        obs.review["counts_as_correction"] = None
    times = object_of(payload.get("duracao"))
    seconds = integer(times.get("duracao_s"))
    timer(obs, times.get("inicio"), times.get("fim"), times.get("coleta"),
          seconds * 1000 if seconds is not None and seconds <= MAX_INTEGER // 1000 else None)
    tokens = object_of(payload.get("tokens"))
    native = identifier(tokens.get("fonte"))
    value = integer(tokens.get("valor"))
    if native:
        metric("reported_total" if link.get("total_semantics") == "reported" else native,
               value, "tokens", f"review:{native}", obs,
               "complete" if link.get("coverage") == "complete" else "partial", native=native)
    elif value is not None:
        obs.reasons.append("unattributed_review_tokens")
    return obs


def adapt_report(issue, record, payload, link):
    scope = selection(link.get("scope"), SCOPES)
    name = identifier(payload.get("name"))
    unit = selection(payload.get("unit"), ("tokens", "ms", "s", "tools", "calls"))
    if not scope or not name or not unit:
        raise InputError("invalid_artifact")
    obs = artifact_identity(issue, record, "harness_report", stage_of(link, False), scope)
    obs.round = integer(link.get("round"), 1)
    obs.attempt = integer(link.get("attempt"), 1)
    obs.attempt_evidence = bool(obs.execution_id or obs.attempt is not None)
    value = integer(payload.get("value"))
    metric(name, value, unit, "harness_report", obs,
           "complete" if payload.get("coverage") == "complete" else "partial", native=name)
    review_sample = scope == "review_judge" and name == "subagent_tokens"
    if "duration_s" in payload or review_sample:
        seconds = integer(payload.get("duration_s"))
        metric("reported_duration", seconds, "s", "harness_report", obs, "partial")
    if "tools" in payload or review_sample:
        metric("reported_tools", integer(payload.get("tools")), "tools", "harness_report", obs, "partial")
    return obs


def adapt_snapshot(issue, record, payload, link):
    obs = artifact_identity(issue, record, "session_snapshot", None, "session")
    obs.snapshot = {
        "session_id": identifier(payload.get("session_id")),
        "generation": identifier(payload.get("generation")),
        "snapshot_id": identifier(payload.get("snapshot_id")),
        "sequence": integer(payload.get("sequence")),
        "observed_at": iso(timestamp(payload.get("observed_at"))),
        "source_profile": identifier(payload.get("source_profile")),
        "clock_attested": payload.get("clock_attested") is True,
        "continuous_from_previous": payload.get("continuous_from_previous") is True,
    }
    if not obs.snapshot["source_profile"]:
        raise InputError("invalid_artifact")
    obs.time = {"start": None, "end": iso(timestamp(payload.get("ended_at"))),
                "collected_at": obs.snapshot["observed_at"]}
    obs.identity = f"snapshot:{obs.ref}"
    key = obs.snapshot
    if key["session_id"] and key["generation"]:
        sample = key["snapshot_id"]
        if sample is None and key["sequence"] is not None:
            sample = str(key["sequence"])
        if sample is not None:
            obs.identity = "snapshot:" + opaque(key["source_profile"], key["session_id"],
                                                key["generation"], sample)
    if obs.ref.endswith(":unidentified") and obs.identity == f"snapshot:{obs.ref}":
        signature = opaque(obs.snapshot, payload.get("tokens"), obs.time, obs.runtime,
                           obs.model, obs.profile, obs.workload, obs.partition)
        obs.identity = f"snapshot-unidentified:{signature}"
    usage = object_of(payload.get("tokens"))
    for native, name in SNAPSHOT_COUNTERS.items():
        measure_counter(obs, usage, native, name, f"cumulative:{key['source_profile']}", "partial")
    return obs


def money_of(value):
    return Decimal(value) if isinstance(value, str) and MONEY.fullmatch(value) else None


def adapt_cost(issue, record, payload, link):
    kind = selection(payload.get("kind"), ("runtime_estimate", "calculated_estimate", "verified_charge", "unknown"))
    scope = selection(link.get("scope"), SCOPES)
    currency = identifier(payload.get("currency"), re.compile(r"[A-Z]{3}"))
    if kind is None or scope is None:
        raise InputError("invalid_artifact")
    obs = artifact_identity(issue, record, "cost_evidence", stage_of(link, False), scope)
    record_attempt(obs, link)
    amount = money_of(payload.get("amount"))
    evidence = identifier(payload.get("evidence"))
    if (kind == "unknown" or currency is None or not evidence
            or kind == "verified_charge" and not obs.attempt_evidence):
        amount = None
    if kind == "calculated_estimate" and (
            identifier(payload.get("table_version")) is None or date_of(payload.get("table_date")) is None):
        amount = None
    metric(kind, amount, currency or "currency_unknown", kind, obs,
           "complete" if payload.get("coverage") == "complete" else "partial")
    return obs


def date_of(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


ADAPTERS = {
    "usage_record_v1": adapt_usage,
    "execution_result_v1": adapt_execution,
    "claude_measurement": adapt_claude,
    "review_stats": adapt_review,
    "harness_report": adapt_report,
    "session_snapshot": adapt_snapshot,
    "cost_evidence": adapt_cost,
}
TIMELINE_FIELDS = ("abertura_ao_merge", "antes_do_fluxo", "esperando_voce", "com_o_agente", "escalonamentos")


def input_issues(doc):
    """Entrega ocorrências normalizadas. Nenhum leitor resolve referências da entrada."""
    for row in doc["issues"]:
        unidentified = {}
        collection = object_of(row.get("collection"))
        timeline = row.get("timeline_metrics")
        if isinstance(timeline, dict):
            intervals = timeline.get("agent_intervals")
            checked = []
            if isinstance(intervals, list):
                for value in intervals:
                    begin, end = (timestamp(object_of(value).get(key)) for key in ("start", "end"))
                    if begin is None or end is None or begin >= end:
                        checked = None
                        break
                    checked.append({"start": iso(begin), "end": iso(end)})
            timeline = {**{key: integer(timeline.get(key)) for key in TIMELINE_FIELDS},
                        "reaberta": timeline.get("reaberta") is True,
                        "agent_intervals": sorted(checked, key=lambda x: (x["start"], x["end"]))
                        if isinstance(intervals, list) and checked is not None else None}
        else:
            timeline = None
        issue = Issue(
            project_of(row["project"]), row["issue"], integer(row.get("pr"), 1),
            iso(timestamp(row.get("closed_at"))),
            selection(row.get("workflow"), ("regular", "shortcut", "in_progress", "unknown")) or "unknown",
            selection(row.get("coverage_basis"), ("workflow_history", "explicit_inventory")) or "workflow_history",
            row.get("inventory_complete") is True,
            {key: selection(collection.get(key), COVERAGE) or "unavailable" for key in SOURCES},
            timeline, list_of(row.get("expected_occurrences")),
            active_stage=selection(row.get("active_stage"), STAGES),
            milestone=identifier(row.get("milestone")),
        )
        exceptions = []
        for item in row.get("quality_exceptions", []):
            item = object_of(item)
            if item.get("field") == "start" and item.get("reason") == "collection_is_not_start":
                exceptions.append((identifier(item.get("ref")), "start"))
        for location in ("issue_comments", "pr_comments"):
            adapt_comments(issue, row.get(location), location, set(exceptions))
        if any(obs.stage == "spec" for obs in issue.observations):
            issue.shortcut = False
        for record in row.get("artifacts", []):
            record = object_of(record)
            kind = selection(record.get("kind"), ADAPTERS)
            if kind is None or not isinstance(record.get("payload"), dict):
                issue.diagnostics.append({"code": "invalid_artifact", "source": kind or "artifact"})
                continue
            try:
                obs = ADAPTERS[kind](issue, record, record["payload"], object_of(record.get("link")))
            except InputError as error:
                issue.diagnostics.append({"code": str(error), "source": kind})
            else:
                if obs.identity.startswith("snapshot-unidentified:"):
                    count = unidentified.get(obs.identity, 0) + 1
                    unidentified[obs.identity] = count
                    obs.identity = f"{obs.identity}:{count}"
                waiting = object_of(object_of(record.get("link")).get("waiting"))
                if waiting and obs.stage and obs.scope != "session":
                    start, end = map(timestamp, (waiting.get("start"), waiting.get("end")))
                    value = elapsed_ms(start, end)
                    obs.time.update(wait_start=iso(start), wait_end=iso(end))
                    metric("wait_duration", value, "ms", "observed_wait", obs)
                for reason in obs.reasons:
                    issue.diagnostics.append({"code": reason, "source": kind, "ref": obs.ref})
                issue.observations.append(obs)
        yield issue
