const $ = id => document.getElementById(id)
const tabs = [...document.querySelectorAll('nav button')]
let mode, active
const config = await fetch('/api/config').then(r => r.json())
for (const [key, label, name] of [['asr','ASR',config.asr],['llm','Harness',config.model],['llm','Talker',config.talker],['tts','TTS',config.tts]]) {
  const card = document.createElement('div')
  const ready = config.ready[key]
  card.className = ready ? 'ready' : ''
  const caption = document.createElement('small')
  caption.textContent = label + (ready ? ' · 已配置' : ' · 需配置')
  card.append(caption, document.createElement('br'), name)
  $('providers').append(card)
}
$('meta').textContent = '音色 ID · ' + config.voice
const missing = Object.keys(config.ready).filter(k=>!config.ready[k])
$('summary').textContent += config.tts_error ? ' · ' + config.tts_error :
  missing.length ? ' · 缺少 ' + missing.join('、').toUpperCase() : ' · 已配置'
const status = text => $('state').textContent = text
const canvas = document.querySelector('canvas')
const pen = canvas.getContext('2d')
const color = pen.createLinearGradient(70,60,430,450)
color.addColorStop(0,'#23cfc0')
color.addColorStop(.48,'#3963f6')
color.addColorStop(1,'#ac52f3')
function waveform(id) {
  const ctx=$(id).getContext('2d')
  const levels=new Float32Array(75)
  ctx.strokeStyle=getComputedStyle($(id)).color
  ctx.lineWidth=5
  ctx.lineCap='round'
  return level=>{
    if (level===null) levels.fill(0)
    else {
      levels.copyWithin(0,1)
      levels[levels.length-1]=Math.min(1,Math.sqrt(Math.max(0,level-.004)*5))
    }
    ctx.clearRect(0,0,600,68)
    levels.forEach((v,i)=>{
      ctx.globalAlpha=.23+.77*v
      ctx.beginPath()
      ctx.moveTo(i*8+4,33-v*29)
      ctx.lineTo(i*8+4,35+v*29)
      ctx.stroke()
    })
  }
}
const micWave=waveform('micWave'), ttsWave=waveform('ttsWave')
const outputSamples=new Float32Array(2048)
function drawAudio(s,time) {
  if (!s) {
    micWave(null)
    ttsWave(null)
    return
  }
  if (time-s.lastSample<36) return
  s.lastSample=time
  micWave(s.muted?null:s.inputRms || 0)
  let power=0
  if (s.output && s.turn?.sources.size) {
    s.output.getFloatTimeDomainData(outputSamples)
    for (const x of outputSamples) power+=x*x
  }
  ttsWave(Math.sqrt(power/outputSamples.length))
}
function draw(time=0) {
  drawAudio(active,time)
  pen.clearRect(0,0,540,540)
  pen.strokeStyle = color
  pen.lineWidth = 2.2
  pen.globalAlpha = .58
  const level = active?.turn?.sources.size ? .45 : active?.level || 0
  for (let i=0;i<60;i++) {
    pen.beginPath()
    for (let j=0;j<=200;j++) {
      const a = j*Math.PI/100
      const r = 148+44*Math.cos(2*a+i*.052+time*.001)+
        (22+30*level)*Math.sin(3*a-i*.06-time*.002)
      pen.lineTo(270+r*Math.cos(a),270+r*Math.sin(a))
    }
    pen.closePath()
    pen.stroke()
  }
  if (active && mode==='voice') active.frame=requestAnimationFrame(draw)
}
function choose(next) {
  mode = next
  for (const tab of tabs) {
    tab.disabled = false
    tab.setAttribute('aria-pressed',String(tab.dataset.mode===mode))
  }
  const voice = mode==='voice'
  $('visual').hidden = $('clock').hidden = !voice
  $('input').hidden = voice
  $('input').disabled = $('go').disabled = false
  $('mute').hidden = $('cancel').hidden = true
  $('go').className = ''
  $('go').textContent = {voice:'开始通话',text:'发送并朗读',preview:'合成并播放'}[mode]
  $('hint').textContent = voice ? '停顿后自动回复，播放时说话可打断' : ''
  status(voice ? '准备好了吗？' : '等待输入')
  draw()
}
for (const tab of tabs) tab.onclick = () => choose(tab.dataset.mode)
choose('voice')

function bubble(who) {
  const box = document.createElement('div')
  box.className = who
  const label = document.createElement('small')
  label.textContent = who==='user' ? '你' : 'Echo'
  const p = document.createElement('p')
  box.append(label,p)
  $('log').append(box)
  while ($('log').childElementCount>60) $('log').firstChild.remove()
  return p
}
function show(p,text) {
  p.textContent = text
  $('log').scrollTop = $('log').scrollHeight
}
const traces = new Map()
let selectedRound
function showTimeline(round) {
  selectedRound=round
  const {times:m, mode:kind}=traces.get(round)
  const duration=(start,end)=>Number.isFinite(m[end]-m[start]) ?
    Math.round(m[end]-m[start])+' ms' : '—'
  const connection=role=>role+'.reused' in m?'复用连接':role+'.new' in m?'新连接':''
  const lines=[]
  if (kind==='voice') lines.push('提交 → 最终转写  '+duration('submit','transcript'))
  if (kind!=='preview') {
    const talk='talker.think' in m?'talker.think':'talker.final'
    for (const [role,start] of [['harness','harness.start'],['talker',talk]]) {
      const sent=role+'.sent'
      lines.push((role==='harness'?'Harness':'Talker')+'  '+connection(role)+
        ' · 发出前 '+duration(start,sent)+' · 等首字 '+duration(sent,role+'.first'))
    }
    lines.push('要点首字 → Talker 调用  '+duration('harness.first',talk),
      '回复首字 → 可朗读首段  '+duration('talker.first','reply'))
  }
  lines.push('TTS  '+('tts.reused' in m?'沿用会话':'')+' · 等待就绪 '+duration('tts','tts.start')+
    ' · 开轮至发文 '+duration('tts.start','tts.text')+' · 发文至音频 '+duration('tts.text','pcm'))
  const labels={'harness.start':'要点开始','harness.first':'要点首字','harness.done':'要点完成',
    'talker.think':'分段调用','talker.final':'收尾调用','talker.first':'回复首字',reply:'首段',
    transcript:'转写完成','tts.text':'合成发文',pcm:'音频首包'}
  if (kind!=='voice') delete labels.transcript
  const order=Object.keys(m).filter(k=>labels[k]).map(k=>labels[k]+' '+Math.round(m[k]))
  $('timelineTitle').textContent='第 '+round+' 轮 · 服务端耗时'
  $('timeline').textContent=lines.join('\n')+'\n'+order.join(' → ')
}
function recordTimes(t,times) {
  const entry=traces.get(t.round)
  entry.times=times
  const keys=Object.keys(times)
  const early=k=>k in times && (!('harness.done' in times) || keys.indexOf(k)<keys.indexOf('harness.done'))
  let result='—'
  if ('talker.think' in times || 'talker.final' in times) {
    result=early('pcm')?'首包提前':early('reply')?'首段提前':
      early('talker.sent')?'请求重叠':'talker.think' in times?'分段调用':'仅收尾'
  }
  entry.result=t.cells.tws.textContent=result
  if (selectedRound===t.round) showTimeline(t.round)
}
$('export').onclick=()=>{
  const rows=Array.from(traces.values(),({cells,...entry})=>({
    ...entry, interrupted:cells.total.parentNode.classList.contains('cut'),
    metrics:Object.fromEntries(Object.entries(cells).filter(([k])=>k!=='tws')
      .map(([k,c])=>[k,c.textContent==='—'?null:Number(c.textContent)]))
  }))
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob([JSON.stringify(rows,null,2)],{type:'application/json'}))
  link.download='echo-latency.json'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}
function startRow(t, round) {
  const row = $('rounds').insertRow(0)
  row.className='live'
  const select=document.createElement('button')
  select.textContent=round
  select.onclick=()=>{ showTimeline(round); $('breakdown').open=true }
  row.insertCell().append(select)
  t.cells={}
  for (const key of ['asr','harness','talker','tts','total','tws']) {
    t.cells[key]=row.insertCell()
    t.cells[key].textContent='—'
  }
  t.round=round
  traces.set(round,{round,mode,times:{},cells:t.cells})
  showTimeline(round)
  $('rounds').closest('.scroll').scrollTop=0
}
function mark(t,key,ms) {
  const cell=t.cells[key]
  if (cell?.textContent==='—' && Number.isFinite(ms)) cell.textContent=Math.round(ms)
}
function endTurn(s, interrupted=false) {
  const t = s.turn
  if (!t) return
  s.turn = null
  if (mode==='voice') {
    $('cancel').hidden=true
    $('hint').textContent='停顿后自动回复，播放时说话可打断'
  }
  const row=t.cells.total.parentNode
  row.className=interrupted?'cut':''
  if (interrupted) row.cells[0].firstChild.textContent+='*'
  if (mode!=='voice' || !t.done) t.ws.close()
  for (const src of t.sources) src.stop()
  if (t.question && mode==='voice') {
    // Keep the question on interruption, never feed unplayed answers back.
    s.history.push([t.question, interrupted ? '' : t.answer.slice(0,2000)])
    while (s.history.length>6 || new Blob([JSON.stringify(s.history)]).size>12000) s.history.shift()
  }
  if (interrupted) show(t.reply || t.user,(t.reply?.textContent || t.user.textContent)+' · 已中断')
}
function finish(s,message) {
  if (active!==s) return
  active = null
  endTurn(s,true)
  s.socket?.close()
  s.detector?.terminate()
  clearTimeout(s.loadTimer)
  $('vad').textContent='Silero VAD · 待机'
  clearInterval(s.timer)
  cancelAnimationFrame(s.frame)
  s.stream?.getTracks().forEach(track=>track.stop())
  s.mic?.close()
  s.ctx.close()
  choose(mode)
  status(message)
}
function listening(s) {
  status(s.muted ? '麦克风已静音' : '正在听')
}
function complete(s,t) {
  if (s.turn!==t || !t.done || t.sources.size) return
  endTurn(s)
  if (mode==='voice') listening(s)
  else finish(s,'播放完成')
}
function play(s,t,data) {
  if (!t.next) {
    if (mode==='voice') $('hint').textContent='播放时说话可打断'
    const now=performance.now()
    mark(t,'tts',now-t.synthesis)
    mark(t,'total',now-t.start)
    $('metrics').textContent = '提交至首包音频 · '+t.cells.total.textContent+' ms'
  }
  const pcm = new Int16Array(data)
  const buffer = s.ctx.createBuffer(1,pcm.length,t.rate)
  const samples = buffer.getChannelData(0)
  for (let i=0;i<pcm.length;i++) samples[i]=pcm[i]/32768
  const src = s.ctx.createBufferSource()
  src.buffer=buffer
  src.connect(s.output || s.ctx.destination)
  const when = Math.max(s.ctx.currentTime+.02,t.next||0)
  t.next=when+buffer.duration
  t.sources.add(src)
  src.onended=()=>{
    if (s.turn!==t) return
    t.sources.delete(src)
    t.played+=pcm.length
    if (!t.done && t.ws.readyState===1 && mode!=='preview')
      t.ws.send(JSON.stringify({type:'playback',samples:t.played}))
    complete(s,t)
  }
  src.start(when)
  status('Echo 正在说话')
}
function send(t,data) {
  if (t.ws.readyState===0) t.pending.push(data)
  else if (t.ws.readyState===1) {
    t.ws.send(data)
    if (data instanceof ArrayBuffer) {
      t.firstInput ??= performance.now()
      t.sentPackets++
    }
  }
}
function begin(s,text='') {
  endTurn(s,true)
  const path=mode==='voice'?'/api/turn?persistent=1&trace=1':'/api/turn?trace=1'
  const ws=s.socket?.readyState===WebSocket.OPEN ? s.socket :
    (s.socket=new WebSocket(new URL(path,location.href.replace(/^http/,'ws'))))
  const t = s.turn = {ws,user:bubble('user'),sources:new Set(),played:0,start:performance.now(),
    pending:[],packet:[],frames:0,sentPackets:0,quiet:0,recording:mode==='voice',answer:''}
  show(t.user,text || '…')
  $('round').textContent='第 '+(++s.round)+' 轮'
  startRow(t,s.round)
  $('metrics').textContent=''
  $('trace').textContent=mode==='preview'?'语音试听':'Think-First'
  status(t.recording?'正在听你说':'连接中…')
  ws.binaryType='arraybuffer'
  ws.onopen=()=>{
    if (s.turn!==t) return
    ws.send(JSON.stringify({mode,text,history:s.history}))
    for (const data of t.pending) send(t,data)
    t.pending=[]
  }
  if (ws.readyState===WebSocket.OPEN) ws.onopen()
  ws.onmessage=({data})=>{
    if (s.turn!==t) return
    if (data instanceof ArrayBuffer) return play(s,t,data)
    const e=JSON.parse(data)
    if (e.times) recordTimes(t,e.times)
    if ((e.type==='partial' || e.type==='transcript') && e.text.trim())
      mark(t,'asr',performance.now()-t.firstInput)
    switch(e.type) {
      case 'transport':
        if (!t.next) status(e.phase==='sent'?'模型请求已发出，等待首字':'连接超时，正在重连')
        break
      case 'latency': mark(t,e.role,e.ms); break
      case 'transcript': t.question=e.text; show(t.user,e.text); break
      case 'partial': show(t.user,e.text); break
      case 'tws': {
        if (!t.next && (e.phase==='harness.start' || e.phase.startsWith('talker.')))
          status(e.phase==='harness.start'?'正在连接要点模型':'正在连接回复模型')
        const labels={'harness.start':'生成要点','talker.think':'分段表达','harness.done':'要点完成','talker.final':'收尾表达'}
        $('trace').textContent+=' · '+(labels[e.phase] || e.phase)
        break
      }
      case 'llm': status('正在思考'); break
      case 'reply':
        t.answer=e.text
        show(t.reply ||= bubble('assistant'),e.text)
        break
      case 'tts': t.synthesis ??= performance.now(); t.rate=e.rate; status('正在合成语音'); break
      case 'done': t.done=true; complete(s,t); break
      case 'error':
        if (mode==='voice' && e.stage==='asr' && e.message.includes('45000081')) {
          $('metrics').textContent='浏览器发送 '+t.sentPackets+' 包 · '+e.message
          show(t.user,'识别等包超时，请再说一次')
          endTurn(s)
          listening(s)
        } else if (mode==='voice' && e.stage==='asr' && e.message.startsWith('未识别到语音')) {
          show(t.user,'没听清，请再说一次')
          endTurn(s)
          listening(s)
        } else finish(s,e.stage.toUpperCase()+' · '+e.message)
    }
  }
  ws.onclose=()=>{ if (s.turn===t && !t.done) finish(s,'连接已断开，请重试') }
  return t
}

// Five 32 ms frames per ASR packet.
function flush(t) {
  if (!t.packet.length) return
  const pcm=new Int16Array(t.packet.length*512)
  t.packet.forEach((frame,i)=>pcm.set(frame,i*512))
  send(t,pcm.buffer)
  t.packet=[]
}
function commit(t) {
  flush(t)
  t.recording=false
  t.start=performance.now()
  $('cancel').hidden=false
  $('hint').textContent='等待回复中，点「打断」可重新说'
  send(t,'stop')
  status('正在转写')
}
function append(t,frame) {
  t.packet.push(frame)
  t.frames++
  if (t.packet.length===5) flush(t)
}
function loadVad(s) {
  return new Promise((resolve,reject)=>{
    const worker=s.detector=new Worker('/speech.js?v=512',{type:'module'})
    const fail=()=>{
      clearTimeout(s.loadTimer)
      reject(new Error('Silero VAD 加载失败'))
      if (active===s) finish(s,'Silero VAD 运行失败，请刷新重试')
    }
    worker.onerror=fail
    s.loadTimer=setTimeout(fail,20000)
    worker.onmessage=({data})=>{
      if (data.ready) {
        clearTimeout(s.loadTimer)
        return resolve()
      }
      if (data.error || !Number.isFinite(data.probability)) return fail()
      if (data.epoch===s.epoch) {
        s.lastVad=performance.now()
        capture(s,data.frame,data.probability)
      }
    }
  })
}
function capture(s,frame,probability) {
  if (active!==s || s.muted) return
  $('vad').textContent='Silero · 人声 '+Math.round(probability*100)+'%'
  let energy=0
  for (const x of frame) energy+=x*x
  const rms=Math.sqrt(energy/frame.length)/32768
  s.inputRms=rms
  s.level=Math.min(1,rms*14)
  const t=s.turn
  if (t?.recording) {
    append(t,frame)
    t.quiet=probability<.35 ? t.quiet+1 : 0
    if (t.quiet>=23 || t.frames>=1870) commit(t)
    return
  }
  // A submitted turn owns the call until playback starts or the user cancels.
  if (t && !t.next) {
    s.speechFrames=0
    s.pre.length=0
    return
  }
  // Keep the stronger interruption threshold between playback chunks too.
  s.pre.push(frame)
  if (s.pre.length>13) s.pre.shift()
  const playing=Boolean(t?.next)
  s.speechFrames=probability >= (playing ? .8 : .6) ? s.speechFrames+1 : 0
  if (s.speechFrames<(playing?7:4)) return
  const next=begin(s)
  for (const part of s.pre) append(next,part)
  if (!next.sentPackets && !next.pending.length) flush(next)
  s.pre=[]
  s.speechFrames=0
}
async function start() {
  const voice=mode==='voice'
  const text=$('input').value.trim()
  if (!voice && !text) return status('请先输入文字')
  const required=voice?['asr','llm','tts']:mode==='text'?['llm','tts']:['tts']
  const absent=required.filter(k=>!config.ready[k])
  if (config.tts_error) return status(config.tts_error)
  if (absent.length) return status('请先配置 '+absent.join('、').toUpperCase()+' 密钥')
  const s=active={ctx:new AudioContext(),history:[],round:0,pre:[],speechFrames:0,epoch:0}
  tabs.forEach(tab=>tab.disabled=true)
  $('input').disabled=true
  $('log').replaceChildren()
  traces.clear()
  $('timelineTitle').textContent='等待首轮数据'
  $('timeline').textContent=''
  $('rounds').replaceChildren()
  $('round').textContent=$('trace').textContent=$('metrics').textContent=''
  $('cancel').hidden=voice
  $('cancel').textContent=voice?'打断':'取消'
  $('go').disabled=!voice
  if (voice) {
    $('clock').textContent='00:00'
    $('go').textContent='挂断'
    $('go').className='live'
    draw()
  }
  status(voice?'正在打开麦克风':'正在连接')
  try {
    await s.ctx.resume()
    if (active!==s) return
    if (!voice) return begin(s,text)
    s.output=s.ctx.createAnalyser()
    s.output.fftSize=outputSamples.length
    s.output.connect(s.ctx.destination)
    s.mic=new AudioContext({sampleRate:16000})
    status('正在加载 Silero VAD')
    await Promise.all([s.mic.resume(),s.mic.audioWorklet.addModule('/mic.js?v=512'),loadVad(s)])
    if (active!==s) return
    status('正在打开麦克风')
    s.stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}})
    if (active!==s) return s.stream.getTracks().forEach(track=>track.stop())
    s.stream.getAudioTracks()[0].onended=()=>finish(s,'麦克风已断开')
    s.node=new AudioWorkletNode(s.mic,'capture')
    s.node.onprocessorerror=()=>finish(s,'麦克风采集异常，请重新开始通话')
    s.node.port.onmessage=({data})=>{
      if (active!==s || s.muted) return
      if (data.length!==512) return finish(s,'采集帧长度不匹配，请刷新页面')
      s.lastMic=performance.now()
      s.detector.postMessage({frame:data,epoch:s.epoch},[data.buffer])
    }
    s.mic.createMediaStreamSource(s.stream).connect(s.node).connect(s.mic.destination)
    $('mute').hidden=false
    $('mute').textContent='静音'
    const connected=performance.now()
    s.timer=setInterval(()=>{
      const seconds=Math.floor((performance.now()-connected)/1000)
      const t=s.turn
      if (t?.recording) {
        const now=performance.now()
        $('metrics').textContent='已发送 '+t.sentPackets+' 包 · 待传 '+t.ws.bufferedAmount+' 字节'
        if (now-s.lastMic>3500 || now-s.lastVad>3500) {
          const source=now-s.lastMic>3500?'麦克风采集':'VAD 处理'
          commit(t)
          status(source+'中断，正在转写已录片段')
        }
      }
      if (t && !t.recording && !t.next)
        $('metrics').textContent='已等待 '+((performance.now()-t.start)/1000).toFixed(1)+' 秒'
      $('clock').textContent=[Math.floor(seconds/60),seconds%60].map(n=>String(n).padStart(2,'0')).join(':')
    },1000)
    listening(s)
  } catch(e) { finish(s,'启动失败 · '+e.message) }
}
$('mute').onclick=()=>{
  const s=active
  s.muted=!s.muted
  s.stream.getAudioTracks()[0].enabled=!s.muted
  s.pre=[]
  s.inputRms=s.level=s.speechFrames=0
  s.epoch++
  s.detector.postMessage({reset:true})
  $('vad').textContent=s.muted?'Silero · 已静音':'Silero · 监听中'
  $('mute').textContent=s.muted?'取消静音':'静音'
  if (s.turn?.recording) commit(s.turn)
  if (!s.turn) listening(s)
}
$('go').onclick=()=>active?finish(active,'通话已结束'):start()
$('cancel').onclick=()=>{
  const s=active
  if (!s) return
  if (mode!=='voice') return finish(s,'已取消')
  endTurn(s,true)
  s.speechFrames=0
  s.pre.length=0
  $('metrics').textContent='手动打断'
  listening(s)
}
window.addEventListener('pagehide',()=>{if(active) finish(active,'已结束')})
