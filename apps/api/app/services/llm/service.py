"""Single provider-agnostic LLMService behind pluggable provider adapters with privacy & audit guardrails."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import json
import uuid
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.audit import record_audit
from app.core.privacy import assert_no_protected_attributes
from app.models.core import User


@dataclass(frozen=True)
class LLMSuggestion:
    """Structured AI suggestion contract — humans always make the final decision."""

    suggestion: str
    reasoning: str
    confidence: float
    provider: str
    model: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    requires_human_decision: bool = True


class LLMProviderAdapter(ABC):
    """Provider adapter interface for swappable LLM backends."""

    provider_name: str

    @abstractmethod
    def complete_json(self, *, system_prompt: str, user_payload: dict[str, Any], model: str) -> dict[str, Any]:
        """Generate a structured JSON response from the underlying provider."""


class OpenAIAdapter(LLMProviderAdapter):
    provider_name = "openai"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def complete_json(self, *, system_prompt: str, user_payload: dict[str, Any], model: str) -> dict[str, Any]:
        response = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(user_payload)},
                ],
                "temperature": 0.2,
            },
            timeout=30.0,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return json.loads(content)


class AnthropicAdapter(LLMProviderAdapter):
    provider_name = "anthropic"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def complete_json(self, *, system_prompt: str, user_payload: dict[str, Any], model: str) -> dict[str, Any]:
        response = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self._api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 1200,
                "system": system_prompt + "\nReturn valid JSON only.",
                "messages": [{"role": "user", "content": json.dumps(user_payload)}],
            },
            timeout=30.0,
        )
        response.raise_for_status()
        content = response.json()["content"][0]["text"]
        return json.loads(content)


class GeminiAdapter(LLMProviderAdapter):
    provider_name = "gemini"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def complete_json(self, *, system_prompt: str, user_payload: dict[str, Any], model: str) -> dict[str, Any]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={self._api_key}"
        response = httpx.post(
            url,
            json={
                "systemInstruction": {"parts": [{"text": system_prompt + "\nReturn valid JSON only."}]},
                "contents": [{"parts": [{"text": json.dumps(user_payload)}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
            },
            timeout=30.0,
        )
        response.raise_for_status()
        text_out = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text_out)


class DeterministicLocalAdapter(LLMProviderAdapter):
    """Grounded deterministic adapter for offline dev, automated tests, and demos without external API keys."""

    provider_name = "mock"

    def complete_json(self, *, system_prompt: str, user_payload: dict[str, Any], model: str) -> dict[str, Any]:
        task = user_payload.get("task", "general")
        if task == "policy_qa":
            chunks = user_payload.get("retrieved_chunks", [])
            if not chunks:
                return {
                    "suggestion": "I could not find relevant guidance in the uploaded HR policy documents to answer that question. Please consult HR directly.",
                    "reasoning": "No uploaded HR policy chunks met the relevance threshold; refusing to speculate.",
                    "confidence": 0.0,
                    "evidence": [],
                }
            top = chunks[0]
            return {
                "suggestion": f"Based on {top.get('title', 'uploaded HR policy')}, {top.get('excerpt', '').strip()}",
                "reasoning": f"Grounded strictly in {len(chunks)} retrieved policy excerpt(s) matching the query.",
                "confidence": min(0.95, max(0.55, float(top.get("score", 0.78)))),
                "evidence": chunks[:3],
            }
        if task == "review_draft":
            goals = user_payload.get("goals", [])
            feedback = user_payload.get("feedback", [])
            avg_progress = (
                round(sum(float(g.get("progress_pct", 0)) for g in goals) / len(goals), 1) if goals else 0.0
            )
            return {
                "suggestion": (
                    f"Draft Summary (Manager Edit Required): Across {len(goals)} tracked OKR(s) with an average "
                    f"completion of {avg_progress}% and {len(feedback)} feedback entry(ies), the employee demonstrated "
                    "measurable progress against role expectations. Recommended manager focus areas: validate key "
                    "result outcomes, incorporate qualitative context from 1:1 conversations, and calibrate growth goals."
                ),
                "reasoning": "Synthesized strictly from authorized non-protected OKRs, shared feedback, self-assessment, and shared 1:1 notes.",
                "confidence": 0.82,
                "evidence": [{"goals_count": len(goals), "feedback_count": len(feedback), "avg_progress_pct": avg_progress}],
            }
        if task == "resume_match":
            required = [str(s).lower() for s in user_payload.get("required_skills", [])]
            resume_text = str(user_payload.get("anonymized_resume_text", "")).lower()
            matched = [s for s in required if s in resume_text]
            missing = [s for s in required if s not in resume_text]
            score = round((len(matched) / len(required)) * 100, 1) if required else 70.0
            return {
                "suggestion": f"Skill alignment score: {score}/100 (AI suggestion only — human hiring review required).",
                "reasoning": (
                    f"Matched {len(matched)}/{len(required)} required skills on anonymized resume "
                    f"(matched: {', '.join(matched) or 'none'}; gaps to probe in interview: {', '.join(missing) or 'none'})."
                ),
                "confidence": 0.85,
                "evidence": [{"matched_skills": matched, "missing_skills": missing, "score": score}],
                "metadata": {"score": score, "matched_skills": matched, "missing_skills": missing},
            }
        if task == "retention_insight":
            factors = user_payload.get("contributing_factors", [])
            top_signals = ", ".join(f.get("signal", "signal") for f in factors[:3]) or "stable organizational metrics"
            return {
                "suggestion": (
                    f"Team-level signals highlight {top_signals}. Consider reviewing workload balance, "
                    "1:1 cadence, and career progression clarity with the team."
                ),
                "reasoning": "Generated strictly from aggregated team-level non-protected signals (group size >= 5).",
                "confidence": 0.8,
                "evidence": factors[:3],
            }
        return {
            "suggestion": "Structured suggestion generated.",
            "reasoning": "Processed authorized non-protected context via deterministic local adapter.",
            "confidence": 0.75,
            "evidence": [],
        }


class LLMService:
    """Single entrypoint for all LLM calls across PeopleOS."""

    def __init__(self, adapter: LLMProviderAdapter | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self.model = model or settings.llm_model
        if adapter is not None:
            self.adapter = adapter
        else:
            self.adapter = self._build_adapter(settings.llm_provider)

    @staticmethod
    def _build_adapter(provider_name: str) -> LLMProviderAdapter:
        settings = get_settings()
        normalized = provider_name.strip().lower()
        if normalized == "openai" and settings.openai_api_key:
            return OpenAIAdapter(settings.openai_api_key)
        if normalized == "anthropic" and settings.anthropic_api_key:
            return AnthropicAdapter(settings.anthropic_api_key)
        if normalized == "gemini" and settings.gemini_api_key:
            return GeminiAdapter(settings.gemini_api_key)
        return DeterministicLocalAdapter()

    def suggest(
        self,
        *,
        task: str,
        system_prompt: str,
        payload: dict[str, Any],
        db: Session | None = None,
        actor: User | None = None,
        resource_type: str = "llm_task",
        resource_id: str | uuid.UUID = "none",
        target_person_id: uuid.UUID | None = None,
    ) -> LLMSuggestion:
        """Validate zero protected attributes, invoke provider adapter, and audit the AI suggestion."""
        assert_no_protected_attributes(payload)
        enriched_payload = {"task": task, **payload}
        raw = self.adapter.complete_json(system_prompt=system_prompt, user_payload=enriched_payload, model=self.model)

        suggestion = LLMSuggestion(
            suggestion=str(raw.get("suggestion", "")),
            reasoning=str(raw.get("reasoning", "")),
            confidence=float(raw.get("confidence", 0.0)),
            provider=self.adapter.provider_name,
            model=self.model,
            evidence=list(raw.get("evidence", [])),
            metadata=dict(raw.get("metadata", {})),
            requires_human_decision=True,
        )

        if db is not None:
            record_audit(
                db,
                action="AI_SUGGEST",
                resource_type=resource_type,
                resource_id=str(resource_id),
                actor=actor,
                target_person_id=target_person_id,
                diff={
                    "task": task,
                    "provider": suggestion.provider,
                    "model": suggestion.model,
                    "confidence": suggestion.confidence,
                    "requires_human_decision": True,
                },
            )
        return suggestion


def get_llm_service() -> LLMService:
    return LLMService()
