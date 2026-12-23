"""Report: count the semester's registration requests by result."""
from collections import Counter

from boto3.dynamodb.conditions import Key

from common import db
from common.runtime import operation


def _count(semester):
    rows = db.query_all("REGISTRATIONS", IndexName="semester-index",
                        KeyConditionExpression=Key("semester").eq(semester))
    return Counter(row["status"] for row in rows)


@operation("CollectRegistrationStats")
def handler(event):
    counts = _count(event["semester"])
    approved, partial, rejected = (
        counts["APPROVED"], counts["PARTIALLY_APPROVED"], counts["REJECTED"])
    return {
        "totalProcessed": approved + partial + rejected,
        "fullyApproved": approved,
        "partiallyApproved": partial,
        "rejected": rejected,
        "failedTechnically": counts["FAILED"],
        "stillProcessing": counts["PROCESSING"],
        # Requests without a readable semester belong to no semester; shown separately.
        "rejectedWithoutSemester": _count("UNKNOWN")["REJECTED"],
    }
