"""Curation profiles: which cleaning + filtering stages each kind of source gets.

The generic "Indic Data Curation Pipeline" thresholds were tuned for web crawl. This corpus is
mostly government records, regulations, PDF-extracted reports and patents, where digits, symbols and
tables are signal, so the Numbers / non-alphanumeric / repetition cut-offs are loosened per profile.
Any value can be overridden per source in configs/curation.yaml under `filters:`.
"""
from __future__ import annotations

from nemo_curator.stages.text.filters.heuristic import (
    BulletsFilter,
    CommonEnglishWordsFilter,
    LongWordFilter,
    MeanWordLengthFilter,
    NonAlphaNumericFilter,
    NumbersFilter,
    SymbolsToWordsFilter,
    UrlsFilter,
    WhiteSpaceFilter,
    WordCountFilter,
    WordsWithoutAlphabetsFilter,
)
from nemo_curator.stages.text.filters.heuristic.repetition import (
    RepeatedLinesFilter,
    RepeatedParagraphsFilter,
    RepeatingDuplicateNGramsFilter,
    RepeatingTopNGramsFilter,
)
from nemo_curator.stages.text.modifiers import Modify
from nemo_curator.stages.text.modifiers.unicode import UnicodeReformatter

from .stages import (
    CopyrightMarkerFilter,
    DecontaminationFilter,
    PIIRedactor,
    QreRelevanceFilter,
    SafeScoreFilter,
    TextCleaner,
)

# profile -> settings. `cleaner` = TextCleaner kwargs, `filters` = ordered (name, kwargs),
# `relevance` = apply the QRE relevance filter by default.
PROFILES: dict[str, dict] = {
    # NHTSA complaints / recalls / investigations: short, structured, digit-heavy, all-caps in old records.
    "gov_records": {
        "cleaner": {"strip_nhtsa_initials": True},
        "relevance": False,
        "filters": [
            ("WordCount", {"min_words": 8, "max_words": 50_000}),
            ("WordsWithoutAlphabets", {"min_words_with_alphabets": 0.6}),
            ("LongWord", {"max_word_length": 300}),
            ("CommonEnglish", {"min_num_common_words": 2}),
        ],
    },
    # eCFR, UNECE regulations, EUR-Lex: numbered clauses and tables.
    "regulation": {
        "cleaner": {"dehyphenate": True},
        "relevance": False,
        "filters": [
            ("WordCount", {"min_words": 15, "max_words": 400_000}),
            ("NonAlphaNumeric", {"max_non_alpha_numeric_to_text_ratio": 0.5}),
            ("SymbolsToWords", {"max_symbol_to_word_ratio": 0.15}),
            ("WordsWithoutAlphabets", {"min_words_with_alphabets": 0.6}),
            ("LongWord", {"max_word_length": 300}),
            ("CommonEnglish", {"min_num_common_words": 2}),
        ],
    },
    # MIL handbooks, NASA standards/NTRS, DTIC, OSTI, gov human-factors docs: OCR / PDF-extracted, table-heavy.
    "technical_pdf": {
        "cleaner": {"dehyphenate": True, "drop_page_marks": True, "drop_repeated_lines": 6, "strip_references": False},
        "relevance": False,
        "filters": [
            ("WordCount", {"min_words": 80, "max_words": 1_500_000}),
            ("NonAlphaNumeric", {"max_non_alpha_numeric_to_text_ratio": 0.45}),
            ("SymbolsToWords", {"max_symbol_to_word_ratio": 0.15}),
            ("WordsWithoutAlphabets", {"min_words_with_alphabets": 0.6}),
            ("MeanWordLength", {"min_mean_word_length": 2, "max_mean_word_length": 12}),
            ("LongWord", {"max_word_length": 300}),
            ("RepeatedLines", {"max_repeated_line_fraction": 0.5}),
            ("RepeatedParagraphs", {"max_repeated_paragraphs_ratio": 0.5}),
            ("RepeatingTopNGrams", {"n": 2, "max_repeating_ngram_ratio": 0.3}),
            ("RepeatingTopNGrams", {"n": 3, "max_repeating_ngram_ratio": 0.3}),
            ("CommonEnglish", {"min_num_common_words": 2}),
        ],
    },
    # Patents: long, formulaic, "wherein the ..." repetition; strip application boilerplate.
    "patent": {
        "cleaner": {"strip_patent_boilerplate": True},
        "relevance": False,
        "filters": [
            ("WordCount", {"min_words": 250, "max_words": 400_000}),
            ("NonAlphaNumeric", {"max_non_alpha_numeric_to_text_ratio": 0.35}),
            ("Numbers", {"max_number_to_text_ratio": 0.25}),
            ("SymbolsToWords", {"max_symbol_to_word_ratio": 0.1}),
            ("WordsWithoutAlphabets", {"min_words_with_alphabets": 0.7}),
            ("RepeatedParagraphs", {"max_repeated_paragraphs_ratio": 0.7}),
            ("RepeatingTopNGrams", {"n": 2, "max_repeating_ngram_ratio": 0.3}),
            ("RepeatingTopNGrams", {"n": 3, "max_repeating_ngram_ratio": 0.25}),
            ("RepeatingDuplicateNGrams", {"n": 5, "max_repeating_duplicate_ngram_ratio": 0.5}),
            ("CommonEnglish", {"min_num_common_words": 2}),
        ],
    },
    # arXiv + open-access papers (PDF-derived): strip reference lists, keep only on-topic papers.
    "papers": {
        "cleaner": {"dehyphenate": True, "drop_page_marks": True, "drop_repeated_lines": 6, "strip_references": True},
        "relevance": True,
        "filters": [
            ("WordCount", {"min_words": 200, "max_words": 400_000}),
            ("NonAlphaNumeric", {"max_non_alpha_numeric_to_text_ratio": 0.4}),
            ("Numbers", {"max_number_to_text_ratio": 0.35}),
            ("SymbolsToWords", {"max_symbol_to_word_ratio": 0.1}),
            ("WordsWithoutAlphabets", {"min_words_with_alphabets": 0.7}),
            ("RepeatedLines", {"max_repeated_line_fraction": 0.6}),
            ("RepeatedParagraphs", {"max_repeated_paragraphs_ratio": 0.6}),
            ("CommonEnglish", {"min_num_common_words": 2}),
        ],
    },
    # Wikipedia / Wikibooks / Stack Exchange: broad sources, relevance filter does most of the work.
    "web_reference": {
        "cleaner": {},
        "relevance": True,
        "filters": [
            ("WordCount", {"min_words": 30, "max_words": 200_000}),
            ("Urls", {"max_url_to_text_ratio": 0.2}),
            ("NonAlphaNumeric", {"max_non_alpha_numeric_to_text_ratio": 0.3}),
            ("SymbolsToWords", {"max_symbol_to_word_ratio": 0.1}),
            ("Bullets", {"max_bullet_lines_ratio": 0.9}),
            ("WordsWithoutAlphabets", {"min_words_with_alphabets": 0.7}),
            ("CommonEnglish", {"min_num_common_words": 2}),
        ],
    },
    # SME-authored + teacher-expanded text: already clean, just sanity checks.
    "synthetic": {
        "cleaner": {},
        "relevance": False,
        "filters": [
            ("WordCount", {"min_words": 50, "max_words": 100_000}),
            ("NonAlphaNumeric", {"max_non_alpha_numeric_to_text_ratio": 0.3}),
            ("RepeatedLines", {"max_repeated_line_fraction": 0.7}),
            ("RepeatingTopNGrams", {"n": 2, "max_repeating_ngram_ratio": 0.2}),
            ("CommonEnglish", {"min_num_common_words": 2}),
        ],
    },
    # FineWeb-Edu / FineMath replay: pre-curated upstream, keep digits and math symbols.
    "replay": {
        "cleaner": {},
        "relevance": False,
        "filters": [
            ("WordCount", {"min_words": 30, "max_words": 200_000}),
            ("WhiteSpace", {"max_white_space_ratio": 0.4}),
            ("CommonEnglish", {"min_num_common_words": 2}),
        ],
    },
}

_FILTER_CLASSES = {
    "WordCount": WordCountFilter,
    "WordsWithoutAlphabets": WordsWithoutAlphabetsFilter,
    "LongWord": LongWordFilter,
    "CommonEnglish": CommonEnglishWordsFilter,
    "NonAlphaNumeric": NonAlphaNumericFilter,
    "SymbolsToWords": SymbolsToWordsFilter,
    "Numbers": NumbersFilter,
    "Urls": UrlsFilter,
    "Bullets": BulletsFilter,
    "WhiteSpace": WhiteSpaceFilter,
    "MeanWordLength": MeanWordLengthFilter,
    "RepeatedLines": RepeatedLinesFilter,
    "RepeatedParagraphs": RepeatedParagraphsFilter,
    "RepeatingTopNGrams": RepeatingTopNGramsFilter,
    "RepeatingDuplicateNGrams": RepeatingDuplicateNGramsFilter,
}


def _filters_for(profile: dict, overrides: dict) -> list:
    """Instantiate profile filters. `overrides` maps filter name -> kwargs (merged over the defaults);
    a key like WordCount or Numbers set to `false` removes that filter."""
    out = []
    for name, kwargs in profile["filters"]:
        ov = overrides.get(name, {})
        if ov is False:
            continue
        merged = {**kwargs, **(ov if isinstance(ov, dict) else {})}
        out.append(_FILTER_CLASSES[name](**merged))
    # filters named in overrides but absent from the profile are appended (lets a source add e.g. Numbers)
    present = {n for n, _ in profile["filters"]}
    for name, ov in overrides.items():
        if name in _FILTER_CLASSES and name not in present and isinstance(ov, dict):
            out.append(_FILTER_CLASSES[name](**ov))
    return out


def build_stages(source_cfg: dict, cfg: dict) -> list:
    """Ordered Curator stages (without reader/writer) for one source."""
    profile_name = source_cfg["profile"]
    profile = PROFILES[profile_name]
    overrides = source_cfg.get("filters") or {}

    stages = [
        Modify(modifier_fn=UnicodeReformatter(fix_latin_ligatures=True, uncurl_quotes=True, normalization="NFC")),
        Modify(modifier_fn=TextCleaner(**{**profile["cleaner"], **(source_cfg.get("cleaner") or {})})),
        Modify(modifier_fn=PIIRedactor()),
    ]

    filters = [CopyrightMarkerFilter(extra_patterns=cfg.get("copyright_extra_patterns"))]
    filters += _filters_for(profile, overrides)

    use_relevance = source_cfg.get("relevance", profile["relevance"])
    if use_relevance:
        rel = {**(cfg.get("relevance") or {}), **(source_cfg.get("relevance_params") or {})}
        filters.append(QreRelevanceFilter(
            min_hits_per_1k_words=rel.get("min_hits_per_1k_words", 1.0),
            min_distinct_terms=rel.get("min_distinct_terms", 2),
            lexicon_file=rel.get("lexicon_file"),
        ))

    dec = cfg.get("decontam") or {}
    if dec.get("enabled", True) and source_cfg.get("decontaminate", True):
        from pathlib import Path
        index = Path(cfg["paths"]["work_root"]) / "decontam" / f"ngrams_{dec.get('ngram', 13)}.npy"
        filters.append(DecontaminationFilter(str(index), n=dec.get("ngram", 13), max_overlap=dec.get("max_overlap", 0)))

    stages.append(SafeScoreFilter(filter_obj=filters, text_field=["text"] * len(filters)))
    return stages
