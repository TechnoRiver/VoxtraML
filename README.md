# VoxtraML 1.0

**An open, vendor-neutral XML intermediate representation (IR) for spoken and sung vocal performance, TTS synthesis planning, acoustic alignment, and 2D/3D viseme lip-sync rigging.**

---

**VoxtraML** is a phonetic markup format designed to streamline the development of speech and audio applications, including speech-to-text, transcription, captioning, and lip-sync rendering. It also supports optional viseme data to facilitate accurate facial animation.

#### Tools that produce VoxtraML
* **Audio Analysis:** Tools can analyze existing audio files and output structured phonetic data in the VoxtraML format.
* **Text-to-Speech (TTS):** TTS engines can convert raw text into VoxtraML for downstream processing and rendering by other applications.

#### Tools that consume VoxtraML
* **Audio Synthesis:** Rendering engines can convert VoxtraML files directly into standard audio formats (such as WAV).
* **Animation & Captioning:** Applications can leverage the format's precise syllable-level timing to drive lip-sync animations or generate accurately timed captions.


[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Spec Version](https://img.shields.io/badge/VoxtraML-1.0-brightgreen.svg)](SPECIFICATION.md)
[![Schema](https://img.shields.io/badge/Schema-W3C%20XSD%201.0-orange.svg)](schema/voxtraml-1.0.xsd)

---

## Hear sample TTS output

Press play to hear sample text-to-speech results. Each clip is the WAV rendered from a `.voxtraml` file in [`examples/`](examples/).

**Conversational** — corner bakery story. [`examples/natural_from_webapp/01_conversational.voxtraml`](examples/natural_from_webapp/01_conversational.voxtraml) · [WAV](examples/natural_from_webapp/01_conversational.wav)

> So yesterday afternoon I walked down to the corner bakery, hoping they still had those warm cinnamon rolls.

https://github.com/user-attachments/assets/b6d31e7d-7be3-4bc8-a64e-ef5681704dd1

**Contrastive emphasis.** [`examples/natural_from_webapp/02_contrastive.voxtraml`](examples/natural_from_webapp/02_contrastive.voxtraml) · [WAV](examples/natural_from_webapp/02_contrastive.wav)

> I didn't say he took the keys. I said she grabbed the blue jacket, not the red one.

https://github.com/user-attachments/assets/bfac99f5-af2e-4fdf-a352-1cb2e6247d53

**Questions.** [`examples/natural_from_webapp/03_questions.voxtraml`](examples/natural_from_webapp/03_questions.voxtraml) · [WAV](examples/natural_from_webapp/03_questions.wav)

> Did you actually finish the report before midnight? Where did you put the backup drive? You checked the second drawer, didn't you?

https://github.com/user-attachments/assets/06521066-45ee-45bb-8c54-5d111ead2407

**Story — The Lighthouse Keeper.** [`examples/story_sample.voxtraml`](examples/story_sample.voxtraml) · [WAV](examples/story_sample.wav)

> The lighthouse keeper paused at the top of the spiral stairs, listening to the wind howl across the bay.

https://github.com/user-attachments/assets/ddf58b9c-2ba9-4d6f-b9b0-a5f2bebef209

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

## Workable webapps

Two browser apps in [`webapps/`](webapps/) are built around the VoxtraML 1.0 format. They author and play `.voxtraml` documents: ToBI prosody, contrastive `*emphasis*`, ARKit 52 blendshape curves, and optional WORLD acoustic reconstruction (`<reconstruction><acoustic-frames codec="world-mgc-bap-v1">`).

![Screenshot of the sample application for Text to Speech with viseme rendering](images/ttsapp.png)

Screenshot of the sample application for Text to Speech with viseme rendering.

| App | What you can do with it |
| :--- | :--- |
| [`webapps/text-to-voxtraml.html`](webapps/text-to-voxtraml.html) | Type English, mark contrastive emphasis with `*asterisks*`, and generate a `.voxtraml` file. With the Studio engine running, it uses an American English neural voice and embeds WORLD frames so the file plays back as natural speech, live-synced to an ARKit 52 face. Opened directly as a local file, it runs in Offline Prosody Mode and can preview with the browser voice. |
| [`webapps/voxtraml-to-wav.html`](webapps/voxtraml-to-wav.html) | Drop in a `.voxtraml` file. When the file contains reconstruction frames, a built-in pure-JS WORLD vocoder plays the speech offline and drives the ARKit 52 rig in time with the audio. |

### Start the Studio engine

On macOS, double-click `start_studio.command` or run:

```bash
./start_studio.command
```

The first run creates a `.venv`, installs [`requirements.txt`](requirements.txt), starts the engine at `http://127.0.0.1:8765`, and opens the text-to-VoxtraML webapp. Confirm the badge **Studio Engine Online (Neural en-US + WORLD)**. Neural voices include `en-US-AndrewNeural`, `en-US-GuyNeural`, `en-US-AriaNeural`, `en-US-AvaNeural`, `en-US-BrianNeural`, and `en-US-EmmaNeural`.

You can also start the server yourself and open `webapps/text-to-voxtraml.html`:

```bash
python3 voxtraml_studio.py
```

### Studio CLI

These tools read and write the same format the webapps use:

| Command | Role |
| :--- | :--- |
| [`voxtraml_studio.py`](voxtraml_studio.py) | Local Studio HTTP server (`GET /api/health`, `POST /api/text-to-voxtraml`, `POST /api/wav-to-voxtraml`). |
| [`voxtraml_tts.py`](voxtraml_tts.py) | English text to an American English prosody `.voxtraml` file. |
| [`voxtraml_render.py`](voxtraml_render.py) | `.voxtraml` to 24 kHz mono WAV (`--backend auto\|reconstruct\|neural\|espeak\|formant`). |
| [`voxtraml_reconstruct.py`](voxtraml_reconstruct.py) | WAV to a reconstructable ARKit-52 `.voxtraml` with WORLD acoustic frames. |

Playable renders of the webapp samples are in [Hear sample TTS output](#hear-sample-tts-output). The matching documents are in [`examples/natural_from_webapp/`](examples/natural_from_webapp/), [`examples/default_natural_welcome.voxtraml`](examples/default_natural_welcome.voxtraml), and [`examples/story_sample.voxtraml`](examples/story_sample.voxtraml).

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
| [`schema/voxtraml-1.0.xsd`](schema/voxtraml-1.0.xsd) | Strict W3C XSD 1.0 schema for `https://voxtraml.org/ns/1.0`, including the voice-profile, break, and WORLD reconstruction extensions used by the Studio. |
| [`tools/validate_voxtraml.py`](tools/validate_voxtraml.py) | Reference Python CLI validator (`voxtraml-validate`) checking XML, XSD, and semantic/timing invariants. |
| [`webapps/text-to-voxtraml.html`](webapps/text-to-voxtraml.html) | Workable webapp that compiles English text into a `.voxtraml` document and can synthesize it through the Studio engine. |
| [`webapps/voxtraml-to-wav.html`](webapps/voxtraml-to-wav.html) | Workable webapp that plays `.voxtraml` reconstruction frames offline and drives an ARKit 52 rig. |
| [`images/ttsapp.png`](images/ttsapp.png) | Screenshot of the sample application for Text to Speech with viseme rendering. |
| [`start_studio.command`](start_studio.command) | macOS launcher for the local Studio engine and the text-to-VoxtraML webapp. |
| [`requirements.txt`](requirements.txt) | Python dependencies for the Studio engine. |
| [`voxtraml_studio.py`](voxtraml_studio.py), [`voxtraml_tts.py`](voxtraml_tts.py), [`voxtraml_render.py`](voxtraml_render.py), [`voxtraml_reconstruct.py`](voxtraml_reconstruct.py) | Studio server and Unix-composable TTS, render, and reconstruct CLIs. |
| [`examples/01_storytelling_multi_speaker.voxtraml`](examples/01_storytelling_multi_speaker.voxtraml) | Multi-speaker storytelling example (narrator + character, inhales, whispers, plosive seals, 10 ms curves, expressions). |
| [`examples/02_singing_vocal_stem.voxtraml`](examples/02_singing_vocal_stem.voxtraml) | Isolated singing vocal stem (sustained vowels, MusicXML-style syllabic splits, musical notes, vibrato, F0 curve). |
| [`examples/03_tts_prescriptive_target.voxtraml`](examples/03_tts_prescriptive_target.voxtraml) | Prescriptive TTS intermediate file (voice profile, emphasis, Preston Blair visemes, sparse prosody keyframes). |
| [`examples/natural_from_webapp/`](examples/natural_from_webapp/) | Natural-speech `.voxtraml` samples and WAV renders from the text webapp (conversational, contrastive emphasis, questions). |
| [`examples/story_sample.voxtraml`](examples/story_sample.voxtraml), [`examples/story_sample.wav`](examples/story_sample.wav) | The Lighthouse Keeper story, with its rendered WAV. |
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
