"""AI coding provider modules for codexbar-linux."""

from .codex import fetch_codex_usage
from .claude import fetch_claude_usage
from .claude_api import fetch_claude_api_usage
from .gemini import fetch_gemini_usage
from .gemini_api import fetch_gemini_api_usage
from .kiro import fetch_kiro_usage
from .openai_api import fetch_openai_api_usage
from .zen import fetch_zen_usage

PROVIDERS = {
    "codex": fetch_codex_usage,
    "claude": fetch_claude_usage,
    "claude-api": fetch_claude_api_usage,
    "gemini": fetch_gemini_usage,
    "gemini-api": fetch_gemini_api_usage,
    "kiro": fetch_kiro_usage,
    "openai-api": fetch_openai_api_usage,
    "zen": fetch_zen_usage,
}
