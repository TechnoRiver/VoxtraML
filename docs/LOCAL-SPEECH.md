# On-device English speech

Unzip the complete folder, open START.html in a desktop browser, and leave **Neural · offline** selected. Choose Heart, Bella, Nicole, Sarah, Michael, Adam, Fenrir or Puck, type an English sentence, and click **Synthesize & Play**. If autoplay is blocked, press Play. Voice processing happens in a local worker. This mode uses no web service, API key, installer or first-run download. Keep the webapps folder together. Opening an HTML preview inside an archive viewer will prevent the model from loading.

The first synthesis initializes a quantized Kokoro model. It stays in memory until you close or reload the page. Start with a short sentence. Generation can take several times the duration of the speech on slower CPUs. The **Stop generation** button cancels synthesis. If pressed during initial loading, the current load completes before cancellation. Browser Voice Preview remains available on machines with insufficient memory or blocked WebAssembly.

## Performance

CPU is the default. The WebGPU setting is experimental. It tries a separate ONNX Runtime Web execution provider and supports CPU fallback for incompatible operators. If inference fails, times out or produces invalid samples, Studio retries on the CPU. For a new device, use **Compare CPU and WebGPU**. The test warms up each available backend and times two uncached runs of the same short phrase. Auto uses the faster valid result in this tab. The display reports seconds of speech per second of generation. Different input lengths may change the result. An untested Auto selection can try a hardware adapter first. Voice previews bypass synthesis.

The speed test covers speech synthesis. English timing from recordings uses a separate CPU worker. The renderer uses WebGL. The WebGPU graph uses alternate graph metadata and operators around the shared weights. The CPU and GPU scripts share the same voice data and duration interface.

## Controls and outputs

- Choose the local speaker on the Studio tab. The Advanced speaking rate slider adjusts model speed. The number is a relative target. The server voice selector belongs to the optional Python backend.
- The generated WAV is 24 kHz mono PCM16. The VoxtraML download contains the same audio plus alignment and animation curves. Drag the XML back into this Studio with the automatic reconstruction setting for immediate replay.
- Rerun synthesis after changing text. Editing phonemes in an XML document with embedded audio changes the animation, while the saved waveform remains fixed.
- In examples/neural, Heart says “Baby, pop a bubble. How are you today?” Michael reads the Studio welcome text. Open the WAVs directly or drop the matching XML files into Studio.
- The words and phone durations come from a dictionary and the model's predicted timing. They are estimates. Homographs, names and uncommon words may need pronunciation changes. Word emphasis and delivery affect expressive metadata and animation. The neural engine does not implement every VoxtraML pitch, delivery or singing control. The pitch curve is a prosody estimate. RMS is measured from the synthesized waveform.
- The existing Python neural/WORLD engine remains selectable. Only use it if you want that separate workflow.

## Implementation and interoperability

Studio uses local scripts to load binary blocks without file-URL fetches. The pieces keep each file below 26 MB. The CPU worker uses single-threaded ONNX Runtime Web with WASM SIMD. The ONNX graph exposes the existing duration vector /encoder/Gather_output_0 as an additional int64 output. The original voice weights are unchanged. Token spans are converted into audio times and grouped into phonemes, syllables, words and phrases before regenerating the animation curves. Extra boundary silence is trimmed with a margin. Long input splits at word boundaries.

This build uses the VoxtraML 1.0 custom reconstruction option. The payload is a base64-encoded canonical RIFF WAV with a 44-byte header. Each 0.5 ms frame represents 12 mono samples at 24 kHz. The source-audio codec is wav-pcm16. The three supplied web tools include the decoder. The bundled Python renderer can read single-track exports. Other players need this custom decoder. For interoperability with other software, also save the WAV. The XSD remains unchanged.

## Verification

Tested from a file URL in headless Chromium 133 with network disabled. The two reference voices produced non-silent WAVs with the WebGL avatar loaded. The two reference XML exports passed schema and semantic validation. Studio replay of each embedded WAV reproduced the downloaded audio bytes. No macOS Safari or mobile-device tests were run.

Run node tools/test_motion.js and node tools/test_audio.js for the original motion and audio suites. Run python3 tools/test_local.py to verify the embedded audio examples. The Python test does not run the neural model.

## Included components

- [Kokoro-82M-v1.0-ONNX](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX), quantized model, tokenizer vocabulary and af_heart, af_bella, af_nicole, af_sarah, am_michael, am_adam, am_fenrir and am_puck voice data. Apache 2.0. The local graph adds the duration output described above.
- [ONNX Runtime Web 1.22.0](https://github.com/microsoft/onnxruntime/tree/v1.22.0), MIT. The bundled module uses the in-memory WASM binary and a literal filename in place of resolving a relative path against a blob URL.
- [CMU Pronouncing Dictionary](https://github.com/cmusphinx/cmudict), from Python cmudict 1.1.3. Converted to IPA with first pronunciations and local overrides.
- See webapps/neural/licenses for licenses and notices. Existing avatar licensing is unchanged.
