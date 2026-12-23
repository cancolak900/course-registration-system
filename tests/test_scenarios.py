"""Assignment scenarios T1-T13, run locally with the sample requests and the seed data."""
import json

import boto3
from boto3.dynamodb.conditions import Key

from flow import process_file, run_workflow

SEM = "2026-FALL"


def outcome(result):
    return result["status"], [(i["courseId"], i["status"], i["reason"]) for i in result["items"]]


def enrolled(aws, course, section="01"):
    return aws["Courses"].get_item(
        Key={"courseId": course, "recordType": f"SECTION#{SEM}#{section}"})["Item"]["enrolledCount"]


def summary(aws, student):
    return aws["Enrollments"].get_item(
        Key={"studentSemester": f"{student}#{SEM}", "recordType": "SUMMARY"}).get("Item")


def rows(aws, registration_id):
    found = aws["Registrations"].query(
        KeyConditionExpression=Key("registrationId").eq(registration_id))["Items"]
    return {r["recordType"]: r for r in found}


def test_t01_valid(aws):
    assert outcome(process_file("t01_valid")) == ("APPROVED", [("SE4458", "APPROVED", None)])
    saved = rows(aws, "REG-2001")
    assert saved["REQUEST"]["status"] == "APPROVED" and saved["REQUEST"]["processedAt"]
    assert saved["ITEM#00"]["status"] == "APPROVED"
    assert saved["NOTIFICATION"]["notificationStatus"] == "SENT"


def test_t02_invalid_or_ineligible(aws):
    for name, reason in (("t02a_ineligible_student", "STUDENT_NOT_ELIGIBLE:SUSPENDED"),
                         ("t02b_unknown_student", "STUDENT_NOT_FOUND"),
                         ("t02c_invalid_structure", "INVALID_courses")):
        result = process_file(name)
        assert (result["status"], result["rejectionReasons"]) == ("REJECTED", [reason])
    assert enrolled(aws, "SE4458") == 0


def test_t03_outstanding_tuition(aws):
    result = process_file("t03_outstanding_tuition")
    assert outcome(result) == ("REJECTED", [("SE4458", "REJECTED", "OUTSTANDING_TUITION")])


def test_t04_missing_prerequisite(aws):
    # SE2226 is in the history of STU-105 but was failed, so it does not count.
    assert outcome(process_file("t04_missing_prerequisite")) == ("PARTIALLY_APPROVED", [
        ("SE4458", "REJECTED", "PREREQUISITE_NOT_SATISFIED:SE2226"), ("SE4410", "APPROVED", None)])


def test_t05_section_full(aws):
    assert outcome(process_file("t05_section_full")) == ("PARTIALLY_APPROVED", [
        ("SE4420", "REJECTED", "SECTION_FULL"), ("SE4402", "APPROVED", None)])
    assert enrolled(aws, "SE4420") == 2


def test_t06_multiple_courses(aws):
    status, items = outcome(process_file("t06_multiple_courses"))
    assert status == "APPROVED" and len(items) == 3
    assert summary(aws, "STU-101")["totalCredits"] == 10


def test_t07_timetable_conflict(aws):
    assert outcome(process_file("t07a_conflict_in_request")) == ("PARTIALLY_APPROVED", [
        ("SE4458", "APPROVED", None), ("SE4410", "REJECTED", "TIMETABLE_CONFLICT:SE4458")])
    assert outcome(process_file("t07b_conflict_with_enrollment")) == ("PARTIALLY_APPROVED", [
        ("SE4410", "REJECTED", "TIMETABLE_CONFLICT:SE4458"), ("SE4402", "APPROVED", None)])


def test_t08_credit_limit(aws):
    # Limit 6: 3 fits, 3+4 does not, 3+3 does.
    assert outcome(process_file("t08_credit_limit")) == ("PARTIALLY_APPROVED", [
        ("SE4458", "APPROVED", None), ("SE4402", "REJECTED", "CREDIT_LIMIT_EXCEEDED"),
        ("SE3355", "APPROVED", None)])
    assert summary(aws, "STU-108")["totalCredits"] == 6


def test_t09_temporary_failure(aws, capsys):
    assert process_file("t09_temporary_failure")["status"] == "APPROVED"
    assert capsys.readouterr().out.count("Injected temporary failure in EnrollCourse") == 2
    assert enrolled(aws, "SE4458") == 1


def test_t10_permanent_failure_then_recovery(aws, monkeypatch):
    assert process_file("t10_permanent_failure")["status"] == "FAILED"
    saved = rows(aws, "REG-2012")["REQUEST"]
    assert saved["status"] == "FAILED" and "PermanentServiceError" in saved["failureReason"]
    assert enrolled(aws, "SE4458") == 0
    monkeypatch.setenv("ENABLE_FAULT_INJECTION", "false")  # the service is repaired
    assert process_file("t10_permanent_failure")["status"] == "APPROVED"
    assert "failureReason" not in rows(aws, "REG-2012")["REQUEST"]


def test_t11_duplicates(aws):
    process_file("t01_valid")
    before = rows(aws, "REG-2001")
    assert process_file("t11a_duplicate_registration_id")["status"] == "DUPLICATE"
    assert rows(aws, "REG-2001") == before
    assert outcome(process_file("t11b_same_course_new_id")) == (
        "REJECTED", [("SE4458", "REJECTED", "ALREADY_ENROLLED")])
    assert enrolled(aws, "SE4458") == 1
    assert summary(aws, "STU-102")["totalCredits"] == 3


def test_t12_capacity_updated(aws):
    assert process_file("t12a_last_place")["status"] == "APPROVED"
    assert enrolled(aws, "SE4430") == 1
    assert summary(aws, "STU-111")["totalCredits"] == 3
    assert outcome(process_file("t12b_no_place_left")) == (
        "REJECTED", [("SE4430", "REJECTED", "SECTION_FULL")])
    assert enrolled(aws, "SE4430") == 1


def test_t10b_failure_in_one_course(aws):
    result = process_file("t10b_enrollment_failure")
    assert result["status"] == "FAILED" and "MarkCourseFailed" in result["states"]
    assert rows(aws, "REG-2017")["ITEM#00"]["rejectionReason"] == "SYSTEM_ERROR"
    assert enrolled(aws, "SE3355") == 0


def test_t14_notification_failure_keeps_registration(aws):
    result = process_file("t14_notification_failure")
    assert result["status"] == "APPROVED" and result["states"].count("EnrollCourse") == 1
    saved = rows(aws, "REG-2016")
    assert saved["REQUEST"]["notificationStatus"] == "FAILED" and "NOTIFICATION" not in saved
    assert enrolled(aws, "SE4402") == 1


def make_report():
    status, _, output = run_workflow("reporting", {"semester": SEM})
    assert status == "SUCCEEDED"
    body = boto3.client("s3").get_object(Bucket="reports", Key=output["reportKey"])["Body"].read()
    return json.loads(body)


def test_t13_report(aws):
    for name in ("t01_valid", "t03_outstanding_tuition", "t05_section_full",
                 "t10_permanent_failure", "t12a_last_place"):
        process_file(name)
    report = make_report()
    assert report["registrations"] == {
        "totalProcessed": 4, "fullyApproved": 2, "partiallyApproved": 1, "rejected": 1,
        "failedTechnically": 1, "stillProcessing": 0, "rejectedWithoutSemester": 0}
    assert report["fullSections"] == ["SE4420-01", "SE4430-01"]
    se4458 = next(s for s in report["sections"] if s["courseId"] == "SE4458")
    assert (se4458["enrolledStudents"], se4458["remainingCapacity"],
            se4458["occupancyPercentage"]) == (1, 29, 3.3)


def test_t13_report_without_registrations(aws):
    report = make_report()
    assert report["registrations"]["totalProcessed"] == 0 and len(report["sections"]) == 11
