// Browser resamples the mic to the context's 16 kHz rate. Flush the last partial packet on stop.
class Capture extends AudioWorkletProcessor {
  constructor() {
    super()
    this.samples = new Int16Array(3200)
    this.i = 0
    this.active = true
    this.port.onmessage = () => {
      this.active = false
      if (this.i) this.port.postMessage(this.samples.slice(0, this.i).buffer)
      this.port.postMessage('stop')
    }
  }
  process(inputs) {
    if (!this.active) return false
    for (const x of inputs[0][0] || []) {
      this.samples[this.i++] = Math.max(-32768, Math.min(32767, x * 32768))
      if (this.i === this.samples.length) {
        this.port.postMessage(this.samples.buffer)
        this.i = 0
      }
    }
    return true
  }
}
registerProcessor('capture', Capture)
