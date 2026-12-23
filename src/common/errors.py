"""Error types. Step Functions matches Retry/Catch rules on these class names."""


class TransientServiceError(Exception):
    """Temporary failure: the workflow should retry."""


class ConcurrentUpdateError(Exception):
    """Another registration of the same student committed first: retry with fresh data."""


class PermanentServiceError(Exception):
    """Retrying cannot help: the workflow should go to its Catch path."""
