"""Dictation and spoken replies of the chat."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from config.settings import get_user_data_dir
from interface.components.chat_message import ChatMessageWidget
from interface.components.icons import icon_size, make_icon
from interface.pages.chat_part import ChatPart
from interface.styles.theme import PALETTE, px, repolish
from interface.workers import SpeakWorker, TranscribeWorker
from voice.recorder import MicRecorder
from voice.stt import SpeechToText, stt_available
from voice.text_cleanup import speakable_text
from voice.tts import TextToSpeech, tts_available


class ChatVoice(ChatPart):
    """Dictation and spoken replies of the chat."""

    def setup(self) -> None:
        settings = self._orchestrator.settings
        self.stt = SpeechToText(settings.stt_model) if stt_available() else None
        self.tts = TextToSpeech(get_user_data_dir() / "voices", settings.language) if tts_available() else None
        self.recorder = MicRecorder() if self.stt is not None else None
        self.transcriber: TranscribeWorker | None = None
        self.speaker: SpeakWorker | None = None
        self.speaking_bubble: ChatMessageWidget | None = None
        self.mic_btn = QPushButton(self.page._composer)
        self.mic_btn.setObjectName("IconButton")
        self.mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_btn.setIcon(make_icon("mic", PALETTE["text_secondary"], 17))
        self.mic_btn.setIconSize(icon_size(17))
        self.mic_btn.setFixedSize(px(30), px(30))
        self.mic_btn.pressed.connect(self.on_mic_pressed)
        self.mic_btn.released.connect(self.on_mic_released)
        self.mic_btn.setVisible(self.recorder is not None)
        self.page._composer.extra_left.addWidget(self.mic_btn)

    def sync_settings(self) -> None:
        settings = self._orchestrator.settings
        if self.stt is not None and self.stt.model_size != settings.stt_model:
            self.stt = SpeechToText(settings.stt_model)
        if self.tts is not None:
            self.tts.language = settings.language

    def on_mic_pressed(self) -> None:
        if self.recorder is None or self.transcriber is not None:
            return
        try:
            self.recorder.start()
        except Exception as exc:
            self.page._show_notice(self._i18n.t("voice.mic_error", error=str(exc)), "warning")
            return
        self.mic_btn.setProperty("recording", True)
        repolish(self.mic_btn)
        self.page._set_mood("listening")

    def on_mic_released(self) -> None:
        if self.recorder is None or not self.recorder.recording:
            return
        audio = self.recorder.stop()
        self.mic_btn.setProperty("recording", False)
        repolish(self.mic_btn)
        self.page._show_notice(self._i18n.t("voice.transcribing"), "info")
        language = "pt" if self._i18n.language.startswith("pt") else "en"
        self.transcriber = TranscribeWorker(self.stt, audio, language, parent=self.page)
        self.transcriber.done.connect(self.on_transcribed)
        self.transcriber.failed.connect(self.on_stt_failed)
        self.transcriber.finished.connect(self.on_transcriber_finished)
        self.transcriber.start()

    def on_transcribed(self, text: str) -> None:
        self.page._memory_notice.setVisible(False)
        if not text:
            self.page._show_notice(self._i18n.t("voice.nothing_heard"), "warning")
            self.page._set_mood(None)
            return
        current = self.page._composer.text().strip()
        self.page._input_edit.setPlainText(f"{current} {text}".strip())
        self.page._input_edit.moveCursor(self.page._input_edit.textCursor().MoveOperation.End)
        if self._orchestrator.settings.auto_send_dictation:
            self.page._on_send_clicked()

    def on_stt_failed(self, error: str) -> None:
        self.page._show_notice(self._i18n.t("voice.stt_error", error=error), "warning")
        self.page._set_mood(None)

    def on_tts_failed(self, error: str) -> None:
        self.page._show_notice(self._i18n.t("voice.tts_error", error=error), "warning")

    def on_transcriber_finished(self) -> None:
        if self.transcriber is not None:
            self.transcriber.deleteLater()
            self.transcriber = None

    def toggle_speak(self, bubble: ChatMessageWidget) -> None:
        stopping_same = self.speaker is not None and self.speaking_bubble is bubble
        self.stop_speaking()
        if stopping_same or self.tts is None:
            return
        text = speakable_text(bubble.content, self._i18n.t("voice.code_placeholder"))
        if not text:
            return
        if not self.tts.is_installed():
            self.page._show_notice(self._i18n.t("voice.downloading_voice"), "info")
        self.speaking_bubble = bubble
        self.set_speaking_ui(bubble, True)
        self.speaker = SpeakWorker(self.tts, text, parent=self.page)
        self.speaker.failed.connect(self.on_tts_failed)
        self.speaker.finished.connect(self.on_speaker_finished)
        self.page._set_mood("writing")
        self.speaker.start()

    def stop_speaking(self) -> None:
        if self.speaker is not None:
            self.speaker.stop()

    def on_speaker_finished(self) -> None:
        if self.speaking_bubble is not None:
            self.set_speaking_ui(self.speaking_bubble, False)
        self.speaking_bubble = None
        if self.speaker is not None:
            self.speaker.deleteLater()
            self.speaker = None
        if not self.page._is_generating():
            self.page._set_mood(None)

    @staticmethod
    def set_speaking_ui(bubble: ChatMessageWidget, speaking: bool) -> None:
        if bubble.speak_button is not None:
            bubble.speak_button.setProperty("speaking", speaking)
            repolish(bubble.speak_button)
