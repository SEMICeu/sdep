"""Business logic exceptions."""

from typing import Any

from .base import SDEPError


class ApplicationValidationError(SDEPError):
    """Raised when business logic validation fails.

    `loc` names the field to fix, e.g. ["body", "areaId"], so the error is not `loc: null`.
    """

    def __init__(
        self,
        message: str,
        details: dict[str, Any] | None = None,
        loc: list[str | int] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.loc = loc


class ResourceNotFoundError(SDEPError):
    """Raised when a requested resource cannot be found."""

    pass


class DuplicateResourceError(ApplicationValidationError):
    """Raised when attempting to create a duplicate resource."""

    pass


class InvalidOperationError(ApplicationValidationError):
    """Raised when an operation is not valid in the current context.

    This exception is raised when:
    - Operation is not allowed in current state
    - User does not have required permissions
    - Operation would violate business rules
    - Operation would create invalid data state
    - Required preconditions are not met
    """

    pass


class MalwareDetectedError(SDEPError):
    """Raised when the malware scanner finds malicious content in an upload."""

    pass


class FieldValidationError(SDEPError):
    """Raised when a request field fails a check that the code runs after parsing.

    Answered like a Pydantic field error (422, `validation_error`, with `loc`), e.g. an
    upload that is not a complete zip: `loc` ["body", "file"]. `status_code` 400 for a
    check that OAuth 2.0 answers with 400 (RFC 6749, section 5.2), e.g. `grant_type`.
    """

    def __init__(
        self, message: str, loc: list[str | int], status_code: int = 422
    ) -> None:
        super().__init__(message)
        self.loc = loc
        self.status_code = status_code
