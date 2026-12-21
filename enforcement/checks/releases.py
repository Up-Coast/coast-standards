#!/usr/bin/env python3
"""Where the published versions of the standards come from — the one reader, used by adopt.py
(``--release``) and by self_update.py (the update at the start of a session).

Every merge to the standards' ``main`` is a release (CHECKS-VERSION is raised on each one), so
the newest version is the number in ``CHECKS-VERSION`` on ``main``. A version's files are its
tag's tarball (``v<version>``); when the tag is not there yet, the tarball of ``main`` is taken
if, and only if, its CHECKS-VERSION says that same version. A tarball is fetched once into the
cache (``<cache>/<version>/``) and found there afterwards.

The URLs may be overridden (``file://`` in the tests, a mirror on a locked-down network):
``COAST_STANDARDS_RELEASES`` (the tag tarballs' base), ``COAST_STANDARDS_MAIN_ARCHIVE`` (the
tarball of main), ``COAST_STANDARDS_VERSION_URL`` (main's CHECKS-VERSION) and
``COAST_STANDARDS_CACHE`` (the cache folder).

Stdlib only; shipped into the project's checks directory.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time

RELEASES_REPO = "Up-Coast/coast-engineering-standards"
RELEASES_BASE = os.environ.get("COAST_STANDARDS_RELEASES", f"https://github.com/{RELEASES_REPO}/archive/refs/tags/")
MAIN_ARCHIVE = os.environ.get("COAST_STANDARDS_MAIN_ARCHIVE",
                              f"https://github.com/{RELEASES_REPO}/archive/refs/heads/main.tar.gz")
VERSION_URL = os.environ.get("COAST_STANDARDS_VERSION_URL",
                             f"https://raw.githubusercontent.com/{RELEASES_REPO}/main/CHECKS-VERSION")
CACHE_DIR = os.environ.get("COAST_STANDARDS_CACHE") or os.path.join(
    os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "coast-standards")
# How long one answer to "what is the newest version" is reused, so a burst of sessions asks once.
NEWEST_TTL_SECONDS = 300
NEWEST_FILE = "newest.json"
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class ReleaseError(RuntimeError):
    """A version could not be read or fetched; the message is the sentence."""


def parse(version):
    """``(major, minor, patch)`` of ``1.2.3`` or ``1.2.3+<commit>``; None for anything else."""
    match = SEMVER.match((version or "").strip().split("+", 1)[0])
    return tuple(int(part) for part in match.groups()) if match else None


def is_newer(candidate, installed):
    """True when ``candidate`` is a higher version than ``installed`` (an unreadable one is never newer)."""
    new, old = parse(candidate), parse(installed)
    return bool(new) and (old is None or new > old)


def _open(url, timeout):
    import urllib.request
    return urllib.request.urlopen(url, timeout=timeout)


def newest_version(timeout=15, now=None):
    """The number in CHECKS-VERSION on the standards' main, reused for NEWEST_TTL_SECONDS."""
    now = time.time() if now is None else now
    cached = os.path.join(CACHE_DIR, NEWEST_FILE)
    try:
        with open(cached, encoding="utf-8") as handle:
            seen = json.load(handle)
        if now - float(seen.get("checked_at", 0)) < NEWEST_TTL_SECONDS and parse(seen.get("version")):
            return seen["version"]
    except (OSError, ValueError, TypeError):
        pass
    try:
        with _open(VERSION_URL, timeout) as response:
            version = response.read().decode("utf-8").strip()
    except OSError as error:
        raise ReleaseError(f"could not read the newest version from {VERSION_URL}: {error}")
    if not parse(version):
        raise ReleaseError(f"{VERSION_URL} does not hold a version (it says {version[:40]!r})")
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(cached, "w", encoding="utf-8") as handle:
            json.dump({"checked_at": now, "version": version}, handle)
    except OSError:
        pass   # the cache is a saving, not a need
    return version


def _download(url, archive, timeout):
    with _open(url, timeout) as response, open(archive, "wb") as handle:
        shutil.copyfileobj(response, handle)


def fetch_release(version, timeout=120):
    """The directory holding ``version`` of the standards: the cached copy, else its tag's tarball,
    else main's tarball when main is that version. Raises ReleaseError with the reason."""
    import tarfile
    target = os.path.join(CACHE_DIR, version)
    if os.path.isfile(os.path.join(target, "enforcement", "adopt.py")):
        return target
    os.makedirs(CACHE_DIR, exist_ok=True)
    tag_url = f"{RELEASES_BASE}v{version}.tar.gz"
    with tempfile.TemporaryDirectory(dir=CACHE_DIR) as work:
        archive = os.path.join(work, "release.tar.gz")
        try:
            _download(tag_url, archive, timeout)
            url = tag_url
        except OSError as tag_error:
            try:
                _download(MAIN_ARCHIVE, archive, timeout)
                url = MAIN_ARCHIVE
            except OSError as error:
                raise ReleaseError(f"could not fetch release {version} from {tag_url} ({tag_error}) "
                                   f"or {MAIN_ARCHIVE} ({error})")
        unpacked = os.path.join(work, "unpacked")
        os.makedirs(unpacked)
        with tarfile.open(archive) as tar:
            members = [m for m in tar.getmembers() if not (m.issym() or m.islnk()) and ".." not in m.name.split("/")]
            tar.extractall(unpacked, members=members)
        roots = [d for d in os.listdir(unpacked) if os.path.isdir(os.path.join(unpacked, d))]
        if len(roots) != 1 or not os.path.isfile(os.path.join(unpacked, roots[0], "enforcement", "adopt.py")):
            raise ReleaseError(f"{url} is not a release of the standards (no enforcement/adopt.py inside)")
        with open(os.path.join(unpacked, roots[0], "CHECKS-VERSION"), encoding="utf-8") as handle:
            fetched = handle.read().strip()
        if fetched != version:
            raise ReleaseError(f"release {version} says it is {fetched} — refusing to install a mislabelled release")
        shutil.rmtree(target, ignore_errors=True)
        shutil.move(os.path.join(unpacked, roots[0]), target)
    return target


def changelog_between(release_dir, old, new, limit=6000):
    """The CHANGELOG.md sections of the versions after ``old`` up to ``new``, newest first, cut at ``limit``."""
    try:
        with open(os.path.join(release_dir, "CHANGELOG.md"), encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return ""
    low, high = parse(old), parse(new)
    kept = []
    for section in re.split(r"(?m)^(?=## )", text):
        heading = re.match(r"## (\d+\.\d+\.\d+)", section)
        version = parse(heading.group(1)) if heading else None
        if version and (low is None or version > low) and version <= high:
            kept.append(section.strip())
    joined = "\n\n".join(kept)
    return joined if len(joined) <= limit else joined[:limit].rstrip() + "\n… (cut; the rest is in CHANGELOG.md)"
