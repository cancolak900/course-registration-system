"""Runs the Lambda handlers in the order planned for the Step Functions workflow.

A local stand-in only: the real orchestration is tested on AWS.
"""
import itertools
import json
from pathlib import Path

import boto3

from common.errors import ConcurrentUpdateError, TransientServiceError
from handlers import (check_availability, check_eligibility, check_prerequisites, check_tuition,
                      claim_registration, enroll_course, finalize_registration, load_request,
                      record_failure, resolve_schedule, send_notification)

REQUESTS = Path(__file__).parent / "requests"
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


def process(body, key="incoming/test.json", execution_id=None):
    execution_id = execution_id or f"exec-{next(_executions)}"
    loaded = call(load_request, upload(body, key))
    request = loaded["request"]
    claim = call(claim_registration, {"request": request, "executionId": execution_id, "sourceKey": key})
    if not claim["claimed"]:
        return {"status": "DUPLICATE", "items": []}
    try:
        reasons = loaded["errors"]
        if not reasons:
            checks = [call(m, {"request": request}) for m in (check_eligibility, check_tuition)]
            reasons = [c["reason"] for c in checks if not c["passed"]][:1]
        if reasons:
            result = call(finalize_registration, {"request": request, "rejectionReasons": reasons})
        else:
            items = [call(enroll_course, {"request": request, "item": i})
                     if i["status"] == "CANDIDATE" else i for i in evaluate(request)]
            result = call(finalize_registration, {"request": request, "items": items})
    except Exception as err:
        return call(record_failure, {"request": request, "executionId": execution_id,
                                     "error": {"Error": type(err).__name__, "Cause": str(err)}})
    call(send_notification, {"request": request, "result": result})
    return result


def process_file(name, **kwargs):
    return process((REQUESTS / f"{name}.json").read_bytes(), key=f"incoming/{name}.json", **kwargs)
