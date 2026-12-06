"""Llamada mínima a Claude u OpenAI. Devuelve None si falla (el bot usa textos de reserva)."""
import logging

import httpx

from .config import Config

log = logging.getLogger(__name__)


async def complete(cfg: Config, system: str, user: str, max_tokens: int = 400) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=45) as c:
            if cfg.ai_provider == "openai":
                if not cfg.openai_key:
                    return None
                r = await c.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {cfg.openai_key}"},
                    json={
                        "model": cfg.openai_model,
                        "max_tokens": max_tokens,
                        "temperature": 1.0,
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                    },
                )
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()

            if not cfg.anthropic_key:
                return None
            r = await c.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": cfg.anthropic_key, "anthropic-version": "2023-06-01"},
                json={
                    "model": cfg.anthropic_model,
                    "max_tokens": max_tokens,
                    "temperature": 1.0,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
            )
            r.raise_for_status()
            return "".join(b.get("text", "") for b in r.json()["content"]).strip()
    except Exception as e:
        log.warning("IA falló: %s", e)
        return None
