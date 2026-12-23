"""Check that the student exists and is allowed to register."""
from common import db
from common.runtime import operation


@operation("CheckEligibility")
def handler(event):
    student = db.get_student(event["request"]["studentId"])
    if student is None:
        return {"passed": False, "reason": "STUDENT_NOT_FOUND"}
    if student["eligibilityStatus"] != "ACTIVE":
        return {"passed": False, "reason": f"STUDENT_NOT_ELIGIBLE:{student['eligibilityStatus']}"}
    return {"passed": True, "reason": None}
