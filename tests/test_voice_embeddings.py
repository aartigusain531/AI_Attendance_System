import base64
from types import SimpleNamespace

import numpy as np
import pytest

import config
from models import voice_embeddings


def test_decode_voice_data_url_accepts_media_recorder_codec_parameters():
    audio = b"sample audio"
    voice_data = (
        "data:audio/webm;codecs=opus;base64,"
        + base64.b64encode(audio).decode("ascii")
    )

    assert voice_embeddings.decode_voice_data_url(voice_data) == audio


@pytest.mark.parametrize(
    "voice_data",
    [
        None,
        "not-a-data-url",
        "data:text/plain;base64,YWJj",
        "data:audio/webm,YWJj",
        "data:audio/webm;base64,%%%=",
        "data:audio/webm;base64,",
    ],
)
def test_decode_voice_data_url_rejects_invalid_payloads(voice_data):
    with pytest.raises(ValueError):
        voice_embeddings.decode_voice_data_url(voice_data)


def test_extract_voice_embedding_uses_normalized_model_embedding(monkeypatch):
    class Session:
        def get_inputs(self):
            return [SimpleNamespace(name="input_features")]

        def get_outputs(self):
            return [SimpleNamespace(name="last_hidden_state")]

        def run(self, output_names, inputs):
            assert output_names == ["last_hidden_state"]
            assert inputs["input_features"].shape[0] == 1
            assert inputs["input_features"].shape[2] == 80
            return [np.array([[3.0, 4.0]], dtype=np.float32)]

    monkeypatch.setattr(voice_embeddings, "_get_session", lambda _: Session())
    audio = np.sin(np.arange(16000, dtype=np.float32) * (2 * np.pi / 80)) * 0.1

    embedding = voice_embeddings.extract_voice_embedding(audio, 16000, "unused")

    assert embedding == pytest.approx([0.6, 0.8])


def test_extract_voice_embedding_rejects_too_short_audio():
    assert voice_embeddings.extract_voice_embedding(
        np.zeros(399, dtype=np.float32),
        16000,
        "unused",
    ) is None


def test_voice_attendance_threshold_is_50_percent():
    assert config.VOICE_MATCH_THRESHOLD == 0.50
    assert config.VOICE_FACE_MATCH_THRESHOLD == 0.50
