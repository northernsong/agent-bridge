"""Shared error type with CLI/REST exit codes."""

from __future__ import annotations

from typing import Any, Dict, Optional


class BridgeError(Exception):
    def __init__(
        self,
        error: str,
        message: str,
        exit_code: int = 1,
        http_status: int = 400,
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.exit_code = exit_code
        self.http_status = http_status
        self.extra = extra or {}

    def to_dict(self) -> Dict[str, Any]:
        payload = {"ok": False, "error": self.error, "message": self.message}
        payload.update(self.extra)
        return payload
