"""Snakemake wrapper: connect to an Amazon Braket device and report its status.

Opens the requested device and writes a small JSON description -- name, type,
provider, status, and (for AWS devices) queue depth and supported shot range.
Use this as a "check the device before you submit" gate in a workflow.

Rule contract
-------------
output:
    JSON: {"device", "kind", "name", "status", "provider", ...}.
params:
    device: "local" / "local:<backend>" (default) or an AWS device ARN.

For the local simulator no AWS account is required; the reported status is
"AVAILABLE". For an AWS device this queries the Braket control plane and needs
credentials.
"""

import json

snakemake = snakemake  # noqa: F821  (provided by Snakemake at runtime)

device_id = snakemake.params.get("device", "local")
output_path = snakemake.output[0]

info = {"device": device_id}

if device_id.startswith("arn:aws:braket"):
    from braket.aws import AwsDevice

    device = AwsDevice(device_id)
    info.update(
        {
            "kind": "aws",
            "name": device.name,
            "status": device.status,
            "provider": getattr(device, "provider_name", None),
            "type": str(getattr(device, "type", None)),
            "arn": device_id,
        }
    )
    try:
        queue = device.queue_depth()
        info["queue_depth"] = {
            "quantum_tasks": {str(k): v for k, v in queue.quantum_tasks.items()},
            "jobs": queue.jobs,
        }
    except Exception as exc:  # queue_depth not available for all devices
        info["queue_depth_error"] = str(exc)
else:
    from braket.devices import LocalSimulator

    backend = device_id.split(":", 1)[1] if ":" in device_id else "braket_sv"
    device = LocalSimulator(backend)
    info.update({"kind": "local", "name": device.name, "status": "AVAILABLE", "backend": backend})

with open(output_path, "w", encoding="utf-8") as handle:
    json.dump(info, handle, indent=2)
