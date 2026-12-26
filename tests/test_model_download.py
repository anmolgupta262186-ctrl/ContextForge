from email.message import Message
from email.utils import formatdate
import hashlib
import http.client
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

from scripts import model


def _sha256_info(payload: bytes, *, lfs: bool = False) -> dict[str, object]:
    digest = hashlib.sha256(payload).hexdigest()
    if lfs:
        return {"size": len(payload), "lfs": {"sha256": digest}}
    return {"size": len(payload), "sha256": digest}


def _http_error(
    url: str,
    code: int,
    *,
    headers: dict[str, str] | None = None,
    reason: str = "Error",
) -> HTTPError:
    msg = Message()
    for key, value in (headers or {}).items():
        msg[key] = value
    return HTTPError(url, code, reason, msg, BytesIO(b""))


class _ChunkedResponse:
    def __init__(self, chunks: list[bytes | Exception]):
        self._chunks = list(chunks)
        self.closed = False

    def read(self, _n: int = -1) -> bytes:
        if not self._chunks:
            return b""
        item = self._chunks.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self) -> None:
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


class _FakeOpener:
    def __init__(self, responder):
        self._responder = responder
        self.requests: list[Request] = []

    def open(self, request: Request, timeout: float | None = None):
        self.requests.append(request)
        result = self._responder(request, len(self.requests), timeout)
        if isinstance(result, Exception):
            raise result
        if isinstance(result, bytes):
            return _ChunkedResponse([result])
        return result


def _no_leftover_entries(parent: Path, expected_names: set[str]) -> None:
    assert {p.name for p in parent.iterdir()} == expected_names


def test_download_model_success_and_cached_skip(tmp_path):
    files = ("1_Pooling/config.json", "model.safetensors")
    payloads = {
        "1_Pooling/config.json": b'{"pooling": true}',
        "model.safetensors": b"safetensors-binary-fixture",
    }
    metadata = {
        "1_Pooling/config.json": _sha256_info(payloads["1_Pooling/config.json"]),
        "model.safetensors": _sha256_info(payloads["model.safetensors"], lfs=True),
    }
    opener = _FakeOpener(
        lambda req, _call, _timeout: next(
            data for name, data in payloads.items() if req.full_url.endswith(f"/{name}")
        )
    )

    model.download_model(
        tmp_path,
        files=files,
        metadata=metadata,
        opener=opener,
        env={},
        jitter=0.0,
    )

    assert len(opener.requests) == 2
    for name, data in payloads.items():
        target = tmp_path / name
        assert target.read_bytes() == data
        assert model.verified(target, metadata[name])
    _no_leftover_entries(tmp_path / "1_Pooling", {"config.json"})
    _no_leftover_entries(tmp_path, {"1_Pooling", "model.safetensors"})

    opener_second = _FakeOpener(lambda *_args: pytest.fail("cache should prevent network calls"))
    model.download_model(
        tmp_path,
        files=files,
        metadata=metadata,
        opener=opener_second,
        env={},
    )
    assert opener_second.requests == []


def test_download_model_offline_behavior(tmp_path):
    files = ("config.json",)
    payload = b'{"hidden_size": 384}'
    metadata = {"config.json": _sha256_info(payload)}

    missing_opener = _FakeOpener(lambda *_args: pytest.fail("offline mode must not make requests"))
    with pytest.raises(RuntimeError, match="HF_HUB_OFFLINE"):
        model.download_model(
            tmp_path,
            files=files,
            metadata=metadata,
            opener=missing_opener,
            env={"HF_HUB_OFFLINE": "1"},
        )
    assert missing_opener.requests == []

    (tmp_path / "config.json").write_bytes(payload)
    model.download_model(
        tmp_path,
        files=files,
        metadata=metadata,
        opener=missing_opener,
        env={"HF_HUB_OFFLINE": "1"},
    )
    assert missing_opener.requests == []


def test_http_429_respects_numeric_retry_after(tmp_path, capsys):
    payload = b"ok-after-numeric-retry-after"
    info = _sha256_info(payload)
    sleeps: list[float] = []

    def respond(req, call, _timeout):
        if call == 1:
            return _http_error(req.full_url, 429, headers={"Retry-After": "7"})
        return payload

    opener = _FakeOpener(respond)
    target = tmp_path / "config.json"
    model.download_file(
        "config.json",
        info,
        target,
        opener=opener,
        sleep=sleeps.append,
        jitter=0.0,
    )

    assert target.read_bytes() == payload
    assert sleeps == [7.0]
    assert "HTTP 429" in capsys.readouterr().err


def test_http_429_respects_http_date_retry_after(tmp_path):
    payload = b"ok-after-http-date"
    info = _sha256_info(payload)
    sleeps: list[float] = []
    now_ts = 1_700_000_000.0
    retry_header = formatdate(now_ts + 12.0, usegmt=True)

    def respond(req, call, _timeout):
        if call == 1:
            return _http_error(req.full_url, 429, headers={"Retry-After": retry_header})
        return payload

    opener = _FakeOpener(respond)
    target = tmp_path / "config.json"
    model.download_file(
        "config.json",
        info,
        target,
        opener=opener,
        sleep=sleeps.append,
        now=lambda: now_ts,
        jitter=0.0,
    )

    assert target.read_bytes() == payload
    assert sleeps == [12.0]


def test_http_429_exponential_backoff_and_max_delay_cap(tmp_path):
    payload = b"ok-after-exp-backoff"
    info = _sha256_info(payload)
    sleeps: list[float] = []

    def respond(req, call, _timeout):
        if call in (1, 2):
            return _http_error(req.full_url, 429)
        if call == 3:
            return _http_error(req.full_url, 429, headers={"Retry-After": "999"})
        return payload

    opener = _FakeOpener(respond)
    target = tmp_path / "config.json"
    model.download_file(
        "config.json",
        info,
        target,
        opener=opener,
        max_attempts=4,
        base_delay=2.0,
        max_delay=15.0,
        sleep=sleeps.append,
        jitter=0.0,
    )

    assert target.read_bytes() == payload
    assert sleeps == [2.0, 4.0, 15.0]


def test_http_429_exhausted_retries_and_non_retryable_404(tmp_path):
    info = _sha256_info(b"never-received")
    sleeps: list[float] = []

    opener_429 = _FakeOpener(lambda req, _call, _timeout: _http_error(req.full_url, 429))
    target_429 = tmp_path / "missing.json"
    with pytest.raises(RuntimeError, match="Failed to download missing.json after 3 attempts: HTTP 429"):
        model.download_file(
            "missing.json",
            info,
            target_429,
            opener=opener_429,
            max_attempts=3,
            base_delay=1.5,
            max_delay=10.0,
            sleep=sleeps.append,
            jitter=0.0,
        )
    assert len(opener_429.requests) == 3
    assert sleeps == [1.5, 3.0]
    assert not target_429.exists()
    _no_leftover_entries(tmp_path, set())

    sleeps_404: list[float] = []
    opener_404 = _FakeOpener(lambda req, _call, _timeout: _http_error(req.full_url, 404))
    with pytest.raises(HTTPError) as exc_info:
        model.download_file(
            "missing.json",
            info,
            target_429,
            opener=opener_404,
            max_attempts=3,
            sleep=sleeps_404.append,
        )
    assert exc_info.value.code == 404
    assert len(opener_404.requests) == 1
    assert sleeps_404 == []


def test_transient_503_and_urlerror_retry_and_succeed(tmp_path):
    payload = b"recovered-payload"
    info = _sha256_info(payload)
    sleeps: list[float] = []

    def respond(req, call, _timeout):
        if call == 1:
            return _http_error(req.full_url, 503)
        if call == 2:
            return URLError("temporary dns failure")
        return payload

    opener = _FakeOpener(respond)
    target = tmp_path / "modules.json"
    model.download_file(
        "modules.json",
        info,
        target,
        opener=opener,
        max_attempts=4,
        base_delay=1.0,
        sleep=sleeps.append,
        jitter=0.0,
    )

    assert target.read_bytes() == payload
    assert sleeps == [1.0, 2.0]


def test_interrupted_downloads_retry_and_leave_no_corrupted_files(tmp_path):
    payload = b"complete-file-bytes"
    info = _sha256_info(payload)
    sleeps: list[float] = []

    def respond_incomplete(_req, call, _timeout):
        if call == 1:
            return _ChunkedResponse(
                [b"complete-", http.client.IncompleteRead(b"complete-", len(payload) - 9)]
            )
        return payload

    opener_recover = _FakeOpener(respond_incomplete)
    target = tmp_path / "vocab.txt"
    model.download_file(
        "vocab.txt",
        info,
        target,
        opener=opener_recover,
        max_attempts=3,
        base_delay=0.5,
        sleep=sleeps.append,
        jitter=0.0,
    )
    assert target.read_bytes() == payload
    assert sleeps == [0.5]
    _no_leftover_entries(tmp_path, {"vocab.txt"})

    stale_target = tmp_path / "stale.txt"
    stale_target.write_bytes(b"old-unverified")
    timeout_sleeps: list[float] = []
    opener_timeout = _FakeOpener(
        lambda *_args: _ChunkedResponse([b"partial", TimeoutError("read timed out")])
    )
    with pytest.raises(RuntimeError, match="TimeoutError"):
        model.download_file(
            "stale.txt",
            info,
            stale_target,
            opener=opener_timeout,
            max_attempts=2,
            base_delay=1.0,
            sleep=timeout_sleeps.append,
            jitter=0.0,
        )
    assert stale_target.read_bytes() == b"old-unverified"
    assert timeout_sleeps == [1.0]
    _no_leftover_entries(tmp_path, {"vocab.txt", "stale.txt"})

    truncated_target = tmp_path / "truncated.txt"
    trunc_sleeps: list[float] = []
    opener_truncated = _FakeOpener(lambda *_args: _ChunkedResponse([b"short"]))
    with pytest.raises(RuntimeError, match="IncompleteDownloadError"):
        model.download_file(
            "truncated.txt",
            info,
            truncated_target,
            opener=opener_truncated,
            max_attempts=2,
            base_delay=1.0,
            sleep=trunc_sleeps.append,
            jitter=0.0,
        )
    assert not truncated_target.exists()
    assert trunc_sleeps == [1.0]
    _no_leftover_entries(tmp_path, {"vocab.txt", "stale.txt"})


def test_integrity_failures_abort_immediately_without_writing_target(tmp_path):
    expected = b"expected-bytes"
    info = _sha256_info(expected)
    target = tmp_path / "tokenizer.json"

    wrong_bytes = b"corrupte-bytes"
    assert len(wrong_bytes) == len(expected)
    sleeps: list[float] = []
    opener_mismatch = _FakeOpener(lambda *_args: wrong_bytes)
    with pytest.raises(ValueError, match="Integrity check failed"):
        model.download_file(
            "tokenizer.json",
            info,
            target,
            opener=opener_mismatch,
            max_attempts=3,
            sleep=sleeps.append,
        )
    assert len(opener_mismatch.requests) == 1
    assert sleeps == []
    assert not target.exists()
    _no_leftover_entries(tmp_path, set())

    opener_oversized = _FakeOpener(lambda *_args: expected + b"-extra")
    with pytest.raises(ValueError, match="Oversized download"):
        model.download_file(
            "tokenizer.json",
            info,
            target,
            opener=opener_oversized,
            max_attempts=3,
            sleep=sleeps.append,
        )
    assert len(opener_oversized.requests) == 1
    assert sleeps == []
    assert not target.exists()
    _no_leftover_entries(tmp_path, set())


def test_resolve_token_precedence_and_auth_headers(tmp_path, capsys):
    secret_file = tmp_path / "hf_secret"
    secret_file.write_text("  synthetic-file-credential  \n", encoding="utf-8")

    assert (
        model.resolve_token({"HF_TOKEN": " synthetic-env-credential ", "HF_TOKEN_FILE": str(secret_file)})
        == "synthetic-env-credential"
    )
    assert model.resolve_token({"HF_TOKEN_FILE": str(secret_file)}) == "synthetic-file-credential"
    assert model.resolve_token({"HF_TOKEN_FILE": str(tmp_path / "absent")}) is None

    empty_file = tmp_path / "empty_secret"
    empty_file.write_text("   \n", encoding="utf-8")
    assert model.resolve_token({"HF_TOKEN": "  ", "HF_TOKEN_FILE": str(empty_file)}) is None

    payload = b"authenticated-bytes"
    info = _sha256_info(payload)
    token_value = "synthetic-bearer-value"
    opener_auth = _FakeOpener(lambda *_args: payload)
    model.download_file(
        "config.json",
        info,
        tmp_path / "auth.json",
        opener=opener_auth,
        token=token_value,
    )
    assert opener_auth.requests[0].get_header("Authorization") == f"Bearer {token_value}"

    opener_anon = _FakeOpener(lambda *_args: payload)
    model.download_file(
        "config.json",
        info,
        tmp_path / "anon.json",
        opener=opener_anon,
        token=None,
    )
    assert not opener_anon.requests[0].has_header("Authorization")

    opener_fail = _FakeOpener(lambda req, _call, _timeout: _http_error(req.full_url, 429))
    with pytest.raises(RuntimeError) as exc_info:
        model.download_file(
            "config.json",
            info,
            tmp_path / "fail.json",
            opener=opener_fail,
            token=token_value,
            max_attempts=2,
            base_delay=0.1,
            sleep=lambda _d: None,
            jitter=0.0,
        )
    assert token_value not in str(exc_info.value)
    assert token_value not in capsys.readouterr().err


def test_safe_redirect_handler_strips_cross_origin_auth_and_blocks_downgrade():
    handler = model.SafeRedirectHandler()
    token_value = "synthetic-redirect-credential"
    request = model.build_request(
        "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/rev/model.safetensors",
        token=token_value,
    )
    headers = Message()

    same_origin = handler.redirect_request(
        request,
        BytesIO(b""),
        302,
        "Found",
        headers,
        "/api/resolve-cache/models/model.safetensors",
    )
    assert same_origin is not None
    assert same_origin.full_url == "https://huggingface.co/api/resolve-cache/models/model.safetensors"
    assert same_origin.get_header("Authorization") == f"Bearer {token_value}"

    cross_origin = handler.redirect_request(
        request,
        BytesIO(b""),
        302,
        "Found",
        headers,
        "https://cdn-lfs.example.invalid/blob/12345",
    )
    assert cross_origin is not None
    assert cross_origin.get_header("Authorization") is None
    assert not any(k.lower() == "authorization" for k in cross_origin.headers)
    assert not any(k.lower() == "authorization" for k in cross_origin.unredirected_hdrs)

    with pytest.raises(HTTPError, match="Refusing non-HTTPS redirect"):
        handler.redirect_request(
            request,
            BytesIO(b""),
            302,
            "Found",
            headers,
            "http://huggingface.co/insecure",
        )
