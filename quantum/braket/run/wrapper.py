"""Snakemake wrapper: run one circuit on an Amazon Braket device (submit + wait).

Self-contained wrapper that uses the injected ``snakemake`` object and the
amazon-braket-sdk directly. It opens the requested device, submits an OpenQASM 3
program, waits for the result, and writes the measurement counts. This is the
"submit and wait in one process" convenience -- see the ``submit`` + ``poll``
wrappers for the decoupled form (only meaningful on AWS devices, whose task ARNs
are durable across processes).

Rule contract
-------------
input:
    circuit: an OpenQASM 3 program file (Braket dialect) with measurements.
output:
    JSON: {"device": <str>, "shots": <int>, "task_arn": <str|null>,
           "counts": {bitstring: count}}.
params:
    device: "local" or "local:<backend>" (e.g. "local:braket_sv", default) for
            the local simulator, or an AWS device ARN
            ("arn:aws:braket:::device/quantum-simulator/amazon/sv1", a QPU, ...).
    shots:  number of shots (default 1000).
    s3_bucket / s3_prefix: optional S3 result location for AWS devices (defaults
            to the account's Braket default bucket if omitted).
    poll_timeout / poll_interval: AWS polling controls (seconds).
resources:
    qpu=1   # recommended when `device` is a real QPU.

Running ``device: local`` needs no AWS account or credentials, so the test case
and CI run entirely offline against the local Braket simulator.
"""

import json

snakemake = snakemake  # noqa: F821  (provided by Snakemake at runtime)


def open_device(device):
    """Return (device_object, kind) for a "local[:backend]" or ARN string."""
    if device.startswith("arn:aws:braket"):
        from braket.aws import AwsDevice

        return AwsDevice(device), "aws"
    backend = device.split(":", 1)[1] if ":" in device else "braket_sv"
    from braket.devices import LocalSimulator

    return LocalSimulator(backend), "local"


try:
    circuit_file = snakemake.input.circuit
except AttributeError:
    circuit_file = snakemake.input[0]

device_id = snakemake.params.get("device", "local")
shots = int(snakemake.params.get("shots", 1000))
s3_bucket = snakemake.params.get("s3_bucket", None)
s3_prefix = snakemake.params.get("s3_prefix", "braket-wrappers")
poll_timeout = float(snakemake.params.get("poll_timeout", 432000.0))
poll_interval = float(snakemake.params.get("poll_interval", 1.0))
output_path = snakemake.output[0]

with open(circuit_file, "r", encoding="utf-8") as handle:
    qasm = handle.read()

from braket.ir.openqasm import Program

program = Program(source=qasm)
device, kind = open_device(device_id)

run_kwargs = {"shots": shots}
if kind == "aws":
    run_kwargs["poll_timeout_seconds"] = poll_timeout
    run_kwargs["poll_interval_seconds"] = poll_interval
    if s3_bucket:
        run_kwargs["s3_destination_folder"] = (s3_bucket, s3_prefix)

task = device.run(program, **run_kwargs)
task_arn = getattr(task, "id", None)
result = task.result()
counts = {str(k): int(v) for k, v in result.measurement_counts.items()}

with open(output_path, "w", encoding="utf-8") as handle:
    json.dump({"device": device_id, "shots": shots, "task_arn": task_arn, "counts": counts}, handle, indent=2)
