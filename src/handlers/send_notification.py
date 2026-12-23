"""Create the student's notification (simulated: stored in the database and logged)."""
from common import db
from common.runtime import log, operation


def compose(request, result):
    lines = [f"Registration {request['registrationId']} ({request['semester']}): {result['status']}"]
    lines += [f"Reason: {reason}" for reason in result["rejectionReasons"]]
    for item in result["items"]:
        reason = f" ({item['reason']})" if item["reason"] else ""
        lines.append(f"- {item['courseId']}-{item['sectionId']}: {item['status']}{reason}")
    return "\n".join(lines)


@operation("SendNotification")
def handler(event):
    request = event["request"]
    message = compose(request, event["result"])
    # Fixed key: a retry overwrites the notification instead of adding a second one.
    db.table("REGISTRATIONS").put_item(Item={
        "registrationId": request["registrationId"], "recordType": "NOTIFICATION",
        "studentId": request["studentId"] or "UNKNOWN", "notificationStatus": "SENT",
        "message": message, "sentAt": db.now()})
    log("notification", registrationId=request["registrationId"], text=message)
    return {"notificationStatus": "SENT"}
