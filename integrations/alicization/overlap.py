"""Echo's conservative routing around the bundled local overlap classifier."""
import logging
import re
from time import perf_counter

from alicization.turn.overlap import LISTS_ZH, OVERLAP_STRIP_RE, OverlapJudge
from alicization.turn.stop_intent import detect_stop


# Match the whole utterance. The upstream short-utterance fallback would also
# swallow two-character corrections like “上海” or a request after “好的”.
_ACK = re.compile("(?:" + "|".join(map(re.escape, (*LISTS_ZH.aizuchi,
                  "好的", "是的", "对的", "是啊", "对啊", "好啊", "行啊", "我在听", "你继续"))) + ")+")


def rules(text):
    norm = OVERLAP_STRIP_RE.sub("", text)
    if not norm:
        return "ignore"
    stop = detect_stop(text)
    if stop and stop.kind == "bare":
        return "stop"
    if len(norm) <= 8 and _ACK.fullmatch(norm) and not any(c in text for c in "？?"):
        return "backchannel"
    return "speech"


def make_judge(version):
    return OverlapJudge({
        "model": f"builtin:overlap_textclf_{version}.json",
        "default_language": "zh", "ignore_chars": 0, "stop_interrupts": True,
        "list_interrupts": True, "latin_language": "en",
        "backchannel_closed_class": ["zh"], "closed_class": {"zh": {"max_rest": 1}},
    })


# Loaded once per process. A broken model must not abort an active call.
JUDGE = make_judge("v3en")
if JUDGE.model is None:
    logging.getLogger(__name__).warning("OverlapJudge unavailable, using rules")


def classify(text, *, sustained=False, use_model=True):
    start = perf_counter()
    norm = OVERLAP_STRIP_RE.sub("", text)
    decision = rules(text)
    details = {"mode": "rules", "source": "rules"}
    if use_model and norm:
        lang = "en" if norm.isascii() and re.search("[a-zA-Z]", norm) else "zh"
        try:
            if JUDGE.model is None or lang not in JUDGE.model.langs:
                raise ValueError("missing language weights")
            verdict, info = JUDGE.decide(text, lang, lang, sustained)
            details.update(mode="v3en", lang=lang, score=info["p_interrupt"],
                           threshold=info["threshold"], verdict=verdict)
            # Never discard a short correction ("上海"), a question or a
            # redirect just because the classifier predicts agreement.
            if (decision == "speech" and len(norm) > 2 and not detect_stop(text)
                    and not re.search(r"[?？吗嗎]|改|换|不对|但是|等等|等一下|别|我要|我想", text)):
                details["source"] = "judge"
                if verdict == "backchannel":
                    decision = "backchannel"
        except Exception:
            details["mode"] = "fallback"
    details["ms"] = round((perf_counter() - start) * 1000, 3)
    return decision, details
