# Studio articulation profile for VoxtraML 1.0

This is a renderer proposal for the bundled head. Existing XML, namespace, viseme inventories, and XSD remain compatible. A viseme identifies a family of postures. The IPA, duration, and adjacent phones determine the motion within that family.

## Listening and viewing

Open webapps/voxtraml-studio.html with the assets and vendor folders in place. Select **Choose a speech example** and try **Conversational** first with the default audio setting. Select **Lip close-up** to inspect the release of each consonant. Positive **Visual lead** advances the mouth relative to audio. A negative value delays it. This is a local viewing adjustment and leaves the XML and WAV untouched.

| Example | Listen and look for |
|---|---|
| Conversational, Contrastive, Questions | Existing WORLD speech with connected words, emphasis and pauses |
| Seal | Both lips meet on B and P, then open into the vowel |
| Contact | Upper teeth approach the lower lip on F and V |
| Glide | Changing aperture in my, boy, how and go |
| Contrast | Spread EE followed by rounded OO |
| Hiss | Rounded SH versus narrower S at a quicker pace |

The five short examples use synthetic formant audio. For natural voice evaluation use the WORLD tracks. The bundled WAV drills are standalone listening copies. Studio synthesizes from XML when loading a drill.

## Rendering contract

1. Use milliseconds on the media timeline. With a phoneme list, sample targets at -22, 0 and +32 ms relative to the adjusted time. Jaw weights are 0.22, 0.42 and 0.36. Lip weights are 0.15, 0.67 and 0.18. The central target takes precedence during closure. Gaze, blink and facial expression have their own dynamics.
2. Prefer recognized IPA. Remove stress and tie marks for lookup. For unknown IPA use the document inventory. Oculus ih, oh and ou resolve to the rig's reduced I, O and U shapes. Preston Blair A through H map to PP, DD, E, aa, O, U, FF and nn when IPA is unavailable or unrecognized. X maps to rest. Explicit seal and bilabial contact override opening.
3. Apply word emphasis and phoneme weight to pose amplitude. A neutral weight is 0.85. Closure remains protected. Positive attack and release values can extend the default overlap windows up to 150 and 100 ms respectively.
4. Transition between targets using a half cosine from 22% to 87% of the phone. The pairs are aɪ → aa/ih, aʊ → aa/U, ɔɪ → O/ih, eɪ → E/ih, oʊ → O/U, əʊ → uh/U, ɪə → ih/uh, ɛə → E/uh and ʊə → U/uh. These labels are internal targets. Keep a single timed phoneme in XML.
5. For p and b reserve the last 44% of the interval, capped at 42 ms, for release. This approximates the formant synthesizer burst. Hold m through its endpoint. Recorded speech may need adjusted boundaries. In particular, a stop annotated only through closure should include the burst before applying this heuristic.
6. The original GLB is retained. The rig reduces additive jaw opening where the sculpted viseme already opens the mouth. Oral materials receive less reflected light. The fallback for timelines without phones uses the existing JALI/FACS path. This profile applies to the unified Studio 3D view.

## Verification

All ten included XML documents passed the XSD and semantic validator. The Node motion test evaluated 5,550 frames at 10 ms intervals and 49 bilabial midpoints. The audio test ran the Studio formant and WORLD functions on five and three fixtures respectively, checking finite samples, amplitude and duration. It uses fixture metadata directly and skips phrase and word gain edits. These checks do not measure human preference.

For a synthetic 200 ms /ɑ/, 80 ms /p/, 200 ms /ɑ/ sequence, sampling the middle of /p/ after simulated playback gave these jaw weights. The last update used one nominal frame interval at the probe.

| Frames/s | Original | Revised |
|---|---:|---:|
| 24 | 0.042 | 0 |
| 30 | 0.029 | 0 |
| 60 | 0.050 | 0 |
| 120 | 0.066 | 0 |

See [the mesh comparison](poses.png). This is a direct CPU projection of the original head, teeth and tongue triangles with the computed morph weights. Flat shading and triangle sorting can introduce seams. It excludes skin textures, skinning and final lighting. Live WebGL playback, browser transport, macOS launcher and online neural synthesis were not verified in this environment.

## Repeat the checks

From the project root with Python, lxml and Node 20 or later installed, run

    python3 tools/validate_voxtraml.py examples/*.voxtraml examples/*/*.voxtraml
    node tools/test_motion.js
    node tools/test_audio.js

To rebuild the fixtures and offline menu run python3 tools/build_drills.py followed by node tools/test_audio.js --wav. For a browser contact sheet run python3 -m http.server 8123 --bind 127.0.0.1 and open http://127.0.0.1:8123/tools/preview.html in a WebGL-capable browser. The preview uses a same-origin iframe so it needs HTTP.

The next useful comparison would pair video of a real speaker with phoneme boundaries from the same recording. Measure lip separation and width at closures, releases and vowel peaks before fitting any speaker-specific weights.
