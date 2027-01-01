import base64
import binascii
import hashlib
import os
import tempfile
import urllib.request

import kaldi_native_fbank as knf
import numpy as np
import onnxruntime as ort


MODEL_REVISION = "6a61a1833ff2583aabeba044f5c8221f00b67ceb"
MODEL_URL = (
    "https://huggingface.co/onnx-community/"
    "wespeaker-voxceleb-resnet34-LM/resolve/"
    f"{MODEL_REVISION}/onnx/model.onnx"
)
MODEL_SHA256 = "3955447b0499dc9e0a4541a895df08b03c69098eba4e56c02b5603e9f7f4fcbb"
MODEL_FILENAME = "wespeaker-resnet34-lm.onnx"

_sessions = {}


class VoiceModelUnavailable(RuntimeError):
    pass


def decode_voice_data_url(voice_data):
    if not isinstance(voice_data, str):
        raise ValueError("Voice data must be a base64 audio data URL.")

    header, separator, encoded = voice_data.partition(",")
    metadata = header[5:].split(";") if header.lower().startswith("data:") else []
    mime_type = metadata[0].lower() if metadata else ""
    if (
        not separator
        or mime_type not in {
            "audio/wav",
            "audio/x-wav",
            "audio/webm",
            "audio/ogg",
            "audio/mp4",
        }
        or "base64" not in {part.lower() for part in metadata[1:]}
    ):
        raise ValueError("Voice data must use a supported base64 audio format.")

    try:
        voice_bytes = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("Voice data contains invalid base64.") from error
    if not voice_bytes:
        raise ValueError("Voice data is empty.")
    return voice_bytes


def _model_path(cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    model_path = os.path.join(cache_dir, MODEL_FILENAME)
    if os.path.isfile(model_path):
        return model_path

    temporary_path = None
    try:
        file_descriptor, temporary_path = tempfile.mkstemp(
            dir=cache_dir,
            prefix=".wespeaker-",
            suffix=".download",
        )
        digest = hashlib.sha256()
        with os.fdopen(file_descriptor, "wb") as model_file:
            with urllib.request.urlopen(MODEL_URL, timeout=60) as response:
                while chunk := response.read(1024 * 1024):
                    digest.update(chunk)
                    model_file.write(chunk)
        if digest.hexdigest() != MODEL_SHA256:
            raise VoiceModelUnavailable(
                "Downloaded voice model failed its SHA-256 integrity check."
            )
        os.replace(temporary_path, model_path)
        temporary_path = None
        return model_path
    except VoiceModelUnavailable:
        raise
    except (OSError, TimeoutError) as error:
        raise VoiceModelUnavailable(
            "Unable to download the local voice-recognition model."
        ) from error
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.remove(temporary_path)


def _get_session(cache_dir):
    model_path = _model_path(cache_dir)
    session = _sessions.get(model_path)
    if session is not None:
        return session

    options = ort.SessionOptions()
    options.inter_op_num_threads = 1
    options.intra_op_num_threads = 1
    try:
        session = ort.InferenceSession(
            model_path,
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
    except (OSError, RuntimeError) as error:
        raise VoiceModelUnavailable(
            "Unable to initialize the local voice-recognition model."
        ) from error
    if len(session.get_inputs()) != 1 or len(session.get_outputs()) != 1:
        raise VoiceModelUnavailable(
            "The downloaded voice model has an unsupported input/output format."
        )
    _sessions[model_path] = session
    return session


def extract_voice_embedding(audio, sample_rate, cache_dir):
    if audio is None or sample_rate != 16000 or np.size(audio) < 400:
        return None

    options = knf.FbankOptions()
    options.frame_opts.dither = 0
    options.frame_opts.window_type = "hamming"
    options.frame_opts.snip_edges = True
    options.mel_opts.num_bins = 80

    fbank = knf.OnlineFbank(options)
    waveform = np.asarray(audio, dtype=np.float32).reshape(-1)
    fbank.accept_waveform(sample_rate, (waveform * 32768.0).tolist())
    if fbank.num_frames_ready < 9:
        return None

    features = np.stack(
        [fbank.get_frame(index) for index in range(fbank.num_frames_ready)]
    ).astype(np.float32)
    features -= features.mean(axis=0, keepdims=True)

    session = _get_session(cache_dir)
    input_name = session.get_inputs()[0].name
    output_name = session.get_outputs()[0].name
    embedding = session.run(
        [output_name],
        {input_name: features[np.newaxis, :, :]},
    )[0].reshape(-1)
    norm = float(np.linalg.norm(embedding))
    if not np.isfinite(norm) or norm <= 1e-9:
        return None
    return embedding / norm
