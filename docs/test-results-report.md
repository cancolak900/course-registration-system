# T13: scheduled report on AWS

EventBridge Scheduler started these executions of the reporting workflow:

| Started (UTC) | Status |
|---|---|
| 2026-12-23 09:12:08 | SUCCEEDED |
| 2026-12-23 09:07:35 | SUCCEEDED |

- Registration totals match the database: PASS
- Enrollment and capacity of every section match the database: PASS
- Full sections are listed: PASS

Newest report, `reports/2026-FALL/report-2026-12-23T09-12-08.551Z.json`:

```json
{
  "generatedAt": "2026-12-23T09:12:08.551Z",
  "semester": "2026-FALL",
  "period": "SEMESTER_TO_DATE",
  "registrations": {
    "totalProcessed": 16,
    "fullyApproved": 5,
    "partiallyApproved": 5,
    "rejected": 6,
    "failedTechnically": 2,
    "stillProcessing": 0,
    "rejectedWithoutSemester": 0
  },
  "sections": [
    {
      "courseId": "SE1101",
      "sectionId": "01",
      "maxCapacity": 40,
      "enrolledStudents": 0,
      "remainingCapacity": 40,
      "occupancyPercentage": 0.0
    },
    {
      "courseId": "SE2226",
      "sectionId": "01",
      "maxCapacity": 40,
      "enrolledStudents": 0,
      "remainingCapacity": 40,
      "occupancyPercentage": 0.0
    },
    {
      "courseId": "SE3301",
      "sectionId": "01",
      "maxCapacity": 40,
      "enrolledStudents": 0,
      "remainingCapacity": 40,
      "occupancyPercentage": 0.0
    },
    {
      "courseId": "SE3355",
      "sectionId": "01",
      "maxCapacity": 30,
      "enrolledStudents": 0,
      "remainingCapacity": 30,
      "occupancyPercentage": 0.0
    },
    {
      "courseId": "SE3355",
      "sectionId": "02",
      "maxCapacity": 30,
      "enrolledStudents": 2,
      "remainingCapacity": 28,
      "occupancyPercentage": 6.7
    },
    {
      "courseId": "SE4402",
      "sectionId": "01",
      "maxCapacity": 30,
      "enrolledStudents": 4,
      "remainingCapacity": 26,
      "occupancyPercentage": 13.3
    },
    {
      "courseId": "SE4410",
      "sectionId": "01",
      "maxCapacity": 25,
      "enrolledStudents": 1,
      "remainingCapacity": 24,
      "occupancyPercentage": 4.0
    },
    {
      "courseId": "SE4420",
      "sectionId": "01",
      "maxCapacity": 2,
      "enrolledStudents": 2,
      "remainingCapacity": 0,
      "occupancyPercentage": 100.0
    },
    {
      "courseId": "SE4420",
      "sectionId": "02",
      "maxCapacity": 20,
      "enrolledStudents": 0,
      "remainingCapacity": 20,
      "occupancyPercentage": 0.0
    },
    {
      "courseId": "SE4430",
      "sectionId": "01",
      "maxCapacity": 1,
      "enrolledStudents": 1,
      "remainingCapacity": 0,
      "occupancyPercentage": 100.0
    },
    {
      "courseId": "SE4458",
      "sectionId": "01",
      "maxCapacity": 30,
      "enrolledStudents": 5,
      "remainingCapacity": 25,
      "occupancyPercentage": 16.7
    }
  ],
  "fullSections": [
    "SE4420-01",
    "SE4430-01"
  ]
}
```
