"""Report: enrollment and occupancy of each course section in the semester."""
from boto3.dynamodb.conditions import Key

from common import db
from common.runtime import operation


@operation("CollectSectionStats")
def handler(event):
    rows = db.query_all("COURSES", IndexName="semester-index",
                        KeyConditionExpression=Key("semester").eq(event["semester"]))
    sections = []
    for row in rows:
        enrolled, capacity = row["enrolledCount"], row["maxCapacity"]
        sections.append({
            "courseId": row["courseId"], "sectionId": row["sectionId"],
            "maxCapacity": capacity, "enrolledStudents": enrolled,
            "remainingCapacity": max(capacity - enrolled, 0),
            "occupancyPercentage": round(100 * enrolled / capacity, 1) if capacity else 100.0,
        })
    sections.sort(key=lambda s: (s["courseId"], s["sectionId"]))
    return {"sections": sections}
