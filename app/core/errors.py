"""Unified API error type and error body format.

Every error response has the shape:
    {"error": {"code": "...", "message": "..."}}
"""
from __future__ import annotations

from typing import Any


class ApiError(Exception):
    """Application-level error rendered as {"error": {code, message}}."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message

    def body(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message}}


def error_body(code: str, message: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}}
