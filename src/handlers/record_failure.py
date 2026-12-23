"""Mark a registration as FAILED after an error the workflow could not recover from."""
from common import db
from common.runtime import operation


@operation("RecordFailure")
def handler(event):
    error = event.get("error") or {}
    reason = f"{error.get('Error', 'Unknown')}: {error.get('Cause', '')}"[:1000]
    db.table("REGISTRATIONS").update_item(
        Key={"registrationId": event["request"]["registrationId"], "recordType": "REQUEST"},
        UpdateExpression="SET #s = :failed, processedAt = :now, failureReason = :reason",
        ConditionExpression="executionId = :execution",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={
            ":failed": "FAILED", ":now": db.now(), ":reason": reason,
            ":execution": event["executionId"]},
    )
    return {"status": "FAILED"}
