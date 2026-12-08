#!/usr/bin/env python3
"""Run this repo's CI workflow locally, step by step, the way the runner does.

A workflow file is published the moment it lands, and a red build is the first
thing a visitor sees. Reproducing the job here is much cheaper than debugging it
through Actions. This executes `.github/workflows/test.yml` in order, with the
same shell (`bash -e`) and the same environment semantics: `$RUNNER_TEMP` is a
throwaway directory and `$GITHUB_ENV` is emulated, so steps that export variables
for later steps still work.

Usage:
    python3 scripts/run-ci-locally.py            # every step, stop at the first failure
    python3 scripts/run-ci-locally.py evening    # only steps whose name matches

Exits non-zero on the first failing step and leaves its scratch directory behind
for inspection. Requires PyYAML (`pip install pyyaml`); if it is missing, the
crash is immediate and says so.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

try:
    import yaml
except ImportError:  # pragma: no cover - environment problem, not logic
    sys.exit("run-ci-locally: needs PyYAML (pip install pyyaml)")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(REPO, ".github", "workflows", "test.yml")
JOB = "install"
FILTER = sys.argv[1] if len(sys.argv) > 1 else None


def main() -> int:
    if not os.path.exists(WORKFLOW):
        sys.exit(f"run-ci-locally: no workflow at {WORKFLOW}")

    steps = yaml.safe_load(open(WORKFLOW))["jobs"][JOB]["steps"]

    tmp = tempfile.mkdtemp(prefix="memory-kit-ci-")
    fake_home = os.path.join(tmp, "fakehome")
    os.makedirs(fake_home, exist_ok=True)
    # $HOME for the steps is deliberately NOT fakehome. GitHub does not carry an
    # `export HOME=...` from one step into the next, so a step that forgets to set
    # it runs against the runner's real home and dies on a missing tool. Pointing
    # this at an empty sandbox reproduces that faithfully — while still keeping the
    # developer's real home untouched — instead of silently papering over it with a
    # global export. It caught exactly that bug on the first real run.
    runner_home = os.path.join(tmp, "runner-home")
    os.makedirs(runner_home, exist_ok=True)
    github_env = os.path.join(tmp, "github_env")
    open(github_env, "w").close()

    env = dict(os.environ)
    env.update({
        "RUNNER_TEMP": tmp,
        "HOME": runner_home,
        "GITHUB_ENV": github_env,
        "GITHUB_ACTIONS": "true",
        "CI": "true",
    })
    # a leftover value from the invoking shell would silently change the cron tests
    env.pop("FAKE_CRONTAB", None)
    env.pop("SHIM", None)

    def absorb_github_env() -> None:
        """GitHub appends KEY=VALUE (or KEY<<EOF blocks) to $GITHUB_ENV."""
        with open(github_env) as fh:
            for line in fh:
                line = line.rstrip("\n")
                key, sep, value = line.partition("=")
                if sep and key and " " not in key.strip():
                    env[key.strip()] = value

    print(f"repo:   {REPO}")
    print(f"temp:   {tmp}")
    print(f"filter: {FILTER or '(none — all steps)'}\n")

    ran = 0
    for index, step in enumerate(steps):
        name = step.get("name") or f"step {index}"
        if "run" not in step:
            print(f"[{index:2}] skip  {name}")
            continue
        if FILTER and FILTER.lower() not in name.lower():
            continue

        ran += 1
        result = subprocess.run(
            ["bash", "-e", "-c", step["run"]],
            cwd=REPO, env=env, capture_output=True, text=True,
        )
        print(f"[{index:2}] {'PASS' if result.returncode == 0 else 'FAIL'}  {name}")
        for line in (result.stdout or "").strip().splitlines():
            print(f"        | {line}")
        absorb_github_env()

        if result.returncode != 0:
            print(f"\n        exit={result.returncode}")
            for line in (result.stderr or "").strip().splitlines()[-20:]:
                print(f"        ! {line}")
            print(f"\nFAILED at: {name}")
            print(f"scratch kept for inspection: {tmp}")
            return 1

    if not ran:
        print(f"no steps matched {FILTER!r}")
        return 1

    print(f"\nall {ran} step(s) passed")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
