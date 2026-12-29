"""Small, redacted errors suitable for agents and continuous integration."""


def base(schema: str) -> dict:
    return {"schema": schema, "execution": "not-run", "authenticity": "not-established"}


def blocked(report, stage, error):
    """Machine-readable errors without raw archive, path or exception strings."""
    if isinstance(error, FileExistsError):
        code = "output-exists"
    elif isinstance(error, PermissionError):
        code = "permission-denied"
    elif isinstance(error, OSError):
        code = "io-error"
    else:
        code = "invalid-data"
    return {**report, "status": "blocked", "stage": stage, "code": code}
