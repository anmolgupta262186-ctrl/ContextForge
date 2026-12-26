"""Acquire the MiniLM inference files from an immutable upstream revision."""

from collections.abc import Mapping
from datetime import UTC
from email.utils import parsedate_to_datetime
import hashlib
import http.client
import os
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REV = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"
FILES = (
    "1_Pooling/config.json",
    "config.json",
    "config_sentence_transformers.json",
    "modules.json",
    "sentence_bert_config.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.txt",
    "model.safetensors",
)
FILE_METADATA = {
    "1_Pooling/config.json": {
        "size": 190,
        "sha256": "4be450dde3b0273bb9787637cfbd28fe04a7ba6ab9d36ac48e92b11e350ffc23",
    },
    "config.json": {
        "size": 612,
        "sha256": "953f9c0d463486b10a6871cc2fd59f223b2c70184f49815e7efbcab5d8908b41",
    },
    "config_sentence_transformers.json": {
        "size": 116,
        "sha256": "061ca9d39661d6c6d6de5ba27f79a1cd5770ea247f8d46412a68a498dc5ac9f3",
    },
    "modules.json": {
        "size": 349,
        "sha256": "84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf",
    },
    "sentence_bert_config.json": {
        "size": 53,
        "sha256": "fc1993fde0a95c24ec6c022539d41cf6e2f7c9721e5415d6fb6897472a9cd4b7",
    },
    "special_tokens_map.json": {
        "size": 112,
        "sha256": "303df45a03609e4ead04bc3dc1536d0ab19b5358db685b6f3da123d05ec200e3",
    },
    "tokenizer.json": {
        "size": 466247,
        "sha256": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    },
    "tokenizer_config.json": {
        "size": 350,
        "sha256": "acb92769e8195aabd29b7b2137a9e6d6e25c476a4f15aa4355c233426c61576b",
    },
    "vocab.txt": {
        "size": 231508,
        "sha256": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
    },
    "model.safetensors": {
        "size": 90868376,
        "lfs": {"sha256": "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db"},
    },
}

MAX_ATTEMPTS = 6
BASE_DELAY_SECONDS = 2.0
MAX_DELAY_SECONDS = 60.0
REQUEST_TIMEOUT_SECONDS = 90
RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
USER_AGENT = "ContextForge-model-fetcher/1.1"
_CHUNK_SIZE = 262144


class IncompleteDownloadError(OSError):
    """Raised when an upstream response ends before the expected byte count."""


class SafeRedirectHandler(HTTPRedirectHandler):
    """Enforce HTTPS redirects and strip Authorization across origin boundaries."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target_url = urljoin(req.full_url, newurl)
        source_parts = urlsplit(req.full_url)
        target_parts = urlsplit(target_url)
        if target_parts.scheme.lower() != "https":
            raise HTTPError(
                req.full_url,
                code,
                f"Refusing non-HTTPS redirect to {target_parts.scheme}://",
                headers,
                fp,
            )

        redirected = super().redirect_request(req, fp, code, msg, headers, target_url)
        if redirected is None:
            return None

        if (source_parts.scheme.lower(), source_parts.netloc.lower()) != (
            target_parts.scheme.lower(),
            target_parts.netloc.lower(),
        ):
            for header_map in (redirected.headers, redirected.unredirected_hdrs):
                for key in list(header_map):
                    if key.lower() == "authorization":
                        del header_map[key]
        return redirected


def verified(path, info):
    """Verify that ``path`` exists with the expected byte size and digest."""
    if not path.is_file() or path.stat().st_size != info["size"]:
        return False
    if "sha256" in info:
        digest = hashlib.sha256()
        expected = info["sha256"]
    elif "lfs" in info:
        digest = hashlib.sha256()
        expected = info["lfs"]["sha256"]
    else:
        # Hugging Face identifies ordinary Git blobs by their header and bytes.
        digest = hashlib.sha1(f"blob {info['size']}\0".encode(), usedforsecurity=False)
        expected = info["blobId"]
    with path.open("rb") as stream:
        while chunk := stream.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest() == expected


def resolve_token(env: Mapping[str, str] | None = None) -> str | None:
    """Read an optional Hugging Face token from ``HF_TOKEN`` or ``HF_TOKEN_FILE``."""
    source = os.environ if env is None else env
    token = source.get("HF_TOKEN", "").strip()
    if token:
        return token

    token_file = source.get("HF_TOKEN_FILE", "").strip()
    if not token_file:
        return None
    path = Path(token_file)
    if not path.is_file():
        return None
    file_token = path.read_text(encoding="utf-8").strip()
    return file_token or None


def parse_retry_after(value: str | None, now: float | None = None) -> float | None:
    """Parse an HTTP Retry-After header (seconds or HTTP-date) into delay seconds."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        seconds = float(text)
    except ValueError:
        pass
    else:
        if seconds < 0 or seconds != seconds:
            return None
        return seconds

    try:
        retry_at = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if retry_at is None:
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=UTC)
    current = time.time() if now is None else now
    return max(0.0, retry_at.timestamp() - current)


def compute_backoff(
    attempt: int,
    *,
    retry_after: float | None = None,
    base_delay: float = BASE_DELAY_SECONDS,
    max_delay: float = MAX_DELAY_SECONDS,
    jitter=None,
) -> float:
    """Compute bounded retry delay, honoring Retry-After or exponential backoff."""
    if retry_after is not None:
        return min(max_delay, max(0.0, retry_after))

    exp_delay = min(max_delay, base_delay * (2 ** max(0, attempt - 1)))
    if callable(jitter):
        jitter_amount = float(jitter(exp_delay))
    elif jitter is not None:
        jitter_amount = float(jitter)
    else:
        jitter_amount = random.uniform(0.0, min(1.0, exp_delay * 0.25))
    return min(max_delay, max(0.0, exp_delay + max(0.0, jitter_amount)))


def build_request(url: str, token: str | None = None) -> Request:
    """Construct an HTTP request, attaching Bearer auth only for HF HTTPS URLs."""
    headers = {"User-Agent": USER_AGENT}
    parts = urlsplit(url)
    if (
        token
        and parts.scheme.lower() == "https"
        and (parts.hostname or "").lower() == "huggingface.co"
    ):
        headers["Authorization"] = f"Bearer {token}"
    return Request(url, headers=headers)


def _format_failure_message(
    name: str, attempts: int, exc: Exception, *, has_token: bool
) -> str:
    if isinstance(exc, HTTPError):
        detail = f"HTTP {exc.code}"
        if exc.code == 429 and not has_token:
            detail += " (hint: set HF_TOKEN to reduce Hugging Face rate limits)"
    else:
        detail = f"{type(exc).__name__}: {exc}"
    return f"Failed to download {name} after {attempts} attempts: {detail}"


def download_file(
    name: str,
    info: Mapping[str, object],
    path: Path,
    *,
    opener=None,
    token: str | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    base_delay: float = BASE_DELAY_SECONDS,
    max_delay: float = MAX_DELAY_SECONDS,
    timeout: float = REQUEST_TIMEOUT_SECONDS,
    sleep=time.sleep,
    jitter=None,
    now=time.time,
) -> None:
    """Download and verify a single pinned file atomically with bounded retries."""
    if verified(path, info):
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    active_opener = build_opener(SafeRedirectHandler()) if opener is None else opener
    url = f"https://huggingface.co/{MODEL}/resolve/{REV}/{name}"

    for attempt in range(1, max_attempts + 1):
        try:
            with TemporaryDirectory(dir=path.parent) as scratch:
                temp = Path(scratch) / "download"
                request = build_request(url, token=token)
                with active_opener.open(request, timeout=timeout) as response, temp.open("wb") as out:
                    remaining = int(info["size"])
                    while chunk := response.read(min(_CHUNK_SIZE, remaining + 1)):
                        remaining -= len(chunk)
                        if remaining < 0:
                            raise ValueError(f"Oversized download of {name}")
                        out.write(chunk)
                    if remaining > 0:
                        raise IncompleteDownloadError(
                            f"Truncated download of {name}: missing {remaining} bytes"
                        )
                    out.flush()
                    os.fsync(out.fileno())
                if not verified(temp, info):
                    raise ValueError(f"Integrity check failed for {name}")
                temp.replace(path)
                return
        except HTTPError as exc:
            if exc.code not in RETRYABLE_STATUS_CODES:
                raise
            retry_after_header = exc.headers.get("Retry-After") if exc.headers else None
            exc.close()
            if attempt == max_attempts:
                raise RuntimeError(
                    _format_failure_message(name, attempt, exc, has_token=bool(token))
                ) from exc
            retry_after = parse_retry_after(retry_after_header, now=now())
            delay = compute_backoff(
                attempt,
                retry_after=retry_after,
                base_delay=base_delay,
                max_delay=max_delay,
                jitter=jitter,
            )
            print(
                f"Retrying {name} after HTTP {exc.code} (attempt {attempt}/{max_attempts}, waiting {delay:.2f}s)",
                file=sys.stderr,
            )
            sleep(delay)
        except (
            URLError,
            TimeoutError,
            http.client.IncompleteRead,
            http.client.HTTPException,
            IncompleteDownloadError,
            OSError,
        ) as exc:
            if attempt == max_attempts:
                raise RuntimeError(
                    _format_failure_message(name, attempt, exc, has_token=bool(token))
                ) from exc
            delay = compute_backoff(
                attempt,
                base_delay=base_delay,
                max_delay=max_delay,
                jitter=jitter,
            )
            print(
                f"Retrying {name} after {type(exc).__name__} (attempt {attempt}/{max_attempts}, waiting {delay:.2f}s)",
                file=sys.stderr,
            )
            sleep(delay)


def download_model(
    base: Path | None = None,
    *,
    files: tuple[str, ...] = FILES,
    metadata: Mapping[str, Mapping[str, object]] = FILE_METADATA,
    opener=None,
    token: str | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    base_delay: float = BASE_DELAY_SECONDS,
    max_delay: float = MAX_DELAY_SECONDS,
    timeout: float = REQUEST_TIMEOUT_SECONDS,
    sleep=time.sleep,
    jitter=None,
    now=time.time,
    env: Mapping[str, str] | None = None,
) -> None:
    """Ensure all pinned MiniLM files exist locally and match pinned digests."""
    target_base = Path(".local/models/minilm") / REV if base is None else base
    active_env = os.environ if env is None else env
    active_token = resolve_token(active_env) if token is None else token
    offline = active_env.get("HF_HUB_OFFLINE", "").strip().lower() in {"1", "true", "yes"}

    missing = []
    for name in files:
        path = target_base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        info = metadata[name]
        if not verified(path, info):
            missing.append((name, info, path))

    if not missing:
        return

    if offline:
        missing_names = ", ".join(name for name, _, _ in missing)
        raise RuntimeError(
            f"HF_HUB_OFFLINE is enabled and pinned model files are missing or invalid: {missing_names}"
        )

    active_opener = build_opener(SafeRedirectHandler()) if opener is None else opener
    for name, info, path in missing:
        download_file(
            name,
            info,
            path,
            opener=active_opener,
            token=active_token,
            max_attempts=max_attempts,
            base_delay=base_delay,
            max_delay=max_delay,
            timeout=timeout,
            sleep=sleep,
            jitter=jitter,
            now=now,
        )


def main() -> None:
    download_model()


if __name__ == "__main__":
    main()
