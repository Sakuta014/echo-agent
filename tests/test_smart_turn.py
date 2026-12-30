import asyncio
import unittest
from unittest.mock import AsyncMock, Mock

import numpy as np

from packages.asr.providers.volc.continuous import ContinuousASR
from packages.runtime.coordinator import AudioInput
from packages.runtime.smart_turn import WINDOW, features
from server.app import score_endpoint


class EndpointTest(unittest.IsolatedAsyncioTestCase):
    def test_features(self):
        pcm = np.arange(WINDOW, dtype='<i2').tobytes()
        spec = features(pcm)
        self.assertEqual(spec.shape, (1, 80, 800))
        self.assertTrue(np.isfinite(spec).all())
        np.testing.assert_array_equal(spec, features(bytes(1024) + pcm))
        np.testing.assert_array_equal(features(pcm[-3200:]), features(bytes(1600) + pcm[-3200:]))

    async def test_failure_is_not_a_positive_decision(self):
        ws = Mock(closed=False, send_json=AsyncMock())
        model = Mock()
        model.score.side_effect = RuntimeError()
        await score_endpoint(ws, model, 5, bytes(512))
        ws.send_json.assert_awaited_once_with(dict(type="endpoint.score", id=5, score=None))

    async def test_speech_boundary_uses_actual_silence(self):
        asr = ContinuousASR(None)
        asr.opening = asyncio.create_task(asyncio.sleep(0))
        asr.warm = Mock()
        asr._check = Mock()
        asr._settle = AsyncMock(return_value="确认")
        asr.ws = Mock(send_bytes=AsyncMock())
        chunks = AudioInput()
        chunks.put_nowait(bytes(32000))
        chunks.trailing_ms = 288
        chunks.put_nowait(None)
        await asr.recognize(chunks, AsyncMock())
        asr._settle.assert_awaited_once_with(712)
        # Retries after stop must not block on a second sentinel.
        async with asyncio.timeout(1):
            self.assertEqual([chunk async for chunk in chunks], [])
