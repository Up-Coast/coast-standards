"""Example trusted runner. Use a pinned tsc and node on the runner's PATH."""

from pathlib import Path
import subprocess
import tempfile

with tempfile.TemporaryDirectory() as output:
    subprocess.run(["tsc", "--strict", "--target", "ES2022", "--module", "commonjs",
                    "--typeRoots", str(Path(output) / "empty"), "--rootDir", ".", "--outDir", output,
                    "contracts/approvals.test.ts"], check=True)
    run = subprocess.run(["node", "--unhandled-rejections=strict",
                          str(Path(output) / "contracts" / "approvals.test.js")],
                         check=True, stdout=subprocess.PIPE, text=True, timeout=15)
    if run.stdout.strip() != "approval contract passed":
        raise SystemExit("The expected consumer checks did not complete")
