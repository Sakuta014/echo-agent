from integrations.alicization.tws_backend import PlaybackMonitor


class Playback:
    def __init__(self):
        self.monitor = PlaybackMonitor()
        self.pending = self.seen = self.sent = self.played = 0
        self.rate = 24000
        self.lead = 0.0

    def feedback(self, samples):
        if type(samples) is not int or not self.played <= samples <= self.sent:
            raise ValueError("无效播放进度")
        self.played = samples
        self.monitor.update_from_controller({
            "unplayed_s": (self.sent - samples) / self.rate,
            "pending_clauses": self.pending, "seen_clauses": self.seen,
            "tts_lead_s": self.lead,
        })
