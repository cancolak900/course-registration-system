"""Claim the registrationId so that each registration is processed only once."""
import hashlib
import json

from botocore.exceptions import ClientError

from common import db
from common.runtime import operation


def payload_hash(request):
    content = [request["studentId"], request["semester"], request["courses"]]
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


@operation("ClaimRegistration")
def handler(event):
    request, execution_id = event["request"], event["executionId"]
    key = {"registrationId": request["registrationId"], "recordType": "REQUEST"}
    digest = payload_hash(request)
    table = db.table("REGISTRATIONS")
    try:
        table.put_item(
            Item={
                **key,
                "studentId": request["studentId"] or "UNKNOWN",
                "semester": request["semester"] or "UNKNOWN",
                "status": "PROCESSING",
                "receivedAt": db.now(),
                "executionId": execution_id,
                "payloadHash": digest,
                "sourceKey": event.get("sourceKey", ""),
            },
            ConditionExpression="attribute_not_exists(registrationId)",
        )
        return {"claimed": True, "existingStatus": None}
    except ClientError as err:
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise

    existing = db.get_item("REGISTRATIONS", key)
    if existing["executionId"] == execution_id:
        return {"claimed": True, "existingStatus": None}  # retry of this same step

    # A technically failed registration may be uploaded again with the same content.
    try:
        table.update_item(
            Key=key,
            UpdateExpression="SET #s = :processing, executionId = :execution REMOVE failureReason",
            ConditionExpression="#s = :failed AND payloadHash = :hash",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":processing": "PROCESSING", ":failed": "FAILED",
                ":execution": execution_id, ":hash": digest},
        )
        return {"claimed": True, "existingStatus": "FAILED"}
    except ClientError as err:
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    return {"claimed": False, "existingStatus": existing["status"]}
