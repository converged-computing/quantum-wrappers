"""Snakemake wrapper: run a Qiskit ``SamplerV2`` primitive on a QRMI resource.

This wrapper is self-contained: it uses the injected ``snakemake`` object and
talks to QRMI (``qrmi.primitives``) directly, exactly as documented upstream
(https://github.com/qiskit-community/qrmi). It acquires the quantum resource,
transpiles the input circuit(s) for that backend's target, runs a SamplerV2
job, collects the bitstring counts, and lets QRMI release the resource -- all
inside this single process, which is the correct lifetime for a QRMI lock.

Rule contract
-------------
input:
    One or more OpenQASM 3 circuit files (with measurements). A single path or
    a list; also accepts a named ``circuits=`` input.
output:
    A JSON file: ``{"backend": <str>, "shots": <int>, "results": [{"counts": {...}}, ...]}``
    with one entry per input circuit, in input order.
params:
    resource: QRMI resource name. Optional; if omitted the first resource from
              ``QRMIService().resources()`` is used (this is what the Slurm SPANK
              plugin provides through ``SLURM_JOB_QPU_RESOURCES``).
    shots:    number of shots (default 1024).
    optimization_level: transpiler optimization level (default 1).
resources:
    qpu=1   # recommended, to serialise access to the QPU across the DAG.

Testing without hardware
------------------------
Set ``QRMI_WRAPPERS_SIMULATE=1`` to execute the circuits on a local Aer
simulator instead of acquiring a real QRMI resource. This path exists purely so
the wrapper's ``test/`` case and CI can run with no QPU and no credentials; the
default (unset) path is the real QRMI one above. The simulate branch never
imports ``qrmi``.
"""

import json
import os


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


# Resolve inputs / params from the injected Snakemake object.
snakemake = snakemake  # noqa: F821  (provided by Snakemake at runtime)

try:
    circuit_files = _as_list(snakemake.input.circuits)
except AttributeError:
    circuit_files = _as_list(snakemake.input)

shots = int(snakemake.params.get("shots", 1024))
opt_level = int(snakemake.params.get("optimization_level", 1))
resource_name = snakemake.params.get("resource", None)
output_path = snakemake.output[0]

qasm_texts = []
for path in circuit_files:
    with open(path, "r", encoding="utf-8") as handle:
        qasm_texts.append(handle.read())


def _counts_from_databin(pub_result):
    """Extract a {bitstring: count} dict from a SamplerV2 pub result."""
    data = pub_result.data
    # The classical register name is chosen by the circuit (often "meas" / "c").
    for name in dir(data):
        if name.startswith("_"):
            continue
        member = getattr(data, name)
        if hasattr(member, "get_counts"):
            return {str(k): int(v) for k, v in member.get_counts().items()}
    raise RuntimeError("No classical register with counts found in pub result.")


if os.environ.get("QRMI_WRAPPERS_SIMULATE") == "1":
    # --- test/dev only: local simulation, no QRMI, no hardware -------------
    from qiskit import qasm3
    from qiskit_aer import AerSimulator

    backend_name = "aer_simulator"
    sim = AerSimulator()
    results = []
    for text in qasm_texts:
        circuit = qasm3.loads(text)
        transpiled = circuit  # Aer needs no target-specific transpilation here
        counts = sim.run(transpiled, shots=shots).result().get_counts()
        results.append({"counts": {str(k): int(v) for k, v in counts.items()}})
else:
    # --- real path: run through a QRMI-managed quantum resource -----------
    from qiskit import qasm3
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    from qrmi.primitives import QRMIService
    from qrmi.primitives.ibm import SamplerV2, get_backend

    def _resource_name(candidate):
        return getattr(candidate, "name", None) or str(candidate)

    service = QRMIService()
    resources = service.resources()
    if not resources:
        raise RuntimeError("QRMIService reported no available resources.")

    if resource_name:
        resource = next(
            (c for c in resources if _resource_name(c) == resource_name), None
        )
        if resource is None:
            available = ", ".join(sorted(_resource_name(c) for c in resources))
            raise RuntimeError(
                f"QRMI resource {resource_name!r} not found. "
                f"Available resources: {available}"
            )
    else:
        resource = resources[0]

    backend = get_backend(resource)
    backend_name = getattr(backend, "name", str(resource_name or "qrmi"))
    pass_manager = generate_preset_pass_manager(optimization_level=opt_level, backend=backend)

    isa_circuits = [pass_manager.run(qasm3.loads(text)) for text in qasm_texts]

    sampler = SamplerV2(resource)
    job = sampler.run([(circuit,) for circuit in isa_circuits], shots=shots)
    job_result = job.result()

    results = [{"counts": _counts_from_databin(pub)} for pub in job_result]

with open(output_path, "w", encoding="utf-8") as handle:
    json.dump({"backend": backend_name, "shots": shots, "results": results}, handle, indent=2)
