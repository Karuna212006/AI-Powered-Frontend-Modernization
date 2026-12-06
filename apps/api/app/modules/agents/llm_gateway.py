import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.requirements.models import ModelUsage


@dataclass(frozen=True)
class LLMCompletionResult:
    content: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float


class LLMGateway:
    """
    Configurable LiteLLM / OpenAI-compatible model gateway.
    Supports cloud providers, local Ollama/vLLM endpoints, token budgets, and usage tracking.
    """

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    def is_configured(self) -> bool:
        settings = get_settings()
        return bool(settings.litellm_api_base)

    def status(self) -> dict[str, Any]:
        settings = get_settings()
        return {
            "configured": bool(settings.litellm_api_base),
            "api_base": settings.litellm_api_base,
            "default_model": settings.default_model,
            "token_budget_per_request": settings.token_budget_per_request,
        }

    def chat_json(
        self,
        *,
        db: Session,
        organization_id: uuid.UUID,
        project_id: uuid.UUID,
        change_request_id: uuid.UUID | None,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
    ) -> LLMCompletionResult | None:
        """
        Execute a JSON-formatted completion against LiteLLM gateway when configured.
        Returns None cleanly when no external/local LLM gateway URL is configured.
        """
        settings = get_settings()
        if not settings.litellm_api_base:
            return None

        target_model = model or settings.default_model
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if settings.litellm_api_key:
            headers["Authorization"] = f"Bearer {settings.litellm_api_key}"

        base = settings.litellm_api_base.rstrip("/")
        with httpx.Client(base_url=base, timeout=30.0, transport=self._transport) as client:
            resp = client.post(
                "/chat/completions",
                headers=headers,
                json={
                    "model": target_model,
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
        if resp.status_code >= 400:
            return None

        data = resp.json()
        choices = data.get("choices") or []
        content = str(choices[0]["message"]["content"]) if choices else "{}"
        usage = data.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))
        if prompt_tokens + completion_tokens > settings.token_budget_per_request:
            raise ValueError("LLM token budget exceeded for change request")

        # Conservative default estimate if LiteLLM doesn't return response cost header
        estimated_cost = round((prompt_tokens * 0.00000015) + (completion_tokens * 0.0000006), 6)

        db.add(
            ModelUsage(
                organization_id=organization_id,
                project_id=project_id,
                change_request_id=change_request_id,
                provider="litellm",
                model_name=target_model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                estimated_cost_usd=estimated_cost,
                created_at=datetime.now(UTC),
            )
        )
        return LLMCompletionResult(
            content=content,
            provider="litellm",
            model=target_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_usd=estimated_cost,
        )

    @staticmethod
    def safe_parse_json(raw: str) -> dict[str, Any] | None:
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None
