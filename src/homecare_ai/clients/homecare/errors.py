"""Transport statuses returned by verified HomeCare Gateway reads."""

from enum import StrEnum


class ReadStatus(StrEnum):
    OK = "OK"
    EMPTY = "EMPTY"
    NEED_INPUT = "NEED_INPUT"
    INVALID = "INVALID"
    REAUTH_REQUIRED = "REAUTH_REQUIRED"
    INACCESSIBLE = "INACCESSIBLE"
    UNAVAILABLE = "UNAVAILABLE"
