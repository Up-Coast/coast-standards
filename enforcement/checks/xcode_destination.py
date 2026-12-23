#!/usr/bin/env python3
"""Which destination an Xcode project's tests run on, and one test run at a time per simulator.

    xcode_destination.py choose --platform ios|macos [--scheme NAME]
        the pre-push hook's question. Prints shell assignments the hook evals:
            xcode_destination='platform=iOS Simulator,id=<UDID>'
            xcode_destination_how=explicit|automatic|guess|mac|native
            xcode_destination_words='…'   what was chosen and why (the hook prints it)
            xcode_destination_lock=<UDID> the simulator to hold while the tests run, or empty
        An explicit choice that cannot be honoured prints FAIL lines and exits 1: the hook never
        runs the tests on another device.
    xcode_destination.py list [--scheme NAME]
        the available simulators this project can use, read from ``xcrun simctl``. Changes nothing.
    xcode_destination.py locked <UDID> -- <command…>
        runs the command while holding that simulator's lock, so two projects on one machine
        that chose the same simulator take turns. Exits with the command's status.

THE EXPLICIT CHOICE, first one set:

1. the environment variable ``<prefix>XCODE_DESTINATION`` (``COAST_STANDARDS_XCODE_DESTINATION``):
   one command, or one shell;
2. ``git config <section>.xcode-destination`` (``coast-eng-standards.xcode-destination``): this
   clone, every gate, and never a tracked file.

Its value names one simulator: ``id=<UDID>`` or a bare UDID; ``name=<device name>`` or a bare
name, with ``,OS=<version>`` when the name exists on more than one runtime. xcodebuild's own form
(``platform=iOS Simulator,name=iPhone 16,OS=18.2``) is read the same way. A UDID is one machine's,
so no tracked setting holds one: there is no key for it in the config file.

The choice must be an available simulator on an iOS runtime, on a runtime no older than the
deployment target and of a device family the app is built for when the project file says them,
and it must name exactly one device. Anything else is refused with the simulators that would work.

WITH NO CHOICE the destination is the compatible iPhone simulator with the newest runtime, then
the greatest name, then the greatest UDID: the same device on every run of one machine. A machine
with no compatible simulator runs the tests on the Mac (Designed for iPad), and says so. A macOS
project always runs on the Mac.

This file only reads ``simctl list``. It never boots, shuts down, erases or deletes a simulator.
Stdlib only; shipped into the project's checks directory with the other checks.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import check_rules  # noqa: E402
import own_checks  # noqa: E402
import xcode_graph  # noqa: E402

UDID = re.compile(r"[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}")
RUNTIME = re.compile(r"SimRuntime\.([A-Za-z]+)-([0-9-]+)$")
MAC_FOR_IOS = "platform=macOS,variant=Designed for [iPad,iPhone]"
GUESS = "platform=iOS Simulator,name=iPhone 16"
FAMILY_NAMES = {"1": "iPhone", "2": "iPad"}


class Refused(Exception):
    """An explicit choice that cannot be honoured. ``args[0]`` is the reason, in plain words."""


def variable():
    return check_rules.LAYOUT.env("XCODE_DESTINATION")


def git_key():
    return check_rules.LAYOUT["temp_prefix"].rstrip("-") + ".xcode-destination"


def explicit_choice():
    """``(value, where it was set)``, or ``(None, None)`` when nothing chose a destination."""
    value = (os.environ.get(variable()) or "").strip()
    if value:
        return value, f"the environment variable {variable()}"
    try:
        done = subprocess.run(["git", "config", "--get", git_key()], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None, None
    value = done.stdout.strip() if done.returncode == 0 else ""
    return (value, f"git config {git_key()}") if value else (None, None)


def version_of(text):
    return tuple(int(part) for part in re.split(r"[.-]", text) if part.isdigit())


def shown(version):
    return ".".join(str(part) for part in version)


def simulators():
    """Every available simulator as a dict, or None when ``simctl`` cannot be read."""
    try:
        done = subprocess.run(["xcrun", "simctl", "list", "devices", "available", "-j"], capture_output=True, text=True, timeout=120)
        table = json.loads(done.stdout)["devices"] if done.returncode == 0 else None
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return None
    if not isinstance(table, dict):
        return None
    found = []
    for runtime, entries in table.items():
        match = RUNTIME.search(runtime)
        for device in entries if isinstance(entries, list) else []:
            if not isinstance(device, dict) or not device.get("udid") or device.get("isAvailable", True) is False:
                continue
            name = str(device.get("name") or "")
            kind = str(device.get("deviceTypeIdentifier") or name)
            found.append({"name": name, "udid": str(device["udid"]), "os": match.group(1) if match else "?",
                          "booted": str(device.get("state") or "").lower() == "booted",
                          "version": version_of(match.group(2)) if match else (),
                          "family": "iPad" if "iPad" in kind else "iPhone" if "iPhone" in kind else "other"})
    return found


def described(device):
    return f"{device['name']} ({device['os']} {shown(device['version'])}, id={device['udid']})"


def requirements(scheme):
    """``(lowest runtime version the app runs on, device families it is built for)``; None for what the project does not say."""
    try:
        return xcode_graph.ios_requirements(".", scheme)
    except xcode_graph.Unreadable:
        return None, None


def incompatible(device, minimum, families):
    """Why this simulator cannot run the app's tests, or None when it can."""
    if device["os"] != "iOS":
        return f"it runs {device['os']}, and this is an iOS app"
    if minimum and device["version"] < minimum:
        return f"its runtime is iOS {shown(device['version'])}, older than the app's deployment target {shown(minimum)}"
    if families and device["family"] not in families:
        return f"it is an {device['family']}, and the app is built for {' and '.join(sorted(families))} only"
    return None


def parse_choice(text):
    """``{"id"|"name": …, "os": …}`` from the choice's text; raises Refused for a value that names no simulator."""
    fields = {}
    for part in text.split(","):
        key, mark, value = part.partition("=")
        if not mark:
            key, value = ("id" if UDID.fullmatch(part.strip()) else "name"), part
        fields[key.strip().lower()] = value.strip()
    platform = fields.pop("platform", "iOS Simulator")
    if platform.lower() != "ios simulator":
        raise Refused(f"it names the platform {platform!r}; the choice is one iOS simulator")
    unknown = sorted(set(fields) - {"id", "name", "os"})
    if unknown:
        raise Refused(f"it has the key {unknown[0]!r}; the keys are id, name and OS")
    if not fields.get("id") and not fields.get("name"):
        raise Refused("it names no simulator; give id=<UDID> or name=<device name>")
    if fields.get("id") and (fields.get("name") or fields.get("os")):
        raise Refused("it gives an id with a name or an OS; an id names one simulator alone")
    return fields


def how_to_choose(candidates):
    lines = ["Simulators this project can use:"] if candidates else ["No available simulator can run this project's tests."]
    for device in sorted(candidates, key=lambda each: (each["version"], each["name"], each["udid"]), reverse=True):
        lines.append(f"  {described(device)}")
    lines.append(f"Choose one for one command: {variable()}='id=<UDID>' <command>   or for this clone: "
                 f"git config --local {git_key()} 'name=<device name>,OS=<version>'")
    lines.append(f"For the automatic choice, unset {variable()} and run: git config --unset {git_key()}")
    return lines


def resolve(fields, devices, minimum, families):
    """The one simulator the choice names; raises Refused with the reason otherwise."""
    usable = [device for device in devices if incompatible(device, minimum, families) is None]
    if fields.get("id"):
        named = [device for device in devices if device["udid"].lower() == fields["id"].lower()]
        if not named:
            raise Refused(f"no available simulator has the id {fields['id']}")
    else:
        named = [device for device in devices if device["name"].casefold() == fields["name"].casefold()]
        if not named:
            raise Refused(f"no available simulator is named {fields['name']!r}")
        if fields.get("os"):
            wanted = version_of(fields["os"])
            named = [device for device in named if device["version"][:len(wanted)] == wanted]
            if not named:
                raise Refused(f"no available simulator named {fields['name']!r} runs OS {fields['os']}")
    fitting = [device for device in named if device in usable]
    if not fitting:
        raise Refused(f"{described(named[0])} cannot run this project's tests: {incompatible(named[0], minimum, families)}")
    if len(fitting) > 1:
        options = "; ".join(f"id={device['udid']} ({device['os']} {shown(device['version'])})" for device in
                            sorted(fitting, key=lambda each: (each["version"], each["udid"]), reverse=True))
        raise Refused(f"{len(fitting)} available simulators are named {fields['name']!r}, so the name is ambiguous: {options}. "
                      "Name one by its id, or add ,OS=<version>")
    return fitting[0]


class Choice:
    def __init__(self, destination, how, words, lock=""):
        self.destination, self.how, self.words, self.lock = destination, how, words, lock

    def to_sh(self):
        return "\n".join([f"xcode_destination={shlex.quote(self.destination)}", f"xcode_destination_how={self.how}",
                          f"xcode_destination_words={shlex.quote(self.words)}",
                          f"xcode_destination_lock={shlex.quote(self.lock)}"]) + "\n"


def choose(platform, scheme):
    """The Choice for this run; raises Refused (with ``.args[1]``, the simulators that would work) for a bad explicit one."""
    value, where = explicit_choice()
    if platform == "macos":
        note = f" ({where} is set to {value!r} and is not used: a macOS project's tests run on this Mac)" if value else ""
        return Choice("platform=macOS", "native", "this Mac" + note)
    devices = simulators()
    minimum, families = requirements(scheme)
    unread = [] if minimum else ["the deployment target was not read from the project, so the runtime's version is xcodebuild's to judge"]
    if value:
        if devices is None:
            raise Refused(f"{where} chooses {value!r}, and the simulator list could not be read (xcrun simctl list devices available -j)", [])
        usable = [device for device in devices if incompatible(device, minimum, families) is None]
        try:
            device = resolve(parse_choice(value), devices, minimum, families)
        except Refused as error:
            raise Refused(f"{where} chooses {value!r}: {error.args[0]}", usable) from error
        return Choice(f"platform=iOS Simulator,id={device['udid']}", "explicit",
                      "; ".join([f"{described(device)}, chosen by {where}"] + unread), device["udid"])
    if devices is None:
        return Choice(GUESS, "guess", "the simulator list could not be read, so xcodebuild is asked for an iPhone 16 by name")
    wanted = families or {"iPhone"}
    usable = [device for device in devices if incompatible(device, minimum, wanted) is None]
    if not usable:
        why = "no available simulator can run this project's tests"
        return Choice(MAC_FOR_IOS, "mac", f"{why}, so they run on the Mac (Designed for iPad). Install an iOS runtime "
                      f"{'at or above ' + shown(minimum) if minimum else 'for the app'} to test on a simulator")
    device = max(usable, key=lambda each: (each["version"], each["name"], each["udid"]))
    words = (f"{described(device)}, chosen automatically (the newest compatible runtime, then the name). "
             f"To choose another: {variable()} or git config {git_key()}")
    if device["booted"]:
        # Nothing here can tell who booted it. The run does not shut it down; the line lets the reader decide.
        words += ". It is already booted: if another session is using it, choose another simulator for this one"
    return Choice(f"platform=iOS Simulator,id={device['udid']}", "automatic", "; ".join([words] + unread), device["udid"])


def lock_path(udid):
    return os.path.join(tempfile.gettempdir(), check_rules.LAYOUT["temp_prefix"] + "simulator-" + re.sub(r"[^0-9A-Za-z-]", "_", udid) + ".lock")


def locked(udid, command):
    """Run the command while holding the simulator's lock. A lock whose holder died is broken, as the
    machine lock's is; a living holder is waited for, since a test run has no time limit."""
    path = lock_path(udid)

    def waiting(pid):
        print(f"tests: waiting for the simulator {udid}: another test run on this machine (pid {pid}) is using it", flush=True)

    child = None

    def stop(signum, _frame):
        if child is not None and child.poll() is None:
            child.send_signal(signum)
        else:
            own_checks.release_lock(path)
            os._exit(128 + signum)

    for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, stop)
    own_checks.take_lock(path, float("inf"), waiting=waiting)
    try:
        child = subprocess.Popen(command)
        return child.wait()
    except OSError as error:
        print(f"FAIL tests {command[0]}:0:not-started: {error}", file=sys.stderr)
        return 127
    finally:
        own_checks.release_lock(path)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="xcode_destination.py", description="Which destination an Xcode project's tests run on.")
    sub = parser.add_subparsers(dest="command", required=True)
    chooser = sub.add_parser("choose")
    chooser.add_argument("--platform", default=check_rules.LAYOUT.env_value("PLATFORM") or "ios")
    chooser.add_argument("--scheme")
    sub.add_parser("list").add_argument("--scheme")
    holder = sub.add_parser("locked")
    holder.add_argument("udid")
    holder.add_argument("run", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command == "locked":
        command = args.run[1:] if args.run[:1] == ["--"] else args.run
        if not command:
            parser.error("locked needs a command after --")
        return locked(args.udid, command)
    if args.command == "list":
        devices = simulators()
        if devices is None:
            print("xcode-destination: the simulator list could not be read (xcrun simctl list devices available -j)")
            return 1
        minimum, families = requirements(args.scheme)
        print("\n".join(how_to_choose([device for device in devices if incompatible(device, minimum, families) is None])))
        for device in devices:
            why = incompatible(device, minimum, families)
            if why:
                print(f"  not usable: {described(device)}: {why}")
        return 0
    try:
        sys.stdout.write(choose(args.platform, args.scheme).to_sh())
    except Refused as error:
        print(f"FAIL tests xcode-destination:0:not-usable: {error.args[0]}. The tests did not run on any other device.", file=sys.stderr)
        print("\n".join(how_to_choose(error.args[1] if len(error.args) > 1 else [])), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
