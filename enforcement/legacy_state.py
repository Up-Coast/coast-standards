"""Move one pre-4.0 installation without claiming the Mac app's directory."""

import json
import os
from pathlib import Path
import shutil
import tempfile

import config
import layout

OLD = ".coast"
# Project-maintained state is deliberately absent from the installer's list of generated files.
STATE = {"config.json", "installed.json", "layout.sh", "platform", "standards-version",
         "seeds.json", "module-kinds.json", "paths.json", "rules-exceptions.json",
         "previous-hooks-path", "ratchet-baseline.json", "jscpd-baseline.json",
         "xcode-scheme", "lint/swiftlint-baseline.json"}
OLD_DENIES = {f"Edit(./{OLD}{part}/**)" for part in ("", "/checks", "/hooks")}


def migrate(project, dry_run, check_contexts):
    """Return True for a recognised installation. A dry run previews only this step."""
    root = Path(project)
    old = root / OLD
    new = root / layout.defaults()["state_dir"]
    if layout.state_dir_anchor() != new.name or not (old / "standards-version").is_file():
        return False
    if old.is_symlink() or os.path.lexists(new):
        raise SystemExit(f"adopt.py: cannot safely move {old} to {new}. Check for a link or two installations.")
    try:
        manifest = json.loads((old / "installed.json").read_text(encoding="utf-8"))
        files = manifest["files"]
        if not isinstance(files, list) or not all(isinstance(p, str) for p in files):
            raise ValueError("expected a list of installed files")
        if not (old / "platform").is_file() or not (old / "config.json").is_file():
            raise ValueError("missing platform or config.json")
        settings = config.load(path=str(old / "config.json"))
    except (OSError, ValueError, TypeError, KeyError, config.ConfigError) as error:
        raise SystemExit(f"adopt.py: cannot verify the old installation in {old}: {error}") from error

    def renamed(value):
        return value.replace(OLD + "/", new.name + "/", 1) if value.startswith(OLD + "/") else value

    names = set(STATE)
    for path in files:
        if not path or Path(path).is_absolute() or ".." in Path(path).parts or str(Path(path)) != path:
            raise SystemExit(f"adopt.py: unsafe installed path {path!r}")
        if path.startswith(OLD + "/"):
            names.add(path[len(OLD) + 1:])
    for name in sorted(names):
        source = old / name
        if source.resolve() != source or (os.path.lexists(source) and not source.is_file()):
            raise SystemExit(f"adopt.py: expected a regular file without links at {source}")
    check_contexts(settings, (old / "platform").read_text(encoding="utf-8").strip())
    sources = sorted(name for name in names if (old / name).is_file())
    print(f"adopt.py: {'would move' if dry_run else 'moving'} {len(sources)} standards files from {OLD} to {new.name}. "
          "Update project scripts, edited linter settings and scheduled jobs that name the old folder.")
    if dry_run:
        print("Migration preview only. No files changed. Run adoption to migrate and install the new checks.")
        return True

    # Keep the configured history branch. Repoint explicit layout paths, leaving project commands alone.
    for key, value in settings["layout"].items():
        if isinstance(value, str):
            settings["layout"][key] = renamed(value)
        elif key == "jscpd_ignore" and isinstance(value, list):
            settings["layout"][key] = [item.replace(OLD + "/", new.name + "/") for item in value]
    manifest["files"] = [renamed(path) for path in files]
    with tempfile.TemporaryDirectory(dir=root, prefix=new.name + "-") as scratch:
        staged = Path(scratch) / new.name
        for name in sources:
            (staged / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old / name, staged / name)
        (staged / "config.json").write_text(config.dump(settings), encoding="utf-8")
        (staged / "installed.json").write_text(json.dumps(manifest), encoding="utf-8")
        staged.rename(new)
    # Only remove known originals after the entire copy is in place. Leave unrelated files and caches.
    for name in sources:
        (old / name).unlink()
        folder = (old / name).parent
        while folder != root and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent
    return True
