import json
import logging
import re
import time
from typing import Any

import google.generativeai as genai

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def _configure_gemini() -> None:
    if settings.GEMINI_API_KEY:
        genai.configure(api_key=settings.GEMINI_API_KEY)


def _extract_json(text: str) -> Any:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def _call_gemini_with_retry(prompt: str) -> tuple[Any | None, str | None, bool]:
    if not settings.GEMINI_API_KEY:
        logger.warning("GEMINI_API_KEY not set; skipping Gemini call.")
        return None, None, True

    _configure_gemini()
    model = genai.GenerativeModel(settings.GEMINI_MODEL)
    last_error: str | None = None

    for attempt in range(settings.GEMINI_MAX_RETRIES):
        try:
            response = model.generate_content(
                prompt,
                generation_config=genai.GenerationConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                ),
            )
            raw_text = response.text or ""
            parsed = _extract_json(raw_text)
            return parsed, raw_text, False
        except Exception as exc:
            last_error = str(exc)
            logger.warning("Gemini call failed (attempt %s/%s): %s", attempt + 1, settings.GEMINI_MAX_RETRIES, exc)
            if attempt < settings.GEMINI_MAX_RETRIES - 1:
                delay = settings.GEMINI_RETRY_BASE_DELAY * (2**attempt)
                time.sleep(delay)

    return None, last_error, True


def classify_transactions_batch(batch: list[dict[str, Any]]) -> tuple[list[dict[str, Any]] | None, str | None, bool]:
    categories = ", ".join(settings.ALLOWED_CATEGORIES)
    prompt = f"""You are a financial transaction classifier. Classify each transaction into exactly one category.

Allowed categories: {categories}

Return JSON only in this exact format:
{{
  "classifications": [
    {{"txn_id": "<txn_id>", "category": "<category>"}}
  ]
}}

Transactions:
{json.dumps(batch, indent=2)}
"""
    result, raw, failed = _call_gemini_with_retry(prompt)
    if failed or not result:
        return None, raw, True

    classifications = result.get("classifications", [])
    return classifications, raw, False


def generate_narrative_summary(transactions: list[dict[str, Any]], anomaly_count: int) -> tuple[dict | None, str | None, bool]:
    prompt = f"""You are a financial analyst. Analyze the following transaction data and return JSON only.

Required JSON structure:
{{
  "total_spend_by_currency": {{"INR": 0, "USD": 0}},
  "top_3_merchants": ["merchant1", "merchant2", "merchant3"],
  "anomaly_count": {anomaly_count},
  "narrative": "Brief narrative summary of spending patterns and risks.",
  "risk_level": "low"
}}

risk_level must be one of: low, medium, high

Transactions:
{json.dumps(transactions, indent=2)}
"""
    result, raw, failed = _call_gemini_with_retry(prompt)
    if failed or not result:
        return None, raw, True
    return result, raw, False
