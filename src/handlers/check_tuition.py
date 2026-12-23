"""Check that the student has no outstanding tuition."""
from common import db
from common.runtime import operation


@operation("CheckTuition")
def handler(event):
    student = db.get_student(event["request"]["studentId"])
    if student is None:
        return {"passed": False, "reason": "STUDENT_NOT_FOUND"}
    if student["tuitionStatus"] != "PAID":
        return {"passed": False, "reason": "OUTSTANDING_TUITION"}
    return {"passed": True, "reason": None}
