"""Persist the result of the registration and of each requested course."""
from common import db
from common.runtime import operation


def overall_status(items):
    statuses = {item["status"] for item in items}
    if "APPROVED" in statuses:
        return "APPROVED" if statuses == {"APPROVED"} else "PARTIALLY_APPROVED"
    return "FAILED" if "FAILED" in statuses else "REJECTED"


@operation("FinalizeRegistration")
def handler(event):
    """Takes either `items` (evaluated courses) or `rejectionReasons` (whole request rejected)."""
    request = event["request"]
    reasons = event.get("rejectionReasons") or []
    if reasons:
        items = [{**c, "status": "REJECTED", "reason": reasons[0]} for c in request["courses"]]
        status = "REJECTED"
    else:
        items = event["items"]
        status = overall_status(items)

    table, timestamp = db.table("REGISTRATIONS"), db.now()
    with table.batch_writer() as batch:
        for item in items:
            row = {
                "registrationId": request["registrationId"],
                "recordType": f"ITEM#{item['index']:02d}",
                "courseId": item["courseId"], "sectionId": item["sectionId"],
                "status": item["status"], "updatedAt": timestamp,
            }
            if item["reason"]:
                row["rejectionReason"] = item["reason"]
            batch.put_item(Item=row)

    # The request row goes last: a final status means that all item rows exist.
    table.update_item(
        Key={"registrationId": request["registrationId"], "recordType": "REQUEST"},
        UpdateExpression="SET #s = :status, processedAt = :now, rejectionReasons = :reasons",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":status": status, ":now": timestamp, ":reasons": reasons},
    )
    return {
        "status": status, "rejectionReasons": reasons,
        "items": [{k: i[k] for k in ("courseId", "sectionId", "status", "reason")} for i in items]}
