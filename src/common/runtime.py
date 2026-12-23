"""Wrapper shared by all handlers: logging, error classification, fault injection."""
import functools
import json
import os

from botocore.exceptions import ClientError, ConnectionError as BotoConnectionError, HTTPClientError

from common.errors import ConcurrentUpdateError, PermanentServiceError, TransientServiceError

TRANSIENT_CODES = {
    "InternalServerError", "InternalError", "ServiceUnavailable", "SlowDown",
    "ProvisionedThroughputExceededException", "RequestLimitExceeded",
    "ThrottlingException", "Throttling", "TransactionConflictException",
    "TransactionInProgressException", "RequestTimeout",
}


def log(message, **fields):
    print(json.dumps({"message": message, **fields}, default=str))


def _inject_fault(operation, event):
    """Test aid for T9/T10. Active only when ENABLE_FAULT_INJECTION is "true".

    The workflow passes its own retry counter, so no state is kept here.
    """
    if os.environ.get("ENABLE_FAULT_INJECTION") != "true":
        return
    fault = (event.get("request") or {}).get("testFault")
    if not fault or fault["operation"] != operation:
        return
    if fault["type"] == "PERMANENT":
        raise PermanentServiceError(f"Injected permanent failure in {operation}")
    if int(event.get("retryCount", 0)) < fault["failTimes"]:
        raise TransientServiceError(f"Injected temporary failure in {operation}")


def operation(name):
    def decorate(func):
        @functools.wraps(func)
        def handler(event, context=None):
            registration_id = (event.get("request") or {}).get("registrationId")
            log("start", operation=name, registrationId=registration_id,
                retryCount=event.get("retryCount", 0))
            try:
                _inject_fault(name, event)
                result = func(event)
            except (TransientServiceError, ConcurrentUpdateError, PermanentServiceError) as err:
                log("error", operation=name, registrationId=registration_id,
                    errorType=type(err).__name__, error=str(err))
                raise
            except (BotoConnectionError, HTTPClientError) as err:
                log("error", operation=name, registrationId=registration_id, error=str(err))
                raise TransientServiceError(str(err)) from err
            except ClientError as err:
                code = err.response["Error"]["Code"]
                log("error", operation=name, registrationId=registration_id, errorCode=code, error=str(err))
                kind = TransientServiceError if code in TRANSIENT_CODES else PermanentServiceError
                raise kind(f"{code}: {err}") from err
            log("done", operation=name, registrationId=registration_id)
            return result
        return handler
    return decorate
