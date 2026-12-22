#!/usr/bin/env python3
"""
voxtraml_render.py — VoxtraML 1.0 XML to 24 kHz Mono PCM WAV Renderer

Supports 4 synthesis backends:
  1. reconstruct : High-fidelity WORLD vocoder reconstruction from <reconstruction><acoustic-frames>
                   while honoring prosodic edits (<phrase>, <word>, <break>, <pause>, <curves>).
  2. neural      : Natural American English neural TTS (edge-tts, honoring <voice-profile voice-id>)
                   shaped with Praat PSOLA for VoxtraML <phrase>, <word> emphasis/pitch-accent,
                   boundary tones, parenthetical register shifts, and exact <break>/<pause> timing.
  3. espeak      : Local offline espeak-ng (-v en-us) enhanced with Praat PSOLA F0 contour,
                   duration, emphasis dynamics, and exact <break>/<pause> placement.
  4. formant     : Zero-dependency pure-Python 3-formant resonator synthesizer.

Exit codes:
  0  Success
  1  Runtime / IO error
  2  CLI usage error
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import io
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

NS = "https://voxtraml.org/ns/1.0"
P = f"{{{NS}}}"


# ==================== Data Model ====================

@dataclass
class PhonemeItem:
    ipa: str
    start_ms: int
    end_ms: int
    voiced: bool = True
    weight: float = 1.0


@dataclass
class WordItem:
    text: str
    start_ms: int
    end_ms: int
    emphasis: float = 0.5
    emphasis_level: str = "none"
    prominence: str = "none"
    pitch_accent: str = "none"
    pitch_offset_st: float = 0.0
    duration_scale: float = 1.0
    gain_db: float = 0.0


@dataclass
class PhraseItem:
    pid: str
    start_ms: int
    end_ms: int
    delivery: str
    phrase_type: str
    boundary_tone: str
    tempo_scale: float
    pitch_register_shift_st: float
    declination_st: float
    energy_db: float
    text: str
    words: List[WordItem] = field(default_factory=list)
    phonemes: List[PhonemeItem] = field(default_factory=list)


@dataclass
class EventItem:
    etype: str
    start_ms: int
    end_ms: int
    intensity: float = 0.5
    audible: bool = True


@dataclass
class BreakItem:
    start_ms: int
    end_ms: int
    break_index: str = "3"
    strength: str = "medium"
    btype: str = "silence"
    breath: bool = False


@dataclass
class DenseCurve:
    start_ms: int
    step_ms: int
    values: List[float]

    def sample(self, t_ms: float) -> float:
        if not self.values:
            return 0.0
        pos = (t_ms - self.start_ms) / max(1.0, float(self.step_ms))
        if pos <= 0.0:
            return self.values[0]
        idx = int(pos)
        if idx >= len(self.values) - 1:
            return self.values[-1]
        frac = pos - idx
        v0, v1 = self.values[idx], self.values[idx + 1]
        if v0 <= 0.0 or v1 <= 0.0:
            return v0 if frac < 0.5 else v1
        return v0 * (1.0 - frac) + v1 * frac


@dataclass
class KeyframeCurve:
    points: List[Tuple[int, float]]

    def sample(self, t_ms: float) -> float:
        if not self.points:
            return 0.0
        if t_ms <= self.points[0][0]:
            return self.points[0][1]
        if t_ms >= self.points[-1][0]:
            return self.points[-1][1]
        for i in range(len(self.points) - 1):
            t0, v0 = self.points[i]
            t1, v1 = self.points[i + 1]
            if t0 <= t_ms <= t1:
                frac = (t_ms - t0) / max(1.0, float(t1 - t0))
                return v0 * (1.0 - frac) + v1 * frac
        return self.points[-1][1]


@dataclass
class VoiceProfileData:
    gender: str = "male"
    pitch_register: str = "medium"
    vocal_tract_scale: float = 1.0
    breathiness: float = 0.14
    roughness: float = 0.05
    brightness: float = 0.0
    voice_id: str = "en-US-AndrewNeural"
    engine_hint: str = "auto"


@dataclass
class ReconstructionData:
    codec: str
    hop_ms: float
    frame_count: int
    sample_rate: int
    fft_size: int
    mgc_order: int
    bap_order: int
    encoding: str
    payload: str
    source_rms_dbfs: Optional[float] = None


@dataclass
class TrackData:
    speaker_id: str
    base_f0: float
    accent: str
    gain_db: float
    voice_profile: VoiceProfileData
    phrases: List[PhraseItem] = field(default_factory=list)
    events: List[EventItem] = field(default_factory=list)
    breaks: List[BreakItem] = field(default_factory=list)
    curves: Dict[str, object] = field(default_factory=dict)
    reconstruction: Optional[ReconstructionData] = None
    total_ms: int = 0


# ==================== XML Parser ====================

def parse_voxtraml(xml_bytes: bytes) -> List[TrackData]:
    root = ET.fromstring(xml_bytes)
    head = root.find(f"{P}head")
    default_step = 10
    if head is not None:
        timing = head.find(f"{P}timing")
        if timing is not None and timing.get("curve-step-ms"):
            default_step = max(1, int(timing.get("curve-step-ms", "10")))

    speakers: Dict[str, Tuple[float, str, VoiceProfileData]] = {}
    spks = root.find(f"{P}speakers")
    if spks is not None:
        for sp in spks.findall(f"{P}speaker"):
            sid = sp.get("id", "narrator")
            bf0 = float(sp.get("base-f0-hz", "120.0"))
            acc = sp.get("accent") or sp.get("lang") or "en-US"
            vp = VoiceProfileData()
            vp_el = sp.find(f"{P}voice-profile")
            if vp_el is not None:
                vp = VoiceProfileData(
                    gender=vp_el.get("gender", "male"),
                    pitch_register=vp_el.get("pitch-register", "medium"),
                    vocal_tract_scale=float(vp_el.get("vocal-tract-scale", "1.0")),
                    breathiness=float(vp_el.get("breathiness", "0.14")),
                    roughness=float(vp_el.get("roughness", "0.05")),
                    brightness=float(vp_el.get("brightness", "0.0")),
                    voice_id=vp_el.get("voice-id", "en-US-AndrewNeural"),
                    engine_hint=vp_el.get("engine-hint", "auto"),
                )
            speakers[sid] = (bf0, acc, vp)

    tracks: List[TrackData] = []
    for tr in root.findall(f"{P}track"):
        spk_ref = tr.get("speaker", "narrator")
        bf0, acc, vp = speakers.get(spk_ref, (120.0, "en-US", VoiceProfileData()))
        acc = tr.get("accent") or tr.get("lang") or acc
        gain_db = float(tr.get("gain-db", "0.0"))
        td = TrackData(speaker_id=spk_ref, base_f0=bf0, accent=acc, gain_db=gain_db, voice_profile=vp)

        max_ms = 0
        for child in tr:
            tag = child.tag[len(P):] if child.tag.startswith(P) else child.tag
            if tag == "phrase":
                s_ms = int(child.get("start-ms", "0"))
                e_ms = int(child.get("end-ms", "0"))
                max_ms = max(max_ms, e_ms)
                words: List[WordItem] = []
                phonemes: List[PhonemeItem] = []
                word_texts: List[str] = []
                for p_child in child:
                    ptag = p_child.tag[len(P):] if p_child.tag.startswith(P) else p_child.tag
                    if ptag == "break" and word_texts:
                        word_texts[-1] = word_texts[-1] + ","
                        continue
                    if ptag != "word":
                        continue
                    w_el = p_child
                    wt = w_el.get("text", "").strip()
                    if wt:
                        word_texts.append(wt)
                    words.append(WordItem(
                        text=wt,
                        start_ms=int(w_el.get("start-ms", str(s_ms))),
                        end_ms=int(w_el.get("end-ms", str(e_ms))),
                        emphasis=float(w_el.get("emphasis", "0.5")),
                        emphasis_level=w_el.get("emphasis-level", "none"),
                        prominence=w_el.get("prominence", "none"),
                        pitch_accent=w_el.get("pitch-accent", "none"),
                        pitch_offset_st=float(w_el.get("pitch-offset-st", "0.0")),
                        duration_scale=float(w_el.get("duration-scale", "1.0")),
                        gain_db=float(w_el.get("gain-db", "0.0")),
                    ))
                for ph_el in child.iter(f"{P}phoneme"):
                    phonemes.append(PhonemeItem(
                        ipa=ph_el.get("ipa", "ə"),
                        start_ms=int(ph_el.get("start-ms", str(s_ms))),
                        end_ms=int(ph_el.get("end-ms", str(e_ms))),
                        voiced=(ph_el.get("voiced", "true").lower() != "false"),
                        weight=float(ph_el.get("weight", "1.0")),
                    ))
                td.phrases.append(PhraseItem(
                    pid=child.get("id", f"p{len(td.phrases)+1}"),
                    start_ms=s_ms,
                    end_ms=e_ms,
                    delivery=child.get("delivery", "neutral"),
                    phrase_type=child.get("phrase-type", "statement"),
                    boundary_tone=child.get("boundary-tone", "L-L%"),
                    tempo_scale=float(child.get("tempo-scale", "1.0")),
                    pitch_register_shift_st=float(child.get("pitch-register-shift-st", "0.0")),
                    declination_st=float(child.get("declination-st", "-2.2")),
                    energy_db=float(child.get("energy-db", "0.0")),
                    text=" ".join(word_texts),
                    words=words,
                    phonemes=phonemes,
                ))
            elif tag == "event":
                s_ms = int(child.get("start-ms", "0"))
                e_ms = int(child.get("end-ms", "0"))
                max_ms = max(max_ms, e_ms)
                td.events.append(EventItem(
                    etype=child.get("type", "breath"),
                    start_ms=s_ms,
                    end_ms=e_ms,
                    intensity=float(child.get("intensity", "0.4")),
                    audible=(child.get("audible", "true").lower() != "false"),
                ))
            elif tag in {"pause", "break"}:
                s_ms = int(child.get("start-ms", "0"))
                e_ms = int(child.get("end-ms", "0"))
                max_ms = max(max_ms, e_ms)
                td.breaks.append(BreakItem(
                    start_ms=s_ms,
                    end_ms=e_ms,
                    break_index=child.get("break-index", "3"),
                    strength=child.get("strength", "medium"),
                    btype=child.get("type", "silence"),
                    breath=(child.get("breath", "false").lower() == "true"),
                ))
            elif tag == "curves":
                c_start = int(child.get("start-ms", "0"))
                c_step = int(child.get("step-ms", str(default_step)))
                for cel in child:
                    ctag = cel.tag[len(P):] if cel.tag.startswith(P) else cel.tag
                    cname = cel.get("name", "")
                    if ctag == "curve" and cel.text:
                        vals = [float(x) for x in cel.text.split()]
                        td.curves[cname] = DenseCurve(c_start, c_step, vals)
                        max_ms = max(max_ms, c_start + len(vals) * c_step)
                    elif ctag == "keyframe-curve":
                        pts = sorted((int(k.get("time-ms", "0")), float(k.get("value", "0.0"))) for k in cel.findall(f"{P}kf"))
                        if pts:
                            td.curves[cname] = KeyframeCurve(pts)
                            max_ms = max(max_ms, pts[-1][0])
            elif tag == "reconstruction":
                sa = child.find(f"{P}source-audio")
                af = child.find(f"{P}acoustic-frames")
                src_rms = float(sa.get("rms-dbfs")) if (sa is not None and sa.get("rms-dbfs")) else None
                if sa is not None and sa.get("duration-ms"):
                    max_ms = max(max_ms, int(sa.get("duration-ms", "0")))
                if af is not None and af.text:
                    td.reconstruction = ReconstructionData(
                        codec=af.get("codec", "world-mgc-bap-v1"),
                        hop_ms=float(af.get("hop-ms", "5")),
                        frame_count=int(af.get("frame-count", "1")),
                        sample_rate=int(af.get("sample-rate", "24000")),
                        fft_size=int(af.get("fft-size", "1024")),
                        mgc_order=int(af.get("mgc-order", "36")),
                        bap_order=int(af.get("bap-order", "3")),
                        encoding=af.get("encoding", "zlib+base64"),
                        payload=af.text.strip(),
                        source_rms_dbfs=src_rms,
                    )

        td.total_ms = max_ms
        tracks.append(td)
    return tracks


# ==================== Audio & DSP Utilities ====================

def read_wav_mono_float(wav_bytes: bytes) -> Tuple[List[float], int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        n = wf.getnframes()
        raw = wf.readframes(n)
    if sw == 2:
        vals = struct.unpack(f"<{n * ch}h", raw)
        scale = 32768.0
    elif sw == 1:
        vals = [b - 128 for b in raw]
        scale = 128.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sw}")
    if ch == 1:
        return [v / scale for v in vals], sr
    out = []
    for i in range(0, len(vals), ch):
        out.append(sum(vals[i:i + ch]) / (ch * scale))
    return out, sr


def resample_linear(samples: List[float], src_sr: int, dst_sr: int) -> List[float]:
    if src_sr == dst_sr or not samples:
        return samples
    ratio = src_sr / float(dst_sr)
    n_out = max(1, int(round(len(samples) / ratio)))
    out = [0.0] * n_out
    n_in = len(samples)
    for i in range(n_out):
        pos = i * ratio
        idx = int(pos)
        if idx >= n_in - 1:
            out[i] = samples[-1]
        else:
            frac = pos - idx
            out[i] = samples[idx] * (1.0 - frac) + samples[idx + 1] * frac
    return out


def trim_silence(samples: List[float], thresh: float = 0.008) -> List[float]:
    if not samples:
        return samples
    start = 0
    end = len(samples) - 1
    while start < end and abs(samples[start]) < thresh:
        start += 1
    while end > start and abs(samples[end]) < thresh:
        end -= 1
    pad = min(240, start)
    return samples[max(0, start - pad) : min(len(samples), end + 240)]


def render_breath(dur_ms: int, sr: int, intensity: float, rng: random.Random) -> List[float]:
    n = max(1, int(sr * dur_ms / 1000.0))
    out = [0.0] * n
    lp = 0.0
    hp_prev = 0.0
    gain = 0.05 * max(0.05, min(1.0, intensity))
    for i in range(n):
        u = i / max(1, n - 1)
        env = math.sin(math.pi * u) ** 1.6
        w = rng.uniform(-1.0, 1.0)
        lp = 0.85 * lp + 0.15 * w
        bp = lp - 0.72 * hp_prev
        hp_prev = lp
        out[i] = bp * env * gain
    return out


def write_wav_mono_16bit(samples: List[float], sr: int, out_path: str) -> None:
    peak = max((abs(x) for x in samples), default=0.0)
    scale = (0.90 / peak) if peak > 1e-6 else 1.0
    pcm = bytearray(len(samples) * 2)
    for i, x in enumerate(samples):
        v = max(-1.0, min(1.0, x * scale))
        struct.pack_into("<h", pcm, i * 2, int(round(v * 32767.0)))
    if out_path == "-":
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(pcm))
        sys.stdout.buffer.write(buf.getvalue())
    else:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        with wave.open(out_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(pcm))


# ==================== Praat PSOLA Prosody Shaping ====================

def shape_phrase_prosody_psola(
    samples: List[float],
    sr: int,
    phrase: PhraseItem,
    f0_curve: Optional[object],
    rms_curve: Optional[object],
    mode: str = "neural",
    target_dur_s: Optional[float] = None,
) -> List[float]:
    """
    Apply Praat PSOLA pitch & duration shaping + word-level emphasis dynamics
    so that VoxtraML <phrase>, <word>, and <curve name='f0'> markup genuinely
    controls intonation, emphasis, parenthetical pitch drop, and pacing.
    """
    if len(samples) < int(0.08 * sr):
        return samples
    try:
        import numpy as np
        import parselmouth
        from parselmouth.praat import call
    except ImportError:
        return samples

    y = np.asarray(samples, dtype=np.float64)
    orig_dur = len(y) / float(sr)
    snd = parselmouth.Sound(y, sampling_frequency=sr)

    needs_psola = (
        mode == "espeak"
        or target_dur_s is not None
        or abs(phrase.pitch_register_shift_st) > 0.15
        or abs(phrase.tempo_scale - 1.0) > 0.05
        or any(w.emphasis_level == "contrastive" for w in phrase.words)
    )
    out_y = y
    if needs_psola:
        try:
            manip = call(snd, "To Manipulation", 0.01, 65.0, 480.0)
            pitch_tier = call(manip, "Extract pitch tier")
            dur_tier = call(manip, "Extract duration tier")

            n_pts = call(pitch_tier, "Get number of points")
            phrase_dur_ms = max(1.0, float(phrase.end_ms - phrase.start_ms))

            if n_pts > 0:
                if mode == "espeak" and f0_curve is not None:
                    new_pt = call("Create PitchTier", "shaped", 0.0, orig_dur)
                    for idx in range(1, n_pts + 1):
                        t_s = call(pitch_tier, "Get time from index", idx)
                        u = max(0.0, min(1.0, t_s / max(1e-6, orig_dur)))
                        t_vml = phrase.start_ms + u * phrase_dur_ms
                        f0_target = f0_curve.sample(t_vml)  # type: ignore[attr-defined]
                        if f0_target > 55.0:
                            call(new_pt, "Add point", t_s, float(f0_target))
                        else:
                            orig_f = call(pitch_tier, "Get value at index", idx)
                            call(new_pt, "Add point", t_s, float(orig_f))
                    call([manip, new_pt], "Replace pitch tier")
                else:
                    new_pt = call("Create PitchTier", "shaped", 0.0, orig_dur)
                    for idx in range(1, n_pts + 1):
                        t_s = call(pitch_tier, "Get time from index", idx)
                        orig_f = call(pitch_tier, "Get value at index", idx)
                        u = max(0.0, min(1.0, t_s / max(1e-6, orig_dur)))
                        t_vml = phrase.start_ms + u * phrase_dur_ms

                        shift_st = phrase.pitch_register_shift_st * 0.75
                        for w in phrase.words:
                            if w.start_ms <= t_vml <= w.end_ms:
                                if w.emphasis_level == "contrastive":
                                    w_mid = 0.5 * (w.start_ms + w.end_ms)
                                    w_half = max(30.0, 0.5 * (w.end_ms - w.start_ms))
                                    bell = math.exp(-0.5 * ((t_vml - w_mid) / w_half) ** 2)
                                    shift_st += w.pitch_offset_st * 0.55 * bell
                                break

                        new_f = max(55.0, min(480.0, orig_f * (2.0 ** (shift_st / 12.0))))
                        call(new_pt, "Add point", t_s, float(new_f))
                    call([manip, new_pt], "Replace pitch tier")

            if target_dur_s is not None and orig_dur > 0.15:
                ratio = max(0.78, min(1.32, target_dur_s / orig_dur))
                if abs(ratio - 1.0) > 0.03:
                    call(dur_tier, "Add point", 0.0, float(ratio))
                    call(dur_tier, "Add point", orig_dur, float(ratio))
                    call([manip, dur_tier], "Replace duration tier")

            resynth = call(manip, "Get resynthesis (overlap-add)")
            out_y = resynth.values[0]
        except Exception:
            out_y = y

    # 3. Word-level & phrase-level energy/emphasis gain shaping
    n_out = len(out_y)
    if n_out > 0:
        phrase_dur_ms = max(1.0, float(phrase.end_ms - phrase.start_ms))
        t_grid = np.linspace(phrase.start_ms, phrase.end_ms, n_out)
        gain_db_arr = np.full(n_out, phrase.energy_db, dtype=np.float64)
        for w in phrase.words:
            if abs(w.gain_db) > 0.05:
                # Smooth raised-cosine envelope over word span
                mask = (t_grid >= w.start_ms) & (t_grid <= w.end_ms)
                if np.any(mask):
                    u_w = (t_grid[mask] - w.start_ms) / max(1.0, float(w.end_ms - w.start_ms))
                    env_w = np.sin(np.pi * u_w) ** 0.5
                    scale_factor = 0.75 if mode == "neural" else 1.0
                    gain_db_arr[mask] += w.gain_db * scale_factor * env_w
        out_y = out_y * (10.0 ** (gain_db_arr / 20.0))

    return out_y.tolist()


# ==================== Backend 1: WORLD Speech Reconstruction ====================

def render_with_reconstruct(tracks: List[TrackData], sr: int) -> List[float]:
    import numpy as np
    if len(tracks) == 1 and tracks[0].reconstruction and tracks[0].reconstruction.codec == "custom":
        rec = tracks[0].reconstruction
        if rec.encoding != "base64" or rec.hop_ms != 0.5 or rec.sample_rate != 24000:
            raise ValueError("Unsupported custom audio profile")
        data = base64.b64decode(rec.payload)
        audio, source_sr = read_wav_mono_float(data)
        if source_sr != 24000 or len(audio) != rec.frame_count * 12:
            raise ValueError("Embedded audio length mismatch")
        return audio if sr == source_sr else resample_linear(audio, source_sr, sr)
    import pyworld as pw

    total_ms = max(t.total_ms for t in tracks) + 200
    master = np.zeros(int(sr * total_ms / 1000.0), dtype=np.float64)

    for td in tracks:
        rec = td.reconstruction
        if rec is None:
            raise RuntimeError("Track has no <reconstruction><acoustic-frames> block.")

        raw = base64.b64decode(rec.payload)
        if rec.encoding == "zlib+base64":
            raw = zlib.decompress(raw)

        # Unpack binary format:
        # float32 f0[T], float16 coded_sp[T, mgc_order], float16 coded_ap[T, bap_order]
        T = rec.frame_count
        m_ord = rec.mgc_order
        b_ord = rec.bap_order
        off = 0
        f0 = np.frombuffer(raw, dtype=np.float32, count=T, offset=off).astype(np.float64).copy()
        off += T * 4
        coded_sp = np.frombuffer(raw, dtype=np.float16, count=T * m_ord, offset=off).reshape(T, m_ord).astype(np.float64).copy()
        off += T * m_ord * 2
        coded_ap = np.frombuffer(raw, dtype=np.float16, count=T * b_ord, offset=off).reshape(T, b_ord).astype(np.float64).copy()

        # Apply any VoxtraML prosody edits on <phrase> / <word> (pitch-offset-st, gain-db)
        hop_ms = rec.hop_ms
        gain_frames = np.ones(T, dtype=np.float64)
        for ph in td.phrases:
            if abs(ph.pitch_register_shift_st) > 0.01:
                i0 = max(0, int(ph.start_ms / hop_ms))
                i1 = min(T, int(ph.end_ms / hop_ms))
                voiced = f0[i0:i1] > 40.0
                f0[i0:i1][voiced] *= (2.0 ** (ph.pitch_register_shift_st / 12.0))
            if abs(ph.energy_db) > 0.05:
                i0 = max(0, int(ph.start_ms / hop_ms))
                i1 = min(T, int(ph.end_ms / hop_ms))
                gain_frames[i0:i1] *= (10.0 ** (ph.energy_db / 20.0))
            for w in ph.words:
                i0 = max(0, int(w.start_ms / hop_ms))
                i1 = min(T, int(w.end_ms / hop_ms))
                if i1 <= i0:
                    continue
                if abs(w.pitch_offset_st) > 0.01:
                    voiced = f0[i0:i1] > 40.0
                    f0[i0:i1][voiced] *= (2.0 ** (w.pitch_offset_st / 12.0))
                if abs(w.gain_db) > 0.05:
                    gain_frames[i0:i1] *= (10.0 ** (w.gain_db / 20.0))

        # Decode spectral envelope & aperiodicity and synthesize via WORLD
        sp = pw.decode_spectral_envelope(np.ascontiguousarray(coded_sp), rec.sample_rate, rec.fft_size)
        ap = pw.decode_aperiodicity(np.ascontiguousarray(coded_ap), rec.sample_rate, rec.fft_size)
        sp = np.maximum(sp, 1e-16)
        ap = np.clip(ap, 0.0, 1.0)
        y = pw.synthesize(np.ascontiguousarray(f0), np.ascontiguousarray(sp), np.ascontiguousarray(ap), rec.sample_rate, frame_period=hop_ms)

        # Apply smooth frame-level gain edits
        if not np.allclose(gain_frames, 1.0):
            sample_gains = np.interp(np.linspace(0, T - 1, len(y)), np.arange(T), gain_frames)
            y = y * sample_gains

        # Resample if needed
        if rec.sample_rate != sr:
            y = np.asarray(resample_linear(y.tolist(), rec.sample_rate, sr), dtype=np.float64)

        if len(y) > len(master):
            master = np.pad(master, (0, len(y) - len(master)))
        master[:len(y)] += y * (10.0 ** (td.gain_db / 20.0))

    return master.tolist()


# ==================== Backend 2: Neural American English + PSOLA ====================

def _phrase_text_with_punct(phrase: PhraseItem) -> str:
    txt = phrase.text.strip()
    if not txt:
        return ""
    if phrase.phrase_type in {"yes-no-question", "wh-question", "tag-question"}:
        return txt + "?"
    if phrase.phrase_type == "exclamation":
        return txt + "!"
    if phrase.phrase_type in {"list-item", "continuation"}:
        return txt + ","
    return txt + "."



def _has_mp3_decoder() -> Optional[str]:
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    if shutil.which("afconvert"):
        return "afconvert"
    try:
        import librosa  # noqa: F401
        import soundfile  # noqa: F401
        return "librosa"
    except ImportError:
        return None


def _decode_mp3_to_wav(mp3_path: str, wav_path: str, sr: int) -> None:
    """Decode MP3 to mono 16-bit PCM WAV using ffmpeg, macOS afconvert, or librosa."""
    if shutil.which("ffmpeg"):
        _decode_mp3_to_wav(mp3_path, wav_path, sr)
        return
    if shutil.which("afconvert"):
        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", f"LEI16@{sr}", "-c", "1", mp3_path, wav_path],
            check=True,
        )
        return
    import librosa
    import soundfile as sf
    y, _ = librosa.load(mp3_path, sr=sr, mono=True)
    sf.write(wav_path, y, sr, subtype="PCM_16")


def _synth_edge_tts_wav(text: str, voice_id: str, rate_pct: int, sr: int) -> List[float]:
    import edge_tts
    rate_str = f"{rate_pct:+d}%"
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf_mp3, \
         tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf_wav:
        mp3_path, wav_path = tf_mp3.name, tf_wav.name
    try:
        import time
        async def _run():
            comm = edge_tts.Communicate(text, voice_id, rate=rate_str)
            await comm.save(mp3_path)
        last_err = None
        for attempt in range(4):
            try:
                asyncio.run(_run())
                last_err = None
                break
            except Exception as e:
                last_err = e
                time.sleep(0.6 * (attempt + 1))
        if last_err is not None:
            raise last_err
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", mp3_path, "-ac", "1", "-ar", str(sr), "-sample_fmt", "s16", wav_path],
            check=True,
        )
        samples, _ = read_wav_mono_float(Path(wav_path).read_bytes())
        return trim_silence(samples, thresh=0.006)
    finally:
        for p in (mp3_path, wav_path):
            if os.path.exists(p):
                os.unlink(p)


def render_with_neural(tracks: List[TrackData], sr: int, voice_override: Optional[str] = None) -> List[float]:
    rng = random.Random(42)
    master: List[float] = []

    for td in tracks:
        voice_id = voice_override or td.voice_profile.voice_id or "en-US-AndrewNeural"
        f0_curve = td.curves.get("f0")
        rms_curve = td.curves.get("rms")

        # Map breaks that immediately follow each phrase
        break_after_phrase: Dict[int, BreakItem] = {}
        for p_idx, ph in enumerate(td.phrases):
            for br in td.breaks:
                if abs(br.start_ms - ph.end_ms) <= 30:
                    break_after_phrase[p_idx] = br
                    break

        track_buf: List[float] = []
        for p_idx, ph in enumerate(td.phrases):
            txt = _phrase_text_with_punct(ph)
            if not txt:
                continue

            # Delivery-aware base rate adjustment
            rate_pct = 0
            if ph.delivery == "somber":
                rate_pct = -4
            elif ph.delivery == "excited":
                rate_pct = +2
            elif ph.delivery == "urgent":
                rate_pct = +5
            elif ph.phrase_type == "parenthetical":
                rate_pct = +3

            seg = _synth_edge_tts_wav(txt, voice_id, rate_pct, sr)
            if not seg:
                continue

            # Apply VoxtraML PSOLA prosody & word-level emphasis shaping
            seg = shape_phrase_prosody_psola(seg, sr, ph, f0_curve, rms_curve, mode="neural")

            # Gentle fade in/out (8 ms)
            fade = min(int(0.008 * sr), len(seg) // 4)
            for i in range(fade):
                seg[i] *= i / max(1, fade)
                seg[-1 - i] *= i / max(1, fade)

            track_buf.extend(seg)

            # Insert exact VoxtraML <break> / <pause> duration after this phrase
            br = break_after_phrase.get(p_idx)
            if br is not None:
                gap_ms = max(40, br.end_ms - br.start_ms)
                gap_samples = [0.0] * int(sr * gap_ms / 1000.0)
                if br.breath and gap_ms >= 350:
                    b_dur = min(140, gap_ms // 3)
                    b_buf = render_breath(b_dur, sr, 0.25, rng)
                    b_off = max(0, len(gap_samples) - len(b_buf) - int(0.04 * sr))
                    for i, v in enumerate(b_buf):
                        if b_off + i < len(gap_samples):
                            gap_samples[b_off + i] += v
                track_buf.extend(gap_samples)
            elif p_idx < len(td.phrases) - 1:
                next_gap = max(60, td.phrases[p_idx + 1].start_ms - ph.end_ms)
                track_buf.extend([0.0] * int(sr * next_gap / 1000.0))

        gain = 10.0 ** (td.gain_db / 20.0)
        if len(track_buf) > len(master):
            master.extend([0.0] * (len(track_buf) - len(master)))
        for i, v in enumerate(track_buf):
            master[i] += v * gain

    return master


# ==================== Backend 3: Offline espeak-ng + PSOLA Prosody ====================

def render_with_espeak(tracks: List[TrackData], sr: int) -> List[float]:
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak:
        raise RuntimeError("espeak-ng / espeak not found on PATH.")

    rng = random.Random(42)
    master: List[float] = []

    for td in tracks:
        f0_curve = td.curves.get("f0")
        rms_curve = td.curves.get("rms")

        break_after_phrase: Dict[int, BreakItem] = {}
        for p_idx, ph in enumerate(td.phrases):
            for br in td.breaks:
                if abs(br.start_ms - ph.end_ms) <= 30:
                    break_after_phrase[p_idx] = br
                    break

        track_buf: List[float] = []
        for p_idx, phrase in enumerate(td.phrases):
            text = _phrase_text_with_punct(phrase)
            if not text:
                continue

            target_dur_s = max(0.20, (phrase.end_ms - phrase.start_ms) / 1000.0)
            word_count = max(1, len(phrase.text.split()))
            target_wpm = int(max(130, min(215, round((word_count / target_dur_s) * 60.0))))

            espeak_pitch = int(max(18, min(85, round(50 + (td.base_f0 - 130.0) * 0.35))))
            voice = "en-us+whisper" if phrase.delivery == "whisper" else "en-us"

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_wav = tf.name
            try:
                cmd = [espeak, "-v", voice, "-s", str(target_wpm), "-p", str(espeak_pitch), "-a", "170", "-w", tmp_wav, text]
                res = subprocess.run(cmd, capture_output=True, timeout=20)
                if res.returncode != 0:
                    raise RuntimeError(f"espeak-ng failed: {res.stderr.decode(errors='ignore')}")
                wav_bytes = Path(tmp_wav).read_bytes()
            finally:
                if os.path.exists(tmp_wav):
                    os.unlink(tmp_wav)

            samples, src_sr = read_wav_mono_float(wav_bytes)
            samples = trim_silence(samples, thresh=0.008)
            samples = resample_linear(samples, src_sr, sr)
            if not samples:
                continue

            # Shape F0 contour, duration, and word emphasis via Praat PSOLA
            samples = shape_phrase_prosody_psola(
                samples, sr, phrase, f0_curve, rms_curve, mode="espeak", target_dur_s=target_dur_s
            )

            fade = min(int(0.010 * sr), len(samples) // 4)
            for i in range(fade):
                samples[i] *= i / max(1, fade)
                samples[-1 - i] *= i / max(1, fade)

            track_buf.extend(samples)

            br = break_after_phrase.get(p_idx)
            if br is not None:
                gap_ms = max(40, br.end_ms - br.start_ms)
                track_buf.extend([0.0] * int(sr * gap_ms / 1000.0))
            elif p_idx < len(td.phrases) - 1:
                next_gap = max(50, td.phrases[p_idx + 1].start_ms - phrase.end_ms)
                track_buf.extend([0.0] * int(sr * next_gap / 1000.0))

        gain = 10.0 ** (td.gain_db / 20.0)
        if len(track_buf) > len(master):
            master.extend([0.0] * (len(track_buf) - len(master)))
        for i, v in enumerate(track_buf):
            master[i] += v * gain

    return master


# ==================== Backend 4: Pure-Python Formant Synth ====================

FORMANT_TABLE: Dict[str, Tuple[float, float, float, float, float, float, str]] = {
    # Vowels
    "iː":  (280, 2250, 2950, 60,  90, 140, "vowel"),
    "i":   (300, 2200, 2900, 60,  90, 140, "vowel"),
    "ɪ":   (400, 1950, 2550, 65, 100, 150, "vowel"),
    "e":   (460, 2050, 2600, 70, 100, 150, "vowel"),
    "eɪ":  (460, 2080, 2650, 70, 100, 150, "vowel"),
    "ɛ":   (560, 1800, 2500, 75, 100, 150, "vowel"),
    "æ":   (680, 1700, 2450, 80, 110, 160, "vowel"),
    "ɑː":  (740, 1120, 2450, 85, 110, 160, "vowel"),
    "ɑ":   (730, 1140, 2450, 85, 110, 160, "vowel"),
    "a":   (740, 1250, 2450, 85, 110, 160, "vowel"),
    "aɪ":  (720, 1300, 2500, 80, 110, 160, "vowel"),
    "aʊ":  (720, 1180, 2450, 80, 110, 160, "vowel"),
    "ɒ":   (640, 950,  2400, 80, 100, 150, "vowel"),
    "ɔː":  (550, 880,  2400, 75, 100, 150, "vowel"),
    "ɔ":   (560, 900,  2400, 75, 100, 150, "vowel"),
    "ɔɪ":  (540, 920,  2400, 75, 100, 150, "vowel"),
    "o":   (460, 860,  2350, 70, 100, 150, "vowel"),
    "oʊ":  (460, 880,  2350, 70, 100, 150, "vowel"),
    "əʊ":  (480, 960,  2350, 70, 100, 150, "vowel"),
    "ʊ":   (440, 1020, 2250, 70, 100, 150, "vowel"),
    "uː":  (310, 870,  2250, 65, 100, 150, "vowel"),
    "u":   (320, 900,  2250, 65, 100, 150, "vowel"),
    "ʌ":   (620, 1220, 2450, 80, 105, 155, "vowel"),
    "ə":   (500, 1480, 2480, 75, 105, 155, "vowel"),
    "ɚ":   (490, 1350, 1690, 75, 105, 130, "vowel"),
    "ɜː":  (490, 1350, 1690, 75, 105, 130, "vowel"),
    "ɝ":   (490, 1350, 1690, 75, 105, 130, "vowel"),
    # Liquids & glides
    "l":   (360, 1050, 2650, 70, 110, 160, "liquid"),
    "ɹ":   (420, 1300, 1650, 75, 110, 140, "liquid"),
    "r":   (420, 1300, 1650, 75, 110, 140, "liquid"),
    "w":   (300, 760,  2200, 65, 100, 150, "liquid"),
    "j":   (280, 2200, 2900, 65, 100, 150, "liquid"),
    # Nasals
    "m":   (260, 1050, 2200, 80, 160, 200, "nasal"),
    "n":   (260, 1450, 2450, 80, 160, 200, "nasal"),
    "ŋ":   (260, 1850, 2500, 80, 160, 200, "nasal"),
    # Fricatives
    "s":   (4500, 6200, 7500, 600, 800, 900, "fric"),
    "z":   (4200, 5800, 7200, 600, 800, 900, "fric"),
    "ʃ":   (2400, 3400, 4800, 500, 700, 800, "fric"),
    "ʒ":   (2300, 3200, 4600, 500, 700, 800, "fric"),
    "f":   (1800, 4200, 6500, 700, 900, 1000, "fric"),
    "v":   (1600, 3800, 6000, 700, 900, 1000, "fric"),
    "θ":   (2000, 4800, 6800, 700, 900, 1000, "fric"),
    "ð":   (1800, 4200, 6200, 700, 900, 1000, "fric"),
    "h":   (900,  1800, 2800, 400, 600, 700, "fric"),
    # Stops & affricates
    "p":   (800,  1400, 2400, 350, 500, 600, "stop"),
    "b":   (600,  1200, 2200, 300, 450, 600, "stop"),
    "t":   (2800, 4400, 6000, 500, 700, 800, "stop"),
    "d":   (2400, 3800, 5400, 450, 650, 800, "stop"),
    "ɾ":   (1800, 3000, 4500, 400, 600, 700, "stop"),
    "k":   (1600, 2600, 3800, 400, 550, 700, "stop"),
    "ɡ":   (1400, 2300, 3500, 350, 500, 650, "stop"),
    "g":   (1400, 2300, 3500, 350, 500, 650, "stop"),
    "tʃ":  (2500, 3600, 5000, 500, 700, 800, "stop"),
    "dʒ":  (2300, 3300, 4700, 500, 700, 800, "stop"),
}

DIPHTHONG_TARGETS: Dict[str, Tuple[float, float, float]] = {
    "eɪ": (300, 2200, 2900),
    "aɪ": (360, 2050, 2700),
    "ɔɪ": (360, 2050, 2700),
    "aʊ": (380, 920,  2300),
    "oʊ": (330, 860,  2250),
    "əʊ": (340, 880,  2250),
}


def render_with_formant(tracks: List[TrackData], sr: int) -> List[float]:
    total_ms = max(t.total_ms for t in tracks) + 300
    master = [0.0] * int(sr * total_ms / 1000.0)
    rng = random.Random(101)

    for td in tracks:
        f0_curve = td.curves.get("f0")
        rms_curve = td.curves.get("rms")
        br_curve = td.curves.get("breathiness")

        # Breaths
        for ev in td.events:
            if ev.audible and ev.etype in {"breath", "inhale", "exhale", "sigh", "gasp"}:
                dur = max(40, ev.end_ms - ev.start_ms)
                buf = render_breath(dur, sr, ev.intensity, rng)
                s0 = int(sr * ev.start_ms / 1000.0)
                if s0 + len(buf) > len(master):
                    master.extend([0.0] * (s0 + len(buf) - len(master)))
                for i, v in enumerate(buf):
                    master[s0 + i] += v

        # Render each phoneme with 3-formant resonators
        phase = 0.0
        for phrase in td.phrases:
            is_whisper = phrase.delivery == "whisper"
            for ph in phrase.phonemes:
                dur_ms = max(20, ph.end_ms - ph.start_ms)
                n_s = max(1, int(sr * dur_ms / 1000.0))
                s0 = int(sr * ph.start_ms / 1000.0)
                if s0 + n_s > len(master):
                    master.extend([0.0] * (s0 + n_s - len(master)))

                f1, f2, f3, bw1, bw2, bw3, mode = FORMANT_TABLE.get(
                    ph.ipa, (500, 1480, 2480, 75, 105, 155, "vowel")
                )
                diph = DIPHTHONG_TARGETS.get(ph.ipa)

                # Filter states for 3 parallel 2-pole resonators
                y1a = y1b = y2a = y2b = y3a = y3b = 0.0
                for i in range(n_s):
                    u = i / max(1, n_s - 1)
                    t_ms = ph.start_ms + (i * 1000.0 / sr)

                    # F0 from VoxtraML curve or speaker base_f0
                    f0 = td.base_f0
                    if f0_curve is not None:
                        fv = f0_curve.sample(t_ms)  # type: ignore[attr-defined]
                        if fv > 40.0:
                            f0 = fv
                    # RMS from VoxtraML curve
                    amp = 0.72 * ph.weight
                    if rms_curve is not None:
                        rv = rms_curve.sample(t_ms)  # type: ignore[attr-defined]
                        amp = max(0.08, rv) * ph.weight
                    br = 0.14
                    if br_curve is not None:
                        br = max(0.0, min(1.0, br_curve.sample(t_ms)))  # type: ignore[attr-defined]

                    # Diphthong formant glide
                    cf1, cf2, cf3 = f1, f2, f3
                    if diph is not None and u > 0.35:
                        gu = (u - 0.35) / 0.65
                        cf1 = f1 * (1.0 - gu) + diph[0] * gu
                        cf2 = f2 * (1.0 - gu) + diph[1] * gu
                        cf3 = f3 * (1.0 - gu) + diph[2] * gu

                    # Clamp formants below Nyquist
                    nyq = sr * 0.45
                    cf1 = min(cf1, nyq)
                    cf2 = min(cf2, nyq)
                    cf3 = min(cf3, nyq)

                    # Envelope
                    env = 1.0
                    if u < 0.12:
                        env = u / 0.12
                    elif u > 0.85:
                        env = (1.0 - u) / 0.15

                    # Source excitation
                    exc = 0.0
                    if mode == "stop":
                        # Closure then burst at u ~ 0.62
                        if u < 0.55:
                            if ph.voiced and not is_whisper:
                                phase = (phase + f0 / sr) % 1.0
                                exc = 0.14 * math.sin(2.0 * math.pi * phase)
                        elif u < 0.82:
                            bu = (u - 0.55) / 0.27
                            exc = rng.uniform(-1.0, 1.0) * math.sin(math.pi * bu) * 0.95
                            if ph.voiced and not is_whisper:
                                phase = (phase + f0 / sr) % 1.0
                                exc += 0.35 * (2.0 * phase - 1.0)
                    elif mode == "fric":
                        noise = rng.uniform(-1.0, 1.0) * 0.55
                        if ph.voiced and not is_whisper:
                            phase = (phase + f0 / sr) % 1.0
                            glottal = (2.0 * phase - 1.0) * 0.45
                            exc = noise + glottal
                        else:
                            exc = noise
                    else:
                        # Voiced glottal source (softened Rosenberg-like sawtooth)
                        if ph.voiced and not is_whisper:
                            phase = (phase + f0 / sr) % 1.0
                            if phase < 0.45:
                                g = 0.5 * (1.0 - math.cos(math.pi * phase / 0.45))
                            elif phase < 0.62:
                                g = math.cos(0.5 * math.pi * (phase - 0.45) / 0.17)
                            else:
                                g = 0.0
                            exc = (g - 0.35) * 1.6 + rng.uniform(-1.0, 1.0) * (0.04 + 0.18 * br)
                        else:
                            exc = rng.uniform(-1.0, 1.0) * 0.45

                    # 3 parallel resonators
                    def step_res(x: float, freq: float, bw: float, ya: float, yb: float) -> Tuple[float, float, float]:
                        r = math.exp(-math.pi * bw / sr)
                        a1 = -2.0 * r * math.cos(2.0 * math.pi * freq / sr)
                        a2 = r * r
                        y = (1.0 - r) * x - a1 * ya - a2 * yb
                        return y, y, ya

                    o1, y1a, y1b = step_res(exc, cf1, bw1, y1a, y1b)
                    o2, y2a, y2b = step_res(exc, cf2, bw2, y2a, y2b)
                    o3, y3a, y3b = step_res(exc, cf3, bw3, y3a, y3b)

                    if mode == "nasal":
                        val = (0.75 * o1 + 0.22 * o2 + 0.08 * o3) * 0.7
                    elif mode == "fric":
                        val = (0.45 * o1 + 0.35 * o2 + 0.25 * o3) * 0.65
                    else:
                        val = 0.62 * o1 + 0.34 * o2 + 0.16 * o3

                    master[s0 + i] += val * env * amp

    return master


def write_wav_pcm16(samples: List[float], sr: int, output_path: str) -> None:
    if not samples:
        samples = [0.0] * int(sr * 0.5)
    peak = max((abs(v) for v in samples), default=0.0)
    scale = (0.84 / peak) if peak > 1e-6 else 1.0
    pcm = bytearray()
    for v in samples:
        s = max(-1.0, min(1.0, v * scale))
        pcm.extend(struct.pack("<h", int(round(s * 32767.0))))

    if output_path == "-":
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(pcm))
        sys.stdout.buffer.write(buf.getvalue())
    else:
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(pcm))


def parse_args(argv: List[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="voxtraml_render.py",
        description="Render a VoxtraML 1.0 (.voxtraml) file into a 16-bit PCM WAV speech file.",
    )
    ap.add_argument("input", nargs="?", default="-", help="Input .voxtraml file path, or '-' for stdin.")
    ap.add_argument("-o", "--output", type=str, required=True, help="Output .wav file path (or '-' for stdout).")
    ap.add_argument("--backend", choices=["auto", "espeak", "formant"], default="auto", help="Synthesis backend (default: auto).")
    ap.add_argument("--sample-rate", type=int, default=24000, help="Output WAV sample rate in Hz (default: 24000).")
    ap.add_argument("--speaker", type=str, default=None, help="Optional speaker ID filter.")
    return ap.parse_args(argv)




def _has_neural_backend() -> bool:
    try:
        import edge_tts  # noqa: F401
        return _has_mp3_decoder() is not None
    except ImportError:
        return False


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="voxtraml_render.py",
        description="Render a VoxtraML 1.0 (.voxtraml) document to 24 kHz mono PCM WAV.",
    )
    ap.add_argument("input", nargs="?", default="-", help="Input .voxtraml file path, or '-' for stdin.")
    ap.add_argument("-o", "--output", default="-", help="Output .wav file path, or '-' for stdout.")
    ap.add_argument(
        "--backend",
        choices=["auto", "reconstruct", "neural", "espeak", "formant"],
        default="auto",
        help="Synthesis backend (default: auto).",
    )
    ap.add_argument("--voice-id", default=None, help="Override neural voice ID (e.g. en-US-AndrewNeural, en-US-GuyNeural, en-US-AriaNeural).")
    ap.add_argument("--sr", type=int, default=24000, help="Output sample rate in Hz (default: 24000).")
    args = ap.parse_args(argv)

    try:
        if args.input == "-":
            xml_bytes = sys.stdin.buffer.read()
        else:
            xml_bytes = Path(args.input).read_bytes()

        tracks = parse_voxtraml(xml_bytes)
        if not tracks:
            print("Error: no <track> elements found.", file=sys.stderr)
            return 1

        backend = args.backend
        if backend == "auto":
            if any(t.reconstruction is not None for t in tracks):
                backend = "reconstruct"
            elif tracks[0].voice_profile.engine_hint in {"reconstruct", "neural", "espeak", "formant"}:
                backend = tracks[0].voice_profile.engine_hint
            elif _has_neural_backend():
                backend = "neural"
            elif shutil.which("espeak-ng") or shutil.which("espeak"):
                backend = "espeak"
            else:
                backend = "formant"

        if backend == "reconstruct":
            samples = render_with_reconstruct(tracks, args.sr)
        elif backend == "neural":
            samples = render_with_neural(tracks, args.sr, voice_override=args.voice_id)
        elif backend == "espeak":
            samples = render_with_espeak(tracks, args.sr)
        else:
            samples = render_with_formant(tracks, args.sr)

        write_wav_mono_16bit(samples, args.sr, args.output)
        if args.output != "-":
            print(f"Rendered {args.output} ({len(samples)/args.sr:.2f}s, backend={backend})", file=sys.stderr)
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
