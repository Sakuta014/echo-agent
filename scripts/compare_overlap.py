"""Offline, hand-labelled regression cases. Run with PYTHONPATH=. python scripts/compare_overlap.py."""
from statistics import median, quantiles
from integrations.alicization.overlap import JUDGE, classify, make_judge, rules

CASES = {
    "backchannel": ("好的好的 是 嗯嗯 对对对 明白 知道了 没错 是的 好的 我在听 你继续 太好了 "
                    "嗯我懂了 你继续说 你接着说 哦这样啊 我在听呢 我知道了 嗯好呀 原来是这样啊 "
                    "嗯我明白了 哈哈太有意思了 是的我知道了 继续讲").split(),
    "speech": ("上海 北京的 好的改成上海 是？ 是北京吗 是明天 不是 明天呢 停车场在哪 等一下 "
               "好的我想问一下 我说的是下午 你先等等 改成后天 那上海呢 说慢点 好的但是换一个 "
               "哦那价格呢 对了明天呢 是上海 好的，别查了 嗯先暂停 继续查天气 请再说一遍 嗯，北京 对，明天 是这样吗").split(),
    "stop": "停 停一下 别说了 算了 不用查了 停停停".split(),
}

if __name__ == "__main__":
    v2 = make_judge("v2")
    samples = [(text, label) for label, texts in CASES.items() for text in texts]
    print("Chinese final transcripts:", len(samples))
    for label, fn in [("rules", rules), ("v2", v2), ("v3en", JUDGE), ("hybrid", classify)]:
        errors = []
        for text, expected in samples:
            if fn is rules:
                actual = fn(text)
            elif fn is classify:
                actual = fn(text)[0]
            else:
                verdict, info = fn.decide(text, "zh", "zh", False)
                assert "p_interrupt" in info
                actual = "backchannel" if verdict == "backchannel" else "speech"
            # Compare keep vs interrupt. The upstream judge doesn't split bare stops.
            if (actual == "backchannel") != (expected == "backchannel"):
                errors.append((text, expected))
        print(label, len(samples)-len(errors), "missed interruptions",
              sum(y != "backchannel" for _, y in errors), "errors", errors)
    times = [classify(samples[i % len(samples)][0])[1]["ms"] for i in range(10000)]
    print("Hybrid ms P50/P95", median(times), quantiles(times, n=100)[94])
