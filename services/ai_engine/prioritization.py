import json

import httpx
from pydantic import BaseModel, ConfigDict, Field


class Ranking(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    findings: list[int] = Field(min_length=1, max_length=3)


def prioritize(config, findings):
    if not config.llm_base_url or len(findings) < 2:
        return None
    # The provider receives fixed categories and numbers. Case records stay in FinShield.
    facts = [
        {"index": index, "kind": finding["kind"], "count": finding["count"]}
        for index, finding in enumerate(findings)
    ]
    key = config.llm_api_key.get_secret_value() if config.llm_api_key else ""
    try:
        response = httpx.post(
            f"{config.llm_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=6,
            json={
                "model": config.llm_model,
                "temperature": 0,
                "max_tokens": 80,
                "messages": [
                    {
                        "role": "system",
                        "content": "Prioritize up to three observed findings for a fraud analyst. "
                        'Return only JSON in the form {"findings":[0,1]}, using provided indices in priority order.',
                    },
                    {"role": "user", "content": json.dumps(facts)},
                ],
            },
        )
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]
        if message.get("tool_calls"):
            return None
        ranked = Ranking.model_validate_json(message["content"]).findings
        if len(set(ranked)) == len(ranked) and all(0 <= index < len(facts) for index in ranked):
            return ranked
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        pass
    return None
