"""Snakemake wrapper: submit a circuit to an Amazon Braket device (no wait).

Submits an OpenQASM 3 program and returns immediately with the quantum task ARN,
without polling for the result. On AWS devices the task ARN is durable: a later
``poll`` rule -- in a separate process, even a separate Slurm job -- can recover
the task with ``AwsQuantumTask(arn=...)`` and fetch the result. This decoupling
is the key difference from a process-bound lock model: submit and poll are
genuinely separable units of work for Braket.

Rule contract
-------------
input:
    circuit: an OpenQASM 3 program file (Braket dialect) with measurements.
output:
    JSON: {"task_arn", "device", "shots", "state"}.
params:
    device: an AWS device ARN (recommended -- durable ARN). "local[:backend]"
            also works but a local task ARN is not recoverable in another
            process, so pair local submits with the ``run`` wrapper instead.
    shots:  number of shots (default 1000).
    s3_bucket / s3_prefix: optional S3 result location for AWS devices.
"""

import json

snakemake = snakemake  # noqa: F821  (provided by Snakemake at runtime)

try:
    circuit_file = snakemake.input.circuit
except AttributeError:
    circuit_file = snakemake.input[0]

device_id = snakemake.params.get("device", "local")
shots = int(snakemake.params.get("shots", 1000))
s3_bucket = snakemake.params.get("s3_bucket", None)
s3_prefix = snakemake.params.get("s3_prefix", "braket-wrappers")
output_path = snakemake.output[0]

with open(circuit_file, "r", encoding="utf-8") as handle:
    qasm = handle.read()

from braket.ir.openqasm import Program

program = Program(source=qasm)

run_kwargs = {"shots": shots}
if device_id.startswith("arn:aws:braket"):
    from braket.aws import AwsDevice

    device = AwsDevice(device_id)
    if s3_bucket:
        run_kwargs["s3_destination_folder"] = (s3_bucket, s3_prefix)
else:
    from braket.devices import LocalSimulator

    backend = device_id.split(":", 1)[1] if ":" in device_id else "braket_sv"
    device = LocalSimulator(backend)

task = device.run(program, **run_kwargs)

try:
    state = task.state()
except Exception:
    state = None

with open(output_path, "w", encoding="utf-8") as handle:
    json.dump(
        {"task_arn": getattr(task, "id", None), "device": device_id, "shots": shots, "state": state},
        handle,
        indent=2,
    )
