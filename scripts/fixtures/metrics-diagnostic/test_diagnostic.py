"""Evidências determinísticas de SPEC-253, agrupadas por critério."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "skills" / "metricas"))
import diagnostic_input as source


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


if __name__ == "__main__":
    unittest.main()
