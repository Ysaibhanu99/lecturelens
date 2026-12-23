import json
from unittest.mock import AsyncMock, Mock

import pytest

from core.llm import cloud


def test_gemini_payload_and_answer(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(cloud, "ENV", tmp_path / ".env")
    post = AsyncMock(return_value=Mock())
    monkeypatch.setattr(cloud.httpx.AsyncClient, "post", post)
    assert "GEMINI_API_KEY" in cloud.generate("question", [], cloud.api_key())["message"]
    post.assert_not_called()
    cloud.ENV.write_text("GEMINI_API_KEY=placeholder")
    hits = [dict(chunk_id=i, snippet=str(i), file_name="private") for i in range(6)]
    claims = [{"text": "Example.", "citations": ["[C2]"]}]
    part = {"text": json.dumps([{"text": "Example.", "evidence": {"[C2]": "2"}}])}
    post.return_value.status_code = 200
    post.return_value.json.return_value = {"candidates": [
        {"finishReason": "STOP", "content": {"parts": [part]}}]}
    assert cloud.generate("question", hits, cloud.api_key()) == {"answer": claims}
    args = post.call_args.kwargs
    assert cloud.DEADLINE == 30 and post.call_args.args == (cloud.URL,)
    assert args["headers"]["x-goog-api-key"] == "placeholder"
    assert json.loads(args["json"]["contents"][0]["parts"][0]["text"]) == {
        "question": "question", "passages": {f"[C{i}]": str(i) for i in range(5)}}
    part["text"] = json.dumps([{"text": "Untrusted", "evidence": {"[C5]": "5"}}])
    assert set(cloud.generate("question", hits, cloud.api_key())) == {"message"}
    part["text"] = "[]"
    assert "clear answer" in cloud.generate("question", hits, cloud.api_key())["message"]


@pytest.mark.parametrize("status", [403, 429, 503, 200, None])
def test_provider_failure(monkeypatch, status):
    monkeypatch.setenv("GEMINI_API_KEY", "placeholder")
    post = AsyncMock(return_value=Mock())
    post.return_value.status_code = status
    post.return_value.json.return_value = {}
    if status is None:
        post.side_effect = cloud.httpx.ReadTimeout("private")
    monkeypatch.setattr(cloud.httpx.AsyncClient, "post", post)
    result = cloud.generate("private", [{"chunk_id": 1, "snippet": "private"}], cloud.api_key())
    assert set(result) == {"message"} and "private" not in result["message"]


def test_deadline_cancels_stalled_exchange(monkeypatch):
    cancelled = []

    async def stall(self, url, **kwargs):
        assert not self.follow_redirects
        try:
            await cloud.anyio.sleep(5)
        finally:
            cancelled.append(url)

    monkeypatch.setattr(cloud, "DEADLINE", 0.5)
    monkeypatch.setattr(cloud.httpx.AsyncClient, "post", stall)
    result = cloud.generate("question", [{"chunk_id": 1, "snippet": "example"}], "placeholder")
    assert "timed out" in result["message"] and cancelled == [cloud.URL]
