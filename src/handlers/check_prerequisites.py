"""Check one course against the student's academic history."""
from boto3.dynamodb.conditions import Key

from common import db
from common.runtime import operation


@operation("CheckPrerequisites")
def handler(event):
    course_id = event["course"]["courseId"]
    history = db.query_all(
        "STUDENTS",
        KeyConditionExpression=Key("studentId").eq(event["request"]["studentId"])
        & Key("recordType").begins_with("HISTORY#"),
    )
    completed = {row["courseId"] for row in history if row["completionStatus"] == "COMPLETED"}
    if course_id in completed:
        return {"passed": False, "reason": "COURSE_ALREADY_COMPLETED"}

    required = db.query_all(
        "COURSES",
        KeyConditionExpression=Key("courseId").eq(course_id) & Key("recordType").begins_with("PREREQ#"),
    )
    missing = sorted({row["prerequisiteCourseId"] for row in required} - completed)
    if missing:
        return {"passed": False, "reason": "PREREQUISITE_NOT_SATISFIED:" + ",".join(missing)}
    return {"passed": True, "reason": None}
