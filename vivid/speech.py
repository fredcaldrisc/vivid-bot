"""Speech-to-text.

Claude cannot listen to audio, so recordings are turned into text first:

- English: OpenAI's transcription API (OPENAI_API_KEY). Handles short voice notes and long
  recordings (lectures, meetings) up to OpenAI's 25 MB file limit; WhatsApp media is at most 16 MB.
- Twi: GhanaNLP / Khaya ASR (ASR_URL + ASR_KEY), the main speech engine for Twi. Set ASR_URL to the
  transcription endpoint from the Khaya developer portal, e.g.
      https://translation-api.ghananlp.org/asr/v1/transcribe?language={lang}
  Check the exact URL and accepted audio formats in the portal: WhatsApp voice notes are OGG/Opus.

Reminders also use the Twi engine to find the task and time in a voice note; if no engine is
configured or it fails, VIVID asks the user to type the time instead.
"""

import logging

import requests

log = logging.getLogger(__name__)

EXTENSIONS = {"audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mp4": "m4a",
              "audio/m4a": "m4a", "audio/x-m4a": "m4a", "audio/aac": "m4a", "audio/wav": "wav",
              "audio/x-wav": "wav", "audio/webm": "webm", "audio/amr": "amr", "video/mp4": "mp4"}


def extension_for(mime: str) -> str:
    return EXTENSIONS.get(mime.split(";")[0].strip().lower(), "ogg")


class Transcriber:
    """Khaya / GhanaNLP ASR (Twi, and English if the portal offers it)."""

    def __init__(self, url: str = "", key: str = "", timeout: float = 180.0):
        self.url = url
        self.key = key
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return bool(self.url and self.key)

    def transcribe(self, audio: bytes, mime: str, lang: str = "tw") -> str | None:
        if not self.enabled:
            return None
        try:
            resp = requests.post(
                self.url.format(lang=lang),
                data=audio,
                headers={"Ocp-Apim-Subscription-Key": self.key, "Content-Type": mime.split(";")[0]},
                timeout=self.timeout,
            )
            if resp.status_code >= 400:
                log.warning("ASR failed (%s): %s", resp.status_code, resp.text[:300])
                return None
            try:
                body = resp.json()
            except ValueError:
                return resp.text.strip() or None
            if isinstance(body, str):
                return body.strip() or None
            if isinstance(body, dict):
                for key in ("text", "transcription", "transcript", "result"):
                    if isinstance(body.get(key), str):
                        return body[key].strip() or None
            log.warning("Unrecognised ASR response: %r", body)
        except requests.RequestException:
            log.exception("ASR request failed")
        return None


class OpenAITranscriber:
    """Transcription with OpenAI (detects the language itself).

    If the chosen model rejects a recording, or has been retired, the next one in FALLBACK_MODELS is tried. OpenAI
    retires whisper-1 and every gpt-4o transcription model on 26 February 2027, so an old model still named in
    OPENAI_TRANSCRIBE_MODEL then carries on with gpt-transcribe. From that date whisper-1 no longer helps and can go.
    """

    DEFAULT_MODEL = "gpt-transcribe"
    FALLBACK_MODELS = (DEFAULT_MODEL, "whisper-1")
    # Rejected recording (400, 413, 415, 422), or a model that is retired or not open to this key (403, 404, 410).
    # Key, quota and server errors are left out: another model won't fix those.
    TRY_NEXT_MODEL = {400, 403, 404, 410, 413, 415, 422}

    URL = "https://api.openai.com/v1/audio/transcriptions"
    MAX_BYTES = 25 * 1024 * 1024

    def __init__(self, api_key: str = "", model: str = DEFAULT_MODEL, timeout: float = 600.0):
        self.api_key = api_key
        self.model = model.strip() or self.DEFAULT_MODEL
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def _request(self, audio: bytes, mime: str, model: str, lang: str | None) -> requests.Response:
        data = {"model": model, "response_format": "json"}
        if lang:
            # gpt-transcribe takes a list of languages in place of the older models' single one.
            data["languages[]" if model.startswith("gpt-transcribe") else "language"] = lang
        return requests.post(
            self.URL,
            headers={"Authorization": f"Bearer {self.api_key}"},
            data=data,
            files={"file": (f"recording.{extension_for(mime)}", audio, mime.split(";")[0])},
            timeout=self.timeout,
        )

    def transcribe(self, audio: bytes, mime: str, lang: str | None = None) -> str | None:
        """lang=None lets OpenAI detect the language itself."""
        if not self.enabled:
            return None
        if len(audio) > self.MAX_BYTES:
            log.warning("Recording too large for OpenAI transcription (%d bytes)", len(audio))
            return None
        try:
            for model in dict.fromkeys((self.model, *self.FALLBACK_MODELS)):
                resp = self._request(audio, mime, model, lang)
                if resp.status_code < 400:
                    return (resp.json().get("text") or "").strip() or None
                log.warning("OpenAI transcription with %s failed (%s): %s", model, resp.status_code, resp.text[:300])
                if resp.status_code not in self.TRY_NEXT_MODEL:
                    break
        except (requests.RequestException, ValueError):
            log.exception("OpenAI transcription request failed")
        return None
