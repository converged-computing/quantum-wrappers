"""Test harness for the QRMI Snakemake wrappers.

Mirrors the upstream snakemake-wrappers ``test_wrappers.py`` pattern: each test
runs a wrapper's ``test/Snakefile`` and checks it produces its output. The
sampler, estimator and meta-wrapper tests run offline via
``QRMI_WRAPPERS_SIMULATE=1``. The low-level ``task`` wrapper needs a real QRMI
resource, so its test is skipped unless QRMI credentials are present.

Run:  pytest -q
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent


def _run(test_dir: Path, target: str, simulate: bool = True):
    env = dict(os.environ)
    if simulate:
        env["QRMI_WRAPPERS_SIMULATE"] = "1"
    for junk in (".snakemake",):
        shutil.rmtree(test_dir / junk, ignore_errors=True)
    subprocess.run(
        [sys.executable, "-m", "snakemake", "-c1", "--forceall", target],
        cwd=test_dir,
        env=env,
        check=True,
    )
    return test_dir / target


def test_sampler():
    out = _run(ROOT / "quantum/qrmi/sampler/test", "counts.json")
    data = json.loads(out.read_text())
    counts = data["results"][0]["counts"]
    # Bell state: only 00 and 11 outcomes.
    assert set(counts) <= {"00", "11"}
    assert sum(counts.values()) == data["shots"]


def test_estimator():
    out = _run(ROOT / "quantum/qrmi/estimator/test", "evs.json")
    data = json.loads(out.read_text())
    # Bell state: <ZZ> = <XX> = +1.
    for value in data["expectation_values"]:
        assert value == pytest.approx(1.0, abs=1e-6)


def test_meta_sampler_summary():
    out = _run(ROOT / "meta/quantum/qrmi-sampler-summary/test", "summary.json")
    data = json.loads(out.read_text())
    assert set(data["probabilities"]) <= {"00", "11"}


@pytest.mark.skipif(
    not os.environ.get("QRMI_RESOURCE_ID"),
    reason="qrmi/task needs a real QRMI resource (set QRMI_RESOURCE_ID + credentials).",
)
def test_task():
    out = _run(ROOT / "quantum/qrmi/task/test", "result.json", simulate=False)
    data = json.loads(out.read_text())
    assert data["status"]


# --- Amazon Braket wrappers -------------------------------------------------
# The local Braket simulator ("device: local") runs offline with the real SDK,
# so run / submit / device_properties and the meta-wrapper need no AWS account.
# authenticate and poll talk to AWS and are skipped without credentials.

_HAS_AWS = bool(os.environ.get("AWS_ACCESS_KEY_ID") or os.environ.get("AWS_PROFILE"))


def test_braket_run():
    out = _run(ROOT / "quantum/braket/run/test", "counts.json")
    counts = json.loads(out.read_text())["counts"]
    assert set(counts) <= {"00", "11"}


def test_braket_device_properties():
    out = _run(ROOT / "quantum/braket/device_properties/test", "device.json")
    data = json.loads(out.read_text())
    assert data["status"] == "AVAILABLE"


def test_braket_submit_local():
    out = _run(ROOT / "quantum/braket/submit/test", "task.json")
    data = json.loads(out.read_text())
    assert data["task_arn"]


def test_braket_meta_run_summary():
    out = _run(ROOT / "meta/quantum/braket-run-summary/test", "summary.json")
    data = json.loads(out.read_text())
    assert set(data["probabilities"]) <= {"00", "11"}


@pytest.mark.skipif(not _HAS_AWS, reason="braket/authenticate needs AWS credentials.")
def test_braket_authenticate():
    out = _run(ROOT / "quantum/braket/authenticate/test", "identity.json", simulate=False)
    data = json.loads(out.read_text())
    assert data["ok"] and data["account"]
