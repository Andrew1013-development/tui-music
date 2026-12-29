import socket
import threading
import time
from unittest.mock import MagicMock, patch

import pytest
import requests

from app.core.online import lrc
from app.core.online.lrc import LRC, TIMEOUT


def ok_response(synced="[00:01.00] Hello", plain="Hello"):
    response = MagicMock(status_code=200)
    response.json.return_value = {"syncedLyrics": synced, "plainLyrics": plain}
    return response


@pytest.mark.parametrize("call", [
    lambda: LRC.get_lyrics("title", "artist", "album", 200.0),
    lambda: LRC.get_lyrics_cached(42),
])
def test_every_request_has_a_timeout(call):
    with patch("app.core.online.lrc.get", return_value=ok_response()) as get:
        assert call() == "[00:01.00] Hello"
    assert get.call_args.kwargs["timeout"] == TIMEOUT


def test_a_server_that_never_answers_times_out(monkeypatch):
    """A real request against a local server that accepts the connection and then says nothing."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    accepted = []
    threading.Thread(target=lambda: accepted.append(server.accept()), daemon=True).start()
    monkeypatch.setattr(lrc, "API_URL", f"http://127.0.0.1:{server.getsockname()[1]}/api/get")
    monkeypatch.setattr(lrc, "TIMEOUT", (1, 0.5))
    try:
        start = time.monotonic()
        with pytest.raises(requests.Timeout):
            LRC.get_lyrics("title", "artist", "album", 200.0)
        assert time.monotonic() - start < 5  # without a timeout this would wait forever
    finally:
        for conn, _ in accepted:
            conn.close()
        server.close()
