// Emit 40 ms of mono PCM16 at a time. The call stays open between utterances.
class Capture extends AudioWorkletProcessor {
  samples = new Int16Array(640)
  i = 0
  process(inputs) {
    for (const x of inputs[0][0] || []) {
      this.samples[this.i++] = Math.max(-32768, Math.min(32767, x * 32768))
      if (this.i === this.samples.length) {
        this.port.postMessage(this.samples)
        this.i = 0
      }
    }
    return true
  }
}
registerProcessor('capture', Capture)
