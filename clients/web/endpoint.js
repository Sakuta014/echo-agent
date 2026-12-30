// Each frame contains 32 ms of mono audio. Only the current uninterrupted
// pause can end a turn. A stale answer must never commit later speech.
let sequence=0
export class Endpoint {
  constructor(smart) {
    this.smart=smart
    this.reset()
  }
  reset() {
    this.id=null
    this.wait=false
    this.label=this.smart?'Smart Turn':'固定'
  }
  frame(quiet) {
    if (!quiet) return this.reset()
    if (!this.smart) return quiet>=16?'stop':null
    if (quiet===7 || (this.wait && quiet===19)) {
      this.id=++sequence
      this.sent=performance.now()
      return 'check'
    }
    if (this.id!==null && quiet>=(this.wait?28:16)) {
      this.label='超时回退'
      return 'stop'
    }
    if (quiet>=(this.wait?32:16)) return 'stop'
  }
  result({id,score},quiet) {
    if (!quiet || id===null || id!==this.id) return false
    this.id=null
    if (!Number.isFinite(score) || score<0 || score>1) {
      this.label='模型回退'
      this.wait=false
      return quiet>=16
    }
    this.label='Smart Turn '+score.toFixed(2)+' · 往返 '+Math.round(performance.now()-this.sent)+' ms'
    this.wait=score<.5
    if (this.wait) this.label+=' · 延长等待'
    return !this.wait
  }
}
