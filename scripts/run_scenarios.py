"""Run the assignment scenarios on the deployed stack and write docs/test-results.md.

  python scripts/seed.py --stack se4458-registration --reset
  python scripts/run_scenarios.py --stack se4458-registration

The script only uploads files to S3. S3 and EventBridge start the workflow.
The stack must be deployed with EnableFaultInjection=true (T9, T10, T14).
"""
import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Key

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 90
OK, REJ, FAIL = "APPROVED", "REJECTED", "FAILED"

# Scenario, request file, expected end state, expected {course: (status, reason)}.
# Chains run in parallel; the steps of one chain run in order.
CHAINS = [
    [("T1", "t01_valid", "RegistrationApproved", {"SE4458": (OK, None)}),
     ("T11", "t11a_duplicate_registration_id", "DuplicateIgnored", {"SE4458": (OK, None)}),
     ("T11", "t11b_same_course_new_id", "RegistrationRejected", {"SE4458": (REJ, "ALREADY_ENROLLED")})],
    [("T9", "t09_temporary_failure", "RegistrationApproved", {"SE4458": (OK, None)})],
    [("T10", "t10_permanent_failure", "RegistrationFailed", {})],
    [("T7", "t07a_conflict_in_request", "RegistrationPartiallyApproved",
      {"SE4458": (OK, None), "SE4410": (REJ, "TIMETABLE_CONFLICT:SE4458")}),
     ("T7", "t07b_conflict_with_enrollment", "RegistrationPartiallyApproved",
      {"SE4410": (REJ, "TIMETABLE_CONFLICT:SE4458"), "SE4402": (OK, None)})],
    [("T12", "t12a_last_place", "RegistrationApproved", {"SE4430": (OK, None)}),
     ("T12", "t12b_no_place_left", "RegistrationRejected", {"SE4430": (REJ, "SECTION_FULL")})],
    [("T2", "t02a_ineligible_student", "RegistrationRejected",
      {"SE4458": (REJ, "STUDENT_NOT_ELIGIBLE:SUSPENDED")})],
    [("T2", "t02b_unknown_student", "RegistrationRejected", {"SE4458": (REJ, "STUDENT_NOT_FOUND")})],
    [("T2", "t02c_invalid_structure", "RegistrationRejected", {})],
    [("T3", "t03_outstanding_tuition", "RegistrationRejected", {"SE4458": (REJ, "OUTSTANDING_TUITION")})],
    [("T4", "t04_missing_prerequisite", "RegistrationPartiallyApproved",
      {"SE4458": (REJ, "PREREQUISITE_NOT_SATISFIED:SE2226"), "SE4410": (OK, None)})],
    [("T5", "t05_section_full", "RegistrationPartiallyApproved",
      {"SE4420": (REJ, "SECTION_FULL"), "SE4402": (OK, None)})],
    [("T6", "t06_multiple_courses", "RegistrationApproved",
      {"SE4458": (OK, None), "SE3355": (OK, None), "SE4402": (OK, None)})],
    [("T8", "t08_credit_limit", "RegistrationPartiallyApproved",
      {"SE4458": (OK, None), "SE4402": (REJ, "CREDIT_LIMIT_EXCEEDED"), "SE3355": (OK, None)})],
    [("T10", "t10b_enrollment_failure", "RegistrationFailed", {"SE3355": (FAIL, "SYSTEM_ERROR")})],
    [("T14 (extra)", "t14_notification_failure", "RegistrationApproved", {"SE4402": (OK, None)})],
]
ORDER = {f"T{n}": n for n in range(1, 14)}


class Stack:
    def __init__(self, name):
        stack = boto3.client("cloudformation").describe_stacks(StackName=name)["Stacks"][0]
        self.out = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
        self.sfn, self.s3 = boto3.client("stepfunctions"), boto3.client("s3")
        dynamodb = boto3.resource("dynamodb")
        self.tables = {k: dynamodb.Table(self.out[f"{k}Table"])
                       for k in ("Courses", "Enrollments", "Registrations")}
        self.run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.lock, self.seen, self.by_key = threading.Lock(), set(), {}

    def executions(self, key):
        """Executions started by the given S3 key."""
        with self.lock:
            for run in self.sfn.list_executions(
                    stateMachineArn=self.out["RegistrationWorkflow"], maxResults=50)["executions"]:
                arn = run["executionArn"]
                if arn not in self.seen:
                    self.seen.add(arn)
                    data = json.loads(self.sfn.describe_execution(executionArn=arn)["input"])
                    source = data.get("detail", {}).get("object", {}).get("key")  # None: started by hand
                    self.by_key.setdefault(source, []).append(arn)
            return list(self.by_key.get(key, []))

    def upload(self, key, body):
        self.s3.put_object(Bucket=self.out["IncomingBucket"], Key=key, Body=body)

    def wait(self, key):
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            for arn in self.executions(key):
                run = self.sfn.describe_execution(executionArn=arn)
                if run["status"] != "RUNNING":
                    return arn, run
            time.sleep(1)
        raise TimeoutError(f"No finished execution for {key}")

    def items(self, registration_id):
        rows = self.tables["Registrations"].query(
            KeyConditionExpression=Key("registrationId").eq(registration_id), ConsistentRead=True)["Items"]
        return {r["courseId"]: (r["status"], r.get("rejectionReason"))
                for r in rows if r["recordType"].startswith("ITEM#")}

    def run_case(self, case):
        scenario, name, end_state, expected = case
        body = (ROOT / "tests" / "requests" / f"{name}.json").read_bytes()
        key = f"incoming/{self.run}/{name}.json"
        self.upload(key, body)
        arn, run = self.wait(key)
        events, token = [], {}
        while True:
            page = self.sfn.get_execution_history(executionArn=arn, maxResults=1000, **token)
            events += page["events"]
            if "nextToken" not in page:
                break
            token = {"nextToken": page["nextToken"]}
        states = [e["stateEnteredEventDetails"]["name"] for e in events if "stateEnteredEventDetails" in e]
        errors = [e["lambdaFunctionFailedEventDetails"]["error"] for e in events
                  if "lambdaFunctionFailedEventDetails" in e]
        items = self.items(json.loads(body)["registrationId"])
        return {"scenario": scenario, "file": name, "expected": (end_state, expected),
                "actual": (states[-1], items), "errors": errors,
                "seconds": round((run["stopDate"] - run["startDate"]).total_seconds(), 1),
                "passed": states[-1] == end_state and items == expected}


def describe(end_state, items):
    parts = [f"{course}: {status}" + (f" ({reason})" if reason else "")
             for course, (status, reason) in sorted(items.items())]
    return f"`{end_state}`" + ("<br>" + "<br>".join(parts) if parts else "")


def counters(stack):
    """Compare every stored counter with the enrollment rows it must match."""
    rows = stack.tables["Enrollments"].scan(ConsistentRead=True)["Items"]
    courses = [r for r in rows if r["recordType"] != "SUMMARY"]
    problems = []
    for summary in (r for r in rows if r["recordType"] == "SUMMARY"):
        total = sum(c["credits"] for c in courses if c["studentSemester"] == summary["studentSemester"])
        if total != summary["totalCredits"]:
            problems.append(f"{summary['studentSemester']}: {summary['totalCredits']} != {total}")
    sections = [r for r in stack.tables["Courses"].scan(ConsistentRead=True)["Items"]
                if r["recordType"].startswith("SECTION#")]
    for s in sections:
        count = sum(1 for c in courses if (c["courseId"], c["sectionId"]) == (s["courseId"], s["sectionId"])
                    and c["studentSemester"].endswith("#" + s["semester"]))
        if count != s["enrolledCount"] or count > s["maxCapacity"]:
            problems.append(f"{s['courseId']}-{s['sectionId']}: {s['enrolledCount']} != {count}")
    return len(courses), problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stack", required=True)
    stack = Stack(parser.parse_args().stack)

    # Two files that the EventBridge rule must ignore.
    ignored = [f"incoming/{stack.run}/notes.txt", f"other/{stack.run}/request.json"]
    for key in ignored:
        stack.upload(key, b"{}")

    def run_chain(chain):
        return [stack.run_case(case) for case in chain]

    # Four chains at a time stay within a Lambda concurrency quota of 10 (with retries).
    with ThreadPoolExecutor(4) as pool:
        results = [r for chain in pool.map(run_chain, CHAINS) for r in chain]
    results.sort(key=lambda r: (ORDER.get(r["scenario"], 99), r["file"]))
    enrollments, problems = counters(stack)
    started = [k for k in ignored if stack.executions(k)]

    lines = ["# Test results on AWS", "",
             f"Run `{stack.run}`, produced by [scripts/run_scenarios.py](../scripts/run_scenarios.py). "
             "Each request file was uploaded to S3, and EventBridge started the workflow.", "",
             "| Test | Input | Expected | Actual | Failed attempts | Duration | Result |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        errors = "<br>".join(f"{r['errors'].count(e)} × {e}" for e in sorted(set(r["errors"]))) or "0"
        lines.append(f"| {r['scenario']} | [{r['file']}](../tests/requests/{r['file']}.json) | "
                     f"{describe(*r['expected'])} | {describe(*r['actual'])} | {errors} | "
                     f"{r['seconds']} s | {'PASS' if r['passed'] else '**FAIL**'} |")
    lines += ["", "**Checks after the run**", "",
              f"- Counters match the {enrollments} enrollment rows, and no section is above its capacity: "
              + ("PASS" if not problems else "**FAIL** " + "; ".join(problems)),
              "- The event rule ignored a `.txt` file and a file outside `incoming/`: "
              + ("PASS" if not started else "**FAIL**"), ""]
    (ROOT / "docs" / "test-results.md").write_text("\n".join(lines))
    print("\n".join(lines))
    raise SystemExit(0 if all(r["passed"] for r in results) and not problems and not started else 1)


if __name__ == "__main__":
    main()
