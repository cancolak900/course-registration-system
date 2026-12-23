"""Pure business rules, shared by the early check and the final enrollment check."""


def overlaps(schedule_a, schedule_b):
    """Back-to-back classes (one ends when the other starts) do not conflict."""
    return any(
        a["day"] == b["day"] and a["start"] < b["end"] and b["start"] < a["end"]
        for a in schedule_a for b in schedule_b
    )


def rejection_reason(course_id, schedule, credits, enrolled, total_credits, max_credits):
    """Check one course against what the student already holds. None means it fits."""
    if course_id in enrolled:
        return "ALREADY_ENROLLED"
    for other_id, other in enrolled.items():
        if overlaps(schedule, other["schedule"]):
            return f"TIMETABLE_CONFLICT:{other_id}"
    if total_credits + credits > max_credits:
        return "CREDIT_LIMIT_EXCEEDED"
    return None
