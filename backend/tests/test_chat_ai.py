"""The chat: conversational fallback without AI, and the AI path with a fact sheet + history."""
from conftest import login_as

import signl.chat as chat_mod


def test_followup_term_is_explained_without_ai(client):
    login_as(client, "stagelight.sessions")
    r = client.post("/api/chat", json={"message": "save prompt?", "history": [
        {"role": "user", "text": "Why did my last Reel get fewer saves?"},
        {"role": "bot", "text": "It had no save prompt."}]}).json
    assert r["intent"] == "glossary" and "Save this for later" in r["answer"]
    assert "more saves" in r["answer"]  # backed by the account's own numbers


def test_strategy_without_ai(client):
    login_as(client, "stagelight.sessions")
    r = client.post("/api/chat", json={"message": "give me a strategy to grow"}).json
    assert r["intent"] == "strategy" and "1." in r["answer"] and "save prompt" in r["answer"]


def test_ai_path_gets_facts_and_history(client, app, monkeypatch):
    seen = {}

    def fake_chat_llm(cfg, messages, system=None, **kw):
        seen["messages"], seen["system"] = messages, system
        return "**Post a soundcheck Reel on Thursday at 7 pm.**"

    monkeypatch.setattr(chat_mod, "chat_llm", fake_chat_llm)
    app.extensions["signl_cfg"].LLM_PROVIDER = "groq"
    login_as(client, "stagelight.sessions")
    r = client.post("/api/chat", json={"message": "what now?", "history": [
        {"role": "user", "text": "hi"}, {"role": "bot", "text": "Hey! Ask me anything."}]}).json
    assert r["intent"] == "ai" and r["answer"].startswith("**Post")
    last = seen["messages"][-1]["content"]
    assert "FACT SHEET" in last and "best_times" in last and "next_post_ideas" in last and "what now?" in last
    assert [m["role"] for m in seen["messages"][:2]] == ["user", "assistant"]


def test_ai_failure_falls_back_and_says_why(client, app, monkeypatch):
    def boom(*a, **k):
        raise chat_mod.LLMError("The API key was rejected (401)")

    monkeypatch.setattr(chat_mod, "chat_llm", boom)
    app.extensions["signl_cfg"].LLM_PROVIDER = "groq"
    login_as(client, "stagelight.sessions")
    r = client.post("/api/chat", json={"message": "Best time this week"}).json
    assert r["intent"] == "best_time" and "401" in r["llm_error"]
