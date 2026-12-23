# DynamoDB data model

Four tables, all on-demand. Every table has a sort key named `recordType`. The table definitions are in [template.yaml](../template.yaml) and the sample data is in [data/seed](../data/seed).

| Table | Partition key | `recordType` | Main attributes | Assignment entity |
|---|---|---|---|---|
| Students | `studentId` | `PROFILE` | name, eligibilityStatus, tuitionStatus, maxCredits | Students |
| | | `HISTORY#<courseId>` | courseId, completionStatus | Academic History |
| Courses | `courseId` | `META` | name, credits | Courses |
| | | `PREREQ#<courseId>` | prerequisiteCourseId | Course Prerequisites |
| | | `SECTION#<semester>#<sectionId>` | semester, sectionId, maxCapacity, enrolledCount, schedule | Course Sections |
| Enrollments | `studentSemester` (`STU-101#2026-FALL`) | `COURSE#<courseId>` | sectionId, credits, schedule, registrationId | Current enrollments |
| | | `SUMMARY` | totalCredits, version | Registered credits |
| Registrations | `registrationId` | `REQUEST` | studentId, semester, status, receivedAt, processedAt, executionId, payloadHash | Registration Requests |
| | | `ITEM#<nn>` | courseId, sectionId, status, rejectionReason | Registration Items |
| | | `NOTIFICATION` | message, notificationStatus, sentAt | Simulated notification |

**Indexes.** Courses and Registrations each have a `semester-index`. Only section rows and request rows carry a `semester` attribute, so the report reads exactly those rows and never scans a table.

**Registration status:** `PROCESSING` → `APPROVED`, `PARTIALLY_APPROVED`, `REJECTED` or `FAILED` (technical error).

## Stored or calculated?

- **Stored:** `enrolledCount` per section and `totalCredits` per student and semester. A DynamoDB condition can only check values in the items being written, so the stored counter is what makes "never above capacity" enforceable in one atomic step.
- **Calculated:** remaining capacity (`maxCapacity - enrolledCount`) and occupancy, because storing them would only duplicate the same fact.

## The enrollment transaction

`EnrollCourse` writes three items in one `TransactWriteItems` call. Either all succeed or none does.

| Write | Condition | Protects against |
|---|---|---|
| Put `COURSE#<courseId>` | it does not exist | enrolling twice in one course |
| Update `SUMMARY` | `version` is unchanged | parallel requests of one student exceeding the credit limit or creating a timetable conflict |
| Update `SECTION#…` | `enrolledCount < maxCapacity` | overbooking the last place |
