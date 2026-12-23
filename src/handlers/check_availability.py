"""Check that the section exists and has a free place.

This is an early check only. EnrollCourse checks the capacity again, atomically.
"""
from common import db
from common.runtime import operation


@operation("CheckAvailability")
def handler(event):
    course = event["course"]
    result = {"passed": False, "reason": None, "credits": 0, "schedule": []}
    meta = db.get_item("COURSES", {"courseId": course["courseId"], "recordType": "META"})
    if meta is None:
        return {**result, "reason": "COURSE_NOT_FOUND"}
    section = db.get_item("COURSES", {
        "courseId": course["courseId"],
        "recordType": db.section_key(event["request"]["semester"], course["sectionId"])})
    if section is None:
        return {**result, "reason": "SECTION_NOT_FOUND"}

    result.update(credits=meta["credits"], schedule=section["schedule"])
    if section["enrolledCount"] >= section["maxCapacity"]:
        return {**result, "reason": "SECTION_FULL"}
    return {**result, "passed": True}
