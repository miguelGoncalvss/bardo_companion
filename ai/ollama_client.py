"""HTTPX-based Ollama client with streaming, tool calling, and cooperative cancellation.

This module intentionally has zero UI/PySide6 dependencies.
"""

from __future__ import annotations

import json
import logging
import queue
import socket
import threading
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from ai.schemas import (
    ChatMessage,
    ChatOptions,
    HealthStatus,
    ModelInfo,
    StreamChunk,
    ThinkingSupport,
    ToolCall,
)

logger = logging.getLogger(__name__)


class OllamaError(Exception):
    """Base exception for all Ollama client errors."""


class OllamaConnectionError(OllamaError):
    """Raised when the Ollama daemon cannot be reached."""


class OllamaTimeoutError(OllamaError):
    """Raised when Ollama does not respond within the configured timeout."""


class OllamaModelError(OllamaError):
    """Raised when the requested model is missing or cannot be loaded."""


class OllamaResponseError(OllamaError):
    """Raised when Ollama returns an unexpected HTTP status or malformed payload."""


class GenerationCancelledError(OllamaError):
    """Raised when streaming generation is cancelled by the user."""


class OllamaClient:
    """Thread-safe synchronous/streaming client for Ollama's REST API."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        connect_timeout: float = 5.0,
        request_timeout: float = 120.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._connect_timeout = connect_timeout
        self._request_timeout = request_timeout
        self._external_client = http_client is not None
        self._client = http_client or self._create_client()
        # Clients replaced by configure(): requests already running on them (a long
        # embedding batch, a stream) finish there; they are closed with this instance.
        self._retired: list[httpx.Client] = []
        self._stream_lock = threading.Lock()
        self._active_response: httpx.Response | None = None

    def _create_client(self) -> httpx.Client:
        timeout = httpx.Timeout(
            connect=self._connect_timeout,
            read=self._request_timeout,
            write=30.0,
            pool=self._connect_timeout,
        )
        # Loading the certificate store takes over a second and plain http never uses it.
        secure = not self._base_url.lower().startswith("http://")
        return httpx.Client(base_url=self._base_url, timeout=timeout, verify=secure)

    @property
    def base_url(self) -> str:
        return self._base_url

    def configure(
        self,
        base_url: str | None = None,
        connect_timeout: float | None = None,
        request_timeout: float | None = None,
    ) -> None:
        """Update endpoint or timeouts; the HTTP client is recreated only when one changed.

        The previous client is not closed here: closing it would break requests still
        running on it in other threads (e.g. knowledge indexing) with a socket error.
        """
        wanted = (
            base_url.rstrip("/") if base_url is not None else self._base_url,
            connect_timeout if connect_timeout is not None else self._connect_timeout,
            request_timeout if request_timeout is not None else self._request_timeout,
        )
        if wanted == (self._base_url, self._connect_timeout, self._request_timeout):
            return
        self._base_url, self._connect_timeout, self._request_timeout = wanted
        if not self._external_client:
            self._retired.append(self._client)
            self._client = self._create_client()

    def close(self) -> None:
        """Close the underlying HTTP client if owned by this instance."""
        self.cancel_active_stream()
        if not self._external_client:
            for client in [*self._retired, self._client]:
                try:
                    client.close()
                except Exception as exc:
                    logger.debug("Ignoring error while closing HTTP client: %s", exc)
            self._retired.clear()

    def cancel_active_stream(self) -> None:
        """Abort any in-flight streaming HTTP response immediately."""
        with self._stream_lock:
            response = self._active_response
        if response is not None:
            try:
                response.close()
            except Exception as exc:
                logger.debug("Error closing active Ollama stream during cancellation: %s", exc)

    def chat_once(
        self,
        messages: list[ChatMessage],
        model: str,
        options: ChatOptions | None = None,
    ) -> str:
        """Non-streaming /api/chat call returning the reply text (used for summaries)."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": [msg.to_ollama_payload() for msg in messages],
            "stream": False,
        }
        if options is not None:
            payload["options"] = options.to_ollama_payload()
            if options.think is not None:
                payload["think"] = options.think
            if options.keep_alive is not None:
                payload["keep_alive"] = options.keep_alive
        try:
            response = self._client.post("/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(f"Ollama timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise OllamaConnectionError(f"Could not reach Ollama: {exc}") from exc
        if response.status_code >= 400:
            raise OllamaResponseError(
                f"Ollama /api/chat failed ({response.status_code}): {self._extract_error_message(response)}"
            )
        return str((response.json().get("message") or {}).get("content") or "").strip()

    def embed(
        self,
        texts: list[str],
        model: str,
        keep_alive: str | None = None,
        cpu_only: bool = True,
    ) -> list[list[float]]:
        """Embedding vectors for ``texts`` via /api/embed.

        ``cpu_only`` keeps the (small) embedding model off the GPU so it never evicts
        the chat model from scarce VRAM.
        """
        if not texts:
            return []
        payload: dict[str, Any] = {"model": model, "input": texts}
        if cpu_only:
            payload["options"] = {"num_gpu": 0}
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive
        try:
            response = self._client.post("/api/embed", json=payload)
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(f"Ollama timed out while embedding: {exc}") from exc
        except httpx.HTTPError as exc:
            raise OllamaConnectionError(f"Could not reach Ollama: {exc}") from exc
        if response.status_code == 404:
            raise OllamaModelError(f"Embedding model '{model}' not found. Run: ollama pull {model}")
        if response.status_code >= 400:
            raise OllamaResponseError(
                f"Ollama /api/embed failed ({response.status_code}): {self._extract_error_message(response)}"
            )
        vectors = response.json().get("embeddings") or []
        if len(vectors) != len(texts):
            raise OllamaResponseError(f"Expected {len(texts)} embeddings, got {len(vectors)}")
        return [[float(v) for v in vec] for vec in vectors]

    def pull_model(
        self,
        model: str,
        on_progress: Callable[[str, int, int], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        """Download ``model`` through /api/pull, reporting (status, completed, total) bytes."""
        try:
            with self._client.stream(
                "POST", "/api/pull", json={"model": model, "stream": True}, timeout=httpx.Timeout(None, connect=10.0)
            ) as response:
                if response.status_code >= 400:
                    raise OllamaResponseError(
                        f"Ollama /api/pull failed ({response.status_code}): {self._extract_error_message(response)}"
                    )
                for line in response.iter_lines():
                    if cancel_event is not None and cancel_event.is_set():
                        raise GenerationCancelledError("Model download cancelled.")
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    if data.get("error"):
                        raise OllamaResponseError(str(data["error"]))
                    if on_progress is not None:
                        status = str(data.get("status", ""))
                        on_progress(status, int(data.get("completed") or 0), int(data.get("total") or 0))
        except httpx.HTTPError as exc:
            raise OllamaConnectionError(f"Could not reach Ollama: {exc}") from exc

    def run_raw(
        self, model: str, prompt: str, options: dict[str, Any], keep_alive: str | None = None
    ) -> dict[str, Any]:
        """One non-streaming /api/chat call returning Ollama's full answer (timings included)."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "think": False,
            "options": options,
        }
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive
        try:
            response = self._client.post("/api/chat", json=payload, timeout=httpx.Timeout(600.0))
        except httpx.HTTPError as exc:
            raise OllamaConnectionError(f"Could not reach Ollama: {exc}") from exc
        if response.status_code >= 400:
            raise OllamaResponseError(
                f"Ollama /api/chat failed ({response.status_code}): {self._extract_error_message(response)}"
            )
        return dict(response.json())

    def unload(self, model: str) -> None:
        """Free the model's memory now (keep_alive 0)."""
        try:
            self._client.post("/api/generate", json={"model": model, "keep_alive": 0})
        except httpx.HTTPError:
            pass

    def preload(self, model: str, options: dict[str, Any], keep_alive: str | None) -> None:
        """Load the model ahead of the first question (an empty prompt only loads it)."""
        payload: dict[str, Any] = {"model": model, "prompt": "", "options": options}
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive
        self._client.post("/api/generate", json=payload, timeout=httpx.Timeout(300.0))

    def list_running(self) -> dict[str, tuple[int, int]]:
        """Loaded models from /api/ps as {name: (total_bytes, bytes_in_vram)}."""
        response = self._client.get("/api/ps", timeout=httpx.Timeout(self._connect_timeout + 2.0))
        if response.status_code >= 400:
            raise OllamaResponseError(f"Ollama /api/ps failed ({response.status_code})")
        running: dict[str, tuple[int, int]] = {}
        for item in response.json().get("models") or []:
            name = str(item.get("name") or item.get("model") or "")
            if name:
                running[name] = (int(item.get("size") or 0), int(item.get("size_vram") or 0))
        return running

    def show_model(self, model: str) -> dict[str, Any]:
        """Raw /api/show details (capabilities, thinking levels, parameters…)."""
        response = self._client.post(
            "/api/show",
            json={"model": model},
            timeout=httpx.Timeout(self._connect_timeout + 5.0),
        )
        if response.status_code >= 400:
            raise OllamaResponseError(
                f"Ollama /api/show failed ({response.status_code}): {self._extract_error_message(response)}"
            )
        return dict(response.json())

    def get_thinking_support(self, model: str, details: dict[str, Any] | None = None) -> ThinkingSupport:
        """Whether ``model`` can reason and whether reasoning can be toggled.

        Newer Ollama versions return ``"thinking": {"values": [false, true]}`` from
        /api/show; older ones only list the "thinking" capability, in which case the
        flag is assumed to be toggleable.
        """
        data = details if details is not None else self.show_model(model)
        capabilities = data.get("capabilities") or []
        if "thinking" not in capabilities:
            return ThinkingSupport(capable=False)
        levels = data.get("thinking")
        values = levels.get("values") if isinstance(levels, dict) else None
        if not isinstance(values, list) or not values:
            return ThinkingSupport(capable=True, can_disable=True, can_enable=True)
        return ThinkingSupport(
            capable=True,
            can_disable=False in values,
            can_enable=True in values,
        )

    def check_health(self) -> HealthStatus:
        """Check whether Ollama is reachable, retrieve its version and installed models."""
        if self._client.is_closed:
            return HealthStatus(
                available=False,
                base_url=self._base_url,
                error="Ollama client is closed.",
            )
        version: str | None = None
        try:
            version_resp = self._client.get(
                "/api/version",
                timeout=httpx.Timeout(self._connect_timeout),
            )
            if version_resp.status_code == 200:
                version = version_resp.json().get("version")
        except httpx.ConnectError as exc:
            return HealthStatus(
                available=False,
                base_url=self._base_url,
                error=f"Connection refused at {self._base_url}: {exc}",
            )
        except httpx.TimeoutException as exc:
            return HealthStatus(
                available=False,
                base_url=self._base_url,
                error=f"Timed out connecting to {self._base_url}: {exc}",
            )
        except (httpx.HTTPError, RuntimeError) as exc:
            return HealthStatus(
                available=False,
                base_url=self._base_url,
                error=str(exc),
            )

        try:
            models = self.list_models()
        except OllamaError as exc:
            return HealthStatus(
                available=False,
                base_url=self._base_url,
                version=version,
                error=str(exc),
            )

        return HealthStatus(
            available=True,
            base_url=self._base_url,
            version=version,
            models=models,
        )

    def list_models(self) -> list[ModelInfo]:
        """Retrieve all locally installed models from Ollama (/api/tags)."""
        try:
            response = self._client.get(
                "/api/tags",
                timeout=httpx.Timeout(self._connect_timeout),
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.ConnectError as exc:
            raise OllamaConnectionError(f"Cannot connect to Ollama at {self._base_url}.") from exc
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(f"Timed out waiting for Ollama at {self._base_url}.") from exc
        except httpx.HTTPStatusError as exc:
            raise OllamaResponseError(f"Ollama returned HTTP {exc.response.status_code}: {exc.response.text}") from exc
        except (ValueError, httpx.HTTPError, RuntimeError) as exc:
            raise OllamaResponseError(f"Invalid response from Ollama /api/tags: {exc}") from exc

        raw_models = payload.get("models", [])
        if not isinstance(raw_models, list):
            raise OllamaResponseError("Unexpected 'models' format returned by Ollama.")

        models: list[ModelInfo] = []
        for item in raw_models:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            details = item.get("details") or {}
            models.append(
                ModelInfo(
                    name=str(item["name"]),
                    size=int(item.get("size") or 0),
                    digest=str(item.get("digest") or ""),
                    modified_at=str(item.get("modified_at") or ""),
                    family=str(details.get("family") or ""),
                    parameter_size=str(details.get("parameter_size") or ""),
                    quantization_level=str(details.get("quantization_level") or ""),
                )
            )
        return models

    def _chat_lines(
        self,
        http: httpx.Client,
        payload: dict[str, Any],
        model: str,
        **extra: Any,  # timeout, extensions
    ) -> Iterator[str]:
        """Raw lines of one /api/chat stream."""
        with http.stream("POST", "/api/chat", json=payload, **extra) as response:
            with self._stream_lock:
                self._active_response = response

            if response.status_code == 404:
                error_body = self._extract_error_message(response)
                raise OllamaModelError(f"Model '{model}' not found in Ollama. {error_body}".strip())
            if response.status_code >= 400:
                error_body = self._extract_error_message(response)
                raise OllamaResponseError(f"Ollama /api/chat failed ({response.status_code}): {error_body}")
            yield from response.iter_lines()

    def _patient_lines(
        self, payload: dict[str, Any], model: str, patience: float, cancel_event: threading.Event | None
    ) -> Iterator[str]:
        """``_chat_lines`` read by a helper thread, so a long silence never delays "stop"."""
        # Its own connection: closing it is what tells Ollama to stop writing.
        own = None if self._external_client else self._create_client()
        timeout = httpx.Timeout(connect=self._connect_timeout, read=patience, write=30.0, pool=self._connect_timeout)
        inbox: queue.Queue[str | BaseException | None] = queue.Queue()
        sockets: list[socket.socket] = []
        leaving = threading.Event()

        def hang_up() -> None:
            for connection in sockets:
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        def trace(event: str, info: dict[str, Any]) -> None:
            if event == "connection.connect_tcp.complete":
                sockets.append(info["return_value"].get_extra_info("socket"))
                if leaving.is_set():  # stopped while still connecting
                    hang_up()

        def pump() -> None:
            try:
                for line in self._chat_lines(
                    own or self._client, payload, model, timeout=timeout, extensions={"trace": trace}
                ):
                    inbox.put(line)
                inbox.put(None)
            except BaseException as exc:  # delivered to the reader below
                inbox.put(exc)

        reader = threading.Thread(target=pump, name="bardo-ollama-stream", daemon=True)
        reader.start()
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise GenerationCancelledError("Generation cancelled by user.")
                try:
                    item = inbox.get(timeout=0.2)
                except queue.Empty:
                    continue
                if item is None:
                    return
                if isinstance(item, BaseException):
                    raise item
                yield item
        finally:
            # Hang up: a plain close would wait for the blocked read, and Ollama would keep
            # generating (and holding the GPU) for nobody.
            leaving.set()
            hang_up()
            reader.join(timeout=2.0)
            if own is not None:
                own.close()

    def chat_stream(
        self,
        messages: list[ChatMessage],
        model: str,
        options: ChatOptions | None = None,
        tools: list[dict[str, Any]] | None = None,
        cancel_event: threading.Event | None = None,
        patience: float | None = None,
    ) -> Iterator[StreamChunk]:
        """Stream assistant responses from Ollama's /api/chat endpoint.

        Supports structured tool-call chunks and cooperative + socket cancellation.

        Ollama sends nothing while the model writes the arguments of a tool call (a whole file,
        for BardoCode), which can take minutes. ``patience`` allows that much silence, in
        seconds, and keeps cancellation immediate meanwhile.
        """
        payload: dict[str, Any] = {
            "model": model,
            "messages": [msg.to_ollama_payload() for msg in messages],
            "stream": True,
        }
        if options is not None:
            payload["options"] = options.to_ollama_payload()
            if options.think is not None:
                payload["think"] = options.think
            if options.keep_alive is not None:
                payload["keep_alive"] = options.keep_alive
        if tools:
            payload["tools"] = tools

        if cancel_event is not None and cancel_event.is_set():
            raise GenerationCancelledError("Generation cancelled before request started.")

        try:
            if patience is None:
                lines = self._chat_lines(self._client, payload, model)
            else:
                lines = self._patient_lines(payload, model, patience, cancel_event)
            for raw_line in lines:
                if cancel_event is not None and cancel_event.is_set():
                    raise GenerationCancelledError("Generation cancelled by user.")
                if not raw_line or not raw_line.strip():
                    continue
                yield self._parse_stream_line(raw_line)

        except GenerationCancelledError:
            raise
        except httpx.ConnectError as exc:
            raise OllamaConnectionError(f"Cannot connect to Ollama at {self._base_url}.") from exc
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(f"Ollama timed out after {patience or self._request_timeout:.0f}s.") from exc
        except httpx.HTTPError as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise GenerationCancelledError("Generation cancelled by user.") from exc
            raise OllamaResponseError(f"HTTP error communicating with Ollama: {exc}") from exc
        finally:
            with self._stream_lock:
                self._active_response = None

    @staticmethod
    def _extract_error_message(response: httpx.Response) -> str:
        try:
            raw_bytes = response.read()
            text = raw_bytes.decode("utf-8", errors="replace").strip()
            data = json.loads(text)
            if isinstance(data, dict) and "error" in data:
                return str(data["error"])
            return text
        except Exception:
            return response.reason_phrase or "Unknown error"

    @staticmethod
    def _parse_stream_line(raw_line: str) -> StreamChunk:
        try:
            data = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise OllamaResponseError(f"Malformed JSON chunk from Ollama: {raw_line[:120]}") from exc

        if not isinstance(data, dict):
            raise OllamaResponseError("Expected JSON object chunk from Ollama.")

        if data.get("error"):
            error_msg = str(data["error"])
            if "not found" in error_msg.lower():
                raise OllamaModelError(error_msg)
            raise OllamaResponseError(error_msg)

        message = data.get("message") or {}
        content = str(message.get("content") or "")
        thinking = str(message.get("thinking") or "")

        raw_tool_calls = message.get("tool_calls") or []
        tool_calls: list[ToolCall] = []
        if isinstance(raw_tool_calls, list):
            for tc in raw_tool_calls:
                try:
                    tool_calls.append(ToolCall.model_validate(tc))
                except Exception as exc:
                    logger.warning("Skipping malformed tool_call payload: %s (%s)", tc, exc)

        return StreamChunk(
            content=content,
            thinking=thinking,
            tool_calls=tool_calls,
            done=bool(data.get("done", False)),
            done_reason=data.get("done_reason"),
            model=data.get("model"),
            eval_count=data.get("eval_count"),
            eval_duration=data.get("eval_duration"),
            prompt_eval_count=data.get("prompt_eval_count"),
        )
