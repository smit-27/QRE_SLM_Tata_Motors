"""Custom Curator filters/modifiers that the library does not ship.

NeMo Curator (v1.x, Ray-based) has no built-in PII redactor that is safe for NHTSA text,
no decontamination stage, no copyright safety-net and no domain-relevance filter, so they live here.
All classes subclass Curator's DocumentFilter / DocumentModifier and are used through the stock
ScoreFilter / Modify stages, so they run on Curator's executors like any built-in filter.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import numpy as np
from nemo_curator.stages.text.filters import ScoreFilter
from nemo_curator.stages.text.filters.doc_filter import DocumentFilter
from nemo_curator.stages.text.modifiers.doc_modifier import DocumentModifier
from nemo_curator.tasks import DocumentBatch

_WORD = re.compile(r"\w+", re.UNICODE)


class SafeScoreFilter(ScoreFilter):
    """ScoreFilter that survives a batch being emptied part-way through its filter chain.

    Stock ScoreFilter (nemo-curator 1.5) runs `df = df[mask]` per filter; once a filter removes every row,
    the empty object-dtype mask makes pandas treat it as a column selector, the frame loses all columns and the
    next filter raises KeyError('text'). Chaining many filters in one stage is what keeps the stage count (and the
    CPU the streaming executor needs) low, so guard the loop instead of splitting into one stage per filter.
    """

    def process(self, batch: DocumentBatch) -> DocumentBatch | None:
        df = batch.to_pandas()
        if df.empty:
            return batch
        for filter_obj_i, text_field_i, score_field_i, invert_i in zip(
            self.filter_obj, self.text_field, self.score_field, self.invert, strict=True
        ):
            mask = self.compute_filter_mask(df, filter_obj_i, text_field_i, score_field_i, invert_i)
            df = df[mask.astype(bool)]
            if df.empty:
                break
        return DocumentBatch(dataset_name=batch.dataset_name, data=df, _metadata=batch._metadata, _stage_perf=batch._stage_perf)


# --------------------------------------------------------------------------------------
# Copyright safety net (Section 3 of the data-source table: standards stay out of weights)
# --------------------------------------------------------------------------------------
_PUBLISHERS = (
    r"AIAG|Automotive\s+Industry\s+Action\s+Group|VDA|Verband\s+der\s+Automobilindustrie|"
    r"SAE(?:\s+International)?|ISO|International\s+Organi[sz]ation\s+for\s+Standardi[sz]ation|IATF|ASQ|IEC"
)
_DEFAULT_COPYRIGHT_PATTERNS = [
    rf"(?:©|\(c\))\s*(?:19|20)\d{{2}}\s*(?:by\s+)?(?:{_PUBLISHERS})\b",
    rf"(?:©|\(c\))\s*(?:{_PUBLISHERS})\b",
    rf"copyright\s*(?:©|\(c\))?\s*(?:(?:19|20)\d{{2}}\s*)?(?:by\s+)?(?:{_PUBLISHERS})\b",
    r"no\s+part\s+of\s+this\s+(?:publication|document|standard)\s+may\s+be\s+(?:reproduced|copied)",
    r"ISO\s+copyright\s+office",
]


class CopyrightMarkerFilter(DocumentFilter):
    """Drop documents carrying a publisher copyright notice for commercial standards
    (IATF/AIAG/VDA/SAE/ISO...). A safety net for scanned PDFs that slip into a public-domain folder."""

    def __init__(self, extra_patterns: list[str] | None = None):
        super().__init__()
        self._name = "copyright_marker"
        self._patterns = [re.compile(p, re.IGNORECASE) for p in _DEFAULT_COPYRIGHT_PATTERNS + list(extra_patterns or [])]

    def score_document(self, text: str) -> float:
        head_and_tail = text[:6000] + "\n" + text[-3000:] if len(text) > 9000 else text
        return float(sum(len(p.findall(head_and_tail)) for p in self._patterns))

    def keep_document(self, score: float) -> bool:
        return score == 0


# --------------------------------------------------------------------------------------
# Domain relevance (replaces the "in-house fastText quality classifier" until labels exist)
# --------------------------------------------------------------------------------------
QRE_LEXICON = [
    # FMEA / risk
    "FMEA", "DFMEA", "PFMEA", "FMECA", "failure mode", "failure modes", "risk priority number", "RPN",
    "severity", "occurrence", "detection rating", "criticality", "hazard analysis", "fault tree",
    "reliability block diagram", "FTA", "ASIL", "functional safety", "ISO 26262",
    # root cause / problem solving
    "root cause", "8D", "eight disciplines", "corrective action", "containment", "5 why", "five whys",
    "Ishikawa", "fishbone", "Pareto", "Kepner", "TRIZ", "poka-yoke", "poka yoke", "error proofing",
    "mistake proofing", "Shainin", "Red X", "Taguchi",
    # statistics / quality control
    "SPC", "statistical process control", "control chart", "Cpk", "Ppk", "process capability",
    "gauge R&R", "gage R&R", "MSA", "measurement system analysis", "design of experiments", "DOE",
    "hypothesis test", "regression", "Six Sigma", "DMAIC", "lean manufacturing", "kaizen",
    "control plan", "PPAP", "APQP", "supplier quality", "nonconformity", "nonconforming",
    "quality assurance", "quality control", "inspection", "tolerance", "GD&T",
    # reliability
    "reliability", "Weibull", "MTBF", "MTTF", "MTTR", "failure rate", "hazard rate", "bathtub curve",
    "availability", "maintainability", "prognostics", "PHM", "remaining useful life", "RUL",
    "accelerated life", "life test", "burn-in", "derating", "fatigue", "wear", "corrosion",
    "degradation", "MIL-HDBK", "MIL-STD", "reliability growth", "predictive maintenance",
    # automotive / field data
    "recall", "defect", "warranty", "complaint", "NHTSA", "FMVSS", "homologation", "type approval",
    "powertrain", "transmission", "brake", "airbag", "steering", "suspension", "engine", "vehicle",
    "automotive", "drivetrain", "ECU", "failure analysis",
]


def _lexicon_regex(terms: list[str]) -> re.Pattern:
    # longest first so "failure modes" wins over "failure"; word-boundary aware for terms with symbols
    parts = [re.escape(t) for t in sorted(set(terms), key=len, reverse=True)]
    return re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(parts) + r")(?![A-Za-z0-9])", re.IGNORECASE)


class QreRelevanceFilter(DocumentFilter):
    """Keep documents about quality/reliability/automotive failure topics.

    score = [lexicon hits per 1000 words, number of distinct lexicon terms]. Used on broad sources
    (Wikipedia, Stack Exchange, arXiv, open-access papers) where most documents are off-topic.
    Pass `lexicon_file` (one term per line) to extend/replace the built-in list.
    """

    def __init__(self, min_hits_per_1k_words: float = 1.0, min_distinct_terms: int = 2,
                 lexicon_file: str | None = None):
        super().__init__()
        self._name = "qre_relevance"
        self._min_density = min_hits_per_1k_words
        self._min_distinct = min_distinct_terms
        terms = list(QRE_LEXICON)
        if lexicon_file and Path(lexicon_file).exists():
            terms = [l.strip() for l in Path(lexicon_file).read_text(encoding="utf-8").splitlines()
                     if l.strip() and not l.startswith("#")]
        self._rx = _lexicon_regex(terms)

    def score_document(self, text: str) -> list[float]:
        words = max(1, len(_WORD.findall(text)))
        hits = [m.group(0).lower() for m in self._rx.finditer(text)]
        return [1000.0 * len(hits) / words, float(len(set(hits)))]

    def keep_document(self, scores: list[float]) -> bool:
        return scores[0] >= self._min_density and scores[1] >= self._min_distinct


# --------------------------------------------------------------------------------------
# Decontamination against eval sets (n-gram overlap)
# --------------------------------------------------------------------------------------
def _word_hash(w: str, cache: dict[str, int]) -> int:
    h = cache.get(w)
    if h is None:
        h = int.from_bytes(hashlib.blake2b(w.encode("utf-8"), digest_size=8).digest(), "little")
        cache[w] = h
    return h


def ngram_hashes(text: str, n: int, cache: dict[str, int] | None = None) -> np.ndarray:
    """64-bit hashes of every word n-gram (lowercased \\w+ tokens). Same function builds and queries the index."""
    cache = {} if cache is None else cache
    words = _WORD.findall(text.lower())
    if len(words) < n:
        return np.empty(0, dtype=np.uint64)
    wh = np.fromiter((_word_hash(w, cache) for w in words), dtype=np.uint64, count=len(words))
    # polynomial rolling hash with uint64 wraparound (numpy wraps silently for unsigned ints)
    mask, mult = (1 << 64) - 1, 1099511628211
    pw = [1] * n
    for i in range(n - 2, -1, -1):
        pw[i] = (pw[i + 1] * mult) & mask
    powers = np.array(pw, dtype=np.uint64)
    windows = np.lib.stride_tricks.sliding_window_view(wh, n)
    return (windows * powers).sum(axis=1, dtype=np.uint64)


class DecontaminationFilter(DocumentFilter):
    """Drop documents that share at least `max_overlap+1` word n-grams with any benchmark item.

    The index (sorted uint64 array of n-gram hashes) is built by decontam_index.py and loaded lazily
    in each worker. Benchmark items shorter than n words contribute no n-grams (see README).
    """

    def __init__(self, index_path: str, n: int = 13, max_overlap: int = 0):
        super().__init__()
        self._name = "decontamination"
        self._index_path = str(index_path)
        self._n = n
        self._max_overlap = max_overlap
        self._index: np.ndarray | None = None
        self._cache: dict[str, int] = {}

    def _load(self) -> np.ndarray:
        if self._index is None:
            p = Path(self._index_path)
            self._index = np.load(p) if p.exists() else np.empty(0, dtype=np.uint64)
        return self._index

    def score_document(self, text: str) -> float:
        index = self._load()
        if index.size == 0:
            return 0.0
        h = ngram_hashes(text, self._n, self._cache)
        if h.size == 0:
            return 0.0
        pos = np.searchsorted(index, h)
        pos[pos == index.size] = 0
        return float((index[pos] == h).sum())

    def keep_document(self, score: float) -> bool:
        return score <= self._max_overlap


# --------------------------------------------------------------------------------------
# PII redaction (regex; deliberately leaves vehicle make/model/year/dates/mileage untouched)
# --------------------------------------------------------------------------------------
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE_US = re.compile(r"(?<![\w-])(?:\+?1[-.\s])?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?![\w-])")
_PHONE_IN = re.compile(r"(?<![\w-])(?:\+91[-\s]?[6-9]\d{4}[-\s]?\d{5}|[6-9]\d{4}[-\s]\d{5})(?![\w-])")
_SSN = re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])")
_VIN17 = re.compile(r"(?<![A-Za-z0-9])([A-HJ-NPR-Z0-9]{11})([A-HJ-NPR-Z0-9]{6})(?![A-Za-z0-9])")


def _vin_sub(m: re.Match) -> str:
    whole = m.group(0)
    # only treat as a VIN if it mixes letters and digits (avoids part numbers / long IDs)
    if sum(c.isdigit() for c in whole) < 3 or sum(c.isalpha() for c in whole) < 3:
        return whole
    return m.group(1) + "XXXXXX"  # keep WMI/VDS (what NHTSA itself publishes), drop the serial number


class PIIRedactor(DocumentModifier):
    """Replace emails, phone numbers, SSNs; truncate full 17-char VINs to their first 11 characters.

    Names, addresses and dates are NOT redacted: NHTSA narratives are already scrubbed upstream and
    generic NER-based redactors (e.g. GLiNER 'vehicle_identifier'/'date' labels) would destroy the
    make/model/date signal this corpus exists to teach.
    """

    def __init__(self):
        super().__init__()
        self._name = "pii_redactor"

    def modify_document(self, text: str) -> str:
        if not isinstance(text, str) or not text:
            return ""
        t = _EMAIL.sub("[EMAIL]", text)
        t = _SSN.sub("[SSN]", t)
        t = _PHONE_US.sub("[PHONE]", t)
        t = _PHONE_IN.sub("[PHONE]", t)
        t = _VIN17.sub(_vin_sub, t)
        return t


# --------------------------------------------------------------------------------------
# Format-aware text cleaner
# --------------------------------------------------------------------------------------
_INVISIBLE = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_PAGE_MARK = re.compile(r"(?im)^[ \t]*(?:-\s*\d{1,4}\s*-|page\s+\d{1,4}(?:\s+of\s+\d{1,4})?|\d{1,4}\s+of\s+\d{1,4})[ \t]*$\n?")
_HYPHEN_BREAK = re.compile(r"(?<=[a-z])-\n(?=[a-z])")
_REF_HEADING = re.compile(r"(?im)^[ \t]*(?:references|bibliography|literature\s+cited|works\s+cited)[ \t]*:?[ \t]*$")
_PATENT_BOILER = re.compile(
    r"(?ims)^[ \t]*(?:CROSS[- ]REFERENCES?\s+TO\s+RELATED\s+APPLICATIONS?|"
    r"STATEMENT\s+(?:REGARDING|AS\s+TO)\s+FEDERALLY[ -]SPONSORED[^\n]*|"
    r"PRIORITY\s+CLAIM|INCORPORATION\s+BY\s+REFERENCE|"
    r"REFERENCE\s+TO\s+(?:A\s+)?SEQUENCE\s+LISTING)[ \t]*\n.*?(?=\n[ \t]*\n|\Z)"
)
_NHTSA_INITIALS = re.compile(r"[ \t]*\*[A-Z]{2,3}[ \t]*$")


class TextCleaner(DocumentModifier):
    """Whitespace normalisation plus optional, format-specific clean-ups selected per profile."""

    def __init__(self, dehyphenate: bool = False, drop_page_marks: bool = False,
                 drop_repeated_lines: int = 0, strip_references: bool = False,
                 strip_patent_boilerplate: bool = False, strip_nhtsa_initials: bool = False):
        super().__init__()
        self._name = "text_cleaner"
        self.dehyphenate = dehyphenate
        self.drop_page_marks = drop_page_marks
        self.drop_repeated_lines = drop_repeated_lines
        self.strip_references = strip_references
        self.strip_patent_boilerplate = strip_patent_boilerplate
        self.strip_nhtsa_initials = strip_nhtsa_initials

    def modify_document(self, text: str) -> str:
        if not isinstance(text, str) or not text:
            return ""
        t = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
        t = _INVISIBLE.sub("", t)
        if self.dehyphenate:
            t = _HYPHEN_BREAK.sub("", t)
        if self.drop_page_marks:
            t = _PAGE_MARK.sub("", t)
        if self.drop_repeated_lines:
            lines = t.split("\n")
            if len(lines) > 40:
                counts: dict[str, int] = {}
                for ln in lines:
                    s = ln.strip()
                    if 8 <= len(s) <= 80:
                        counts[s] = counts.get(s, 0) + 1
                drop = {s for s, c in counts.items() if c >= self.drop_repeated_lines}
                if drop:
                    t = "\n".join(ln for ln in lines if ln.strip() not in drop)
        if self.strip_references:
            last = None
            for m in _REF_HEADING.finditer(t):
                last = m
            if last is not None and last.start() > 0.6 * len(t):
                t = t[: last.start()]
        if self.strip_patent_boilerplate:
            t = _PATENT_BOILER.sub("", t)
        if self.strip_nhtsa_initials:
            t = "\n".join(_NHTSA_INITIALS.sub("", ln) for ln in t.split("\n"))
        t = re.sub(r"[ \t]+", " ", t)
        t = re.sub(r" ?\n ?", "\n", t)
        t = re.sub(r"\n{3,}", "\n\n", t)
        return t.strip()
