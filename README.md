# VoxtraML Studio • Offline Neural Edition

**VoxtraML Studio** is a text-to-speech and 3D talking-head web app. Enter any text, click **Synthesize & Play**, and the 3D human head speaks out loud with lips, jaw, and facial expressions synchronized to the synthesized speech.

**Start here** — Extract the whole ZIP and double-click START.html. Choose Heart or Michael and click Synthesize & Play. The default engine runs offline in your browser. No Python setup is needed for this mode.# VoxtraML Studio • Offline Neural Edition

**About** — This app is built on top of the **VoxtraML 1.0** specification (`https://voxtraml.org/ns/1.0`), an open, XSD-validated XML standard for vocal performance, prosody, text-to-speech, and facial lip-sync markup. A single `.voxtraml` document captures millisecond-timed phrases, words, syllables, and IPA phonemes alongside ToBI prosody, emphasis, pauses, time-dependent articulatory gestures (viseme posture families with onset/apex/release dynamics and coarticulation), continuous facial animation curves (`jali:*`, `facs:AU*`, and `arkit:*`), and optional embedded acoustic reconstruction frames (`world-mgc-bap-v1`) for deterministic offline playback. Designed for descriptive, prescriptive, and hybrid workflows—and backed by a formal W3C XSD 1.0 schema, reference validator, and Unix-composable CLI tools—VoxtraML keeps synthesized speech and 3D facial animation portable, inspectable, and tightly synchronized from a single source file.

See [local speech and playback](docs/LOCAL-SPEECH.md) for the two neural examples, tests, licenses, and compatibility notes. The Python launcher below is optional.

# VoxtraML 1.0 Studio & TTS Tools
 
**Articulation update** — Open webapps/voxtraml-studio.html and choose a speech example. Start with Conversational for connected speech or Seal for close-up lip timing. See [rendering rules, tests and limitations](docs/ARTICULATION.md) and [original versus revised poses](docs/poses.png).


Generate, reconstruct, validate, and render **natural American English** VoxtraML 1.0 (`.voxtraml`) documents with ToBI prosody, contrastive `*emphasis*`, **ARKit 52 blendshape curves** (23 explicit `arkit:*` curves), and embedded **WORLD acoustic reconstruction** (`<reconstruction><acoustic-frames codec="world-mgc-bap-v1">`).

## Optional Python server (macOS — Apple Silicon M1/M2/M3/M4 & Intel)

1. Unzip this archive and double-click **`VoxtraML Studio.app`** (or **`start_studio.command`**) in Finder.
   - **`VoxtraML Studio.app`** is a background launcher: it starts `voxtraml_studio.py` detached (log: `/tmp/voxtraml_studio.log`) if `http://127.0.0.1:8765/api/health` is not already responding, waits up to ~12 s, then opens `http://127.0.0.1:8765/voxtraml-studio.html`. Launching it registers the `voxtraml-studio://` URL scheme, so the **Start Studio Engine** button inside the webapp can wake the engine later. If the Python dependencies are not installed yet, it opens `start_studio.command` in Terminal to install them. If macOS Gatekeeper blocks the downloaded app, right-click it and choose **Open** once. If the executable bit was lost, run `chmod +x "VoxtraML Studio.app/Contents/MacOS/VoxtraMLStudio" start_studio.command`.
   - Alternatively double-click **`start_studio.command`** (or run `./start_studio.command` in Terminal).
   - First run creates a local `.venv`, installs the Python dependencies from `requirements.txt`, starts the local Studio Engine on `http://127.0.0.1:8765`, and opens the unified **`voxtraml-studio.html`** (3D VoxtraML Studio) in your browser.
   - Note: `ffmpeg` is used by `edge-tts` for American English neural voices (`brew install ffmpeg` if not already installed).
2. In **`text-to-voxtraml.html`**:
   - Confirm the green badge **Studio Engine Online (Neural en-US + WORLD)**.
   - Enter any English text (wrap words in `*asterisks*` for contrastive emphasis), pick an American English voice (`en-US-AndrewNeural`, `en-US-GuyNeural`, `en-US-AriaNeural`, `en-US-AvaNeural`, `en-US-BrianNeural`, `en-US-EmmaNeural`), and click **Generate VoxtraML**.
   - Click **Synthesize & Play Audio** to hear the natural WORLD-reconstructed speech live-synced with the ARKit 52 facial rig, or click **Download .voxtraml** and drop it into **`voxtraml-to-wav.html`** for identical natural playback offline.

## Unified 3D VoxtraML Studio (`webapps/voxtraml-studio.html`)

![Screenshot of VoxtraML Studio with the 3D talking head and viseme readout](images/ttsapp.png)

Screenshot of VoxtraML Studio: offline neural speech driving the 3D head, with the live viseme readout.

- Combines `text-to-voxtraml.html` and `voxtraml-to-wav.html` into one app (the legacy apps remain available).
- Served by default at `http://127.0.0.1:8765/` (also `/voxtraml-studio.html`); also works from `file://`, with Three.js r149 bundled locally at `webapps/vendor/three.min.js`.
- Main **Studio** tab: 3D facial performance stage (drag to rotate, scroll to zoom, double-click to reset), audio transport, a text box, the **Synthesis Engine** selector and **Synthesize & Play**.
- **Advanced Options** tab holds voice, prosody, JALI style, facial curves, audio engine, camera presets, samples and file upload/download.
- Collapsed inspector sections: **VoxtraML 1.0 XML** (editable, with Render Edited XML & Play), **JALI Speech-Space & FACS Action Units**, and **Audio Waveform, F0 Pitch & RMS Curves + Phoneme Timeline**.
- The 3D head is driven by the 11 `jali:*` curves and 19 `facs:AU*` Action Units, with ARKit 52 fallback for older documents.
- **Realistic 3D head:** a bundled, anatomically realistic human head GLB (Avaturn avatar distributed with the MIT-licensed TalkingHead project) with 72 ARKit/Oculus morph targets, rendered with multi-map PBR: albedo, micro-pore/lip-striation normal map, roughness map (glossier lips/T-zone), AO/cavity map, skin sheen and clearcoat eyes, under studio image-based lighting (PMREM `RoomEnvironment`) with ACES filmic tone mapping. The JALI + FACS rig drives `jawOpen`, `mouthPucker/Funnel/Stretch/Press/Roll*`, `mouthUpperUp*`, `mouthLowerDown*`, `mouthSmile*`, brow and cheek/eye Action Units, plus natural blinking, saccades and prosodic head motion. Model data is embedded as base64 in `webapps/assets/head_model.js`, so it loads over both `http://` and `file://`. **License note:** Avaturn models are free for non-commercial use; for commercial use check Avaturn's terms or swap the model.
- **Start Studio Engine button:** when the Studio Engine is offline, a **Start Studio Engine** button appears beside the `Studio Offline` badge (and in a helper bar). It opens `voxtraml-studio://start` through a hidden iframe (the page stays put) and polls `/api/health` every 600 ms for up to 10 s, switching to `Studio Online: Neural en-US + WORLD` as soon as the engine responds. If it is still offline, a tip offers **Copy Terminal Command** (`python3 voxtraml_studio.py`) and notes that double-clicking `VoxtraML Studio.app` once enables one-click browser launch on macOS. Browsers cannot launch local programs without such a registered URL handler.
- **Advanced Options** also has a **3D Rendering Quality** toggle (Multi-Map PBR + Studio IBL vs Basic Lighting) and a wireframe view.

## Offline Mode (No Local Server)
- Opening `webapps/text-to-voxtraml.html` directly from `file://` without the Studio server automatically runs in **Offline Prosody Mode**:
  - Upgraded Iteration 4 American English text normalizer, ToBI phrasing, `*emphasis*`, inline `<break>`, and 23 explicit `arkit:*` curves (strictly XSD-valid).
  - Includes **Browser Voice Preview** (`speechSynthesis`).
- Opening `webapps/voxtraml-to-wav.html` directly from `file://` reconstructs any `.voxtraml` file containing `<reconstruction>` frames **100% offline** using its built-in pure-JS WORLD vocoder + ARKit 52 rig.
- Ready-to-test natural samples generated from `text-to-voxtraml.html` are in `examples/natural_from_webapp/`.

## CLI Tools (Unix Composable)
- `voxtraml_studio.py` — Local Studio HTTP server (`GET /api/health`, `POST /api/text-to-voxtraml`, `POST /api/wav-to-voxtraml`, CORS-enabled).
- `voxtraml_tts.py` — English text -> Iteration 4 American English prosody `.voxtraml`.
- `voxtraml_render.py` — `.voxtraml` -> 24 kHz mono WAV (`--backend auto|reconstruct|neural|espeak|formant`).
- `voxtraml_reconstruct.py` — WAV -> reconstructable ARKit-52 `.voxtraml` with WORLD acoustic frames.
- `tools/validate_voxtraml.py` — Reference XSD + semantic validator against `schema/voxtraml-1.0.xsd`.
