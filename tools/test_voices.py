"""Check bundled local voices, offline audio previews, and GPU patch integrity."""
import base64
from pathlib import Path
import re
import io
import json
import wave
import struct
import math

web = Path(__file__).resolve().parents[1] / 'webapps'
asset = web / 'neural'
ui = (web/'voxtraml-studio.html').read_text(encoding='utf-8')
voice_ids = re.findall(r'<option value="(a[fm]_\w+)">', ui)
assert len(set(voice_ids)) == len(voice_ids) == 8
clips = json.loads((asset/'previews.js').read_text().split('=',1)[1].strip(';\n'))
assert set(clips)==set(voice_ids)
assert len(set(clips.values()))==8
sizes = {}
for part in sorted(asset.glob('part*.js'))+[asset/'voices.js',asset/'gpu.js',asset/'gpu0.js',asset/'gpu1.js']:
    with part.open() as fp:
        for line in fp:
            if not line.startswith('window.voxBlock('):
                continue
            key, length, offset, data = json.loads('['+line.strip()[16:-2]+']')
            value=base64.b64decode(data,validate=True)
            assert sizes.get(key,0)==offset
            sizes[key]=offset+len(value)
            if key in voice_ids:
                assert length==len(value)==510*256*4
                assert all(math.isfinite(f[0]) for f in struct.iter_unpack('<f',value))
            if key in ['wasm','jsep0'] and offset==0:
                assert value.startswith(b'\x00asm')
assert sizes['model']==92361164 and sizes['prefix'] and sizes['suffix']
assert len({v for v in voice_ids if sizes[v]==522240})==8
for key in voice_ids:
    with wave.open(io.BytesIO(base64.b64decode(clips[key]))) as clip:
        assert clip.getframerate()==24000 and clip.getsampwidth()==2 and clip.getnchannels()==1
        assert clip.getnframes()>10000 and any(clip.readframes(clip.getnframes()))
        print(key,round(clip.getnframes()/24000,2),'s')
