"""Verify offline speech examples with the standard library."""
import base64
import xml.etree.ElementTree as ET
import wave
from pathlib import Path

folder = Path(__file__).resolve().parents[1] / "examples/neural"
for voice in ("heart", "michael"):
    xml = ET.parse(folder / (voice + ".voxtraml"))
    rec = xml.find(".//{*}acoustic-frames")
    assert rec.get("codec") == "custom"
    path = folder / (voice + ".wav")
    assert base64.b64decode(rec.text, validate=True) == path.read_bytes()
    with wave.open(str(path)) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (24000, 1, 2)
        assert wav.getnframes() == 12 * int(rec.get("frame-count"))
        duration = wav.getnframes() / 24
        assert any(wav.readframes(wav.getnframes()))
    end = 0
    for phone in xml.iterfind(".//{*}phoneme"):
        start = int(phone.get("start-ms"))
        assert end <= start < int(phone.get("end-ms")) <= duration
        end = int(phone.get("end-ms"))
    assert end > 0
    print(voice, duration, "ms OK")
