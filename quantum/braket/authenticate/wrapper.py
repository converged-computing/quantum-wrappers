"""Snakemake wrapper: verify AWS credentials/region for Amazon Braket.

Confirms that usable AWS credentials are configured and reports the caller
identity (account, IAM ARN) and region, via STS ``GetCallerIdentity``. Use it as
a first "authenticate" rule so a workflow fails fast with a clear message if
credentials are missing, rather than deep inside a submit.

Rule contract
-------------
output:
    JSON: {"ok": true, "account": <str>, "arn": <str>, "region": <str>}.
params:
    region: AWS region to use (optional; falls back to AWS_REGION /
            AWS_DEFAULT_REGION / the configured default).

This talks to AWS and therefore requires credentials (env vars, a shared
credentials file, or an instance/role). There is no offline path; the test is
skipped unless credentials are present.
"""

import json
import os

snakemake = snakemake  # noqa: F821  (provided by Snakemake at runtime)

region = (
    snakemake.params.get("region", None)
    or os.environ.get("AWS_REGION")
    or os.environ.get("AWS_DEFAULT_REGION")
)
output_path = snakemake.output[0]

import boto3

session = boto3.session.Session(region_name=region)
identity = session.client("sts").get_caller_identity()

with open(output_path, "w", encoding="utf-8") as handle:
    json.dump(
        {
            "ok": True,
            "account": identity["Account"],
            "arn": identity["Arn"],
            "region": session.region_name,
        },
        handle,
        indent=2,
    )
