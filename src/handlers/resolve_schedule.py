"""Decide which courses fit together: timetable and credit limit.

Each decision depends on the courses accepted before it, so this cannot run in
parallel. The order of the courses in the request is their priority.
"""
from common import db
from common.errors import PermanentServiceError
from common.rules import rejection_reason
from common.runtime import operation


@operation("ResolveSchedule")
def handler(event):
    """event.evaluations: one {course, checks: [prerequisites, availability]} per requested course."""
    request = event["request"]
    student = db.get_student(request["studentId"])
    if student is None:
        raise PermanentServiceError("Student disappeared during processing")
    summary, enrolled = db.get_enrollments(request["studentId"], request["semester"])
    own = {c for c, row in enrolled.items() if row["registrationId"] == request["registrationId"]}
    total = summary["totalCredits"]
    accepted, items = set(), []

    for evaluation in sorted(event["evaluations"], key=lambda e: e["course"]["index"]):
        course = evaluation["course"]
        prerequisites, availability = evaluation["checks"]
        course_id, credits, schedule = course["courseId"], availability["credits"], availability["schedule"]

        if course_id in accepted:
            reason = "DUPLICATE_COURSE_IN_REQUEST"
        elif course_id in own and enrolled[course_id]["sectionId"] == course["sectionId"]:
            # Enrolled by an earlier, interrupted run of this registration. It already
            # holds its place, so a full section must not reject it now.
            reason = None
            accepted.add(course_id)
        else:
            reason = prerequisites["reason"] or availability["reason"] or rejection_reason(
                course_id, schedule, credits, enrolled, total, student["maxCredits"])
            if reason is None:
                accepted.add(course_id)
                enrolled[course_id] = {"schedule": schedule}
                total += credits

        items.append({**course, "credits": credits, "schedule": schedule,
                      "status": "REJECTED" if reason else "CANDIDATE", "reason": reason})
    return {"items": items}
