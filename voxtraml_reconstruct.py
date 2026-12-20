#!/usr/bin/env python3
"""
voxtraml_reconstruct.py — Speech WAV to Reconstructable VoxtraML 1.0 (.voxtraml)

Analyzes an input speech WAV file and extracts a strictly valid VoxtraML 1.0
document containing:
  - <voice-profile> and <voice-signature> (median F0, F0 IQR, HNR, F1..F4, spectral tilt)
  - Exact VAD-segmented <phrase> and <break> timings
  - Per-word <word>/<syllable>/<phoneme> spans with measured acoustic prominence/emphasis
  - 10 ms continuous <curves> (f0, rms, voiced, plus 23 arkit:* blendshape curves by default)
  - <reconstruction><source-audio>, <voice-signature>, and compact zlib+base64
    WORLD acoustic frames (world-mgc-bap-v1: F0 + 36-dim coded spectral envelope + 3-dim BAP)

When passed to voxtraml_render.py or voxtraml-to-wav.html, the speech is reconstructed
with near-original speaker identity, tone, pitch, emphasis, and pauses, while still
honoring any user edits made to <phrase>/<word> pitch-offset-st and gain-db.

Exit codes:
  0  Success
  1  Runtime / IO error
  2  CLI usage error
"""

from __future__ import annotations

import argparse
import base64
import datetime
import io
import math
import re
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import librosa
import numpy as np
import parselmouth
import pyworld as pw
import soundfile as sf

# Import IPA/viseme helpers from sibling voxtraml_tts.py
sys.path.insert(0, str(Path(__file__).resolve().parent))
import voxtraml_tts as vtts

NS = "https://voxtraml.org/ns/1.0"

ARKIT_MOUTH_SHAPES = [
    "jawOpen", "jawForward", "mouthClose", "mouthFunnel", "mouthPucker",
    "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugUpper", "mouthShrugLower",
    "mouthPressLeft", "mouthPressRight", "mouthUpperUpLeft", "mouthUpperUpRight",
    "mouthLowerDownLeft", "mouthLowerDownRight", "tongueOut",
    "browInnerUp", "browDownLeft", "browDownRight",
]

ARKIT_IPA: Dict[str, Dict[str, float]] = {
    "p":  {"mouthClose": 1.0, "mouthPressLeft": 0.6, "mouthPressRight": 0.6, "jaw": 0.00},
    "b":  {"mouthClose": 1.0, "mouthPressLeft": 0.6, "mouthPressRight": 0.6, "jaw": 0.00},
    "m":  {"mouthClose": 1.0, "mouthPressLeft": 0.55, "mouthPressRight": 0.55, "jaw": 0.00},
    "f":  {"mouthRollLower": 0.75, "mouthUpperUpLeft": 0.35, "mouthUpperUpRight": 0.35, "mouthClose": 0.20, "jaw": 0.06},
    "v":  {"mouthRollLower": 0.75, "mouthUpperUpLeft": 0.35, "mouthUpperUpRight": 0.35, "mouthClose": 0.20, "jaw": 0.06},
    "θ":  {"tongueOut": 0.45, "jaw": 0.18, "mouthLowerDownLeft": 0.15, "mouthLowerDownRight": 0.15},
    "ð":  {"tongueOut": 0.40, "jaw": 0.16, "mouthLowerDownLeft": 0.12, "mouthLowerDownRight": 0.12},
    "t":  {"jaw": 0.14, "mouthUpperUpLeft": 0.10, "mouthUpperUpRight": 0.10},
    "d":  {"jaw": 0.14, "mouthUpperUpLeft": 0.10, "mouthUpperUpRight": 0.10},
    "n":  {"jaw": 0.15, "tongueOut": 0.10},
    "l":  {"jaw": 0.24, "tongueOut": 0.35},
    "s":  {"mouthStretchLeft": 0.35, "mouthStretchRight": 0.35, "mouthUpperUpLeft": 0.10, "mouthUpperUpRight": 0.10, "jaw": 0.08},
    "z":  {"mouthStretchLeft": 0.35, "mouthStretchRight": 0.35, "mouthUpperUpLeft": 0.10, "mouthUpperUpRight": 0.10, "jaw": 0.08},
    "ʃ":  {"mouthFunnel": 0.50, "mouthPucker": 0.40, "mouthShrugUpper": 0.20, "mouthShrugLower": 0.20, "jaw": 0.12},
    "ʒ":  {"mouthFunnel": 0.50, "mouthPucker": 0.40, "mouthShrugUpper": 0.20, "mouthShrugLower": 0.20, "jaw": 0.12},
    "tʃ": {"mouthFunnel": 0.55, "mouthPucker": 0.40, "mouthShrugUpper": 0.20, "mouthShrugLower": 0.20, "jaw": 0.12},
    "dʒ": {"mouthFunnel": 0.55, "mouthPucker": 0.40, "mouthShrugUpper": 0.20, "mouthShrugLower": 0.20, "jaw": 0.12},
    "k":  {"jaw": 0.22}, "ɡ": {"jaw": 0.22}, "g": {"jaw": 0.22},
    "ŋ":  {"jaw": 0.20},
    "h":  {"jaw": 0.30},
    "ɹ":  {"mouthFunnel": 0.35, "mouthPucker": 0.30, "jaw": 0.22},
    "r":  {"mouthFunnel": 0.35, "mouthPucker": 0.30, "jaw": 0.22},
    "ɾ":  {"jaw": 0.18},
    "w":  {"mouthFunnel": 0.70, "mouthPucker": 0.70, "jaw": 0.12},
    "ʍ":  {"mouthFunnel": 0.70, "mouthPucker": 0.70, "jaw": 0.12},
    "j":  {"mouthStretchLeft": 0.40, "mouthStretchRight": 0.40, "jaw": 0.14},
    "iː": {"mouthStretchLeft": 0.55, "mouthStretchRight": 0.55, "mouthSmileLeft": 0.30, "mouthSmileRight": 0.30, "jaw": 0.15},
    "i":  {"mouthStretchLeft": 0.55, "mouthStretchRight": 0.55, "mouthSmileLeft": 0.30, "mouthSmileRight": 0.30, "jaw": 0.15},
    "ɪ":  {"mouthStretchLeft": 0.45, "mouthStretchRight": 0.45, "mouthSmileLeft": 0.15, "mouthSmileRight": 0.15, "jaw": 0.22},
    "e":  {"mouthStretchLeft": 0.40, "mouthStretchRight": 0.40, "jaw": 0.35},
    "eɪ": {"mouthStretchLeft": 0.45, "mouthStretchRight": 0.45, "mouthSmileLeft": 0.15, "mouthSmileRight": 0.15, "jaw": 0.35},
    "ɛ":  {"mouthStretchLeft": 0.30, "mouthStretchRight": 0.30, "jaw": 0.48, "mouthLowerDownLeft": 0.15, "mouthLowerDownRight": 0.15},
    "æ":  {"jaw": 0.72, "mouthStretchLeft": 0.25, "mouthStretchRight": 0.25, "mouthLowerDownLeft": 0.35, "mouthLowerDownRight": 0.35},
    "a":  {"jaw": 0.80, "mouthLowerDownLeft": 0.40, "mouthLowerDownRight": 0.40},
    "ɑː": {"jaw": 0.85, "mouthLowerDownLeft": 0.45, "mouthLowerDownRight": 0.45, "mouthFunnel": 0.10},
    "ɑ":  {"jaw": 0.82, "mouthLowerDownLeft": 0.42, "mouthLowerDownRight": 0.42, "mouthFunnel": 0.10},
    "ɒ":  {"jaw": 0.70, "mouthFunnel": 0.35, "mouthLowerDownLeft": 0.30, "mouthLowerDownRight": 0.30},
    "ʌ":  {"jaw": 0.55, "mouthLowerDownLeft": 0.20, "mouthLowerDownRight": 0.20},
    "ə":  {"jaw": 0.32},
    "ɚ":  {"jaw": 0.30, "mouthFunnel": 0.30, "mouthPucker": 0.25},
    "ɝ":  {"jaw": 0.34, "mouthFunnel": 0.30, "mouthPucker": 0.25},
    "ɜː": {"jaw": 0.36, "mouthFunnel": 0.30, "mouthPucker": 0.25},
    "ɜ":  {"jaw": 0.36, "mouthFunnel": 0.30, "mouthPucker": 0.25},
    "ɔː": {"jaw": 0.60, "mouthFunnel": 0.50, "mouthPucker": 0.30},
    "ɔ":  {"jaw": 0.58, "mouthFunnel": 0.50, "mouthPucker": 0.30},
    "o":  {"jaw": 0.45, "mouthFunnel": 0.55, "mouthPucker": 0.35},
    "oʊ": {"jaw": 0.45, "mouthFunnel": 0.55, "mouthPucker": 0.40},
    "ʊ":  {"jaw": 0.25, "mouthFunnel": 0.60, "mouthPucker": 0.50},
    "uː": {"jaw": 0.18, "mouthFunnel": 0.75, "mouthPucker": 0.70},
    "u":  {"jaw": 0.18, "mouthFunnel": 0.75, "mouthPucker": 0.70},
    "y":  {"jaw": 0.18, "mouthFunnel": 0.70, "mouthPucker": 0.65},
    "aɪ": {"jaw": 0.78, "mouthLowerDownLeft": 0.35, "mouthLowerDownRight": 0.35},
    "aʊ": {"jaw": 0.75, "mouthLowerDownLeft": 0.35, "mouthLowerDownRight": 0.35},
    "ɔɪ": {"jaw": 0.55, "mouthFunnel": 0.50, "mouthPucker": 0.30},
}

_ARKIT_IPA_KEYS_DESC = sorted(ARKIT_IPA.keys(), key=len, reverse=True)


def _arkit_recipe_for_ipa(ipa: str) -> Dict[str, float]:
    s = (ipa or "").strip()
    if s in ARKIT_IPA:
        return ARKIT_IPA[s]
    stripped = re.sub(r"[ˈˌ.]", "", s)
    if stripped in ARKIT_IPA:
        return ARKIT_IPA[stripped]
    no_len = stripped.replace("ː", "")
    if no_len in ARKIT_IPA:
        return ARKIT_IPA[no_len]
    for k in _ARKIT_IPA_KEYS_DESC:
        if stripped.startswith(k):
            return ARKIT_IPA[k]
    return {"jaw": 0.25}


def _cosine_ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 0.5 - 0.5 * math.cos(math.pi * x)


def build_arkit_curves(
    phoneme_spans: List[Tuple[int, int, str, bool, float]],
    rms_norm_10: np.ndarray,
    step_ms: int = 10,
) -> Dict[str, np.ndarray]:
    """Generate 23 explicit arkit:* curves at 10ms step with coarticulation ramps & lip-seal enforcement."""
    n = len(rms_norm_10)
    curves = {name: np.zeros(n, dtype=np.float64) for name in ARKIT_MOUTH_SHAPES}
    if not phoneme_spans or n == 0:
        return curves

    frame_ms = 1000.0 / 30.0
    for i in range(n):
        t = i * step_ms
        rms = float(rms_norm_10[i])
        acc: Dict[str, float] = {name: 0.0 for name in ARKIT_MOUTH_SHAPES}
        jaw_acc = 0.0
        seal_w = 0.0

        for s_ms, e_ms, ipa, seal, emph in phoneme_spans:
            dur = max(1.0, float(e_ms - s_ms))
            atk = min(dur * 0.45, max(15.0, frame_ms * 0.8))
            rel = min(dur * 0.45, max(20.0, frame_ms * 1.0))
            if t < s_ms - atk * 0.5 or t > e_ms + rel * 0.5:
                continue
            if t < s_ms + atk * 0.5:
                env = _cosine_ease((t - (s_ms - atk * 0.5)) / max(1.0, atk))
            elif t > e_ms - rel * 0.5:
                env = 1.0 - _cosine_ease((t - (e_ms - rel * 0.5)) / max(1.0, rel))
            else:
                env = 1.0
            if env <= 1e-3:
                continue

            rec = _arkit_recipe_for_ipa(ipa)
            w_scale = env * (0.65 + 0.35 * emph)
            for k, v in rec.items():
                if k == "jaw":
                    jaw_acc = max(jaw_acc, v * w_scale)
                elif k in acc:
                    acc[k] = max(acc[k], v * w_scale)
            if seal or ipa in ("p", "b", "m"):
                seal_w = max(seal_w, env)
            if emph >= 0.78:
                acc["browInnerUp"] = max(acc["browInnerUp"], 0.25 * env * (emph - 0.5))

        # Modulate jaw by acoustic RMS energy and enforce bilabial lip seal
        jaw_open = min(1.0, jaw_acc * (0.45 + 0.75 * rms) * (1.0 - 0.92 * seal_w))
        acc["jawOpen"] = jaw_open
        if seal_w > 0.35:
            acc["mouthClose"] = max(acc["mouthClose"], seal_w)

        for name in ARKIT_MOUTH_SHAPES:
            curves[name][i] = min(1.0, max(0.0, acc[name]))

    return curves



# ---------------------------------------------------------------------------
# JALI (Jaw and Lip, Edwards et al. SIGGRAPH 2016) + FACS Action Units
# ---------------------------------------------------------------------------

JALI_CURVES: List[str] = [
    "jaw",
    "lip",
    "lipPucker",
    "lipFunnel",
    "lipStretch",
    "lipPress",
    "lipRoll",
    "upperLipRaise",
    "lowerLipDepress",
    "tongueTip",
    "tongueBack",
]

FACS_AUS: List[str] = [
    "AU01",  # Inner Brow Raiser
    "AU02",  # Outer Brow Raiser
    "AU04",  # Brow Lowerer
    "AU06",  # Cheek Raiser
    "AU10",  # Upper Lip Raiser
    "AU12",  # Lip Corner Puller
    "AU14",  # Dimpler
    "AU15",  # Lip Corner Depressor
    "AU16",  # Lower Lip Depressor
    "AU17",  # Chin Raiser
    "AU18",  # Lip Puckerer
    "AU20",  # Lip Stretcher
    "AU22",  # Lip Funneler
    "AU23",  # Lip Tightener
    "AU24",  # Lip Pressor
    "AU25",  # Lips Part
    "AU26",  # Jaw Drop
    "AU27",  # Mouth Stretch
    "AU28",  # Lip Suck
]

JALI_STYLE_PARAMS: Dict[str, Tuple[float, float, float]] = {
    "conversational": (0.88, 0.92, 0.58),
    "enunciated":     (1.04, 1.24, 0.72),
    "mumbled":        (0.46, 0.48, 0.25),
    "emphatic":       (1.26, 1.22, 1.00),
}

IPA_TO_JALI: Dict[str, Dict[str, float]] = {
    "p":  {"jaw": 0.04, "lip": 0.88, "lipPress": 0.92, "lipRoll": 0.42},
    "b":  {"jaw": 0.05, "lip": 0.85, "lipPress": 0.88, "lipRoll": 0.36},
    "m":  {"jaw": 0.04, "lip": 0.82, "lipPress": 0.85, "lipRoll": 0.32},
    "f":  {"jaw": 0.14, "lip": 0.82, "lipRoll": 0.78, "upperLipRaise": 0.34, "lipStretch": 0.18},
    "v":  {"jaw": 0.14, "lip": 0.78, "lipRoll": 0.72, "upperLipRaise": 0.30, "lipStretch": 0.16},
    "θ":  {"jaw": 0.22, "lip": 0.46, "tongueTip": 0.85, "lowerLipDepress": 0.18},
    "ð":  {"jaw": 0.22, "lip": 0.44, "tongueTip": 0.80, "lowerLipDepress": 0.16},
    "t":  {"jaw": 0.20, "lip": 0.38, "tongueTip": 0.72, "lipStretch": 0.18},
    "d":  {"jaw": 0.20, "lip": 0.36, "tongueTip": 0.68, "lipStretch": 0.16},
    "n":  {"jaw": 0.20, "lip": 0.34, "tongueTip": 0.66, "lipStretch": 0.14},
    "l":  {"jaw": 0.28, "lip": 0.38, "tongueTip": 0.78, "lowerLipDepress": 0.14},
    "s":  {"jaw": 0.14, "lip": 0.62, "lipStretch": 0.56, "upperLipRaise": 0.18, "tongueTip": 0.45},
    "z":  {"jaw": 0.14, "lip": 0.60, "lipStretch": 0.52, "upperLipRaise": 0.16, "tongueTip": 0.42},
    "ʃ":  {"jaw": 0.20, "lip": 0.86, "lipFunnel": 0.84, "lipPucker": 0.54},
    "ʒ":  {"jaw": 0.20, "lip": 0.82, "lipFunnel": 0.80, "lipPucker": 0.50},
    "tʃ": {"jaw": 0.20, "lip": 0.88, "lipFunnel": 0.84, "lipPucker": 0.56, "tongueTip": 0.45},
    "dʒ": {"jaw": 0.20, "lip": 0.84, "lipFunnel": 0.80, "lipPucker": 0.52, "tongueTip": 0.42},
    "k":  {"jaw": 0.32, "lip": 0.26, "tongueBack": 0.82},
    "ɡ":  {"jaw": 0.32, "lip": 0.26, "tongueBack": 0.80},
    "g":  {"jaw": 0.32, "lip": 0.26, "tongueBack": 0.80},
    "ŋ":  {"jaw": 0.30, "lip": 0.24, "tongueBack": 0.78},
    "h":  {"jaw": 0.36, "lip": 0.22, "lowerLipDepress": 0.16},
    "ɹ":  {"jaw": 0.24, "lip": 0.64, "lipFunnel": 0.48, "lipPucker": 0.42, "tongueTip": 0.52},
    "r":  {"jaw": 0.24, "lip": 0.64, "lipFunnel": 0.48, "lipPucker": 0.42, "tongueTip": 0.52},
    "w":  {"jaw": 0.16, "lip": 0.94, "lipPucker": 0.92, "lipFunnel": 0.64},
    "j":  {"jaw": 0.18, "lip": 0.62, "lipStretch": 0.58, "tongueBack": 0.42},
    "iː": {"jaw": 0.18, "lip": 0.82, "lipStretch": 0.84, "upperLipRaise": 0.18},
    "i":  {"jaw": 0.18, "lip": 0.80, "lipStretch": 0.80, "upperLipRaise": 0.16},
    "ɪ":  {"jaw": 0.26, "lip": 0.56, "lipStretch": 0.54},
    "e":  {"jaw": 0.38, "lip": 0.56, "lipStretch": 0.52, "lowerLipDepress": 0.18},
    "eɪ": {"jaw": 0.40, "lip": 0.62, "lipStretch": 0.58, "lowerLipDepress": 0.18},
    "ɛ":  {"jaw": 0.52, "lip": 0.48, "lipStretch": 0.38, "lowerLipDepress": 0.26},
    "æ":  {"jaw": 0.76, "lip": 0.58, "lipStretch": 0.34, "lowerLipDepress": 0.44, "upperLipRaise": 0.18},
    "a":  {"jaw": 0.84, "lip": 0.46, "lowerLipDepress": 0.48},
    "ɑː": {"jaw": 0.88, "lip": 0.48, "lowerLipDepress": 0.52, "lipFunnel": 0.12},
    "ɑ":  {"jaw": 0.86, "lip": 0.46, "lowerLipDepress": 0.48, "lipFunnel": 0.10},
    "ɒ":  {"jaw": 0.72, "lip": 0.58, "lipFunnel": 0.42, "lowerLipDepress": 0.34},
    "ʌ":  {"jaw": 0.56, "lip": 0.36, "lowerLipDepress": 0.26},
    "ə":  {"jaw": 0.34, "lip": 0.26},
    "ɚ":  {"jaw": 0.32, "lip": 0.52, "lipFunnel": 0.36, "lipPucker": 0.28, "tongueTip": 0.35},
    "ɝ":  {"jaw": 0.36, "lip": 0.56, "lipFunnel": 0.38, "lipPucker": 0.30, "tongueTip": 0.38},
    "ɜː": {"jaw": 0.38, "lip": 0.54, "lipFunnel": 0.36, "lipPucker": 0.28},
    "ɜ":  {"jaw": 0.38, "lip": 0.54, "lipFunnel": 0.36, "lipPucker": 0.28},
    "ɔː": {"jaw": 0.62, "lip": 0.78, "lipFunnel": 0.66, "lipPucker": 0.44},
    "ɔ":  {"jaw": 0.60, "lip": 0.76, "lipFunnel": 0.64, "lipPucker": 0.42},
    "o":  {"jaw": 0.44, "lip": 0.84, "lipFunnel": 0.72, "lipPucker": 0.68},
    "oʊ": {"jaw": 0.44, "lip": 0.86, "lipFunnel": 0.74, "lipPucker": 0.72},
    "ʊ":  {"jaw": 0.28, "lip": 0.76, "lipFunnel": 0.54, "lipPucker": 0.68},
    "uː": {"jaw": 0.18, "lip": 0.94, "lipFunnel": 0.68, "lipPucker": 0.92},
    "u":  {"jaw": 0.18, "lip": 0.92, "lipFunnel": 0.66, "lipPucker": 0.90},
    "aɪ": {"jaw": 0.76, "lip": 0.60, "lipStretch": 0.46, "lowerLipDepress": 0.36},
    "aʊ": {"jaw": 0.72, "lip": 0.76, "lipFunnel": 0.60, "lipPucker": 0.54},
    "ɔɪ": {"jaw": 0.52, "lip": 0.74, "lipFunnel": 0.52, "lipStretch": 0.36},
}


def _jali_recipe_for_ipa(ipa: str) -> Dict[str, float]:
    if ipa in IPA_TO_JALI:
        return IPA_TO_JALI[ipa]
    base = ipa.replace("ː", "").replace("ˈ", "").replace("ˌ", "")
    if base in IPA_TO_JALI:
        return IPA_TO_JALI[base]
    if base and base[0] in IPA_TO_JALI:
        return IPA_TO_JALI[base[0]]
    return {"jaw": 0.26, "lip": 0.24}


def build_jali_facs_curves(
    phoneme_spans: List[Tuple[int, int, str, bool, float]],
    rms_norm_10: np.ndarray,
    f0_10: Optional[np.ndarray] = None,
    jali_style: str = "conversational",
    step_ms: int = 10,
) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]:
    """
    Generate 10 ms JALI (11 curves) + FACS Action Unit (19 curves) tracks
    modulated by acoustic RMS, F0 prominence, and JALI speaking style.
    """
    n_frames = len(rms_norm_10)
    jali = {k: np.zeros(n_frames, dtype=np.float64) for k in JALI_CURVES}
    facs = {k: np.zeros(n_frames, dtype=np.float64) for k in FACS_AUS}

    jaw_s, lip_s, brow_s = JALI_STYLE_PARAMS.get(jali_style, JALI_STYLE_PARAMS["conversational"])

    med_f0 = 150.0
    if f0_10 is not None:
        v_f0 = f0_10[f0_10 > 45.0]
        if len(v_f0) >= 3:
            med_f0 = float(np.median(v_f0))

    coart_ms = 42.0
    for i in range(n_frames):
        t = i * step_ms
        rms = float(rms_norm_10[i])
        f0 = float(f0_10[i]) if f0_10 is not None and i < len(f0_10) else 0.0
        pitch_lift = 0.0
        if f0 > 45.0 and med_f0 > 45.0:
            st_above = 12.0 * math.log2(f0 / med_f0)
            pitch_lift = max(0.0, min(1.0, (st_above - 0.8) / 7.0))

        acc = {k: 0.0 for k in JALI_CURVES}
        seal_w = 0.0
        emph_acc = 0.0

        for s_ms, e_ms, ipa, seal, emph in phoneme_spans:
            if t < s_ms - coart_ms or t > e_ms + coart_ms:
                continue
            if t < s_ms:
                env = max(0.0, 1.0 - (s_ms - t) / coart_ms)
            elif t > e_ms:
                env = max(0.0, 1.0 - (t - e_ms) / coart_ms)
            else:
                env = 1.0
            if env <= 1e-3:
                continue

            rec = _jali_recipe_for_ipa(ipa)
            w_emph = env * (0.68 + 0.34 * emph)
            for k, v in rec.items():
                if k in acc:
                    acc[k] = max(acc[k], v * w_emph)
            if seal or ipa in ("p", "b", "m"):
                seal_w = max(seal_w, env)
            emph_acc = max(emph_acc, env * emph)

        energy_mod = 0.44 + 0.76 * rms
        jaw_val = min(1.0, max(0.0, acc["jaw"] * jaw_s * energy_mod * (1.0 - 0.92 * seal_w)))
        lip_val = min(1.0, max(0.0, acc["lip"] * lip_s * (0.55 + 0.55 * rms)))

        pucker = min(1.0, acc["lipPucker"] * lip_s * (1.0 - 0.65 * seal_w))
        funnel = min(1.0, acc["lipFunnel"] * lip_s * (1.0 - 0.65 * seal_w))
        stretch = min(1.0, acc["lipStretch"] * lip_s * (1.0 - 0.55 * seal_w))
        press = min(1.0, max(acc["lipPress"] * lip_s, seal_w * 0.92))
        roll = min(1.0, acc["lipRoll"] * lip_s)
        up_raise = min(1.0, acc["upperLipRaise"] * lip_s * (1.0 - 0.75 * seal_w))
        lo_dep = min(1.0, acc["lowerLipDepress"] * lip_s * (1.0 - 0.85 * seal_w))
        t_tip = min(1.0, acc["tongueTip"] * (0.75 + 0.35 * lip_s) * (1.0 - 0.85 * seal_w))
        t_back = min(1.0, acc["tongueBack"] * (0.75 + 0.25 * jaw_s))

        jali["jaw"][i] = jaw_val
        jali["lip"][i] = lip_val
        jali["lipPucker"][i] = pucker
        jali["lipFunnel"][i] = funnel
        jali["lipStretch"][i] = stretch
        jali["lipPress"][i] = press
        jali["lipRoll"][i] = roll
        jali["upperLipRaise"][i] = up_raise
        jali["lowerLipDepress"][i] = lo_dep
        jali["tongueTip"][i] = t_tip
        jali["tongueBack"][i] = t_back

        prom = min(1.0, max(0.0, (emph_acc - 0.45) * 1.45))
        brow_drive = min(1.0, (0.55 * prom + 0.55 * pitch_lift) * brow_s)
        smile_drive = min(1.0, stretch * 0.62 + prom * 0.14 * (1.0 - pucker))

        au = {
            "AU01": brow_drive * 0.85,
            "AU02": brow_drive * 0.68,
            "AU04": min(1.0, max(0.0, (emph_acc - 0.70) * 0.95 * (1.0 - pitch_lift * 0.6)) * brow_s),
            "AU06": min(1.0, smile_drive * 0.48 + brow_drive * 0.15),
            "AU10": up_raise,
            "AU12": smile_drive,
            "AU14": min(1.0, press * 0.35 + stretch * 0.28),
            "AU15": min(1.0, max(0.0, (0.28 - pitch_lift) * 0.30 * press)),
            "AU16": lo_dep,
            "AU17": min(1.0, press * 0.46 + pucker * 0.22),
            "AU18": pucker,
            "AU20": stretch,
            "AU22": funnel,
            "AU23": min(1.0, press * 0.55 + pucker * 0.28),
            "AU24": press,
            "AU25": min(1.0, max(0.0, (jaw_val * 1.15 + funnel * 0.35 + lo_dep * 0.35) * (1.0 - 0.96 * seal_w))),
            "AU26": min(1.0, jaw_val * 1.05 * (1.0 - 0.95 * seal_w)),
            "AU27": min(1.0, max(0.0, (jaw_val - 0.52) * 1.95) * (1.0 - 0.98 * seal_w)),
            "AU28": roll,
        }
        for k in FACS_AUS:
            facs[k][i] = min(1.0, max(0.0, au[k]))

    return jali, facs


def load_wav_mono(path_or_stdin: str, target_sr: int = 24000) -> Tuple[np.ndarray, int]:
    if path_or_stdin == "-":
        raw = sys.stdin.buffer.read()
        y, sr = sf.read(io.BytesIO(raw), always_2d=False)
    else:
        y, sr = sf.read(path_or_stdin, always_2d=False)
    if y.ndim > 1:
        y = y.mean(axis=1)
    y = y.astype(np.float64)
    if sr != target_sr:
        y = librosa.resample(y, orig_sr=sr, target_sr=target_sr)
    return np.ascontiguousarray(y, dtype=np.float64), target_sr


def extract_voice_signature(y: np.ndarray, sr: int, f0_world: np.ndarray) -> dict:
    snd = parselmouth.Sound(y, sampling_frequency=sr)
    voiced = f0_world[f0_world > 45.0]
    if len(voiced) >= 5:
        med_f0 = float(np.median(voiced))
        st = 12.0 * np.log2(voiced)
        iqr_st = float(np.percentile(st, 75) - np.percentile(st, 25))
        f0_min = float(np.percentile(voiced, 2))
        f0_max = float(np.percentile(voiced, 98))
    else:
        med_f0, iqr_st, f0_min, f0_max = 125.0, 4.0, 80.0, 220.0

    # HNR via Praat
    harm = snd.to_harmonicity(time_step=0.01, minimum_pitch=75.0)
    hvals = harm.values[0]
    valid_h = hvals[hvals > -100.0]
    hnr_db = float(np.median(valid_h)) if len(valid_h) > 0 else 12.0

    # Median formants F1..F4 via Praat Burg
    formant = snd.to_formant_burg(time_step=0.01, max_number_of_formants=5, maximum_formant=5500.0)
    f_meds = []
    for k in range(1, 5):
        vals = []
        for t in np.arange(0.02, max(0.03, snd.duration - 0.02), 0.02):
            v = formant.get_value_at_time(k, float(t))
            if v and not math.isnan(v) and v > 80.0:
                vals.append(v)
        f_meds.append(float(np.median(vals)) if vals else float(k * 900))

    # Spectral tilt (dB/octave approximation between 500 Hz and 4000 Hz)
    S = np.abs(librosa.stft(y.astype(np.float32), n_fft=1024, hop_length=256)) ** 2
    freqs = librosa.fft_frequencies(sr=sr, n_fft=1024)
    low_e = float(np.mean(S[(freqs >= 250) & (freqs <= 1000), :])) + 1e-12
    high_e = float(np.mean(S[(freqs >= 2000) & (freqs <= 6000), :])) + 1e-12
    spectral_tilt_db = float(10.0 * math.log10(high_e / low_e))

    # Breathiness heuristic from HNR
    breathiness = max(0.05, min(0.85, (18.0 - hnr_db) / 22.0))

    return {
        "median_f0": round(med_f0, 1),
        "f0_iqr_st": round(iqr_st, 2),
        "f0_min": round(f0_min, 1),
        "f0_max": round(f0_max, 1),
        "hnr_db": round(hnr_db, 2),
        "spectral_tilt_db": round(spectral_tilt_db, 2),
        "f1": round(f_meds[0], 1),
        "f2": round(f_meds[1], 1),
        "f3": round(f_meds[2], 1),
        "f4": round(f_meds[3], 1),
        "breathiness": round(breathiness, 2),
        "roughness": 0.06,
    }


def detect_speech_and_breaks(rms_db_10ms: np.ndarray, total_ms: int, min_pause_ms: int = 110) -> List[Tuple[str, int, int]]:
    """Return alternating ('speech' | 'break', start_ms, end_ms) segments covering [0, total_ms]."""
    is_sil = (rms_db_10ms < -30.0).astype(np.int32)
    n = len(is_sil)
    raw_segs: List[Tuple[str, int, int]] = []
    cur = int(is_sil[0])
    s0 = 0
    for i in range(1, n):
        if int(is_sil[i]) != cur:
            raw_segs.append(("break" if cur == 1 else "speech", s0 * 10, i * 10))
            cur = int(is_sil[i])
            s0 = i
    raw_segs.append(("break" if cur == 1 else "speech", s0 * 10, max(s0 * 10 + 10, total_ms)))

    # Merge short silences (< min_pause_ms) back into adjacent speech
    merged: List[Tuple[str, int, int]] = []
    for kind, a, b in raw_segs:
        if kind == "break" and (b - a) < min_pause_ms and merged and merged[-1][0] == "speech":
            merged[-1] = ("speech", merged[-1][1], b)
        elif merged and merged[-1][0] == kind:
            merged[-1] = (kind, merged[-1][1], b)
        else:
            merged.append((kind, a, b))

    # Drop tiny noise blips (< 60ms speech)
    cleaned: List[Tuple[str, int, int]] = []
    for kind, a, b in merged:
        if kind == "speech" and (b - a) < 60:
            if cleaned and cleaned[-1][0] == "break":
                cleaned[-1] = ("break", cleaned[-1][1], b)
            else:
                cleaned.append(("break", a, b))
        elif cleaned and cleaned[-1][0] == kind:
            cleaned[-1] = (kind, cleaned[-1][1], b)
        else:
            cleaned.append((kind, a, b))

    if not any(k == "speech" for k, _, _ in cleaned):
        return [("speech", 0, max(100, total_ms))]
    return cleaned


def analyze_to_voxtraml(
    y: np.ndarray,
    sr: int,
    text: Optional[str] = None,
    title: str = "Reconstructed Speech",
    speaker: str = "speaker1",
    accent: str = "en-US",
    viseme_set: str = "arkit-52",
    hop_ms: float = 5.0,
    mgc_order: int = 36,
    jali_style: str = "conversational",
    facial_rig: str = "all",
) -> str:
    dur_ms = max(100, int(round(len(y) * 1000.0 / sr)))
    rms_all = float(np.sqrt(np.mean(y ** 2) + 1e-12))
    peak_all = float(np.max(np.abs(y)) + 1e-12)
    rms_dbfs = round(20.0 * math.log10(rms_all), 2)
    peak_dbfs = round(20.0 * math.log10(peak_all), 2)

    # 1. WORLD analysis at 5 ms hop
    f0_w, t_w = pw.harvest(y, sr, frame_period=hop_ms, f0_floor=60.0, f0_ceil=480.0)
    sp = pw.cheaptrick(y, f0_w, t_w, sr)
    ap = pw.d4c(y, f0_w, t_w, sr)
    fft_size = (sp.shape[1] - 1) * 2

    coded_sp = pw.code_spectral_envelope(sp, sr, mgc_order)
    coded_ap = pw.code_aperiodicity(ap, sr)
    bap_order = coded_ap.shape[1]
    T = len(f0_w)

    # Pack binary payload: float32 f0[T] + float16 coded_sp[T, mgc_order] + float16 coded_ap[T, bap_order]
    raw_bytes = (
        f0_w.astype(np.float32).tobytes()
        + coded_sp.astype(np.float16).tobytes()
        + coded_ap.astype(np.float16).tobytes()
    )
    b64_payload = base64.b64encode(zlib.compress(raw_bytes, level=6)).decode("ascii")

    # 2. Voice signature
    vsig = extract_voice_signature(y, sr, f0_w)

    # 3. 10 ms curves (f0, rms, voiced)
    hop_10 = int(sr * 0.010)
    rms_10 = librosa.feature.rms(y=y.astype(np.float32), frame_length=hop_10 * 4, hop_length=hop_10, center=True)[0]
    rms_max = float(np.max(rms_10) + 1e-9)
    rms_norm_10 = np.clip(rms_10 / rms_max, 0.0, 1.0)
    rms_db_10 = librosa.amplitude_to_db(rms_10 + 1e-8, ref=rms_max)

    n_10 = len(rms_norm_10)
    f0_10 = np.interp(np.linspace(0, T - 1, n_10), np.arange(T), f0_w)
    f0_10_nearest = f0_w[np.clip(np.round(np.linspace(0, T - 1, n_10)).astype(int), 0, T - 1)]
    f0_10 = np.where(f0_10_nearest > 45.0, f0_10, 0.0)
    vuv_10 = (f0_10 > 45.0).astype(np.float64)

    # 4. Segment speech phrases & breaks
    segs = detect_speech_and_breaks(rms_db_10, dur_ms)
    speech_segs = [(a, b) for k, a, b in segs if k == "speech"]

    if text and text.strip():
        clean_t = vtts.normalize_american_english(re.sub(r"\*([^*]+)\*", r"\1", text))
        all_words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", clean_t)
    else:
        all_words = [f"seg{i+1}" for i in range(max(1, len(speech_segs) * 3))]

    if not all_words:
        all_words = ["speech"]

    ipa_list = vtts.batch_espeak_ipa(all_words)
    word_ipa = [
        vtts.normalize_espeak_ipa(ipa_list[i]) if (ipa_list and i < len(ipa_list) and ipa_list[i]) else vtts.g2p_fallback(w)
        for i, w in enumerate(all_words)
    ]

    total_sp_ms = sum(max(1, b - a) for a, b in speech_segs)
    seg_word_slices: List[List[Tuple[str, str]]] = []
    w_ptr = 0
    for s_idx, (a, b) in enumerate(speech_segs):
        if s_idx == len(speech_segs) - 1:
            cnt = len(all_words) - w_ptr
        else:
            frac = (b - a) / max(1.0, float(total_sp_ms))
            remaining_segs = len(speech_segs) - s_idx - 1
            cnt = max(1, min(len(all_words) - w_ptr - remaining_segs, int(round(frac * len(all_words)))))
        seg_word_slices.append([(all_words[i], word_ipa[i]) for i in range(w_ptr, min(len(all_words), w_ptr + max(1, cnt)))])
        w_ptr = min(len(all_words), w_ptr + max(1, cnt))

    # 5. Build VoxtraML 1.0 XML
    ET.register_namespace("", NS)
    root = ET.Element(f"{{{NS}}}voxtraml", {
        "version": "1.0",
        "mode": "descriptive",
        "conformance": "3",
        "lang": accent,
    })

    head = ET.SubElement(root, f"{{{NS}}}head")
    ET.SubElement(head, f"{{{NS}}}title").text = title
    ET.SubElement(head, f"{{{NS}}}creator").text = "voxtraml_reconstruct.py (VoxtraML 1.0 Speech Reconstruction Analyzer)"
    ET.SubElement(head, f"{{{NS}}}created").text = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ET.SubElement(head, f"{{{NS}}}audio", {
        "duration-ms": str(dur_ms),
        "sample-rate": str(sr),
        "channels": "1",
    })
    ET.SubElement(head, f"{{{NS}}}timing", {"fps": "30", "curve-step-ms": "10", "timebase": "ms"})
    ET.SubElement(head, f"{{{NS}}}phoneme-set", {"name": "ipa", "version": "2020"})
    ET.SubElement(head, f"{{{NS}}}viseme-set", {"name": viseme_set})

    spk_id = vtts.sanitize_id(speaker)
    speakers_el = ET.SubElement(root, f"{{{NS}}}speakers")
    spk_el = ET.SubElement(speakers_el, f"{{{NS}}}speaker", {
        "id": spk_id,
        "name": speaker,
        "role": "speech",
        "lang": accent,
        "accent": accent,
        "base-f0-hz": f"{vsig['median_f0']:.1f}",
        "pitch-range-hz": f"{vsig['f0_min']:.0f}-{vsig['f0_max']:.0f}",
    })
    ET.SubElement(spk_el, f"{{{NS}}}voice-profile", {
        "gender": "female" if vsig["median_f0"] > 175.0 else "male",
        "age-group": "adult",
        "pitch-register": "high" if vsig["median_f0"] > 190 else ("low" if vsig["median_f0"] < 125 else "medium"),
        "vocal-tract-scale": "1.0",
        "breathiness": f"{vsig['breathiness']:.2f}",
        "roughness": f"{vsig['roughness']:.2f}",
        "brightness": f"{max(-1.0, min(1.0, (vsig['spectral_tilt_db'] + 12.0) / 12.0)):.2f}",
        "engine-hint": "reconstruct",
    })

    track_el = ET.SubElement(root, f"{{{NS}}}track", {
        "id": "t1",
        "speaker": spk_id,
        "role": "speech",
        "lang": accent,
        "accent": accent,
    })

    ph_vis_scheme = "preston-blair-9" if viseme_set == "preston-blair-9" else "oculus-15"
    phoneme_spans: List[Tuple[int, int, str, bool, float]] = []

    sp_cursor = 0
    for kind, a, b in segs:
        if b <= a:
            continue
        if kind == "break":
            dur = b - a
            b_idx = "4" if dur >= 350 else ("3" if dur >= 180 else "2")
            b_str = "strong" if dur >= 350 else ("medium" if dur >= 180 else "weak")
            ET.SubElement(track_el, f"{{{NS}}}break", {
                "start-ms": str(a),
                "end-ms": str(b),
                "duration-ms": str(dur),
                "break-index": b_idx,
                "strength": b_str,
                "type": "silence",
                "mouth": "relaxed",
                "breath": "false",
            })
        else:
            w_slice = seg_word_slices[sp_cursor] if sp_cursor < len(seg_word_slices) else [("speech", "spiːtʃ")]
            sp_cursor += 1
            p_el = ET.SubElement(track_el, f"{{{NS}}}phrase", {
                "id": f"p{sp_cursor}",
                "start-ms": str(a),
                "end-ms": str(b),
                "delivery": "neutral",
                "phrase-type": "statement",
                "boundary-tone": "L-L%",
                "pitch-register-shift-st": "0.00",
                "energy-db": "0.00",
            })
            weights = [max(2, len(wt)) for wt, _ in w_slice]
            w_tot = sum(weights)
            cur_t = a
            for wi, (wt, wipa) in enumerate(w_slice):
                if wi == len(w_slice) - 1:
                    w_end = b
                else:
                    w_end = min(b - (len(w_slice) - 1 - wi), cur_t + max(1, int(round((b - a) * weights[wi] / w_tot))))
                if w_end <= cur_t:
                    w_end = min(b, cur_t + 1)

                i0 = max(0, min(n_10 - 1, cur_t // 10))
                i1 = max(i0 + 1, min(n_10, w_end // 10))
                w_rms = float(np.mean(rms_norm_10[i0:i1]))
                w_f0s = f0_10[i0:i1]
                w_f0_v = w_f0s[w_f0s > 45.0]
                f0_boost = (12.0 * math.log2(float(np.median(w_f0_v)) / vsig["median_f0"])) if len(w_f0_v) > 0 else 0.0
                emph = max(0.15, min(1.0, 0.55 * w_rms + 0.45 * max(0.0, min(1.0, (f0_boost + 3.0) / 8.0))))
                if emph >= 0.80:
                    e_lvl, prom, p_acc = "strong", "primary", "H*"
                elif emph >= 0.55:
                    e_lvl, prom, p_acc = "moderate", "secondary", "!H*"
                else:
                    e_lvl, prom, p_acc = "reduced", "none", "none"

                w_el = ET.SubElement(p_el, f"{{{NS}}}word", {
                    "text": wt,
                    "start-ms": str(cur_t),
                    "end-ms": str(w_end),
                    "emphasis": f"{emph:.2f}",
                    "emphasis-level": e_lvl,
                    "prominence": prom,
                    "pitch-accent": p_acc,
                    "pitch-offset-st": "0.00",
                    "gain-db": "0.00",
                })
                toks = vtts.tokenize_ipa(wipa) or [("ə", 0)]
                s_el = ET.SubElement(w_el, f"{{{NS}}}syllable", {
                    "text": wt,
                    "syllabic": "single",
                    "start-ms": str(cur_t),
                    "end-ms": str(w_end),
                    "stress": "1" if emph >= 0.6 else "0",
                    "emphasis": f"{emph:.2f}",
                    "pitch-accent": p_acc,
                    "sung": "false",
                })
                n_ph = max(1, min(len(toks), max(1, w_end - cur_t)))
                ph_t = cur_t
                for pi in range(n_ph):
                    ph_ipa = toks[pi][0]
                    ph_end = w_end if pi == n_ph - 1 else min(w_end - (n_ph - 1 - pi), ph_t + max(1, (w_end - cur_t) // n_ph))
                    is_seal = ph_ipa in ("p", "b", "m")
                    attrs = {
                        "ipa": ph_ipa,
                        "start-ms": str(ph_t),
                        "end-ms": str(ph_end),
                        "viseme": vtts.ipa_to_viseme(ph_ipa, ph_vis_scheme),
                        "voiced": "false" if ph_ipa in vtts.UNVOICED else "true",
                    }
                    if is_seal:
                        attrs["seal"] = "true"
                    ET.SubElement(s_el, f"{{{NS}}}phoneme", attrs)
                    phoneme_spans.append((ph_t, ph_end, ph_ipa, is_seal, emph))
                    ph_t = ph_end
                cur_t = w_end

    # Curves (10 ms)
    curves_el = ET.SubElement(track_el, f"{{{NS}}}curves", {"start-ms": "0", "step-ms": "10"})
    ET.SubElement(curves_el, f"{{{NS}}}curve", {"name": "f0", "unit": "hz", "interpolation": "linear"}).text = " ".join(f"{v:.1f}" for v in f0_10)
    ET.SubElement(curves_el, f"{{{NS}}}curve", {"name": "rms", "unit": "norm", "interpolation": "linear"}).text = " ".join(f"{v:.3f}" for v in rms_norm_10)
    ET.SubElement(curves_el, f"{{{NS}}}curve", {"name": "voiced", "unit": "bool", "interpolation": "step"}).text = " ".join(f"{int(v)}" for v in vuv_10)

    rig_mode = (facial_rig or "all").lower()
    emit_jali_facs = rig_mode in {"all", "jali-facs", "jali", "facs"}
    emit_arkit = (viseme_set == "arkit-52") and rig_mode in {"all", "arkit-52", "arkit"}

    if emit_jali_facs:
        jali_curves, facs_curves = build_jali_facs_curves(
            phoneme_spans, rms_norm_10, f0_10=f0_10, jali_style=jali_style, step_ms=10
        )
        for j_name in JALI_CURVES:
            ET.SubElement(curves_el, f"{{{NS}}}curve", {
                "name": "custom",
                "unit": "norm",
                "custom-name": f"jali:{j_name}",
                "interpolation": "linear",
            }).text = " ".join(f"{v:.3f}" for v in jali_curves[j_name])
        for au_name in FACS_AUS:
            ET.SubElement(curves_el, f"{{{NS}}}curve", {
                "name": "custom",
                "unit": "norm",
                "custom-name": f"facs:{au_name}",
                "interpolation": "linear",
            }).text = " ".join(f"{v:.3f}" for v in facs_curves[au_name])

    if emit_arkit:
        arkit_curves = build_arkit_curves(phoneme_spans, rms_norm_10, step_ms=10)
        for bs_name in ARKIT_MOUTH_SHAPES:
            ET.SubElement(curves_el, f"{{{NS}}}curve", {
                "name": "custom",
                "unit": "norm",
                "custom-name": f"arkit:{bs_name}",
                "interpolation": "linear",
            }).text = " ".join(f"{v:.3f}" for v in arkit_curves[bs_name])

    # <reconstruction> block
    rec_el = ET.SubElement(track_el, f"{{{NS}}}reconstruction")
    ET.SubElement(rec_el, f"{{{NS}}}source-audio", {
        "sample-rate": str(sr),
        "channels": "1",
        "duration-ms": str(dur_ms),
        "rms-dbfs": f"{rms_dbfs:.2f}",
        "peak-dbfs": f"{peak_dbfs:.2f}",
        "codec": "pcm16",
    })
    ET.SubElement(rec_el, f"{{{NS}}}voice-signature", {
        "median-f0-hz": f"{vsig['median_f0']:.1f}",
        "f0-iqr-st": f"{vsig['f0_iqr_st']:.2f}",
        "f0-min-hz": f"{vsig['f0_min']:.1f}",
        "f0-max-hz": f"{vsig['f0_max']:.1f}",
        "hnr-db": f"{vsig['hnr_db']:.2f}",
        "spectral-tilt-db": f"{vsig['spectral_tilt_db']:.2f}",
        "f1-median-hz": f"{vsig['f1']:.1f}",
        "f2-median-hz": f"{vsig['f2']:.1f}",
        "f3-median-hz": f"{vsig['f3']:.1f}",
        "f4-median-hz": f"{vsig['f4']:.1f}",
        "vocal-tract-scale": "1.0",
        "breathiness": f"{vsig['breathiness']:.2f}",
        "roughness": f"{vsig['roughness']:.2f}",
    })
    af_el = ET.SubElement(rec_el, f"{{{NS}}}acoustic-frames", {
        "codec": "world-mgc-bap-v1",
        "hop-ms": f"{hop_ms:g}",
        "frame-count": str(T),
        "sample-rate": str(sr),
        "fft-size": str(fft_size),
        "mgc-order": str(mgc_order),
        "bap-order": str(bap_order),
        "encoding": "zlib+base64",
    })
    af_el.text = b64_payload

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="voxtraml_reconstruct.py",
        description="Analyze a speech WAV into a reconstructable VoxtraML 1.0 (.voxtraml) document.",
    )
    ap.add_argument("input", nargs="?", default="-", help="Input WAV file path, or '-' for stdin.")
    ap.add_argument("-o", "--output", default="-", help="Output .voxtraml file path, or '-' for stdout.")
    ap.add_argument("--text", default=None, help="Optional transcript text for word/IPA alignment.")
    ap.add_argument("--text-file", default=None, help="Optional transcript text file path.")
    ap.add_argument("--title", default="VoxtraML Speech Reconstruction", help="Document title.")
    ap.add_argument("--speaker", default="speaker1", help="Speaker name/id.")
    ap.add_argument("--accent", default="en-US", help="BCP-47 accent tag.")
    ap.add_argument(
        "--viseme-set",
        choices=["arkit-52", "oculus-15", "preston-blair-9"],
        default="arkit-52",
        help="Target viseme / facial rig scheme (default: arkit-52).",
    )
    ap.add_argument("--hop-ms", type=float, default=5.0, help="WORLD analysis hop in ms (default: 5.0).")
    ap.add_argument("--mgc-order", type=int, default=36, help="Coded spectral envelope order (default: 36).")
    ap.add_argument(
        "--jali-style",
        choices=["conversational", "enunciated", "mumbled", "emphatic"],
        default="conversational",
        help="JALI Jaw/Lip articulation style (default: conversational).",
    )
    ap.add_argument(
        "--facial-rig",
        choices=["all", "jali-facs", "arkit-52", "none"],
        default="all",
        help="Explicit facial curve sets to emit (default: all = JALI + FACS + ARKit-52).",
    )
    args = ap.parse_args(argv)

    try:
        text = args.text
        if not text and args.text_file:
            text = Path(args.text_file).read_text(encoding="utf-8")

        y, sr = load_wav_mono(args.input, target_sr=24000)
        xml_out = analyze_to_voxtraml(
            y=y, sr=sr, text=text, title=args.title, speaker=args.speaker,
            accent=args.accent, viseme_set=args.viseme_set,
            hop_ms=args.hop_ms, mgc_order=args.mgc_order, jali_style=args.jali_style, facial_rig=args.facial_rig,
        )
        if args.output == "-":
            sys.stdout.write(xml_out)
        else:
            out_p = Path(args.output)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(xml_out, encoding="utf-8")
            print(f"Wrote {out_p} ({len(xml_out)/1024:.1f} KB)", file=sys.stderr)
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
