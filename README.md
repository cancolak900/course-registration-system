# Serverless University Course Registration System

SE 4458 – Software for Large Scale Systems, Assignment 3.

Students register for courses by uploading a JSON file to Amazon S3. The upload starts an AWS Step Functions workflow that checks the student and each course, enrolls the student in the courses that pass, stores the result in DynamoDB and creates a notification. A second workflow runs on a schedule and writes a registration and occupancy report to S3.

**Demonstration video:** https://www.youtube.com/watch?v=JiuirGxzXCE (in Turkish, 6 minutes)

All students, courses and payments in this repository are fictional.

## Contents

1. [Architecture](#1-architecture)
2. [Workflows](#2-workflows)
3. [Database](#3-database)
4. [Business Assumptions and Design Decisions](#4-business-assumptions-and-design-decisions)
5. [Deployment and configuration](#5-deployment-and-configuration)
6. [Tests and results](#6-tests-and-results)
7. [Monitoring and failure handling](#7-monitoring-and-failure-handling)
8. [Architecture and scalability questions](#8-architecture-and-scalability-questions)
9. [Known limitations](#9-known-limitations)

## 1. Architecture

![System architecture: registration and reporting flows](docs/architecture.png)

**Registration:** S3 (`incoming/*.json`) → EventBridge rule → Step Functions → Lambda → DynamoDB

**Reporting:** EventBridge Scheduler → Step Functions → Lambda → DynamoDB (read) → S3 (`reports/`)

| Part | Where to find it |
|---|---|
| All AWS resources (AWS SAM) | [template.yaml](template.yaml) |
| Workflow definitions (Amazon States Language) | [statemachines/](statemachines) |
| 14 Lambda functions, Python 3.12 | [src/handlers/](src/handlers) |
| EventBridge event rule | `RegistrationUploadedRule` in [template.yaml](template.yaml) |
| EventBridge Scheduler | `ReportSchedule` in [template.yaml](template.yaml) |
| Data model | [docs/data-model.md](docs/data-model.md) |
| Sample data and load script | [data/seed/](data/seed), [scripts/seed.py](scripts/seed.py) |
| Sample registration files | [tests/requests/](tests/requests) |
| Test results | [docs/test-results.md](docs/test-results.md), [docs/test-results-report.md](docs/test-results-report.md) |

The event rule accepts only `Object Created` events of the incoming bucket whose key matches `incoming/*.json`. Reports go to a different bucket that sends no events, so a report can never start a registration.

Each function has its own IAM role with access to only the tables or bucket it uses.

## 2. Workflows

### Registration workflow

[statemachines/registration.asl.json](statemachines/registration.asl.json), Standard type.

| Step | State type | What happens |
|---|---|---|
| `LoadRequest` | Task | Reads the file from S3 and validates its structure |
| `ClaimRegistration`, `IsNewRegistration` | Task, Choice | Claims the `registrationId`. A duplicate ends in `DuplicateIgnored` |
| `IsRequestValid` | Choice | An invalid request is recorded as rejected |
| `CheckStudent` | **Parallel** | `CheckEligibility` and `CheckTuition` |
| `IsStudentAllowed` | Choice | Rejects the whole request, or continues with the courses |
| `EvaluateCourses` | **Map** with a Parallel state inside | For each course: `CheckPrerequisites` and `CheckAvailability` |
| `ResolveSchedule` | Task | Timetable conflicts and credit limit, in request order |
| `EnrollCourses` | **Map**, one course at a time | `EnrollCourse` updates enrollment, credits and capacity in one transaction |
| `FinalizeRegistration` | Task | Stores the result of the request and of each course |
| `SendNotification` | Task | Stores and logs a simulated notification |
| `RegistrationOutcome` | Choice | Ends in `RegistrationApproved`, `RegistrationPartiallyApproved`, `RegistrationRejected` or `RegistrationFailed` |

A business rejection ends in a Succeed state, because the workflow did its job. Only a technical error ends in a Fail state, so failed executions always mean that something needs attention.

### Reporting workflow

[statemachines/reporting.asl.json](statemachines/reporting.asl.json), Standard type. `CollectRegistrationStats` and `CollectSectionStats` run in parallel, then `GenerateReport` writes `reports/<semester>/report-<time>.json`. A full example is in [docs/test-results-report.md](docs/test-results-report.md).

## 3. Database

**Amazon DynamoDB**, four on-demand tables: Students, Courses, Enrollments and Registrations. Keys, attributes and the mapping to the required entities are in [docs/data-model.md](docs/data-model.md). The reasons for choosing DynamoDB are in [section 8.2](#82-database-selection).

**Stored:** the number of enrolled students per section and the total credits per student and semester. The enrollment transaction must check both atomically, and a DynamoDB condition can only check stored values.

**Calculated:** remaining capacity and occupancy percentage, because they follow from the stored numbers.

## 4. Business Assumptions and Design Decisions

Each registration request may be **partially approved**: every course is approved or rejected on its own. Function names refer to [src/handlers](src/handlers).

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

## 5. Deployment and configuration

**Requirements:** an AWS account, AWS CLI, AWS SAM CLI and Python 3.12. Docker is not needed.

```bash
aws login                      # or any other way to get AWS credentials
sam build
sam deploy --stack-name se4458-registration --region eu-central-1 \
  --resolve-s3 --capabilities CAPABILITY_IAM \
  --parameter-overrides EnableFaultInjection=true

python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export AWS_DEFAULT_REGION=eu-central-1
python scripts/seed.py --stack se4458-registration
```

If SAM does not accept the credentials of `aws login`, run `eval "$(aws configure export-credentials --format env)"` first.

| Parameter | Default | Meaning |
|---|---|---|
| `EnableFaultInjection` | `false` | Lets a request simulate failures. Needed for T9, T10 and T14 only |
| `ReportSemester` | `2026-FALL` | Semester of the scheduled report |
| `ReportRate` | `rate(5 minutes)` | Demonstration value. Use `rate(1 hour)` or `rate(1 day)` in production |
| `ReportScheduleState` | `ENABLED` | `DISABLED` stops the schedule |

**Submit a registration.** Bucket names are in the stack outputs.

```bash
aws cloudformation describe-stacks --stack-name se4458-registration --query "Stacks[0].Outputs"
aws s3 cp tests/requests/t06_multiple_courses.json s3://<IncomingBucket>/incoming/
```

**Remove everything.** This deletes all data. S3 buckets must be empty before the stack can be deleted.

```bash
aws s3 rm s3://<IncomingBucket> --recursive
aws s3 rm s3://<ReportsBucket> --recursive
sam delete --stack-name se4458-registration --region eu-central-1
```

## 6. Tests and results

All mandatory scenarios T1–T13 passed on AWS on 2026-12-23. Inputs, expected results and actual results are in [docs/test-results.md](docs/test-results.md) (T1–T12) and [docs/test-results-report.md](docs/test-results-report.md) (T13).

| Command | What it tests |
|---|---|
| `pytest` | 36 local tests. They run the real workflow definitions and handlers against a simulated AWS ([moto](https://github.com/getmoto/moto)), including race conditions |
| `python scripts/seed.py --stack se4458-registration --reset` | Not a test: **deletes all rows** and loads the sample data again. Run it before each scenario run |
| `python scripts/run_scenarios.py --stack se4458-registration` | T1–T12 on AWS. It only uploads files; S3 and EventBridge start the workflow |
| `python scripts/check_report.py --stack se4458-registration` | T13 on AWS: compares the newest scheduled report with the database |

T9 and T10 use the `testFault` field of the request file to make one function fail. T14 is an additional scenario: the notification fails and the registration stays valid.

## 7. Monitoring and failure handling

- **Step Functions console:** every execution shows its path, the input and output of each state, and the state that failed.
- **CloudWatch Logs:** `/se4458-registration/functions` holds the logs of all functions. Start, end and error entries carry the operation and the `registrationId`, so one search shows the whole history of a request. Both workflows also log to `/aws/vendedlogs/states/`.
- **Database:** a failed registration has the status `FAILED` and the error in `failureReason`.

| Failure | Handling |
|---|---|
| Temporary error (`TransientServiceError`, Lambda service errors, throttling, timeout) | Up to 4 retries with exponential backoff and jitter |
| Another request of the same student committed first (`ConcurrentUpdateError`) | Up to 5 retries; each one reads fresh data |
| Permanent error in one course | That course becomes `FAILED` and the other courses continue |
| Permanent error elsewhere, or retries used up | `RecordFailure` stores the error and the execution ends in `RegistrationFailed`. The same file can be uploaded again |
| Notification error | `notificationStatus` = `FAILED` is stored. The enrollment steps are not repeated |

Retries are safe because every write can be repeated: `EnrollCourse` first checks whether this registration already holds the course, and the other writes use fixed keys.

## 8. Architecture and scalability questions

The numbers below were measured on the deployed stack. A request with three courses uses 30 state transitions and 16 Lambda invocations and takes about 1.7 seconds when the functions are warm. A warm invocation takes 48 ms on average, a cold one about 1.6 seconds. Quotas are those of the AWS account and region used (eu-central-1).

### 8.1 Workflow selection

**Standard Workflows**, for both workflows.

- **Reliability:** a registration changes capacity and credits. Standard Workflows run each step exactly once unless a Retry is configured, while asynchronous Express Workflows are at-least-once and may run a whole execution twice. The writes here are idempotent, so Express would still give correct data, but Standard removes this source of repeated work.
- **Traceability:** the execution history is kept for 90 days and shows which step failed. With Express, this information is only in CloudWatch Logs.
- **Duration:** an execution takes seconds, well within the five-minute limit of Express. Retries with backoff can make it longer, so the workflow has a 15-minute limit, which only Standard allows.
- **Volume and cost:** this is the argument for Express. Standard is billed per state transition: 50,000 requests × 30 transitions = 1.5 million transitions, about $37.50 at $0.025 per 1,000. Express is billed by requests and duration and would cost less. For a peak that happens a few times a year, the easier diagnosis is worth the difference.

### 8.2 Database selection

**DynamoDB**, for three reasons:

- **Connections:** Lambda can open hundreds of parallel environments. DynamoDB is called over HTTPS and has no connection limit to exhaust. With RDS, each environment would hold a database connection, and RDS Proxy would be needed.
- **Atomic rules:** `TransactWriteItems` with conditions covers exactly what registration needs: one enrollment per course, an unchanged credit total and a free place.
- **Known access patterns:** every read uses a key or an index. The report reads one semester through `semester-index` and never scans a table.

With more parallel invocations, on-demand tables scale with the traffic, and requests of different students use different partition keys. The exception is a popular section: all its enrollments update the same item, so they compete with each other (see 8.4). RDS would make reporting queries easier; this was the price of the decision.

### 8.3 Parallel processing

| Operations | Execution | Reason |
|---|---|---|
| Eligibility, tuition | Parallel | Both only read, and neither needs the other's result |
| Prerequisites and availability, for each course | Parallel, up to 3 courses at a time | They only read. The limit of 3 keeps one request within the account's Lambda concurrency quota of 10 |
| The two report statistics | Parallel | They read different tables |
| Load → claim → student checks → courses | Sequential | Each step decides whether the next one is needed |
| Timetable and credit limit | Sequential, in one function | Whether a course fits depends on the courses accepted before it |
| Enrollment of the accepted courses | Sequential (`MaxConcurrency: 1`) | All of them update the same credit total. In parallel they would only cause conflicts and retries |
| Store the result → notify | Sequential | A notification failure must not affect the stored registration |

### 8.4 Scalability: 50,000 requests in ten minutes

This is about **83 requests per second**. If each request has three courses:

| Resource | Needed | Available | Result |
|---|---|---|---|
| Workflow starts | 83 per second | 150 per second | Enough |
| State transitions | about 2,500 per second | 800 per second | **Bottleneck:** executions slow down |
| Lambda concurrency | about 65 warm, more during cold starts | **10** in this account (AWS default: 1,000) | **First bottleneck** |
| Updates of one popular section | depends on demand | one item, one transaction at a time | **Bottleneck:** transaction conflicts and retries |

With today's configuration, Lambda would throttle most invocations. The workflow retries four times. After that, registrations would end as `FAILED`, or would not be recorded at all if even the first steps were throttled. Capacity and credits would stay correct, because each enrollment is one transaction, and uploading the same file again continues without enrolling twice. Still, many students would have to submit again.

**How Amazon SQS would help.** Today EventBridge starts a workflow immediately for each file. With SQS the path would be:

S3 → EventBridge → **SQS queue** → small Lambda function with a limited maximum concurrency → Step Functions

- The queue absorbs the peak, and the consumer starts only as many workflows as the quotas allow. Students wait longer instead of getting errors.
- At 800 transitions per second, about 26 requests per second can be processed, so 50,000 requests need about 32 minutes. This also requires a Lambda quota well above 10.
- A dead-letter queue keeps the requests that fail repeatedly, so none is lost.
- SQS may deliver a message twice. `ClaimRegistration` already handles this.
- A FIFO queue with the student ID as message group would also process each student's requests in order. To preserve that order, the consumer would have to wait until the workflow finishes.

Independently of SQS, the quotas should be increased before the registration period.

### 8.5 Data consistency and reliability

**Two students, one last place.** Both may pass `CheckAvailability`, because it only reads. The decision is made in `EnrollCourse`: the transaction increases `enrolledCount` only if `enrolledCount < maxCapacity`. DynamoDB executes transactions on the same item one after the other. The first one succeeds, and for the second the condition is false, so nothing is written and the course is rejected with `SECTION_FULL`. If the two transactions collide at the same moment, DynamoDB cancels one, and the workflow retries it.

**One student, two requests that together exceed the credit limit.** Both may pass `ResolveSchedule`, because each sees only the credits stored so far. `EnrollCourse` therefore reads the credit total and its `version`, checks the limit again, and writes only if the `version` is unchanged. The slower request fails this condition, is retried, reads the new total and is rejected with `CREDIT_LIMIT_EXCEEDED`. The same mechanism prevents timetable conflicts between two parallel requests.

Both cases are covered by [tests/test_reliability.py](tests/test_reliability.py). These tests force the critical order of events locally. T12 confirms on AWS that a request arriving after the last place was taken is rejected.

## 9. Known limitations

- There is no user authentication. Anyone with write access to the bucket can submit a request for any student.
- Dropping a course, changing the section and waiting lists are not supported.
- The system does not check whether the registration period is open.
- The credit and timetable rules follow the request order and do not search for the best combination.
- An execution that is stopped by hand or reaches its time limit leaves the registration in `PROCESSING`. It must be corrected manually.
- If one course fails for technical reasons and another is approved, the failed course must be requested again with a new `registrationId`.
- A failed notification is recorded but not sent again.
- The registration statistics are read from an index that is updated with a short delay, so a report can miss registrations of the last moment. The next report includes them.
- After a period without traffic, cold starts can add up to about 15 seconds to the first request.
- No load test was performed. The numbers in section 8.4 are calculated from single executions.
