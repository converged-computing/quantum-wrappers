"""Snakemake wrapper: poll an Amazon Braket quantum task to completion.

Recovers a previously submitted AWS task by its ARN (``AwsQuantumTask(arn=...)``)
in this process, polls its state to a terminal value, and writes the measurement
counts. Pairs with the ``submit`` wrapper to model submit/poll as separate rules
-- possible because a Braket task ARN is durable across processes.

Rule contract
-------------
input:
    task: a JSON file produced by the ``submit`` wrapper (must contain
          ``task_arn``). Alternatively, pass the ARN via ``params.task_arn``.
output:
    JSON: {"task_arn", "state", "counts"}. ``counts`` is null unless the task
    completed successfully.
params:
    task_arn: the task ARN (optional if the input JSON provides it).
    poll_interval: seconds between state checks (default 2.0).
    timeout: max seconds to wait for a terminal state (default 432000 = 5 days).

This recovers an AWS task and needs credentials; there is no offline path
(a local task does not survive its originating process). The test is skipped
unless AWS credentials are present.
"""

import json
import time

snakemake = snakemake  # noqa: F821  (provided by Snakemake at runtime)

task_arn = snakemake.params.get("task_arn", None)
if not task_arn:
    try:
        task_file = snakemake.input.task
    except AttributeError:
        task_file = snakemake.input[0]
    with open(task_file, "r", encoding="utf-8") as handle:
        task_arn = json.load(handle)["task_arn"]

poll_interval = float(snakemake.params.get("poll_interval", 2.0))
timeout = float(snakemake.params.get("timeout", 432000.0))
output_path = snakemake.output[0]

from braket.aws import AwsQuantumTask

task = AwsQuantumTask(arn=task_arn)

deadline = time.time() + timeout
state = task.state()
while state not in AwsQuantumTask.TERMINAL_STATES:
    if time.time() > deadline:
        raise TimeoutError(f"Braket task {task_arn} did not reach a terminal state within {timeout}s.")
    time.sleep(poll_interval)
    state = task.state()

counts = None
if state in AwsQuantumTask.RESULTS_READY_STATES:
    result = task.result()
    counts = {str(k): int(v) for k, v in result.measurement_counts.items()}

with open(output_path, "w", encoding="utf-8") as handle:
    json.dump({"task_arn": task_arn, "state": state, "counts": counts}, handle, indent=2)
