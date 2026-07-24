import json
import urllib.error
from unittest.mock import MagicMock, patch

from code_deduplicator.config import Config
from code_deduplicator.ollama_client import query_ollama_name


def _config(tmp_path):
    return Config(project_root=tmp_path)


def _mock_response(body: dict):
    mock = MagicMock()
    mock.read.return_value = json.dumps(body).encode("utf-8")
    mock.__enter__.return_value = mock
    mock.__exit__.return_value = False
    return mock


def test_query_ollama_name_returns_stripped_response(tmp_path):
    with patch("urllib.request.urlopen", return_value=_mock_response({"response": "  swap_two_ints  "})) as m:
        result = query_ollama_name(_config(tmp_path), "int tmp = a; a = b; b = tmp;")
    assert result == "swap_two_ints"
    m.assert_called_once()


def test_query_ollama_name_sends_expected_request(tmp_path):
    config = Config(
        project_root=tmp_path,
        ollama_host="http://example.local:1234/",
        ollama_model="my-model",
    )
    with patch("urllib.request.urlopen", return_value=_mock_response({"response": "foo"})) as m:
        query_ollama_name(config, "snippet")
    request = m.call_args[0][0]
    assert request.full_url == "http://example.local:1234/api/generate"
    payload = json.loads(request.data.decode("utf-8"))
    assert payload["model"] == "my-model"
    assert payload["stream"] is False
    assert "snippet" in payload["prompt"]


def test_query_ollama_name_omits_think_by_default(tmp_path):
    with patch("urllib.request.urlopen", return_value=_mock_response({"response": "foo"})) as m:
        query_ollama_name(_config(tmp_path), "snippet")
    payload = json.loads(m.call_args[0][0].data.decode("utf-8"))
    assert "think" not in payload


def test_query_ollama_name_sends_think_when_configured(tmp_path):
    config = Config(project_root=tmp_path, ollama_think=True)
    with patch("urllib.request.urlopen", return_value=_mock_response({"response": "foo"})) as m:
        query_ollama_name(config, "snippet")
    payload = json.loads(m.call_args[0][0].data.decode("utf-8"))
    assert payload["think"] is True


def test_query_ollama_name_sends_think_false_when_disabled(tmp_path):
    config = Config(project_root=tmp_path, ollama_think=False)
    with patch("urllib.request.urlopen", return_value=_mock_response({"response": "foo"})) as m:
        query_ollama_name(config, "snippet")
    payload = json.loads(m.call_args[0][0].data.decode("utf-8"))
    assert payload["think"] is False


def test_query_ollama_name_returns_none_on_url_error(tmp_path):
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("connection refused")):
        result = query_ollama_name(_config(tmp_path), "snippet")
    assert result is None


def test_query_ollama_name_returns_none_on_timeout(tmp_path):
    with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
        result = query_ollama_name(_config(tmp_path), "snippet")
    assert result is None


def test_query_ollama_name_returns_none_on_bad_json(tmp_path):
    mock = MagicMock()
    mock.read.return_value = b"not json"
    mock.__enter__.return_value = mock
    mock.__exit__.return_value = False
    with patch("urllib.request.urlopen", return_value=mock):
        result = query_ollama_name(_config(tmp_path), "snippet")
    assert result is None


def test_query_ollama_name_returns_none_when_response_key_missing(tmp_path):
    with patch("urllib.request.urlopen", return_value=_mock_response({"unexpected": "shape"})):
        result = query_ollama_name(_config(tmp_path), "snippet")
    assert result is None


def test_query_ollama_name_returns_none_when_response_is_empty(tmp_path):
    with patch("urllib.request.urlopen", return_value=_mock_response({"response": "   "})):
        result = query_ollama_name(_config(tmp_path), "snippet")
    assert result is None


def test_query_ollama_name_returns_none_when_response_is_not_a_string(tmp_path):
    with patch("urllib.request.urlopen", return_value=_mock_response({"response": 123})):
        result = query_ollama_name(_config(tmp_path), "snippet")
    assert result is None
