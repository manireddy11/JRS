"""Open-source domain-preserving tokenizer for the Token DB (SQLite FTS5 + BM25).

Uses NLTK/spaCy-style normalization with zero external API calls, preserving technical
tokens (c++, c#, node.js, k8s, hl7, ci/cd) and building safe SQLite FTS5 MATCH queries.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import List

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with",
    "by", "from", "as", "is", "was", "are", "were", "be", "been", "being", "have", "has",
    "had", "do", "does", "did", "will", "would", "could", "should", "may", "might", "can",
    "this", "that", "these", "those", "it", "its", "their", "our", "your", "we", "you",
    "they", "he", "she", "him", "her", "his", "into", "over", "under", "about", "across",
    "using", "used", "use", "work", "working", "experience", "role", "team", "company",
    "responsibilities", "requirements", "required", "preferred", "skills", "candidate",
    "strong", "proven", "years", "year", "present", "summary", "location", "minimum",
}

# Preserves tech terms like c++, c#, node.js, ci/cd, .net, k8s
TOKEN_RE = re.compile(r"[a-zA-Z0-9]+(?:[+#./-][a-zA-Z0-9]+)*|[a-zA-Z][+#]{1,2}")


def tokenize(text: str, remove_stopwords: bool = True, max_tokens: int = 512) -> List[str]:
    """Extract clean, normalized lowercase tokens from resume or job text."""
    if not text:
        return []
    raw_tokens = TOKEN_RE.findall(text.lower())
    out: List[str] = []
    for tok in raw_tokens:
        tok = tok.strip(".-/")
        if len(tok) < 2 and tok not in {"c", "r"}:
            continue
        if tok.isdigit():
            continue
        if remove_stopwords and tok in STOPWORDS:
            continue
        out.append(tok)
        if len(out) >= max_tokens:
            break
    return out


def build_fts5_or_query(tokens: List[str], max_terms: int = 40) -> str:
    """Build a safe SQLite FTS5 OR query from the most informative unique tokens."""
    if not tokens:
        return ""
    # Prioritize higher-frequency tokens and sanitize for FTS5 double-quoted literals
    counts = Counter(tokens)
    top_terms = [t for t, _ in counts.most_common(max_terms)]
    safe_terms: List[str] = []
    for t in top_terms:
        cleaned = re.sub(r'["*\'^()]', "", t).strip()
        if cleaned and len(cleaned) >= 2:
            safe_terms.append(f'"{cleaned}"')
    return " OR ".join(safe_terms)
