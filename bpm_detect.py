"""BPM detection from audio via ffmpeg + numpy (no librosa/aubio)."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np

BPM_CACHE_PATH = Path(__file__).parent / "data" / "audio_files" / ".bpm_cache.json"
DEFAULT_SR = 22050
DEFAULT_MAX_SECONDS = 90


def _ffmpeg_path() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    local = Path.home() / "bin" / "ffmpeg"
    if local.is_file():
        return str(local)
    return None


def ffmpeg_available() -> bool:
    return _ffmpeg_path() is not None


def detect_bpm(audio_path: str | Path, sr: int = DEFAULT_SR, max_seconds: float = DEFAULT_MAX_SECONDS) -> float:
    ffmpeg = _ffmpeg_path()
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found")

    audio_path = str(audio_path)
    result = subprocess.run(
        [
            ffmpeg,
            "-loglevel",
            "error",
            "-i",
            audio_path,
            "-t",
            str(max_seconds),
            "-ar",
            str(sr),
            "-ac",
            "1",
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(stderr or "ffmpeg failed to decode audio")

    audio = np.frombuffer(result.stdout, dtype=np.float32)
    if len(audio) < sr:
        raise RuntimeError("Audio too short for BPM analysis")

    hop = 512
    n_frames = len(audio) // hop
    energy = np.array([np.sum(audio[i * hop : i * hop + hop] ** 2) for i in range(n_frames)])
    onset = np.maximum(0, np.diff(energy))

    ac = np.correlate(onset, onset, mode="full")
    ac = ac[len(ac) // 2 :]

    fps = sr / hop
    min_lag = int(fps * 60 / 200)
    max_lag = int(fps * 60 / 60)
    best_lag = int(np.argmax(ac[min_lag:max_lag]) + min_lag)

    return 60.0 * fps / best_lag


def _load_cache() -> dict:
    if not BPM_CACHE_PATH.exists():
        return {}
    try:
        with BPM_CACHE_PATH.open(encoding="utf-8") as handle:
            return json.load(handle)
    except (json.JSONDecodeError, OSError):
        return {}


def _save_cache(cache: dict) -> None:
    BPM_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with BPM_CACHE_PATH.open("w", encoding="utf-8") as handle:
        json.dump(cache, handle, indent=2)


def get_detected_bpm(path: Path) -> int | None:
    cache = _load_cache()
    mtime = path.stat().st_mtime
    cached = cache.get(path.name)
    if cached and cached.get("mtime") == mtime:
        return cached.get("bpm")

    if not ffmpeg_available():
        return None

    try:
        bpm = int(round(detect_bpm(path)))
    except (RuntimeError, OSError, ValueError):
        return None

    if not 1 <= bpm <= 300:
        return None

    cache[path.name] = {"bpm": bpm, "mtime": mtime}
    _save_cache(cache)
    return bpm
