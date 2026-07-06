"""Snakemake wrapper: run one raw QRMI Qiskit-primitive task end to end.

This is the low-level, vendor-agnostic unit of work QRMI exposes. It mirrors the
upstream Python example (https://github.com/qiskit-community/qrmi) one-to-one:
acquire the resource, start a ``Payload.QiskitPrimitive`` task, poll its status
to a terminal state, read the result, and release the resource -- all in a
single process, which is the lifetime a QRMI lock is bound to.

Unlike the ``sampler`` / ``estimator`` wrappers (which build the primitive input
from Qiskit objects for you), this wrapper submits a primitive ``input`` payload
verbatim, so it works for any provider/program without a Qiskit dependency.

Rule contract
-------------
input:
    payload: a file containing the primitive input JSON expected by the target
             QRMI resource (a Qiskit Runtime SamplerV2/EstimatorV2 input, i.e.
             the string passed as ``Payload.QiskitPrimitive(input=...)``).
output:
    JSON: {"resource": <str>, "job_id": <str>, "status": <str>, "result": <obj>}.
params:
    resource: QRMI resource name (optional; falls back to QRMI_RESOURCE_ID or
              the first name in the Slurm SLURM_JOB_QPU_RESOURCES variable).
    type:     resource type text, e.g. "ibm-quantum-system" (default),
              "qiskit-runtime-service", "pasqal-cloud", "iqm-direct-access".
    program_id:    "sampler" (default) or "estimator".
    poll_interval: seconds between status checks (default 1.0).
    timeout:       max seconds to wait for a terminal state (default 3600).
resources:
    qpu=1

This wrapper requires a real QRMI resource and credentials; there is no local
simulation of an opaque provider payload. Its test is skipped unless QRMI
credentials are present.
"""

import json
import os
import time

from qrmi import Payload, QuantumResource, ResourceType, TaskStatus

snakemake = snakemake  # noqa: F821  (provided by Snakemake at runtime)

_TYPE_TEXT_TO_ENUM = {
    "ibm-quantum-system": "IBMQuantumSystem",
    "direct-access": "IBMDirectAccess",          # legacy alias (pre-0.13)
    "qiskit-runtime-service": "QiskitRuntimeService",
    "pasqal-cloud": "PasqalCloud",
    "iqm-direct-access": "IQMDirectAccess",
    "alice-bob-remote": "AliceBobRemote",
}


def _resource_type(type_text):
    enum_name = _TYPE_TEXT_TO_ENUM.get(type_text)
    if enum_name is None or not hasattr(ResourceType, enum_name):
        raise ValueError(f"Unknown or unsupported QRMI resource type: {type_text!r}")
    return getattr(ResourceType, enum_name)


try:
    payload_file = snakemake.input.payload
except AttributeError:
    payload_file = snakemake.input[0]

resource_name = snakemake.params.get("resource", None) or os.environ.get("QRMI_RESOURCE_ID")
if not resource_name:
    slurm = [x for x in os.environ.get("SLURM_JOB_QPU_RESOURCES", "").split(",") if x]
    resource_name = slurm[0] if slurm else None
if not resource_name:
    raise ValueError(
        "No resource name. Set params.resource, QRMI_RESOURCE_ID, or run under "
        "the Slurm SPANK plugin (SLURM_JOB_QPU_RESOURCES)."
    )

type_text = snakemake.params.get("type", "ibm-quantum-system")
program_id = snakemake.params.get("program_id", "sampler")
poll_interval = float(snakemake.params.get("poll_interval", 1.0))
timeout = float(snakemake.params.get("timeout", 3600.0))
output_path = snakemake.output[0]

with open(payload_file, "r", encoding="utf-8") as handle:
    primitive_input = handle.read()

qrmi = QuantumResource(resource_name, _resource_type(type_text))
lock = qrmi.acquire()
try:
    payload = Payload.QiskitPrimitive(input=primitive_input, program_id=program_id)
    job_id = qrmi.task_start(payload)

    deadline = time.time() + timeout
    status = qrmi.task_status(job_id)
    while status not in (TaskStatus.Completed, TaskStatus.Failed, TaskStatus.Cancelled):
        if time.time() > deadline:
            qrmi.task_stop(job_id)
            raise TimeoutError(f"QRMI task {job_id} did not finish within {timeout}s.")
        time.sleep(poll_interval)
        status = qrmi.task_status(job_id)

    result_value = qrmi.task_result(job_id).value if status == TaskStatus.Completed else None
finally:
    qrmi.release(lock)

try:
    parsed = json.loads(result_value) if isinstance(result_value, str) else result_value
except (TypeError, ValueError):
    parsed = result_value

with open(output_path, "w", encoding="utf-8") as handle:
    json.dump(
        {"resource": resource_name, "job_id": job_id, "status": str(status), "result": parsed},
        handle,
        indent=2,
    )
