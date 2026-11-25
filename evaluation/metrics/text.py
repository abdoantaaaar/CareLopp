import re
import unicodedata


def normalize_arabic(value):
    value = unicodedata.normalize("NFC", value).replace("ـ", "")
    value = re.sub(r"[\u064b-\u065f\u0670]", "", value)
    value = value.translate(str.maketrans("أإآى٠١٢٣٤٥٦٧٨٩", "اااي0123456789"))
    # Preserve negation, numbers, units and letters; do not stem or infer drug names.
    return " ".join(re.sub(r"[^\w\s]", " ", value).casefold().split())


def edit_distance(a, b):
    row = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        updated = [i]
        for j, right in enumerate(b, 1):
            updated.append(min(updated[-1] + 1, row[j] + 1, row[j-1] + (left != right)))
        row = updated
    return row[-1]


def error_rates(reference, hypothesis, *, normalized=False):
    if normalized:
        reference, hypothesis = normalize_arabic(reference), normalize_arabic(hypothesis)
    words = reference.split()
    chars = list(reference.replace(" ", ""))
    return {"wer": edit_distance(words, hypothesis.split()) / len(words) if words else None,
            "cer": edit_distance(chars, list(hypothesis.replace(" ", ""))) / len(chars) if chars else None}
