"""Evidências determinísticas de SPEC-253, agrupadas por critério."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "skills" / "metricas"))
import diagnostic_input as source
import costs


def row(**fields):
    return {"project": {"repo": "example/fabrica", "repo_id": 25}, "issue": 253, **fields}


def bundle(*issues, **fields):
    return {"schema_version": 1, "issues": list(issues), **fields}


def decode(value):
    return source.decode_bundle(json.dumps(value).encode())


def from_input(issue):
    return next(source.input_issues(decode(bundle(issue))))


def artifact(kind, payload, ref="fixture", **link):
    return {"kind": kind, "payload": payload, "ref": ref, "link": link}


def codex_usage(**kwargs):
    fields = dict(zip(source.CODEX_COUNTERS, (5, 8, 1, 7, 10)))
    files = {key: {"sha256": "a"*64, "bytes": 20}
             for key in ("observation.json", "stdout.jsonl", "stderr.log")}
    usage = {
        "version": 1, "runtime": "codex", "run_id": "b"*32, "stage": "triagem", "issue": 253,
        "duration_ms": 1600, "model": {"configured": None, "observed": None},
        "source": {"profile": "codex-exec-0.172.0", "cli_version": None, "event": "turn.completed",
                   "scope": "primary_thread_snapshot", "line": 4, "artifacts": files},
        "measurement": "complete", "tokens": fields,
        "field_state": dict.fromkeys(fields, "reported"),
        "counter_coverage": dict.fromkeys(fields, "complete"),
        "reasons": [], "turns": {"started": 1, "completed": 1, "accepted_snapshots": 1},
    }
    return {**usage, **kwargs}


class Inputs(unittest.TestCase):
    def reject(self, payload, code):
        with self.assertRaisesRegex(source.InputError, "^" + code + "$"):
            source.decode_bundle(payload)

    def test_ca12_structural_errors_and_closed_diagnostics(self):
        for payload, code in (
            (b'{"secret":1,"secr\\u0065t":2}', "duplicate_key"),
            (b'{"secret":NaN}', "nonfinite_number"),
            (b'{"secret":Infinity}', "nonfinite_number"),
            (b'{"secret":-Infinity}', "nonfinite_number"),
            (b'{"secret":"\\ud800"}', "invalid_json"),
            (b'{"secret":"\xff"}', "invalid_utf8"),
            (b'{"secret":}', "invalid_json"),
            (b'{"secret":' + b'1'*65 + b'}', "input_number_length"),
            (b'{"schema_version":true,"issues":[]}', "invalid_envelope"),
        ):
            with self.subTest(code=code):
                self.reject(payload, code)

    def test_ca12_limits_inclusive(self):
        minimal = b'{"schema_version":1,"issues":[]}'
        padded = minimal + b' ' * (source.MAX_BYTES - len(minimal))
        self.assertEqual(source.decode_bundle(padded)["issues"], [])
        self.reject(padded + b' ', "input_bytes")
        for count, key, code, good, bad in (
            (3, "MAX_DEPTH", "input_depth", b'{"schema_version":1,"issues":[],"x":[[]]}',
             b'{"schema_version":1,"issues":[],"x":[[[]]]}'),
            (7, "MAX_ELEMENTS", "input_elements", b'{"schema_version":1,"issues":[],"x":0}',
             b'{"schema_version":1,"issues":[],"x":[0]}'),
        ):
            with self.subTest(key=key), patch.object(source, key, count):
                source.decode_bundle(good)
                self.reject(bad, code)

    def test_ca12_counts_and_decoded_text(self):
        comment = {"body": "á"*65536}
        artifact_ = artifact("sample", {})
        self.assertEqual(len(from_input(row(issue_comments=[comment])).observations), 0)
        self.reject(json.dumps(bundle(row(issue_comments=[{"body": comment["body"]+"á"}]))).encode(), "input_text")
        self.reject(json.dumps(bundle(row(artifacts=[{"ref":"ã"*257}]))).encode(), "input_text")
        for key, good, bad in (
            ("MAX_ISSUES", bundle(row()), bundle(row(), row())),
            ("MAX_ISSUE_COMMENTS", bundle(row(issue_comments=[[{}]])), bundle(row(issue_comments=[[{}], [{}]]))),
            ("MAX_COMMENTS", bundle(row(issue_comments=[{}])), bundle(row(issue_comments=[{}]), row(pr_comments=[{}]))),
            ("MAX_ISSUE_ARTIFACTS", bundle(row(artifacts=[artifact_])), bundle(row(artifacts=[artifact_]*2))),
            ("MAX_ARTIFACTS", bundle(row(artifacts=[artifact_])), bundle(row(artifacts=[artifact_]), row(artifacts=[artifact_]))),
        ):
            with self.subTest(key=key), patch.object(source, key, 1):
                decode(good)
                self.reject(json.dumps(bad).encode(), "input_count")

    def test_ca3_and_ca4_source_semantics_and_identity(self):
        issue = from_input(row(artifacts=[artifact("usage_record_v1", codex_usage(), model={
            "configured": {"value":"configured-id","source":"configuration"},
        })]))
        obs, = issue.observations
        measures = {m.name:m for m in obs.measures}
        self.assertEqual((measures["input"].value, measures["cached_input"].value), (5, 8))
        self.assertEqual((measures["reasoning"].value, measures["output"].value), (10, 7))
        self.assertIsNone(measures["reported_total"].value)
        self.assertEqual(obs.model["configured"]["value"], "configured-id")
        self.assertIsNone(obs.model["observed"]["value"])

    def test_ca3_usage_record_partial_counter_and_zero(self):
        payload = codex_usage(measurement="partial", reasons=["ambiguous_zero"])
        payload["tokens"]["input_tokens"] = 0
        payload["tokens"]["cached_input_tokens"] = None
        payload["field_state"]["cached_input_tokens"] = "ambiguous_default"
        payload["counter_coverage"]["cached_input_tokens"] = "unavailable"
        issue = from_input(row(artifacts=[artifact("usage_record_v1", payload)]))
        measures = {m.name:m for m in issue.observations[0].measures}
        self.assertEqual((measures["input"].value, measures["input"].coverage), (0, "complete"))
        self.assertEqual((measures["cached_input"].value, measures["cached_input"].state),
                         (None, "ambiguous_default"))
        payload["tokens"]["input_tokens"] = True
        issue = from_input(row(artifacts=[artifact("usage_record_v1", payload)]))
        self.assertFalse(issue.observations)
        self.assertEqual(issue.diagnostics[0]["code"], "invalid_usage_record")

    def test_ca12_optional_artifact_rejects_secret_paths_and_invalid_metric(self):
        issue = from_input(row(artifacts=[
            artifact("review_stats", {}, ref="https://secret.example/token"),
            artifact("claude_measurement", {"usage":{"input_tokens":True, "output_tokens":2}},
                     stage="spec", scope="process", occurrence_id="spec1", location="/private/token"),
        ]))
        obs, = issue.observations
        self.assertEqual([(m.value, m.state) for m in obs.measures if m.name == "input"], [(None, "invalid")])
        self.assertNotIn("secret", repr(issue.diagnostics))
        self.assertNotIn("/private", repr(issue.diagnostics))


def issue_report(record):
    issue = from_input(record)
    return costs.report_issue(issue, costs.find_run_conflicts([issue]))[0]


def series(report, name, scope=None):
    return next(value for value in report["series"] if value["series"] == name
                and (scope is None or value["scope"] == scope))


def measured_stage(n, stage, value, **link):
    return artifact("claude_measurement", {
        "usage": {"input_tokens":2, "cache_read_input_tokens":0, "cache_creation_input_tokens":0,
                  "output_tokens":3, "total_tokens":value},
        "coverage": "complete", "model":"claude-fixture",
    }, ref=f"source-{n}", occurrence_id=f"expected-{n}", stage=stage, scope="stage_window",
       disjoint_group="fixture-attempts", disjoint_id=f"part-{n}", **link)


def full_inventory(count=3):
    stages = ("triagem", "spec", "implementar", "revisar", "verificar")
    expected = [{"id": f"expected-{i}", "stage": stage} for i, stage in enumerate(stages)]
    artifacts = [measured_stage(i, stage, (i + 1)*10) for i, stage in enumerate(stages[:count])]
    return row(coverage_basis="explicit_inventory", inventory_complete=True,
               expected_occurrences=expected, artifacts=artifacts, collection={"selection":"complete"})


class Aggregation(unittest.TestCase):
    def test_ca1_known_sum_and_closed_inventory(self):
        report = issue_report(full_inventory())
        total = series(report, "reported_total")
        self.assertEqual(total["known_sum"], 60)
        self.assertIsNone(total["total"])
        self.assertEqual((total["stage_coverage"]["complete"], total["stage_coverage"]["expected"]), (3, 5))
        self.assertEqual(total["coverage"]["unavailable"], 2)
        self.assertEqual(series(issue_report(full_inventory(5)), "reported_total")["total"], 150)
        self.assertIsNone(series(issue_report(full_inventory(0)), "legacy_token_sum")["known_sum"])
        live = issue_report(row(workflow="in_progress", active_stage="triagem"))
        self.assertEqual(live["pending_stages"], ["spec","implementar","revisar"])
        self.assertIsNone(series(live, "legacy_token_sum")["coverage"]["rate"])

    def test_ca6_duplicate_and_conflict(self):
        item = artifact("usage_record_v1", codex_usage())
        duplicate = issue_report(row(artifacts=[item,item]))
        self.assertEqual(series(duplicate, "input")["known_sum"], 5)
        self.assertEqual(duplicate["attempts_and_corrections"]["identified_attempts"], 1)
        other = codex_usage()
        other["tokens"]["input_tokens"] = 123
        conflict = issue_report(row(artifacts=[item, artifact("usage_record_v1", other, ref="other")]))
        self.assertIsNone(series(conflict, "input")["known_sum"])
        self.assertEqual(series(conflict,"output")["known_sum"], 7)
        self.assertIn("conflicting_measurement", [d["code"] for d in conflict["diagnostics"]])

    def test_ca6_overlap_and_multiple_attempts(self):
        record = full_inventory(2)
        for item in record["artifacts"]:
            item["link"].pop("disjoint_id")
        total = series(issue_report(record), "reported_total")
        self.assertIsNone(total["known_sum"])
        self.assertIn("uncertain_overlap", total["reasons"])
        self.assertEqual(total["coverage"]["complete"], 2)
        self.assertEqual(total["distribution"]["n"], 2)

    def test_ca5_timeline_only_cannot_define_queue(self):
        record = row(timeline_metrics={"com_o_agente":9,"esperando_voce":3},
                     collection={"timeline":"complete"}, workflow="in_progress",active_stage="spec")
        result = issue_report(record)["duration_and_wait"]
        self.assertEqual(result["timeline_minutes"]["esperando_voce"], 3)
        self.assertIsNone(result["queue_ms"])

    def test_ca7_historical_review_usage(self):
        payload = json.loads(Path(__file__).with_name("historico-134.json").read_bytes())
        report = issue_report(payload["issues"][0])
        subtotal = series(report, "subagent_tokens")
        self.assertEqual(subtotal["known_sum"], 577667)
        self.assertEqual(subtotal["partial_contributors"], 4)
        self.assertIsNone(report["whole_issue_tokens"])
        self.assertIsNone(series(report, "session_total")["total"])

    def test_ca7_and_ca16_review_attempts_and_correction_are_distinct(self):
        def attempt(n, round_, correction, correction_ref, status="valido"):
            return artifact("review_stats", {"chamadas_julgador":2}, ref=f"review-{round_}-{n}",
                            scope="review_judge", series="fixture", round=round_, attempt=n,
                            review_status=status, history_complete=True,
                            counts_as_correction=correction, correction_ref=correction_ref)
        projected = issue_report(row(artifacts=[
            attempt(1,1,False,"initial"),
            attempt(1,2,True,"first","julgamento-invalido"),
            attempt(2,2,True,"first"),
            attempt(1,3,False,"only-ci"),
        ]))
        facts = projected["attempts_and_corrections"]
        self.assertEqual(facts["identified_attempts"], 4)
        self.assertEqual(facts["confirmed_review_rounds"], 3)
        self.assertEqual(facts["known_corrections"], 1)
        self.assertEqual(facts["review_calls_by_round"][1]["known_calls"], 2)
        self.assertIsNone(facts["total_corrections"])
        self.assertIsNone(issue_report(row())["attempts_and_corrections"]["known_corrections"])

    def test_ca8_cost_types_and_overflow(self):
        def evidence(kind, amount, n, currency="USD"):
            return artifact("cost_evidence", {"kind":kind,"amount":amount,"currency":currency,
                "evidence":"fixture-invoice","coverage":"complete","table_date":"2026-01-01",
                "table_version":"v1"}, ref=f"cost-{n}", stage="spec", scope="process",
                occurrence_id=f"cost-{n}", disjoint_group="costs", disjoint_id=f"cost-{n}")
        report = issue_report(row(artifacts=[
            evidence("runtime_estimate","999999999999.999999999",1),
            evidence("runtime_estimate","0.000000001",2),
            evidence("calculated_estimate","1.2",3),
            evidence("verified_charge","3",4,"BRL"),
            evidence("unknown",None,5),
        ]))
        self.assertEqual(series(report,"calculated_estimate")["known_sum"], "1.2")
        self.assertEqual(series(report,"verified_charge")["unit"],"BRL")
        self.assertIsNone(series(report,"unknown")["known_sum"])
        dollar = series(report,"runtime_estimate")
        self.assertIsNone(dollar["known_sum"])
        self.assertEqual(dollar["coverage"]["complete"], 2)
        self.assertEqual(dollar["reasons"], ["aggregate_out_of_range"])

    def test_ca12_aggregate_integer_overflow(self):
        record = full_inventory(2)
        for value, item in zip((source.MAX_INTEGER, 1), record["artifacts"]):
            item["payload"]["usage"]["total_tokens"] = value
        measure = series(issue_report(record),"reported_total")
        self.assertIsNone(measure["known_sum"])
        self.assertEqual(measure["reasons"], ["aggregate_out_of_range"])

    def test_ca14_historical_snapshots_not_summed_or_attributed(self):
        payload = json.loads(Path(__file__).with_name("historico-253.json").read_bytes())
        report = issue_report(payload["issues"][0])
        rows = {row["stage"]: row for row in report["occurrences"] if row["stage"]}
        self.assertIsNone(report["whole_issue_tokens"])
        for stage, duration in (("triagem",117000),("spec",379000)):
            measured = {measure["name"]:measure["value"] for measure in rows[stage]["measurements"]}
            self.assertEqual(measured["legacy_window"], duration)
            self.assertIsNone(measured["legacy_token_sum"])
        snapshot, = report["session_snapshots"]
        self.assertEqual(snapshot["native_counters"]["total_tokens"], 3919126)
        self.assertIsNone(snapshot["native_counters"]["input_tokens"])
        self.assertEqual(snapshot["deltas"][0]["reason"], "unproven_continuity")
        self.assertFalse(any(snapshot["deltas"][0]["counters"].values()))
        self.assertIsNone(snapshot["scope_total"])
        observed = {m["native_name"]:m["value"] for row in report["occurrences"]
                    if row["snapshot"] and row["snapshot"]["sequence"] == 1 for m in row["measurements"]}
        self.assertEqual(observed["total_tokens"],1536929)
        self.assertEqual(observed["cached_input_tokens"],1409024)
        self.assertEqual(observed["reasoning_output_tokens"],1787)

    def test_ca14_proven_delta_reset_foreign_and_unordered_snapshots(self):
        def reading(seq, n, session="S", clock=True, generation="G"):
            return artifact("session_snapshot", {"source_profile":"fixture", "session_id":session,
                "generation":generation, "snapshot_id":f"s{seq}", "sequence":seq,
                "observed_at":f"2026-11-29T18:00:0{seq or 1}Z", "clock_attested":clock,
                "continuous_from_previous":True,"tokens":{"total_tokens":n}}, ref=f"{session}-{seq}")
        first, second, third = reading(1,100), reading(2,150), reading(3,10)
        report = issue_report(row(artifacts=[second,first,second,third,reading(1,70,"T")]))
        session = next(item for item in report["session_snapshots"] if item.get("session_id") == "S")
        self.assertEqual(len(session["observations"]), 3)
        self.assertEqual(session["deltas"][0]["counters"]["reported_total"], 50)
        self.assertIsNone(session["deltas"][1]["counters"]["reported_total"])
        self.assertEqual(session["deltas"][1]["reason"], "counter_reset")
        combined = next(item for item in report["session_snapshots"] if item["basis"] == "combined_observations")
        self.assertEqual(combined["reason"], "uncertain_overlap")
        no_order = [reading(None,100,clock=False), reading(None,130,clock=False)]
        no_order[0]["payload"]["snapshot_id"] = "other"
        reported, = issue_report(row(artifacts=no_order))["session_snapshots"]
        self.assertEqual(reported["reason"], "unproven_snapshot_order")
        unidentified, = issue_report(row(artifacts=[reading(1,100,session=None)]))["session_snapshots"]
        self.assertEqual(unidentified["reason"], "missing_session_identity")


if __name__ == "__main__":
    unittest.main()
