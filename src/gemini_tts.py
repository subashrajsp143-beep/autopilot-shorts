"""
Gemini 3.8 Flash TTS Helper (`gemini-3.8-flash-tts`)
----------------------------------------------------
Natural, expressive human-like Indian Hindi & English storytelling voices
using Google GenAI Interactions API (`v1beta`).

Replaces robotic Kokoro Hindi phonemizer voices with true human cadence,
natural Hindi pronunciation, and director-style emotional delivery.
"""

from __future__ import annotations

import base64
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.io import wavfile

DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"

# Expressive natural prebuilt voices for Hindi & English Shorts
GEMINI_VOICE_MALE_ENERGETIC = "Puck"     # Fast-paced, energetic young Hindi YouTuber
GEMINI_VOICE_MALE_DEEP = "Charon"        # Deep, suspenseful documentary narrator
GEMINI_VOICE_MALE_BOLD = "Fenrir"        # Bold, gripping thriller/mystery voice
GEMINI_VOICE_FEMALE_WARM = "Kore"        # Warm, expressive Hindi storyteller
GEMINI_VOICE_FEMALE_BRIGHT = "Aoede"     # Bright, lively Hindi narrator

_female_turn = 0


def _ensure_gemini_key() -> Optional[str]:
    key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if key:
        return key
    try:
        from batch_runner import ensure_credentials
        ensure_credentials()
    except Exception:
        pass
    key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    return key or None


def is_gemini_tts_available() -> bool:
    return _ensure_gemini_key() is not None


def resolve_gemini_voice(role_or_voice: Optional[str] = None, gender: str = "male") -> Tuple[str, str]:
    """Return (voice_name, style_hint) for Gemini 3.8 Flash TTS."""
    global _female_turn
    role = (role_or_voice or "").strip().lower()

    if role in ("puck", "charon", "fenrir", "kore", "aoede", "orus", "zephyr", "leda"):
        return role.capitalize(), "natural, energetic Indian Hindi YouTube Shorts storyteller"

    if role in ("b", "speaker_b", "speaker-b", "female"):
        v = GEMINI_VOICE_FEMALE_WARM if _female_turn % 2 == 0 else GEMINI_VOICE_FEMALE_BRIGHT
        _female_turn += 1
        return v, "expressive, warm, natural Indian Hindi storytelling voice"

    if role in ("a", "speaker_a", "speaker-a"):
        return GEMINI_VOICE_MALE_ENERGETIC, "expressive, witty, natural Indian Hindi character voice"

    if gender == "female":
        v = GEMINI_VOICE_FEMALE_WARM if _female_turn % 2 == 0 else GEMINI_VOICE_FEMALE_BRIGHT
        _female_turn += 1
        return v, "expressive, clear, engaging Indian Hindi storyteller"

    if role in ("narrator", "mystery", "doc"):
        return GEMINI_VOICE_MALE_DEEP, "deep, suspenseful, gripping Indian Hindi documentary narrator"

    return GEMINI_VOICE_MALE_ENERGETIC, "energetic, fast-paced, natural Indian Hindi YouTube Shorts storyteller"


def gemini_synthesize_wav(
    text: str,
    output_wav_path: str,
    *,
    voice: str = "Puck",
    style: str = "energetic, natural Indian Hindi YouTube Shorts storyteller",
) -> Dict[str, Any]:
    """Synthesize speech via Gemini 3.8 Flash TTS and write WAV to disk."""
    api_key = _ensure_gemini_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    from google import genai

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta", "timeout": 18000})
    ix = client.interactions.create(
        model=DEFAULT_TTS_MODEL,
        input=[{
            "type": "user_input",
            "content": [{
                "type": "text",
                "text": text.strip(),
                "annotations": [{"type": "speech_metadata", "style": style}],
            }],
        }],
        response_format={"type": "audio"},
        generation_config={"speech_config": [{"voice": voice}]},
    )

    if not ix.output_audio or not ix.output_audio.data:
        raise RuntimeError(f"Gemini TTS returned no audio (status={ix.status})")

    raw = base64.b64decode(ix.output_audio.data) if isinstance(ix.output_audio.data, str) else ix.output_audio.data
    out_p = Path(output_wav_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes(raw)

    dur = 0.0
    try:
        probe = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(out_p)],
            text=True,
        ).strip()
        dur = float(probe)
    except Exception:
        pass

    return {"ok": True, "output_path": str(out_p), "duration": dur, "voice": voice}


def gemini_synthesize_pcm(
    text: str,
    tmp_dir: Path,
    stem: str,
    *,
    role_or_voice: Optional[str] = None,
    emotion: Optional[str] = None,
) -> Tuple[np.ndarray, float, str]:
    """Synthesize and return (pcm_48k_stereo_int16, duration_sec, voice_name)."""
    voice, base_style = resolve_gemini_voice(role_or_voice)
    if emotion:
        style = f"{emotion}, {base_style}"
    else:
        style = base_style

    tmp_dir = Path(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    raw_wav = tmp_dir / f"{stem}_gem_raw.wav"
    wav_48 = tmp_dir / f"{stem}_gem_48k.wav"

    try:
        gemini_synthesize_wav(text, str(raw_wav), voice=voice, style=style)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(raw_wav), "-ar", "48000", "-ac", "2", str(wav_48)],
            check=True,
        )
        _, pcm = wavfile.read(wav_48)
        if pcm.ndim == 1:
            pcm = np.stack([pcm, pcm], axis=1)
        pcm = pcm.astype(np.int16, copy=False)
        return pcm, len(pcm) / 48000.0, voice
    finally:
        raw_wav.unlink(missing_ok=True)
        wav_48.unlink(missing_ok=True)
