"""VQE-style hybrid driver: minimise <Z0 Z1> for an Ry(theta) x2 + CX ansatz.

A hybrid quantum-classical loop must hold the quantum resource for the whole
optimisation (propose -> evaluate on QPU -> propose again), so it is expressed
as ONE Snakemake rule running this driver, not as per-iteration wrapper rules
(each wrapper rule is a separate process and would acquire/release the resource
every evaluation). This mirrors the QRMI/SPANK model of binding a resource for a
job's lifetime.

The estimator is created once against a single acquired resource and reused for
every iteration. Set QRMI_WRAPPERS_SIMULATE=1 to run the same loop against an
exact local statevector estimator instead of a QRMI resource.

Exact minimum of <Z0 Z1> for this ansatz is -1.0 at theta = pi.
"""

import argparse
import json
import math
import os


def build_ansatz(theta):
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(2)
    circuit.ry(theta, 0)
    circuit.ry(theta, 1)
    circuit.cx(0, 1)
    return circuit


def make_evaluator(resource_name):
    """Return an ``evaluate(theta) -> float`` that holds the resource once."""
    from qiskit.quantum_info import SparsePauliOp

    observable = SparsePauliOp("ZZ")

    if os.environ.get("QRMI_WRAPPERS_SIMULATE") == "1":
        from qiskit.primitives import StatevectorEstimator

        estimator = StatevectorEstimator()

        def evaluate(theta):
            job = estimator.run([(build_ansatz(theta), observable)])
            return float(job.result()[0].data.evs)

        return evaluate, "statevector_estimator"

    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    from qrmi.primitives import QRMIService
    from qrmi.primitives.ibm import EstimatorV2, get_backend

    service = QRMIService()
    resources = service.resources()
    if not resources:
        raise RuntimeError("QRMIService reported no available resources.")

    def _name(candidate):
        return getattr(candidate, "name", None) or str(candidate)

    if resource_name:
        resource = next((c for c in resources if _name(c) == resource_name), None)
        if resource is None:
            available = ", ".join(sorted(_name(c) for c in resources))
            raise RuntimeError(
                f"QRMI resource {resource_name!r} not found. "
                f"Available resources: {available}"
            )
    else:
        resource = resources[0]

    backend = get_backend(resource)
    pass_manager = generate_preset_pass_manager(optimization_level=1, backend=backend)
    estimator = EstimatorV2(resource)  # acquired once, reused every iteration

    def evaluate(theta):
        isa = pass_manager.run(build_ansatz(theta))
        obs = observable.apply_layout(isa.layout)
        job = estimator.run([(isa, obs)])
        return float(job.result()[0].data.evs)

    return evaluate, getattr(backend, "name", "qrmi")


def golden_section(evaluate, low, high, iters):
    invphi = (math.sqrt(5) - 1) / 2
    history = []
    c = high - invphi * (high - low)
    d = low + invphi * (high - low)
    fc, fd = evaluate(c), evaluate(d)
    history.extend([{"theta": c, "energy": fc}, {"theta": d, "energy": fd}])
    for _ in range(max(0, iters - 2)):
        if fc < fd:
            high, d, fd = d, c, fc
            c = high - invphi * (high - low)
            fc = evaluate(c)
            history.append({"theta": c, "energy": fc})
        else:
            low, c, fc = c, d, fd
            d = low + invphi * (high - low)
            fd = evaluate(d)
            history.append({"theta": d, "energy": fd})
    best = min(history, key=lambda point: point["energy"])
    return best, history


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--resource", default=None)
    parser.add_argument("--iters", type=int, default=12)
    parser.add_argument("-o", "--output", required=True)
    args = parser.parse_args()

    evaluate, backend_name = make_evaluator(args.resource)
    best, history = golden_section(evaluate, 0.0, 2 * math.pi, args.iters)

    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "backend": backend_name,
                "problem": "minimise <Z0 Z1> for Ry(theta)x2 + CX (exact min = -1.0)",
                "best_theta": best["theta"],
                "best_energy": best["energy"],
                "evaluations": len(history),
                "history": history,
            },
            handle,
            indent=2,
        )


if __name__ == "__main__":
    main()
