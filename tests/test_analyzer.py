import sys
import types
from types import SimpleNamespace as NS

from audit_agent.config import Config
from audit_agent.document import build_document

GOOD = '<result>{"group_a": [], "group_b": [], "partial_read": false}</result>'


class FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.message


def _msg(text, stop="end_turn"):
    return NS(stop_reason=stop, content=[NS(type="text", text=text)])


def _analyzer(monkeypatch, replies):
    calls = []

    class FakeClient:
        def __init__(self, api_key):
            self.messages = NS(stream=self.stream)

        def stream(self, **kw):
            calls.append(kw)
            return FakeStream(replies.pop(0))

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=FakeClient))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    from audit_agent.analyzer import Analyzer

    return Analyzer(Config.from_env(need_google=False)), calls


def test_pause_turn_and_repair(monkeypatch):
    analyzer, calls = _analyzer(
        monkeypatch, [_msg("ищу стандарты", "pause_turn"), _msg("без JSON"), _msg(GOOD)]
    )
    doc = build_document("a.txt", "text/plain", "текст".encode())
    doc.partial, doc.notes = True, ["Текст обрезан."]
    result = analyzer.analyze(doc)
    assert len(calls) == 3
    assert calls[0]["tools"][0]["type"] == "web_search_20250305"
    assert result.partial_read and "Текст обрезан." in result.partial_note
