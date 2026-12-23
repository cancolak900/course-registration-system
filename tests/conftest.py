import os
from pathlib import Path

import boto3
import pytest
import yaml
from moto import mock_aws

os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test", AWS_SESSION_TOKEN="test",
                  AWS_DEFAULT_REGION="eu-central-1", AWS_REGION="eu-central-1")
os.environ.pop("AWS_PROFILE", None)

from common import db  # noqa: E402
import seed as seeder  # noqa: E402


class _Loader(yaml.SafeLoader):
    """Reads the SAM template; !Ref, !Sub etc. become plain values."""


_Loader.add_multi_constructor("!", lambda loader, _tag, node: getattr(node, "value", None))
TEMPLATE = yaml.load((Path(__file__).parent.parent / "template.yaml").read_text(), _Loader)


@pytest.fixture
def aws(monkeypatch):
    """Fake AWS with the tables of template.yaml and the real seed data."""
    with mock_aws():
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
