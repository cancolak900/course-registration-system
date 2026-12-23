"""Races, lost answers and unusual input."""
import pytest

from common import db
from common.errors import ConcurrentUpdateError
from common.rules import overlaps
from flow import call, evaluate, process
from handlers import claim_registration, enroll_course, load_request
from test_scenarios import SEM, enrolled, summary


def request(registration_id, student, *courses):
    return {"registrationId": registration_id, "studentId": student, "semester": SEM,
            "courses": [{"index": n, "courseId": c, "sectionId": s} for n, (c, s) in enumerate(courses)],
            "testFault": None}


def enroll(req, item):
    return call(enroll_course, {"request": req, "item": item})


def test_two_students_last_place(aws):
    a, b = request("R1", "STU-101", ("SE4430", "01")), request("R2", "STU-102", ("SE4430", "01"))
    [item_a], [item_b] = evaluate(a), evaluate(b)  # both see a free place
    assert item_a["status"] == item_b["status"] == "CANDIDATE"
    assert enroll(a, item_a)["status"] == "APPROVED"
    assert enroll(b, item_b)["reason"] == "SECTION_FULL"
    assert enrolled(aws, "SE4430") == 1 and summary(aws, "STU-102") is None


def test_one_student_two_requests_over_credit_limit(aws):
    a, b = request("R1", "STU-108", ("SE4402", "01")), request("R2", "STU-108", ("SE4458", "01"))
    [item_a], [item_b] = evaluate(a), evaluate(b)
    assert enroll(a, item_a)["status"] == "APPROVED"
    assert enroll(b, item_b)["reason"] == "CREDIT_LIMIT_EXCEEDED"
    assert summary(aws, "STU-108")["totalCredits"] == 4 and enrolled(aws, "SE4458") == 0


def test_commit_between_read_and_write_is_detected(aws, monkeypatch):
    a, b = request("R1", "STU-108", ("SE4402", "01")), request("R2", "STU-108", ("SE4458", "01"))
    [item_a], [item_b] = evaluate(a), evaluate(b)
    stale = db.get_enrollments("STU-108", SEM)
    enroll(a, item_a)
    with monkeypatch.context() as patch:
        patch.setattr(db, "get_enrollments", lambda *_: stale)
        with pytest.raises(ConcurrentUpdateError):
            enroll_course.handler({"request": b, "item": item_b})
    assert enrolled(aws, "SE4458") == 0
    assert enroll(b, item_b)["reason"] == "CREDIT_LIMIT_EXCEEDED"  # the retry sees fresh data


def test_retry_after_commit_does_not_enroll_twice(aws):
    req = request("R1", "STU-101", ("SE4430", "01"))
    [item] = evaluate(req)
    assert enroll(req, item)["status"] == enroll(req, item)["status"] == "APPROVED"
    assert enrolled(aws, "SE4430") == 1 and summary(aws, "STU-101")["totalCredits"] == 3
    # A full re-run still accepts the course although this registration took the last place.
    assert evaluate(req)[0]["status"] == "CANDIDATE"


def test_claim(aws):
    event = {"request": request("R1", "STU-101", ("SE4458", "01")), "executionId": "e1"}
    assert call(claim_registration, event)["claimed"]
    assert call(claim_registration, event)["claimed"]  # retry of the same execution
    assert not call(claim_registration, {**event, "executionId": "e2"})["claimed"]


def test_failed_registration_cannot_be_reused_with_other_content(aws):
    body = {"registrationId": "R1", "studentId": "STU-101", "semester": SEM,
            "courses": [{"courseId": "SE4458", "sectionId": "01"}],
            "testFault": {"operation": "CheckTuition", "type": "PERMANENT"}}
    assert process(body)["status"] == "FAILED"
    changed = {**body, "courses": [{"courseId": "SE4402", "sectionId": "01"}], "testFault": None}
    assert process(changed)["status"] == "DUPLICATE"
    assert process({**body, "testFault": None})["status"] == "APPROVED"


def test_two_sections_of_one_course(aws):
    body = {"registrationId": "R1", "studentId": "STU-101", "semester": SEM,
            "courses": [{"courseId": "SE4420", "sectionId": s} for s in ("01", "02", "02")]}
    # 01 is full, so 02 is used; the third entry repeats an accepted course.
    assert [i["reason"] for i in process(body)["items"]] == [
        "SECTION_FULL", None, "DUPLICATE_COURSE_IN_REQUEST"]


@pytest.mark.parametrize("course,section,reason", [
    ("XX1", "01", "COURSE_NOT_FOUND"), ("SE4458", "99", "SECTION_NOT_FOUND"),
    ("SE1101", "01", "COURSE_ALREADY_COMPLETED")])
def test_course_rejections(aws, course, section, reason):
    assert evaluate(request("R1", "STU-101", (course, section)))[0]["reason"] == reason


@pytest.mark.parametrize("body,error", [
    (b"{not json", "INVALID_JSON"), (b"\xff\xfe\x00", "INVALID_JSON"), (b"[]", "BODY_NOT_AN_OBJECT"),
    (b"x" * 70000, "FILE_TOO_LARGE"), (b"{}", "INVALID_registrationId")])
def test_unreadable_files_are_rejected_once(aws, body, error):
    result = process(body)
    assert result["status"] == "REJECTED" and error in result["rejectionReasons"]
    assert process(body)["status"] == "DUPLICATE"


def test_validation_limits():
    good = {"registrationId": "R1", "studentId": "S", "semester": SEM,
            "courses": [{"courseId": "A", "sectionId": "01"}]}
    assert load_request.validate(good)[0] == []
    for change in ({"semester": "2026-WINTER"}, {"studentId": 5}, {"courses": good["courses"] * 11},
                   {"courses": [{"courseId": "A"}]}):
        assert load_request.validate({**good, **change})[0]


def test_overlap_boundaries():
    def slot(day, start, end):
        return [{"day": day, "start": start, "end": end}]
    assert overlaps(slot("MON", "09:00", "12:00"), slot("MON", "11:00", "13:00"))
    assert not overlaps(slot("MON", "09:00", "12:00"), slot("MON", "12:00", "13:00"))
    assert not overlaps(slot("MON", "09:00", "12:00"), slot("TUE", "09:00", "12:00"))
