import unittest
from unittest.mock import patch

from integrations.alicization.overlap import classify, JUDGE, make_judge


class JudgeTest(unittest.TestCase):
    def test_v3en_keeps_v2_chinese(self):
        v2 = make_judge("v2")
        self.assertIsNotNone(JUDGE.model)
        self.assertEqual(v2.model.langs["zh"], JUDGE.model.langs["zh"])
        for text in ("上海", "等一下", "嗯我懂了", "嗯，我想补充一点"):
            for sustained in (False, True):
                self.assertEqual(v2.decide(text, "zh", "zh", sustained),
                                 JUDGE.decide(text, "zh", "zh", sustained))

    def test_local_judge_changes_a_decision(self):
        self.assertEqual(classify("嗯我懂了", use_model=False)[0], "speech")
        for text, lang in [("嗯我懂了", "zh"), ("okay", "en")]:
            decision, info = classify(text)
            self.assertEqual(decision, "backchannel")
            self.assertEqual(info["source"], "judge")
            self.assertEqual(info["lang"], lang)
            self.assertLess(info["score"], info["threshold"])

    def test_rules_override_and_fallback(self):
        for text in ("上海", "嗯，北京", "对，明天", "是这样吗", "好的改成上海"):
            self.assertEqual(classify(text)[0], "speech", text)
        self.assertEqual(classify("stop")[0], "stop")
        with patch.object(JUDGE, "model", None):
            decision, info = classify("好的好的")
            self.assertEqual((decision, info["mode"]), ("backchannel", "fallback"))
        with patch.object(JUDGE, "decide", side_effect=RuntimeError):
            decision, info = classify("上海")
            self.assertEqual((decision, info["mode"]), ("speech", "fallback"))
            self.assertEqual(classify("嗯嗯", use_model=False)[1]["mode"], "rules")
