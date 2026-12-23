import importlib
import json
import os
import re
from pathlib import Path

import boto3
import pytest
import yaml
from moto import mock_aws

os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test", AWS_SESSION_TOKEN="test",
                  AWS_DEFAULT_REGION="eu-central-1", AWS_REGION="eu-central-1")
os.environ.pop("AWS_PROFILE", None)

from moto.stepfunctions.parser.asl.component.state.exec.state_task import lambda_eval_utils  # noqa: E402
from common import db  # noqa: E402
import seed as seeder  # noqa: E402


class _Loader(yaml.SafeLoader):
    """Reads the SAM template; !Ref, !Sub etc. become plain values."""


_Loader.add_multi_constructor("!", lambda loader, _tag, node: getattr(node, "value", None))
TEMPLATE = yaml.load((Path(__file__).parent.parent / "template.yaml").read_text(), _Loader)


def _run_handler(parameters, **_):
    """Stands in for the Lambda service: runs the handler that the function name maps to."""
    name = parameters["FunctionName"].rsplit(":", 1)[-1]
    module = re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()
    payload = parameters["Payload"]
    try:
        result = importlib.import_module(f"handlers.{module}").handler(json.loads(payload))
    except Exception as err:
        return {"FunctionError": "Unhandled", "StatusCode": 200,
                "Payload": {"errorMessage": str(err), "errorType": type(err).__name__}}
    return {"Payload": json.loads(json.dumps(result)), "StatusCode": 200}


@pytest.fixture
def aws(monkeypatch):
    """Fake AWS with the tables of template.yaml and the real seed data."""
    monkeypatch.setattr(lambda_eval_utils, "_invoke_lambda_function", _run_handler)
    with mock_aws(config={"stepfunctions": {"execute_state_machine": True}}):
        db._resource.cache_clear()
        dynamodb = boto3.resource("dynamodb")
        tables = {}
        for kind in seeder.KINDS:
            tables[kind] = dynamodb.create_table(
                TableName=kind, **TEMPLATE["Resources"][f"{kind}Table"]["Properties"])
            monkeypatch.setenv(f"{kind.upper()}_TABLE", kind)
        s3 = boto3.client("s3")
        for bucket in ("incoming", "reports"):
            s3.create_bucket(Bucket=bucket,
                             CreateBucketConfiguration={"LocationConstraint": "eu-central-1"})
        monkeypatch.setenv("REPORTS_BUCKET", "reports")
        monkeypatch.setenv("ENABLE_FAULT_INJECTION", "true")
        seeder.seed(tables)
        yield tables
    db._resource.cache_clear()
