# Studio articulation profile for VoxtraML 1.0

This is the Studio rendering profile for the bundled head. Existing XML, namespace, viseme inventories, and XSD remain compatible. A viseme identifies a family of postures. The IPA, duration, and adjacent phones determine the motion within that family.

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

1. Sample the media timeline at offsets of −22, −11, 0, +16 and +32 ms. Jaw weights are 0.22, 0.14, 0.11, 0.17 and 0.36. Lip weights are 0.15, 0.14, 0.36, 0.17 and 0.18. The center pose takes precedence during a seal. The rig protects short contacts at the nominal or export frame rate.
2. Prefer recognized IPA. Remove stress and tie marks for lookup. For unknown IPA use the document inventory. Oculus ih, oh and ou resolve to the rig's reduced I, O and U shapes. Preston Blair A through H map to PP, DD, E, aa, O, U, FF and nn when IPA is unavailable or unrecognized. X maps to rest. Use a full seal for p, b and m. For f and v, the lower lip approaches the upper incisors. Studio also recognizes this distinction in older files with the seal flag enabled on f or v.
3. Apply word emphasis and phoneme weight to pose amplitude. Studio uses 0.85 as a pose reference. The schema default for an omitted weight is 1.0. Closure remains protected. Positive attack and release values can extend the default overlap windows up to 150 and 100 ms respectively.
4. Transition between targets using a half cosine from 22% to 87% of the phone. The pairs are aɪ → aa/ih, aʊ → aa/U, ɔɪ → O/ih, eɪ → E/ih, oʊ → O/U, əʊ → uh/U, ɪə → ih/uh, ɛə → E/uh and ʊə → U/uh. These labels are internal targets. Keep a single timed phoneme in XML.
5. For p and b reserve the last 44% of the interval, capped at 42 ms, for release. This approximates the formant synthesizer burst. Hold m through its endpoint. Recorded speech may need adjusted boundaries. In particular, a stop annotated only through closure should include the burst before applying this heuristic.
6. The revised GLB preserves the rig and sculpted target names. The rig reduces additive jaw opening where the sculpted viseme already opens the mouth. Oral materials receive less reflected light. The fallback for timelines without phones uses the existing JALI/FACS path. This profile applies to the unified Studio 3D view.

## Model and lighting

The revised GLB moves the upper dental arch down 1.65 mm and back 0.55 mm. The lower arch moves down 1.35 mm and back 1.25 mm. The tongue rests lower and farther back. The dental fricative target compensates for the tongue adjustment. The camera angle is slightly lower to reduce the view onto the lower molars.

The embedded JavaScript and the binary GLB contain the same model. The custom vertex attribute _VOXAO stores two values for the teeth and tongue. They control light exposure by depth and the minimum light when the jaw closes. A small inner lining blocks views through the sides of the mouth. The skin material samples the existing ambient occlusion map and applies a subtle shadow correction in deep creases. This approach avoids ray marching, a second full-screen blur and a volumetric grid.

## Verification

The Studio test suite checks the XML examples, contact timing, motion bounds, audio and offline playback. The three examples in the specification run in the web app through the optional browser test. These checks do not quantify human preference.

The earlier [mesh comparison](poses.png) shows the original geometry and previous motion work. It predates the oral shading changes.

## Repeat the checks

From the project root with Python, lxml and Node 20 or later installed, run

    python3 tools/validate_voxtraml.py examples/*.voxtraml examples/*/*.voxtraml
    python3 tools/test_specification.py
    node tools/test_alignment.js
    node tools/test_motion.js
    node tools/test_audio.js

To rebuild the fixtures and offline menu run python3 tools/build_drills.py followed by node tools/test_audio.js --wav. For a browser contact sheet run python3 -m http.server 8123 --bind 127.0.0.1 and open http://127.0.0.1:8123/tools/preview.html in a WebGL-capable browser. The preview uses a same-origin iframe so it needs HTTP.

The next useful comparison would pair video of a real speaker with phoneme boundaries from the same recording. Measure lip separation and width at closures, releases and vowel peaks before fitting any speaker-specific weights.
