#!/usr/bin/env python3
"""
voxtraml_studio.py — Local Studio Engine for VoxtraML 1.0 Webapps.

Serves voxtraml-studio.html (unified 3D studio, default at /), text-to-voxtraml.html & voxtraml-to-wav.html and exposes local REST APIs
so the browser webapps can generate genuinely natural American English speech
with embedded WORLD reconstruction frames (<reconstruction><acoustic-frames>)
and ARKit-52 blendshape curves (23 arkit:* curves).

Zero external web framework dependencies (uses Python stdlib ThreadingHTTPServer).
CORS is enabled so even file://-opened webapps automatically connect to
http://127.0.0.1:8765.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import webbrowser
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

TOOLS_DIR = Path(__file__).resolve().parent
WEBAPPS_DIR = TOOLS_DIR / "webapps"
SCHEMA_PATH = TOOLS_DIR / "schema" / "voxtraml-1.0.xsd"
VALIDATOR_PATH = TOOLS_DIR / "tools" / "validate_voxtraml.py"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import voxtraml_tts as vtts
import voxtraml_render as vrender
import voxtraml_reconstruct as vrecon

NS = "https://voxtraml.org/ns/1.0"
ET.register_namespace("", NS)

VOICES: List[Dict[str, Any]] = [
    {"id": "en-US-AndrewNeural", "label": "Andrew (en-US, Male, Natural)", "gender": "male", "pitch_hz": 118},
    {"id": "en-US-GuyNeural", "label": "Guy (en-US, Male, Warm)", "gender": "male", "pitch_hz": 122},
    {"id": "en-US-AriaNeural", "label": "Aria (en-US, Female, Expressive)", "gender": "female", "pitch_hz": 195},
    {"id": "en-US-AvaNeural", "label": "Ava (en-US, Female, Natural)", "gender": "female", "pitch_hz": 198},
    {"id": "en-US-BrianNeural", "label": "Brian (en-US, Male, Calm)", "gender": "male", "pitch_hz": 115},
    {"id": "en-US-EmmaNeural", "label": "Emma (en-US, Female, Clear)", "gender": "female", "pitch_hz": 200},
]
VOICE_MAP = {v["id"]: v for v in VOICES}

_SYNTH_LOCK = threading.Lock()


def _detect_engines() -> List[str]:
    engines: List[str] = []
    if vrender._has_neural_backend():
        engines.append("neural")
    try:
        import pyworld  # noqa: F401
        engines.append("reconstruct")
    except ImportError:
        pass
    if shutil.which("espeak-ng") or shutil.which("espeak"):
        engines.append("espeak")
    engines.append("formant")
    return engines


def _validate_xml_string(xml_text: str) -> Tuple[bool, str]:
    """Validate XML using validate_voxtraml.py (XSD + semantic invariants)."""
    if not VALIDATOR_PATH.exists():
        return True, "validator not found (skipped)"
    with tempfile.NamedTemporaryFile("w", suffix=".voxtraml", delete=False, encoding="utf-8") as tf:
        tf.write(xml_text)
        tmp_path = tf.name
    try:
        cmd = [sys.executable, str(VALIDATOR_PATH), tmp_path]
        if SCHEMA_PATH.exists():
            cmd.extend(["--schema", str(SCHEMA_PATH)])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        msg = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode == 0, msg
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def _strip_emphasis_markers(text: str) -> str:
    return re.sub(r"\*([^*]+)\*", r"\1", text).strip()


def _enrich_reconstructed_xml(
    recon_xml: str,
    prosody_xml: str,
    voice_id: str,
    gender: str,
    delivery: str,
    mode: str,
) -> str:
    """
    Merge voice-profile metadata and Iteration 4 phrase prosody metadata
    into the WORLD-reconstructed XML while keeping neutral 0.00 pitch/gain
    offsets so WORLD playback matches the neural+PSOLA WAV 1:1.
    """
    r_root = ET.fromstring(recon_xml)
    p_root = ET.fromstring(prosody_xml)

    # Set mode (hybrid when combining prosodic annotations + reconstruction)
    r_root.set("mode", mode if mode in {"descriptive", "prescriptive", "hybrid"} else "hybrid")

    # Enrich <voice-profile>
    vp = r_root.find(f".//{{{NS}}}voice-profile")
    if vp is not None:
        vp.set("voice-id", voice_id)
        if gender in {"female", "male", "neutral", "child"}:
            vp.set("gender", gender)
        vp.set("engine-hint", "reconstruct")

    # Carry over delivery & phrase-type / boundary-tone metadata from prosody phrases
    p_phrases = p_root.findall(f".//{{{NS}}}phrase")
    r_phrases = r_root.findall(f".//{{{NS}}}phrase")
    safe_delivery = delivery if delivery in {
        "neutral", "warm", "urgent", "whisper", "shout", "sung",
        "creaky", "falsetto", "breathless", "sarcastic", "somber", "excited",
    } else "neutral"

    for idx, rp in enumerate(r_phrases):
        rp.set("delivery", safe_delivery)
        if idx < len(p_phrases):
            pp = p_phrases[idx]
            for attr in ("phrase-type", "boundary-tone"):
                val = pp.get(attr)
                if val:
                    rp.set(attr, val)
        # Ensure neutral deltas so WORLD reconstruction plays 1:1 with neural audio
        rp.set("pitch-register-shift-st", "0.00")
        rp.set("energy-db", "0.00")

    # Carry over explicit *emphasis* flags from prosody words where text matches sequentially
    p_words = p_root.findall(f".//{{{NS}}}word")
    r_words = r_root.findall(f".//{{{NS}}}word")
    pi = 0
    for rw in r_words:
        rtxt = re.sub(r"[^a-z0-9]", "", (rw.get("text") or "").lower())
        while pi < len(p_words):
            ptxt = re.sub(r"[^a-z0-9]", "", (p_words[pi].get("text") or "").lower())
            if ptxt == rtxt and rtxt:
                if p_words[pi].get("emphasis-level") == "strong":
                    rw.set("emphasis-level", "strong")
                    rw.set("prominence", "primary")
                    rw.set("pitch-accent", p_words[pi].get("pitch-accent") or "L+H*")
                pi += 1
                break
            pi += 1
        rw.set("pitch-offset-st", "0.00")
        rw.set("gain-db", "0.00")

    ET.indent(r_root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(r_root, encoding="unicode") + "\n"


def generate_natural_voxtraml(payload: Dict[str, Any]) -> Dict[str, Any]:
    text = str(payload.get("text") or "").strip()
    if not text:
        raise ValueError("Input text is empty.")

    title = str(payload.get("title") or "VoxtraML Natural Speech").strip()
    speaker = str(payload.get("speaker") or "Narrator").strip()
    voice_id = str(payload.get("voice_id") or "en-US-AndrewNeural").strip()
    vinfo = VOICE_MAP.get(voice_id, VOICES[0])
    gender = str(payload.get("gender") or vinfo["gender"])
    delivery = str(payload.get("delivery") or "neutral").strip()
    viseme_set = str(payload.get("viseme_set") or "arkit-52").strip()
    if viseme_set not in {"arkit-52", "oculus-15", "preston-blair-9"}:
        viseme_set = "arkit-52"
    mode = str(payload.get("mode") or "hybrid").strip()
    wpm = float(payload.get("wpm") or 168.0)
    pitch_hz = float(payload.get("pitch_hz") or vinfo["pitch_hz"])
    include_reconstruction = bool(payload.get("include_reconstruction", True))
    jali_style = str(payload.get("jali_style") or "conversational").strip()
    if jali_style not in {"conversational", "enunciated", "mumbled", "emphatic"}:
        jali_style = "conversational"
    facial_rig = str(payload.get("facial_rig") or "all").strip()
    if facial_rig not in {"all", "jali-facs", "arkit-52", "none"}:
        facial_rig = "all"

    tts_viseme = "preston-blair-9" if viseme_set == "preston-blair-9" else "oculus-15"

    with _SYNTH_LOCK:
        # 1. Build Iteration 4 American English prosody VoxtraML
        prosody_xml = vtts.build_voxtraml(
            text=text,
            title=title,
            speaker=speaker,
            delivery=delivery if delivery in vtts.CLI_DELIVERIES else "neutral",
            wpm=wpm,
            pitch_hz=pitch_hz,
            viseme_set=tts_viseme,
            mode="prescriptive",
            use_espeak=True,
            accent="en-US",
            voice_id=voice_id,
            gender=gender,
            engine_hint="neural" if include_reconstruction else "auto",
        )

        if not include_reconstruction:
            ok, msg = _validate_xml_string(prosody_xml)
            return {
                "ok": True,
                "xml": prosody_xml,
                "validated": ok,
                "validation_message": msg,
                "voice_id": voice_id,
                "viseme_set": tts_viseme,
                "has_reconstruction": False,
                "engine": "prosody-only",
            }

        # 2. Render natural American English neural WAV + surgical Praat PSOLA
        tracks = vrender.parse_voxtraml(prosody_xml.encode("utf-8"))
        sr = 24000
        if vrender._has_neural_backend():
            samples = vrender.render_with_neural(tracks, sr, voice_override=voice_id)
            engine_used = "neural+world"
        else:
            samples = vrender.render_with_espeak(tracks, sr)
            engine_used = "espeak+world"

        y_np = np.asarray(samples, dtype=np.float64)
        duration_ms = int(round(len(y_np) * 1000.0 / sr))

        # 3. Extract WORLD reconstruction frames + voice signature + ARKit-52 curves
        clean_text = _strip_emphasis_markers(text)
        recon_xml = vrecon.analyze_to_voxtraml(
            y=y_np,
            sr=sr,
            text=clean_text,
            title=title,
            speaker=speaker,
            accent="en-US",
            viseme_set=viseme_set,
            hop_ms=5.0,
            mgc_order=36,
            jali_style=jali_style,
            facial_rig=facial_rig,
        )

        # 4. Merge Iteration 4 prosody metadata & validate
        final_xml = _enrich_reconstructed_xml(
            recon_xml=recon_xml,
            prosody_xml=prosody_xml,
            voice_id=voice_id,
            gender=gender,
            delivery=delivery,
            mode=mode,
        )
        ok, msg = _validate_xml_string(final_xml)
        if not ok:
            raise RuntimeError(f"Generated XML failed validation: {msg}")

        return {
            "ok": True,
            "xml": final_xml,
            "validated": ok,
            "validation_message": msg,
            "duration_ms": duration_ms,
            "voice_id": voice_id,
            "viseme_set": viseme_set,
            "jali_style": jali_style,
            "facial_rig": facial_rig,
            "has_reconstruction": True,
            "engine": engine_used,
        }


def reconstruct_wav_bytes(
    wav_bytes: bytes,
    text: str = "",
    title: str = "Reconstructed Speech",
    speaker: str = "Speaker",
    accent: str = "en-US",
    viseme_set: str = "arkit-52",
) -> Dict[str, Any]:
    if not wav_bytes:
        raise ValueError("Empty WAV payload.")
    if viseme_set not in {"arkit-52", "oculus-15", "preston-blair-9"}:
        viseme_set = "arkit-52"

    with tempfile.NamedTemporaryFile("wb", suffix=".wav", delete=False) as tf:
        tf.write(wav_bytes)
        tmp_wav = tf.name
    try:
        with _SYNTH_LOCK:
            y, sr = vrecon.load_wav_mono(tmp_wav, target_sr=24000)
            xml_out = vrecon.analyze_to_voxtraml(
                y=y,
                sr=sr,
                text=text.strip(),
                title=title.strip() or "Reconstructed Speech",
                speaker=speaker.strip() or "Speaker",
                accent=accent.strip() or "en-US",
                viseme_set=viseme_set,
            )
            ok, msg = _validate_xml_string(xml_out)
            if not ok:
                raise RuntimeError(f"Reconstructed XML failed validation: {msg}")
            return {
                "ok": True,
                "xml": xml_out,
                "validated": ok,
                "validation_message": msg,
                "duration_ms": int(round(len(y) * 1000.0 / sr)),
                "viseme_set": viseme_set,
                "has_reconstruction": True,
            }
    finally:
        try:
            os.unlink(tmp_wav)
        except OSError:
            pass


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "VoxtraMLStudio/1.0"

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Accept")

    def _send_json(self, status: int, data: Dict[str, Any]) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path, content_type: str) -> None:
        if not path.exists() or not path.is_file():
            self._send_json(404, {"ok": False, "error": f"Not found: {path.name}"})
            return
        raw = path.read_bytes()
        self.send_response(200)
        self._send_cors_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path

        if route == "/api/health":
            self._send_json(200, {
                "ok": True,
                "version": "1.0",
                "engines": _detect_engines(),
                "mp3_decoder": vrender._has_mp3_decoder(),
                "default_voice": "en-US-AndrewNeural",
                "voices": VOICES,
            })
            return

        if route in {"/", "/index.html", "/voxtraml-studio.html"}:
            self._send_file(WEBAPPS_DIR / "voxtraml-studio.html", "text/html; charset=utf-8")
            return

        if route == "/text-to-voxtraml.html":
            self._send_file(WEBAPPS_DIR / "text-to-voxtraml.html", "text/html; charset=utf-8")
            return

        if route.startswith("/assets/"):
            rel = route[len("/assets/"):]
            if rel and "/" not in rel and ".." not in rel:
                if rel.endswith(".js"):
                    ctype = "application/javascript; charset=utf-8"
                elif rel.endswith(".glb"):
                    ctype = "model/gltf-binary"
                elif rel.endswith(".png"):
                    ctype = "image/png"
                elif rel.endswith(".json"):
                    ctype = "application/json"
                else:
                    ctype = "application/octet-stream"
                self._send_file(WEBAPPS_DIR / "assets" / rel, ctype)
                return

        if route == "/export.js":
            self._send_file(WEBAPPS_DIR / "export.js", "application/javascript; charset=utf-8")
            return

        if route.startswith("/speech/"):
            rel = route[len("/speech/"):]
            if rel in {"align.js", *(f"acoustic{i}.js" for i in range(6))}:
                self._send_file(WEBAPPS_DIR / "speech" / rel, "application/javascript; charset=utf-8")
                return

        if route.startswith("/neural/"):
            rel = route[len("/neural/"):]
            if "/" not in rel and ".." not in rel and rel.endswith(".js"):
                self._send_file(WEBAPPS_DIR / "neural" / rel, "application/javascript; charset=utf-8")
                return

        if route.startswith("/vendor/"):
            rel = route[len("/vendor/"):]
            if rel and "/" not in rel and ".." not in rel:
                ctype = "application/javascript; charset=utf-8" if rel.endswith(".js") else "text/plain; charset=utf-8"
                self._send_file(WEBAPPS_DIR / "vendor" / rel, ctype)
                return

        if route == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if route == "/voxtraml-to-wav.html":
            self._send_file(WEBAPPS_DIR / "voxtraml-to-wav.html", "text/html; charset=utf-8")
            return

        self._send_json(404, {"ok": False, "error": f"Unknown route: {route}"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        q = urllib.parse.parse_qs(parsed.query)

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        body = self.rfile.read(length) if length > 0 else b""

        try:
            if route == "/api/text-to-voxtraml":
                payload = json.loads(body.decode("utf-8") or "{}")
                result = generate_natural_voxtraml(payload)
                self._send_json(200, result)
                return

            if route == "/api/wav-to-voxtraml":
                ctype = (self.headers.get("Content-Type") or "").lower()
                if "application/json" in ctype:
                    payload = json.loads(body.decode("utf-8") or "{}")
                    wav_bytes = base64.b64decode(payload.get("wav_base64") or "")
                    result = reconstruct_wav_bytes(
                        wav_bytes=wav_bytes,
                        text=str(payload.get("text") or ""),
                        title=str(payload.get("title") or "Reconstructed Speech"),
                        speaker=str(payload.get("speaker") or "Speaker"),
                        accent=str(payload.get("accent") or "en-US"),
                        viseme_set=str(payload.get("viseme_set") or "arkit-52"),
                    )
                else:
                    result = reconstruct_wav_bytes(
                        wav_bytes=body,
                        text=(q.get("text") or [""])[0],
                        title=(q.get("title") or ["Reconstructed Speech"])[0],
                        speaker=(q.get("speaker") or ["Speaker"])[0],
                        accent=(q.get("accent") or ["en-US"])[0],
                        viseme_set=(q.get("viseme_set") or ["arkit-52"])[0],
                    )
                self._send_json(200, result)
                return

            self._send_json(404, {"ok": False, "error": f"Unknown API route: {route}"})
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write(f"[voxtraml-studio] {self.address_string()} - {format % args}\n")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="voxtraml_studio.py",
        description="Local Studio Engine for VoxtraML 1.0 webapps (Natural Neural TTS + WORLD Reconstruction + ARKit-52).",
    )
    ap.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    ap.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765).")
    ap.add_argument("--open", action="store_true", help="Open text-to-voxtraml.html in the default browser.")
    args = ap.parse_args(argv)

    server = ThreadingHTTPServer((args.host, args.port), StudioHandler)
    url = f"http://{args.host}:{args.port}/text-to-voxtraml.html"
    print(f"VoxtraML Studio running at {url}", file=sys.stderr)
    print(f"  VoxtraML -> WAV player:  http://{args.host}:{args.port}/voxtraml-to-wav.html", file=sys.stderr)
    print(f"  Available engines:       {', '.join(_detect_engines())}", file=sys.stderr)
    print("Press Ctrl+C to stop.", file=sys.stderr)

    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down VoxtraML Studio...", file=sys.stderr)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
