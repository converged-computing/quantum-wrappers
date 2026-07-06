# Example workflows

Runnable Snakemake workflows that use the wrappers in `quantum/qrmi/` as rules.
Each runs offline with a local simulator:

```bash
cd <workflow> && QRMI_WRAPPERS_SIMULATE=1 snakemake -c1
```

Drop `QRMI_WRAPPERS_SIMULATE` and provide a resource + credentials (or run under
the Slurm SPANK plugin) to execute on real hardware.

| # | Workflow | Pattern | Wrapper used |
|---|----------|---------|--------------|
| 01 | `01_single_circuit` | linear | `quantum/qrmi/sampler` |
| 02 | `02_parameter_sweep` | fan-out / map | `quantum/qrmi/sampler` |
| 03 | `03_scatter_gather` | scatter-gather | `quantum/qrmi/sampler` |
| 04 | `04_vqe_estimator` | hybrid loop | QRMI `EstimatorV2` directly (see below) |

Workflow 04 runs a single driver rule rather than per-iteration wrapper rules: a
hybrid optimisation loop must hold the quantum resource across every evaluation,
so it uses QRMI's estimator API directly in one process. The per-rule wrappers
each acquire and release the resource once, which is the right shape for the
independent tasks in workflows 01–03 but not for a tight variational loop.

## Amazon Braket apps (`workflows/braket/`)

Example applications that use the `quantum/braket/*` wrappers. The first two run
offline against the local Braket simulator (`device: local`); the third needs an
AWS device ARN.

| App | Pattern | Offline? |
|-----|---------|----------|
| `braket/single_circuit` | linear: run one circuit → summary | yes |
| `braket/fanout_sampling` | fan-out: sweep `rx(θ)`, run each, gather | yes |
| `braket/submit_poll` | decoupled `submit` → `poll` via durable task ARN | no (needs AWS) |

`submit_poll` is the Braket counterpart to modeling the lifecycle explicitly: it
splits submission and result retrieval into two rules, which works because a
Braket task ARN is durable across processes (unlike a QRMI lock).
