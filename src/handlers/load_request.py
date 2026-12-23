"""Read the uploaded file from S3 and validate its structure."""
import hashlib
import json
import re

import boto3

from common.runtime import operation

MAX_BYTES = 64 * 1024
MAX_COURSES = 10
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
SEMESTER = re.compile(r"\d{4}-(FALL|SPRING|SUMMER)")


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _parse_fault(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("operation"), str):
        return None
    times = raw.get("failTimes", 2)
    return {
        "operation": raw["operation"],
        "type": "PERMANENT" if raw.get("type") == "PERMANENT" else "TRANSIENT",
        "failTimes": times if type(times) is int else 2,
    }


def validate(data):
    """Return (errors, normalized request)."""
    if not isinstance(data, dict):
        return ["BODY_NOT_AN_OBJECT"], {
            "registrationId": None, "studentId": None, "semester": None, "courses": [], "testFault": None}

    errors, request = [], {}
    for field, pattern in (("registrationId", ID), ("studentId", ID), ("semester", SEMESTER)):
        valid = _matches(pattern, data.get(field))
        request[field] = data[field] if valid else None
        if not valid:
            errors.append(f"INVALID_{field}")

    request["courses"] = []
    courses = data.get("courses")
    if not isinstance(courses, list) or not 1 <= len(courses) <= MAX_COURSES:
        errors.append("INVALID_courses")
    else:
        for index, course in enumerate(courses):
            if (isinstance(course, dict) and _matches(ID, course.get("courseId"))
                    and _matches(ID, course.get("sectionId"))):
                request["courses"].append(
                    {"index": index, "courseId": course["courseId"], "sectionId": course["sectionId"]})
            else:
                errors.append(f"INVALID_courses[{index}]")
    request["testFault"] = _parse_fault(data.get("testFault"))
    return errors, request


@operation("LoadRequest")
def handler(event):
    args = {"Bucket": event["bucket"], "Key": event["key"]}
    if event.get("versionId"):
        args["VersionId"] = event["versionId"]
    body = boto3.client("s3").get_object(**args)["Body"].read(MAX_BYTES + 1)

    if len(body) > MAX_BYTES:
        errors, request = ["FILE_TOO_LARGE"], validate(None)[1]
    else:
        try:
            errors, request = validate(json.loads(body))
        except (ValueError, RecursionError):
            errors, request = ["INVALID_JSON"], validate(None)[1]

    if request["registrationId"] is None:
        # Still give the rejection a stable key, so a repeated event does not create a second record.
        digest = hashlib.sha256(event["key"].encode() + b"\0" + body).hexdigest()[:16]
        request["registrationId"] = f"INVALID-{digest}"
    return {"valid": not errors, "errors": errors, "request": request}
