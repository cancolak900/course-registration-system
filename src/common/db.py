"""DynamoDB access helpers. The data model is described in docs/data-model.md."""
import functools
import os
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

SUMMARY = "SUMMARY"


@functools.lru_cache(maxsize=None)
def _resource():
    return boto3.resource("dynamodb")


def client():
    """Low-level client that still accepts plain Python values."""
    return _resource().meta.client


def table_name(kind):
    return os.environ[f"{kind}_TABLE"]


def table(kind):
    return _resource().Table(table_name(kind))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def plain(value):
    """Convert DynamoDB Decimals so that the result can be returned as JSON."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value


def get_item(kind, key):
    return plain(table(kind).get_item(Key=key, ConsistentRead=True).get("Item"))


def query_all(kind, **kwargs):
    items, target = [], table(kind)
    while True:
        page = target.query(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            return plain(items)
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def get_student(student_id):
    return get_item("STUDENTS", {"studentId": student_id, "recordType": "PROFILE"})


def section_key(semester, section_id):
    return f"SECTION#{semester}#{section_id}"


def enrollment_pk(student_id, semester):
    return f"{student_id}#{semester}"


def get_enrollments(student_id, semester):
    """Return (summary, {courseId: enrollment}) using a strongly consistent read."""
    rows = query_all(
        "ENROLLMENTS",
        KeyConditionExpression=Key("studentSemester").eq(enrollment_pk(student_id, semester)),
        ConsistentRead=True,
    )
    summary = {"totalCredits": 0, "version": 0}
    courses = {}
    for row in rows:
        if row["recordType"] == SUMMARY:
            summary = row
        else:
            courses[row["courseId"]] = row
    return summary, courses
