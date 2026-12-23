# VoxtraML 1.0 Specification

**Vocal Performance, Prosody & Lip-Sync Markup Language**

Open draft · MIT · Studio compatibility revision · 22 December 2026

| Document property | Value |
|---|---|
| XML namespace | `https://voxtraml.org/ns/1.0` |
| File extension | `.voxtraml` |
| Proposed media type | `application/voxtraml+xml` |
| Schema | `schema/voxtraml-1.0.xsd` · W3C XSD 1.0 |
| Project | [TechnoRiver / VoxtraML](https://github.com/TechnoRiver/VoxtraML) |

### Reading this edition

The **format** defines what an author can store. The **Studio profile** describes what this distribution reads, writes and renders. A valid document can contain more information than the bundled player can perform.

The XML namespace and schema are unchanged. This revision corrects the lip-contact tables, documents the complete element vocabulary, describes audio reconstruction and distinguishes the three facial curve families. All three complete examples appear in `examples/specification/`.

### Contents

1. [Rationale and design](#1-rationale-and-design)
2. [Use cases](#2-use-cases)
3. [Document architecture](#3-document-architecture)
4. [Element and attribute reference](#4-element-and-attribute-reference)
5. [IPA and visemes](#5-ipa-and-visemes)
6. [Rendering semantics](#6-rendering-semantics)
7. [Conformance and Studio support](#7-conformance-and-studio-support)
8. [Worked examples](#8-worked-examples)

> **Quick start** — Extract the entire Studio folder and open `START.html`. Drop the first example on the Studio page and press Play. At 75 ms the lips meet. At 455 ms the upper incisors touch the lower lip.

<!-- page -->

## 1. Rationale and design

An audio editor needs sample time, a speech synthesizer needs linguistic context and an animator needs visible gestures. A VoxtraML document gives all three a shared timeline. A single phoneme can identify a sound, its onset, the moment the lips meet and the release into the next vowel.

### 1.1 Scope

A transcript tells you which words were spoken. A waveform preserves the sound. A timed vocal score connects them. An author can revise a word boundary, a pronunciation or a facial gesture independently of the stored audio. Replaying an embedded waveform always preserves the recorded words.

| Starting material | Information carried forward | Useful additions in VoxtraML |
|---|---|---|
| SSML or speech text | Words, emphasis, breaks | Phone spans and articulation targets |
| MusicXML or a vocal score | Notes and syllables | Absolute times, pitch contours and vibrato |
| TextGrid or aligned transcript | Labeled intervals | Speaker, lexical and prosodic hierarchy |
| A viseme sequence | Visual mouth poses | IPA and timed gesture transitions |
| Captions | Dialogue cues | Word and syllable timing, breaths and loudness |
| Audio or a vocal stem | A performance | Measured features, alignment and optional reconstruction |

### 1.2 Document modes

- **`descriptive`** records observations or estimated measurements. A speech recognizer's timing is an estimate. Mark its origin in `creator` or `meta`.
- **`prescriptive`** describes a target performance. A synthesizer can use durations, emphasis, pitch and delivery to plan the sound.
- **`hybrid`** combines observations with authored controls, such as a corrected transcript or a gesture adjusted after alignment.

Mode expresses intent. It does not switch the Studio audio engine. For example, a descriptive document can contain only timing, while a prescriptive document can include a reference recording.

### 1.3 Authority

The XSD governs XML structure, types and defaults. Section 4 adds semantic consistency rules. Uppercase MUST identifies a requirement, SHOULD a recommendation and MAY an option. Studio-specific choices are labeled separately. The schema and player do different checks. Run the validator before exchanging files.

<!-- page -->

## 2. Use cases

### 2.1 From text to an editable performance

Enter “Baby, pop a bubble” in Studio. A text frontend chooses pronunciations, groups phones and builds the timing hierarchy. The local Kokoro engine predicts timing and audio. Studio can store the WAV together with the score. Reopening that file does not require repeating neural inference.

A dubbing editor can inspect the /b/ and /p/ contacts, then move the target-language syllables so the visible closures coincide. When audio changes, update its alignment or regenerate it. Moving a phoneme boundary alone edits the animation.

### 2.2 From audio to mouth movement

Choose a recording, select a passage and use English speech timing. Studio detects timed letters, maps words to pronunciations and estimates phone durations. Review detected words when music, unfamiliar names or overlapping voices confuse recognition. A matching transcript refines the mapping. A large mismatch triggers an acoustic timing estimate.

| Task | Suggested representation | Check before use |
|---|---|---|
| Narration over music | One aligned speech track plus embedded audio | Mouth rests in musical gaps |
| Dialogue and audiobooks | A speaker entry and track per role | Player supports multiple tracks |
| Singing and coaching | Syllable notes, cents, vibrato, F0 | Pitch targets and observed pitch are distinguished |
| Game dialogue | Phone and viseme spans with short attack and release | Brief closures survive at the game frame rate |
| Dubbing | Shared contact times and edited words | Translated audio follows the edited timing |
| Captions and karaoke | Word and syllable text plus events | Speech gaps and speaker changes remain clear |
| Linguistic archives | Source metadata, digest and measured curves | External media remains available |

### 2.3 Choosing a delivery format

Use a score without embedded audio for compact annotation or synthesis. Include reconstruction data for self-contained replay. Export a video for viewers who only need the finished result. Studio's camera, shading and video settings are presentation choices outside the 1.0 interchange format.

> **Studio profile** — The bundled head follows the first track. For several speakers, prepare one file per role or use a multi-track renderer. The speech recognizer follows one mixed signal and does not separate speakers.

<!-- page -->

## 3. Document architecture

VoxtraML 1.0 uses UTF-8 XML. The root MUST declare version `1.0` and a mode. Qualify every element with the VoxtraML namespace. Ordinary attributes are unqualified. Use a default namespace as shown in the worked examples.

### 3.1 Element order and cardinality

In the following grammar, adjacent entries occur in sequence. A vertical bar separates alternatives. A question mark means zero or one, an asterisk means zero or more and a plus sign means one or more. An unmarked child appears exactly once.

```text
voxtraml        = head speakers track+
head            = title? creator? created? audio? timing
                  phoneme-set viseme-set? meta*
speakers        = speaker+
speaker         = voice-profile?
track           = (phrase | event | pause | break)*
                  curves* expressions? reconstruction?
phrase          = (word | syllable | phoneme | event | pause | break)+
word            = (syllable | phoneme | event)+
syllable        = (phoneme | event)*
curves          = (curve | keyframe-curve)+
keyframe-curve  = kf+
expressions     = expression+
reconstruction  = source-audio? voice-signature? acoustic-frames?
```

A track MAY contain only curves or reconstruction. A phrase MUST contain at least one timed child. For a minimal talking head, put phones directly inside a phrase. A word can contain phones directly. A bare phone directly under a track is invalid.

### 3.2 Time and identity

Times are absolute integer milliseconds from the document origin, including times inside a word or a curves block. Use half-open intervals `[start-ms, end-ms)` for scheduling. Adjacent spans can share an edge. A 90–160 ms phone lasts 70 ms even if its parent begins at 70 ms. Acoustic frame hops may be fractional.

IDs use XML ID syntax and MUST be unique throughout the document. A track's `speaker` value MUST refer to a declared speaker ID. Several tracks may reference the same speaker. Separate tracks can overlap in time.

### 3.3 Text and metadata

`title` and `creator` contain strings. `created` uses `xs:dateTime`, for example `2026-12-22T10:00:00Z`. Escape markup characters in XML text and attributes. Store additional provenance as repeated `meta` name/value pairs in the header.

<!-- page -->

## 4. Element and attribute reference

**How to read the tables** — An exclamation mark means required. An equals sign introduces the XSD default. An attribute without either mark is optional. Each row groups attributes with the same XML type or allowed values. Names and enumeration values are case-sensitive.

### 4.1 Root and header

| Element | Attribute | Type or allowed values |
|---|---|---|
| `voxtraml` | `version!` | `1.0` |
|  | `mode!` | `descriptive` · `prescriptive` · `hybrid` |
|  | `conformance=3` | `1` · `2` · `3` |
|  | `lang` | language |
| `audio` | `src` | anyURI |
|  | `duration-ms` | nonNegativeInteger |
|  | `sample-rate`, `channels=1` | positiveInteger |
|  | `sha256` | string |
| `timing` | `fps=30` | positive decimal |
|  | `curve-step-ms=10` | positiveInteger |
|  | `timebase=ms` | string |
| `phoneme-set` | `name!` | `ipa` · `arpabet` · `xsampa` · `custom` |
|  | `version` | string |
| `viseme-set` | `name!` | `preston-blair-9` · `oculus-15` · `arkit-52` · `mpeg4` · `custom` |
|  | `version` | string |
| `meta` | `name!`, `value!` | string |

`audio` identifies external source media and can store a SHA-256 digest. Studio does not fetch a file from `src`. Embed a supported reconstruction for portable playback. The nominal `fps` is separate from the curve sampling interval and the output frame rate. The timing element's optional `timebase` is fixed to `ms`.

`phoneme-set` names the alphabet. The 1.0 schema always calls the symbol attribute `ipa`, including when another alphabet is declared. Use IPA for Studio. `viseme-set` names a rig convention, and `meta` carries application metadata.

### XML types in practice

Use decimals with a period as the separator. A normalized control such as weight accepts zero, one and values between them. A positive decimal excludes zero. Integer milliseconds exclude fractional values. Booleans in XML Schema can use `true` and `false` or `1` and `0`. The examples spell them out for readability.

Header entries are ordered. A file with the viseme set before the timing element can be well-formed XML and still fail schema validation. Check the grammar in section 3.1 when adding metadata.

<!-- page -->

### 4.2 Speakers and voice profiles

| Element | Attribute | Type or allowed values |
|---|---|---|
| `speaker` | `id!` | ID |
|  | `name!`, `accent`, `voice-profile`, `pitch-range-hz`, `timbre` | string |
|  | `role=speech` | `speech` · `singing` · `narrator` · `character` · `chorus` · `fx` |
|  | `lang` | language |
|  | `base-f0-hz` | positive decimal |
| `voice-profile` | `gender` | `female` · `male` · `neutral` · `child` |
|  | `age-group=adult` | `child` · `young-adult` · `adult` · `senior` |
|  | `pitch-register=medium` | `low` · `medium` · `high` |
|  | `vocal-tract-scale=1.0` | positive decimal |
|  | `breathiness=0.12`, `roughness=0.05` | decimal in [0, 1] |
|  | `brightness=0.0` | decimal in [−1, 1] |
|  | `voice-id` | string |
|  | `engine-hint=auto` | `auto` · `neural` · `espeak` · `formant` · `reconstruct` |

A speaker's `voice-profile` attribute is a string identifier. Its optional child of the same name carries structured hints. Use `voice-id` on that child for an engine-specific identifier such as `af_heart`. Voice hints cannot ensure the same sound on another synthesizer.

### 4.3 Tracks

| Element | Attribute | Type or allowed values |
|---|---|---|
| `track` | `id` | ID |
|  | `speaker!` | IDREF |
|  | `role` | `speech` · `singing` · `narrator` · `character` · `chorus` · `fx` |
|  | `lang` | language |
|  | `accent` | string |
|  | `gain-db=0.0` | decimal |

Each speaker has a unique ID. A track references that ID through its speaker attribute. A track ID, when supplied, must be distinct from every speaker, track and phrase ID. The track role and language can refine speaker metadata for a particular passage.

A gain of 0 dB preserves the signal level. A gain of −6 dB approximately halves the waveform amplitude. Export one track per file when the target player can animate only a single head. To preserve synchronization across files, retain the original start times and leading gaps.

<!-- page -->

### 4.4 Phrases and words

| Element | Attribute | Type or allowed values |
|---|---|---|
| `phrase` | `id` | ID |
|  | `start-ms!`, `end-ms!` | nonNegativeInteger |
|  | `delivery=neutral` | `neutral` · `warm` · `urgent` · `whisper` · `shout` · `sung` · `creaky` · `falsetto` · `breathless` · `sarcastic` · `somber` · `excited` |
|  | `phrase-type=statement` | `statement` · `yes-no-question` · `wh-question` · `tag-question` · `exclamation` · `list-item` · `parenthetical` · `continuation` |
|  | `boundary-tone` | `none` · `L-L%` · `H-H%` · `L-H%` · `H-L%` · `!H-L%` |
|  | `break-after` | `0` · `1` · `2` · `3` · `4` |
|  | `tempo-scale=1.0`, `pre-boundary-lengthening` | positive decimal |
|  | `pitch-register-shift-st=0.0`, `declination-st`, `energy-db=0.0` | decimal |
|  | `lang` | language |
| `word` | `text!`, `pos` | string |
|  | `start-ms!`, `end-ms!` | nonNegativeInteger |
|  | `emphasis` | decimal in [0, 1] |
|  | `emphasis-level` | `none` · `reduced` · `moderate` · `strong` · `contrastive` |
|  | `prominence` | `none` · `secondary` · `primary` · `contrastive` |
|  | `pitch-accent` | `none` · `H*` · `L*` · `L+H*` · `L*+H` · `H+!H*` · `!H*` · `H*+L` · `H-H%` · `L-L%` · `L-H%` · `H-L%` |
|  | `pitch-offset-st`, `gain-db` | decimal |
|  | `duration-scale` | positive decimal |

`gain-db` is a relative track gain. Phrase `energy-db` adjusts local energy. Values in `st` are semitone offsets. `declination-st` describes pitch change across the phrase. `pre-boundary-lengthening` stretches the phrase ending during planning. Timed spans remain the final schedule for playback.

The word's text is the written form. The phonemes specify its pronunciation. A word can contain several syllables, as in a two-syllable name. Set a local pitch offset in semitones and gain in decibels when a word needs emphasis. A duration scale of 1.0 leaves the target duration unchanged during planning.

Stress `0` means unstressed, `1` primary and `2` secondary. `emphasis` is continuous. `prominence` and `emphasis-level` provide categorical descriptions. A word may carry a part-of-speech tag in `pos`. `pitch-accent` and `boundary-tone` use the listed ToBI-style spellings.

<!-- page -->

### 4.5 Syllables and phonemes

| Element | Attribute | Type or allowed values |
|---|---|---|
| `syllable` | `text!` | string |
|  | `syllabic=single` | `single` · `begin` · `middle` · `end` |
|  | `start-ms!`, `end-ms!` | nonNegativeInteger |
|  | `stress=0` | `0` · `1` · `2` |
|  | `emphasis` | decimal in [0, 1] |
|  | `pitch-accent=none` | `none` · `H*` · `L*` · `L+H*` · `L*+H` · `H+!H*` · `!H*` · `H*+L` · `H-H%` · `L-L%` · `L-H%` · `H-L%` |
|  | `pitch-offset-st`, `gain-db`, `cents-offset` | decimal |
|  | `duration-scale` | positive decimal |
|  | `sung=false` | boolean |
|  | `note` | note A–G, optional # or b, octave 0–8 |
|  | `vibrato-hz`, `vibrato-cents` | nonnegative decimal |

`syllabic` indicates the position within a word. A sung note consists of a letter A–G, an optional sharp or flat and an octave 0–8, for example `F#4` or `Bb3`. `cents-offset` adds fine pitch adjustment. Vibrato uses rate in hertz and depth in cents.

| Element | Attribute | Type or allowed values |
|---|---|---|
| `phoneme` | `ipa!`, `viseme` | string |
|  | `start-ms!`, `end-ms!`, `attack-ms=0`, `release-ms=0` | nonNegativeInteger |
|  | `weight=1.0` | decimal in [0, 1] |
|  | `seal=false`, `voiced`, `nasal` | boolean |

The `ipa` attribute names the sound. `viseme` supplies a visual hint. Weight sets articulation strength. Attack and release are transition windows outside the nominal span. Nasality and voicing describe the sound independently of mouth closure.

**Contact correction** — Set `seal="true"` for a full two-lip closure, typically /p b m/. For /f v/, the lower lip approaches the upper incisors while a narrow air passage remains. Omit `seal` or set it to `false`. Studio interprets older /f v/ entries with `seal="true"` as labiodental contact.

<!-- page -->

### 4.6 Non-speech events, pauses and breaks

| Element | Attribute | Type or allowed values |
|---|---|---|
| `event` | `type!` | `breath` · `inhale` · `exhale` · `sigh` · `laugh` · `gasp` · `cough` · `swallow` · `click` · `smack` · `glottal-stop` · `hum` · `snort` · `custom` |
|  | `start-ms!`, `end-ms!` | nonNegativeInteger |
|  | `mouth=parted` | `closed` · `parted` · `open` · `wide` · `relaxed` |
|  | `intensity=0.5` | decimal in [0, 1] |
|  | `audible=true` | boolean |
|  | `note` | string |

An event can specify both posture and sound. `audible="false"` means the event is visual only. A consumer that supports event synthesis can use `intensity` and `note` to choose or shape a sound.

### Pauses and breaks

| Element | Attribute | Type or allowed values |
|---|---|---|
| `pause` | `start-ms!`, `end-ms!` | nonNegativeInteger |
|  | `type=silence` | `silence` · `hesitation` · `dramatic` · `paragraph` · `musical-rest` |
|  | `mouth=relaxed` | `closed` · `relaxed` · `hold` |
|  | `break-index` | `0` · `1` · `2` · `3` · `4` |
| `break` | `start-ms!`, `end-ms!`, `duration-ms` | nonNegativeInteger |
|  | `break-index=3` | `0` · `1` · `2` · `3` · `4` |
|  | `strength=medium` | `none` · `x-weak` · `weak` · `medium` · `strong` · `x-strong` |
|  | `boundary-tone` | `none` · `L-L%` · `H-H%` · `L-H%` · `H-L%` · `!H-L%` |
|  | `type=silence` | `silence` · `hesitation` · `dramatic` · `paragraph` · `musical-rest` |
|  | `mouth=relaxed` | `closed` · `relaxed` · `hold` |
|  | `breath=false` | boolean |

Use a pause to describe a gap and its desired mouth state. A break adds prosodic structure, including strength, breath and boundary tone. When present, `duration-ms` MUST equal `end-ms` minus `start-ms`. A break index ranges from 0 through 4. Larger values indicate a stronger boundary.

For example, a word ending at 500 ms and the next beginning at 700 ms allow a 200 ms break. A 220 ms break would overlap the next word. Use a `hold` posture to request continuity or `relaxed` to let the mouth settle. Studio approximates pauses by fading the neighboring gestures.

### Choosing a timed element

Use an event for an inhale that has an audible or visible action. Use a pause for an unvoiced stretch with no lexical content. Use a break for a prosodic boundary such as the end of a clause. Each occupies its own interval. Do not insert a pause on top of an event in the same sibling sequence.

For a breath after a word ending at 500 ms, an inhale can run from 500 to 630 ms followed by a pause from 630 to 700 ms. The next word can start at 700 ms. Both new children must fit within the parent phrase if nested.

<!-- page -->

### 4.7 Continuous curves

| Element | Attribute | Type or allowed values |
|---|---|---|
| `curves` | `start-ms=0` | nonNegativeInteger |
|  | `step-ms` | positiveInteger |
| `curve` | `name!` | `f0` · `rms` · `jaw` · `breathiness` · `tension` · `spectral-tilt` · `voiced` · `energy-db` · `custom` |
|  | `unit!` | `hz` · `norm` · `db` · `semitones` · `bool` · `custom` |
|  | `custom-name` | string |
|  | `interpolation=linear` | `linear` · `step` · `cubic` |
| `keyframe-curve` | `name!` | `f0` · `rms` · `jaw` · `breathiness` · `tension` · `spectral-tilt` · `voiced` · `energy-db` · `custom` |
|  | `unit!` | `hz` · `norm` · `db` · `semitones` · `bool` · `custom` |
|  | `custom-name` | string |
|  | `interpolation=linear` | `linear` · `step` · `cubic` |
| `kf` | `time-ms!` | nonNegativeInteger |
|  | `value!` | decimal |

A dense `curve` contains whitespace-separated decimal samples. Sample `i` occurs at `start-ms + i × step-ms`, counting from zero. If `step-ms` is absent, inherit `timing/@curve-step-ms`. A 10 ms step gives 100 samples per second. Five samples beginning at 50 ms occur at 50, 60, 70, 80 and 90 ms.

A sparse `keyframe-curve` contains one or more `kf` elements. Keyframe times are absolute. Do not add the parent block offset twice. Use distinct times for portable interpolation. A step curve holds its left sample until the next time. Linear interpolation blends adjacent samples. Studio uses cubic Hermite interpolation with limited slopes for `cubic` and holds endpoint values outside the sampled range.

Use `f0` in hertz with zero for unvoiced frames. Use `rms` for loudness, `jaw` for opening, `voiced` for a binary voicing decision, and `energy-db` for a logarithmic level. Normalized values range from zero to one. Specify the meaning of custom units in metadata.

### 4.8 Expressions

| Element | Attribute | Type or allowed values |
|---|---|---|
| `expression` | `type!` | `brow-raise` · `brow-furrow` · `smile` · `frown` · `squint` · `wide-eyes` · `head-nod` · `head-shake` · `head-tilt` · `cheek-puff` · `custom` |
|  | `start-ms!`, `end-ms!`, `attack-ms=80`, `release-ms=120` | nonNegativeInteger |
|  | `intensity=0.6` | decimal in [0, 1] |
|  | `custom-name` | string |

Expression spans may overlap. For a smile that grows over 80 ms and fades over 120 ms, omit the attack and release attributes to use their defaults. A custom expression needs `custom-name`. The structured expression vocabulary supports more cues than the bundled head animates directly. Use the supported facial curves in section 5.3 for explicit Studio controls.

<!-- page -->

### 4.9 Reconstruction

A track can end with one `reconstruction` element. Its children occur in the order given below. The elements describe the source, the measured voice and the data needed to rebuild the sound. Each child is optional.

| Element | Attribute | Type or allowed values |
|---|---|---|
| `source-audio` | `sample-rate!`, `channels=1` | positiveInteger |
|  | `duration-ms!` | nonNegativeInteger |
|  | `rms-dbfs`, `peak-dbfs` | decimal |
|  | `codec=pcm16` | string |
| `voice-signature` | `median-f0-hz`, `f0-min-hz`, `f0-max-hz`, `f1-median-hz`, `f2-median-hz`, `f3-median-hz`, `f4-median-hz`, `vocal-tract-scale=1.0` | positive decimal |
|  | `f0-iqr-st` | nonnegative decimal |
|  | `hnr-db`, `spectral-tilt-db` | decimal |
|  | `breathiness`, `roughness` | decimal in [0, 1] |
| `acoustic-frames` | `codec!` | `world-mgc-bap-v1` · `world-sp-ap-v1` · `formants-v1` · `custom` |
|  | `hop-ms!` | positive decimal |
|  | `frame-count!`, `sample-rate!`, `fft-size=1024`, `mgc-order=36`, `bap-order=3` | positiveInteger |
|  | `encoding=zlib+base64` | `zlib+base64` · `base64` · `csv` |

`source-audio` describes the signal stored for reconstruction. The original recording can have a different sample rate or channel count. `rms-dbfs` and `peak-dbfs` use decibels relative to digital full scale.

`voice-signature` records measurements. F0 describes pitch, F1 through F4 describe formant frequencies, and HNR measures the harmonic-to-noise ratio. The interquartile pitch range is expressed in semitones. A signature alone cannot reproduce a waveform.

`acoustic-frames` contains encoded data. `hop-ms` is the time between consecutive acoustic frames. `frame-count` counts acoustic frames, independently of the video frame rate. `mgc-order` and `bap-order` describe the coded spectral and aperiodicity dimensions for WORLD. The PCM convention in section 6.3 ignores those dimensions.

> **Decoder choice** — Inspect the codec and encoding together. A reader that cannot decode the declared pair should report an unsupported representation. A reader can still display the score or offer a separate synthesis option.

<!-- page -->

### 4.10 Semantic checks

The schema establishes structure and types. The following rules also apply when validating a performance.

| Check | Requirement |
|---|---|
| Span duration | Every timed span MUST have a nonnegative start and an end strictly after its start. |
| Siblings | Within a timeline, timed siblings MUST be ordered and non-overlapping. Adjoining intervals may touch. Expressions may overlap. |
| Containment | A child MUST fit within its parent's time span. Articulation envelopes may extend past the phoneme boundaries. |
| References | Every track MUST point to a declared speaker. IDs MUST be unique. |
| Breaks | An explicit duration MUST agree with the two endpoints. |
| Samples | Dense curves within one block MUST be nonempty and have equal sample counts. |
| Sparse data | Keyframes MUST be ordered by nondecreasing time. Authors SHOULD avoid duplicate times. |
| Numeric range | Normalized values MUST be in [0, 1]. Pitch in hertz MUST be nonnegative, including keyframes. |
| Custom names | A custom curve or custom expression MUST supply its own name. |
| Visemes | A code in a declared Preston Blair or Oculus set MUST belong to that set. |
| Embedded audio | Encoded data MUST agree with its codec. The Studio WAV profile requires the header and timing checks in section 6.3. |

### 4.11 Checking a file

Run the reference validator from the extracted folder. A Python installation with `lxml` or an available `xmllint` enables XSD checks. Read the reported validation engine. A skipped schema check provides less coverage.

```sh
python3 tools/validate_voxtraml.py examples/specification/02-five.voxtraml
python3 tools/test_specification.py
```

The second command compares the example files with the XML blocks in this document. Add `--browser` to exercise Studio in Chromium with Playwright installed. Opening a document in Studio does not perform complete XSD validation.

**Common repair** — If one dense curve has five samples and another has eight, either resample both on the same grid or place them in separate blocks with appropriate steps. Use distinct names. Studio keeps one curve per effective name and a later duplicate replaces the earlier one.

<!-- page -->

## 5. IPA and visemes

A phoneme describes a sound. A viseme describes the visible pose shared by one or more sounds. The tables use the English Studio generator's default codes. They are a starting point for connected speech. Retain IPA so another rig can recover distinctions lost in a smaller set.

### 5.1 Preston Blair 9

| Code | Gesture | Studio IPA | Seal |
|---|---|---|---|
| `A` | Two-lip closure | p · b · m | true |
| `B` | Narrow or spread | t · d · n · s · z · ʃ · ʒ · tʃ · dʒ · k · ɡ · ŋ · j · iː · i | false |
| `C` | Medium opening | h · ɪ · e · ɛ · ʌ · ə · eɪ | false |
| `D` | Open jaw | æ · ɑː · ɑ · aɪ · aʊ | false |
| `E` | Open rounded | ɹ · ɔː · ɔ · ɚ · ɝ · ɜː · ɔɪ · oʊ | false |
| `F` | Pucker | w · ʊ · uː | false |
| `G` | Lower lip to incisors | f · v | false |
| `H` | Tongue near teeth | θ · ð · l | false |
| `X` | Rest | silence | false |

### 5.2 Oculus 15

| Code | Gesture | Studio IPA | Seal |
|---|---|---|---|
| `sil` | Rest | silence | false |
| `PP` | Two-lip closure | p · b · m | true |
| `FF` | Lower lip to incisors | f · v | false |
| `TH` | Dental fricative | θ · ð | false |
| `DD` | Alveolar stop | t · d | false |
| `kk` | Velar or glottal | k · ɡ · h | false |
| `CH` | Postalveolar | ʃ · ʒ · tʃ · dʒ | false |
| `SS` | Sibilant | s · z | false |
| `nn` | Nasal or lateral | n · l · ŋ | false |
| `RR` | Rhotic | ɹ · ɚ · ɝ · ɜː | false |
| `aa` | Open vowel | æ · ɑː · ɑ · ʌ · aɪ · aʊ | false |
| `E` | Mid-front or reduced | e · ɛ · ə · eɪ | false |
| `ih` | High front | j · iː · i · ɪ | false |
| `oh` | Open rounded | ɔː · ɔ · ɔɪ · oʊ | false |
| `ou` | Tight rounded | w · ʊ · uː | false |

A rest can be represented by a pause or by the Studio silence token `sil`. Use the exact case shown. A full closure belongs to A or PP. The G and FF poses make a narrow channel between the lower lip and upper incisors.

<!-- page -->

### 5.3 ARKit and anatomical controls

`arkit-52` names a continuous facial rig. A single viseme string cannot describe every muscle that moves together. Studio uses IPA first, with pose hints such as `PP` or `FF`. Its generated `arkit:` custom curves export a subset of 23 channels. The bundled head also uses its own sculpted poses.

Custom channels use `name="custom"`, a case-sensitive `custom-name` and `unit="norm"`. For example, `custom-name="facs:AU01"` controls the inner brow. The prefix is part of the string value, so no extra XML namespace declaration is needed.

| Prefix | Exported suffixes |
|---|---|
| `jali:` (11) | `jaw`, `lip`, `lipPucker`, `lipFunnel`, `lipStretch`, `lipPress`, `lipRoll`, `upperLipRaise`, `lowerLipDepress`, `tongueTip`, `tongueBack` |
| `facs:` (19) | `AU01`, `AU02`, `AU04`, `AU06`, `AU10`, `AU12`, `AU14`, `AU15`, `AU16`, `AU17`, `AU18`, `AU20`, `AU22`, `AU23`, `AU24`, `AU25`, `AU26`, `AU27`, `AU28` |
| `arkit:` (23) | `jawOpen`, `jawForward`, `mouthClose`, `mouthFunnel`, `mouthPucker`, `mouthSmileLeft`, `mouthSmileRight`, `mouthStretchLeft`, `mouthStretchRight`, `mouthRollLower`, `mouthRollUpper`, `mouthShrugUpper`, `mouthShrugLower`, `mouthPressLeft`, `mouthPressRight`, `mouthUpperUpLeft`, `mouthUpperUpRight`, `mouthLowerDownLeft`, `mouthLowerDownRight`, `tongueOut`, `browInnerUp`, `browDownLeft`, `browDownRight` |

### 5.4 Which signal controls the face?

1. **Timed phones** drive the 3D mouth when present. The avatar has its own pose for some sounds, including a reduced vowel for schwa. It blends the two parts of a diphthong such as /aɪ/ over time.
2. **JALI and FACS together** supply explicit articulatory and facial values. A missing channel in either supplied family defaults to zero. Without both families, Studio derives the controls from phonemes, energy and pitch.
3. **Jaw and lip fallback** applies when the document has no phone sequence. Use both JALI and FACS groups to supply explicit values in this case.
4. **ARKit channels** are available to external consumers. The Studio talking head does not use a list of ARKit curves as a direct override of its timed phone motion.

For the visible result of a correction, change the phone or its timing first. For example, editing only `arkit:mouthPucker` in a file with timed phones may affect a downstream rig while leaving Studio's mouth unchanged.

<!-- page -->

## 6. Rendering semantics

### 6.1 From a time to a mouth pose

At frame index `k`, use media time `t = 1000 × k / fps` in milliseconds. Evaluate the score at this fractional time. An exporter MUST keep the source audio clock and animation timeline aligned even if rendering runs slower than playback.

1. For a phone from `s` to `e`, use the attack interval before `s`, the target strength during the sound, and the release interval after `e`. A reference evaluator can use linear or cosine easing.
2. Enforce lip closure on a sealed phone. For a closure shorter than one output interval, the nearest sampled frame MUST show the contact. Studio holds /m/ and releases /p/ and /b/ toward the end of the stop.
3. Blend neighboring gestures. The lips can round early while the jaw finishes the current vowel. Scale open poses by emphasis, style and measured energy. Avoid exposing teeth during a full closure.
4. Normalize competing viseme weights to a combined maximum of one. Independent facial controls can act simultaneously. A discrete 2D rig can select the strongest competing pose with priority for a seal.
5. Relax the face across a gap. A renderer supporting event postures can use intensity to open the mouth during a breath. The reference head approximates the transition through neighboring poses.

**Studio profile** — Studio evaluates gestures at offsets of −22, −11, 0, +16 and +32 ms around the display time. The jaw anticipates vowels more than the lips. Visual lead offsets the facial sampling time and leaves audio unchanged. Positive lead anticipates sound. The surrounding expression, blink and head motion use the media clock during recording.

### 6.2 Sound and prosody

A synthesizer can use the voice hints, delivery, lexical stress and pitch accents to plan the sound. Once timed audio exists, the stated spans are absolute. Avoid applying tempo or duration scaling to already timed data a second time.

For a note with MIDI number `m` and cents adjustment `c`, the target frequency is `440 × 2^((m − 69 + c/100) / 12)` Hz. A singing renderer can apply vibrato in cents at the specified rate. Multi-track renderers can scale each track by `10^(gain-db/20)` before summing aligned buffers. These are capabilities of specialized consumers.

Studio's offline Kokoro engine synthesizes English text and estimates phone times from model durations. Replaying an embedded WAV preserves the waveform even when delivery, pitch or word text is edited. Generate new audio to change the spoken performance.

<!-- page -->

### 6.3 Embedded WAV profile

Studio uses a specific convention within the XSD's extensible `custom` codec. It is used for local Kokoro output and for imported recordings. It preserves a mono copy for playback in a self-contained document.

| Field | Required Studio value |
|---|---|
| `source-audio` | `codec="wav-pcm16"`, `sample-rate="24000"`, `channels="1"` and duration rounded to integer milliseconds |
| `acoustic-frames` | `codec="custom"`, `encoding="base64"`, `sample-rate="24000"`, `hop-ms="0.5"` and a positive `frame-count` |
| Decoded data | A canonical 44-byte RIFF/WAVE header followed by signed little-endian 16-bit mono PCM |
| Length for N frames | 12 samples per frame, 24 × N bytes of PCM, 44 + 24 × N bytes in total |
| Duration | N / 2 milliseconds before integer rounding |

Read all text nodes in document order, ignoring comments and whitespace. Studio inserts XML comments between long base64 blocks to avoid individual parser text limits. Decode the concatenated data, check the header and compare frame count with sample length. The file contains a complete WAV, including its header.

**Worked calculation** — In `examples/neural/heart.voxtraml`, 6,262 frames represent 75,144 samples, or 3,131 ms. The decoded WAV occupies 150,332 bytes. The adjacent `heart.wav` contains those same bytes.

### 6.4 WORLD reconstruction

For `world-mgc-bap-v1`, decode base64 and inflate once if the declared encoding is `zlib+base64`. The Studio decoder expects three contiguous little-endian arrays in the following order. Let T be the frame count, M the MGC order and B the BAP order.

| Array | Storage | Bytes |
|---|---|---|
| Fundamental frequency | T binary32 values | 4 × T |
| Coded spectrum | T rows of M binary16 values | 2 × T × M |
| Coded aperiodicity | T rows of B binary16 values | 2 × T × B |

Use the declared hop and sample rate. A WORLD vocoder reconstructs sound from parameters. The result can vary with the implementation. The separate `world-sp-ap-v1`, `formants-v1` and CSV declarations are valid vocabulary outside the bundled decoder's supported pairs.

<!-- page -->

## 7. Conformance and Studio support

### 7.1 Conformance levels

The level declares the intended feature set. Every level shares the same namespace and XSD. Level 3 is the schema default. The schema does not require all optional features to appear when a level is declared.

| Level | Authoring scope | Typical use |
|---|---|---|
| 1 · Timed speech | Header, speaker registry, track, phrases, phones and pauses | Basic alignment or a discrete talking head |
| 2 · Prosody | Level 1 plus words, syllables, stress, emphasis, events, breaks and gesture controls | Dialogue, speech planning and dubbing |
| 3 · Performance | Level 2 plus continuous curves, expression layers, singing data, multiple tracks or embedded audio | Animation interchange and self-contained replay |

### 7.2 Bundled Studio profile

| Feature | Behavior in the Studio web app |
|---|---|
| Speaker and track selection | The first track supplies the performance. No automatic mix or character switching. |
| Speech timing | English neural alignment for speech over music. Fast acoustic mode estimates mouth shapes without recognizing words. |
| Curve sampling | Dense and sparse control curves. Linear, step and bounded cubic interpolation. |
| Facial rig | Phone-driven mouth, explicit or derived JALI and FACS, plus exportable ARKit curves. General expression instructions and nested event postures have partial support. |
| Audio | Embedded 24 kHz WAV and supported WORLD data. Formant synthesis can preview a score without recorded audio. |
| Singing | Score attributes are portable. The bundled English TTS engine does not perform arbitrary note or vibrato instructions. |
| Video | WebM at 24, 30 or 60 fps through WebCodecs. Live capture depends on the browser and can skip frames. |

### 7.3 Recording a performance

The offline encoder draws `ceil(duration in seconds × fps)` frames. Time is derived from the frame index. A 2.5 second clip at 30 fps produces 75 frames. Studio verifies the encoded timestamps before completing the file. Direct frame export of a stereo recording retains two channels. Reopened embedded WAV projects use the mono track described in section 6.3.

The default skin material uses baked occlusion and an approximation of light scattering. The bundled dental mesh carries additional occlusion data. Those model-specific details remain outside the XML vocabulary.

<!-- page -->

## 8. Worked examples

### 8.1 Full closure, open vowel and lip contact

Save this document as `01-contact.voxtraml`. It illustrates the shortest useful hierarchy for the Studio talking head. With no stored audio, Studio uses its formant preview. The test isolates the transition from /m/ to /ɑ/ to /f/.

```xml
<voxtraml xmlns="https://voxtraml.org/ns/1.0"
          version="1.0" mode="prescriptive" conformance="1">
  <head>
    <title>Press, open, touch</title>
    <timing fps="30"/>
    <phoneme-set name="ipa"/>
    <viseme-set name="oculus-15"/>
  </head>
  <speakers>
    <speaker id="s1" name="Reader"/>
  </speakers>
  <track speaker="s1">
    <phrase start-ms="0" end-ms="580">
      <phoneme ipa="m" viseme="PP" start-ms="0" end-ms="150"
               seal="true" nasal="true"/>
      <phoneme ipa="ɑ" viseme="aa" start-ms="150" end-ms="400"/>
      <phoneme ipa="f" viseme="FF" start-ms="400" end-ms="580"
               voiced="false" seal="false"/>
    </phrase>
    <pause start-ms="580" end-ms="800" mouth="relaxed"/>
  </track>
</voxtraml>
```

| Inspect at | Expected result |
|---|---|
| 75 ms | Both lips meet for /m/. The lower jaw remains closed. |
| 225 ms | The jaw opens for /ɑ/. The deep oral cavity stays in shadow. |
| 455 ms | The lower lip approaches the upper incisors for /f/. |
| 720 ms | The pause has returned the mouth to rest. |

**Compatibility check** — Code G in Preston Blair and code FF in Oculus describe the same class of contact. For an older score that marks /f/ or /v/ as sealed, remove that flag when reauthoring the score.

<!-- page -->

### 8.2 Five with a changing pitch

`02-five.voxtraml` combines a word and syllable with a dense loudness curve and a sparse pitch contour. Both ends of the word are labiodental. The vowel glides from an open to a narrower shape.

```xml
<voxtraml xmlns="https://voxtraml.org/ns/1.0"
          version="1.0" mode="prescriptive" lang="en-US">
  <head>
    <title>Five</title>
    <timing fps="30" curve-step-ms="100"/>
    <phoneme-set name="ipa"/>
    <viseme-set name="preston-blair-9"/>
  </head>
  <speakers>
    <speaker id="s1" name="Alex" base-f0-hz="170">
      <voice-profile engine-hint="formant" breathiness="0.10"/>
    </speaker>
  </speakers>
  <track speaker="s1">
    <phrase start-ms="0" end-ms="500" boundary-tone="L-L%">
      <word text="five" start-ms="0" end-ms="500" emphasis="0.8">
        <syllable text="five" start-ms="0" end-ms="500" stress="1">
          <phoneme ipa="f" viseme="G" start-ms="0" end-ms="100"
                   voiced="false"/>
          <phoneme ipa="aɪ" viseme="D" start-ms="100" end-ms="380"
                   attack-ms="35" release-ms="40"/>
          <phoneme ipa="v" viseme="G" start-ms="380" end-ms="500"/>
        </syllable>
      </word>
    </phrase>
    <break start-ms="500" end-ms="700" duration-ms="200"/>
    <curves>
      <curve name="rms" unit="norm">0.1 0.5 0.8 0.6 0.3 0 0</curve>
      <keyframe-curve name="f0" unit="hz" interpolation="cubic">
        <kf time-ms="0" value="0"/>
        <kf time-ms="100" value="170"/>
        <kf time-ms="240" value="195"/>
        <kf time-ms="490" value="155"/>
        <kf time-ms="500" value="0"/>
      </keyframe-curve>
    </curves>
  </track>
</voxtraml>
```

The pitch target reaches 195 Hz at 240 ms. There are seven loudness samples from 0 through 600 ms. The final 200 ms break ends at 700 ms. The controls have different representations and can share a block.

<!-- page -->

### 8.3 A timed brow gesture

`03-brow.voxtraml` uses the curved /oʊ/ gesture in the mouth and a separate inner-brow movement. The three custom channel names demonstrate how to address different rigs within one document.

```xml
<voxtraml xmlns="https://voxtraml.org/ns/1.0"
          version="1.0" mode="hybrid" conformance="3">
  <head>
    <title>Oh with a raised brow</title>
    <timing fps="60" curve-step-ms="100"/>
    <phoneme-set name="ipa"/>
    <viseme-set name="arkit-52"/>
  </head>
  <speakers>
    <speaker id="s1" name="Reader"/>
  </speakers>
  <track id="t1" speaker="s1">
    <phrase start-ms="0" end-ms="500">
      <word text="oh" start-ms="0" end-ms="500">
        <syllable text="oh" start-ms="0" end-ms="500" stress="1">
          <phoneme ipa="oʊ" start-ms="0" end-ms="500"/>
        </syllable>
      </word>
    </phrase>
    <pause start-ms="500" end-ms="800"/>
    <curves>
      <curve name="custom" custom-name="jali:jaw" unit="norm">
        0.12 0.35 0.30 0.22 0.10 0 0 0
      </curve>
      <keyframe-curve name="custom" custom-name="facs:AU01"
                      unit="norm" interpolation="linear">
        <kf time-ms="0" value="0"/>
        <kf time-ms="200" value="0.65"/>
        <kf time-ms="500" value="0"/>
      </keyframe-curve>
      <curve name="custom" custom-name="arkit:mouthPucker"
             unit="norm" interpolation="step">
        0.10 0.18 0.22 0.40 0.52 0 0 0
      </curve>
    </curves>
  </track>
</voxtraml>
```

At 200 ms, `jali:jaw` is 0.30 and `facs:AU01` is 0.65. At 350 ms the linear brow curve has fallen to 0.325. The step channel `arkit:mouthPucker` holds at 0.40 until 400 ms. These are control values before the avatar applies its pose constraints.

For an example with actual audio, open `examples/neural/heart.voxtraml`. For a parameterized vocoder example, open `examples/natural_from_webapp/01_conversational.voxtraml`.
