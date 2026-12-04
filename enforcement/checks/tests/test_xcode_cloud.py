"""The Xcode Cloud hours report: token signing, paging, the month's hours and the pace."""

import base64
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import xcode_cloud  # noqa: E402

API = xcode_cloud.API


def fake_api(pages):
    return lambda url: pages[url]


class HoursTests(unittest.TestCase):
    PAGES = {
        f"{API}/v1/ciProducts?limit=200": {
            "data": [{"id": "p1", "attributes": {"name": "App One"}}, {"id": "p2", "attributes": {"name": "App Two"}}]},
        f"{API}/v1/ciProducts/p1/buildRuns?limit=200&fields[ciBuildRuns]=" + xcode_cloud.RUN_FIELDS: {
            "data": [{"attributes": {"startedDate": "2026-11-02T10:00:00Z", "finishedDate": "2026-11-02T10:30:00Z"}},
                     {"attributes": {"startedDate": "2026-10-31T23:00:00Z", "finishedDate": "2026-11-01T01:00:00Z"}}],
            "links": {"next": "page2"}},
        "page2": {"data": [{"attributes": {"startedDate": "2026-11-03T10:00:00Z", "finishedDate": "2026-11-03T11:00:00Z"}},
                           {"attributes": {"startedDate": "2026-11-04T10:00:00Z", "finishedDate": None}}]},
        f"{API}/v1/ciProducts/p2/buildRuns?limit=200&fields[ciBuildRuns]=" + xcode_cloud.RUN_FIELDS: {"data": []},
    }

    def test_hours_add_up_the_finished_runs_that_started_in_the_month_across_pages(self):
        hours = xcode_cloud.month_hours(fake_api(self.PAGES), "2026-11")
        self.assertEqual(hours, {"App One": 1.5}, "October's run and the unfinished run do not count; App Two ran nothing")

    def test_the_pace_warns_before_the_free_hours_run_out(self):
        numbers = xcode_cloud.summary({"App One": 9.0}, "2026-11", datetime.date(2026, 11, 10))
        self.assertEqual((numbers["on_pace"], numbers["over"]), (27.0, True))
        self.assertIn("OVER the 25 free hours", xcode_cloud.text(numbers))
        calm = xcode_cloud.summary({"App One": 3.0}, "2026-11", datetime.date(2026, 11, 10))
        self.assertFalse(calm["over"])
        self.assertNotIn("OVER", xcode_cloud.text(calm))

    def test_a_past_month_is_its_total_not_a_projection(self):
        numbers = xcode_cloud.summary({"App One": 20.0}, "2026-10", datetime.date(2026, 11, 10))
        self.assertEqual(numbers["on_pace"], 20.0)


class RecordTests(unittest.TestCase):
    def test_finished_branch_builds_of_known_commits_become_records_once_each(self):
        def run(ident, sha, status, start, end, pull=False):
            return {"id": ident, "attributes": {"startedDate": start, "finishedDate": end, "completionStatus": status,
                                                "isPullRequestBuild": pull, "sourceCommit": {"commitSha": sha}}}
        pages = {
            f"{API}/v1/ciProducts?limit=200": {"data": [{"id": "p1"}]},
            f"{API}/v1/ciProducts/p1/buildRuns?limit=200&fields[ciBuildRuns]=" + xcode_cloud.RUN_FIELDS: {"data": [
                run("r1", "aaa", "FAILED", "2026-11-02T10:00:00Z", "2026-11-02T10:20:00Z"),
                run("r2", "aaa", "SUCCEEDED", "2026-11-02T11:00:00Z", "2026-11-02T11:10:00Z"),
                run("r3", "bbb", "SUCCEEDED", "2026-11-03T11:00:00Z", "2026-11-03T11:05:00Z"),
                run("r4", "ccc", "SUCCEEDED", "2026-11-03T12:00:00Z", "2026-11-03T12:05:00Z", pull=True),
                run("r5", "zzz", "SUCCEEDED", "2026-11-03T12:00:00Z", "2026-11-03T12:05:00Z"),
                run("r6", "bbb", "CANCELED", "2026-11-03T13:00:00Z", "2026-11-03T13:01:00Z"),
                run("r7", "ddd", "SUCCEEDED", "2026-11-04T13:00:00Z", "2026-11-04T13:01:00Z"),
            ]}}
        records = xcode_cloud.build_records(fake_api(pages), lambda sha: sha != "zzz", {"xcode-cloud build run r7"})
        self.assertEqual([(r["sha"], r["failed"], r["first_try"], r["seconds"]) for r in records], [
            ("aaa", ["xcode-cloud"], True, {"xcode-cloud": 1200}),
            ("aaa", [], False, {"xcode-cloud": 600}),
            ("bbb", [], True, {"xcode-cloud": 300})])
        self.assertTrue(all(r["runner"] == "xcode-cloud" and r["kind"] == "main-check" for r in records))


class TokenTests(unittest.TestCase):
    def test_der_to_raw_pads_and_strips_to_32_byte_halves(self):
        r, s = b"\x00" + b"\x81" * 32, b"\x01" * 31
        der = bytes([0x30, 4 + len(r) + len(s), 0x02, len(r)]) + r + bytes([0x02, len(s)]) + s
        raw = xcode_cloud.der_to_raw(der)
        self.assertEqual(raw, b"\x81" * 32 + b"\x00" + b"\x01" * 31)

    @unittest.skipUnless(shutil.which("openssl"), "openssl is not installed")
    def test_the_token_carries_the_key_id_and_a_signature_the_public_key_verifies(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        key = os.path.join(folder, "key.p8")
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", key],
                       check=True, capture_output=True)
        jwt = xcode_cloud.token("issuer", "KEY123", key, now=1_000_000)
        header, payload, signature = jwt.split(".")
        pad = lambda part: base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))  # noqa: E731
        self.assertEqual(json.loads(pad(header))["kid"], "KEY123")
        self.assertEqual(json.loads(pad(payload)), {"iss": "issuer", "iat": 1_000_000, "exp": 1_001_200,
                                                    "aud": "appstoreconnect-v1"})
        raw = pad(signature)
        self.assertEqual(len(raw), 64)
        # Back to DER, then openssl checks it against the public key.
        def der_int(value):
            value = value.lstrip(b"\x00") or b"\x00"
            if value[0] & 0x80:
                value = b"\x00" + value
            return bytes([0x02, len(value)]) + value
        body = der_int(raw[:32]) + der_int(raw[32:])
        der = bytes([0x30, len(body)]) + body
        public = os.path.join(folder, "pub.pem")
        subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", public], check=True, capture_output=True)
        for name, data in (("msg", f"{header}.{payload}".encode()), ("sig", der)):
            with open(os.path.join(folder, name), "wb") as handle:
                handle.write(data)
        verified = subprocess.run(["openssl", "dgst", "-sha256", "-verify", public, "-signature",
                                   os.path.join(folder, "sig"), os.path.join(folder, "msg")], capture_output=True)
        self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)


if __name__ == "__main__":
    unittest.main()
