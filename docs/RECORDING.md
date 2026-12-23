# From recorded speech to video

## For an MP3 with music

1. Open START.html after extracting the whole package. In **Synthesize from Audio File**, choose the recording. Set start and duration in seconds.
2. Select **English speech** and click **Synthesize from Audio & Play**. The analysis runs locally. Longer selections can take several minutes. Keep the tab open.
3. Inspect consonants with **Lip close-up**. Use **Review detected words** to copy the rough recognition result into the transcript box. Edit only the words in the selected passage. Spell numbers out. Preview again to apply corrections. Word times for the last selection are cached. Return to the normal view before recording.
4. Adjust **Visual lead** if needed. A positive value moves the lips earlier relative to sound. Try increments of 10–20 ms. Start at zero.
5. Choose **Record from Audio** or **Record current performance** after preview. To share the editable animation, choose **Save VoxtraML with audio**. Open the saved project by dropping it on the Studio page.

English mode converts the analysis signal to 16 kHz mono. Wav2Vec2 processes overlapping windows and returns timed letters. Studio aligns a supplied transcript to these letters, looks up pronunciations and estimates phone boundaries from letter timing, duration priors and measured energy. Pauses between recognized words let the mouth settle even when music continues. The rig blends five points in time, anticipates rounded lips and keeps a separate closure rule for p, b and m. Energy and pitch are measured every 10 ms.

Recognition and phone timings are estimates. Lyrics, noise, unfamiliar names, overlapping speakers and changing accents can produce errors. The avatar follows one combined track. There is no speaker separation or assignment to multiple characters. When no English words are detected, the face rests. For a large transcript mismatch or an overly long alignment, the transcript uses estimated acoustic timing. **Fast acoustic** skips recognition and uses energy, pitch and spectral features. This can also animate other languages, with less accurate consonants. The dictionary and transcript controls are English.

## Render and record

**Skin** reuses the head’s baked occlusion, roughness and normal maps. A fragment shader softens the light transition and adds a warm tint at backlit edges. This is an approximation of subsurface scattering. It adds no blur pass or thickness texture. Multi-map PBR and Basic remain available. The existing avatar, hair geometry and license terms are unchanged.

Frame export draws the 3D model for every output timestamp. It samples the curves at fractional positions and keys head motion, blinks and gaze to media time. It does not blend captured images. The browser can take longer than playback. The encoder throttles its queue and checks timestamps and output frame count before saving. Stop discards incomplete output. The expected count is the audio duration in seconds times fps, rounded up. WebM timestamps have millisecond precision. Opus may add small codec padding.

| Setting | Use |
|---|---|
| 24 fps | Fewer render steps |
| 30 fps | Default for ordinary narration |
| 60 fps | More samples during fast consonants and camera close-ups |
| 360p / 720p / 1080p | Short side of the output, landscape or portrait |
| Live | Browser MediaRecorder fallback. Uses real time and can skip frames |

Frame mode requires WebCodecs, VP8 or VP9, and Opus. It produces **WebM**. Choose Live if your browser cannot encode this combination. The app keeps the finished video in memory. Try a shorter passage or smaller frame size if a long job runs out of memory. Keep the tab active. A background tab may run slowly. The download link stays on the page if the automatic download is blocked.

Direct frame export from a stereo file retains the first two channels, processed at 48 kHz. Studio playback, the saved WAV and the embedded VoxtraML track use 24 kHz mono. Reopened projects therefore export mono. The existing VoxtraML 1.0 custom WAV codec is unchanged. Long base64 payloads contain XML comment separators to keep individual text blocks within parser limits. Read the element’s full text content.

## Developer checks

Run the following from the extracted folder. These tools are optional for playback.

```sh
node tools/test_motion.js
node tools/test_audio.js
node tools/test_alignment.js
python3 tools/test_local.py
python3 tools/test_voices.py
python3 tools/test_recording.py --neural
```

The browser test needs Python Playwright, Chromium and ffprobe. Set CHROMIUM to the executable path if required. With no flag it tests the fast analyzer. Add --project followed by a path to an embedded audio project to check loading and cancellation. The alignment test accepts an optional Studio audio project as its argument to sample the rig at 60 fps and check bilabials.

## Bundled components

- [Xenova Wav2Vec2 base 960h](https://huggingface.co/Xenova/wav2vec2-base-960h), a quantized ONNX conversion of [Facebook Wav2Vec2](https://huggingface.co/facebook/wav2vec2-base-960h). The graph is packaged as six local base64 scripts. See webapps/neural/licenses/LICENSE-2.0.txt.
- [webm-muxer 5.1.4](https://github.com/Vanilagy/webm-muxer) by Vanilagy. MIT license in webapps/vendor/webm-muxer-LICENSE.txt.
- See LOCAL-SPEECH.md for Kokoro, ONNX Runtime Web, the pronunciation dictionary and accompanying notices.
