# VoxtraML 1.0 Specification

**Vocal Performance, Prosody & Lip-Sync Markup Language**  
**Version:** 1.0  
**Namespace:** `https://voxtraml.org/ns/1.0`  
**File Extension:** `.voxtraml` (MIME type: `application/voxtraml+xml`)  
**Status:** Open Draft Standard (MIT License)

---

## Table of Contents

1. [Rationale & Design Philosophy](#1-rationale--design-philosophy)
2. [Use Cases](#2-use-cases)
3. [Document Architecture & Namespace](#3-document-architecture--namespace)
4. [Complete Element & Attribute Reference](#4-complete-element--attribute-reference)
5. [Canonical IPA-to-Viseme Reference Tables](#5-canonical-ipa-to-viseme-reference-tables)
6. [Rendering Semantics](#6-rendering-semantics)
7. [Conformance Levels](#7-conformance-levels)

---

## 1. Rationale & Design Philosophy

### 1.1 The Gap in Existing Formats

Audio synthesis (TTS and singing voice synthesis), acoustic forced alignment, and facial/lip-sync animation all describe the same physical phenomenon—a human vocal performance unfolding in time—yet today they rely on incompatible, single-purpose formats:

| Format | Primary Domain | What It Captures Well | What It Lacks |
| :--- | :--- | :--- | :--- |
| **SSML (W3C)** | TTS input | Text, coarse `<break>`, coarse `<prosody>`, IPA hints | Millisecond phoneme/syllable timelines, continuous F0/RMS curves, viseme targets, multi-track performance capture |
| **MusicXML** | Sheet music | Sung syllables (`begin/middle/end`), notes, dynamics, multi-part scores | Millisecond audio timestamps, IPA phonemes, spoken prosody, continuous pitch/vibrato/loudness curves, visemes |
| **ELAN (`.eaf`) / EXMARaLDA** | Linguistic annotation | Multi-tier millisecond spans | Standard vocal/viseme schema, dense F0/RMS/jaw curves, prescriptive TTS voice hints |
| **Praat TextGrid** | Phonetics | Exact interval/point tiers | Hierarchical word→syllable→phoneme nesting, XML validation, continuous curves, non-speech mouth posture |
| **Rhubarb Lip Sync JSON** | 2D cartoon lip-sync | Fast 9-shape Preston Blair viseme codes | IPA phonemes, syllables, stress/emphasis, pitch/loudness curves, multi-speaker tracks, singing |
| **SRT / ASS** | Subtitles & karaoke | Line/word display timing | Phonemes, visemes, breaths, F0/RMS curves, vocal delivery |

Because no open intermediate representation bridges these layers, every pipeline re-invents brittle glue code: TTS apps discard internal phoneme timing and pitch contours when writing a flat WAV file; animators then run a second, lossy audio-to-viseme recognizer on that same WAV file; and editors cannot tweak a single syllable's emphasis, breath, or plosive closure without regenerating everything from scratch.

### 1.2 VoxtraML as a Bidirectional Intermediate Representation (IR)

**VoxtraML 1.0** is an open, vendor-neutral XML intermediate target designed to sit between **performance creation/capture** and **audio/visual rendering**:

- **Decoupled intent and rendering**: A TTS engine, screenplay parser, forced aligner, or vocal stem analyzer emits a `.voxtraml` document. Downstream consumers—neural WAV renderers, 2D/3D viseme rigs, dubbing tools, or subtitle generators—consume the exact same file without re-analyzing raw audio.
- **Canonical phonetics + rig-ready visemes**: Every phoneme carries canonical **IPA** alongside an optional mapped **viseme** code, so a single archive can drive a 9-shape 2D rig, a 15-shape Oculus rig, or a 52-blendshape ARKit face.
- **Three explicit document modes** (`mode` attribute on `<voxtraml>`):
  1. **`descriptive`**: Captured from an existing audio recording (speech or isolated vocal stem). Timestamps reflect measured acoustics; dense fixed-step `<curve>` arrays carry measured `f0`, `rms`, `jaw`, and `breathiness`.
  2. **`prescriptive`**: Generated from text, screenplay, SSML, or musical score as a *blueprint* to be rendered into WAV speech/singing and/or animated directly. Uses speaker `voice-profile` hints, syllable `stress`/`emphasis`, ToBI `pitch-accent`, and sparse `<keyframe-curve>` targets (or dense curves).
  3. **`hybrid`**: Combines measured acoustic tiers from a real recording with edited prescriptive overrides (e.g., tightening a dramatic pause, boosting emphasis on one syllable, or adjusting a singing vibrato curve before re-synthesis).

---

## 2. Use Cases

1. **Text / TTS → VoxtraML → WAV Speech Rendering**  
   A TTS frontend converts raw text or screenplay markup into a `prescriptive` `.voxtraml` file containing timed words, syllables, IPA phonemes, breaths, pauses, and pitch/loudness keyframes. A human or AI editor can inspect and refine a pause, raise emphasis on a key word, or adjust intonation *before* a neural vocoder renders the final WAV—eliminating blind "prompt-and-pray" regeneration.
2. **Speech or Stem-Separated Singing Audio → VoxtraML → 2D/3D Viseme Rigging**  
   Forced aligners (MFA, WhisperX, SOFA) and acoustic trackers (CREPE, Harvest, pyin) analyze dialogue or Demucs-separated vocal stems into a `descriptive` `.voxtraml` file. Animation exporters then evaluate coarticulation ramps, plosive lip seals (`seal="true"`), RMS jaw scaling, and breath mouth-opening into frame-accurate tracks for Blender, Unity, Unreal Engine, Live2D, Spine, or After Effects.
3. **Multi-Character Storytelling & Audiobooks**  
   A single file stores separate `<track>` timelines for a narrator and every character, capturing whispers, urgent delivery, audible inhales before lines, sighs, dramatic pauses, and upper-face expressions (`brow-raise`, `head-nod`, `wide-eyes`).
4. **Singing Voice Synthesis & Vocal Editing**  
   Combines MusicXML-style syllabic splits (`syllabic="begin|middle|end"`), sustained vowel spans, scientific musical pitch (`note="B4"`), microtonal `cents-offset`, vibrato rate/depth (`vibrato-hz`, `vibrato-cents`), and continuous `f0`/`breathiness` curves.
5. **Dubbing & Localization**  
   Localizers inspect the source-language `<phrase>` and `<phoneme seal="true"/>` lip-closure anchor points to author target-language syllables whose bilabials and open vowels land on the original actor's mouth movements.
6. **Game Dialogue & Real-Time Animation Engines**  
   Game pipelines compile `.voxtraml` files at build time into compact binary viseme/blendshape tables while keeping human-readable, Git-diffable XML in source control.
7. **Pronunciation & Vocal Coaching**  
   Language-learning and singing apps compare a learner's `descriptive` VoxtraML against a reference track across phoneme duration, lexical stress, and F0 contour.
8. **Expressive Subtitling, Karaoke & Accessibility**  
   Syllable-accurate karaoke highlights, speaker-colored captions, and non-speech cues (`[inhales]`, `[whispers]`, `[sighs]`) derive directly from `<syllable>`, `<event>`, and `<phrase delivery="..."/>`.
9. **Archival Linguistic & Performance Corpora**  
   Long-term, schema-validated XML preservation of multi-speaker speech and singing datasets with SHA-256 audio provenance.

---

## 3. Document Architecture & Namespace

Every VoxtraML 1.0 document MUST be well-formed UTF-8 XML in the namespace `https://voxtraml.org/ns/1.0`.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<voxtraml version="1.0" mode="descriptive" conformance="3" lang="en-US"
          xmlns="https://voxtraml.org/ns/1.0">
  <head> ... </head>
  <speakers> ... </speakers>
  <track speaker="s1">
    <!-- Chronological vocal timeline: <phrase>, <event>, <pause> -->
    <!-- Optional continuous curves: <curves> -->
    <!-- Optional upper-face/head cues: <expressions> -->
  </track>
</voxtraml>
```

### Architectural Layers

1. **Header (`<head>`)**: Document metadata, source audio provenance (`<audio>`), global timing grid (`<timing>`), phonetic alphabet (`<phoneme-set>`), and target viseme standard (`<viseme-set>`).
2. **Speakers (`<speakers>`)**: Declarative speaker/character/stem registry with optional TTS voice profiles and pitch baselines.
3. **Timed Vocal Hierarchy (`<track>` → `<phrase>` → `<word>` → `<syllable>` → `<phoneme>`)**: Nested millisecond spans plus sibling `<event>` and `<pause>` elements.
4. **Continuous Curves (`<curves>`)**: Dense fixed-step `<curve>` arrays for acoustic capture and sparse `<keyframe-curve>` contours for prescriptive prosody.
5. **Facial Expressions (`<expressions>`)**: Optional non-viseme facial action and head-motion spans (`brow-raise`, `squint`, `head-nod`, etc.).

---

## 4. Complete Element & Attribute Reference

All timestamps are non-negative integers in **milliseconds** (`ms`) relative to `t = 0` of the document timeline. Normalized values (`UnitFloatType`) lie strictly in `[0.0, 1.0]`.

### 4.1 Root: `<voxtraml>`

| Attribute | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `version` | `"1.0"` | Yes | — | Specification version. |
| `mode` | `"descriptive" | "prescriptive" | "hybrid"` | Yes | — | Whether the document captures audio, prescribes synthesis, or combines both. |
| `conformance` | `"1" | "2" | "3"` | No | `"3"` | Declared conformance level (see Section 7). |
| `lang` | BCP 47 (`xs:language`) | No | — | Default document language (e.g., `en-US`, `ja-JP`). |

Children (in order): `<head>` (1), `<speakers>` (1), `<track>` (1..∞).

### 4.2 Header: `<head>`

Children (in order):
- `<title>` (0..1, string): Human-readable title.
- `<creator>` (0..1, string): Producing tool or author.
- `<created>` (0..1, `xs:dateTime`): ISO 8601 creation timestamp.
- `<audio>` (0..1, empty): Source or target audio reference:
  - `src` (`xs:anyURI`, optional): Relative path or URI to WAV/FLAC/MP3.
  - `duration-ms` (`nonNegativeInteger`, optional): Total audio length in ms.
  - `sample-rate` (`positiveInteger`, optional): Sample rate in Hz (e.g., `48000`).
  - `channels` (`positiveInteger`, optional, default `1`): Channel count.
  - `sha256` (string, optional): Lowercase hex SHA-256 checksum of the audio file.
- `<timing>` (1, empty):
  - `fps` (`PositiveDecimalType`, optional, default `30`): Target animation frame rate (e.g., `24`, `29.97`, `30`, `60`).
  - `curve-step-ms` (`positiveInteger`, optional, default `10`): Default sampling period in ms for dense `<curve>` blocks.
  - `timebase` (fixed `"ms"`, optional): Explicit millisecond timebase declaration.
- `<phoneme-set>` (1, empty):
  - `name` (required): `"ipa" | "arpabet" | "xsampa" | "custom"`. Canonical interoperability requires `"ipa"`.
  - `version` (string, optional): e.g., `"2020"`.
- `<viseme-set>` (0..1, empty):
  - `name` (required): `"preston-blair-9" | "oculus-15" | "arkit-52" | "mpeg4" | "custom"`.
  - `version` (string, optional).
- `<meta>` (0..∞, empty): Arbitrary key-value pairs (`name`, `value`).

### 4.3 Speakers: `<speakers>` and `<speaker>`

`<speakers>` contains one or more `<speaker>` elements.

| Attribute | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `xs:ID` | Yes | — | Unique identifier referenced by `<track speaker="...">`. |
| `name` | string | Yes | — | Display name (e.g., `Narrator`, `Lead Vocal`). |
| `role` | `speech | singing | narrator | character | chorus | fx` | No | `speech` | Functional vocal role. |
| `lang` | `xs:language` | No | — | Default language for this speaker. |
| `voice-profile` | string | No | — | TTS voice ID, model URI, or preset name (used in `prescriptive`/`hybrid` modes). |
| `base-f0-hz` | `PositiveDecimalType` | No | — | Nominal median F0 in Hz for pitch normalization or TTS synthesis. |
| `pitch-range-hz` | string | No | — | Indicative range, e.g., `"95-260"`. |
| `timbre` | string | No | — | Free-text voice quality descriptor (e.g., `"warm, slightly raspy"`). |

### 4.4 Track: `<track>`

| Attribute | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `xs:ID` | No | — | Optional unique track ID. |
| `speaker` | `xs:IDREF` | Yes | — | Must match an existing `<speaker id="...">`. |
| `role` | `SpeakerRoleType` | No | speaker's role | Optional track-level role override. |
| `lang` | `xs:language` | No | speaker's lang | Optional track-level language override. |
| `gain-db` | decimal | No | `0.0` | Relative mixing gain in dB for multi-track WAV rendering. |

Children:
1. Zero or more interleaved `<phrase>`, `<event>`, `<pause>` elements in strictly monotonic, non-overlapping time order.
2. Zero or more `<curves>` blocks.
3. At most one `<expressions>` block.

### 4.5 Phrase: `<phrase>`

| Attribute | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `xs:ID` | No | — | Optional unique phrase ID. |
| `start-ms` | `nonNegativeInteger` | Yes | — | Phrase start time in ms. |
| `end-ms` | `nonNegativeInteger` | Yes | — | Phrase end time in ms (`end-ms > start-ms`). |
| `delivery` | `neutral | warm | urgent | whisper | shout | sung | creaky | falsetto | breathless | sarcastic | somber | excited` | No | `neutral` | Expressive vocal delivery mode. |
| `break-after` | `"0" | "1" | "2" | "3" | "4"` | No | — | ToBI break index following this phrase (`3` intermediate phrase, `4` full intonational boundary). |
| `tempo-scale` | `PositiveDecimalType` | No | `1.0` | Relative speaking rate multiplier for prescriptive TTS. |
| `lang` | `xs:language` | No | — | Inline language switch (e.g., code-switching). |

Children (1..∞): `<word>`, `<syllable>`, `<phoneme>`, `<event>`, `<pause>`.

### 4.6 Word: `<word>`

| Attribute | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `text` | string | Yes | — | Orthographic word text (including punctuation if attached). |
| `start-ms` | `nonNegativeInteger` | Yes | — | Word start time in ms. |
| `end-ms` | `nonNegativeInteger` | Yes | — | Word end time in ms. |
| `emphasis` | `UnitFloatType` | No | — | Continuous word-level emphasis (`0.0`–`1.0`). |
| `pos` | string | No | — | Optional Universal Dependencies POS tag (`NOUN`, `VERB`, etc.) for TTS disambiguation. |
| `prominence` | `none | secondary | primary | contrastive` | No | — | Prosodic prominence category. |

Children (1..∞): `<syllable>`, `<phoneme>`, `<event>`.

### 4.7 Syllable: `<syllable>`

| Attribute | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `text` | string | Yes | — | Syllable surface text (e.g., `"li-"`, `"-ight"`). |
| `syllabic` | `single | begin | middle | end` | No | `single` | Multi-syllable word position (adapted from MusicXML). |
| `start-ms` | `nonNegativeInteger` | Yes | — | Syllable start time in ms. |
| `end-ms` | `nonNegativeInteger` | Yes | — | Syllable end time in ms. |
| `stress` | `"0" | "1" | "2"` | No | `"0"` | Lexical stress: `0` unstressed, `1` primary, `2` secondary. |
| `emphasis` | `UnitFloatType` | No | — | Continuous syllable emphasis (`0.0`–`1.0`). |
| `pitch-accent` | `none | H* | L* | L+H* | L*+H | H+!H* | !H* | H-H% | L-L% | L-H% | H-L%` | No | `none` | ToBI pitch accent or boundary tone. |
| `sung` | boolean | No | `false` | `true` when the syllable is sung rather than spoken. |
| `note` | `[A-G](#|b)?[0-8]` | No | — | Scientific pitch notation (e.g., `A4`, `F#3`, `Bb4`). |
| `cents-offset` | decimal | No | — | Fine pitch deviation from `note` in cents. |
| `vibrato-hz` | `NonNegativeDecimalType` | No | — | Vibrato oscillation frequency in Hz (typically `4.5`–`7.0`). |
| `vibrato-cents` | `NonNegativeDecimalType` | No | — | Peak-to-mean vibrato excursion in cents (typically `15`–`60`). |

Children (0..∞): `<phoneme>`, `<event>`. Allowing 0 children supports early-stage prescriptive TTS documents prior to grapheme-to-phoneme (G2P) expansion.

### 4.8 Phoneme: `<phoneme>`

| Attribute | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `ipa` | string | Yes | — | Canonical IPA symbol (or symbol from `<phoneme-set>`). |
| `start-ms` | `nonNegativeInteger` | Yes | — | Phoneme start time in ms. |
| `end-ms` | `nonNegativeInteger` | Yes | — | Phoneme end time in ms. |
| `viseme` | string | No | — | Viseme code belonging to `<viseme-set>`. |
| `weight` | `UnitFloatType` | No | `1.0` | Target articulation strength (`0.0`–`1.0`). |
| `attack-ms` | `nonNegativeInteger` | No | `0` | Anticipatory coarticulation ramp duration in ms before full posture. |
| `release-ms` | `nonNegativeInteger` | No | `0` | Carryover coarticulation decay duration in ms after `end-ms`. |
| `seal` | boolean | No | `false` | When `true`, enforces full lip/labiodental closure for at least 1 animation frame (for `/p/`, `/b/`, `/m/`, `/f/`, `/v/`). |
| `voiced` | boolean | No | — | Whether vocal folds vibrate during this segment. |
| `nasal` | boolean | No | — | Whether velopharyngeal port is open (`/m/`, `/n/`, `/ŋ/`, nasal vowels). |

### 4.9 Non-Speech Events: `<event>`

| Attribute | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `type` | `breath | inhale | exhale | sigh | laugh | gasp | cough | swallow | click | smack | glottal-stop | hum | snort | custom` | Yes | — | Event category. |
| `start-ms` | `nonNegativeInteger` | Yes | — | Start time in ms. |
| `end-ms` | `nonNegativeInteger` | Yes | — | End time in ms. |
| `mouth` | `closed | parted | open | wide | relaxed` | No | `parted` | Physical mouth posture during the event. |
| `intensity` | `UnitFloatType` | No | `0.5` | Acoustic and visual intensity (`0.0`–`1.0`). |
| `audible` | boolean | No | `true` | Whether TTS renderers should synthesize sound for this event. |
| `note` | string | No | — | Optional free-text descriptor (especially for `type="custom"`). |

### 4.10 Pauses: `<pause>`

| Attribute | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `start-ms` | `nonNegativeInteger` | Yes | — | Start time in ms. |
| `end-ms` | `nonNegativeInteger` | Yes | — | End time in ms. |
| `type` | `silence | hesitation | dramatic | musical-rest` | No | `silence` | Semantic reason for the pause. |
| `mouth` | `closed | relaxed | hold` | No | `relaxed` | Mouth behavior: `closed` seals lips, `relaxed` rests neutrally, `hold` maintains the prior posture. |
| `break-index` | `"1" | "2" | "3" | "4"` | No | — | Optional ToBI break strength. |

### 4.11 Continuous Curves: `<curves>`, `<curve>`, and `<keyframe-curve>`

`<curves>` attributes:
- `start-ms` (`nonNegativeInteger`, optional, default `0`): Timestamp of sample index `0` for all dense `<curve>` children in this block.
- `step-ms` (`positiveInteger`, optional): Sampling step in ms; defaults to `<timing curve-step-ms>`.

**Dense fixed-step `<curve>`**:
- Text content is a whitespace-separated list of decimal numbers. Sample `i` corresponds to timestamp `start-ms + i * step-ms`.
- Attributes:
  - `name` (required): `f0 | rms | jaw | breathiness | tension | spectral-tilt | voiced | energy-db | custom`.
  - `unit` (required): `hz | norm | db | semitones | bool | custom`.
  - `custom-name` (string, required when `name="custom"`).
  - `interpolation` (`linear | step | cubic`, optional, default `linear`).
- Convention: For `name="f0" unit="hz"`, `0` denotes an **unvoiced** frame.

**Sparse `<keyframe-curve>`** (ideal for `prescriptive` TTS targets):
- Same attributes as `<curve>`.
- Contains 1..∞ `<kf time-ms="..." value="..."/>` elements sorted in non-decreasing `time-ms` order.

### 4.12 Facial Expressions: `<expressions>` and `<expression>`

`<expression>` attributes:
- `type` (required): `brow-raise | brow-furrow | smile | frown | squint | wide-eyes | head-nod | head-shake | head-tilt | cheek-puff | custom`.
- `start-ms`, `end-ms` (required, `nonNegativeInteger`).
- `intensity` (`UnitFloatType`, optional, default `0.6`).
- `attack-ms` (`nonNegativeInteger`, optional, default `80`).
- `release-ms` (`nonNegativeInteger`, optional, default `120`).
- `custom-name` (string, required when `type="custom"`).

### 4.13 Strict Semantic Invariants

Every conformant VoxtraML 1.0 document MUST satisfy these invariants (enforced by `tools/validate_voxtraml.py`):

1. **Positive durations**: Every timed span (`phrase`, `word`, `syllable`, `phoneme`, `event`, `pause`, `expression`) MUST satisfy `end-ms > start-ms`.
2. **Monotonic non-overlapping siblings**: Within any `<track>`, `<phrase>`, `<word>`, or `<syllable>`, consecutive timed children MUST satisfy `child[i].start-ms >= child[i-1].end-ms`. (Expressions in `<expressions>` MAY overlap, e.g., `brow-raise` + `squint`.)
3. **Parent containment**: Every child span MUST lie inside its parent span: `child.start-ms >= parent.start-ms` and `child.end-ms <= parent.end-ms`.
4. **Speaker referential integrity**: Every `<track speaker="...">` MUST match a declared `<speaker id="...">`.
5. **Curve consistency**: All dense `<curve>` elements within the same `<curves>` block MUST have identical sample counts; normalized curves (`unit="norm"`) MUST stay in `[0.0, 1.0]`; `f0` in `hz` MUST be `>= 0`; `<kf>` elements in a `<keyframe-curve>` MUST be sorted by `time-ms`.
6. **Viseme set membership**: When `<viseme-set name="preston-blair-9"/>` or `"oculus-15"` is declared, every `viseme` attribute on `<phoneme>` MUST belong to that set.

---

## 5. Canonical IPA-to-Viseme Reference Tables

When `<phoneme>` carries canonical `ipa`, tools such as `voxtraml-transform` can deterministically populate or remap the `viseme` attribute using these canonical tables.

### 5.1 IPA → Preston Blair 9 (`preston-blair-9`)

Compatible with Rhubarb Lip Sync and classic 2D cartoon rigs (`A`–`H` plus `X`):

| Viseme | Mouth Shape Description | Canonical IPA Phonemes | Default `seal` |
| :--- | :--- | :--- | :--- |
| **`A`** | Closed lips pressed together | `p`, `b`, `m` | `true` |
| **`B`** | Slightly open, clenched teeth / consonants | `k`, `ɡ`, `s`, `z`, `t`, `d`, `n`, `ŋ`, `ʃ`, `ʒ`, `tʃ`, `dʒ`, `j`, `iː`, `ɪ` (fast) | `false` |
| **`C`** | Medium open, spread lips | `ɛ`, `e`, `eɪ`, `ɪ`, `iː`, `ə`, `h` | `false` |
| **`D`** | Wide open jaw | `a`, `ɑː`, `æ`, `aɪ`, `aʊ`, `ʌ` | `false` |
| **`E`** | Slightly rounded open | `o`, `oʊ`, `ɔː`, `ɔɪ`, `ɜː`, `ɹ`, `ɚ` | `false` |
| **`F`** | Puckered / tightly rounded lips | `uː`, `ʊ`, `w`, `y` | `false` |
| **`G`** | Upper teeth on lower lip | `f`, `v` | `true` |
| **`H`** | Tongue tip visible behind upper teeth | `l`, `θ`, `ð` | `false` |
| **`X`** | Idle / closed-relaxed silence | *(pauses / silence)* | `false` |

### 5.2 IPA → Oculus LipSync 15 (`oculus-15`)

Standard 15-viseme set for 3D engines (Unity, Unreal, Ready Player Me, VRChat):

| Viseme | Description | Canonical IPA Phonemes | Default `seal` |
| :--- | :--- | :--- | :--- |
| **`sil`** | Silence / neutral rest | *(pauses / silence)* | `false` |
| **`PP`** | Bilabial closure | `p`, `b`, `m` | `true` |
| **`FF`** | Labiodental contact | `f`, `v` | `true` |
| **`TH`** | Dental fricative | `θ`, `ð` | `false` |
| **`DD`** | Alveolar stop | `t`, `d` | `false` |
| **`kk`** | Velar stop / glottal | `k`, `ɡ`, `ŋ` | `false` |
| **`CH`** | Postalveolar affricate/fricative | `tʃ`, `dʒ`, `ʃ`, `ʒ` | `false` |
| **`SS`** | Alveolar sibilant | `s`, `z` | `false` |
| **`nn`** | Alveolar nasal / lateral | `n`, `l` | `false` |
| **`RR`** | Rhotic approximant / trill | `ɹ`, `r`, `ɾ`, `ɜː`, `ɚ` | `false` |
| **`aa`** | Open back/central vowel | `a`, `ɑː`, `æ`, `ʌ`, `ə`, `aɪ`, `aʊ`, `h` | `false` |
| **`E`** | Mid-front vowel | `ɛ`, `e`, `eɪ` | `false` |
| **`ih`** | High-front vowel | `iː`, `ɪ`, `j` | `false` |
| **`oh`** | Mid-back rounded vowel | `o`, `oʊ`, `ɔː`, `ɔɪ` | `false` |
| **`ou`** | High-back rounded vowel | `uː`, `ʊ`, `w`, `y` | `false` |

### 5.3 Guidance for ARKit 52 Blendshapes (`arkit-52`)

Because ARKit exposes continuous anatomical blendshapes rather than mutually exclusive visemes, `arkit-52` consumers combine:
- **Phoneme `viseme` / `ipa`** → primary lip-shape blendshape recipe (e.g., `PP` → `mouthClose=1.0, mouthPressLeft/Right=0.6`; `ou` → `mouthFunnel=0.75, mouthPucker=0.65`; `FF` → `mouthRollLower=0.75, mouthUpperUpLeft/Right=0.35`).
- **`jaw` / `rms` curve** → `jawOpen` scaled by syllable `emphasis`.
- **`<expressions>`** → `browInnerUp`, `browDownLeft/Right`, `mouthSmileLeft/Right`, `eyeSquintLeft/Right`, `eyeWideLeft/Right`, and head Euler rotations.

---

## 6. Rendering Semantics

### 6.1 Viseme & Lip-Sync Evaluation Algorithm

To evaluate a `<track>` at animation frame `k` (timestamp `t = k * 1000 / fps`):

1. **Coarticulation envelope**: Each `<phoneme>` contributes an activation weight `w_p(t)` over `[start - attack, end + release]`:
   - Linearly (or cosine-eased) ramps from `0` to `weight` across `[start - attack, start]`, holds `weight` across `[start, end]`, and ramps down to `0` across `[end, end + release]`.
2. **Minimum 1-frame plosive seal enforcement**: If a phoneme has `seal="true"` and its duration `(end - start)` is shorter than one frame `(1000 / fps)`, the evaluator MUST snap the nearest frame center to `seal` full closure (`weight = 1.0`, `jaw = 0.0`) and suppress overlapping vowel weights on that frame. This prevents fast `/p/`, `/b/`, `/m/` closures from vanishing at 24 or 30 fps.
3. **Loudness & emphasis jaw scaling**: When `rms` or `jaw` curves are present, scale open-vowel aperture by `clamp(0.35 + 0.65 * rms(t), 0, 1)` (or directly drive jaw bone from `jaw(t)`), modulated by the enclosing syllable's `emphasis`.
4. **Breaths & pauses**:
   - An `<event type="inhale|breath|gasp" mouth="open|parted"/>` drives a smooth jaw/lip opening proportional to `intensity`.
   - A `<pause mouth="closed"/>` returns to `sil`/`X` with sealed lips; `mouth="relaxed"` returns to neutral idle; `mouth="hold"` freezes the previous viseme weight.
5. **Normalization**: For mutually exclusive 2D rigs, select the highest-weight active viseme (with `seal="true"` taking strict priority). For 3D blendshape rigs, blend active visemes with sum-capped normalization `<= 1.0`.

### 6.2 TTS-to-WAV Rendering Semantics

When a speech or singing synthesizer consumes a `prescriptive` or `hybrid` `.voxtraml` file:

1. **Voice & acoustics**: Select the voice model from `<speaker voice-profile="...">` and calibrate median pitch to `base-f0-hz` (if specified).
2. **Phoneme & duration control**: Feed each `<phoneme ipa="...">` and its exact target duration `(end-ms - start-ms) / tempo-scale` directly into the acoustic model's duration predictor (bypassing ambiguous text-to-phoneme guessing).
3. **Prosody & emphasis**:
   - Map `<phrase delivery="...">` to style embeddings or acoustic conditioning (e.g., `whisper` suppresses voicing and raises breathiness; `urgent` increases articulation tension and speaking rate).
   - Apply `<syllable stress="..." emphasis="..." pitch-accent="..."/>` to local energy and pitch-contour targets.
   - When `<curves>` (`f0`, `rms`, `breathiness`) are present, sample the dense or interpolated `<keyframe-curve>` as explicit acoustic conditioning; `f0 = 0` marks unvoiced segments.
4. **Singing**: When `<syllable sung="true" note="..."/>` is set, convert `note` + `cents-offset` to target Hz (`440 * 2^((midi - 69 + cents/100)/12)`) and superimpose sinusoidal vibrato using `vibrato-hz` and `vibrato-cents` unless an explicit `f0` curve overrides it.
5. **Non-speech events & pauses**: Synthesize audible `<event audible="true"/>` clips (inhales, sighs, laughs) at their exact span and insert sample-accurate silence for `<pause>`.
6. **Multi-track mixing**: Render each `<track>` to its own mono buffer, apply `gain-db`, and sum to the final master WAV (or export per-speaker stems).

---

## 7. Conformance Levels

Producers declare their target level via `<voxtraml conformance="1|2|3">`. Higher levels are strict supersets of lower levels.

| Level | Name | Required Capabilities | Typical Producers / Consumers |
| :--- | :--- | :--- | :--- |
| **Level 1** | **Core Timeline** | `<head>`, `<speakers>`, `<track>`, `<phrase>`, `<phoneme>` (IPA + optional viseme), `<pause>`. | Lightweight aligners, basic 2D cartoon lip-sync. |
| **Level 2** | **Prosodic & Expressive** | Level 1 + `<word>`, `<syllable>` (`stress`, `emphasis`, `syllabic`, `pitch-accent`), `<event>`, `seal`, `attack-ms`/`release-ms`, `<viseme-set>`. | TTS frontends, audiobooks, dubbing tools, game dialogue. |
| **Level 3** | **Full Performance** | Level 2 + `<curves>` (dense `<curve>` and/or sparse `<keyframe-curve>`), multi-speaker `<track>`s, singing attributes (`sung`, `note`, `vibrato-*`), and `<expressions>`. | Neural TTS/singing renderers, 3D ARKit/Oculus rigs, vocal analysis suites. |
