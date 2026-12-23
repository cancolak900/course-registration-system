# Test results on AWS

Run `20261223T090841Z`, produced by [scripts/run_scenarios.py](../scripts/run_scenarios.py). Each request file was uploaded to S3, and EventBridge started the workflow.

| Test | Input | Expected | Actual | Failed attempts | Duration | Result |
|---|---|---|---|---|---|---|
| T1 | [t01_valid](../tests/requests/t01_valid.json) | `RegistrationApproved`<br>SE4458: APPROVED | `RegistrationApproved`<br>SE4458: APPROVED | 0 | 15.7 s | PASS |
| T2 | [t02a_ineligible_student](../tests/requests/t02a_ineligible_student.json) | `RegistrationRejected`<br>SE4458: REJECTED (STUDENT_NOT_ELIGIBLE:SUSPENDED) | `RegistrationRejected`<br>SE4458: REJECTED (STUDENT_NOT_ELIGIBLE:SUSPENDED) | 0 | 0.8 s | PASS |
| T2 | [t02b_unknown_student](../tests/requests/t02b_unknown_student.json) | `RegistrationRejected`<br>SE4458: REJECTED (STUDENT_NOT_FOUND) | `RegistrationRejected`<br>SE4458: REJECTED (STUDENT_NOT_FOUND) | 0 | 0.8 s | PASS |
| T2 | [t02c_invalid_structure](../tests/requests/t02c_invalid_structure.json) | `RegistrationRejected` | `RegistrationRejected` | 0 | 0.7 s | PASS |
| T3 | [t03_outstanding_tuition](../tests/requests/t03_outstanding_tuition.json) | `RegistrationRejected`<br>SE4458: REJECTED (OUTSTANDING_TUITION) | `RegistrationRejected`<br>SE4458: REJECTED (OUTSTANDING_TUITION) | 0 | 0.8 s | PASS |
| T4 | [t04_missing_prerequisite](../tests/requests/t04_missing_prerequisite.json) | `RegistrationPartiallyApproved`<br>SE4410: APPROVED<br>SE4458: REJECTED (PREREQUISITE_NOT_SATISFIED:SE2226) | `RegistrationPartiallyApproved`<br>SE4410: APPROVED<br>SE4458: REJECTED (PREREQUISITE_NOT_SATISFIED:SE2226) | 0 | 1.3 s | PASS |
| T5 | [t05_section_full](../tests/requests/t05_section_full.json) | `RegistrationPartiallyApproved`<br>SE4402: APPROVED<br>SE4420: REJECTED (SECTION_FULL) | `RegistrationPartiallyApproved`<br>SE4402: APPROVED<br>SE4420: REJECTED (SECTION_FULL) | 0 | 1.1 s | PASS |
| T6 | [t06_multiple_courses](../tests/requests/t06_multiple_courses.json) | `RegistrationApproved`<br>SE3355: APPROVED<br>SE4402: APPROVED<br>SE4458: APPROVED | `RegistrationApproved`<br>SE3355: APPROVED<br>SE4402: APPROVED<br>SE4458: APPROVED | 0 | 1.7 s | PASS |
| T7 | [t07a_conflict_in_request](../tests/requests/t07a_conflict_in_request.json) | `RegistrationPartiallyApproved`<br>SE4410: REJECTED (TIMETABLE_CONFLICT:SE4458)<br>SE4458: APPROVED | `RegistrationPartiallyApproved`<br>SE4410: REJECTED (TIMETABLE_CONFLICT:SE4458)<br>SE4458: APPROVED | 0 | 15.6 s | PASS |
| T7 | [t07b_conflict_with_enrollment](../tests/requests/t07b_conflict_with_enrollment.json) | `RegistrationPartiallyApproved`<br>SE4402: APPROVED<br>SE4410: REJECTED (TIMETABLE_CONFLICT:SE4458) | `RegistrationPartiallyApproved`<br>SE4402: APPROVED<br>SE4410: REJECTED (TIMETABLE_CONFLICT:SE4458) | 0 | 1.2 s | PASS |
| T8 | [t08_credit_limit](../tests/requests/t08_credit_limit.json) | `RegistrationPartiallyApproved`<br>SE3355: APPROVED<br>SE4402: REJECTED (CREDIT_LIMIT_EXCEEDED)<br>SE4458: APPROVED | `RegistrationPartiallyApproved`<br>SE3355: APPROVED<br>SE4402: REJECTED (CREDIT_LIMIT_EXCEEDED)<br>SE4458: APPROVED | 0 | 1.4 s | PASS |
| T9 | [t09_temporary_failure](../tests/requests/t09_temporary_failure.json) | `RegistrationApproved`<br>SE4458: APPROVED | `RegistrationApproved`<br>SE4458: APPROVED | 2 × TransientServiceError | 16.7 s | PASS |
| T10 | [t10_permanent_failure](../tests/requests/t10_permanent_failure.json) | `RegistrationFailed` | `RegistrationFailed` | 1 × PermanentServiceError | 10.2 s | PASS |
| T10 | [t10b_enrollment_failure](../tests/requests/t10b_enrollment_failure.json) | `RegistrationFailed`<br>SE3355: FAILED (SYSTEM_ERROR) | `RegistrationFailed`<br>SE3355: FAILED (SYSTEM_ERROR) | 1 × PermanentServiceError | 1.2 s | PASS |
| T11 | [t11a_duplicate_registration_id](../tests/requests/t11a_duplicate_registration_id.json) | `DuplicateIgnored`<br>SE4458: APPROVED | `DuplicateIgnored`<br>SE4458: APPROVED | 0 | 0.5 s | PASS |
| T11 | [t11b_same_course_new_id](../tests/requests/t11b_same_course_new_id.json) | `RegistrationRejected`<br>SE4458: REJECTED (ALREADY_ENROLLED) | `RegistrationRejected`<br>SE4458: REJECTED (ALREADY_ENROLLED) | 0 | 1.1 s | PASS |
| T12 | [t12a_last_place](../tests/requests/t12a_last_place.json) | `RegistrationApproved`<br>SE4430: APPROVED | `RegistrationApproved`<br>SE4430: APPROVED | 0 | 3.1 s | PASS |
| T12 | [t12b_no_place_left](../tests/requests/t12b_no_place_left.json) | `RegistrationRejected`<br>SE4430: REJECTED (SECTION_FULL) | `RegistrationRejected`<br>SE4430: REJECTED (SECTION_FULL) | 0 | 1.1 s | PASS |
| T14 (extra) | [t14_notification_failure](../tests/requests/t14_notification_failure.json) | `RegistrationApproved`<br>SE4402: APPROVED | `RegistrationApproved`<br>SE4402: APPROVED | 1 × PermanentServiceError | 1.4 s | PASS |

**Checks after the run**

- Counters match the 15 enrollment rows, and no section is above its capacity: PASS
- The event rule ignored a `.txt` file and a file outside `incoming/`: PASS
