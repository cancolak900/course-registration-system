# Business Assumptions and Design Decisions

Each decision lists the ambiguity, the decision with its reason, the implementation, and the known limitation. Function names refer to [src/handlers](../src/handlers).

| # | Ambiguity | Decision and reason | Implementation | Limitation |
|---|---|---|---|---|
| 1 | What is a valid request? | JSON up to 64 KB with `registrationId`, `studentId`, `semester` (`YYYY-FALL/SPRING/SUMMER`) and 1–10 courses, each with `courseId` and `sectionId`. Bad input is stopped before any other work. | `load_request` | One malformed course entry rejects the whole request. There is no check that the registration period is open. |
| 2 | Who is eligible? | The student exists and `eligibilityStatus` is `ACTIVE`. Tuition is a separate check because another office owns that information. | `check_eligibility`, `check_tuition` | A status change during the few seconds of processing is not noticed. |
| 3 | When is a prerequisite completed? | `completionStatus` is `COMPLETED`. Failed courses, and prerequisites requested in the same registration, do not count: the student has not learned the content yet. | `check_prerequisites` | No minimum grade and no "A or B" prerequisites. |
| 4 | Can a completed course be taken again? | No. Places go to students who still need the course. | `check_prerequisites`: `COURSE_ALREADY_COMPLETED` | Retaking a course to improve a grade is not supported. |
| 5 | Several sections of one course? | At most one enrollment per course. The first section that fits is used, so later ones act as alternatives. | `resolve_schedule`; key `COURSE#<courseId>` | Changing section is not supported. |
| 6 | Only some courses available? | **Partial approval.** The assignment rejects "the affected course", and one full course should not cost the student the others. | Status per item; `PARTIALLY_APPROVED` | Students cannot ask for "all or nothing". |
| 7 | Conflict inside one request? | The course listed first wins. The order is the student's own priority and gives a predictable result. | `resolve_schedule` | It does not search for the combination with the most courses. |
| 8 | More credits than allowed? | Courses are added in request order. One that would exceed the limit is rejected, and later smaller ones may still fit. | `resolve_schedule`, checked again in `enroll_course` | As in 7, not an optimal selection. |
| 9 | When is capacity updated? | Only in the final enrollment transaction, so rejected requests never hold a place. | `enroll_course` | A course that looked free early can still end as `SECTION_FULL`. |
| 10 | What is a duplicate? | The same `registrationId`. The first upload wins and the second changes nothing. A new ID for an already enrolled course gives `ALREADY_ENROLLED`. | Conditional write in `claim_registration` | A corrected request needs a new ID, even after a rejection. |
| 11 | Retry after a technical failure? | A `FAILED` registration can be uploaded again with the same ID and content. Finished enrollments are recognized and not repeated. | `payloadHash` in `claim_registration` | A run that is aborted from outside stays `PROCESSING` and needs manual correction. |
| 12 | Notification fails? | The registration stays valid. The notification is a separate step after the result is stored, and `notificationStatus` = `FAILED` is recorded. | `Catch` of `SendNotification` | A failed notification is not sent again later. |
| 13 | Two students, one last place? | The first committed transaction wins; the other gets `SECTION_FULL`. | Capacity condition in `enroll_course` | No waiting list. |
| 14 | Two requests of one student at once? | The later commit is detected by the `version` condition and retried with fresh data. | `ConcurrentUpdateError` | Many simultaneous requests of one student could use up the retries. |
| 15 | Reporting period? | One semester, from its start until now, chosen in the scheduler input. Occupancy is only meaningful for a semester. | `collect_registration_stats` | No daily breakdown. |
| 16 | No registrations in the period? | The report is still written, with zeros. A missing file would look like a failure. | `generate_report` | None. |
| 17 | How are technical failures reported? | Separately from rejections. `totalProcessed` = approved + partially approved + rejected. | `collect_registration_stats` | Requests without a readable semester appear only in `rejectedWithoutSemester`. |
| 18 | A technical error in one of several courses? | That course becomes `FAILED` (`SYSTEM_ERROR`) and the others keep their result, because undoing valid enrollments would only add more failure points. | `MarkCourseFailed` in the workflow | If another course was approved, the failed one must be requested again with a new ID. |

**Failure simulation (T9, T10).** A request may carry a `testFault` field that makes one named function fail temporarily or permanently. It is ignored unless the stack is deployed with `EnableFaultInjection=true`; the default is `false`.
