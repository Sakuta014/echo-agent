"""Pipecat Smart Turn v3.2 on the CPU. Input is the existing mono PCM16 stream."""
import logging
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parents[2] / "models/smart-turn-v3.2-cpu.onnx"
WINDOW = 8 * 16000


def mel_bank():
    # Whisper uses 80 area-normalized triangular filters on the Slaney mel scale.
    mel = np.linspace(0, 15 + 27 * np.log(8) / np.log(6.4), 82)
    hz = np.where(mel < 15, mel * (1000 / 15), 1000 * 6.4 ** ((mel - 15) / 27))
    bins = np.arange(201) * 40
    ramps = (bins - hz[:-1, None]) / np.diff(hz)[:, None]
    filters = np.maximum(0, np.minimum(ramps[:-1], 1 - ramps[1:]))
    return filters * (2 / (hz[2:] - hz[:-2]))[:, None]


MEL = mel_bank()
HANN = np.hanning(401)[:-1]


def features(pcm):
    audio = np.frombuffer(pcm, dtype="<i2")[-WINDOW:].astype(np.float32) / 32768
    audio = np.pad(audio, (WINDOW - len(audio), 0))
    audio = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(audio, 200, mode="reflect"), 400)
    spectrum = np.fft.rfft(frames[:-1:160] * HANN).astype(np.complex64)
    power = np.abs(spectrum.astype(np.complex128)) ** 2
    # Avoid a large BLAS thread pool on small matrices.
    logmel = np.log10(np.maximum(1e-10, np.einsum("mf,tf->mt", MEL, power)))
    logmel = np.maximum(logmel, logmel.max() - 8)
    return np.ascontiguousarray((logmel[None] + 4) / 4, dtype=np.float32)


class SmartTurn:
    def __init__(self, model=MODEL):
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        self.name = self.session.get_inputs()[0].name
        self.score(bytes(1024))  # warm before the first pause

    def score(self, pcm):
        value = self.session.run(None, {self.name: features(pcm)})[0]
        return float(value.ravel()[0])


def load():
    if MODEL.is_file():
        try:
            return SmartTurn()
        except Exception:
            logging.getLogger(__name__).warning("Smart Turn unavailable, using fixed silence", exc_info=True)
    return None
