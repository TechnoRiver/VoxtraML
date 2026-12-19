# Unix CLI Architecture & AI-Agent Tooling Guide

This document defines the standard **Unix command-line tool suite** for **VoxtraML 1.0** and provides a concrete implementation blueprint so AI coding models (and human engineers) can build interoperable, composable tools around `.voxtraml` files.

---

## 1. Unix Composability Contract

Every tool in the `voxtraml-*` ecosystem MUST follow these conventions so tools can be chained freely in POSIX shells, Makefiles, CI pipelines, and AI-agent workflows:

### 1.1 Stream Discipline (`stdin`, `stdout`, `stderr`)
- **Primary data on `stdout`**: Tools that produce or transform VoxtraML write valid UTF-8 XML to `stdout` by default (unless `-o/--output FILE` is specified).
- **`-` means `stdin` / `stdout`**: Any positional input file or `-o` path given as `-` MUST read from `stdin` or write to `stdout`. When no input file is given and `stdin` is not a TTY, filters read from `stdin`.
- **Diagnostics on `stderr` only**: Progress bars, warnings, validation errors, and logs MUST go to `stderr`—never pollute `stdout`, so `voxtraml-tts | voxtraml-transform | voxtraml-viseme` always stays valid XML.
- **No silent corruption**: If a tool fails validation or encounters an error, it MUST exit non-zero and avoid writing truncated XML to `-o FILE` (write to a sibling temp file and atomically rename).

### 1.2 Strict Exit Codes

| Exit Code | Meaning | When to Return |
| :--- | :--- | :--- |
| `0` | **OK / Valid** | Operation succeeded (or document passed validation). |
| `1` | **Runtime / IO Error** | Missing file, unreadable audio, model failure, out of memory, broken pipe. |
| `2` | **CLI Usage Error** | Unknown flag, invalid argument value, missing required parameter. |
| `3` | **XML / Schema Error** | Malformed XML or W3C XSD 1.0 schema violation. |
| `4` | **Semantic / Timing Error** | Overlapping spans, child out of parent bounds, unknown speaker ID, mismatched curve lengths, invalid viseme code. |

### 1.3 Deterministic Output & Projection Rules
- **Canonical XML ordering**: Attributes should be emitted in specification order; UTF-8 encoding with `<?xml version="1.0" encoding="UTF-8"?>`; 2-space indentation (unless `--compact` is passed).
- **Float formatting**: Format `f0` to 1 decimal place (`285.0`), normalized curves (`rms`, `jaw`, `breathiness`) to 2–3 decimal places (`0.85`), and avoid scientific notation (`1e-05` → `0.00`).
- **Projection flags (`--format xml|json|csv`)**: Inspection and export tools (`voxtraml-validate`, `voxtraml-viseme`, `voxtraml-diff`, `voxtraml-export`) support machine-readable `--format json` (or `--json`) and `--format csv` for downstream scripts and AI agents.

---

## 2. Standard Unix Tool Suite Specification

### 2.1 `voxtraml-validate` *(Reference implementation included in `tools/validate_voxtraml.py`)*
Validates XML well-formedness, W3C XSD 1.0 conformance, and all semantic/timing invariants.
```bash
voxtraml-validate [OPTIONS] FILE [FILE ...]   # use '-' for stdin
  --schema PATH       Path to voxtraml-1.0.xsd
  --no-xsd            Run semantic checks only
  --json              Emit structured JSON diagnostics to stdout
  -q, --quiet         Suppress output on valid files
```

### 2.2 `voxtraml-align`
Converts raw speech or stem-separated singing audio (plus optional transcript/lyrics) into a `descriptive` `.voxtraml` file.
```bash
voxtraml-align AUDIO_FILE [OPTIONS] > out.voxtraml
  --text FILE         Transcript or lyrics file (enables forced alignment; omit for textless IPA)
  --mode speech|singing   Selects speech aligner (MFA/WhisperX) or singing aligner (SOFA)
  --speaker ID:NAME   Speaker ID and display name (default: s1:Speaker)
  --viseme-set NAME   preston-blair-9 | oculus-15 | arkit-52 (default: oculus-15)
  --fps FLOAT         Target fps metadata (default: 30)
  --curve-step-ms N   Dense curve sampling period in ms (default: 10)
  --no-curves         Emit Level 2 document without dense curves
```

### 2.3 `voxtraml-tts`
Converts plain text, Markdown screenplay, or SSML into a `prescriptive` `.voxtraml` intermediate file (without yet rendering WAV audio).
```bash
voxtraml-tts [INPUT_FILE | -] [OPTIONS] > plan.voxtraml
  --input-format text|screenplay|ssml
  --voice PROFILE     Default speaker voice-profile
  --lang BCP47        Default language (e.g., en-US)
  --viseme-set NAME   Target viseme set (default: oculus-15)
  --curves sparse|dense|none   Emit <keyframe-curve>, dense <curve>, or none (default: sparse)
  --breaths auto|none Insert realistic pre-phrase <event type="inhale"/> spans
```

### 2.4 `voxtraml-render`
Renders a `prescriptive`, `hybrid`, or `descriptive` `.voxtraml` file into WAV speech/singing audio.
```bash
voxtraml-render [INPUT.voxtraml | -] -o OUT.wav [OPTIONS]
  --sample-rate HZ    Output sample rate (default: 48000)
  --stems-dir DIR     Also export one mono WAV per <track>
  --engine NAME       Backend synthesizer adapter (e.g., piper, kokoro, svs, custom)
  --lufs FLOAT        Loudness normalization target in LUFS (e.g., -16)
```

### 2.5 `voxtraml-viseme`
Evaluates coarticulation envelopes, plosive `seal="true"` minimum-1-frame rules, RMS jaw scaling, and breath mouth-opening into frame-accurate animation data.
```bash
voxtraml-viseme [INPUT.voxtraml | -] [OPTIONS]
  --target rhubarb-json|blender-py|unity-json|unreal-csv|live2d-motion3|arkit-json
  --fps FLOAT         Override <timing fps> (e.g., 24, 30, 60)
  --speaker ID        Filter to a single speaker track
  --seal-min-frames N Minimum closed frames for seal="true" (default: 1)
  --jaw-scale FLOAT   Multiplier for RMS/jaw curve aperture (default: 1.0)
```

### 2.6 `voxtraml-resample`
Resamples, smooths, or normalizes dense `<curve>` blocks and converts between `<keyframe-curve>` and dense `<curve>`.
```bash
voxtraml-resample [INPUT.voxtraml | -] [OPTIONS] > resampled.voxtraml
  --step-ms N         New fixed step in ms (e.g., 10, 16, 20)
  --expand-keyframes  Rasterize <keyframe-curve> blocks into dense <curve> arrays
  --smooth-ms N       Moving-average or Savitzky-Golay smoothing window
  --normalize-rms     Re-normalize rms curve to [0.0, 1.0]
```

### 2.7 `voxtraml-transform`
Pure XML-to-XML filter for common edits without re-running alignment or TTS.
```bash
voxtraml-transform [INPUT.voxtraml | -] [OPTIONS] > edited.voxtraml
  --remap-visemes SET     Recompute all viseme attributes from canonical IPA
  --speaker ID            Keep only tracks matching speaker ID
  --shift-ms INT          Offset all timestamps by +/- N ms
  --scale-time FLOAT      Time-stretch all spans and curves by factor
  --emphasis-scale FLOAT  Scale syllable emphasis (clamped to [0.0, 1.0])
  --pitch-shift-st FLOAT  Shift voiced f0 curve and singing notes by semitones
  --set-mode MODE         Change document mode (descriptive|prescriptive|hybrid)
```

### 2.8 `voxtraml-merge` and `voxtraml-diff`
```bash
# Combine multiple single-speaker files into one multi-track VoxtraML file
voxtraml-merge narrator.voxtraml partridge.voxtraml --resolve-ids > scene.voxtraml

# Structural and timing diff between two revisions (exit 0 if identical, 1 if different)
voxtraml-diff old.voxtraml new.voxtraml --tolerance-ms 15 --format text|json
```

### 2.9 `voxtraml-export`
Projects VoxtraML into legacy ecosystem formats.
```bash
voxtraml-export [INPUT.voxtraml | -] --to textgrid|srt|ass|karaoke-ass|rhubarb-json|csv
  --speaker ID        Optional speaker filter
  --include-events    Include [inhales]/[sighs] captions in SRT/ASS
```

---

## 3. Chained Unix Pipe Examples

### Pipeline A: Text → Editable VoxtraML → WAV + 3D Viseme Rig
```bash
# 1. Generate prescriptive VoxtraML from a script
voxtraml-tts script.txt --voice en-US-warm-baritone --viseme-set oculus-15 \
  | voxtraml-transform --emphasis-scale 1.15 \
  | tee scene.voxtraml \
  | voxtraml-validate -

# 2. Render WAV audio and Unity viseme keyframes from the exact same file
voxtraml-render scene.voxtraml -o scene.wav --lufs -16
voxtraml-viseme scene.voxtraml --target unity-json --fps 60 > scene_visemes.json
```

### Pipeline B: Singing Vocal Stem → Validated VoxtraML → 2D Rig + Karaoke Subtitles
```bash
voxtraml-align vocals_stem.wav --text lyrics.txt --mode singing --viseme-set oculus-15 \
  | voxtraml-resample --step-ms 10 --normalize-rms \
  | tee song.voxtraml \
  | voxtraml-validate -

# Remap to 9-shape 2D cartoon rig on the fly without re-aligning audio
voxtraml-transform song.voxtraml --remap-visemes preston-blair-9 \
  | voxtraml-viseme - --target rhubarb-json --fps 24 > song_2d.json

# Export syllable-timed karaoke ASS subtitles
voxtraml-export song.voxtraml --to karaoke-ass > song.ass
```

---

## 4. AI-Agent Implementation Guide

When an AI coding model is asked to implement one or more `voxtraml-*` tools from this specification, follow this blueprint to avoid common pitfalls.

### 4.1 Recommended Open-Source Building Blocks

| Stage | Recommended Libraries / Tools | Notes |
| :--- | :--- | :--- |
| **XML & XSD** | Python `lxml.etree`, Rust `roxmltree`/`quick-xml`, Go `encoding/xml` | Use `lxml.etree.XMLSchema` for strict XSD 1.0 checks. |
| **Speech Alignment** | Montreal Forced Aligner (MFA), WhisperX, wav2vec2-phoneme, Allosaurus | MFA/WhisperX when transcript exists; wav2vec2-phoneme/Allosaurus for textless audio. |
| **Singing Alignment** | SOFA (Singing-Oriented Forced Aligner) + Demucs (stem separation) | Singing has sustained vowels and vibrato; speech aligners drift on held notes. |
| **F0 / Pitch Tracking** | `torchcrepe`, `pyworld` (Harvest/DIO), `librosa.pyin` | Clamp unvoiced frames to exact `0.0`; compute voiced confidence separately. |
| **RMS / Loudness** | `librosa.feature.rms`, `scipy.signal`, `ffmpeg` `loudnorm` | Normalize RMS per-track using 99th-percentile peak to avoid single-click skew. |
| **G2P (Text → IPA)** | `phonemizer` (espeak-ng backend), `gruut`, `g2p_en` | Normalize output to canonical IPA before applying Section 5 viseme tables. |
| **TTS / SVS Rendering** | Piper, Kokoro, VITS/Matcha-TTS, DiffSinger (singing) | Inject `<phoneme>` durations and `<curves>` F0/energy directly into acoustic adapters. |

### 4.2 Property-Based Invariants to Test Automatically

Every AI-generated tool MUST include automated tests verifying:
1. **Schema round-trip**: Every emitted `.voxtraml` file passes `python3 tools/validate_voxtraml.py` with exit code `0`.
2. **Idempotence**: `voxtraml-transform --shift-ms 0` or `voxtraml-resample --step-ms 10` applied twice produces identical output.
3. **Time-shift / scale conservation**: `--shift-ms +500` followed by `--shift-ms -500` restores exact original timestamps and curve `start-ms`.
4. **Monotonicity under rounding**: When scaling time (`--scale-time`), round child spans *inside* their parent's rounded bounds so rounding never violates `child.end-ms <= parent.end-ms` or causes 1 ms sibling overlaps.
5. **Plosive seal guarantee**: In `voxtraml-viseme`, construct a synthetic 18 ms `/p/` with `seal="true"` at `24 fps` (41.67 ms/frame) and assert that at least 1 output frame hits full closure (`PP` / `A`, `jaw=0`).

### 4.3 Edge Cases AI Implementers Must Handle

- **Float drift in frame timestamps**: Compute frame timestamps as `round(frame_idx * 1000.0 / fps)` rather than accumulating `t += 1000.0 / fps`.
- **Unvoiced `f0 = 0` interpolation**: NEVER linearly interpolate `f0` across an unvoiced-to-voiced boundary (`0 → 300 Hz` creates a fake 150 Hz pitch glide). Treat `f0 == 0` as a discontinuity and interpolate only between adjacent voiced (`> 0`) samples.
- **Plosive frame-skipping**: At 24 or 30 fps, fast `/p/ /b/ /m/ /f/ /v/` closures (20–35 ms) frequently fall between frame centers. Always implement the Section 6.1 minimum-1-frame `seal="true"` rule.
- **XML escaping & Unicode IPA**: Always serialize via a real XML library (never string concatenation) so orthographic text like `"Wait & see"`, quotes, and UTF-8 IPA symbols (`ɛ`, `ʃ`, `iː`, `ð`) escape cleanly.
- **Streaming large files**: A 1-hour audiobook at 10 ms curve step contains `360,000` samples per curve (~2 MB per curve). For multi-hour corpora, parse `<track>` elements incrementally with `lxml.etree.iterparse(..., tag="{https://voxtraml.org/ns/1.0}track")` and `elem.clear()` to keep memory bounded.
- **Curve length alignment**: When trimming or slicing a track, recompute `<curves start-ms="...">` and slice every dense `<curve>` in the block by the exact same index range so all sibling curves keep identical sample counts.

### 4.4 Golden Test Fixtures

Use the three validated files in `examples/` as golden test fixtures:
- `examples/01_storytelling_multi_speaker.voxtraml` — tests multi-track speakers, inhales, whispers, plosive `seal="true"`, dense 10 ms curves, and `<expressions>`.
- `examples/02_singing_vocal_stem.voxtraml` — tests `sung="true"`, `syllabic="begin|end"`, musical `note`, vibrato attributes, and 20 ms dense curves.
- `examples/03_tts_prescriptive_target.voxtraml` — tests `mode="prescriptive"`, `preston-blair-9` visemes, `tempo-scale`, `mouth="hold"`, and sparse `<keyframe-curve>` blocks.
