"""The factory, and the real SDK clients talking to a local HTTP server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from assistant.model import ask, load_config
from assistant.providers import create_provider
from assistant.providers.anthropic import AnthropicProvider
from assistant.providers.base import ProviderError, Usage
from assistant.providers.openai import OpenAIProvider
from assistant.schema import Answer

OUTPUT = json.dumps(
    {
        "answer_type": "answer",
        "answer": "Sim.",
        "citations": [],
        "clarifying_question": None,
        "escalate_to": None,
    }
)
KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    for key in KEYS:
        monkeypatch.setenv(key, f"{key}-value")


@pytest.fixture
def server():
    """Answers every POST with `server.reply` and records the requests."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.requests.append((self.path, body))
            status, reply = self.server.reply
            data = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    http.requests = []
    http.url = f"http://127.0.0.1:{http.server_port}"
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield http
    http.shutdown()
    http.server_close()


@pytest.fixture
def provider(server, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", server.url)
    monkeypatch.setenv("OPENAI_BASE_URL", server.url)
    return lambda profile: create_provider(load_config("assistant", profile))


def response_reply(status="completed", part=None):
    part = part or {"type": "output_text", "text": OUTPUT, "annotations": []}
    return {
        "id": "x",
        "object": "response",
        "created_at": 1,
        "model": "served-model",
        "status": status,
        "incomplete_details": None if status == "completed" else {"reason": "max_output_tokens"},
        "output": [
            {"id": "r", "type": "reasoning", "summary": []},
            {
                "id": "m",
                "type": "message",
                "role": "assistant",
                "status": status,
                "content": [part],
            },
        ],
        "usage": {
            "input_tokens": 100,
            "output_tokens": 7,
            "total_tokens": 107,
            "input_tokens_details": {"cached_tokens": 80, "cache_write_tokens": 5},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }


def message_reply(stop_reason="end_turn"):
    return {
        "id": "x",
        "type": "message",
        "role": "assistant",
        "model": "served-model",
        "content": [{"type": "text", "text": OUTPUT}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": 10,
            "output_tokens": 7,
            "cache_read_input_tokens": 80,
            "cache_creation_input_tokens": 5,
        },
    }


@pytest.mark.parametrize(
    ("profile", "adapter"),
    [
        (None, AnthropicProvider),
        ("claude-sonnet", AnthropicProvider),
        ("gpt-astra", OpenAIProvider),
        ("gpt-sol", OpenAIProvider),
    ],
)
def test_factory(profile, adapter):
    assert type(create_provider(load_config("assistant", profile))) is adapter


def test_configuration_errors_are_clear(monkeypatch):
    with pytest.raises(ProviderError, match="unknown model profile 'nope'.*claude-opus"):
        load_config("assistant", "nope")
    config = load_config("assistant")
    config.provider = "other"
    with pytest.raises(ProviderError, match="unknown provider 'other'.*anthropic, openai"):
        create_provider(config)
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(ProviderError, match="set OPENAI_API_KEY"):
        create_provider(load_config("assistant", "gpt-sol"))


def test_anthropic_request_and_usage(server, provider):
    server.reply = 200, message_reply()
    reply = ask(provider("claude-opus"), "docs", "question", Answer)
    assert reply.output.answer == "Sim." and reply.model == "served-model"
    assert reply.usage == Usage(input=10, cache_write=5, cache_read=80, output=7)
    path, body = server.requests[0]
    assert path == "/v1/messages"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"


def test_openai_request_and_usage(server, provider):
    server.reply = 200, response_reply()
    reply = ask(provider("gpt-sol"), "docs", "question", Answer)
    assert reply.output.answer == "Sim." and reply.model == "served-model"
    assert reply.usage == Usage(input=15, cache_write=5, cache_read=80, output=7)
    path, body = server.requests[0]
    assert path == "/responses"
    assert body["input"][0]["content"][0]["prompt_cache_breakpoint"] == {"mode": "explicit"}
    assert body["prompt_cache_options"] == {"mode": "explicit"}
    assert body["reasoning"] == {"effort": "medium"}
    assert body["text"]["format"]["strict"] is True
    assert body["store"] is False


def test_openai_refusal(server, provider):
    server.reply = 200, response_reply(part={"type": "refusal", "refusal": "no"})
    reply = ask(provider("gpt-sol"), "s", "u", Answer)
    assert reply.output is None and reply.error == "refusal"


@pytest.mark.parametrize(
    ("profile", "incomplete"),
    [("claude-opus", message_reply("max_tokens")), ("gpt-sol", response_reply("incomplete"))],
)
def test_incomplete_and_failed_responses(profile, incomplete, server, provider):
    server.reply = 200, incomplete
    reply = ask(provider(profile), "s", "u", Answer)
    assert reply.output is None and "max_" in reply.error
    assert reply.cost > 0

    server.reply = 400, {"error": {"type": "invalid_request_error", "message": "bad"}}
    assert "BadRequestError" in ask(provider(profile), "s", "u", Answer).error

    server.reply = 401, {"error": {"type": "authentication_error", "message": "bad key"}}
    with pytest.raises(ProviderError, match="AuthenticationError"):
        ask(provider(profile), "s", "u", Answer)


def test_token_counting(server, provider):
    server.reply = 200, {"input_tokens": 42, "object": "response.input_tokens"}
    assert provider("claude-opus").count_tokens("s", "u", Answer) == 42
    assert provider("gpt-sol").count_tokens("s", "u", Answer) == 42
    paths = [path for path, _ in server.requests]
    assert paths == ["/v1/messages/count_tokens", "/responses/input_tokens"]
