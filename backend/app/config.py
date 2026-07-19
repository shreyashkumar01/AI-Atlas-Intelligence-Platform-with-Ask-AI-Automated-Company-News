"""
Centralised configuration. Reads from environment variables / .env.

Design note: every external integration (LLM, news, web search) is optional at
import time. If a key is missing, the corresponding service falls back to a
deterministic MOCK implementation so the rest of the system (directory, RAG
retrieval, admin review UI, "no rebuild" indexing) can be demoed and tested
without any paid API key. This is documented in docs/architecture.md.
"""
import os
from functools import lru_cache

try:
    from pydantic_settings import BaseSettings
except ImportError:  # pydantic v1 fallback
    from pydantic import BaseSettings


class Settings(BaseSettings):
    # Database
    database_url: str = "sqlite:///./atlas.db"

    # LLM
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-4-5"
    llm_mock_mode: bool = False  # forced mock even if a key is present (useful for tests)

    # News sourcing
    news_provider: str = "mock"  # "gnews" | "newsapi" | "mock"
    news_api_key: str = ""
    news_refresh_hours: int = 24

    # Web search / discovery
    web_search_provider: str = "mock"  # "tavily" | "serpapi" | "mock"
    web_search_api_key: str = ""

    # Embeddings
    embedding_model: str = "hashing-vectorizer"  # local, offline, no download required
    embedding_dim: int = 4096

    # Admin
    admin_password: str = "changeme"
    admin_token_secret: str = "dev-secret-change-me"

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    return Settings()
