"""Check the scheduled report (T13) and write docs/test-results-report.md.

  python scripts/check_report.py --stack se4458-registration

Compares the newest report in S3 with the database. It starts nothing: the
report must come from EventBridge Scheduler. Exit code 2 means that the newest
report is older than the last registration; run again after the next schedule.
"""
import argparse
import json
from collections import Counter
from datetime import timezone
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("--stack", required=True)
name = parser.parse_args().stack

stack = boto3.client("cloudformation").describe_stacks(StackName=name)["Stacks"][0]
out = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
sfn, dynamodb = boto3.client("stepfunctions"), boto3.resource("dynamodb")
runs = sfn.list_executions(stateMachineArn=out["ReportingWorkflow"], maxResults=10)["executions"]
done = next((r for r in runs if r["status"] == "SUCCEEDED"), None)
if done is None:
    print("No finished report yet")
    raise SystemExit(2)
key = json.loads(sfn.describe_execution(executionArn=done["executionArn"])["output"])["reportKey"]
text = boto3.client("s3").get_object(Bucket=out["ReportsBucket"], Key=key)["Body"].read().decode()
report = json.loads(text)

requests = [r for r in dynamodb.Table(out["RegistrationsTable"]).scan(ConsistentRead=True)["Items"]
            if r["recordType"] == "REQUEST"]
if any(r.get("processedAt", "") > report["generatedAt"] for r in requests):
    print(f"Newest report {report['generatedAt']} is older than the last registration")
    raise SystemExit(2)

status = Counter(r["status"] for r in requests if r["semester"] == report["semester"])
expected = {"fullyApproved": status["APPROVED"], "partiallyApproved": status["PARTIALLY_APPROVED"],
            "rejected": status["REJECTED"], "failedTechnically": status["FAILED"],
            "totalProcessed": status["APPROVED"] + status["PARTIALLY_APPROVED"] + status["REJECTED"]}
sections = {(r["courseId"], r["sectionId"]): (int(r["enrolledCount"]), int(r["maxCapacity"]))
            for r in dynamodb.Table(out["CoursesTable"]).scan(ConsistentRead=True)["Items"]
            if r["recordType"].startswith(f"SECTION#{report['semester']}#")}
reported = {(s["courseId"], s["sectionId"]): (s["enrolledStudents"], s["maxCapacity"])
            for s in report["sections"]}
checks = {
    "Registration totals match the database": expected.items() <= report["registrations"].items(),
    "Enrollment and capacity of every section match the database": sections == reported,
    "Full sections are listed": report["fullSections"] == sorted(
        f"{c}-{s}" for (c, s), (n, cap) in sections.items() if n >= cap),
}
lines = ["# T13: scheduled report on AWS", "",
         "EventBridge Scheduler started these executions of the reporting workflow:", "",
         "| Started (UTC) | Status |", "|---|---|"]
lines += [f"| {r['startDate'].astimezone(timezone.utc):%Y-%m-%d %H:%M:%S} "
          f"| {r['status']} |" for r in runs]
lines += ["", *[f"- {k}: {'PASS' if v else '**FAIL**'}" for k, v in checks.items()], "",
          f"Newest report, `{key}`:", "", "```json", text, "```", ""]
(ROOT / "docs" / "test-results-report.md").write_text("\n".join(lines))
print("\n".join(lines))
raise SystemExit(0 if all(checks.values()) else 1)
