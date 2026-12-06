import base64
import hashlib
from typing import Any

import httpx
from cryptography.fernet import Fernet

from app.core.config import get_settings


class FigmaIntegrationError(Exception):
    """Raised when Figma API communication or credentials fail."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _fernet() -> Fernet:
    secret = get_settings().jwt_secret_key.encode("utf-8")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret).digest())
    return Fernet(key)


def encrypt_figma_token(raw_token: str) -> str:
    return _fernet().encrypt(raw_token.encode("utf-8")).decode("ascii")


def decrypt_figma_token(encrypted: str) -> str:
    return _fernet().decrypt(encrypted.encode("ascii")).decode("utf-8")


class FigmaClient:
    """Authorized Figma REST API v1 client."""

    def __init__(self, *, api_base_url: str | None = None, transport: httpx.BaseTransport | None = None) -> None:
        settings = get_settings()
        self._base_url = (api_base_url or settings.figma_api_base_url).rstrip("/")
        self._transport = transport

    def _request(self, method: str, path: str, *, access_token: str, params: dict[str, Any] | None = None) -> Any:
        with httpx.Client(base_url=self._base_url, timeout=15.0, transport=self._transport) as client:
            response = client.request(
                method,
                path,
                headers={"X-Figma-Token": access_token},
                params=params,
            )
        if response.status_code >= 400:
            detail = "Figma API request failed"
            try:
                body = response.json()
                detail = str(body.get("err") or body.get("message") or detail)
            except Exception:
                pass
            mapped = 401 if response.status_code in {401, 403} else 404 if response.status_code == 404 else 502
            raise FigmaIntegrationError(f"Figma API ({response.status_code}): {detail}", status_code=mapped)
        return response.json()

    def get_me(self, access_token: str) -> dict[str, Any]:
        return self._request("GET", "/me", access_token=access_token)

    def get_file(self, access_token: str, file_key: str, *, depth: int = 2) -> dict[str, Any]:
        return self._request("GET", f"/files/{file_key}", access_token=access_token, params={"depth": depth})

    def get_nodes(self, access_token: str, file_key: str, node_ids: list[str]) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/files/{file_key}/nodes",
            access_token=access_token,
            params={"ids": ",".join(node_ids)},
        )

    def get_file_styles(self, access_token: str, file_key: str) -> dict[str, Any]:
        return self._request("GET", f"/files/{file_key}/styles", access_token=access_token)

    def get_node_images(self, access_token: str, file_key: str, node_ids: list[str]) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/images/{file_key}",
            access_token=access_token,
            params={"ids": ",".join(node_ids), "format": "png", "scale": 2},
        )
