#!/usr/bin/env python3
"""Soma as linhas de custo (SPEC-58) dos comentários de uma issue e do seu PR.

Uso: python3 costs.py <comentarios-issue.json> <comentarios-pr.json | ->

Cada arquivo é a saída de
`gh api repos/<repo>/issues/<nº>/comments --paginate --slurp` (uma lista de
páginas) ou uma lista simples de comentários. `-` indica que não há PR.

Imprime um JSON com `medida`, `tokens` e `trabalho_min`. A issue é medida
quando cada comentário de triagem e de spec da issue e cada resposta do
revisar no PR tem a linha de custo da própria etapa, e nenhuma linha diz
`tokens=nao-medido` nem `parcial=sim` (SPEC-62). Sem isso, `tokens` e `trabalho_min` saem como null.
"""
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext

import diagnostic_input as data

COST_LINE = re.compile(r"^<!-- fabrica:custo (?P<fields>[^>]*?) -->\s*$", re.MULTILINE)
COUNTERS = ("entrada", "saida", "cache_escrita", "cache_leitura")
# Marcador do comentário → etapa cuja linha ele precisa ter.
REQUIRED_ISSUE = {"<!-- fabrica:triagem -->": "triagem", "<!-- fabrica:spec -->": "spec"}
REQUIRED_PR = {"<!-- fabrica:revisar -->": "revisar"}


def parse(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def load(path):
    if path == "-":
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data and isinstance(data[0], list):
        data = [comment for page in data for comment in page]
    return data


def cost_lines(body):
    lines = []
    for match in COST_LINE.finditer(body or ""):
        fields = dict(item.split("=", 1) for item in match.group("fields").split() if "=" in item)
        lines.append(fields)
    return lines


def main():
    issue_comments, pr_comments = load(sys.argv[1]), load(sys.argv[2])
    measured = False
    lines = []
    complete = True
    for comments, required in ((issue_comments, REQUIRED_ISSUE), (pr_comments, REQUIRED_PR)):
        for comment in comments:
            body = (comment.get("body") or "").lstrip()
            found = cost_lines(body)
            lines.extend(found)
            for marker, stage in required.items():
                if body.startswith(marker):
                    measured = True
                    if not any(line.get("etapa") == stage for line in found):
                        complete = False

    tokens = 0
    work_seconds = 0.0
    for line in lines:
        if line.get("tokens") == "nao-medido" or not all(line.get(c, "").isdigit() for c in COUNTERS):
            complete = False
            continue
        if line.get("parcial") == "sim":
            # A soma pode estar abaixo do real: a issue deixa de ser medida.
            complete = False
        tokens += sum(int(line[c]) for c in COUNTERS)
        try:
            work_seconds += max((parse(line["fim"]) - parse(line["inicio"])).total_seconds(), 0)
        except (KeyError, ValueError):
            complete = False

    medida = measured and complete
    print(json.dumps({
        "medida": medida,
        "tokens": tokens if medida else None,
        "trabalho_min": round(work_seconds / 60) if medida else None,
    }))


DEFAULT_TOKEN = ("legacy_token_sum", "tokens", "legacy_claude_marker", "stage_window")
DEFAULT_DURATION = ("execution_duration", "ms", "wall_clock", "stage_window")
STAGE_SCOPES = {"stage_window", "process", "primary_thread_snapshot", "review_judge",
                "review_coordination"}


def stable(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, default=str, separators=(",", ":"))


def uniq(values):
    return [value for _, value in sorted({stable(value): value for value in values}.items())]


def nonnull(values):
    return uniq(value for value in values if value is not None)


def one(values):
    unique = nonnull(values)
    return unique[0] if len(unique) == 1 else None


def stage_order(stage):
    return (data.STAGES.index(stage), "") if stage in data.STAGES else (len(data.STAGES), stage or "")


def combine_issue_inputs(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row.key].append(row)
    for key in sorted(grouped):
        peers = grouped[key]
        first = peers[0]
        for name in ("project", "pr", "closed_at", "workflow", "basis", "milestone", "timeline", "active_stage"):
            values = nonnull(getattr(row, name) for row in peers)
            if len(values) > 1:
                first.diagnostics.append({"code": "conflicting_issue_metadata", "source": "inventory",
                                          "field": name})
                first.inventory_complete = False
                if name == "project":
                    first.project = values[0]
                elif name in ("workflow", "basis"):
                    setattr(first, name, "unknown" if name == "workflow" else "workflow_history")
                else:
                    setattr(first, name, None)
            elif values:
                setattr(first, name, values[0])
        first.inventory_complete &= all(row.inventory_complete for row in peers)
        first.shortcut = any(row.shortcut for row in peers)
        first.expected = uniq(value for row in peers for value in row.expected)
        first.collection = {
            name: min((row.collection[name] for row in peers),
                      key=lambda value: ("unavailable", "partial", "complete").index(value))
            for name in data.SOURCES
        }
        first.observations = [value for row in peers for value in row.observations]
        first.diagnostics = [value for row in peers for value in row.diagnostics]
        yield first


def find_run_conflicts(issues):
    locations = defaultdict(set)
    for issue in issues:
        for obs in issue.observations:
            if obs.identity.startswith("run:"):
                locations[(issue.key[0], obs.identity)].add((issue.number, obs.stage))
    return {key for key, homes in locations.items() if len(homes) > 1}


def group_observations(issue, run_conflicts):
    """Resolve aliases somente quando há um único vínculo atestado."""
    candidates = defaultdict(set)
    for obs in issue.observations:
        if obs.identity.startswith(("run:", "review:", "execution:", "explicit:")):
            for alias in obs.aliases:
                candidates[alias].add(obs.identity)
    # Um alias de execução pode ser a ponte entre um run e a projeção do julgador.
    destinations = {}
    for alias, identities in sorted(candidates.items()):
        primary = {item for item in identities if item.startswith("run:")}
        if len(primary) == 1 and len(identities - primary) <= 1:
            target = next(iter(primary))
            destinations.update({item: target for item in identities})
            destinations[alias] = target
        elif len(identities) == 1:
            destinations[alias] = next(iter(identities))
        else:
            issue.diagnostics.append({"code": "conflicting_alias", "source": "inventory",
                                      "ref": data.opaque(alias)[:24]})
    grouped = defaultdict(list)
    for obs in issue.observations:
        possible = {destinations[alias] for alias in obs.aliases | {obs.identity} if alias in destinations}
        identity = obs.identity
        if obs.scope != "session" and len(possible) == 1:
            identity = next(iter(possible))
        elif len(possible) > 1:
            issue.diagnostics.append({"code": "conflicting_alias", "source": "inventory",
                                      "ref": data.opaque(obs.identity)[:24]})
        grouped[identity].append(obs)

    for identity, observations in sorted(grouped.items()):
        conflict = one(obs.stage for obs in observations) is None and len(
            nonnull(obs.stage for obs in observations)) > 1
        conflict |= ((issue.key[0], identity) in run_conflicts
                     or len(nonnull(obs.receipt for obs in observations)) > 1)
        if conflict:
            stages = sorted({obs.stage for obs in observations if obs.stage}, key=stage_order)
            for stage in stages:
                owners = [obs for obs in observations if obs.stage == stage]
                yield merge_occurrence(issue, identity, owners, "identity_conflict")
        else:
            yield merge_occurrence(issue, identity, observations)


def merge_identity(owners, attr, field):
    values = [getattr(obs, attr).get(field, {}) for obs in owners]
    names = nonnull(value.get("value") for value in values)
    if attr == "model" and field == "observed" and any("mixed_models" in obs.reasons for obs in owners):
        return data.provenance(), bool(names)
    if len(names) != 1:
        return data.provenance(), len(names) > 1
    return {"value": names[0], "source": one(value.get("source") for value in values if value.get("value"))
            or "corroborated"}, False


def combine_measurements(owners, conflict):
    by_key = defaultdict(list)
    for obs in owners:
        for value in obs.measures:
            by_key[value.key].append(value)
    measures = []
    for key, facts in sorted(by_key.items()):
        known = nonnull(fact.value for fact in facts)
        value = known[0] if len(known) == 1 and not conflict else None
        row = facts[0].output()
        row["value"] = number_output(value)
        row["sources"] = sorted({fact.source for fact in facts})
        row["source"] = row["sources"][0] if len(row["sources"]) == 1 else "corroborated"
        row["native_name"] = one(fact.native_name for fact in facts)
        row["coverage"] = (
            "complete" if any(fact.coverage == "complete" for fact in facts) else "partial"
        ) if value is not None else "unavailable"
        row["state"] = ("conflict" if conflict or len(known) > 1
                        else "reported" if value is not None else
                        one(fact.state for fact in facts) or "unattributed")
        if row["state"] == "ambiguous_default" and any(fact.source in {"custo", "medicao-v1"} for fact in facts):
            row["native_value"] = 0
        measures.append(row)
    return measures


def add_legacy_sum(measures):
    fields = [value for value in measures if value["semantics"] == "legacy_claude_marker"
              and value["name"] in data.MARKER_COUNTERS.values()]
    if not fields:
        return
    known = [value for value in fields if value["value"] is not None]
    number = sum(value["value"] for value in known) if known else None
    outside = number is not None and number > data.MAX_INTEGER
    measures.append({
        "name": "legacy_token_sum", "value": None if outside else number, "unit": "tokens",
        "semantics": "legacy_claude_marker", "scope": "stage_window", "source": "derived_legacy",
        "sources": sorted({value["source"] for value in known}), "native_name": None,
        "coverage": "complete" if len(known) == 4 and all(value["coverage"] == "complete" for value in known)
        else "partial" if known else "unavailable",
        "state": "aggregate_out_of_range" if outside else "reported" if known else "missing",
    })


def merge_occurrence(issue, identity, owners, conflict=None):
    runtime, model = {}, {}
    reasons = {reason for obs in owners for reason in obs.reasons}
    if conflict:
        reasons.add(conflict)
    for attr, target in (("runtime", runtime), ("model", model)):
        for key in ("configured", "observed"):
            target[key], divergent = merge_identity(owners, attr, key)
            if divergent:
                reasons.add(f"conflicting_{attr}_{key}")
                if key == "observed":
                    conflict = "identity_conflict"
    scope = one(obs.scope for obs in owners)
    provenance = sorted({obs.ref for obs in owners})
    measurements = combine_measurements(owners, conflict)
    if measurements:
        reasons.discard("missing_record")
    timing_conflict = any(len(nonnull(obs.time.get(key) for obs in owners
                                     if obs.scope == "stage_window")) > 1 for key in ("start", "end"))
    if timing_conflict:
        reasons.add("conflicting_time_interval")
        for result in measurements:
            if result["scope"] == "stage_window" and result["name"] in {"execution_duration", "legacy_window"}:
                result.update(value=None, coverage="unavailable", state="conflict")
    add_legacy_sum(measurements)
    if any(value["state"] == "conflict" for value in measurements):
        reasons.add("conflicting_measurement")
    if any(value["state"] == "aggregate_out_of_range" for value in measurements):
        reasons.add("aggregate_out_of_range")
    evidence = {**{key: one(obs.profile.get(key) for obs in owners)
                  for key in {key for obs in owners for key in obs.profile}},
                **{key: one(obs.workload.get(key) for obs in owners)
                   for key in {key for obs in owners for key in obs.workload}}}
    return {
        "occurrence_id": identity, "stage": one(obs.stage for obs in owners), "scope": scope,
        "execution_id": one(obs.execution_id for obs in owners), "run_id": one(obs.run_id for obs in owners),
        "round": one(obs.round for obs in owners), "attempt": one(obs.attempt for obs in owners),
        "attempt_evidence": any(obs.attempt_evidence for obs in owners) and not conflict,
        "runtime": runtime, "model": model, "profile": evidence,
        "technical_status": one(obs.technical_status for obs in owners),
        "review_status": one(obs.review_status for obs in owners),
        "time": {name: one(obs.time.get(name) for obs in owners)
                 for name in ("start", "end", "collected_at", "wait_start", "wait_end")},
        "time_evidence": uniq({"source": obs.source, "ref": obs.ref, **obs.time} for obs in owners if obs.time),
        "measurements": measurements, "sources": provenance, "reasons": sorted(reasons),
        "declared_measurement": one(obs.measurement for obs in owners),
        "snapshot": one(obs.snapshot for obs in owners if obs.snapshot),
        "review": uniq(obs.review for obs in owners if obs.review),
        "_partition": one(obs.partition for obs in owners),
        "_issue": issue.key,
        "_measures": {measure_key(value): value for value in measurements},
    }


def placeholder(issue, identity, stage, expected=None):
    obs = data.Observation(identity, "inventory", "inventory", stage, "stage_window",
                           reasons=["missing_record"])
    if expected:
        for attr in ("runtime", "model"):
            evidence = data.object_of(expected.get(attr))
            setattr(obs, attr, {
                field: data.provenance(data.identifier(data.object_of(evidence.get(field)).get("value")),
                                       "inventory") if field == "configured" else data.provenance()
                for field in ("configured", "observed")
            })
    return merge_occurrence(issue, identity, [obs])


def build_inventory(issue, conflicts):
    occurrences = list(group_observations(issue, conflicts))
    evidence = {row["stage"] for row in occurrences if row["stage"]}
    stages = set(evidence)
    exhaustive = False
    selection_ok = (issue.collection["selection"] == "complete"
                    and "partial" not in issue.collection.values())
    if issue.basis == "explicit_inventory":
        entries = defaultdict(set)
        for expected in issue.expected:
            record = data.object_of(expected)
            identity = data.identifier(record.get("id"))
            stage = data.identifier(record.get("stage"))
            if not identity or not stage or stage == "lancamento":
                issue.diagnostics.append({"code": "invalid_expected_occurrence", "source": "inventory"})
                continue
            entries[identity].add(stage)
        exhaustive = issue.inventory_complete and selection_ok and len(entries) == len(issue.expected)
        # Aliases explícitos são resolvidos antes. As duas fontes devem concordar na etapa.
        aliases = defaultdict(set)
        for obs in issue.observations:
            for alias in obs.aliases | {obs.identity}:
                aliases[alias].add((obs.identity, obs.stage))
        actual = {(row["occurrence_id"], row["stage"]) for row in occurrences}
        for identity, names in sorted(entries.items()):
            for stage in sorted(names, key=stage_order):
                stages.add(stage)
                if len(names) != 1:
                    exhaustive = False
                    issue.diagnostics.append({"code": "identity_conflict", "source": "inventory",
                                              "ref": data.opaque(identity)[:24]})
                elif ((f"explicit:{identity}", stage) in actual
                      or not actual.isdisjoint(aliases[f"explicit:{identity}"])):
                    continue
                occurrences.append(placeholder(issue, f"expected:{identity}:{stage}", stage))
        # Ocorrências fora de um inventário declarado exaustivo demonstram que ele não fechou.
        declared = {f"explicit:{identity}" for identity in entries}
        known = {pair for alias in declared for pair in aliases[alias]}
        if any(current["stage"] and not current["occurrence_id"].startswith("expected:")
               and current["occurrence_id"] not in declared
               and (current["occurrence_id"], current["stage"]) not in known
               for current in occurrences):
            exhaustive = False
    elif issue.workflow in ("regular", "shortcut"):
        if issue.closed_at:
            stages.update(data.STAGES)
        elif evidence or issue.active_stage:
            latest = max((data.STAGES.index(stage) for stage in evidence | {issue.active_stage}
                          if stage in data.STAGES), default=-1)
            stages.update(data.STAGES[:latest + 1])
    elif issue.workflow == "in_progress":
        latest = max((data.STAGES.index(stage) for stage in evidence | {issue.active_stage}
                      if stage in data.STAGES), default=-1)
        stages.update(data.STAGES[:latest + 1])

    if (issue.shortcut or issue.workflow == "shortcut") and "spec" not in evidence:
        stages.discard("spec")
    for stage in sorted(stages - {row["stage"] for row in occurrences}, key=stage_order):
        occurrences.append(placeholder(issue, f"expected:{stage}", stage))
    exhaustive &= all(fact["history_complete"] for row in occurrences for fact in row["review"])
    pending = [stage for stage in data.STAGES if stage not in stages and (
        issue.workflow == "in_progress" or issue.closed_at is None and issue.workflow in ("regular", "shortcut")
    ) and not (stage == "spec" and (issue.shortcut or issue.workflow == "shortcut"))]
    return sorted(stages, key=stage_order), pending, sorted(
        occurrences, key=lambda row: (stage_order(row["stage"]), row["occurrence_id"])
    ), exhaustive


def number_output(value):
    return format(value, "f") if isinstance(value, Decimal) else value


def measure_key(signal):
    return tuple(signal[field] for field in ("name", "unit", "semantics", "scope"))


def interval_of(row):
    start, end = (data.timestamp(row["time"].get(key)) for key in ("start", "end"))
    return (start, end) if start is not None and end is not None and end > start else None


def nonoverlapping_intervals(rows):
    intervals = [interval_of(row) for row in rows]
    if any(interval is None for interval in intervals):
        return False
    ordered = sorted(intervals)
    return all(first[1] <= second[0] for first, second in zip(ordered, ordered[1:]))


def disjoint(contributions, key):
    if len(contributions) < 2:
        return True
    rows = [row for row, _ in contributions]
    partitions = [row["_partition"] for row in rows]
    if all(partitions) and len({pair[0] for pair in partitions}) == 1:
        return len({pair[1] for pair in partitions}) == len(partitions)
    if key[3] in {"process", "primary_thread_snapshot"} and all(
            row["run_id"] and row["runtime"]["observed"]["value"] == "codex" for row in rows):
        return len({(row["_issue"][0], row["run_id"]) for row in rows}) == len(rows)
    if key[3] == "stage_window":
        return nonoverlapping_intervals(rows)
    return False


def decimal_ratio(numerator, denominator):
    if not denominator:
        return None
    with localcontext() as context:
        context.prec = 50
        return format((Decimal(numerator) / Decimal(denominator)).quantize(Decimal("0.000001")), "f")


def coverage(states, *, unit, exhaustive):
    counts = Counter(state for _, state, _ in states)
    expected = len(states)
    return {
        "unit": unit, "expected": expected, **{state: counts[state] for state in data.COVERAGE},
        "inventory_complete": exhaustive, "rate": decimal_ratio(counts["complete"], expected) if exhaustive else None,
        "gaps": [{"ref": identity, "reason": reason} for identity, state, reason in states if state != "complete"],
    }


def aggregate_metric(rows, key, *, exhaustive):
    states = []
    values = []
    complete_values = []
    partial = 0
    overflow = False
    for row in rows:
        found = row["_measures"].get(key)
        covered = found["coverage"] if found else "unavailable"
        reason = found["state"] if found else (one(row["reasons"]) or "missing_record")
        if found and found["value"] is not None:
            raw = found["value"]
            number = Decimal(raw) if isinstance(raw, str) else raw
            values.append((row, number))
            if covered == "complete":
                complete_values.append(number)
            else:
                partial += 1
            reason = "partial_measurement" if covered == "partial" else None
        if reason == "aggregate_out_of_range":
            overflow = True
        states.append((occurrence_ref(row), covered, reason))

    overlap = not disjoint(values, key)
    monetary = key[2] in {"runtime_estimate", "calculated_estimate", "verified_charge", "unknown"}
    with localcontext() as context:
        context.prec = 50
        total = sum(value for _, value in values) if values and not overlap and not overflow else None
        maximum = data.MAX_MONEY if monetary else data.MAX_INTEGER
        if total is not None and abs(total) > maximum:
            overflow, total = True, None
    observed = coverage(states, unit="occurrence", exhaustive=exhaustive)
    all_complete = (exhaustive and observed["expected"] > 0 and observed["expected"] == observed["complete"])
    status = "complete" if all_complete else "partial" if values or overflow else "unavailable"
    if overlap:
        status = "partial"
    reasons = ["aggregate_out_of_range"] if overflow else []
    if overlap:
        reasons.append("uncertain_overlap")
    stage_states = []
    by_stage = defaultdict(list)
    for row, state in zip(rows, states):
        if row["stage"]:
            by_stage[(row["_issue"], row["stage"])].append(state[1])
    for (issue_key, stage), stage_coverage in sorted(by_stage.items(), key=lambda item: (
            item[0][0], stage_order(item[0][1]))):
        state = "complete" if all(value == "complete" for value in stage_coverage) else (
            "unavailable" if all(value == "unavailable" for value in stage_coverage) else "partial"
        )
        stage_states.append((ReportReference("etapa-ref", (issue_key, stage)), state,
                             None if state == "complete" else "stage_coverage_gap"))
    return {
        "series": key[0], "unit": key[1], "semantics": key[2], "scope": key[3],
        "known_sum": number_output(total), "total": number_output(total) if all_complete else None,
        "measurement": status, "partial_contributors": partial, "coverage": observed,
        "stage_coverage": coverage(stage_states, unit="stage", exhaustive=exhaustive),
        "distribution": distribution(complete_values, len(rows), partial), "reasons": reasons,
    }


def distribution(values, expected, partial):
    ordered = sorted(values)
    if not ordered:
        return {"n": 0, "excluded": expected, "partial": partial, "min": None, "median": None, "max": None}
    mid = len(ordered) // 2
    with localcontext() as context:
        context.prec = 50
        median = ordered[mid] if len(ordered) % 2 else (Decimal(ordered[mid - 1]) + Decimal(ordered[mid])) / 2
    if isinstance(median, Decimal) and all(type(value) is int for value in ordered) and median == int(median):
        median = int(median)
    return {"n": len(values), "excluded": expected - len(values), "partial": partial,
            "min": number_output(ordered[0]), "median": number_output(median), "max": number_output(ordered[-1])}


def cache_rate(aggregate):
    names = ("input", "cached_input", "cache_write")
    rates = []
    for semantics in ("legacy_claude_marker", "claude_native_disjoint"):
        for scope in ("stage_window", "process", "session"):
            candidates = {value["series"]: value for value in aggregate
                          if value["scope"] == scope and value["semantics"] == semantics
                          and value["series"] in names and value["unit"] == "tokens"}
            if set(candidates) != set(names):
                continue
            totals = [candidates[name]["known_sum"] for name in names]
            valid = all(value["coverage"]["expected"] == value["coverage"]["complete"]
                        for value in candidates.values()) and all(value is not None for value in totals)
            rates.append({"scope": scope, "semantics": semantics,
                          "value": decimal_ratio(totals[1], sum(totals)) if valid else None})
    return rates


def summary(rows, exhaustive):
    rows = sorted(rows, key=lambda item: (item["_issue"], stage_order(item["stage"]), item["occurrence_id"]))
    matching_rows = defaultdict(list)
    for row in rows:
        for key in row["_measures"]:
            matching_rows[key].append(row)
    keys = set(matching_rows)
    stages = [row for row in rows if row["stage"]]
    if stages or not rows:
        if not any(key[1] == "tokens" and key[3] in STAGE_SCOPES for key in keys):
            keys.add(DEFAULT_TOKEN)
        if not any(key[1] == "ms" and key[3] in STAGE_SCOPES for key in keys):
            keys.add(DEFAULT_DURATION)
    result = []
    for key in sorted(keys):
        if key[3] == "session" and key[2].startswith("cumulative:"):
            continue
        # Nomes nativos opacos e moedas são dimensões de disponibilidade
        # declarada. Outros contadores não atestam que esses campos eram esperados.
        sparse = (key[2] == "harness_report" or key[2].startswith("review:")
                  or key[2] in {"runtime_estimate", "calculated_estimate", "verified_charge", "unknown"})
        if sparse or key[3] == "session":
            candidates = matching_rows[key]
        elif key[3] in STAGE_SCOPES:
            candidates = stages
        else:
            candidates = rows
        closed_cohort = exhaustive and (not sparse or (
            key[2] != "harness_report" and key[3] in STAGE_SCOPES and len(candidates) == len(stages)
        ))
        result.append(aggregate_metric(candidates, key, exhaustive=closed_cohort))
    return {"series": result, "cache_read_rates": cache_rate(result)}


def snapshot_order(rows):
    if len(rows) == 1:
        return rows
    sequences = [row["snapshot"]["sequence"] for row in rows]
    if all(value is not None for value in sequences) and len(set(sequences)) == len(rows):
        return sorted(rows, key=lambda row: row["snapshot"]["sequence"])
    times = [data.timestamp(row["snapshot"]["observed_at"]) for row in rows]
    if all(times) and len(set(times)) == len(rows) and all(row["snapshot"]["clock_attested"] for row in rows):
        return sorted(rows, key=lambda row: data.timestamp(row["snapshot"]["observed_at"]))
    return None


def snapshot_delta(before, after):
    first, last = (data.timestamp(item["snapshot"]["observed_at"]) for item in (before, after))
    old = {m["name"]: m["value"] for m in before["measurements"]}
    new = {m["name"]: m["value"] for m in after["measurements"]}
    continuous = (before["snapshot"]["generation"] and first and last and first < last
                  and all(row["snapshot"]["clock_attested"] for row in (before, after))
                  and after["snapshot"]["continuous_from_previous"])
    values, reasons = {}, {}
    for name, latest in sorted(new.items()):
        previous = old.get(name)
        if previous is None or latest is None:
            reason = "missing_counter_at_boundary"
        elif latest < previous:
            reason = "counter_reset"
        elif not continuous:
            reason = "unproven_continuity"
        else:
            reason = None
        values[name] = latest - previous if reason is None else None
        if reason:
            reasons[name] = reason
    summary = "counter_reset" if "counter_reset" in reasons.values() else (
        "unproven_continuity" if not continuous else None
    )
    return {"from": occurrence_ref(before), "to": occurrence_ref(after), "start": data.iso(first),
            "end": data.iso(last), "scope": "session", "counters": values, "reason": summary,
            "counter_reasons": reasons}


def snapshots_report(rows, cutoff=None):
    by_session = defaultdict(list)
    for occurrence in rows:
        snapshot = occurrence["snapshot"]
        if snapshot:
            key = (snapshot["source_profile"], snapshot["session_id"], snapshot["generation"],
                   occurrence["runtime"]["observed"]["value"])
            by_session[key].append(occurrence)
    result = []
    for key, snapshots in sorted(by_session.items(), key=lambda item: stable(item[0])):
        profile, identity, generation, runtime = key
        ordered = snapshot_order(snapshots) if identity and (generation or len(snapshots) == 1) else None
        if cutoff:
            ordered = [row for row in ordered if (observed := data.timestamp(row["snapshot"]["observed_at"]))
                       and observed <= cutoff] if ordered else ordered
        latest = ordered[-1] if ordered else None
        basis = "identified" if identity else "unidentified"
        result.append({
            "source_profile": profile, "session_id": identity, "generation": generation, "runtime": runtime,
            "basis": basis, "scope": "session",
            "scope_total": None, "latest_observation": occurrence_ref(latest) if latest else None,
            "observed_at": latest["snapshot"]["observed_at"] if latest else None,
            "counters": {m["name"]: m["value"] for m in latest["measurements"]} if latest else None,
            "native_counters": {m["native_name"]: m["value"] for m in latest["measurements"]
                                if m["native_name"]} if latest else None,
            "observations": [occurrence_ref(row) for row in sorted(snapshots, key=lambda item: item["occurrence_id"])],
            "deltas": [snapshot_delta(before, after) for before, after in zip(ordered, ordered[1:])]
            if ordered else [],
            "reason": "missing_session_identity" if not identity else
            "unproven_snapshot_order" if ordered is None else "no_eligible_snapshot" if not ordered else None,
        })
    # Combinar sessões requer prova de partição, compatibilidade e um limite observado.
    cohorts = defaultdict(list)
    for item in result:
        cohorts[(item["source_profile"], item["runtime"])].append(item)
    selected = {occurrence_ref(row): row for row in rows if row["snapshot"]}
    for key in sorted(cohorts, key=stable):
        cohort = cohorts[key]
        if len(cohort) < 2:
            continue
        members = [selected[item["latest_observation"]] for item in cohort if item["latest_observation"]]
        partitions = [row["_partition"] for row in members]
        can_combine = (len(members) == len(cohort) and len({item["session_id"] for item in cohort}) == len(cohort)
                       and all(partitions) and len({pair[0] for pair in partitions}) == 1
                       and len({pair[1] for pair in partitions}) == len(partitions)
                       and all(row["snapshot"]["clock_attested"] and row["snapshot"]["observed_at"] for row in members))
        names = data.SNAPSHOT_COUNTERS.values()
        levels = [{m["name"]: m["value"] for m in row["measurements"]} for row in members]
        values, reasons = {}, []
        for name in names:
            numbers = [item.get(name) for item in levels]
            value = sum(numbers) if can_combine and all(number is not None for number in numbers) else None
            if value is not None and value > data.MAX_INTEGER:
                value = None
                reasons.append("aggregate_out_of_range")
            values[name] = value
        result.append({"scope": "session", "source_profile": key[0], "runtime": key[1],
                       "basis": "combined_observations", "counters": values, "scope_total": None,
                       "reason": ("uncertain_overlap" if not can_combine else
                                  "aggregate_out_of_range" if reasons else None)})
    return result


def review_counts(rows, exhaustive):
    facts = [fact for occurrence in rows for fact in occurrence["review"]]
    transitions = defaultdict(set)
    calls = defaultdict(set)
    series = defaultdict(list)
    for row in rows:
        for fact in row["review"]:
            key = (row["_issue"], fact["series"])
            series[key].append(fact["history_complete"])
            if fact["correction_ref"] and fact["counts_as_correction"] is not None:
                transitions[(*key, fact["correction_ref"])].add(fact["counts_as_correction"])
            if row["round"] is not None and fact["calls"] is not None:
                calls[(*key, row["round"])].add(fact["calls"])
    conflicts = [values for values in transitions.values() if len(values) != 1]
    counts = sum(values == {True} for values in transitions.values())
    history_complete = bool(series) and all(all(flags) for flags in series.values())
    attributable = bool(facts and transitions)
    all_classified = all(fact["counts_as_correction"] is not None for fact in facts)
    verified_attempts = sum(row["attempt_evidence"] for row in rows if row["stage"])
    stages = [row for row in rows if row["stage"]]
    return {
        "identified_attempts": verified_attempts,
        "total_attempts": verified_attempts if exhaustive and stages and all(
            row["attempt_evidence"] for row in stages) else None,
        "documentary_occurrences": sum(not row["attempt_evidence"]
                                      and any(ref.startswith(("issue_comments:", "pr_comments:"))
                                              for ref in row["sources"]) for row in stages),
        "confirmed_review_rounds": len({(row["_issue"], fact["series"], row["round"])
                                       for row in rows for fact in row["review"] if row["round"] is not None}),
        "review_calls_by_round": [{"project_key": project[0], "issue": project[1], "series": name,
                                   "round": round_, "known_calls": one(values)}
                                  for (project, name, round_), values in sorted(calls.items())],
        "known_corrections": counts if attributable and len(conflicts) < len(transitions) else None,
        "total_corrections": counts if exhaustive and history_complete and attributable
        and all_classified and not conflicts else None,
    }


def coverage_status(occurrence):
    names = {*data.COUNTERS, "legacy_token_sum"}
    token_measures = [m for m in occurrence["measurements"] if m["unit"] == "tokens"
                      and m["name"] in names and m["semantics"] != "harness_report"
                      and m["state"] != "unsupported" and m["scope"] in STAGE_SCOPES]
    if not any(m["value"] is not None for m in token_measures):
        return "unavailable"
    if (any(m["state"] != "reported" or m["coverage"] != "complete" for m in token_measures)
            or not any(m["scope"] == "stage_window" for m in token_measures)
            or occurrence["declared_measurement"] in ("partial", "unavailable")):
        return "partial"
    return "complete"


def overall_coverage(occurrences, exhaustive):
    by_stage = defaultdict(list)
    states = []
    for row in occurrences:
        if not row["stage"]:
            continue
        state = coverage_status(row)
        states.append((occurrence_ref(row), state, one(row["reasons"]) or "token_coverage_gap"))
        by_stage[(row["_issue"], row["stage"])].append(state)
    stages = []
    for key in sorted(by_stage, key=lambda item: (item[0], stage_order(item[1]))):
        issue, stage = key
        unique = set(by_stage[key])
        state = next(iter(unique)) if len(unique) == 1 else "partial"
        stages.append((ReportReference("etapa-ref", (issue, stage)), state, "token_coverage_gap"))
    return {"occurrences": coverage(states, unit="occurrence", exhaustive=exhaustive),
            "stages": coverage(stages, unit="stage", exhaustive=exhaustive)}


def occurrence_row(row):
    return {**{key: value for key, value in row.items() if not key.startswith("_")},
            "occurrence_id": occurrence_ref(row)}


def union_intervals(intervals):
    intervals = sorted(intervals)
    union = []
    for left, right in intervals:
        if union and left <= union[-1][1]:
            union[-1] = union[-1][0], max(right, union[-1][1])
        else:
            union.append((left, right))
    return union


def queue_metrics(issue, occurrences, exhaustive):
    metrics = issue.timeline
    result = {"timeline_minutes": metrics, "queue_ms": None, "queue_reason": "timeline_unavailable"}
    if not metrics or issue.collection["timeline"] != "complete":
        return result
    result["queue_reason"] = "incompatible_clock_or_scope"
    agent = metrics.get("agent_intervals")
    if not exhaustive or agent is None:
        return result
    work = []
    for row in occurrences:
        if row["stage"] is None:
            continue
        span = interval_of(row)
        direct = [measurement for measurement in row["measurements"]
                  if measure_key(measurement) == DEFAULT_DURATION and measurement["coverage"] == "complete"]
        if len(direct) != 1:
            return result
        if span is None and direct[0]["value"] == 0 and row["time"].get("start") and (
                row["time"]["start"] == row["time"].get("end")):
            continue
        if span is None or data.elapsed_ms(*span) != direct[0]["value"]:
            return result
        work.append(span)
    if not work:
        return result
    with_agent = union_intervals(tuple(data.timestamp(value[name]) for name in ("start", "end"))
                                 for value in agent)
    work = union_intervals(work)
    if not all(any(start <= left <= right <= end for start, end in with_agent) for left, right in work):
        return result
    residual = sum(data.elapsed_ms(*span) for span in with_agent) - sum(data.elapsed_ms(*span) for span in work)
    if residual < 0 or residual > data.MAX_INTEGER:
        return result
    return {"timeline_minutes": metrics, "queue_ms": residual, "queue_reason": None}


def report_issue(issue, conflicts, cutoff=None):
    stages, pending, rows, exhaustive = build_inventory(issue, conflicts)
    result = summary(rows, exhaustive)
    # Exibir somas das séries mesmo quando nenhuma representa o consumo integral.
    total_series = [item for item in result["series"] if item["scope"] == "stage_window"
                    and item["series"] in {"legacy_token_sum", "reported_total"}
                    and item["semantics"] != "harness_report"]
    whole = total_series[0] if len(total_series) == 1 else None
    collection_gaps = [{"code": "collection_" + state, "source": key}
                       for key, state in issue.collection.items() if state != "complete"]
    return {
        "project": issue.project, "issue": issue.number, "pr": issue.pr, "closed_at": issue.closed_at,
        "milestone": issue.milestone, "workflow": issue.workflow, "coverage_basis": issue.basis,
        "collection": issue.collection, "expected_stages": stages, "pending_stages": pending,
        "inventory_complete": exhaustive, "coverage": overall_coverage(rows, exhaustive),
        "whole_issue_tokens": whole["total"] if whole else None, "whole_issue_token_basis": (
            {"series": whole["series"], "scope": whole["scope"]} if whole else None),
        "attempts_and_corrections": review_counts(rows, exhaustive),
        "duration_and_wait": queue_metrics(issue, rows, exhaustive),
        "occurrences": [occurrence_row(row) for row in rows],
        "session_snapshots": snapshots_report(rows, cutoff),
        "diagnostics": uniq(issue.diagnostics + collection_gaps + [
            {"code": reason, "source": "occurrence", "ref": occurrence_ref(row)}
            for row in rows for reason in row["reasons"]
        ]),
        **result,
    }, rows


def period_members(reports, period):
    if period is None:
        return reports
    _, start, end = period
    return [(report, rows) for report, rows in reports
            if report["closed_at"] and start <= data.timestamp(report["closed_at"]).date() <= end]


def group_dimensions(report, row):
    project = report["project"]["repo"]
    stage = row["stage"]
    runtime = row["runtime"]["observed"]["value"]
    model = row["model"]["observed"]["value"]
    groups = [(("project", project),),
              (("project", project), ("milestone", report["milestone"])),
              (("project", project), ("stage", stage)),
              (("project", project), ("runtime", runtime)),
              (("project", project), ("runtime", runtime), ("model", model)),
              (("project", project), ("stage", stage), ("runtime", runtime), ("model", model)),
              (("project", project), ("issue", report["issue"]), ("stage", stage))]
    for attr in ("runtime", "model"):
        configured = row[attr]["configured"]["value"]
        if configured is not None:
            groups.append((("project", project), (f"{attr}_configured", configured)))
    project_id = report["project"]["repo_id"]
    if project_id is not None:
        groups = [(group[0], ("project_id", project_id), *group[1:]) for group in groups]
    return groups


def group_reports(members, period):
    dimension_rows = defaultdict(list)
    exhaustive_by_issue = {}
    for report, occurrences in members:
        for row in occurrences:
            if row["stage"] is None:
                continue
            exhaustive_by_issue[row["_issue"]] = report["inventory_complete"]
            for group in group_dimensions(report, row):
                dimension_rows[group].append(row)
    groups = []
    for dimension, rows in sorted(dimension_rows.items(), key=lambda item: stable(item[0])):
        exhaustive = all(exhaustive_by_issue[row["_issue"]] for row in rows)
        result = {"period": period, "dimensions": dict(dimension), "issues": len({row["_issue"] for row in rows}),
                  **summary(rows, exhaustive), "coverage": overall_coverage(rows, exhaustive),
                  "attempts_and_corrections": review_counts(rows, exhaustive)}
        groups.append((result, rows))
    return groups


def comparison_fingerprint(rows, key):
    fingerprints = set()
    for row in rows:
        runtime, model = (row[name]["observed"]["value"] for name in ("runtime", "model"))
        if not row["stage"] or not runtime or not model or not row["technical_status"]:
            return None
        profile = row["profile"]
        execution = [profile.get(name) for name in ("fabrica_version", "cli_version", "profile", "mode", "effort")]
        workload = [profile.get("equivalence_key")]
        if not workload[0]:
            workload = [profile.get(name) for name in ("spec", "base", "head", "scope")]
        conditions = [profile.get("cache")] if key[1] == "tokens" else [profile.get("wait")] if key[1] == "ms" else []
        if not all(execution + workload + conditions):
            return None
        fingerprints.add(tuple([row["stage"], runtime, model, row["technical_status"],
                                *execution, *workload, *conditions]))
    return next(iter(fingerprints)) if len(fingerprints) == 1 else None


def comparison_value(value):
    return Decimal(value) if isinstance(value, str) else value


def checked_delta(later, earlier, key):
    with localcontext() as context:
        context.prec = 50
        change = comparison_value(later) - comparison_value(earlier)
    maximum = (data.MAX_MONEY if key[2] in {"runtime_estimate", "calculated_estimate", "verified_charge"}
               else data.MAX_INTEGER)
    return number_output(change) if abs(change) <= maximum else None


def comparison_dimensions(group):
    dimensions = group["dimensions"]
    if "project_id" in dimensions:
        return {key: value for key, value in dimensions.items() if key != "project"}
    return dimensions



RANKED_SERIES = {"legacy_token_sum", "reported_total", "execution_duration", "legacy_window",
                 "subagent_tokens", "wait_duration", "reported_duration"}


def rankings(grouped):
    cohorts = defaultdict(list)
    for result, _ in (group for period in grouped for group in period):
        dimensions = result["dimensions"]
        if "stage" not in dimensions or set(dimensions) - {"project", "project_id", "stage"}:
            continue
        for value in result["series"]:
            if value["series"] in RANKED_SERIES and value["known_sum"] is not None:
                key = (result["period"], dimensions["project"], dimensions.get("project_id"),
                       value["series"], value["scope"], value["semantics"], value["unit"])
                cohorts[key].append({
                    "stage": dimensions["stage"], "known_sum": value["known_sum"],
                    "coverage": value["coverage"], "n": value["distribution"]["n"],
                    "partial_contributors": value["partial_contributors"],
                })
    result = []
    for key in sorted(cohorts, key=stable):
        period, project, project_id, series, scope, semantics, unit = key
        stages = sorted(cohorts[key], key=lambda value: (
            -comparison_value(value["known_sum"]), stage_order(value["stage"])
        ))
        result.append({"period": period, "project": project, "project_id": project_id, "series": series,
                       "scope": scope, "semantics": semantics, "unit": unit, "stages": stages})
    return result



def comparisons(grouped):
    if len(grouped) != 2:
        return []
    first, second = [{stable(comparison_dimensions(group)): (group, rows) for group, rows in values}
                     for values in grouped]
    result = []
    for dimension in sorted(first.keys() | second.keys()):
        left, left_rows = first.get(dimension, ({}, []))
        right, right_rows = second.get(dimension, ({}, []))
        old = {measure_key({"name": m["series"], **m}): m for m in left.get("series", [])}
        new = {measure_key({"name": m["series"], **m}): m for m in right.get("series", [])}
        for key in sorted(old.keys() | new.keys()):
            a, b = old.get(key), new.get(key)
            reason = None
            delta = described = None
            if a is None or b is None:
                reason = "empty_or_incompatible_series"
            elif a["total"] is None or b["total"] is None:
                reason = "incompatible_coverage"
            else:
                described = checked_delta(b["total"], a["total"], key)
                earlier, later = (comparison_fingerprint(rows, key) for rows in (left_rows, right_rows))
                if described is None:
                    reason = "aggregate_out_of_range"
                elif not earlier or earlier != later or a["coverage"]["expected"] != b["coverage"]["expected"]:
                    reason = "incompatible_workload_or_profile"
                else:
                    delta = checked_delta(b["distribution"]["median"], a["distribution"]["median"], key)
                    if delta is None:
                        reason = "aggregate_out_of_range"
            result.append({
                "dimensions": (left or right)["dimensions"], "series": key[0], "unit": key[1],
                "semantics": key[2], "scope": key[3],
                "earlier": a["known_sum"] if a else None, "later": b["known_sum"] if b else None,
                "descriptive_delta": described, "delta": delta, "reason": reason,
            })
    return result


def build_report(document):
    inputs = list(combine_issue_inputs(data.input_issues(document)))
    conflicts = find_run_conflicts(inputs)
    cutoff = data.timestamp(document.get("snapshot_cutoff"))
    reports = [report_issue(issue, conflicts, cutoff) for issue in inputs]
    canonical_project = {}
    for report, _ in sorted(reports, key=lambda item: (item[0]["closed_at"] or "", item[0]["project"]["repo"])):
        project = report["project"]
        canonical_project[data.project_key(project)] = project["repo"]
    for report, _ in reports:
        project = report["project"]
        report["project"] = {**project, "repo": canonical_project[data.project_key(project)]}
    periods = data.periods_of(document)
    groups, selections = [], []
    def report_key(report):
        return data.project_key(report["project"]), report["issue"]

    included = set()
    for period in periods or [None]:
        members = period_members(reports, period)
        included.update(report_key(report) for report, _ in members)
        tag = period[0] if period else None
        groups.append(group_reports(members, tag))
        selections.append({"period": tag, "issues": len(members),
                           "complete": all(report["collection"]["selection"] == "complete"
                                           for report, _ in members) if members else None})
    diagnostics = []
    for report, _ in reports:
        if report_key(report) in included:
            diagnostics.extend({**diagnostic, "issue": report["issue"], "project": report["project"]["repo"]}
                               for diagnostic in report["diagnostics"])
    if periods and any(item["issues"] == 0 for item in selections):
        diagnostics.append({"code": "empty_period", "source": "selection"})
    return {
        "schema_version": 1,
        "issues": [report for report, _ in reports if report_key(report) in included],
        "periods": selections, "groups": [group for values in groups for group, _ in values],
        "comparisons": comparisons(groups), "rankings": rankings(groups), "diagnostics": uniq(diagnostics),
    }


@dataclass(frozen=True)
class ReportReference:
    """Chave de uma referência de saída, separada da identidade de cálculo."""

    kind: str
    key: tuple


def occurrence_ref(row):
    return ReportReference("ocorrencia", (row["_issue"], row["stage"], row["occurrence_id"]))


INPUT_ERROR_CODES = frozenset("""
    input_bytes invalid_utf8 invalid_json duplicate_key nonfinite_number input_depth
    input_elements input_count input_text input_number_length invalid_envelope
""".split())
REPORT_CODES = INPUT_ERROR_CODES | frozenset(data.USAGE_REASONS) | frozenset(data.FIELD_STATES) | frozenset("""
    aggregate_out_of_range collection_complete collection_partial collection_unavailable collection_is_not_start
    conflict conflicting_alias conflicting_issue_metadata conflicting_measurement conflicting_model_configured
    conflicting_model_observed conflicting_runtime_configured conflicting_runtime_observed conflicting_time_interval
    counter_reset duplicate_marker empty_or_incompatible_series empty_period identity_conflict identity_mismatch
    incompatible_clock_or_scope incompatible_coverage incompatible_workload_or_profile invalid_artifact
    invalid_comment invalid_execution_result invalid_expected_occurrence invalid_link invalid_marker invalid_marker_time
    invalid_time invalid_time_interval invalid_usage_record legacy_clock_resolution limited_comment_identity
    missing_counter_at_boundary missing_record missing_session_identity mixed_models no_eligible_snapshot
    partial_measurement stage_coverage_gap timeline_unavailable token_coverage_gap uncertain_overlap
    unattributed_review_tokens unproven_continuity unproven_snapshot_order unsupported
""".split())
METRICS = frozenset((
    *data.COUNTERS, *data.MARKER_COUNTERS, *data.CLAUDE_COUNTERS, *data.SNAPSHOT_COUNTERS, *RANKED_SERIES,
    "reported_tools", "session_total", "duration_ms", "total_cost_usd", "runtime_estimate",
    "calculated_estimate", "verified_charge", "unknown",
))
REPORT_KEYS = METRICS | frozenset((*data.SOURCES, *data.COVERAGE, *data.TIMELINE_FIELDS)) | frozenset("""
    agent_intervals attempt attempt_evidence attempts_and_corrections base basis cache cache_read_rates cli_version
    clock_attested closed_at code collection collected_at comparisons complete configured confirmed_review_rounds
    continuous_from_previous correction_ref counter_reasons counters counts_as_correction coverage coverage_basis
    declared_measurement delta deltas descriptive_delta diagnostics dimensions distribution documentary_occurrences
    duration_and_wait earlier effort end equivalence_key excluded execution_id expected expected_stages fabrica_version
    field from gaps generation groups head history_complete identified_attempts inventory_complete issue issues known_calls
    known_corrections known_sum later latest_observation max measurement measurements median milestone min mode model
    model_configured n name native_counters native_name native_value observations observed observed_at occurrence_id
    occurrences partial_contributors pending_stages period periods pr profile project project_id project_key queue_ms
    queue_reason rankings rate reaberta reason reasons ref repo repo_id review review_calls_by_round review_status round
    run_id runtime runtime_configured schema_version scope scope_base scope_expanded scope_total semantics sequence series
    session_id session_snapshots snapshot snapshot_id source source_profile sources spec stage stage_coverage stages start
    state technical_status time time_evidence timeline_minutes to total total_attempts total_corrections unit value wait
    wait_end wait_start whole_issue_token_basis whole_issue_tokens workflow calls
""".split())
CODEX_SESSION_PROFILE = "codex-cli-total_token_usage"
CODEX_SESSION_SEMANTICS = f"cumulative:{CODEX_SESSION_PROFILE}"
REPORT_LITERALS = {
    "basis": {"identified", "unidentified", "combined_observations"},
    "coverage_basis": {"explicit_inventory", "workflow_history"},
    "coverage": data.COVERAGE, "declared_measurement": data.COVERAGE, "measurement": data.COVERAGE,
    "effort": {"low", "medium", "high", "xhigh", "minimal", "none"},
    "scope": data.SCOPES,
    "semantics": {
        "legacy_claude_marker", "declared_window", "codex_exec_0.172.0", "codex_receipt", "claude_process",
        "claude_native", "claude_native_disjoint", "wall_clock", "observed_wait", "harness_report",
        "runtime_estimate", "calculated_estimate", "verified_charge", "unknown",
    },
    "source": {
        *data.SOURCES, *data.ADAPTERS, "artifact", "custo", "medicao-v1", "derived_legacy",
        "inventory", "occurrence", "corroborated", "configuration", "operator", "native", "receipt", "coordination",
    },
    "source_profile": {CODEX_SESSION_PROFILE, "codex-exec-0.172.0"},
    "profile": {"codex-exec-0.172.0"},
    "stage": data.STAGES, "technical_status": data.STATUSES, "review_status": data.REVIEWS,
    "unit": {"occurrence", "stage", "tokens", "ms", "s", "tools", "calls", "currency_unknown"},
    "workflow": {"regular", "shortcut", "in_progress", "unknown"},
}
REPORT_LABELS = {
    "ref": "origem", "execution_id": "execucao", "run_id": "tentativa", "session_id": "sessao",
    "generation": "geracao", "snapshot_id": "amostra", "correction_ref": "correcao",
    "repo": "projeto", "project": "projeto", "project_key": "chave-projeto", "milestone": "marco",
    "stage": "etapa", "expected_stages": "etapa", "pending_stages": "etapa",
    "model": "modelo", "model_configured": "modelo", "runtime": "runtime", "runtime_configured": "runtime",
    "name": "metrica", "series": "metrica", "native_name": "metrica", "semantics": "semantica",
    "profile": "perfil", "source_profile": "perfil",
}
REPORT_TIMES = {
    "start", "end", "closed_at", "collected_at", "observed_at", "wait_start", "wait_end",
}
REPORT_NUMBERS = {
    "value", "known_sum", "total", "min", "max", "median", "earlier", "later",
    "delta", "descriptive_delta", "rate",
}
REPORT_RUNTIME_NAMES = {"claude-code", "codex", "opencode", "antigravity"}
PUBLIC_NUMBER = re.compile(r"-?[0-9]{1,20}(?:\.[0-9]{1,10})?", re.ASCII)


class ReportProjection:
    """Publica apenas valores tipados ou rótulos opacos locais ao relatório."""

    def __init__(self):
        self.aliases = defaultdict(dict)

    def label(self, kind, key):
        aliases = self.aliases[kind]
        if key not in aliases:
            aliases[key] = f"{kind}~{len(aliases) + 1}"
        return aliases[key]

    @staticmethod
    def contextual_literal(record, path, field):
        value = record[field]
        if field in data.SOURCES and path == ("issues", "collection"):
            return data.selection(value, data.COVERAGE)
        if (field == "semantics" and path == ("issues", "occurrences", "measurements")
                and value == CODEX_SESSION_SEMANTICS and record.get("scope") == "session"
                and record.get("source") == "session_snapshot"):
            native = data.selection(record.get("native_name"), data.SNAPSHOT_COUNTERS)
            if native and data.SNAPSHOT_COUNTERS[native] == record.get("name"):
                return value
        return None

    def text(self, value, path):
        field = path[-1] if path else ""
        parent = path[-2] if len(path) > 1 else ""
        if field == "value" and parent in {"configured", "observed"}:
            identity = path[-3] if len(path) > 2 else ""
            if identity == "runtime" and value in REPORT_RUNTIME_NAMES:
                return value
            return self.label("modelo" if identity == "model" else "runtime", value)
        if field in {"runtime", "runtime_configured"} and value in REPORT_RUNTIME_NAMES:
            return value
        if field in {"code", "reason", "reasons", "queue_reason", "state"} or parent == "counter_reasons":
            return value if value in REPORT_CODES else "unattributed"
        if field == "field":
            return value if value in REPORT_KEYS else "unattributed"
        if field in {"series", "native_name", "name"}:
            if parent in {"review", "review_calls_by_round"}:
                return self.label("serie-revisao", value)
            if value in METRICS:
                return value
        if field in REPORT_TIMES and data.timestamp(value) is not None:
            return value
        if field == "period":
            try:
                data.periods_of({"periods": [value]})
            except data.InputError:
                pass
            else:
                return value
        if field in REPORT_NUMBERS and PUBLIC_NUMBER.fullmatch(value):
            return value
        if field == "unit" and re.fullmatch(r"[A-Z]{3}", value):
            return value
        kind = "source" if field == "sources" and parent == "measurements" else field
        kind = "stage" if field in {"expected_stages", "pending_stages"} else kind
        if value in REPORT_LITERALS.get(kind, ()):
            return value
        return self.label(REPORT_LABELS.get(field, "origem" if field == "sources" else "rotulo"), value)

    def apply(self, value, path=()):
        if isinstance(value, ReportReference):
            return self.label(value.kind, value.key)
        if isinstance(value, dict):
            # A projeção não copia chaves arbitrárias, inclusive dentro dos vetores.
            return {key: self.contextual_literal(value, path, key) or self.apply(value[key], (*path, key))
                    for key in sorted(value) if key in REPORT_KEYS}
        if isinstance(value, list):
            return [self.apply(item, path) for item in value]
        if isinstance(value, str):
            return self.text(value, path)
        return value


def diagnose(document):
    return ReportProjection().apply(build_report(document))


def text_value(value):
    return "não medido" if value is None else str(value)


def text_coverage(covered):
    ratio = f"{covered['complete']}/{covered['expected']}"
    return ratio if covered["inventory_complete"] else f"{ratio} (inventário mínimo)"


def text_series(measures):
    for measure in measures:
        scope = measure["scope"]
        display = f"{measure['series']} [{scope}, {measure['semantics']}, {measure['unit']}]"
        sample = measure["distribution"]
        body = (f"{display} · conhecido {text_value(measure['known_sum'])} · total {text_value(measure['total'])}"
                f" · cobertura {text_coverage(measure['coverage'])}"
                f" · parciais {measure['coverage']['partial']} · indisponíveis {measure['coverage']['unavailable']}")
        if sample["n"]:
            body += (f" · n={sample['n']}, mín {sample['min']}, mediana {sample['median']}, máx {sample['max']}")
        if measure["reasons"]:
            body += " · " + ", ".join(measure["reasons"])
        if measure["coverage"]["gaps"]:
            body += " · lacunas " + ", ".join(sorted({gap["reason"] for gap in measure["coverage"]["gaps"]}))
        yield "- " + body


def has_canonical_snapshot_semantics(occurrence):
    return occurrence["snapshot"] is not None and any(
        measure["semantics"] == CODEX_SESSION_SEMANTICS for measure in occurrence["measurements"]
    )


def render_text(report):
    lines = ["# Diagnóstico de métricas", ""]
    for selection in report["periods"]:
        if selection["period"] is not None:
            lines.append(f"- Período {selection['period']} · {selection['issues']} issues")
    if not report["issues"]:
        lines.append("Nenhuma issue no recorte.")
    for issue in report["issues"]:
        lines.extend(("", f"## {issue['project']['repo']}#{issue['issue']}", "",
                      f"- Consumo integral da issue · {text_value(issue['whole_issue_tokens'])}",
                      f"- Cobertura por etapa · {text_coverage(issue['coverage']['stages'])}"))
        counts = issue["attempts_and_corrections"]
        lines.append(f"- Tentativas identificadas {counts['identified_attempts']}"
                     f" · total {text_value(counts['total_attempts'])}"
                     f" · ocorrências documentais {counts['documentary_occurrences']}"
                     f" · correções conhecidas {text_value(counts['known_corrections'])}"
                     f" · total de correções {text_value(counts['total_corrections'])}")
        flow = issue["duration_and_wait"]
        timeline = flow["timeline_minutes"] or {}
        lines.append(f"- Espera da issue em minutos · {text_value(timeline.get('esperando_voce'))}"
                     f" · fila em ms · {text_value(flow['queue_ms'])}")
        lines.extend(text_series(issue["series"]))
        for name in issue["pending_stages"]:
            lines.append(f"- Etapa pendente · {name}")
        for occurrence in issue["occurrences"]:
            observation = occurrence["snapshot"]
            if observation:
                native = {item["native_name"]: item["value"] for item in occurrence["measurements"]
                          if item["native_name"] and item["value"] is not None}
                labels = ", ".join(f"{key}={value}" for key, value in sorted(native.items()))
                semantics = f" [{CODEX_SESSION_SEMANTICS}]" if has_canonical_snapshot_semantics(occurrence) else ""
                lines.append(f"- Observação cumulativa · {observation['observed_at'] or 'instante não informado'}"
                             f" · {labels or 'não medido'}{semantics}")
        for snapshot in issue["session_snapshots"]:
            counters = snapshot.get("native_counters") or {}
            lines.append(f"- Snapshot de sessão · {snapshot.get('observed_at') or 'instante não informado'}"
                         f" · total reportado {text_value(counters.get('total_tokens'))}"
                         f" · {snapshot.get('reason') or 'acumulado até a observação'}")
        for diagnostic in issue["diagnostics"]:
            lines.append(f"- {diagnostic['source']} · {diagnostic['code']}")
    if report["groups"]:
        lines.extend(("", "## Por etapa, runtime, modelo e recorte", ""))
        for group in report["groups"]:
            dimensions = " · ".join(f"{key}={value if value is not None else 'não informado'}"
                                    for key, value in group["dimensions"].items())
            period = f" · {group['period']}" if group["period"] else ""
            lines.append(f"### {dimensions}{period}")
            lines.append("")
            lines.extend(text_series(group["series"]))
            for rate in group["cache_read_rates"]:
                lines.append(f"- Taxa de leitura do cache [{rate['scope']}, {rate['semantics']}]"
                             f" · {text_value(rate['value'])}")
            lines.append("")
    if report["rankings"]:
        lines.extend(("## Maiores contribuições por série", ""))
        for ranking in report["rankings"]:
            label = f"{ranking['project']} · {ranking['series']} [{ranking['scope']}, {ranking['unit']}]"
            if ranking["period"]:
                label += f" · {ranking['period']}"
            lines.append(f"### {label}")
            lines.append("")
            for row in ranking["stages"]:
                lines.append(f"- {row['stage']} · conhecido {row['known_sum']}"
                             f" · cobertura {text_coverage(row['coverage'])} · n={row['n']}"
                             f" · parciais {row['partial_contributors']}")
            lines.append("")
    if report["comparisons"]:
        lines.extend(("## Comparação entre períodos", ""))
        for comparison in report["comparisons"]:
            group = " · ".join(f"{key}={value if value is not None else 'não informado'}"
                               for key, value in comparison["dimensions"].items())
            lines.append(f"- {group} · {comparison['series']} [{comparison['scope']}, {comparison['unit']}]"
                         f" · delta descritivo {text_value(comparison['descriptive_delta'])}"
                         f" · delta comparável {text_value(comparison['delta'])}"
                         + (f" · {comparison['reason']}" if comparison["reason"] else ""))
    return "\n".join(lines).rstrip() + "\n"



SUMMARY_ISSUES = 5
SUMMARY_SERIES = 5
SUMMARY_GROUPS = 3


def summary_project(label, repo_id):
    if data.integer(repo_id, 1) is not None:
        return f"{label} (repo_id={repo_id})"
    return label


def summary_candidates(report, *, duration):
    cohorts = defaultdict(list)
    dimensions = {"project", "stage"} if duration else {"project", "stage", "runtime", "model"}
    for group in report["groups"]:
        if set(group["dimensions"]) - {"project_id"} != dimensions:
            continue
        for row in group["series"]:
            selected = row["unit"] in {"ms", "s"} if duration else row["unit"] == "tokens"
            if selected:
                key = (row["series"], row["semantics"], row["scope"], row["unit"])
                cohorts[key].append((group, row))
    # Valores são ordenados apenas entre grupos da mesma série, semântica,
    # unidade e escopo. A escolha das séries prioriza totais e janelas.
    return sorted(cohorts.items(), key=lambda item: (
        not any(row["known_sum"] is not None for _, row in item[1]),
        item[0][0] not in RANKED_SERIES, item[0],
    ))


def summary_series(report, *, duration):
    cohorts = summary_candidates(report, duration=duration)
    displayed = 0
    lines = []
    for _, entries in cohorts[:SUMMARY_SERIES]:
        ordered = sorted(entries, key=lambda entry: (
            entry[1]["known_sum"] is None,
            -comparison_value(entry[1]["known_sum"]) if entry[1]["known_sum"] is not None else 0,
            stable(entry[0]["dimensions"]), entry[0]["period"] or "",
        ))
        for group, row in ordered[:SUMMARY_GROUPS]:
            dimensions = group["dimensions"]
            identity = [summary_project(dimensions["project"], dimensions.get("project_id")), dimensions["stage"]]
            if not duration:
                identity.extend(dimensions[field] or "não informado" for field in ("runtime", "model"))
            if group["period"]:
                identity.append(group["period"])
            coverage = row["coverage"]
            lines.append(
                f"- {' · '.join(identity)} · {row['series']} [{row['scope']}, {row['semantics']}, {row['unit']}]"
                f" · conhecido {text_value(row['known_sum'])} · total {text_value(row['total'])}"
                f" · cobertura {text_coverage(coverage)} · ocorrências {coverage['expected']}"
            )
            displayed += 1
    if not lines:
        lines.append("- Nenhuma série no recorte.")
    candidates = sum(len(entries) for _, entries in cohorts)
    lines.append(f"- Itens desta seção omitidos {candidates - displayed} · séries omitidas {max(0, len(cohorts) - SUMMARY_SERIES)}")
    return lines, displayed


def append_reason_counts(lines, title, counts):
    lines.extend(("", title, ""))
    if not counts:
        lines.append("- Nenhum registro.")
    for code, count in sorted(counts.items()):
        lines.append(f"- {code} · {count}")


def render_summary(report):
    issues = report["issues"]
    occurrences = sum(issue["coverage"]["occurrences"]["expected"] for issue in issues)
    tokens, shown_tokens = summary_series(report, duration=False)
    durations, shown_durations = summary_series(report, duration=True)
    lines = ["# Resumo de métricas", "",
             f"- Issues {len(issues)} · ocorrências no inventário {occurrences} · grupos {len(report['groups'])}"]
    for selection in report["periods"]:
        if selection["period"]:
            state = {True: "completa", False: "incompleta", None: "não informada"}[selection["complete"]]
            lines.append(f"- Período {selection['period']} · {selection['issues']} issues · seleção {state}")
    for issue in issues[:SUMMARY_ISSUES]:
        c = issue["coverage"]["stages"]
        project = summary_project(issue["project"]["repo"], issue["project"]["repo_id"])
        lines.append(f"- {project}#{issue['issue']} · total integral "
                     f"{text_value(issue['whole_issue_tokens'])} · cobertura por etapa {text_coverage(c)}"
                     f" · ocorrências {issue['coverage']['occurrences']['expected']}")
    lines.append(f"- Issues sem linha individual no resumo {max(0, len(issues) - SUMMARY_ISSUES)}")
    lines.extend(("", "## Principais grupos de consumo", "", *tokens,
                  "", "## Principais contribuições de duração", "", *durations))

    diagnostics = Counter(item["code"] for item in report["diagnostics"])
    gaps = Counter(gap["reason"] for issue in issues for kind in ("stages", "occurrences")
                   for gap in issue["coverage"][kind]["gaps"])
    gaps.update(gap["reason"] for issue in issues for row in issue["series"]
                for gap in row["coverage"]["gaps"])
    append_reason_counts(lines, "## Diagnósticos por código", diagnostics)
    append_reason_counts(lines, "## Registros de lacuna por motivo nas issues e séries", gaps)
    aggregate_notes = Counter(code for group in [*issues, *report["groups"]]
                              for row in group["series"] for code in row["reasons"])
    append_reason_counts(lines, "## Avisos de agregação", aggregate_notes)
    group_metrics = sum(len(group["series"]) for group in report["groups"])
    snapshots = sum(len(issue["session_snapshots"]) for issue in issues)
    lines.extend(("", "## Detalhes disponíveis", "",
                  f"- Medidas de grupo omitidas {group_metrics - shown_tokens - shown_durations}"
                  f" · comparações detalhadas {len(report['comparisons'])} · séries de sessão {snapshots}"))
    if any(has_canonical_snapshot_semantics(row) for issue in issues for row in issue["occurrences"]):
        lines.append(f"- Semântica dos snapshots Codex de sessão · {CODEX_SESSION_SEMANTICS}")
    lines.append("- Consulte a mesma coleta com `--format text` sem `--summary` para o texto detalhado"
                 " ou `--format json` para a auditoria estruturada.")
    return "\n".join(lines) + "\n"


def diagnostic_cli(argv):
    output = argv[2:]
    if len(argv) < 2 or output not in ([], ["--format", "json"], ["--format", "text"],
                                      ["--format", "text", "--summary"]):
        print("invalid_arguments", file=sys.stderr)
        return 2
    try:
        document = data.read_bundle(argv[1])
        report = diagnose(document)
    except data.InputError as error:
        code = str(error)
        print(code if code in INPUT_ERROR_CODES else "invalid_envelope", file=sys.stderr)
        return 2
    if output == ["--format", "text", "--summary"]:
        sys.stdout.write(render_summary(report))
    elif output == ["--format", "text"]:
        sys.stdout.write(render_text(report))
    else:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--diagnostic"]:
        sys.exit(diagnostic_cli(sys.argv[1:]))
    main()
