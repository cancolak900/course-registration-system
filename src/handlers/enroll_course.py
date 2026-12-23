"""Enroll the student in one course, atomically and idempotently."""
from botocore.exceptions import ClientError

from common import db
from common.errors import ConcurrentUpdateError, PermanentServiceError, TransientServiceError
from common.rules import rejection_reason
from common.runtime import operation


@operation("EnrollCourse")
def handler(event):
    request, item = event["request"], event["item"]
    student_id, semester = request["studentId"], request["semester"]
    course_id, section_id = item["courseId"], item["sectionId"]
    approved = {**item, "status": "APPROVED", "reason": None}

    summary, enrolled = db.get_enrollments(student_id, semester)
    current = enrolled.get(course_id)
    if (current and current["registrationId"] == request["registrationId"]
            and current["sectionId"] == section_id):
        return approved  # an earlier attempt committed but its answer was lost

    # Check again: another registration of this student may have finished meanwhile.
    student = db.get_student(student_id)
    if student is None:
        raise PermanentServiceError("Student disappeared during processing")
    reason = rejection_reason(course_id, item["schedule"], item["credits"], enrolled,
                              summary["totalCredits"], student["maxCredits"])
    if reason:
        return {**item, "status": "REJECTED", "reason": reason}

    pk, timestamp = db.enrollment_pk(student_id, semester), db.now()
    try:
        db.client().transact_write_items(TransactItems=[
            {"Put": {  # one enrollment per student, semester and course
                "TableName": db.table_name("ENROLLMENTS"),
                "Item": {"studentSemester": pk, "recordType": f"COURSE#{course_id}",
                         "courseId": course_id, "sectionId": section_id, "credits": item["credits"],
                         "schedule": item["schedule"], "registrationId": request["registrationId"],
                         "enrolledAt": timestamp},
                "ConditionExpression": "attribute_not_exists(recordType)"}},
            {"Update": {  # the version proves that the credit and timetable check is still valid
                "TableName": db.table_name("ENROLLMENTS"),
                "Key": {"studentSemester": pk, "recordType": db.SUMMARY},
                "UpdateExpression": "SET totalCredits = :total, #v = :next",
                "ConditionExpression": "attribute_not_exists(#v) OR #v = :current",
                "ExpressionAttributeNames": {"#v": "version"},
                "ExpressionAttributeValues": {
                    ":total": summary["totalCredits"] + item["credits"],
                    ":current": summary["version"], ":next": summary["version"] + 1}}},
            {"Update": {  # never goes above the capacity
                "TableName": db.table_name("COURSES"),
                "Key": {"courseId": course_id, "recordType": db.section_key(semester, section_id)},
                "UpdateExpression": "SET enrolledCount = enrolledCount + :one",
                "ConditionExpression": "enrolledCount < maxCapacity",
                "ExpressionAttributeValues": {":one": 1}}},
        ])
    except ClientError as err:
        if err.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        codes = [r.get("Code") for r in err.response.get("CancellationReasons", [])]
        if "ConditionalCheckFailed" in codes[:2]:
            raise ConcurrentUpdateError("The student's enrollments changed; retry") from err
        if codes[2:] == ["ConditionalCheckFailed"]:
            return {**item, "status": "REJECTED", "reason": "SECTION_FULL"}
        if {"ValidationError", "ItemCollectionSizeLimitExceeded"} & set(codes):
            raise PermanentServiceError(f"Transaction rejected: {codes}") from err
        raise TransientServiceError(f"Transaction cancelled: {codes}") from err
    return approved
