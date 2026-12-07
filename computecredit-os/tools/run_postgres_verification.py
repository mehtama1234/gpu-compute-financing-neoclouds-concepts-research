"""Run the PostgreSQL Python suite against a disposable local container."""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
POSTGRES_IMAGE = os.environ.get("POSTGRES_TEST_IMAGE", "postgres:16")
STARTUP_TIMEOUT_SECONDS = 90


def _free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _docker(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", *args],
        cwd=ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )


def main() -> int:
    if shutil.which("docker") is None:
        print("Docker is required for disposable PostgreSQL verification.", file=sys.stderr)
        return 2

    container_name = f"computecredit-postgres-test-{secrets.token_hex(6)}"
    password = secrets.token_urlsafe(32)
    port = _free_local_port()
    container_env = os.environ.copy()
    container_env["POSTGRES_PASSWORD"] = password
    run = _docker(
        "run", "--detach", "--rm", "--name", container_name,
        "--env", "POSTGRES_PASSWORD",
        "--env", "POSTGRES_USER=postgres",
        "--env", "POSTGRES_DB=computecredit_test",
        "--publish", f"127.0.0.1:{port}:5432",
        POSTGRES_IMAGE,
        env=container_env,
    )
    if run.returncode:
        detail = run.stderr.strip() or run.stdout.strip()
        print(f"Could not start disposable PostgreSQL container: {detail}", file=sys.stderr)
        return run.returncode

    result = 1
    try:
        print(f"Waiting for disposable {POSTGRES_IMAGE} on 127.0.0.1:{port}.", flush=True)
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            ready = _docker(
                "exec", container_name, "pg_isready", "-U", "postgres",
                "-d", "computecredit_test",
            )
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            logs = _docker("logs", "--tail", "30", container_name)
            print(
                "PostgreSQL did not become ready before the 90-second timeout.\n"
                + (logs.stdout + logs.stderr).strip(),
                file=sys.stderr,
            )
            return 1

        test_env = container_env.copy()
        test_env["TEST_DATABASE_URL"] = (
            f"postgresql+asyncpg://postgres:{password}@127.0.0.1:{port}/computecredit_test"
        )
        python_bin = str(Path(sys.executable).parent)
        test_env["PATH"] = python_bin + os.pathsep + test_env.get("PATH", "")
        print("Running make verify-postgres against a fresh database.", flush=True)
        result = subprocess.run(
            ["make", "verify-postgres"], cwd=ROOT, env=test_env, check=False
        ).returncode
        return result
    finally:
        print("Removing disposable PostgreSQL container.", flush=True)
        stopped = _docker("stop", "--time", "5", container_name)
        if stopped.returncode and "No such container" not in stopped.stderr:
            print(stopped.stderr.strip(), file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
