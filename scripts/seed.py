"""Load the fictional sample data into DynamoDB.

  python scripts/seed.py --stack se4458-registration
  python scripts/seed.py --stack se4458-registration --reset   # DELETES all rows first

Table names are read from the outputs of the CloudFormation stack.
enrolledCount and totalCredits are derived from enrollments.json, so they always match.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import boto3

SEED = Path(__file__).resolve().parent.parent / "data" / "seed"
KINDS = ("Students", "Courses", "Enrollments", "Registrations")


def load(name):
    return json.loads((SEED / f"{name}.json").read_text())


def build_rows():
    rows = {kind: [] for kind in KINDS}
    courses, enrollments = load("courses"), load("enrollments")
    counts = Counter((e["courseId"], e["semester"], e["sectionId"]) for e in enrollments)
    by_id = {c["courseId"]: c for c in courses}

    for student in load("students"):
        history = student.pop("history")
        rows["Students"].append({**student, "recordType": "PROFILE"})
        rows["Students"] += [{"studentId": student["studentId"],
                              "recordType": f"HISTORY#{h['courseId']}", **h} for h in history]
    for course in courses:
        course_id = course["courseId"]
        rows["Courses"].append({"courseId": course_id, "recordType": "META",
                                "name": course["name"], "credits": course["credits"]})
        rows["Courses"] += [{"courseId": course_id, "recordType": f"PREREQ#{p}",
                             "prerequisiteCourseId": p} for p in course["prerequisites"]]
        for section in course["sections"]:
            key = (course_id, section["semester"], section["sectionId"])
            rows["Courses"].append({
                "courseId": course_id, "recordType": f"SECTION#{key[1]}#{key[2]}",
                **section, "enrolledCount": counts[key]})

    credits = Counter()
    for e in enrollments:
        pk, course = f"{e['studentId']}#{e['semester']}", by_id[e["courseId"]]
        section = next(s for s in course["sections"]
                       if (s["semester"], s["sectionId"]) == (e["semester"], e["sectionId"]))
        credits[pk] += course["credits"]
        rows["Enrollments"].append({
            "studentSemester": pk, "recordType": f"COURSE#{e['courseId']}",
            "courseId": e["courseId"], "sectionId": e["sectionId"], "credits": course["credits"],
            "schedule": section["schedule"], "registrationId": "SEED"})
    rows["Enrollments"] += [{"studentSemester": pk, "recordType": "SUMMARY",
                             "totalCredits": total, "version": 1} for pk, total in credits.items()]
    return rows


def clear(table):
    names = [k["AttributeName"] for k in table.key_schema]
    kwargs = {}
    while True:
        page = table.scan(**kwargs)
        with table.batch_writer() as batch:
            for item in page["Items"]:
                batch.delete_item(Key={n: item[n] for n in names})
        if "LastEvaluatedKey" not in page:
            return
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def seed(tables, reset=False):
    """tables: {kind: boto3 Table}"""
    if not reset and tables["Enrollments"].scan(Limit=1)["Items"]:
        raise SystemExit("The tables already hold enrollments; loading would reset the counters. "
                         "Use --reset to delete everything and start again.")
    for kind, rows in build_rows().items():
        if reset:
            clear(tables[kind])
        with tables[kind].batch_writer() as batch:
            for row in rows:
                batch.put_item(Item=row)
        print(f"{kind}: {len(rows)} rows")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stack", required=True)
    parser.add_argument("--reset", action="store_true", help="delete all rows in the four tables first")
    args = parser.parse_args()
    stack = boto3.client("cloudformation").describe_stacks(StackName=args.stack)["Stacks"][0]
    outputs = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
    dynamodb = boto3.resource("dynamodb")
    seed({kind: dynamodb.Table(outputs[f"{kind}Table"]) for kind in KINDS}, args.reset)
