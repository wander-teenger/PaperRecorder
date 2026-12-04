"""Translate English paper titles with the bundled Argos model, entirely offline."""
import logging
import re
import sys
from functools import lru_cache
from pathlib import Path

TRANSLATION = Path(__file__).resolve().parent / "translation"
MODEL = TRANSLATION / "en-zh"
HAN = re.compile(r"[\u3400-\u9fff]")
NAMED_TITLE = re.compile(r"^([A-Za-z][\w-]{1,39})\s*[:：]\s*(.+)$")
TERMS = {
    r"depthwise (?:convolutional neural networks?|CNNs?)": "逐通道卷积神经网络",
    r"graph convolutional networks?": "图卷积网络",
    r"temporal convolutional networks?": "时序卷积网络",
    r"convolutional neural networks?": "卷积神经网络",
    r"spiking neural networks?": "脉冲神经网络",
    r"motor imagery": "运动想象",
    r"vision transformer": "视觉 Transformer",
    r"common spatial patterns?": "共空间模式",
    r"domain generalization": "域泛化",
    r"knowledge distillation": "知识蒸馏",
}
TERM_PATTERN = re.compile(r"\b(?:" + "|".join(f"({term})" for term in TERMS) + r")\b", re.I)


def protect_terms(text):
    replacements = {}
    translated_terms = tuple(TERMS.values())

    def replace(match):
        marker = f"QZX{len(replacements)}Q"
        replacements[marker] = translated_terms[match.lastindex - 1]
        return marker

    return TERM_PATTERN.sub(replace, text), replacements


@lru_cache(maxsize=1)
def engine():
    bundled_engine = TRANSLATION / "engine"
    if bundled_engine.is_dir():
        sys.path.insert(0, str(bundled_engine))
    import ctranslate2
    import sentencepiece

    # SentencePiece's Windows file loader can fail on paths containing Chinese.
    tokenizer = sentencepiece.SentencePieceProcessor(model_proto=(MODEL / "sentencepiece.model").read_bytes())
    translator = ctranslate2.Translator(str(MODEL / "model"), device="cpu", intra_threads=2)
    return tokenizer, translator


def translate_titles(titles):
    results = {}
    pending = []
    for title in titles:
        if HAN.search(title) or len(re.findall(r"[A-Za-z]{2,}", title)) < 2:
            continue
        match = NAMED_TITLE.fullmatch(title)
        pending.append((title, match[1] if match else "", match[2] if match else title))
    if not pending or not (MODEL / "model" / "model.bin").is_file():
        return results
    try:
        tokenizer, translator = engine()
        protected = [protect_terms(text) for _, _, text in pending]
        tokens = tokenizer.encode([text for text, _ in protected], out_type=str)
        output = translator.translate_batch(tokens, beam_size=4, max_batch_size=16, replace_unknowns=True)
        for (title, name, source), (_, terms), prediction in zip(pending, protected, output):
            translated = tokenizer.decode(prediction.hypotheses[0])
            if any(marker not in translated.upper() for marker in terms):
                plain = translator.translate_batch([tokenizer.encode(source, out_type=str)], beam_size=4,
                                                   replace_unknowns=True)[0]
                translated = tokenizer.decode(plain.hypotheses[0])
            else:
                for marker, chinese in terms.items():
                    translated = re.sub(rf"\s*{marker}\s*", chinese, translated, flags=re.I)
            translated = translated.replace("▁", " ").strip().rstrip("。.")
            if HAN.search(translated):
                results[title] = f"{name}：{translated}" if name else translated
    except (ImportError, OSError, RuntimeError, ValueError):
        logging.exception("Could not translate paper titles with the local model")
    return results
