#!/usr/bin/env python3
"""
voxtraml_tts.py — English Text to VoxtraML 1.0 XML Converter

Converts an English paragraph into a strictly valid VoxtraML 1.0 (.voxtraml)
document with timed phrases, words, syllables, IPA phonemes, viseme targets,
breaths, pauses, and 10 ms continuous prosody curves (f0, rms, jaw, breathiness).

Uses espeak-ng for English-to-IPA when available on PATH, with a complete
built-in pure-Python English lexicon + G2P fallback so it works with zero
external dependencies.

Exit codes:
  0  Success
  1  Runtime / IO error
  2  CLI usage error
"""

from __future__ import annotations

import argparse
import datetime
import math
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

NS = "https://voxtraml.org/ns/1.0"

# XSD-valid DeliveryType values
XSD_DELIVERIES = {
    "neutral", "warm", "urgent", "whisper", "shout", "sung",
    "creaky", "falsetto", "breathless", "sarcastic", "somber", "excited",
}

# CLI delivery options (includes 'calm', mapped cleanly to XSD 'warm' with calm prosody)
CLI_DELIVERIES = sorted(XSD_DELIVERIES | {"calm"})

DELIVERY_PROFILES: Dict[str, Dict[str, float]] = {
    "neutral":    {"rate": 1.00, "pitch": 1.00, "pitch_span": 0.22, "rms": 0.78, "breathiness": 0.14},
    "warm":       {"rate": 0.94, "pitch": 0.98, "pitch_span": 0.24, "rms": 0.76, "breathiness": 0.18},
    "calm":       {"rate": 0.90, "pitch": 0.96, "pitch_span": 0.16, "rms": 0.70, "breathiness": 0.20},
    "urgent":     {"rate": 1.14, "pitch": 1.08, "pitch_span": 0.30, "rms": 0.88, "breathiness": 0.12},
    "whisper":    {"rate": 0.92, "pitch": 1.00, "pitch_span": 0.08, "rms": 0.36, "breathiness": 0.82},
    "excited":    {"rate": 1.12, "pitch": 1.14, "pitch_span": 0.36, "rms": 0.92, "breathiness": 0.14},
    "somber":     {"rate": 0.85, "pitch": 0.90, "pitch_span": 0.14, "rms": 0.64, "breathiness": 0.24},
    "shout":      {"rate": 1.05, "pitch": 1.20, "pitch_span": 0.34, "rms": 0.96, "breathiness": 0.10},
    "sung":       {"rate": 0.82, "pitch": 1.05, "pitch_span": 0.28, "rms": 0.84, "breathiness": 0.16},
    "creaky":     {"rate": 0.90, "pitch": 0.78, "pitch_span": 0.14, "rms": 0.66, "breathiness": 0.22},
    "falsetto":   {"rate": 0.96, "pitch": 1.45, "pitch_span": 0.26, "rms": 0.72, "breathiness": 0.34},
    "breathless": {"rate": 1.08, "pitch": 1.06, "pitch_span": 0.22, "rms": 0.62, "breathiness": 0.64},
    "sarcastic":  {"rate": 0.94, "pitch": 0.95, "pitch_span": 0.28, "rms": 0.78, "breathiness": 0.15},
}

FUNCTION_WORDS = {
    "a", "an", "the", "and", "or", "but", "nor", "for", "yet", "so",
    "in", "on", "at", "to", "of", "by", "with", "from", "as", "into",
    "onto", "upon", "about", "above", "under", "over", "after", "before",
    "is", "am", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "shall",
    "should", "can", "could", "may", "might", "must",
    "i", "me", "my", "mine", "you", "your", "yours", "he", "him", "his",
    "she", "her", "hers", "it", "its", "we", "us", "our", "ours",
    "they", "them", "their", "theirs", "that", "this", "these", "those",
    "who", "whom", "whose", "which", "what", "when", "where", "if", "than",
    "then", "there", "here", "not", "no", "up", "out", "off", "down",
}

# Canonical IPA phoneme properties:
# ipa -> (oculus_15, preston_blair_9, is_vowel, voiced, nasal, seal, base_ms, jaw_open)
PHONEME_INFO: Dict[str, Tuple[str, str, bool, bool, bool, bool, int, float]] = {
    # Bilabials seal both lips. Labiodentals keep an airflow gap.
    "p":   ("PP", "A", False, False, False, True,  75, 0.00),
    "b":   ("PP", "A", False, True,  False, True,  70, 0.00),
    "m":   ("PP", "A", False, True,  True,  True,  80, 0.02),
    "f":   ("FF", "G", False, False, False, False,  90, 0.08),
    "v":   ("FF", "G", False, True,  False, False,  80, 0.08),
    # Dentals
    "θ":   ("TH", "H", False, False, False, False, 85, 0.14),
    "ð":   ("TH", "H", False, True,  False, False, 70, 0.14),
    # Alveolars & stops
    "t":   ("DD", "B", False, False, False, False, 72, 0.12),
    "d":   ("DD", "B", False, True,  False, False, 65, 0.12),
    "ɾ":   ("DD", "B", False, True,  False, False, 45, 0.12),
    "n":   ("nn", "B", False, True,  True,  False, 72, 0.14),
    "l":   ("nn", "H", False, True,  False, False, 75, 0.22),
    "s":   ("SS", "B", False, False, False, False, 98, 0.10),
    "z":   ("SS", "B", False, True,  False, False, 82, 0.10),
    # Postalveolars & affricates
    "ʃ":   ("CH", "B", False, False, False, False, 100, 0.14),
    "ʒ":   ("CH", "B", False, True,  False, False, 88, 0.14),
    "tʃ":  ("CH", "B", False, False, False, False, 105, 0.14),
    "dʒ":  ("CH", "B", False, True,  False, False, 95, 0.14),
    # Velars & glottals
    "k":   ("kk", "B", False, False, False, False, 78, 0.18),
    "ɡ":   ("kk", "B", False, True,  False, False, 70, 0.18),
    "g":   ("kk", "B", False, True,  False, False, 70, 0.18),
    "ŋ":   ("nn", "B", False, True,  True,  False, 82, 0.20),
    "h":   ("kk", "C", False, False, False, False, 70, 0.28),
    "ʔ":   ("sil", "X", False, False, False, False, 45, 0.05),
    # Approximants
    "ɹ":   ("RR", "E", False, True,  False, False, 76, 0.26),
    "r":   ("RR", "E", False, True,  False, False, 76, 0.26),
    "w":   ("ou", "F", False, True,  False, False, 75, 0.22),
    "j":   ("ih", "B", False, True,  False, False, 68, 0.18),
    # Monophthong vowels
    "iː":  ("ih", "B", True,  True,  False, False, 125, 0.24),
    "i":   ("ih", "B", True,  True,  False, False, 105, 0.24),
    "ɪ":   ("ih", "C", True,  True,  False, False, 88,  0.32),
    "e":   ("E",  "C", True,  True,  False, False, 100, 0.42),
    "ɛ":   ("E",  "C", True,  True,  False, False, 98,  0.52),
    "æ":   ("aa", "D", True,  True,  False, False, 118, 0.78),
    "ɑː":  ("aa", "D", True,  True,  False, False, 132, 0.86),
    "ɑ":   ("aa", "D", True,  True,  False, False, 118, 0.84),
    "a":   ("aa", "D", True,  True,  False, False, 112, 0.82),
    "ɒ":   ("oh", "E", True,  True,  False, False, 110, 0.72),
    "ɔː":  ("oh", "E", True,  True,  False, False, 130, 0.66),
    "ɔ":   ("oh", "E", True,  True,  False, False, 115, 0.64),
    "o":   ("oh", "E", True,  True,  False, False, 112, 0.54),
    "ʊ":   ("ou", "F", True,  True,  False, False, 92,  0.34),
    "uː":  ("ou", "F", True,  True,  False, False, 128, 0.28),
    "u":   ("ou", "F", True,  True,  False, False, 110, 0.28),
    "ʌ":   ("aa", "C", True,  True,  False, False, 95,  0.58),
    "ə":   ("E",  "C", True,  True,  False, False, 70,  0.36),
    "ɚ":   ("RR", "E", True,  True,  False, False, 92,  0.36),
    "ɜː":  ("RR", "E", True,  True,  False, False, 125, 0.42),
    "ɝ":   ("RR", "E", True,  True,  False, False, 120, 0.42),
    # Diphthongs
    "eɪ":  ("E",  "C", True,  True,  False, False, 132, 0.44),
    "aɪ":  ("aa", "D", True,  True,  False, False, 138, 0.76),
    "ɔɪ":  ("oh", "E", True,  True,  False, False, 136, 0.58),
    "aʊ":  ("aa", "D", True,  True,  False, False, 138, 0.72),
    "oʊ":  ("oh", "E", True,  True,  False, False, 132, 0.50),
    "əʊ":  ("oh", "E", True,  True,  False, False, 130, 0.50),
    "ɪə":  ("ih", "C", True,  True,  False, False, 128, 0.34),
    "ɛə":  ("E",  "C", True,  True,  False, False, 128, 0.50),
    "ʊə":  ("ou", "F", True,  True,  False, False, 128, 0.36),
}

# Built-in pure-Python fallback lexicon (common English words -> IPA with ˈ/ˌ stress)
BUILTIN_LEXICON: Dict[str, str] = {
    "a": "ə", "about": "əbˈaʊt", "above": "əbˈʌv", "across": "əkrˈɔːs",
    "after": "ˈæftɚ", "again": "əɡˈɛn", "against": "əɡˈɛnst", "age": "ˈeɪdʒ",
    "ago": "əɡˈoʊ", "air": "ˈɛɹ", "all": "ˈɔːl", "almost": "ˈɔːlmoʊst",
    "alone": "əlˈoʊn", "along": "əlˈɔːŋ", "already": "ɔːlɹˈɛdi", "also": "ˈɔːlsoʊ",
    "always": "ˈɔːlweɪz", "am": "æm", "among": "əmˈʌŋ", "an": "æn",
    "ancient": "ˈeɪnʃənt", "and": "ænd", "animal": "ˈænɪməl", "another": "ənˈʌðɚ",
    "answer": "ˈænsɚ", "any": "ˈɛni", "are": "ɑːɹ", "around": "əɹˈaʊnd",
    "as": "æz", "ask": "ˈæsk", "asked": "ˈæskt", "at": "æt", "away": "əwˈeɪ",
    "back": "bˈæk", "bad": "bˈæd", "be": "biː", "bear": "bˈɛɹ", "beautiful": "bjˈuːtɪfəl",
    "became": "bɪkˈeɪm", "because": "bɪkˈɔːz", "become": "bɪkˈʌm", "been": "bɪn",
    "before": "bɪfˈɔːɹ", "began": "bɪɡˈæn", "begin": "bɪɡˈɪn", "behind": "bɪhˈaɪnd",
    "being": "bˈiːɪŋ", "believe": "bɪlˈiːv", "below": "bɪlˈoʊ", "beneath": "bɪnˈiːθ",
    "best": "bˈɛst", "better": "bˈɛtɚ", "between": "bɪtwˈiːn", "beyond": "bɪjˈɑːnd",
    "big": "bˈɪɡ", "bird": "bˈɜːd", "birds": "bˈɜːdz", "black": "blˈæk",
    "blue": "blˈuː", "body": "bˈɑːdi", "book": "bˈʊk", "both": "bˈoʊθ",
    "boy": "bˈɔɪ", "brave": "bɹˈeɪv", "breath": "bɹˈɛθ", "bridge": "bɹˈɪdʒ",
    "bright": "bɹˈaɪt", "bring": "bɹˈɪŋ", "brought": "bɹˈɔːt", "build": "bˈɪld",
    "but": "bʌt", "by": "baɪ", "call": "kˈɔːl", "called": "kˈɔːld", "calm": "kˈɑːm",
    "came": "kˈeɪm", "can": "kæn", "cannot": "kˈænɑːt", "care": "kˈɛɹ",
    "carry": "kˈæɹi", "caught": "kˈɔːt", "change": "tʃˈeɪndʒ", "child": "tʃˈaɪld",
    "children": "tʃˈɪldɹən", "city": "sˈɪti", "clear": "klˈɪɹ", "clock": "klˈɑːk",
    "close": "klˈoʊz", "cloud": "klˈaʊd", "clouds": "klˈaʊdz", "cold": "kˈoʊld",
    "come": "kˈʌm", "comes": "kˈʌmz", "coming": "kˈʌmɪŋ", "could": "kʊd",
    "country": "kˈʌntɹi", "courage": "kˈɜːɪdʒ", "create": "kɹiˈeɪt", "cried": "kɹˈaɪd",
    "cross": "kɹˈɔːs", "crown": "kɹˈaʊn", "dark": "dˈɑːɹk", "darkness": "dˈɑːɹknəs",
    "dawn": "dˈɔːn", "day": "dˈeɪ", "days": "dˈeɪz", "deep": "dˈiːp",
    "did": "dɪd", "different": "dˈɪfɚənt", "distant": "dˈɪstənt", "do": "duː",
    "does": "dʌz", "dog": "dˈɔːɡ", "done": "dˈʌn", "door": "dˈɔːɹ", "down": "dˈaʊn",
    "dragon": "dɹˈæɡən", "dream": "dɹˈiːm", "dreams": "dɹˈiːmz", "drift": "dɹˈɪft",
    "each": "ˈiːtʃ", "early": "ˈɜːli", "earth": "ˈɜːθ", "east": "ˈiːst",
    "easy": "ˈiːzi", "echo": "ˈɛkoʊ", "edge": "ˈɛdʒ", "eight": "ˈeɪt",
    "else": "ˈɛls", "empty": "ˈɛmpti", "end": "ˈɛnd", "english": "ˈɪŋɡlɪʃ",
    "enough": "ɪnˈʌf", "enter": "ˈɛntɚ", "even": "ˈiːvən", "evening": "ˈiːvnɪŋ",
    "ever": "ˈɛvɚ", "every": "ˈɛvɹi", "everything": "ˈɛvɹiθɪŋ", "eye": "ˈaɪ",
    "eyes": "ˈaɪz", "face": "fˈeɪs", "fall": "fˈɔːl", "family": "fˈæməli",
    "far": "fˈɑːɹ", "fast": "fˈæst", "father": "fˈɑːðɚ", "fear": "fˈɪɹ",
    "feel": "fˈiːl", "feet": "fˈiːt", "fell": "fˈɛl", "felt": "fˈɛlt",
    "few": "fjˈuː", "field": "fˈiːld", "fields": "fˈiːldz", "find": "fˈaɪnd",
    "fine": "fˈaɪn", "fire": "fˈaɪɚ", "first": "fˈɜːst", "five": "fˈaɪv",
    "flame": "flˈeɪm", "flew": "flˈuː", "floor": "flˈɔːɹ", "flow": "flˈoʊ",
    "flower": "flˈaʊɚ", "fly": "flˈaɪ", "fog": "fˈɔːɡ", "follow": "fˈɑːloʊ",
    "food": "fˈuːd", "foot": "fˈʊt", "for": "fɔːɹ", "forest": "fˈɔːɹɪst",
    "forever": "fɔːɹˈɛvɚ", "forget": "fɚɡˈɛt", "format": "fˈɔːɹmæt", "found": "fˈaʊnd",
    "four": "fˈɔːɹ", "fox": "fˈɑːks", "free": "fɹˈiː", "friend": "fɹˈɛnd",
    "friends": "fɹˈɛndz", "from": "fɹʌm", "full": "fˈʊl", "future": "fjˈuːtʃɚ",
    "garden": "ɡˈɑːɹdən", "gate": "ɡˈeɪt", "gave": "ɡˈeɪv", "gentle": "dʒˈɛntəl",
    "get": "ɡˈɛt", "giant": "dʒˈaɪənt", "girl": "ɡˈɜːl", "give": "ɡˈɪv",
    "given": "ɡˈɪvən", "glass": "ɡlˈæs", "glow": "ɡlˈoʊ", "glowing": "ɡlˈoʊɪŋ",
    "go": "ɡˈoʊ", "goes": "ɡˈoʊz", "going": "ɡˈoʊɪŋ", "gold": "ɡˈoʊld",
    "golden": "ɡˈoʊldən", "gone": "ɡˈɔːn", "good": "ɡˈʊd", "got": "ɡˈɑːt",
    "great": "ɡɹˈeɪt", "green": "ɡɹˈiːn", "grew": "ɡɹˈuː", "ground": "ɡɹˈaʊnd",
    "grow": "ɡɹˈoʊ", "had": "hæd", "half": "hˈæf", "hand": "hˈænd", "hands": "hˈændz",
    "harbor": "hˈɑːɹbɚ", "hard": "hˈɑːɹd", "has": "hæz", "have": "hæv",
    "he": "hiː", "head": "hˈɛd", "hear": "hˈɪɹ", "heard": "hˈɜːd", "heart": "hˈɑːɹt",
    "heavy": "hˈɛvi", "held": "hˈɛld", "hello": "həlˈoʊ", "help": "hˈɛlp",
    "her": "hɚ", "here": "hˈɪɹ", "hidden": "hˈɪdən", "high": "hˈaɪ", "hill": "hˈɪl",
    "him": "hɪm", "himself": "hɪmsˈɛlf", "his": "hɪz", "history": "hˈɪstɚi",
    "hold": "hˈoʊld", "home": "hˈoʊm", "hope": "hˈoʊp", "horse": "hˈɔːɹs",
    "hour": "ˈaʊɚ", "hours": "ˈaʊɚz", "house": "hˈaʊs", "how": "hˈaʊ",
    "human": "hjˈuːmən", "hundred": "hˈʌndɹəd", "hunter": "hˈʌntɚ", "i": "aɪ",
    "ice": "ˈaɪs", "idea": "aɪdˈiːə", "if": "ɪf", "in": "ɪn", "inside": "ɪnsˈaɪd",
    "into": "ˈɪntuː", "is": "ɪz", "island": "ˈaɪlənd", "it": "ɪt", "its": "ɪts",
    "journey": "dʒˈɜːni", "joy": "dʒˈɔɪ", "just": "dʒʌst", "keep": "kˈiːp",
    "kept": "kˈɛpt", "key": "kˈiː", "kind": "kˈaɪnd", "king": "kˈɪŋ",
    "knew": "njˈuː", "know": "nˈoʊ", "known": "nˈoʊn", "lake": "lˈeɪk",
    "lamp": "lˈæmp", "land": "lˈænd", "language": "lˈæŋɡwɪdʒ", "lantern": "lˈæntɚn",
    "large": "lˈɑːɹdʒ", "last": "lˈæst", "late": "lˈeɪt", "later": "lˈeɪtɚ",
    "laugh": "lˈæf", "laughed": "lˈæft", "lead": "lˈiːd", "leaf": "lˈiːf",
    "learn": "lˈɜːn", "leave": "lˈiːv", "leaves": "lˈiːvz", "left": "lˈɛft",
    "let": "lˈɛt", "letter": "lˈɛtɚ", "life": "lˈaɪf", "light": "lˈaɪt",
    "lighthouse": "lˈaɪthaʊs", "like": "lˈaɪk", "line": "lˈaɪn", "listen": "lˈɪsən",
    "little": "lˈɪtəl", "live": "lˈɪv", "lived": "lˈɪvd", "long": "lˈɔːŋ",
    "look": "lˈʊk", "looked": "lˈʊkt", "lost": "lˈɔːst", "loud": "lˈaʊd",
    "love": "lˈʌv", "low": "lˈoʊ", "made": "mˈeɪd", "magic": "mˈædʒɪk",
    "make": "mˈeɪk", "man": "mˈæn", "many": "mˈɛni", "map": "mˈæp",
    "may": "meɪ", "me": "miː", "mean": "mˈiːn", "men": "mˈɛn", "might": "mˈaɪt",
    "mile": "mˈaɪl", "mind": "mˈaɪnd", "minute": "mˈɪnɪt", "mist": "mˈɪst",
    "moment": "mˈoʊmənt", "moon": "mˈuːn", "moonlight": "mˈuːnlaɪt", "more": "mˈɔːɹ",
    "morning": "mˈɔːɹnɪŋ", "most": "mˈoʊst", "mother": "mˈʌðɚ", "mountain": "mˈaʊntən",
    "mountains": "mˈaʊntənz", "mouth": "mˈaʊθ", "move": "mˈuːv", "much": "mˈʌtʃ",
    "music": "mjˈuːzɪk", "must": "mʌst", "my": "maɪ", "name": "nˈeɪm",
    "near": "nˈɪɹ", "need": "nˈiːd", "net": "nˈɛt", "never": "nˈɛvɚ",
    "new": "njˈuː", "next": "nˈɛkst", "night": "nˈaɪt", "nine": "nˈaɪn",
    "no": "noʊ", "north": "nˈɔːɹθ", "not": "nɑːt", "nothing": "nˈʌθɪŋ",
    "now": "nˈaʊ", "number": "nˈʌmbɚ", "ocean": "ˈoʊʃən", "of": "ʌv",
    "off": "ɔːf", "often": "ˈɔːfən", "oh": "ˈoʊ", "old": "ˈoʊld", "on": "ɑːn",
    "once": "wˈʌns", "one": "wˈʌn", "only": "ˈoʊnli", "open": "ˈoʊpən",
    "opened": "ˈoʊpənd", "or": "ɔːɹ", "order": "ˈɔːɹdɚ", "other": "ˈʌðɚ",
    "our": "aʊɚ", "out": "aʊt", "outside": "aʊtsˈaɪd", "over": "ˈoʊvɚ",
    "own": "ˈoʊn", "page": "pˈeɪdʒ", "paper": "pˈeɪpɚ", "part": "pˈɑːɹt",
    "partridge": "pˈɑːɹtɹɪdʒ", "pass": "pˈæs", "passed": "pˈæst", "past": "pˈæst",
    "path": "pˈæθ", "pause": "pˈɔːz", "peace": "pˈiːs", "people": "pˈiːpəl",
    "perhaps": "pɚhˈæps", "person": "pˈɜːsən", "phoneme": "fˈoʊniːm", "picture": "pˈɪktʃɚ",
    "pitch": "pˈɪtʃ", "place": "pˈleɪs", "play": "plˈeɪ", "please": "plˈiːz",
    "point": "pˈɔɪnt", "power": "pˈaʊɚ", "promise": "pɹˈɑːmɪs", "put": "pˈʊt",
    "queen": "kwˈiːn", "question": "kwˈɛstʃən", "quick": "kwˈɪk", "quickly": "kwˈɪkli",
    "quiet": "kwˈaɪət", "quietly": "kwˈaɪətli", "rain": "ɹˈeɪn", "ran": "ɹˈæn",
    "reach": "ɹˈiːtʃ", "reached": "ɹˈiːtʃt", "read": "ɹˈiːd", "ready": "ɹˈɛdi",
    "real": "ɹˈiːəl", "really": "ɹˈɪli", "red": "ɹˈɛd", "remember": "ɹɪmˈɛmbɚ",
    "rest": "ɹˈɛst", "return": "ɹɪtˈɜːn", "rhythm": "ɹˈɪðəm", "right": "ɹˈaɪt",
    "ring": "ɹˈɪŋ", "rise": "ɹˈaɪz", "river": "ɹˈɪvɚ", "road": "ɹˈoʊd",
    "rock": "ɹˈɑːk", "room": "ɹˈuːm", "rose": "ɹˈoʊz", "round": "ɹˈaʊnd",
    "run": "ɹˈʌn", "running": "ɹˈʌnɪŋ", "safe": "sˈeɪf", "said": "sˈɛd",
    "sail": "sˈeɪl", "same": "sˈeɪm", "sand": "sˈænd", "sang": "sˈæŋ",
    "sat": "sˈæt", "save": "sˈeɪv", "saw": "sˈɔː", "say": "sˈeɪ", "says": "sˈɛz",
    "sea": "sˈiː", "search": "sˈɜːtʃ", "second": "sˈɛkənd", "secret": "sˈiːkɹɪt",
    "see": "sˈiː", "seem": "sˈiːm", "seemed": "sˈiːmd", "seen": "sˈiːn",
    "self": "sˈɛlf", "send": "sˈɛnd", "sense": "sˈɛns", "set": "sˈɛt",
    "seven": "sˈɛvən", "several": "sˈɛvɚəl", "shadow": "ʃˈædoʊ", "shadows": "ʃˈædoʊz",
    "shall": "ʃæl", "shape": "ʃˈeɪp", "she": "ʃiː", "shine": "ʃˈaɪn",
    "shining": "ʃˈaɪnɪŋ", "ship": "ʃˈɪp", "shore": "ʃˈɔːɹ", "short": "ʃˈɔːɹt",
    "should": "ʃʊd", "show": "ʃˈoʊ", "side": "sˈaɪd", "sign": "sˈaɪn",
    "silence": "sˈaɪləns", "silent": "sˈaɪlənt", "silver": "sˈɪlvɚ", "simple": "sˈɪmpəl",
    "since": "sˈɪns", "sing": "sˈɪŋ", "singing": "sˈɪŋɪŋ", "six": "sˈɪks",
    "sky": "skˈaɪ", "sleep": "slˈiːp", "slow": "slˈoʊ", "slowly": "slˈoʊli",
    "small": "smˈɔːl", "smile": "smˈaɪl", "smiled": "smˈaɪld", "smoke": "smˈoʊk",
    "snow": "snˈoʊ", "so": "soʊ", "soft": "sˈɔːft", "softly": "sˈɔːftli",
    "some": "sˈʌm", "someone": "sˈʌmwʌn", "something": "sˈʌmθɪŋ", "sometimes": "sˈʌmtaɪmz",
    "song": "sˈɔːŋ", "soon": "sˈuːn", "sound": "sˈaʊnd", "sounds": "sˈaʊndz",
    "south": "sˈaʊθ", "space": "spˈeɪs", "spare": "spˈɛɹ", "spark": "spˈɑːɹk",
    "speak": "spˈiːk", "speaking": "spˈiːkɪŋ", "speech": "spˈiːtʃ", "speed": "spˈiːd",
    "spirit": "spˈɪɹɪt", "spoke": "spˈoʊk", "stand": "stˈænd", "star": "stˈɑːɹ",
    "stars": "stˈɑːɹz", "start": "stˈɑːɹt", "state": "stˈeɪt", "stay": "stˈeɪ",
    "step": "stˈɛp", "still": "stˈɪl", "stone": "stˈoʊn", "stood": "stˈʊd",
    "stop": "stˈɑːp", "stopped": "stˈɑːpt", "storm": "stˈɔːɹm", "story": "stˈɔːɹi",
    "strange": "stɹˈeɪndʒ", "stream": "stɹˈiːm", "street": "stɹˈiːt", "strong": "stɹˈɔːŋ",
    "such": "sˈʌtʃ", "sudden": "sˈʌdən", "suddenly": "sˈʌdənli", "summer": "sˈʌmɚ",
    "sun": "sˈʌn", "sunlight": "sˈʌnlaɪt", "sure": "ʃˈʊɹ", "sweet": "swˈiːt",
    "swift": "swˈɪft", "syllable": "sˈɪləbəl", "system": "sˈɪstəm", "table": "tˈeɪbəl",
    "take": "tˈeɪk", "taken": "tˈeɪkən", "tale": "tˈeɪl", "talk": "tˈɔːk",
    "tall": "tˈɔːl", "tell": "tˈɛl", "ten": "tˈɛn", "text": "tˈɛkst",
    "than": "ðæn", "thank": "θˈæŋk", "that": "ðæt", "the": "ðə", "their": "ðɛɹ",
    "them": "ðɛm", "themselves": "ðɛmsˈɛlvz", "then": "ðɛn", "there": "ðɛɹ",
    "these": "ðiːz", "they": "ðeɪ", "thing": "θˈɪŋ", "things": "θˈɪŋz",
    "think": "θˈɪŋk", "third": "θˈɜːd", "this": "ðɪs", "those": "ðoʊz",
    "though": "ðoʊ", "thought": "θˈɔːt", "thousand": "θˈaʊzənd", "three": "θɹˈiː",
    "through": "θɹˈuː", "thunder": "θˈʌndɚ", "time": "tˈaɪm", "tiny": "tˈaɪni",
    "to": "tuː", "today": "tədˈeɪ", "together": "təɡˈɛðɚ", "told": "tˈoʊld",
    "tomorrow": "təmˈɑːɹoʊ", "tone": "tˈoʊn", "too": "tuː", "took": "tˈʊk",
    "top": "tˈɑːp", "toward": "tɔːɹd", "tower": "tˈaʊɚ", "town": "tˈaʊn",
    "trail": "tɹˈeɪl", "travel": "tɹˈævəl", "traveler": "tɹˈævəlɚ", "tree": "tɹˈiː",
    "trees": "tɹˈiːz", "true": "tɹˈuː", "trust": "tɹˈʌst", "truth": "tɹˈuːθ",
    "try": "tɹˈaɪ", "turn": "tˈɜːn", "turned": "tˈɜːnd", "two": "tˈuː",
    "under": "ˈʌndɚ", "understand": "ˌʌndɚstˈænd", "until": "ʌntˈɪl", "up": "ʌp",
    "upon": "əpˈɑːn", "us": "ʌs", "use": "jˈuːz", "used": "jˈuːzd", "valley": "vˈæli",
    "very": "vˈɛɹi", "village": "vˈɪlɪdʒ", "viseme": "vˈɪziːm", "voice": "vˈɔɪs",
    "voices": "vˈɔɪsɪz", "voxtraml": "vˈɑːkstɹəmɛl", "wait": "wˈeɪt", "waited": "wˈeɪtɪd",
    "walk": "wˈɔːk", "walked": "wˈɔːkt", "wall": "wˈɔːl", "want": "wˈɑːnt",
    "wanted": "wˈɑːntɪd", "warm": "wˈɔːɹm", "was": "wʌz", "watch": "wˈɑːtʃ",
    "water": "wˈɔːtɚ", "wave": "wˈeɪv", "waves": "wˈeɪvz", "way": "wˈeɪ",
    "we": "wiː", "wear": "wˈɛɹ", "weather": "wˈɛðɚ", "week": "wˈiːk",
    "welcome": "wˈɛlkəm", "well": "wˈɛl", "went": "wˈɛnt", "were": "wɜː",
    "west": "wˈɛst", "what": "wʌt", "when": "wɛn", "where": "wɛɹ",
    "whether": "wˈɛðɚ", "which": "wɪtʃ", "while": "wˈaɪl", "whisper": "wˈɪspɚ",
    "whispered": "wˈɪspɚd", "white": "wˈaɪt", "who": "huː", "whole": "hˈoʊl",
    "why": "waɪ", "wide": "wˈaɪd", "wild": "wˈaɪld", "will": "wɪl",
    "wind": "wˈɪnd", "window": "wˈɪndoʊ", "wings": "wˈɪŋz", "winter": "wˈɪntɚ",
    "wise": "wˈaɪz", "wish": "wˈɪʃ", "with": "wɪð", "within": "wɪðˈɪn",
    "without": "wɪðˈaʊt", "wolf": "wˈʊlf", "woman": "wˈʊmən", "wonder": "wˈʌndɚ",
    "wood": "wˈʊd", "woods": "wˈʊdz", "word": "wˈɜːd", "words": "wˈɜːdz",
    "work": "wˈɜːk", "world": "wˈɜːld", "would": "wʊd", "write": "ɹˈaɪt",
    "wrong": "ɹˈɔːŋ", "year": "jˈɪɹ", "years": "jˈɪɹz", "yellow": "jˈɛloʊ",
    "yes": "jˈɛs", "yet": "jɛt", "you": "juː", "young": "jˈʌŋ", "your": "jɔːɹ",
    "zero": "zˈɪɹoʊ",
    "baby": "bˈeɪbi",
    "maybe": "mˈeɪbi",
    "pop": "pˈɑp",
    "bubble": "bˈʌbəl",
    "feathers": "fˈɛðɚz",
    "moons": "mˈuːnz",
    "sells": "sˈɛlz",
    "shiny": "ʃˈaɪni",
    "shoes": "ʃˈuːz",
}

MULTI_CHAR_PHONEMES = sorted(
    [k for k in PHONEME_INFO.keys() if len(k) > 1],
    key=len,
    reverse=True,
)


def g2p_fallback(word: str) -> str:
    """Pure-Python English grapheme-to-phoneme rule engine for unknown words."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return "ə"
    if w in BUILTIN_LEXICON:
        return BUILTIN_LEXICON[w]

    # Check common inflections of lexicon words
    for suf, ipa_suf in (("ing", "ɪŋ"), ("ed", "d"), ("es", "ɪz"), ("s", "z"), ("ly", "li"), ("er", "ɚ")):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            stem = w[: -len(suf)]
            if stem in BUILTIN_LEXICON:
                return BUILTIN_LEXICON[stem] + ipa_suf
            if (stem + "e") in BUILTIN_LEXICON:
                return BUILTIN_LEXICON[stem + "e"] + ipa_suf

    out: List[str] = []
    i = 0
    n = len(w)
    magic_e = n >= 4 and w.endswith("e") and w[-2] not in "aeiouy" and w[-3] in "aeiou"

    while i < n:
        rem = w[i:]
        if rem.startswith("tion"):
            out.extend(["ʃ", "ə", "n"]); i += 4; continue
        if rem.startswith("sion"):
            out.extend(["ʒ", "ə", "n"]); i += 4; continue
        if rem.startswith("ough"):
            out.append("oʊ"); i += 4; continue
        if rem.startswith("igh"):
            out.append("aɪ"); i += 3; continue
        if rem.startswith("tch"):
            out.append("tʃ"); i += 3; continue
        if rem.startswith("dge"):
            out.append("dʒ"); i += 3; continue
        if rem.startswith("ous") and i + 3 == n:
            out.extend(["ə", "s"]); i += 3; continue
        if rem.startswith("ing") and i + 3 == n:
            out.extend(["ɪ", "ŋ"]); i += 3; continue
        if rem.startswith("sh"):
            out.append("ʃ"); i += 2; continue
        if rem.startswith("ch"):
            out.append("tʃ"); i += 2; continue
        if rem.startswith("th"):
            out.append("ð" if i == 0 and n <= 4 else "θ"); i += 2; continue
        if rem.startswith("ph"):
            out.append("f"); i += 2; continue
        if rem.startswith("wh"):
            out.append("w"); i += 2; continue
        if rem.startswith("ng"):
            out.append("ŋ"); i += 2; continue
        if rem.startswith("ck"):
            out.append("k"); i += 2; continue
        if rem.startswith("qu"):
            out.extend(["k", "w"]); i += 2; continue
        if rem.startswith("kn") and i == 0:
            out.append("n"); i += 2; continue
        if rem.startswith("wr") and i == 0:
            out.append("ɹ"); i += 2; continue
        # Vowel teams
        if rem.startswith(("ee", "ea")):
            out.append("iː"); i += 2; continue
        if rem.startswith("oo"):
            out.append("uː"); i += 2; continue
        if rem.startswith(("ou", "ow")):
            out.append("aʊ" if rem.startswith("ou") else "oʊ"); i += 2; continue
        if rem.startswith(("ai", "ay")):
            out.append("eɪ"); i += 2; continue
        if rem.startswith("oa"):
            out.append("oʊ"); i += 2; continue
        if rem.startswith(("oi", "oy")):
            out.append("ɔɪ"); i += 2; continue
        if rem.startswith(("au", "aw")):
            out.append("ɔː"); i += 2; continue
        if rem.startswith(("ar",)):
            out.extend(["ɑː", "ɹ"]); i += 2; continue
        if rem.startswith(("er", "ir", "ur")):
            out.append("ɚ" if i + 2 == n else "ɜː"); i += 2; continue
        if rem.startswith("or"):
            out.extend(["ɔː", "ɹ"]); i += 2; continue

        ch = w[i]
        # Skip duplicate consonants
        if i + 1 < n and w[i + 1] == ch and ch not in "aeiou":
            i += 1
            continue
        # Silent trailing e
        if ch == "e" and i == n - 1 and n > 2:
            i += 1
            continue

        is_long = magic_e and i == n - 3
        if ch == "a":
            out.append("eɪ" if is_long else "æ")
        elif ch == "e":
            out.append("iː" if is_long else "ɛ")
        elif ch == "i":
            out.append("aɪ" if is_long else "ɪ")
        elif ch == "o":
            out.append("oʊ" if is_long else "ɑ")
        elif ch == "u":
            out.append("uː" if is_long else "ʌ")
        elif ch == "y":
            out.append("j" if i == 0 else ("i" if i == n - 1 else "ɪ"))
        elif ch == "c":
            nxt = w[i + 1] if i + 1 < n else ""
            out.append("s" if nxt in "eiy" else "k")
        elif ch == "g":
            nxt = w[i + 1] if i + 1 < n else ""
            out.append("dʒ" if nxt in "eiy" else "ɡ")
        elif ch == "x":
            out.extend(["k", "s"])
        elif ch == "r":
            out.append("ɹ")
        elif ch in "bdfhklmnpstvwz":
            out.append(ch)
        elif ch == "j":
            out.append("dʒ")
        elif ch == "q":
            out.append("k")
        i += 1

    if not out:
        return "ə"
    # Insert primary stress before first vowel if none present
    return "ˈ" + "".join(out)


def batch_espeak_ipa(words: List[str]) -> Optional[List[str]]:
    """Run espeak-ng once to get English IPA for a list of words."""
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak or not words:
        return None
    try:
        clean_words = [re.sub(r"[^A-Za-z']", "", w) or "a" for w in words]
        payload = "\n".join(clean_words) + "\n"
        res = subprocess.run(
            [espeak, "-v", "en-us", "--ipa", "-q", "--stdin"],
            input=payload,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res.returncode != 0:
            return None
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip() != ""]
        if len(lines) != len(clean_words):
            # Fallback to per-word if line count mismatched
            out = []
            for cw in clean_words:
                r2 = subprocess.run(
                    [espeak, "-v", "en-us", "--ipa", "-q", cw],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                out.append(r2.stdout.strip().replace("\n", "") if r2.returncode == 0 else g2p_fallback(cw))
            return out
        return lines
    except Exception:
        return None


def normalize_espeak_ipa(raw: str) -> str:
    """Normalize espeak-ng IPA output into our canonical IPA inventory."""
    s = raw.strip()
    # Remove tie bars, zero-width chars, syllabic marks
    for ch in ("\u0361", "\u035c", "\u200d", "\u0329", "\u032f", "ˈˈ", "ˌˌ"):
        s = s.replace(ch, "")
    replacements = [
        ("g", "ɡ"),
        ("r", "ɹ"),
        ("ᵻ", "ɪ"),
        ("ɐ", "ʌ"),
        ("ɜ", "ɜː"),
        ("ɜːː", "ɜː"),
        ("ɑːː", "ɑː"),
        ("iːː", "iː"),
        ("uːː", "uː"),
        ("ɔːː", "ɔː"),
        ("oː", "oʊ"),
        ("eː", "eɪ"),
        ("əl", "əl"),
        ("n̩", "ən"),
        ("l̩", "əl"),
        ("m̩", "əm"),
    ]
    for old, new in replacements:
        s = s.replace(old, new)
    return s


def tokenize_ipa(ipa_str: str) -> List[Tuple[str, int]]:
    """
    Parse an IPA string into a list of (phoneme, stress_marker) tuples.
    stress_marker is 1 if preceded by ˈ, 2 if preceded by ˌ, else 0.
    """
    tokens: List[Tuple[str, int]] = []
    i = 0
    n = len(ipa_str)
    pending_stress = 0
    while i < n:
        ch = ipa_str[i]
        if ch == "ˈ":
            pending_stress = 1
            i += 1
            continue
        if ch == "ˌ":
            pending_stress = 2
            i += 1
            continue
        if ch in " .-_ː|‖":
            i += 1
            continue

        matched = None
        for mc in MULTI_CHAR_PHONEMES:
            if ipa_str.startswith(mc, i):
                matched = mc
                break
        if matched is None:
            if ch in PHONEME_INFO:
                matched = ch
            else:
                # Map uncommon IPA symbols gracefully
                fallback_map = {
                    "ɡ": "ɡ", "ɹ": "ɹ", "ɫ": "l", "ɾ": "ɾ", "ʔ": "ʔ",
                    "ɒ": "ɒ", "ɜ": "ɜː", "ɚ": "ɚ", "ɝ": "ɝ", "ɐ": "ʌ",
                }
                matched = fallback_map.get(ch)
        if matched:
            tokens.append((matched, pending_stress))
            pending_stress = 0
            i += len(matched)
        else:
            i += 1

    if not tokens:
        tokens.append(("ə", 0))
    return tokens


def syllabify_tokens(tokens: List[Tuple[str, int]], word_text: str) -> List[Tuple[List[str], int, str]]:
    """
    Group IPA tokens into syllables around vowel nuclei.
    Returns list of (phoneme_list, stress_level, approx_orthographic_text).
    """
    vowel_indices = [idx for idx, (ph, _) in enumerate(tokens) if PHONEME_INFO[ph][2]]
    if not vowel_indices:
        stress = max((st for _, st in tokens), default=0)
        return [([ph for ph, _ in tokens], stress, word_text)]

    syllables_toks: List[List[Tuple[str, int]]] = []
    start = 0
    for vi_pos, v_idx in enumerate(vowel_indices):
        if vi_pos == len(vowel_indices) - 1:
            syllables_toks.append(tokens[start:])
        else:
            next_v = vowel_indices[vi_pos + 1]
            inter = next_v - v_idx - 1
            if inter <= 0:
                split = v_idx + 1
            elif inter == 1:
                # Maximal onset: single intervocalic consonant starts next syllable
                split = v_idx + 1
            else:
                # Split cluster: keep first consonant as coda, rest as onset
                split = v_idx + 2
            syllables_toks.append(tokens[start:split])
            start = split

    # Propagate stress per syllable; ensure content words have at least one stressed syllable
    result: List[Tuple[List[str], int, str]] = []
    clean_text = re.sub(r"[^A-Za-z']", "", word_text) or word_text
    num_syl = len(syllables_toks)
    # Approximate orthographic slice for each syllable
    total_ph = sum(len(s) for s in syllables_toks)
    pos = 0
    for idx, stoks in enumerate(syllables_toks):
        st = 0
        for _, s_val in stoks:
            if s_val == 1:
                st = 1
                break
            if s_val == 2 and st == 0:
                st = 2
        if idx == num_syl - 1:
            syl_txt = clean_text[pos:] or clean_text
        else:
            chunk = max(1, round(len(clean_text) * len(stoks) / max(1, total_ph)))
            syl_txt = clean_text[pos : pos + chunk] or clean_text[-1:]
            pos = min(len(clean_text) - 1, pos + chunk)
        result.append(([ph for ph, _ in stoks], st, syl_txt))

    if num_syl > 0 and all(st == 0 for _, st, _ in result) and clean_text.lower() not in FUNCTION_WORDS:
        phs, _, stxt = result[0]
        result[0] = (phs, 1, stxt)
    return result



VOWELS = {k for k, v in PHONEME_INFO.items() if v[2]}
UNVOICED = {k for k, v in PHONEME_INFO.items() if not v[3]}
NASALS = {k for k, v in PHONEME_INFO.items() if v[4]}
BILABIAL_SEALS = {k for k, v in PHONEME_INFO.items() if v[5]}
VOWEL_JAW = {k: v[7] for k, v in PHONEME_INFO.items() if v[2]}

def ipa_to_viseme(ph: str, viseme_set: str) -> str:
    info = PHONEME_INFO.get(ph)
    if not info:
        return "sil" if viseme_set == "oculus-15" else "X"
    return info[0] if viseme_set == "oculus-15" else info[1]

def phoneme_base_duration_ms(ph: str, stress: int, is_final_syl: bool) -> float:
    info = PHONEME_INFO.get(ph)
    base = float(info[6]) if info else 65.0
    is_v = info[2] if info else False
    if is_v:
        if stress == 1:
            base *= 1.18
        elif stress == 2:
            base *= 1.04
        else:
            base *= 0.78
        if is_final_syl:
            base *= 1.15
    elif is_final_syl:
        base *= 1.06
    return base


# ==================== American English Text Normalization ====================

_ONES = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

def _int_to_words(n: int) -> str:
    if n < 0:
        return "minus " + _int_to_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, r = divmod(n, 10)
        return _TENS[t] + (f" {_ONES[r]}" if r else "")
    if n < 1000:
        h, r = divmod(n, 100)
        return f"{_ONES[h]} hundred" + (f" {_int_to_words(r)}" if r else "")
    if 1900 <= n <= 2099:
        hi, lo = divmod(n, 100)
        if lo == 0:
            return f"{_int_to_words(hi)} hundred"
        if lo < 10:
            return f"{_int_to_words(hi)} oh {_ONES[lo]}"
        return f"{_int_to_words(hi)} {_int_to_words(lo)}"
    if n < 1_000_000:
        th, r = divmod(n, 1000)
        return f"{_int_to_words(th)} thousand" + (f" {_int_to_words(r)}" if r else "")
    return " ".join(_ONES[int(d)] for d in str(n))

_LETTER_ACRONYMS = {
    "API": "A P I", "URL": "U R L", "HTTP": "H T T P", "HTTPS": "H T T P S",
    "TTS": "T T S", "ASR": "A S R", "CPU": "C P U", "GPU": "G P U",
    "XML": "X M L", "XSD": "X S D", "CLI": "C L I", "DSP": "D S P",
    "USA": "U S A", "US": "U S", "UK": "U K", "AI": "A I", "ML": "M L",
    "IPA": "I P A", "RMS": "R M S", "PCM": "P C M", "WAV": "wave",
    "F0": "F zero", "SQL": "S Q L", "SDK": "S D K", "UI": "U I",
}

def normalize_american_english(text: str) -> str:
    """Expand decimals, percentages, years, units, and letter acronyms before clause splitting."""
    # Preserve paragraph breaks with a sentinel token
    s = re.sub(r"\r\n?", "\n", text.strip())
    s = re.sub(r"\n\s*\n+", " <PARA> ", s)
    s = re.sub(r"\s+", " ", s)

    # Units with numbers
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*kHz\b", lambda m: f"{m.group(1)} kilohertz", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*Hz\b", lambda m: f"{m.group(1)} hertz", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*ms\b", lambda m: f"{m.group(1)} milliseconds", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*dB\b", lambda m: f"{m.group(1)} decibels", s)
    s = re.sub(r"\b(\d+(?:\.\d+)?)\s*%", lambda m: f"{m.group(1)} percent", s)

    # Decimal numbers (e.g., 99.4 -> ninety nine point four) so '.' never triggers sentence break
    def _dec_repl(m: re.Match) -> str:
        whole = _int_to_words(int(m.group(1)))
        frac = " ".join(_ONES[int(ch)] for ch in m.group(2))
        return f"{whole} point {frac}"
    s = re.sub(r"\b(\d+)\.(\d+)\b", _dec_repl, s)

    # Plain integers
    s = re.sub(r"\b(\d+)\b", lambda m: _int_to_words(int(m.group(1))), s)

    # Common letter-by-letter acronyms
    def _acr_repl(m: re.Match) -> str:
        tok = m.group(0)
        return _LETTER_ACRONYMS.get(tok, tok)
    s = re.sub(r"\b[A-Z][A-Z0-9]{1,5}\b", _acr_repl, s)
    return s


# ==================== Prosodic Data Structures ====================

@dataclass
class PhonemeSpan:
    ipa: str
    start_ms: int
    end_ms: int
    viseme: str
    weight: float
    attack_ms: int
    release_ms: int
    seal: bool
    voiced: bool
    nasal: bool
    is_vowel: bool
    jaw_open: float
    emphasis: float
    stress: int


@dataclass
class SyllableSpan:
    text: str
    syllabic: str
    start_ms: int
    end_ms: int
    stress: int
    emphasis: float
    pitch_accent: str
    pitch_offset_st: float = 0.0
    duration_scale: float = 1.0
    gain_db: float = 0.0
    phonemes: List[PhonemeSpan] = field(default_factory=list)


@dataclass
class WordSpan:
    text: str
    start_ms: int
    end_ms: int
    emphasis: float
    emphasis_level: str
    prominence: str
    pitch_accent: str = "none"
    pitch_offset_st: float = 0.0
    duration_scale: float = 1.0
    gain_db: float = 0.0
    syllables: List[SyllableSpan] = field(default_factory=list)


@dataclass
class PhraseSpan:
    pid: str
    start_ms: int
    end_ms: int
    delivery: str
    phrase_type: str
    boundary_tone: str
    break_after: str
    tempo_scale: float = 1.0
    pitch_register_shift_st: float = 0.0
    declination_st: float = -2.2
    pre_boundary_lengthening: float = 1.20
    energy_db: float = 0.0
    is_question: bool = False
    is_exclamation: bool = False
    words: List[WordSpan] = field(default_factory=list)
    inline_breaks: Dict[int, Tuple[int, int]] = field(default_factory=dict)  # word_idx_after -> (start_ms, end_ms)


@dataclass
class TrackItem:
    kind: str  # "phrase" | "pause" | "break" | "event"
    start_ms: int
    end_ms: int
    phrase: Optional[PhraseSpan] = None
    pause_type: str = "silence"
    pause_mouth: str = "relaxed"
    break_index: str = "3"
    break_strength: str = "medium"
    boundary_tone: str = ""
    breath: bool = False
    event_type: str = "breath"
    event_mouth: str = "open"
    event_intensity: float = 0.4


@dataclass
class ClauseSpec:
    text: str
    punct: str
    phrase_type: str
    boundary_tone: str
    break_after: str
    pause_ms: int
    pause_type: str
    break_strength: str
    is_parenthetical: bool = False
    breath_after: bool = False


_WH_STARTERS = {"what", "where", "when", "why", "who", "whom", "whose", "which", "how"}
_TAG_PATTERNS = re.compile(
    r"\b(?:didn't|doesn't|don't|isn't|aren't|wasn't|weren't|won't|wouldn't|can't|couldn't|haven't|hasn't|hadn't|shouldn't|right)\s+(?:you|he|she|it|we|they|there)\s*$",
    re.IGNORECASE,
)


def parse_prosodic_clauses(text: str) -> List[ClauseSpec]:
    """
    Parse normalized American English text into linguistically classified prosodic clauses
    (statements, yes/no vs wh vs tag questions, exclamations, list items, parentheticals,
    ellipsis dramatic pauses, and paragraph breaks).
    """
    norm = normalize_american_english(text)
    if not norm:
        return []

    # First split on paragraph sentinels
    paragraphs = [p.strip() for p in norm.split("<PARA>") if p.strip()]
    clauses: List[ClauseSpec] = []

    for p_idx, para in enumerate(paragraphs):
        # Mark em-dash or parenthesized asides cleanly
        # Replace "— ... —" or "( ... )" with tagged segments
        raw_segs: List[Tuple[str, bool]] = []
        pos = 0
        for m in re.finditer(r"(?:—([^—]+)—|\(([^)]+)\))", para):
            if m.start() > pos:
                before = para[pos:m.start()].strip()
                if before:
                    raw_segs.append((before, False))
            aside = (m.group(1) or m.group(2) or "").strip()
            if aside:
                raw_segs.append((aside, True))
            pos = m.end()
        if pos < len(para):
            tail = para[pos:].strip()
            if tail:
                raw_segs.append((tail, False))

        para_clauses: List[ClauseSpec] = []
        for seg_text, is_paren in raw_segs:
            if is_paren:
                # Keep short parentheticals together or split gently on internal commas
                para_clauses.append(ClauseSpec(
                    text=seg_text,
                    punct="—",
                    phrase_type="parenthetical",
                    boundary_tone="L-H%",
                    break_after="2",
                    pause_ms=130,
                    pause_type="silence",
                    break_strength="weak",
                    is_parenthetical=True,
                    breath_after=False,
                ))
                continue

            # Split on ellipsis, sentence-final punctuation, or clause punctuation
            parts = re.split(r"(\.\.\.|…|[.!?]+|[,;:])", seg_text)
            i = 0
            while i < len(parts):
                seg = parts[i].strip()
                punct = ""
                if i + 1 < len(parts) and re.fullmatch(r"\.\.\.|…|[.!?]+|[,;:]", parts[i + 1]):
                    punct = parts[i + 1]
                    i += 2
                else:
                    i += 1
                if not seg:
                    continue

                clean_words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", seg)
                if not clean_words:
                    continue
                first_w = clean_words[0].lower()

                if punct in {"...", "…"}:
                    para_clauses.append(ClauseSpec(
                        text=seg, punct=punct, phrase_type="statement",
                        boundary_tone="L-L%", break_after="4", pause_ms=420,
                        pause_type="dramatic", break_strength="strong", breath_after=False,
                    ))
                elif "?" in punct:
                    if _TAG_PATTERNS.search(seg):
                        ptype, btone = "tag-question", "H-H%"
                    elif first_w in _WH_STARTERS:
                        ptype, btone = "wh-question", "L-L%"
                    else:
                        ptype, btone = "yes-no-question", "H-H%"
                    para_clauses.append(ClauseSpec(
                        text=seg, punct=punct, phrase_type=ptype,
                        boundary_tone=btone, break_after="4", pause_ms=420,
                        pause_type="silence", break_strength="strong", breath_after=True,
                    ))
                elif "!" in punct:
                    para_clauses.append(ClauseSpec(
                        text=seg, punct=punct, phrase_type="exclamation",
                        boundary_tone="L-L%", break_after="4", pause_ms=390,
                        pause_type="silence", break_strength="strong", breath_after=False,
                    ))
                elif "." in punct:
                    para_clauses.append(ClauseSpec(
                        text=seg, punct=punct, phrase_type="statement",
                        boundary_tone="L-L%", break_after="4", pause_ms=410,
                        pause_type="silence", break_strength="strong", breath_after=True,
                    ))
                elif punct in {";", ":"}:
                    para_clauses.append(ClauseSpec(
                        text=seg, punct=punct, phrase_type="continuation",
                        boundary_tone="L-H%", break_after="3", pause_ms=260,
                        pause_type="silence", break_strength="medium", breath_after=False,
                    ))
                elif punct == ",":
                    # Short 1-3 word comma clauses are often list items or introductory discourse markers
                    is_list = len(clean_words) <= 3
                    para_clauses.append(ClauseSpec(
                        text=seg, punct=punct,
                        phrase_type="list-item" if is_list else "continuation",
                        boundary_tone="L-H%",
                        break_after="2" if is_list else "3",
                        pause_ms=135 if is_list else 195,
                        pause_type="silence",
                        break_strength="weak" if is_list else "medium",
                        breath_after=False,
                    ))
                else:
                    # Segment before an em-dash parenthetical or end without punct
                    para_clauses.append(ClauseSpec(
                        text=seg, punct="", phrase_type="continuation",
                        boundary_tone="L-H%", break_after="2", pause_ms=115,
                        pause_type="silence", break_strength="weak", breath_after=False,
                    ))

        # Upgrade final clause of a non-final paragraph to paragraph break
        if para_clauses and p_idx < len(paragraphs) - 1:
            para_clauses[-1].pause_ms = 680
            para_clauses[-1].pause_type = "paragraph"
            para_clauses[-1].break_strength = "x-strong"
            para_clauses[-1].breath_after = True

        clauses.extend(para_clauses)

    # Iteration 3: Merge short (<=3 word) list-item / introductory comma clauses into a single
    # coarticulated phrase so neural & prosody renderers maintain natural list/clause intonation arcs.
    merged: List[ClauseSpec] = []
    i = 0
    while i < len(clauses):
        cur = clauses[i]
        while (
            cur.punct == ","
            and not cur.is_parenthetical
            and i + 1 < len(clauses)
            and not clauses[i + 1].is_parenthetical
            and (cur.phrase_type == "list-item" or len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", cur.text)) <= 4)
            and len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", cur.text + " " + clauses[i + 1].text)) <= 18
        ):
            nxt = clauses[i + 1]
            cur = ClauseSpec(
                text=cur.text + ", " + nxt.text,
                punct=nxt.punct,
                phrase_type=nxt.phrase_type,
                boundary_tone=nxt.boundary_tone,
                break_after=nxt.break_after,
                pause_ms=nxt.pause_ms,
                pause_type=nxt.pause_type,
                break_strength=nxt.break_strength,
                is_parenthetical=False,
                breath_after=nxt.breath_after,
            )
            i += 1
        merged.append(cur)
        i += 1
    clauses = merged

    # Last clause doesn't need a trailing break/breath
    if clauses:
        clauses[-1].pause_ms = 0
        clauses[-1].breath_after = False
    return clauses


def sanitize_id(name: str, default: str = "narrator") -> str:
    s = re.sub(r"[^A-Za-z0-9._-]", "_", name.strip().lower())
    s = re.sub(r"_+", "_", s).strip("_")
    if not s or not re.match(r"[A-Za-z_]", s[0]):
        s = f"spk_{s}" if s else default
    return s


def _extract_word_tokens(clause_text: str) -> List[Tuple[str, bool, bool]]:
    """Return list of (word_text, is_explicitly_emphasized, comma_after) preserving *word* and internal commas."""
    out: List[Tuple[str, bool, bool]] = []
    for m in re.finditer(r"(\*([^*]+)\*|_([^_]+)_|([A-Za-z]+(?:'[A-Za-z]+)?))(\s*,)?", clause_text):
        has_comma = bool(m.group(5))
        if m.group(2) or m.group(3):
            inner = m.group(2) or m.group(3)
            ws = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", inner)
            for idx, w in enumerate(ws):
                out.append((w, True, has_comma and idx == len(ws) - 1))
        elif m.group(4):
            out.append((m.group(4), False, has_comma))
    return out

def build_voxtraml(
    text: str,
    title: str = "Untitled VoxtraML Document",
    speaker: str = "narrator",
    delivery: str = "neutral",
    wpm: float = 168.0,
    pitch_hz: float = 118.0,
    viseme_set: str = "oculus-15",
    mode: str = "prescriptive",
    use_espeak: bool = True,
    accent: str = "en-US",
    voice_id: str = "en-US-AndrewNeural",
    gender: str = "male",
    engine_hint: str = "auto",
) -> str:
    clauses = parse_prosodic_clauses(text)
    if not clauses:
        raise ValueError("Input text is empty.")

    profile = DELIVERY_PROFILES.get(delivery, DELIVERY_PROFILES["neutral"])
    xsd_delivery = delivery if delivery in XSD_DELIVERIES else "warm"
    # Calibrated American English speaking rate (168 WPM baseline)
    rate_scale = (168.0 / max(75.0, min(320.0, wpm))) / profile["rate"]
    base_f0 = max(65.0, min(420.0, pitch_hz * profile["pitch"]))

    clause_word_tokens: List[List[Tuple[str, bool, bool]]] = []
    flat_words: List[str] = []
    valid_clauses: List[ClauseSpec] = []
    for cs in clauses:
        toks = _extract_word_tokens(cs.text)
        if not toks:
            continue
        valid_clauses.append(cs)
        clause_word_tokens.append(toks)
        flat_words.extend(w for w, _, _ in toks)

    if not flat_words:
        raise ValueError("No pronounceable words found in input text.")

    ipa_list: Optional[List[str]] = batch_espeak_ipa(flat_words) if use_espeak else None
    word_ipa: List[str] = []
    for idx, w in enumerate(flat_words):
        if ipa_list and idx < len(ipa_list) and ipa_list[idx]:
            word_ipa.append(normalize_espeak_ipa(ipa_list[idx]))
        else:
            word_ipa.append(g2p_fallback(w))

    items: List[TrackItem] = []
    t_ms = 0
    w_cursor = 0
    all_phonemes: List[PhonemeSpan] = []

    for c_i, cs in enumerate(valid_clauses):
        toks = clause_word_tokens[c_i]
        phrase_idx = c_i + 1
        is_question = cs.phrase_type in {"yes-no-question", "wh-question", "tag-question"}
        is_exclamation = cs.phrase_type == "exclamation"

        # Phrase-level prosodic parameters
        p_tempo = 1.03 if cs.is_parenthetical else (0.96 if delivery == "somber" else 1.0)
        p_shift_st = -1.0 if cs.is_parenthetical else (0.9 if is_exclamation else 0.0)
        p_decl_st = -0.8 if cs.boundary_tone == "H-H%" else (-1.4 if cs.boundary_tone == "L-H%" else -2.4)
        p_pbl = 1.24 if cs.break_after == "4" else (1.14 if cs.break_after == "3" else 1.08)
        p_energy_db = -1.2 if cs.is_parenthetical else (1.0 if is_exclamation else 0.0)

        # Find contrastive focus or nuclear content word in this clause
        contrastive_indices = [
            idx for idx, (w_raw, is_marked, _) in enumerate(toks)
            if is_marked or (len(w_raw) >= 2 and w_raw.isupper() and w_raw not in {"I", "A"})
        ]
        content_indices = [
            idx for idx, (w_raw, _, _) in enumerate(toks)
            if w_raw.lower() not in FUNCTION_WORDS
        ]
        nuclear_idx = contrastive_indices[-1] if contrastive_indices else (content_indices[-1] if content_indices else len(toks) - 1)
        first_contrastive = contrastive_indices[0] if contrastive_indices else -1

        p_start = t_ms
        phrase_words: List[WordSpan] = []
        inline_breaks: Dict[int, Tuple[int, int]] = {}

        for w_i, (w_raw, is_marked, comma_after) in enumerate(toks):
            ipa_str = word_ipa[w_cursor]
            w_cursor += 1
            tokens = tokenize_ipa(ipa_str)
            syls_raw = syllabify_tokens(tokens, w_raw)

            w_lower = w_raw.lower()
            is_func = w_lower in FUNCTION_WORDS
            is_caps = len(w_raw) >= 2 and w_raw.isupper() and w_raw not in {"I", "A"}
            is_last_word = (w_i == len(toks) - 1)
            is_contrastive = is_marked or is_caps
            is_post_focal = (first_contrastive >= 0 and w_i > contrastive_indices[-1] and not is_contrastive)

            if is_contrastive:
                w_emph = 0.96
                e_level = "contrastive"
                prom = "contrastive"
                w_accent = "L+H*"
                w_pitch_st = 3.4
                w_dur_scale = 1.18
                w_gain_db = 3.0
            elif w_i == nuclear_idx:
                w_emph = 0.88 if is_exclamation else 0.82
                e_level = "strong"
                prom = "primary"
                w_accent = "L+H*" if is_exclamation else ("L*" if cs.phrase_type == "yes-no-question" else "H*")
                w_pitch_st = 2.4 if is_exclamation else (-1.0 if cs.phrase_type == "yes-no-question" else 1.5)
                w_dur_scale = 1.10
                w_gain_db = 1.6 if is_exclamation else 1.0
            elif is_post_focal:
                w_emph = 0.44
                e_level = "reduced"
                prom = "none"
                w_accent = "none"
                w_pitch_st = -1.2
                w_dur_scale = 0.92
                w_gain_db = -1.5
            elif not is_func:
                w_emph = 0.68
                e_level = "moderate"
                prom = "secondary"
                w_accent = "H*" if w_i == content_indices[0] else "!H*"
                w_pitch_st = 0.8 if w_i == content_indices[0] else 0.3
                w_dur_scale = 1.0
                w_gain_db = 0.2
            else:
                w_emph = 0.38
                e_level = "reduced"
                prom = "none"
                w_accent = "none"
                w_pitch_st = -0.4
                w_dur_scale = 0.85
                w_gain_db = -1.8

            w_start = t_ms
            syl_spans: List[SyllableSpan] = []
            n_syl = len(syls_raw)

            for s_i, (ph_list, stress, syl_txt) in enumerate(syls_raw):
                if n_syl == 1:
                    syllabic = "single"
                elif s_i == 0:
                    syllabic = "begin"
                elif s_i == n_syl - 1:
                    syllabic = "end"
                else:
                    syllabic = "middle"

                is_primary_syl = (stress == 1) or (n_syl == 1)
                is_final_syl = is_last_word and (s_i == n_syl - 1)
                s_emph = min(1.0, max(0.2, w_emph + (0.08 if stress == 1 else (-0.10 if stress == 0 else 0.0))))
                s_accent = w_accent if is_primary_syl else "none"
                s_pitch_st = w_pitch_st if is_primary_syl else 0.0
                s_dur = w_dur_scale * (p_pbl if is_final_syl else 1.0) / p_tempo

                s_start = t_ms
                ph_spans: List[PhonemeSpan] = []
                for ph in ph_list:
                    base_d = phoneme_base_duration_ms(ph, stress, is_final_syl)
                    # Calibrated slightly crisper (0.86x) so duration matches natural American English ~168 WPM
                    d_ms = max(28, int(round(base_d * 0.86 * rate_scale * s_dur)))
                    vis = ipa_to_viseme(ph, viseme_set)
                    is_v = ph in VOWELS
                    voiced = (ph not in UNVOICED)
                    nasal = (ph in NASALS)
                    seal = (ph in BILABIAL_SEALS)
                    jaw = VOWEL_JAW.get(ph, 0.0 if seal else (0.12 if ph in {"s", "z", "f", "v", "θ", "ð"} else 0.22))
                    weight = min(1.0, max(0.55, 0.72 + 0.28 * s_emph))
                    att = min(d_ms // 3, 18 if is_v else 12)
                    rel = min(d_ms // 3, 22 if is_v else 14)

                    ps = PhonemeSpan(
                        ipa=ph, start_ms=t_ms, end_ms=t_ms + d_ms, viseme=vis,
                        weight=round(weight, 2), attack_ms=att, release_ms=rel,
                        seal=seal, voiced=voiced, nasal=nasal, is_vowel=is_v,
                        jaw_open=round(jaw * (0.85 + 0.30 * s_emph), 3),
                        emphasis=s_emph, stress=stress,
                    )
                    ph_spans.append(ps)
                    all_phonemes.append(ps)
                    t_ms += d_ms

                syl_spans.append(SyllableSpan(
                    text=syl_txt, syllabic=syllabic, start_ms=s_start, end_ms=t_ms,
                    stress=stress, emphasis=round(s_emph, 2), pitch_accent=s_accent,
                    pitch_offset_st=round(s_pitch_st, 2), duration_scale=round(s_dur, 2),
                    gain_db=round(w_gain_db if is_primary_syl else 0.0, 2),
                    phonemes=ph_spans,
                ))

            phrase_words.append(WordSpan(
                text=w_raw, start_ms=w_start, end_ms=t_ms,
                emphasis=round(w_emph, 2), emphasis_level=e_level, prominence=prom,
                pitch_accent=w_accent, pitch_offset_st=round(w_pitch_st, 2),
                duration_scale=round(w_dur_scale, 2), gain_db=round(w_gain_db, 2),
                syllables=syl_spans,
            ))
            # Emit inline <break> for internal commas/list items; otherwise 12ms coarticulation gap
            if not is_last_word:
                if comma_after:
                    br_dur = max(70, int(round(115 * rate_scale)))
                    inline_breaks[w_i] = (t_ms, t_ms + br_dur)
                    t_ms += br_dur
                else:
                    t_ms += 12

        p_obj = PhraseSpan(
            pid=f"p{phrase_idx}", start_ms=p_start, end_ms=t_ms,
            delivery=xsd_delivery, phrase_type=cs.phrase_type,
            boundary_tone=cs.boundary_tone, break_after=cs.break_after,
            tempo_scale=round(p_tempo, 2), pitch_register_shift_st=round(p_shift_st, 2),
            declination_st=round(p_decl_st, 2), pre_boundary_lengthening=round(p_pbl, 2),
            energy_db=round(p_energy_db, 2),
            is_question=is_question, is_exclamation=is_exclamation, words=phrase_words, inline_breaks=inline_breaks,
        )
        items.append(TrackItem(kind="phrase", start_ms=p_start, end_ms=t_ms, phrase=p_obj))

        # Emit calibrated <break> (and subtle inhale only on major paragraph/long sentence breaks)
        if cs.pause_ms > 0:
            p_dur = max(70, int(round(cs.pause_ms * rate_scale)))
            items.append(TrackItem(
                kind="break",
                start_ms=t_ms,
                end_ms=t_ms + p_dur,
                pause_type=cs.pause_type,
                pause_mouth="relaxed",
                break_index=cs.break_after,
                break_strength=cs.break_strength,
                boundary_tone=cs.boundary_tone,
                breath=cs.breath_after and p_dur >= 380,
            ))
            t_ms += p_dur

    total_ms = t_ms
    step_ms = 10
    n_frames = (total_ms // step_ms) + 1

    # ---- Synthesize ToBI-driven 10 ms continuous curves (f0, rms, jaw, breathiness) ----
    f0_vals = [0.0] * n_frames
    rms_vals = [0.0] * n_frames
    jaw_vals = [0.0] * n_frames
    br_vals = [round(profile["breathiness"], 3)] * n_frames

    # Lookup syllable accent & pitch offset per time
    for it in items:
        if it.kind == "phrase" and it.phrase:
            ph_obj = it.phrase
            p_dur = max(1, ph_obj.end_ms - ph_obj.start_ms)
            for w_idx, w in enumerate(ph_obj.words):
                for syl in w.syllables:
                    s_mid = 0.5 * (syl.start_ms + syl.end_ms)
                    s_half = max(25.0, 0.5 * (syl.end_ms - syl.start_ms))
                    for ph in syl.phonemes:
                        i0 = max(0, ph.start_ms // step_ms)
                        i1 = min(n_frames - 1, ph.end_ms // step_ms)
                        ph_dur = max(1, ph.end_ms - ph.start_ms)
                        for idx in range(i0, i1 + 1):
                            t = idx * step_ms
                            u_p = max(0.0, min(1.0, (t - ph_obj.start_ms) / p_dur))
                            u_ph = max(0.0, min(1.0, (t - ph.start_ms) / ph_dur))
                            env = math.sin(math.pi * u_ph) ** 0.55

                            # Phrase declination + register shift (in semitones)
                            st = ph_obj.pitch_register_shift_st + ph_obj.declination_st * u_p

                            # Syllable pitch accent peak (Gaussian bell centered on stressed syllable)
                            if syl.pitch_offset_st != 0.0:
                                dist = (t - s_mid) / s_half
                                bell = math.exp(-0.5 * dist * dist)
                                st += syl.pitch_offset_st * bell

                            # Boundary tone in final 22% of phrase
                            if u_p > 0.78:
                                bu = (u_p - 0.78) / 0.22
                                if ph_obj.boundary_tone == "H-H%":
                                    st += 4.5 * (bu ** 1.2)
                                elif ph_obj.boundary_tone == "L-H%":
                                    st += 1.6 * (bu ** 1.1)
                                elif ph_obj.boundary_tone == "L-L%":
                                    st -= 2.2 * (bu ** 1.3)

                            if ph.voiced and xsd_delivery != "whisper":
                                f0_hz = base_f0 * (2.0 ** (st / 12.0))
                                f0_vals[idx] = round(max(60.0, min(480.0, f0_hz)), 1)
                            else:
                                f0_vals[idx] = 0.0

                            # Energy (RMS) shaped by word gain_db + phrase energy_db + phoneme class
                            db_shift = ph_obj.energy_db + w.gain_db
                            lin_gain = 10.0 ** (db_shift / 20.0)
                            base_r = profile["rms"] * (0.95 if ph.is_vowel else (0.58 if ph.voiced else 0.34))
                            r = base_r * lin_gain * (0.45 + 0.55 * env)
                            rms_vals[idx] = round(max(0.0, min(1.0, r)), 3)
                            jaw_vals[idx] = round(max(0.0, min(1.0, ph.jaw_open * (0.4 + 0.6 * env))), 3)

    # ---- Assemble VoxtraML 1.0 XML ----
    ET.register_namespace("", NS)
    root = ET.Element(f"{{{NS}}}voxtraml", {
        "version": "1.0",
        "mode": mode,
        "conformance": "3",
        "lang": accent,
    })

    head = ET.SubElement(root, f"{{{NS}}}head")
    ET.SubElement(head, f"{{{NS}}}title").text = title
    ET.SubElement(head, f"{{{NS}}}creator").text = "voxtraml_tts.py (VoxtraML 1.0 Natural Prosody Frontend)"
    ET.SubElement(head, f"{{{NS}}}created").text = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ET.SubElement(head, f"{{{NS}}}timing", {"fps": "30", "curve-step-ms": str(step_ms), "timebase": "ms"})
    ET.SubElement(head, f"{{{NS}}}phoneme-set", {"name": "ipa", "version": "2020"})
    ET.SubElement(head, f"{{{NS}}}viseme-set", {"name": viseme_set})
    ET.SubElement(head, f"{{{NS}}}meta", {"name": "wpm", "value": str(int(round(wpm)))})
    ET.SubElement(head, f"{{{NS}}}meta", {"name": "accent", "value": accent})
    ET.SubElement(head, f"{{{NS}}}meta", {"name": "delivery-requested", "value": delivery})
    ET.SubElement(head, f"{{{NS}}}meta", {"name": "ipa-backend", "value": "espeak-ng" if ipa_list else "builtin-g2p"})

    spk_id = sanitize_id(speaker)
    spk_name = speaker.strip() or "Narrator"
    speakers_el = ET.SubElement(root, f"{{{NS}}}speakers")
    spk_el = ET.SubElement(speakers_el, f"{{{NS}}}speaker", {
        "id": spk_id,
        "name": spk_name,
        "role": "narrator" if spk_id == "narrator" else "speech",
        "lang": accent,
        "accent": accent,
        "base-f0-hz": f"{base_f0:.1f}",
    })
    ET.SubElement(spk_el, f"{{{NS}}}voice-profile", {
        "gender": gender,
        "age-group": "adult",
        "pitch-register": "low" if base_f0 < 125 else ("high" if base_f0 > 195 else "medium"),
        "vocal-tract-scale": "1.0",
        "breathiness": f"{profile['breathiness']:.2f}",
        "roughness": "0.05",
        "brightness": "0.05",
        "voice-id": voice_id,
        "engine-hint": engine_hint,
    })

    track_el = ET.SubElement(root, f"{{{NS}}}track", {
        "id": "t1",
        "speaker": spk_id,
        "role": "narrator" if spk_id == "narrator" else "speech",
        "lang": accent,
        "accent": accent,
    })

    for it in items:
        if it.kind == "event":
            ET.SubElement(track_el, f"{{{NS}}}event", {
                "type": it.event_type,
                "start-ms": str(it.start_ms),
                "end-ms": str(it.end_ms),
                "mouth": it.event_mouth,
                "intensity": f"{it.event_intensity:.2f}",
                "audible": "true",
            })
        elif it.kind == "break":
            b_attrs = {
                "start-ms": str(it.start_ms),
                "end-ms": str(it.end_ms),
                "duration-ms": str(it.end_ms - it.start_ms),
                "break-index": it.break_index,
                "strength": it.break_strength,
                "type": it.pause_type,
                "mouth": it.pause_mouth,
                "breath": "true" if it.breath else "false",
            }
            if it.boundary_tone:
                b_attrs["boundary-tone"] = it.boundary_tone
            ET.SubElement(track_el, f"{{{NS}}}break", b_attrs)
        elif it.kind == "phrase" and it.phrase:
            ph_obj = it.phrase
            p_el = ET.SubElement(track_el, f"{{{NS}}}phrase", {
                "id": ph_obj.pid,
                "start-ms": str(ph_obj.start_ms),
                "end-ms": str(ph_obj.end_ms),
                "delivery": ph_obj.delivery,
                "phrase-type": ph_obj.phrase_type,
                "boundary-tone": ph_obj.boundary_tone,
                "break-after": ph_obj.break_after,
                "tempo-scale": f"{ph_obj.tempo_scale:.2f}",
                "pitch-register-shift-st": f"{ph_obj.pitch_register_shift_st:.2f}",
                "declination-st": f"{ph_obj.declination_st:.2f}",
                "pre-boundary-lengthening": f"{ph_obj.pre_boundary_lengthening:.2f}",
                "energy-db": f"{ph_obj.energy_db:.2f}",
            })
            for w_idx, w in enumerate(ph_obj.words):
                w_el = ET.SubElement(p_el, f"{{{NS}}}word", {
                    "text": w.text,
                    "start-ms": str(w.start_ms),
                    "end-ms": str(w.end_ms),
                    "emphasis": f"{w.emphasis:.2f}",
                    "emphasis-level": w.emphasis_level,
                    "prominence": w.prominence,
                    "pitch-accent": w.pitch_accent,
                    "pitch-offset-st": f"{w.pitch_offset_st:.2f}",
                    "duration-scale": f"{w.duration_scale:.2f}",
                    "gain-db": f"{w.gain_db:.2f}",
                })
                for syl in w.syllables:
                    s_el = ET.SubElement(w_el, f"{{{NS}}}syllable", {
                        "text": syl.text,
                        "syllabic": syl.syllabic,
                        "start-ms": str(syl.start_ms),
                        "end-ms": str(syl.end_ms),
                        "stress": str(syl.stress),
                        "emphasis": f"{syl.emphasis:.2f}",
                        "pitch-accent": syl.pitch_accent,
                        "pitch-offset-st": f"{syl.pitch_offset_st:.2f}",
                        "duration-scale": f"{syl.duration_scale:.2f}",
                        "gain-db": f"{syl.gain_db:.2f}",
                        "sung": "false",
                    })
                    for ph in syl.phonemes:
                        ET.SubElement(s_el, f"{{{NS}}}phoneme", {
                            "ipa": ph.ipa,
                            "start-ms": str(ph.start_ms),
                            "end-ms": str(ph.end_ms),
                            "viseme": ph.viseme,
                            "weight": f"{ph.weight:.2f}",
                            "attack-ms": str(ph.attack_ms),
                            "release-ms": str(ph.release_ms),
                            "seal": "true" if ph.seal else "false",
                            "voiced": "true" if ph.voiced else "false",
                            "nasal": "true" if ph.nasal else "false",
                        })
                if w_idx in ph_obj.inline_breaks:
                    bs, be = ph_obj.inline_breaks[w_idx]
                    ET.SubElement(p_el, f"{{{NS}}}break", {
                        "start-ms": str(bs),
                        "end-ms": str(be),
                        "duration-ms": str(be - bs),
                        "break-index": "2",
                        "strength": "weak",
                        "type": "silence",
                        "mouth": "relaxed",
                        "breath": "false",
                    })

    curves_el = ET.SubElement(track_el, f"{{{NS}}}curves", {"start-ms": "0", "step-ms": str(step_ms)})
    ET.SubElement(curves_el, f"{{{NS}}}curve", {"name": "f0", "unit": "hz", "interpolation": "linear"}).text = " ".join(f"{v:.1f}" for v in f0_vals)
    ET.SubElement(curves_el, f"{{{NS}}}curve", {"name": "rms", "unit": "norm", "interpolation": "linear"}).text = " ".join(f"{v:.3f}" for v in rms_vals)
    ET.SubElement(curves_el, f"{{{NS}}}curve", {"name": "jaw", "unit": "norm", "interpolation": "linear"}).text = " ".join(f"{v:.3f}" for v in jaw_vals)
    ET.SubElement(curves_el, f"{{{NS}}}curve", {"name": "breathiness", "unit": "norm", "interpolation": "linear"}).text = " ".join(f"{v:.3f}" for v in br_vals)

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="voxtraml_tts.py",
        description="Convert English text into a strictly valid VoxtraML 1.0 (.voxtraml) document with American English prosody.",
    )
    ap.add_argument("input", nargs="?", default="-", help="Input text file path, or '-' for stdin.")
    ap.add_argument("-o", "--output", default="-", help="Output .voxtraml file path, or '-' for stdout.")
    ap.add_argument("--title", default="VoxtraML American English Speech", help="Document title.")
    ap.add_argument("--speaker", default="narrator", help="Speaker name/id.")
    ap.add_argument("--delivery", choices=CLI_DELIVERIES, default="neutral", help="Vocal delivery preset.")
    ap.add_argument("--wpm", type=float, default=168.0, help="Target speaking rate in words per minute (default: 168).")
    ap.add_argument("--pitch", type=float, default=118.0, help="Speaker base F0 in Hz (default: 118 for male en-US).")
    ap.add_argument("--accent", default="en-US", help="BCP-47 accent/dialect tag (default: en-US).")
    ap.add_argument("--voice-id", default="en-US-AndrewNeural", help="Preferred neural voice ID hint.")
    ap.add_argument("--gender", choices=["female", "male", "neutral", "child"], default="male", help="Voice profile gender.")
    ap.add_argument("--engine-hint", choices=["auto", "neural", "espeak", "formant", "reconstruct"], default="auto", help="Preferred synthesis backend hint.")
    ap.add_argument("--viseme-set", choices=["oculus-15", "preston-blair-9"], default="oculus-15", help="Viseme inventory.")
    ap.add_argument("--mode", choices=["prescriptive", "descriptive", "hybrid"], default="prescriptive", help="VoxtraML mode.")
    ap.add_argument("--no-espeak", action="store_true", help="Force built-in pure-Python lexicon/G2P instead of espeak-ng.")
    args = ap.parse_args(argv)

    try:
        if args.input == "-":
            text = sys.stdin.read()
        else:
            text = Path(args.input).read_text(encoding="utf-8")
        if not text.strip():
            print("Error: input text is empty.", file=sys.stderr)
            return 2

        xml_out = build_voxtraml(
            text=text,
            title=args.title,
            speaker=args.speaker,
            delivery=args.delivery,
            wpm=args.wpm,
            pitch_hz=args.pitch,
            viseme_set=args.viseme_set,
            mode=args.mode,
            use_espeak=not args.no_espeak,
            accent=args.accent,
            voice_id=args.voice_id,
            gender=args.gender,
            engine_hint=args.engine_hint,
        )

        if args.output == "-":
            sys.stdout.write(xml_out)
        else:
            out_p = Path(args.output)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(xml_out, encoding="utf-8")
            print(f"Wrote {out_p}", file=sys.stderr)
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
