#!/usr/bin/env python3
"""
VoxtraML 1.0 Reference Validator (voxtraml-validate)

Validates VoxtraML (.voxtraml) XML files against:
  1. XML well-formedness
  2. W3C XSD 1.0 schema (via lxml or xmllint when available)
  3. Semantic & timing invariants (monotonic non-overlapping spans,
     parent-child containment, speaker references, viseme codes,
     curve sample-count consistency, and keyframe ordering).

Exit codes:
  0  Valid
  1  Runtime / IO error
  2  CLI usage error
  3  XML well-formedness or XSD schema error
  4  Semantic or timing invariant error
"""

from __future__ import annotations

import argparse
import base64
import zlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

NS = "https://voxtraml.org/ns/1.0"
NS_PREFIX = f"{{{NS}}}"

PRESTON_BLAIR_9 = {"A", "B", "C", "D", "E", "F", "G", "H", "X"}
OCULUS_15 = {
    "sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS",
    "nn", "RR", "aa", "E", "ih", "oh", "ou",
}


@dataclass
class Diagnostic:
    severity: str  # "error" | "warning"
    category: str  # "xml" | "schema" | "semantic"
    code: str
    message: str
    path: str = ""
    line: Optional[int] = None


def strip_ns(tag: str) -> str:
    if tag.startswith(NS_PREFIX):
        return tag[len(NS_PREFIX):]
    return tag


def default_schema_path() -> Path:
    here = Path(__file__).resolve().parent
    candidate = here.parent / "schema" / "voxtraml-1.0.xsd"
    return candidate


def validate_xsd(xml_bytes: bytes, schema_path: Path) -> Tuple[List[Diagnostic], str]:
    """Validate XML bytes against XSD using lxml if available, else xmllint."""
    diagnostics: List[Diagnostic] = []
    if not schema_path.is_file():
        return (
            [Diagnostic("warning", "schema", "SCHEMA_NOT_FOUND", f"Schema not found at {schema_path}; skipping XSD check")],
            "skipped",
        )

    try:
        from lxml import etree  # type: ignore

        try:
            schema_doc = etree.parse(str(schema_path))
            schema = etree.XMLSchema(schema_doc)
        except Exception as exc:
            return (
                [Diagnostic("error", "schema", "SCHEMA_LOAD_ERROR", f"Failed to load XSD: {exc}")],
                "lxml-error",
            )

        try:
            doc = etree.fromstring(xml_bytes)
        except etree.XMLSyntaxError as exc:
            return (
                [Diagnostic("error", "xml", "XML_SYNTAX_ERROR", str(exc), line=getattr(exc, "lineno", None))],
                "lxml",
            )

        if not schema.validate(doc):
            for entry in schema.error_log:
                diagnostics.append(
                    Diagnostic(
                        severity="error",
                        category="schema",
                        code="XSD_VIOLATION",
                        message=entry.message,
                        line=entry.line,
                    )
                )
        return diagnostics, "lxml"
    except ImportError:
        pass

    xmllint = shutil.which("xmllint")
    if xmllint:
        with tempfile.NamedTemporaryFile(suffix=".voxtraml", delete=False) as tf:
            tf.write(xml_bytes)
            tmp_path = tf.name
        try:
            proc = subprocess.run(
                [xmllint, "--noout", "--schema", str(schema_path), tmp_path],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                for line in proc.stderr.splitlines():
                    line = line.strip()
                    if line and not line.endswith("fails to validate"):
                        diagnostics.append(
                            Diagnostic("error", "schema", "XSD_VIOLATION", line)
                        )
            return diagnostics, "xmllint"
        finally:
            os.unlink(tmp_path)

    return (
        [
            Diagnostic(
                "warning",
                "schema",
                "NO_XSD_ENGINE",
                "Neither Python 'lxml' nor 'xmllint' is installed; XSD validation was skipped.",
            )
        ],
        "skipped",
    )


def parse_int_attr(elem: ET.Element, attr: str, path: str, diags: List[Diagnostic]) -> Optional[int]:
    raw = elem.get(attr)
    if raw is None:
        return None
    try:
        val = int(raw)
        if val < 0:
            diags.append(Diagnostic("error", "semantic", "NEGATIVE_TIME", f"{attr}={val} must be >= 0", path))
        return val
    except ValueError:
        diags.append(Diagnostic("error", "semantic", "INVALID_INT", f"{attr}='{raw}' is not an integer", path))
        return None


def validate_span(
    elem: ET.Element,
    path: str,
    diags: List[Diagnostic],
    parent_span: Optional[Tuple[int, int]] = None,
    allow_zero_length: bool = False,
) -> Optional[Tuple[int, int]]:
    start = parse_int_attr(elem, "start-ms", path, diags)
    end = parse_int_attr(elem, "end-ms", path, diags)
    if start is None or end is None:
        return None
    if strip_ns(elem.tag) == "break" and elem.get("duration-ms") is not None:
        duration = parse_int_attr(elem, "duration-ms", path, diags)
        if duration is not None and duration != end - start:
            diags.append(Diagnostic("error", "semantic", "BREAK_DURATION", "Break duration must equal end-ms minus start-ms", path))
    if allow_zero_length:
        if end < start:
            diags.append(
                Diagnostic("error", "semantic", "INVALID_SPAN", f"end-ms ({end}) < start-ms ({start})", path)
            )
    else:
        if end <= start:
            diags.append(
                Diagnostic("error", "semantic", "INVALID_SPAN", f"end-ms ({end}) must be > start-ms ({start})", path)
            )
    if parent_span is not None:
        p_start, p_end = parent_span
        if start < p_start or end > p_end:
            diags.append(
                Diagnostic(
                    "error",
                    "semantic",
                    "CHILD_OUT_OF_BOUNDS",
                    f"Span [{start}, {end}] exceeds parent span [{p_start}, {p_end}]",
                    path,
                )
            )
    return (start, end)


def check_monotonic_sequence(
    spans: List[Tuple[int, int, str]],
    diags: List[Diagnostic],
) -> None:
    prev_end: Optional[int] = None
    prev_path: str = ""
    for start, end, path in spans:
        if prev_end is not None and start < prev_end:
            diags.append(
                Diagnostic(
                    "error",
                    "semantic",
                    "OVERLAPPING_SPANS",
                    f"start-ms ({start}) overlaps previous sibling ending at {prev_end} ({prev_path})",
                    path,
                )
            )
        prev_end = end
        prev_path = path


def validate_semantics(xml_bytes: bytes) -> List[Diagnostic]:
    diags: List[Diagnostic] = []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        diags.append(Diagnostic("error", "xml", "XML_PARSE_ERROR", str(exc)))
        return diags

    if root.tag != f"{NS_PREFIX}voxtraml":
        diags.append(
            Diagnostic(
                "error",
                "semantic",
                "WRONG_ROOT",
                f"Expected root {{{NS}}}voxtraml, got {root.tag}",
                "/",
            )
        )
        return diags

    head = root.find(f"{NS_PREFIX}head")
    audio_duration: Optional[int] = None
    viseme_set_name: Optional[str] = None
    default_curve_step: int = 10

    if head is not None:
        audio = head.find(f"{NS_PREFIX}audio")
        if audio is not None and audio.get("duration-ms") is not None:
            audio_duration = parse_int_attr(audio, "duration-ms", "/voxtraml/head/audio", diags)
        timing = head.find(f"{NS_PREFIX}timing")
        if timing is not None and timing.get("curve-step-ms") is not None:
            step = parse_int_attr(timing, "curve-step-ms", "/voxtraml/head/timing", diags)
            if step and step > 0:
                default_curve_step = step
        vset = head.find(f"{NS_PREFIX}viseme-set")
        if vset is not None:
            viseme_set_name = vset.get("name")

    # Collect speakers
    speakers_elem = root.find(f"{NS_PREFIX}speakers")
    speaker_ids: Dict[str, ET.Element] = {}
    if speakers_elem is not None:
        for idx, sp in enumerate(speakers_elem.findall(f"{NS_PREFIX}speaker"), start=1):
            sid = sp.get("id")
            if not sid:
                diags.append(Diagnostic("error", "semantic", "MISSING_SPEAKER_ID", "Speaker missing id", f"/voxtraml/speakers/speaker[{idx}]"))
            elif sid in speaker_ids:
                diags.append(Diagnostic("error", "semantic", "DUPLICATE_SPEAKER_ID", f"Duplicate speaker id '{sid}'", f"/voxtraml/speakers/speaker[{idx}]"))
            else:
                speaker_ids[sid] = sp

    # Validate tracks
    tracks = root.findall(f"{NS_PREFIX}track")
    for t_idx, track in enumerate(tracks, start=1):
        t_path = f"/voxtraml/track[{t_idx}]"
        sp_ref = track.get("speaker")
        if not sp_ref or sp_ref not in speaker_ids:
            diags.append(
                Diagnostic(
                    "error",
                    "semantic",
                    "UNKNOWN_SPEAKER_REF",
                    f"Track references unknown speaker '{sp_ref}'",
                    t_path,
                )
            )

        top_spans: List[Tuple[int, int, str]] = []
        for c_idx, child in enumerate(track, start=1):
            cname = strip_ns(child.tag)
            c_path = f"{t_path}/{cname}[{c_idx}]"

            if cname in ("phrase", "event", "pause", "break"):
                span = validate_span(child, c_path, diags, allow_zero_length=False)
                if span:
                    top_spans.append((span[0], span[1], c_path))
                    if audio_duration is not None and span[1] > audio_duration:
                        diags.append(
                            Diagnostic(
                                "warning",
                                "semantic",
                                "EXCEEDS_AUDIO_DURATION",
                                f"end-ms ({span[1]}) exceeds head/audio duration-ms ({audio_duration})",
                                c_path,
                            )
                        )
                if cname == "phrase" and span:
                    _validate_phrase(child, c_path, span, viseme_set_name, diags)

            elif cname == "curves":
                _validate_curves(child, c_path, default_curve_step, diags)

            elif cname == "expressions":
                for e_idx, expr in enumerate(child.findall(f"{NS_PREFIX}expression"), start=1):
                    e_path = f"{c_path}/expression[{e_idx}]"
                    validate_span(expr, e_path, diags, allow_zero_length=False)
                    if expr.get("type") == "custom" and not expr.get("custom-name"):
                        diags.append(
                            Diagnostic(
                                "error",
                                "semantic",
                                "MISSING_CUSTOM_NAME",
                                "expression type='custom' requires custom-name attribute",
                                e_path,
                            )
                        )

            elif cname == "reconstruction":
                _validate_reconstruction(child, c_path, diags)

        check_monotonic_sequence(top_spans, diags)

    return diags


def _validate_phrase(
    phrase: ET.Element,
    p_path: str,
    p_span: Tuple[int, int],
    viseme_set_name: Optional[str],
    diags: List[Diagnostic],
) -> None:
    child_spans: List[Tuple[int, int, str]] = []
    for idx, child in enumerate(phrase, start=1):
        cname = strip_ns(child.tag)
        c_path = f"{p_path}/{cname}[{idx}]"
        span = validate_span(child, c_path, diags, parent_span=p_span)
        if span:
            child_spans.append((span[0], span[1], c_path))
        if cname == "word" and span:
            _validate_word(child, c_path, span, viseme_set_name, diags)
        elif cname == "syllable" and span:
            _validate_syllable(child, c_path, span, viseme_set_name, diags)
        elif cname == "phoneme":
            _validate_phoneme(child, c_path, viseme_set_name, diags)
    check_monotonic_sequence(child_spans, diags)


def _validate_word(
    word: ET.Element,
    w_path: str,
    w_span: Tuple[int, int],
    viseme_set_name: Optional[str],
    diags: List[Diagnostic],
) -> None:
    child_spans: List[Tuple[int, int, str]] = []
    for idx, child in enumerate(word, start=1):
        cname = strip_ns(child.tag)
        c_path = f"{w_path}/{cname}[{idx}]"
        span = validate_span(child, c_path, diags, parent_span=w_span)
        if span:
            child_spans.append((span[0], span[1], c_path))
        if cname == "syllable" and span:
            _validate_syllable(child, c_path, span, viseme_set_name, diags)
        elif cname == "phoneme":
            _validate_phoneme(child, c_path, viseme_set_name, diags)
    check_monotonic_sequence(child_spans, diags)


def _validate_syllable(
    syl: ET.Element,
    s_path: str,
    s_span: Tuple[int, int],
    viseme_set_name: Optional[str],
    diags: List[Diagnostic],
) -> None:
    if syl.get("sung") != "true" and (syl.get("vibrato-hz") or syl.get("vibrato-cents")):
        diags.append(
            Diagnostic(
                "warning",
                "semantic",
                "VIBRATO_ON_UNSUNGSYLLABLE",
                "vibrato-hz/vibrato-cents set on syllable without sung='true'",
                s_path,
            )
        )
    child_spans: List[Tuple[int, int, str]] = []
    for idx, child in enumerate(syl, start=1):
        cname = strip_ns(child.tag)
        c_path = f"{s_path}/{cname}[{idx}]"
        span = validate_span(child, c_path, diags, parent_span=s_span)
        if span:
            child_spans.append((span[0], span[1], c_path))
        if cname == "phoneme":
            _validate_phoneme(child, c_path, viseme_set_name, diags)
    check_monotonic_sequence(child_spans, diags)


def _validate_phoneme(
    ph: ET.Element,
    ph_path: str,
    viseme_set_name: Optional[str],
    diags: List[Diagnostic],
) -> None:
    vis = ph.get("viseme")
    if vis and viseme_set_name == "preston-blair-9" and vis not in PRESTON_BLAIR_9:
        diags.append(
            Diagnostic(
                "error",
                "semantic",
                "INVALID_VISEME",
                f"Viseme '{vis}' is not in preston-blair-9 ({sorted(PRESTON_BLAIR_9)})",
                ph_path,
            )
        )
    elif vis and viseme_set_name == "oculus-15" and vis not in OCULUS_15:
        diags.append(
            Diagnostic(
                "error",
                "semantic",
                "INVALID_VISEME",
                f"Viseme '{vis}' is not in oculus-15 ({sorted(OCULUS_15)})",
                ph_path,
            )
        )


def _validate_curves(
    curves_elem: ET.Element,
    c_path: str,
    default_step_ms: int,
    diags: List[Diagnostic],
) -> None:
    step_ms = parse_int_attr(curves_elem, "step-ms", c_path, diags) or default_step_ms
    if step_ms <= 0:
        diags.append(Diagnostic("error", "semantic", "INVALID_STEP", "curve step-ms must be > 0", c_path))

    dense_lengths: Dict[str, int] = {}
    for idx, child in enumerate(curves_elem, start=1):
        cname = strip_ns(child.tag)
        ch_path = f"{c_path}/{cname}[{idx}]"
        name = child.get("name") or ""
        unit = child.get("unit") or ""
        if name == "custom" and not child.get("custom-name"):
            diags.append(
                Diagnostic("error", "semantic", "MISSING_CUSTOM_NAME", "curve name='custom' requires custom-name", ch_path)
            )

        if cname == "curve":
            tokens = (child.text or "").split()
            if not tokens:
                diags.append(Diagnostic("error", "semantic", "EMPTY_CURVE", f"Dense curve '{name}' has no samples", ch_path))
                continue
            vals: List[float] = []
            for t_i, tok in enumerate(tokens):
                try:
                    v = float(tok)
                    vals.append(v)
                    if unit == "norm" and not (0.0 <= v <= 1.0):
                        diags.append(
                            Diagnostic(
                                "error",
                                "semantic",
                                "NORM_OUT_OF_RANGE",
                                f"Normalized curve '{name}' sample[{t_i}]={v} outside [0.0, 1.0]",
                                ch_path,
                            )
                        )
                    elif name == "f0" and unit == "hz" and v < 0.0:
                        diags.append(
                            Diagnostic(
                                "error",
                                "semantic",
                                "NEGATIVE_F0",
                                f"f0 sample[{t_i}]={v} must be >= 0 (0 = unvoiced)",
                                ch_path,
                            )
                        )
                except ValueError:
                    diags.append(
                        Diagnostic("error", "semantic", "INVALID_FLOAT", f"Invalid float '{tok}' in curve '{name}'", ch_path)
                    )
                    break
            dense_lengths[f"{name}[{idx}]"] = len(vals)

        elif cname == "keyframe-curve":
            prev_t: Optional[int] = None
            for k_i, kf in enumerate(child.findall(f"{NS_PREFIX}kf"), start=1):
                k_path = f"{ch_path}/kf[{k_i}]"
                t = parse_int_attr(kf, "time-ms", k_path, diags)
                if t is not None:
                    if prev_t is not None and t < prev_t:
                        diags.append(
                            Diagnostic(
                                "error",
                                "semantic",
                                "UNSORTED_KEYFRAMES",
                                f"Keyframe time-ms ({t}) < previous ({prev_t})",
                                k_path,
                            )
                        )
                    prev_t = t
                raw_val = kf.get("value")
                if raw_val is not None:
                    try:
                        v = float(raw_val)
                        if name == "f0" and unit == "hz" and v < 0:
                            diags.append(Diagnostic("error", "semantic", "NEGATIVE_F0", "F0 must be nonnegative", k_path))
                        if unit == "norm" and not (0.0 <= v <= 1.0):
                            diags.append(
                                Diagnostic(
                                    "error",
                                    "semantic",
                                    "NORM_OUT_OF_RANGE",
                                    f"Normalized keyframe value {v} outside [0.0, 1.0]",
                                    k_path,
                                )
                            )
                    except ValueError:
                        diags.append(Diagnostic("error", "semantic", "INVALID_FLOAT", f"Invalid float '{raw_val}'", k_path))

    if len(set(dense_lengths.values())) > 1:
        diags.append(
            Diagnostic(
                "error",
                "semantic",
                "CURVE_LENGTH_MISMATCH",
                f"Dense curves in the same <curves> block have mismatched sample counts: {dense_lengths}",
                c_path,
            )
        )


def validate_file(source: str, schema_path: Path, skip_xsd: bool = False) -> Tuple[int, dict]:
    try:
        if source == "-":
            xml_bytes = sys.stdin.buffer.read()
        else:
            xml_bytes = Path(source).read_bytes()
    except OSError as exc:
        return 1, {
            "file": source,
            "valid": False,
            "xsd_engine": "none",
            "diagnostics": [asdict(Diagnostic("error", "io", "IO_ERROR", str(exc)))],
        }

    all_diags: List[Diagnostic] = []
    xsd_engine = "skipped"
    if not skip_xsd:
        xsd_diags, xsd_engine = validate_xsd(xml_bytes, schema_path)
        all_diags.extend(xsd_diags)

    sem_diags = validate_semantics(xml_bytes)
    all_diags.extend(sem_diags)

    has_xml_or_schema_err = any(d.severity == "error" and d.category in ("xml", "schema") for d in all_diags)
    has_sem_err = any(d.severity == "error" and d.category == "semantic" for d in all_diags)

    if has_xml_or_schema_err:
        code = 3
    elif has_sem_err:
        code = 4
    else:
        code = 0

    return code, {
        "file": source,
        "valid": code == 0,
        "xsd_engine": xsd_engine,
        "errors": sum(1 for d in all_diags if d.severity == "error"),
        "warnings": sum(1 for d in all_diags if d.severity == "warning"),
        "diagnostics": [asdict(d) for d in all_diags],
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="voxtraml-validate",
        description="Validate VoxtraML 1.0 (.voxtraml) files against XSD and semantic invariants.",
    )
    parser.add_argument(
        "files",
        nargs="+",
        help="Input .voxtraml file path(s), or '-' to read from stdin.",
    )
    parser.add_argument(
        "--schema",
        type=Path,
        default=default_schema_path(),
        help="Path to voxtraml-1.0.xsd (default: ../schema/voxtraml-1.0.xsd).",
    )
    parser.add_argument(
        "--no-xsd",
        action="store_true",
        help="Skip XSD validation and run only semantic checks.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit structured JSON report to stdout.",
    )
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Suppress output for valid files; errors still print to stderr.",
    )

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    worst_code = 0
    reports = []
    for src in args.files:
        code, report = validate_file(src, args.schema, skip_xsd=args.no_xsd)
        reports.append(report)
        if code != 0:
            if worst_code == 0 or (code == 3 and worst_code == 4) or code == 1:
                worst_code = code

    if args.as_json:
        payload = reports[0] if len(reports) == 1 else {"results": reports}
        print(json.dumps(payload, indent=2))
    else:
        for rep in reports:
            if rep["valid"]:
                if not args.quiet:
                    print(f"OK  {rep['file']} (xsd={rep['xsd_engine']}, warnings={rep['warnings']})")
                for d in rep["diagnostics"]:
                    if d["severity"] == "warning" and not args.quiet:
                        print(f"  WARN  [{d['code']}] {d['message']}", file=sys.stderr)
            else:
                print(
                    f"FAIL {rep['file']} (errors={rep['errors']}, warnings={rep['warnings']})",
                    file=sys.stderr,
                )
                for d in rep["diagnostics"]:
                    loc = f" line={d['line']}" if d.get("line") else ""
                    path = f" {d['path']}" if d.get("path") else ""
                    print(
                        f"  {d['severity'].upper():5s} [{d['code']}]{loc}{path}: {d['message']}",
                        file=sys.stderr,
                    )

    return worst_code


def _validate_reconstruction(
    recon: ET.Element,
    r_path: str,
    diags: List[Diagnostic],
) -> None:
    af = recon.find(f"{NS_PREFIX}acoustic-frames")
    if af is not None:
        fc_raw = af.get("frame-count")
        if fc_raw is not None:
            try:
                fc = int(fc_raw)
                if fc <= 0:
                    diags.append(Diagnostic("error", "semantic", "INVALID_FRAME_COUNT", f"frame-count must be > 0, got {fc}", f"{r_path}/acoustic-frames"))
            except ValueError:
                diags.append(Diagnostic("error", "semantic", "INVALID_INT", f"frame-count='{fc_raw}' is not an integer", f"{r_path}/acoustic-frames"))
        enc = af.get("encoding", "zlib+base64")
        payload = "".join("".join(af.itertext()).split())
        if not payload:
            diags.append(Diagnostic("error", "semantic", "EMPTY_ACOUSTIC_FRAMES", "acoustic-frames payload is empty", f"{r_path}/acoustic-frames"))
        elif enc == "zlib+base64":
            try:
                raw = base64.b64decode(payload, validate=True)
                zlib.decompress(raw)
            except Exception as exc:
                diags.append(Diagnostic("error", "semantic", "CORRUPT_ACOUSTIC_FRAMES", f"Invalid zlib+base64 payload: {exc}", f"{r_path}/acoustic-frames"))
        elif enc == "base64":
            try:
                raw = base64.b64decode(payload, validate=True)
                source = recon.find(f"{NS_PREFIX}source-audio")
                if af.get("codec") == "custom" and source is not None and source.get("codec") == "wav-pcm16":
                    import struct
                    values = struct.unpack("<4sI4s4sIHHIIHH4sI", raw[:44])
                    count = int(af.get("frame-count", "0"))
                    size = count * 24
                    expected = (b"RIFF", size+36, b"WAVE", b"fmt ", 16, 1, 1, 24000, 48000, 2, 16, b"data", size)
                    if values != expected or len(raw) != size + 44 or float(af.get("hop-ms","0")) != 0.5 or int(af.get("sample-rate","0")) != 24000 or source.get("channels","1") != "1" or int(source.get("sample-rate","0")) != 24000 or abs(int(source.get("duration-ms","0")) - count/2) > .5:
                        diags.append(Diagnostic("error", "semantic", "STUDIO_PCM", "Embedded WAV header or timing disagrees with the Studio PCM profile", r_path))
            except Exception as exc:
                diags.append(Diagnostic("error", "semantic", "CORRUPT_ACOUSTIC_FRAMES", f"Invalid base64 payload: {exc}", f"{r_path}/acoustic-frames"))


if __name__ == "__main__":
    sys.exit(main())
