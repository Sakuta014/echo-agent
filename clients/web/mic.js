// Silero V5 consumes 32 ms of mono PCM16 at 16 kHz.
class Capture extends AudioWorkletProcessor {
  samples = new Int16Array(512)
  i = 0
  process(inputs) {
    for (const x of inputs[0]?.[0] || []) {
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
