"""
agents/fog_tools.py — Textstat tool for computing the Gunning Fog Index.
"""

import nltk
import textstat

# Ensure cmudict is available for English syllable counting
try:
    nltk.data.find("corpora/cmudict")
except LookupError:
    nltk.download("cmudict", quiet=True)


def check_fog_index(text: str) -> dict:
    """
    Compute the Gunning Fog Index for a given text.

    Returns the score and whether it falls within the target range (12-14).
    A score of 12-14 corresponds to a university reading level — typical
    of specialized press or academic publications (The Economist, journals).

    Args:
        text: The text to analyze.

    Returns:
        dict with fog_index (float), in_range (bool), and a descriptive hint.
    """
    fog = textstat.gunning_fog(text)
    in_range = 12.0 <= fog <= 14.0

    if fog < 12.0:
        hint = (f"Fog Index = {fog:.1f} — too low (target: 12-14). "
                "The text is too simple. Use richer vocabulary, "
                "more elaborate sentences, and more technical terms.")
    elif fog > 14.0:
        hint = (f"Fog Index = {fog:.1f} — too high (target: 12-14). "
                "The text is too complex. Simplify long sentences, "
                "reduce polysyllabic words, and clarify the message.")
    else:
        hint = f"Fog Index = {fog:.1f} — within target (12-14). Text is good."

    return {"fog_index": round(fog, 2), "in_range": in_range, "hint": hint}
