"""Report: combine the statistics and store the summary in S3."""
import json
import os

import boto3

from common import db
from common.runtime import operation


@operation("GenerateReport")
def handler(event):
    sections = event["sectionStats"]["sections"]
    generated_at = event.get("generatedAt") or db.now()
    report = {
        "generatedAt": generated_at,
        "semester": event["semester"],
        "period": "SEMESTER_TO_DATE",
        "registrations": event["registrationStats"],
        "sections": sections,
        "fullSections": [f"{s['courseId']}-{s['sectionId']}" for s in sections
                         if s["remainingCapacity"] == 0],
    }
    # The key comes from the workflow start time, so a retry overwrites the same file.
    key = f"reports/{event['semester']}/report-{generated_at.replace(':', '-')}.json"
    boto3.client("s3").put_object(
        Bucket=os.environ["REPORTS_BUCKET"], Key=key,
        Body=json.dumps(report, indent=2).encode(), ContentType="application/json")
    return {"reportKey": key, "totalProcessed": report["registrations"]["totalProcessed"]}
