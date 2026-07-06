"""Snakemake wrapper: run a Qiskit ``EstimatorV2`` primitive on a QRMI resource.

Self-contained wrapper that uses the injected ``snakemake`` object and QRMI's
``qrmi.primitives`` layer directly. It acquires a quantum resource, transpiles
the input circuit for the backend target, estimates the expectation value of one
or more observables, and releases the resource -- all in one process.

Rule contract
-------------
input:
    circuit: one OpenQASM 3 circuit file WITHOUT measurements (state prep only).
output:
    JSON: {"backend": <str>, "observables": [...], "expectation_values": [...]}.
params:
    observables: list of Pauli strings, e.g. ["ZZ", "XX"] (required). Each must
                 match the circuit's qubit count.
    resource:    QRMI resource name (optional; defaults to first resource).
    optimization_level: transpiler optimization level (default 1).
resources:
    qpu=1

Testing without hardware
------------------------
``QRMI_WRAPPERS_SIMULATE=1`` estimates with a local statevector estimator
instead of acquiring a QRMI resource (for the test case and CI). The default
path is the real QRMI one and the simulate branch never imports ``qrmi``.
"""

import json
import os

snakemake = snakemake  # noqa: F821  (provided by Snakemake at runtime)

try:
    circuit_file = snakemake.input.circuit
except AttributeError:
    circuit_file = snakemake.input[0]

observables = list(snakemake.params.get("observables", []))
if not observables:
    raise ValueError("The estimator wrapper requires a non-empty `observables` param.")
opt_level = int(snakemake.params.get("optimization_level", 1))
resource_name = snakemake.params.get("resource", None)
output_path = snakemake.output[0]

with open(circuit_file, "r", encoding="utf-8") as handle:
    qasm_text = handle.read()


if os.environ.get("QRMI_WRAPPERS_SIMULATE") == "1":
    # --- test/dev only: exact statevector estimation, no QRMI ------------
    from qiskit import qasm3
    from qiskit.primitives import StatevectorEstimator
    from qiskit.quantum_info import SparsePauliOp

    backend_name = "statevector_estimator"
    circuit = qasm3.loads(qasm_text)
    ops = [SparsePauliOp(obs) for obs in observables]
    estimator = StatevectorEstimator()
    job = estimator.run([(circuit, ops)])
    values = job.result()[0].data.evs
    expectation_values = [float(v) for v in values]
else:
    # --- real path: estimate through a QRMI-managed quantum resource -----
    from qiskit import qasm3
    from qiskit.quantum_info import SparsePauliOp
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    from qrmi.primitives import QRMIService
    from qrmi.primitives.ibm import EstimatorV2, get_backend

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

    isa_circuit = pass_manager.run(qasm3.loads(qasm_text))
    ops = [SparsePauliOp(obs).apply_layout(isa_circuit.layout) for obs in observables]

    estimator = EstimatorV2(resource)
    job = estimator.run([(isa_circuit, ops)])
    values = job.result()[0].data.evs
    expectation_values = [float(v) for v in values]

with open(output_path, "w", encoding="utf-8") as handle:
    json.dump(
        {
            "backend": backend_name,
            "observables": observables,
            "expectation_values": expectation_values,
        },
        handle,
        indent=2,
    )
