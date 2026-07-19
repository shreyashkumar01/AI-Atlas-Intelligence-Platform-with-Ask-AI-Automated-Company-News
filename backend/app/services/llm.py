"""
Thin wrapper around the Anthropic Messages API, with a MOCK mode that needs no
API key. Mock mode lets you develop/demo/test Ask AI, discovery extraction,
and the eval harness with zero cost and zero network dependency; flip it off
by setting ANTHROPIC_API_KEY (and LLM_MOCK_MODE=false) to use the real model.
"""
from __future__ import annotations

from ..config import get_settings

settings = get_settings()

try:
    import anthropic
    _ANTHROPIC_AVAILABLE = True
except ImportError:
    _ANTHROPIC_AVAILABLE = False


class LLMError(Exception):
    pass


def _mock_mode_active() -> bool:
    return settings.llm_mock_mode or not settings.anthropic_api_key or not _ANTHROPIC_AVAILABLE


def complete(system_prompt: str, user_prompt: str, max_tokens: int = 1000) -> str:
    """Single-turn completion. Returns raw text. Callers (ask_service,
    discovery) are responsible for parsing structure out of the text if
    they asked for JSON."""
    if _mock_mode_active():
        return _mock_complete(system_prompt, user_prompt)

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    try:
        resp = client.messages.create(
            model=settings.llm_model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
    except Exception as e:  # noqa: BLE001 -- surface any SDK/network error uniformly
        raise LLMError(f"Anthropic API call failed: {e}") from e

    parts = [block.text for block in resp.content if getattr(block, "type", None) == "text"]
    return "\n".join(parts).strip()


def _mock_complete(system_prompt: str, user_prompt: str) -> str:
    """Deterministic, template-based stand-in for the real model. It doesn't
    reason -- it just extracts what's in the provided context so the
    grounding/refusal/citation *mechanics* can be tested without a live LLM.

    Behaviour, keyed off markers we control in ask_service.py / discovery.py:
      - If the prompt contains our "NO_CONTEXT_MARKER", return the refusal
        string ask_service.py expects.
      - If it's an Ask-AI-style prompt (contains "[S1]" style source labels),
        do a naive best-effort answer: pick the source whose content shares
        the most keyword overlap with the question, quote its key facts, and
        cite it.
      - If it's a discovery-extraction prompt (contains "Return ONLY a JSON
        array"), return an empty JSON array -- i.e. the safe, non-hallucinating
        default when there's no real LLM to do grounded extraction. Real
        candidates require a real LLM call in this mock; this keeps the mock
        honest rather than inventing companies.
    """
    if "NO_CONTEXT_MARKER" in system_prompt and "NO_CONTEXT_MARKER" in user_prompt:
        return "I don't have that information in my knowledge base."

    if "Return ONLY a JSON array" in system_prompt:
        # Mock mode never invents candidates -- see docstring. This is
        # intentional: it forces you to notice discovery needs a real key
        # rather than silently faking plausible-looking companies.
        return "[]"

    if "[S" in user_prompt:
        return _mock_answer_from_sources(user_prompt)

    return "[mock LLM response -- set ANTHROPIC_API_KEY for a real answer]"


def _mock_answer_from_sources(user_prompt: str) -> str:
    import re
    blocks = re.findall(r"\[S(\d+)\]\s*(.*?)(?=\[S\d+\]|\Z)", user_prompt, flags=re.S)
    question_match = re.search(r"Question:\s*(.*)", user_prompt)
    question = question_match.group(1).strip() if question_match else ""
    if not blocks:
        return "I don't have that information in my knowledge base."

    q_tokens = set(re.findall(r"[a-zA-Z0-9]+", question.lower()))

    def overlap(text: str) -> int:
        t_tokens = set(re.findall(r"[a-zA-Z0-9]+", text.lower()))
        return len(q_tokens & t_tokens)

    best_idx, best_text = max(blocks, key=lambda b: overlap(b[1]))
    snippet = best_text.strip()
    if len(snippet) > 400:
        snippet = snippet[:400].rsplit(" ", 1)[0] + "..."
    return f"Based on the available records: {snippet} [S{best_idx}]"
