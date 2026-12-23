"""Runs the real workflow definitions locally, with moto as the Step Functions engine.

Lambda tasks call the handlers of this repository directly (see conftest.py).
Permissions, EventBridge and the scheduler can only be tested on AWS.
"""
import itertools
import json
import re
import time
from pathlib import Path

import boto3

from common.errors import ConcurrentUpdateError, TransientServiceError
from handlers import check_availability, check_prerequisites, resolve_schedule

ROOT = Path(__file__).parent.parent
REQUESTS = ROOT / "tests" / "requests"
_executions = itertools.count(1)


def call(module, event, max_retries=3):
    for retry in itertools.count():
        try:
            result = module.handler({**event, "retryCount": retry})
            return json.loads(json.dumps(result))  # must be valid JSON for Step Functions
        except (TransientServiceError, ConcurrentUpdateError):
            if retry == max_retries:
                raise


def upload(body, key):
    if not isinstance(body, bytes):
        body = json.dumps(body).encode()
    boto3.client("s3").put_object(Bucket="incoming", Key=key, Body=body)
    return {"bucket": "incoming", "key": key}


def evaluate(request):
    evaluations = [
        {"course": c, "checks": [call(m, {"request": request, "course": c})
                                 for m in (check_prerequisites, check_availability)]}
        for c in request["courses"]]
    return call(resolve_schedule, {"request": request, "evaluations": evaluations})["items"]


def run_workflow(name, event):
    """Execute statemachines/<name>.asl.json and return (execution status, visited states, output)."""
    text = (ROOT / "statemachines" / f"{name}.asl.json").read_text()
    text = re.sub(r"\$\{(\w+)FunctionArn\}", r"arn:aws:lambda:eu-central-1:123456789012:function:\1", text)
    text = text.replace("${RegistrationsTable}", "Registrations")
    text = re.sub(r'"IntervalSeconds": \d+', '"IntervalSeconds": 1', text)
    sfn = boto3.client("stepfunctions")
    machine = sfn.create_state_machine(
        name=f"{name}-{next(_executions)}", definition=text,
        roleArn="arn:aws:iam::123456789012:role/test")["stateMachineArn"]
    execution = sfn.start_execution(stateMachineArn=machine, input=json.dumps(event))["executionArn"]
    deadline = time.monotonic() + 30
    while (run := sfn.describe_execution(executionArn=execution))["status"] == "RUNNING":
        assert time.monotonic() < deadline, "workflow did not finish"
        time.sleep(0.02)
    history = sfn.get_execution_history(executionArn=execution, maxResults=1000)["events"]
    states = [e["stateEnteredEventDetails"]["name"] for e in history if "stateEnteredEventDetails" in e]
    return run["status"], states, json.loads(run.get("output") or "null")


def process(body, key="incoming/test.json"):
    source = upload(body, key)
    status, states, output = run_workflow("registration", {
        "detail": {"bucket": {"name": source["bucket"]}, "object": {"key": source["key"]}}})
    if status == "FAILED":
        output = {"status": "FAILED", "items": []}
    elif states[-1] == "DuplicateIgnored":
        output = {"status": "DUPLICATE", "items": []}
    return {**output, "states": states}


def process_file(name, **kwargs):
    return process((REQUESTS / f"{name}.json").read_bytes(), key=f"incoming/{name}.json", **kwargs)
