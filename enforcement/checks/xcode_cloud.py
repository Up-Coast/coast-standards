#!/usr/bin/env python3
"""The Xcode Cloud hours a team has used this month, and where it is heading.

    xcode_cloud.py hours [--month YYYY-MM] [--json]
    xcode_cloud.py record [--no-push]

Reads every Xcode Cloud build run of the team through the App Store Connect API
(``GET /v1/ciProducts``, then ``GET /v1/ciProducts/{id}/buildRuns``) and adds up the time
from each run's ``startedDate`` to its ``finishedDate``. It prints the hours per product, the
total, and the total at the month's end if the rest of the month goes like the days so far,
against the free allowance (25 hours a month with the Apple Developer Program).

The allowance is the team's, shared by every app, so the numbers are the team's too. The
time is wall-clock time per build run. App Store Connect's own usage page (Users and Access >
Xcode Cloud) is the billing figure; this one is the early warning.

``record`` turns each finished Xcode Cloud build of a commit in this repository into a run
record (runs.py; kind ``main-check``, runner ``xcode-cloud``), once per build run. That gives
Xcode Cloud's results to ``runs.py report`` (the first-try rate and the 25-hour pace) and to
the run-once rule, so a commit Xcode Cloud passed is not checked again on another machine.
Pull-request builds, builds of commits not on the default branch, and canceled or skipped
builds are left out.

Exit status of ``hours``: 0, or 3 when the month is on pace to pass the free hours, so a scheduled job can
send a notice.

The API key: an App Store Connect API key with the Developer role or higher. The builder
creates it (Users and Access > Integrations > App Store Connect API) and keeps the .p8 file
outside every repository. The script reads, in this order, the environment and then the
``xcode_cloud`` table of ``.coast-eng-standards/config.json``:

    ASC_ISSUER_ID / issuer_id   the issuer id shown above the keys
    ASC_KEY_ID    / key_id      the key's id
    ASC_KEY_FILE  / key_file    the path of the .p8 file (~ is expanded)

Signing uses the ``openssl`` command, so nothing needs installing.
"""

from __future__ import annotations

import argparse
import base64
import calendar
import datetime
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.dont_write_bytecode = True   # the project's tree stays clean: no __pycache__ beside the checks
import runs  # noqa: E402 — pace() and the allowance, beside this file

API = "https://api.appstoreconnect.apple.com"
FREE_HOURS = runs.ALLOWANCE_HOURS["xcode-cloud"]
OVER = 3


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def der_to_raw(der):
    """An ECDSA signature as openssl writes it (DER: SEQUENCE of two INTEGERs) to the 64-byte
    r||s form a JWT carries."""
    if len(der) < 8 or der[0] != 0x30:
        raise ValueError("not a DER signature")
    index = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)
    parts = []
    for _ in range(2):
        if der[index] != 0x02:
            raise ValueError("not a DER integer")
        length = der[index + 1]
        value = der[index + 2:index + 2 + length].lstrip(b"\x00")
        if len(value) > 32:
            raise ValueError("an integer longer than 32 bytes")
        parts.append(value.rjust(32, b"\x00"))
        index += 2 + length
    return parts[0] + parts[1]


def token(issuer, key_id, key_file, now=None):
    """A signed App Store Connect API token, valid for 20 minutes."""
    now = int(now or time.time())
    header = b64url(json.dumps({"alg": "ES256", "kid": key_id, "typ": "JWT"}).encode())
    payload = b64url(json.dumps({"iss": issuer, "iat": now, "exp": now + 1200, "aud": "appstoreconnect-v1"}).encode())
    signing_input = f"{header}.{payload}".encode()
    with tempfile.NamedTemporaryFile() as message:
        message.write(signing_input)
        message.flush()
        der = subprocess.run(["openssl", "dgst", "-sha256", "-sign", os.path.expanduser(key_file), message.name],
                             capture_output=True, check=True).stdout
    return f"{header}.{payload}.{b64url(der_to_raw(der))}"


def credentials(root):
    table = {}
    try:
        with open(os.path.join(root, ".coast-eng-standards", "config.json"), encoding="utf-8") as handle:
            table = json.load(handle).get("xcode_cloud") or {}
    except (OSError, ValueError):
        pass
    found = {name: os.environ.get(env) or table.get(name) or ""
             for name, env in (("issuer_id", "ASC_ISSUER_ID"), ("key_id", "ASC_KEY_ID"), ("key_file", "ASC_KEY_FILE"))}
    missing = [name for name, value in found.items() if not value]
    return found, missing


def http_get(url, bearer):
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {bearer}"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def every(get, url):
    """Every item of a paged list, following ``links.next``."""
    while url:
        page = get(url)
        yield from page.get("data") or []
        url = (page.get("links") or {}).get("next")


RUN_FIELDS = "number,startedDate,finishedDate,completionStatus,sourceCommit,isPullRequestBuild"
PASSED, FAILED = ("SUCCEEDED",), ("FAILED", "ERRORED")


def build_records(get, known_sha, already):
    """Run records for the finished, non-pull-request build runs whose commit ``known_sha``
    accepts and whose id is not in ``already``; oldest first."""
    found = []
    for product in every(get, f"{API}/v1/ciProducts?limit=200"):
        url = f"{API}/v1/ciProducts/{product['id']}/buildRuns?limit=200&fields[ciBuildRuns]={RUN_FIELDS}"
        for run in every(get, url):
            attributes = run.get("attributes") or {}
            status = attributes.get("completionStatus")
            sha = (attributes.get("sourceCommit") or {}).get("commitSha")
            started, finished = parse_time(attributes.get("startedDate")), parse_time(attributes.get("finishedDate"))
            note = f"xcode-cloud build run {run.get('id')}"
            if (attributes.get("isPullRequestBuild") or status not in PASSED + FAILED or not sha
                    or not started or not finished or note in already or not known_sha(sha)):
                continue
            found.append({"kind": "main-check", "sha": sha, "runner": "xcode-cloud",
                          "date": finished.strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "failed": ["xcode-cloud"] if status in FAILED else [],
                          "seconds": {"xcode-cloud": int((finished - started).total_seconds())}, "note": note})
    found.sort(key=lambda rec: rec["date"])
    failed_shas = set()
    for rec in found:
        rec["first_try"] = rec["sha"] not in failed_shas
        if rec["failed"]:
            failed_shas.add(rec["sha"])
    return found


def parse_time(text):
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def month_hours(get, month):
    """``{product name: hours}`` of the build runs that started in ``month`` (YYYY-MM) and finished."""
    hours = {}
    for product in every(get, f"{API}/v1/ciProducts?limit=200"):
        name = (product.get("attributes") or {}).get("name") or product.get("id")
        url = (f"{API}/v1/ciProducts/{product['id']}/buildRuns?limit=200"
               f"&fields[ciBuildRuns]={RUN_FIELDS}")
        seconds = 0.0
        for run in every(get, url):
            attributes = run.get("attributes") or {}
            started, finished = parse_time(attributes.get("startedDate")), parse_time(attributes.get("finishedDate"))
            if started and finished and started.strftime("%Y-%m") == month:
                seconds += max(0.0, (finished - started).total_seconds())
        if seconds:
            hours[name] = round(seconds / 3600, 2)
    return hours


def summary(hours, month, today):
    total = round(sum(hours.values()), 2)
    days = calendar.monthrange(today.year, today.month)[1]
    on_pace = runs.pace(total, today) if month == today.strftime("%Y-%m") else total
    return {"month": month, "products": hours, "total": total, "on_pace": on_pace,
            "free": FREE_HOURS, "over": on_pace > FREE_HOURS, "days_in_month": days}


def text(numbers):
    lines = [f"Xcode Cloud hours in {numbers['month']}: {numbers['total']:.1f} of {numbers['free']} free"]
    width = max([len(name) for name in numbers["products"]] or [0])
    lines += [f"  {name.ljust(width)}  {value:.1f}" for name, value in sorted(numbers["products"].items())]
    line = f"On pace for {numbers['on_pace']:.1f} by the month's end"
    if numbers["over"]:
        line += f": OVER the {numbers['free']} free hours. Cut what runs on each change, or buy more hours."
    lines.append(line)
    return "\n".join(lines)


def record(root, get, push=True):
    already = {rec.get("note") for rec in runs.records(root, fetch=push)}
    remote = runs.remote_name(root)
    main_tip = (runs.git_out(root, "rev-parse", "--verify", "-q",
                             f"refs/remotes/{remote}/{runs.default_branch(root, remote)}") if remote else None) \
        or runs.head_sha(root)

    def known(sha):
        """A commit of this repository that is on the default branch: work-branch builds are not main checks."""
        exists = subprocess.run(["git", "-C", root, "cat-file", "-e", f"{sha}^{{commit}}"], capture_output=True)
        return exists.returncode == 0 and (sha == main_tip or runs.is_ancestor(root, sha, main_tip))
    try:
        new = build_records(get, known, already)
    except OSError as error:
        print(f"xcode-cloud: App Store Connect did not answer ({error})", file=sys.stderr)
        return 1
    for rec in new:
        runs.record(root, rec, push=False)
    note = runs.push_records(root, runs.load_config(root)) if push and new else ""
    print(f"xcode-cloud: {len(new)} build run(s) recorded" + (f"; {note}" if note else ""))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="xcode_cloud.py", description="The team's Xcode Cloud hours this month.")
    sub = parser.add_subparsers(dest="command", required=True)
    hours_cmd = sub.add_parser("hours", help="the hours per product, the total and the month-end pace")
    hours_cmd.add_argument("--month", help="YYYY-MM; default this month")
    hours_cmd.add_argument("--json", action="store_true")
    record_cmd = sub.add_parser("record", help="add this repository's finished Xcode Cloud builds to the run records")
    record_cmd.add_argument("--no-push", action="store_true", help="keep them in the local file only")
    args = parser.parse_args(argv)
    root = runs.project_root() or os.getcwd()
    found, missing = credentials(root)
    if missing:
        print("xcode-cloud: no App Store Connect API key is set up (missing " + ", ".join(missing) + "). "
              "Set ASC_ISSUER_ID, ASC_KEY_ID and ASC_KEY_FILE, or the xcode_cloud table of .coast-eng-standards/config.json.",
              file=sys.stderr)
        return 1
    try:
        bearer = token(found["issuer_id"], found["key_id"], found["key_file"])
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"xcode-cloud: the API key could not sign a token ({error}); check key_file and that openssl is installed",
              file=sys.stderr)
        return 1
    if args.command == "record":
        return record(root, lambda url: http_get(url, bearer), push=not args.no_push)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    month = args.month or today.strftime("%Y-%m")
    try:
        hours = month_hours(lambda url: http_get(url, bearer), month)
    except OSError as error:
        print(f"xcode-cloud: App Store Connect did not answer ({error})", file=sys.stderr)
        return 1
    numbers = summary(hours, month, today)
    print(json.dumps(numbers, indent=2) if args.json else text(numbers))
    return OVER if numbers["over"] else 0


if __name__ == "__main__":
    sys.exit(main())
