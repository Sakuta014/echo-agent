const $ = id => document.getElementById(id)
const tabs = [...document.querySelectorAll('nav button')]
let mode, active
const config = await fetch('/api/config').then(r => r.json())
for (const [key, label, name] of [['asr','ASR',config.asr],['llm','Harness',config.model],['llm','Talker',config.talker],['tts','TTS',config.tts]]) {
  const card = document.createElement('div')
  const ready = config.ready[key]
  card.className = ready ? 'ready' : ''
  const caption = document.createElement('small')
  caption.textContent = label + (ready ? ' · 已配置' : ' · 缺密钥')
  card.append(caption, document.createElement('br'), name)
  $('providers').append(card)
}
$('meta').textContent = '音色 ID · ' + config.voice
function choose(next) {
  mode = next
  for (const tab of tabs) {
    tab.disabled = false
    tab.setAttribute('aria-pressed', String(tab.dataset.mode === mode))
  }
  $('input').hidden = mode === 'voice'
  $('input').disabled = false
  $('go').disabled = false
  $('go').textContent = {voice:'开始录音',text:'发送并朗读',preview:'合成并播放'}[mode]
  $('cancel').disabled = true
}
for (const tab of tabs) tab.onclick = () => {
  choose(tab.dataset.mode)
  $('state').textContent = mode === 'voice' ? '点击开始，再次点击结束录音' : '等待输入'
}
choose(!config.ready.llm ? 'preview' : config.ready.asr ? 'voice' : 'text')
$('state').textContent = '就绪'
function finish(t, message) {
  if (active !== t) return
  active = null
  clearTimeout(t.timer)
  t.stream?.getTracks().forEach(track => track.stop())
  t.ws?.close()
  t.mic?.close()
  t.ctx.close()
  choose(mode)
  $('state').textContent = message
}
function stop(t) {
  if (active !== t || !t.node) return
  clearTimeout(t.timer)
  $('go').disabled = true
  $('state').textContent = '等待最终转写…'
  t.node.port.postMessage('flush')
}
function play(t, data) {
  if (!t.heardAudio) {
    t.heardAudio = true
    $('metrics').textContent = '首包音频 · ' + Math.round(performance.now()-t.start) + ' ms'
  }
  const pcm = new Int16Array(data)
  const buffer = t.ctx.createBuffer(1, pcm.length, t.rate)
  const samples = buffer.getChannelData(0)
  for (let i=0;i<pcm.length;i++) samples[i] = pcm[i]/32768
  const src = t.ctx.createBufferSource()
  src.buffer = buffer
  src.connect(t.ctx.destination)
  const when = Math.max(t.ctx.currentTime + 0.02, t.next || 0)
  src.start(when)
  t.next = when + buffer.duration
  t.count++
  src.onended = () => {
    t.count--
    t.played = (t.played || 0) + pcm.length
    if (active === t && t.ws.readyState === 1 && !t.done && mode !== 'preview') {
      t.ws.send(JSON.stringify({type:'playback', samples:t.played}))
    }
    if (t.done && !t.count) finish(t,'播放完成')
  }
  $('state').textContent = '正在播放…'
}
async function start() {
  const text = $('input').value.trim()
  if (mode !== 'voice' && !text) return $('state').textContent = '请先输入文字'
  const missing = ({voice:['asr','llm','tts'],text:['llm','tts'],preview:['tts']})[mode].filter(k=>!config.ready[k])
  if (missing.length) return $('state').textContent = '请先配置 ' + missing.join('、').toUpperCase() + ' 密钥'
  const t = active = {ctx:new AudioContext(),count:0}
  tabs.forEach(tab=>tab.disabled=true)
  $('input').disabled = $('go').disabled = true
  $('cancel').disabled = false
  $('answer').textContent = $('heard').textContent = '—'
  $('metrics').textContent = ''
  $('trace').textContent = mode === 'preview' ? '' : 'Think-First'
  $('state').textContent = '连接中…'
  try {
    await t.ctx.resume()
    if (mode === 'voice') {
      t.mic = new AudioContext({sampleRate:16000})
      await t.mic.resume()
      await t.mic.audioWorklet.addModule('/mic.js')
      if (active !== t) return
      t.stream = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true}})
      if (active !== t) return t.stream.getTracks().forEach(track=>track.stop())
      t.node = new AudioWorkletNode(t.mic,'capture')
    }
    if (active !== t) return
    const ws = t.ws = new WebSocket(new URL('/api/turn', location.href.replace(/^http/,'ws')))
    ws.binaryType = 'arraybuffer'
    ws.onopen = () => {
      if (active !== t) return
      t.start = performance.now()
      ws.send(JSON.stringify({mode,text:mode==='voice'?'':text}))
      if (!t.node) return
      t.node.port.onmessage = ({data}) => {
        if (active !== t || ws.readyState !== 1) return
        if (data === 'stop') {
          t.start = performance.now()
          t.stream.getTracks().forEach(track=>track.stop())
        }
        ws.send(data)
      }
      t.mic.createMediaStreamSource(t.stream).connect(t.node).connect(t.mic.destination)
      $('state').textContent = '录音中…'
      $('go').textContent = '结束并发送'
      $('go').disabled = false
      t.timer = setTimeout(()=>stop(t),59500)
    }
    ws.onmessage = ({data}) => {
      if (active !== t) return
      if (data instanceof ArrayBuffer) return play(t,data)
      const event = JSON.parse(data)
      switch (event.type) {
        case 'partial': case 'transcript': $('heard').textContent = event.text; break
        case 'tws': {
          const label = {'harness.start':'生成要点','talker.think':'分段表达','harness.done':'要点完成','talker.final':'收尾表达'}
          $('trace').textContent += '  ·  ' + label[event.phase]
          break
        }
        case 'llm': $('state').textContent = '等待模型回答…'; break
        case 'reply': $('answer').textContent = event.text; break
        case 'tts': t.rate = event.rate; $('state').textContent = '合成语音中…'; break
        case 'error': finish(t,event.stage.toUpperCase()+' · '+event.message); break
        case 'done': t.done = true; if (!t.count) finish(t,'播放完成'); break
      }
    }
    ws.onclose = () => { if (!t.done) finish(t,'连接已断开，请重试') }
  } catch (e) { finish(t,'启动失败 · '+e.message) }
}
$('cancel').onclick = () => { if (active) finish(active,'已取消') }
$('go').onclick = () => active ? stop(active) : start()
