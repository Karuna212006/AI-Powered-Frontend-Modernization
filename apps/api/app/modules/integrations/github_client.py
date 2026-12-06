import base64
import hashlib
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any

import httpx
import jwt

from app.core.config import get_settings


class GitHubIntegrationError(Exception):
    """Raised when GitHub App configuration is missing or GitHub API returns an error."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class CachedInstallationToken:
    token: str
    expires_at: datetime


class GitHubAppService:
    """Secure GitHub App REST client using RS256 App JWTs and short-lived installation tokens."""

    def __init__(
        self,
        *,
        app_id: str | None = None,
        private_key_pem: str | None = None,
        api_base_url: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        settings = get_settings()
        self._app_id = app_id if app_id is not None else settings.github_app_id
        self._private_key_pem = private_key_pem
        self._private_key_path = settings.github_app_private_key_path
        self._inline_key = settings.github_app_private_key
        self._api_base = (api_base_url or settings.github_api_base_url).rstrip("/")
        self._transport = transport
        self._token_cache: dict[int, CachedInstallationToken] = {}
        self._lock = Lock()

    def _load_private_key(self) -> str | None:
        if self._private_key_pem:
            return self._private_key_pem
        if self._inline_key:
            return self._inline_key.replace("\\n", "\n")
        if self._private_key_path:
            path = Path(self._private_key_path)
            if path.is_file():
                return path.read_text(encoding="utf-8")
        return None

    def is_configured(self) -> bool:
        return bool(self._app_id and self._load_private_key())

    def configuration_status(self) -> dict[str, Any]:
        settings = get_settings()
        has_app_id = bool(self._app_id)
        has_key = bool(self._load_private_key())
        return {
            "configured": has_app_id and has_key,
            "has_app_id": has_app_id,
            "has_private_key": has_key,
            "has_webhook_secret": bool(settings.github_webhook_secret),
            "api_base_url": self._api_base,
        }

    def generate_app_jwt(self) -> str:
        """Create a short-lived RS256 JWT identifying the GitHub App."""
        private_key = self._load_private_key()
        if not self._app_id or not private_key:
            raise GitHubIntegrationError(
                "GitHub App credentials are not configured (set GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY_PATH)",
                status_code=503,
            )
        now = datetime.now(UTC)
        payload = {
            "iat": int((now - timedelta(seconds=60)).timestamp()),
            "exp": int((now + timedelta(minutes=9)).timestamp()),
            "iss": str(self._app_id),
        }
        return jwt.encode(payload, private_key, algorithm="RS256")

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self._api_base,
            timeout=15.0,
            transport=self._transport,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "EFTP-Control-Plane/0.1",
            },
        )

    def _request(self, method: str, path: str, *, bearer_token: str, **kwargs: Any) -> Any:
        with self._client() as client:
            response = client.request(
                method,
                path,
                headers={"Authorization": f"Bearer {bearer_token}"},
                **kwargs,
            )
        if response.status_code >= 400:
            detail = "GitHub API request failed"
            try:
                body = response.json()
                detail = body.get("message", detail)
            except Exception:
                pass
            mapped_status = 404 if response.status_code == 404 else 502
            raise GitHubIntegrationError(f"GitHub API ({response.status_code}): {detail}", status_code=mapped_status)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def get_installation(self, installation_id: int) -> dict[str, Any]:
        app_jwt = self.generate_app_jwt()
        return self._request("GET", f"/app/installations/{installation_id}", bearer_token=app_jwt)

    def get_installation_token(self, installation_id: int) -> str:
        """Mint or reuse an in-memory short-lived GitHub App installation token."""
        now = datetime.now(UTC)
        with self._lock:
            cached = self._token_cache.get(installation_id)
            if cached and cached.expires_at > now + timedelta(seconds=60):
                return cached.token

        app_jwt = self.generate_app_jwt()
        data = self._request(
            "POST",
            f"/app/installations/{installation_id}/access_tokens",
            bearer_token=app_jwt,
        )
        token = str(data["token"])
        raw_exp = str(data.get("expires_at", "")).replace("Z", "+00:00")
        expires_at = datetime.fromisoformat(raw_exp) if raw_exp else now + timedelta(minutes=50)
        with self._lock:
            self._token_cache[installation_id] = CachedInstallationToken(token=token, expires_at=expires_at)
        return token

    def build_git_auth_header(self, installation_id: int) -> str:
        """Build an HTTP Basic Authorization header for ephemeral git clone/fetch operations."""
        token = self.get_installation_token(installation_id)
        encoded = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
        return f"AUTHORIZATION: basic {encoded}"

    def list_installation_repositories(self, installation_id: int, *, per_page: int = 50) -> list[dict[str, Any]]:
        token = self.get_installation_token(installation_id)
        data = self._request(
            "GET",
            "/installation/repositories",
            bearer_token=token,
            params={"per_page": per_page},
        )
        return list(data.get("repositories", []))

    def get_repository(self, installation_id: int, owner: str, repo: str) -> dict[str, Any]:
        token = self.get_installation_token(installation_id)
        return self._request("GET", f"/repos/{owner}/{repo}", bearer_token=token)

    def list_branches(self, installation_id: int, owner: str, repo: str) -> list[dict[str, Any]]:
        token = self.get_installation_token(installation_id)
        return list(
            self._request("GET", f"/repos/{owner}/{repo}/branches", bearer_token=token, params={"per_page": 100})
        )

    def list_commits(self, installation_id: int, owner: str, repo: str, branch: str) -> list[dict[str, Any]]:
        token = self.get_installation_token(installation_id)
        return list(
            self._request(
                "GET",
                f"/repos/{owner}/{repo}/commits",
                bearer_token=token,
                params={"sha": branch, "per_page": 25},
            )
        )

    def create_branch(
        self, installation_id: int, owner: str, repo: str, new_branch: str, from_sha: str
    ) -> dict[str, Any]:
        token = self.get_installation_token(installation_id)
        return self._request(
            "POST",
            f"/repos/{owner}/{repo}/git/refs",
            bearer_token=token,
            json={"ref": f"refs/heads/{new_branch}", "sha": from_sha},
        )

    def create_pull_request(
        self,
        installation_id: int,
        owner: str,
        repo: str,
        *,
        title: str,
        body: str,
        head: str,
        base: str,
    ) -> dict[str, Any]:
        token = self.get_installation_token(installation_id)
        return self._request(
            "POST",
            f"/repos/{owner}/{repo}/pulls",
            bearer_token=token,
            json={"title": title, "body": body, "head": head, "base": base},
        )

    def get_pull_request(self, installation_id: int, owner: str, repo: str, pr_number: int) -> dict[str, Any]:
        token = self.get_installation_token(installation_id)
        return self._request(
            "GET",
            f"/repos/{owner}/{repo}/pulls/{pr_number}",
            bearer_token=token,
        )

    def list_pull_request_review_comments(
        self, installation_id: int, owner: str, repo: str, pr_number: int
    ) -> list[dict[str, Any]]:
        token = self.get_installation_token(installation_id)
        return list(
            self._request(
                "GET",
                f"/repos/{owner}/{repo}/pulls/{pr_number}/comments",
                bearer_token=token,
                params={"per_page": 100},
            )
        )

    @staticmethod
    def verify_webhook_signature(payload_body: bytes, signature_header: str | None, secret: str | None) -> bool:
        if not secret or not signature_header or not signature_header.startswith("sha256="):
            return False
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), payload_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature_header)
