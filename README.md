# VoxtraML 1.0

**An open, vendor-neutral XML intermediate representation (IR) for spoken and sung vocal performance, TTS synthesis planning, acoustic alignment, and 2D/3D viseme lip-sync rigging.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Spec Version](https://img.shields.io/badge/VoxtraML-1.0-brightgreen.svg)](SPECIFICATION.md)
[![Schema](https://img.shields.io/badge/Schema-W3C%20XSD%201.0-orange.svg)](schema/voxtraml-1.0.xsd)

---

## Why VoxtraML?

Today, text-to-speech (TTS) engines, singing synthesizers, forced aligners, and facial animation tools speak incompatible formats. SSML lacks millisecond timelines and continuous pitch/loudness curves; MusicXML is bound to musical beats rather than audio milliseconds; Praat TextGrids and Rhubarb JSON drop hierarchy, prosody, or singing data.

**VoxtraML 1.0** (`.voxtraml`) sits in the middle as a **bidirectional intermediate target**:
- **`prescriptive` mode**: TTS apps and script tools compile text into editable `.voxtraml` timelines (syllables, IPA, stress, breaths, F0/RMS keyframes) that can be refined *before* rendering WAV speech or driving animation rigs.
- **`descriptive` mode**: Speech aligners and singing vocal-stem analyzers capture every spoken or sung syllable, pause, breath, plosive lip seal, and 10 ms acoustic curve from audio.
- **`hybrid` mode**: Combine real acoustic capture with targeted edits prior to re-synthesis or rigging.

```mermaid
flowchart LR
  subgraph Producers
    P1[Text / Screenplay / TTS Apps]
    P2[Speech Audio Forced Aligners]
    P3[Singing Vocal Stem Analyzers]
    P4[Manual & AI Performance Editors]
  end

  IR[(VoxtraML 1.0\n.voxtraml\nDescriptive · Prescriptive · Hybrid)]

  subgraph Consumers
    C1[WAV Speech & Singing Renderers]
    C2[2D/3D Viseme & Facial Rigs\nPreston Blair · Oculus · ARKit]
    C3[Dubbing & Localization Tools]
    C4[Subtitles · Karaoke · Accessibility]
  end

  P1 --> IR
  P2 --> IR
  P3 --> IR
  P4 <--> IR
  IR --> C1
  IR --> C2
  IR --> C3
  IR --> C4
```

---

## Minimal Snippet

```xml
<?xml version="1.0" encoding="UTF-8"?>
<voxtraml version="1.0" mode="descriptive" conformance="3" lang="en-US"
          xmlns="https://voxtraml.org/ns/1.0">
  <head>
    <title>Story Excerpt</title>
    <audio src="story.wav" duration-ms="2680" sample-rate="48000"/>
    <timing fps="30" curve-step-ms="10"/>
    <phoneme-set name="ipa"/>
    <viseme-set name="oculus-15"/>
  </head>

  <speakers>
    <speaker id="partridge" name="Partridge" role="character" base-f0-hz="315.0"/>
  </speakers>

  <track speaker="partridge">
    <event type="inhale" start-ms="1200" end-ms="1420" mouth="open" intensity="0.52"/>
    <phrase id="p1" start-ms="1420" end-ms="1980" delivery="urgent" break-after="4">
      <word text="Spare" start-ms="1420" end-ms="1980" emphasis="0.88">
        <syllable text="Spare" start-ms="1420" end-ms="1980" stress="1" emphasis="0.88" pitch-accent="L+H*">
          <phoneme ipa="s" start-ms="1420" end-ms="1530" viseme="SS" weight="0.85"/>
          <phoneme ipa="p" start-ms="1530" end-ms="1610" viseme="PP" weight="1.00" seal="true"/>
          <phoneme ipa="ɛ" start-ms="1610" end-ms="1860" viseme="E"  weight="0.92" attack-ms="25" release-ms="40"/>
          <phoneme ipa="ɹ" start-ms="1860" end-ms="1980" viseme="RR" weight="0.72"/>
        </syllable>
      </word>
    </phrase>
  </track>
</voxtraml>
```

---

## Repository Structure

| Path | Description |
| :--- | :--- |
| [`SPECIFICATION.md`](SPECIFICATION.md) | Complete formal **VoxtraML 1.0** specification: rationale, use cases, element/attribute reference, IPA→viseme tables, rendering semantics, and conformance levels. |
| [`docs/UNIX_CLI_AND_AI_TOOLING.md`](docs/UNIX_CLI_AND_AI_TOOLING.md) | Unix CLI composability contract, standard `voxtraml-*` tool suite spec, pipe recipes, and AI-agent implementation guide. |
| [`schema/voxtraml-1.0.xsd`](schema/voxtraml-1.0.xsd) | Strict W3C XSD 1.0 schema for `https://voxtraml.org/ns/1.0`. |
| [`tools/validate_voxtraml.py`](tools/validate_voxtraml.py) | Reference Python CLI validator (`voxtraml-validate`) checking XML, XSD, and semantic/timing invariants. |
| [`examples/01_storytelling_multi_speaker.voxtraml`](examples/01_storytelling_multi_speaker.voxtraml) | Multi-speaker storytelling example (narrator + character, inhales, whispers, plosive seals, 10 ms curves, expressions). |
| [`examples/02_singing_vocal_stem.voxtraml`](examples/02_singing_vocal_stem.voxtraml) | Isolated singing vocal stem (sustained vowels, MusicXML-style syllabic splits, musical notes, vibrato, F0 curve). |
| [`examples/03_tts_prescriptive_target.voxtraml`](examples/03_tts_prescriptive_target.voxtraml) | Prescriptive TTS intermediate file (voice profile, emphasis, Preston Blair visemes, sparse prosody keyframes). |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Guidelines for proposing schema or tooling updates. |
| [`LICENSE`](LICENSE) | MIT License. |

---

## Quickstart: Validate Examples

Requires Python 3.8+ (install `lxml` or `xmllint` for full XSD 1.0 validation; semantic checks run with the Python standard library alone):

```bash
# Validate all included examples
python3 tools/validate_voxtraml.py examples/*.voxtraml

# Validate from stdin in a Unix pipeline
cat examples/01_storytelling_multi_speaker.voxtraml | python3 tools/validate_voxtraml.py -

# Emit machine-readable JSON diagnostics
python3 tools/validate_voxtraml.py --json examples/03_tts_prescriptive_target.voxtraml
```

---

## License

VoxtraML 1.0 is released under the [MIT License](LICENSE).
