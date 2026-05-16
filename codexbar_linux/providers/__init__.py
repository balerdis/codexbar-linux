"""AI coding provider modules for codexbar-linux."""

from .codex import fetch_codex_usage
from .claude import fetch_claude_usage
from .gemini import fetch_gemini_usage
from .kiro import fetch_kiro_usage
from .zen import fetch_zen_usage

PROVIDERS = {
    "codex": fetch_codex_usage,
    "claude": fetch_claude_usage,
    "gemini": fetch_gemini_usage,
    "kiro": fetch_kiro_usage,
    "zen": fetch_zen_usage,
}
