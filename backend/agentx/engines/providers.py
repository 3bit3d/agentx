"""Provider catalog and engine factory.

``kind`` describes capability, not vendor: ``cli`` engines run their own agent loop on the
user's subscription; ``api`` engines get the AgentX tool loop.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from agentx.engines import cli_login
from agentx.engines.anthropic_api import AnthropicEngine
from agentx.engines.base import EngineError
from agentx.engines.cli import ClaudeCodeEngine, CodexEngine, find_binary
from agentx.engines.demo import DemoEngine
from agentx.engines.openai_compat import OpenAICompatEngine


@dataclass(frozen=True)
class ProviderDef:
    id: str
    name: str
    kind: str  # cli | api | local
    models: list[str]
    base_url: str = ""
    needs_key: bool = True
    key_url: str = ""
    binary: str = ""
    description: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


PROVIDERS: list[ProviderDef] = [
    ProviderDef("claude-cli", "Claude Code", "cli", ["sonnet", "opus", "fable", "haiku", "claude-opus-5-5",
                                                       "claude-fable-5-2", "claude-sonnet-5-5", "claude-haiku-5-5"], needs_key=False, binary="claude",
                description="Dùng gói Claude Pro/Max qua Claude Code CLI chính chủ. Có sẵn shell, web và sub-agent."),
    ProviderDef("codex-cli", "ChatGPT (Codex)", "cli", ["default"], needs_key=False, binary="codex",
                description="Dùng gói ChatGPT qua Codex CLI chính chủ. “default” là model Codex chọn cho tài khoản của bạn."),
    ProviderDef("anthropic-api", "Anthropic API", "api",
                ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"], base_url="https://api.anthropic.com",
                key_url="https://console.anthropic.com/settings/keys",
                description="Gọi thẳng API của Anthropic, tính tiền theo token."),
    ProviderDef("openai", "OpenAI API", "api", ["gpt-5.5", "gpt-5.5-mini", "gpt-4.1"],
                base_url="https://api.openai.com/v1", key_url="https://platform.openai.com/api-keys",
                description="Gọi thẳng API của OpenAI, tính tiền theo token."),
    ProviderDef("gemini", "Google Gemini", "api", ["gemini-2.5-pro", "gemini-2.5-flash"],
                base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                key_url="https://aistudio.google.com/apikey",
                description="Gemini qua cổng tương thích OpenAI. Có hạn mức miễn phí."),
    ProviderDef("openrouter", "OpenRouter", "api",
                ["anthropic/claude-sonnet-5.5", "openai/gpt-5.5", "google/gemini-2.5-pro", "deepseek/deepseek-chat"],
                base_url="https://openrouter.ai/api/v1", key_url="https://openrouter.ai/keys",
                description="Một key dùng được hàng trăm model của nhiều hãng."),
    ProviderDef("groq", "Groq", "api", ["llama-3.3-70b-versatile", "openai/gpt-oss-120b"],
                base_url="https://api.groq.com/openai/v1", key_url="https://console.groq.com/keys",
                description="Model mã nguồn mở, tốc độ rất nhanh."),
    ProviderDef("deepseek", "DeepSeek", "api", ["deepseek-chat", "deepseek-reasoner"],
                base_url="https://api.deepseek.com/v1", key_url="https://platform.deepseek.com/api_keys",
                description="Model giá rẻ, mạnh về lập trình và suy luận."),
    ProviderDef("xai", "xAI Grok", "api", ["grok-4", "grok-4-fast", "grok-code-fast-1"],
                base_url="https://api.x.ai/v1", key_url="https://console.x.ai",
                description="Model Grok của xAI, qua cổng tương thích OpenAI."),
    ProviderDef("ollama-cloud", "Ollama Cloud", "api", ["gpt-oss:120b", "qwen3-coder:480b", "deepseek-v3.1:671b"],
                base_url="https://ollama.com/v1", key_url="https://ollama.com/settings/keys",
                description="Model mã nguồn mở rất lớn chạy trên máy chủ của Ollama, không cần máy mạnh."),
    ProviderDef("ollama-local", "Ollama (máy này)", "local", ["llama3.2", "qwen2.5"],
                base_url="http://127.0.0.1:11434/v1", needs_key=False,
                description="Chạy model ngay trên máy, không gửi dữ liệu ra ngoài."),
    ProviderDef("openai-compat", "Endpoint tương thích OpenAI", "api", [], base_url="",
                description="Bất kỳ máy chủ nào hỗ trợ /chat/completions (LM Studio, vLLM, LiteLLM…)."),
    ProviderDef("anthropic-compat", "Endpoint tương thích Anthropic", "api", [], base_url="",
                description="Máy chủ nói chuẩn Messages của Anthropic (MiniMax, Kimi, GLM của Z.ai, proxy riêng…). "
                            "Điền base URL (không kèm /v1/messages) và key."),
    ProviderDef("demo", "Demo (offline)", "local", ["demo"], needs_key=False,
                description="Engine thử nghiệm có sẵn, dùng thử app khi chưa có model."),
]
BY_ID = {p.id: p for p in PROVIDERS}

# How hard the model thinks, per provider (the levels it accepts, low to high). Others have no such setting.
ALL_EFFORTS = ["low", "medium", "high", "xhigh", "max"]
EFFORTS: dict[str, list[str]] = {
    "claude-cli": ALL_EFFORTS,                         # claude --effort
    "codex-cli": ["low", "medium", "high", "xhigh"],   # codex -c model_reasoning_effort
    "anthropic-api": ALL_EFFORTS,                      # output_config.effort
    "openai": ["low", "medium", "high"],               # reasoning_effort
    "gemini": ["low", "medium", "high"],               # reasoning_effort (OpenAI-compatible endpoint)
    "openrouter": ["low", "medium", "high"],           # reasoning.effort
}


def effort_for(provider: str, effort: str) -> str:
    """The level to send: '' when the provider has none, else the nearest level it accepts (never above)."""
    levels = EFFORTS.get(provider) or []
    if not effort or not levels or effort not in ALL_EFFORTS:
        return ""
    want = ALL_EFFORTS.index(effort)
    return [lv for lv in levels if ALL_EFFORTS.index(lv) <= want][-1] if want >= ALL_EFFORTS.index(levels[0]) else levels[0]


def provider_status(pdef: ProviderDef, conf: dict[str, Any], listed: dict[str, Any] | None = None) -> dict[str, Any]:
    """``listed``: what the provider last said about its models ({models, at, error}), see model_list."""
    data = asdict(pdef)
    listed = listed or {}
    if listed.get("models"):
        data["models"] = listed["models"]
    data["models_at"] = listed.get("at", 0)
    data["models_error"] = listed.get("error", "")
    if pdef.kind == "cli":
        st = cli_login.status(pdef.binary)
        data["installed"], data["logged_in"], data["login_detail"] = st["installed"], st["logged_in"], st.get("detail", "")
        # unknown (old CLI, slow check) counts as ready: the engine itself reports a missing login
        data["ready"] = st["installed"] and st["logged_in"] is not False
        data["status"] = ("chưa cài" if not st["installed"] else "chưa đăng nhập" if st["logged_in"] is False
                          else "đã đăng nhập" if st["logged_in"] else "đã cài")
    elif pdef.needs_key:
        data["ready"] = bool(conf.get("api_key"))
        data["status"] = "đã có key" if data["ready"] else "chưa có key"
    elif pdef.id == "ollama-local" and listed.get("error"):
        data["ready"] = False
        data["status"] = "chưa chạy"
    else:
        data["ready"] = True
        data["status"] = "sẵn sàng"
    data["efforts"] = EFFORTS.get(pdef.id, [])
    data["configured_base_url"] = conf.get("base_url", "")
    data["custom_models"] = conf.get("models", [])
    return data


def build_engine(provider: str, model: str, providers_conf: dict[str, dict[str, Any]], effort: str = ""):
    pdef = BY_ID.get(provider)
    if not pdef:
        raise EngineError(f"Không có nhà cung cấp: {provider}")
    conf = providers_conf.get(provider, {})
    model = model or (pdef.models[0] if pdef.models else "")
    effort = effort_for(provider, effort)
    if provider == "claude-cli":
        return ClaudeCodeEngine(model, effort=effort)
    if provider == "codex-cli":
        return CodexEngine(model, effort=effort)
    if provider == "demo":
        return DemoEngine(model)
    key = conf.get("api_key", "")
    if pdef.needs_key and not key and provider not in ("openai-compat", "anthropic-compat"):
        raise EngineError(f"{pdef.name}: chưa có API key. Thêm ở trang Mô hình AI.")
    base = conf.get("base_url") or pdef.base_url
    if not base:
        raise EngineError(f"{pdef.name}: thiếu base URL")
    if not model:
        raise EngineError(f"{pdef.name}: chưa có model. Thêm tên model ở trang Mô hình AI.")
    if provider == "anthropic-api":
        return AnthropicEngine(model, key, base, effort=effort)
    if provider == "anthropic-compat":
        return AnthropicEngine(model, key, base)
    return OpenAICompatEngine(provider, model, base, key, effort=effort)
