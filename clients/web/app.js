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
const missing = Object.keys(config.ready).filter(k=>!config.ready[k])
$('summary').textContent += missing.length ? ' · 缺少 ' + missing.join('、').toUpperCase() : ' · 已配置'
const status = text => $('state').textContent = text
const canvas = document.querySelector('canvas')
const pen = canvas.getContext('2d')
const color = pen.createLinearGradient(70,60,430,450)
color.addColorStop(0,'#23cfc0')
color.addColorStop(.48,'#3963f6')
color.addColorStop(1,'#ac52f3')
function draw(time=0) {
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
  $('hint').textContent = voice ? '停顿后自动回复，说话即可打断' : ''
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
function endTurn(s, interrupted=false) {
  const t = s.turn
  if (!t) return
  s.turn = null
  t.ws.close()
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
  if (!t.next) $('metrics').textContent = '首包音频 · '+Math.round(performance.now()-t.start)+' ms'
  const pcm = new Int16Array(data)
  const buffer = s.ctx.createBuffer(1,pcm.length,t.rate)
  const samples = buffer.getChannelData(0)
  for (let i=0;i<pcm.length;i++) samples[i]=pcm[i]/32768
  const src = s.ctx.createBufferSource()
  src.buffer=buffer
  src.connect(s.ctx.destination)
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
  else if (t.ws.readyState===1) t.ws.send(data)
}
function begin(s,text='') {
  endTurn(s,true)
  const ws = new WebSocket(new URL('/api/turn',location.href.replace(/^http/,'ws')))
  const t = s.turn = {ws,user:bubble('user'),sources:new Set(),played:0,start:performance.now(),
    pending:[],packet:[],frames:0,quiet:0,recording:mode==='voice',answer:''}
  show(t.user,text || '…')
  $('round').textContent='第 '+(++s.round)+' 轮'
  $('metrics').textContent=''
  $('trace').textContent=mode==='preview'?'语音试听':'Think-First'
  status(t.recording?'正在听你说':'连接中…')
  ws.binaryType='arraybuffer'
  ws.onopen=()=>{
    if (s.turn!==t) return
    ws.send(JSON.stringify({mode,text,history:s.history}))
    for (const data of t.pending) ws.send(data)
    t.pending=[]
  }
  ws.onmessage=({data})=>{
    if (s.turn!==t) return
    if (data instanceof ArrayBuffer) return play(s,t,data)
    const e=JSON.parse(data)
    switch(e.type) {
      case 'transcript': t.question=e.text; show(t.user,e.text); break
      case 'partial': show(t.user,e.text); break
      case 'tws': {
        const labels={'harness.start':'生成要点','talker.think':'分段表达','harness.done':'要点完成','talker.final':'收尾表达'}
        $('trace').textContent+=' · '+(labels[e.phase] || e.phase)
        break
      }
      case 'llm': status('正在思考'); break
      case 'reply':
        t.answer=e.text
        show(t.reply ||= bubble('assistant'),e.text)
        break
      case 'tts': t.rate=e.rate; status('正在合成语音'); break
      case 'done': t.done=true; complete(s,t); break
      case 'error':
        if (mode==='voice' && e.stage==='asr' && e.message.startsWith('未识别到语音')) {
          show(t.user,'没听清，请再说一次')
          endTurn(s)
          listening(s)
        } else finish(s,e.stage.toUpperCase()+' · '+e.message)
    }
  }
  ws.onclose=()=>{ if (s.turn===t && !t.done) finish(s,'连接已断开，请重试') }
  return t
}

// Detect speech on 40 ms frames, batch five frames per ASR packet.
function flush(t) {
  if (!t.packet.length) return
  const pcm=new Int16Array(t.packet.length*640)
  t.packet.forEach((frame,i)=>pcm.set(frame,i*640))
  send(t,pcm.buffer)
  t.packet=[]
}
function commit(t) {
  flush(t)
  t.recording=false
  t.start=performance.now()
  send(t,'stop')
  status('正在转写')
}
function append(t,frame) {
  t.packet.push(frame)
  t.frames++
  if (t.packet.length===5) flush(t)
}
function capture(s,frame) {
  if (active!==s || s.muted) return
  let energy=0
  for (const x of frame) energy+=x*x
  const rms=Math.sqrt(energy/frame.length)/32768
  s.level=Math.min(1,rms*14)
  const t=s.turn
  const threshold=Math.max(.012,3*s.noise)
  if (t?.recording) {
    append(t,frame)
    t.quiet=rms<threshold*.65 ? t.quiet+1 : 0
    if (t.quiet>=18 || t.frames>=1495) commit(t)
    return
  }
  // Preserve the onset while waiting for sustained speech, including during playback.
  s.pre.push(frame)
  if (s.pre.length>10) s.pre.shift()
  const playing=t?.sources.size>0
  if (rms>threshold*(playing?1.8:1)) s.loud++
  else {
    s.loud=0
    if (!playing) s.noise=.96*s.noise+.04*rms
  }
  if (s.loud<(playing?5:3)) return
  const next=begin(s)
  for (const part of s.pre) append(next,part)
  s.pre=[]
  s.loud=0
}
async function start() {
  const voice=mode==='voice'
  const text=$('input').value.trim()
  if (!voice && !text) return status('请先输入文字')
  const required=voice?['asr','llm','tts']:mode==='text'?['llm','tts']:['tts']
  const absent=required.filter(k=>!config.ready[k])
  if (absent.length) return status('请先配置 '+absent.join('、').toUpperCase()+' 密钥')
  const s=active={ctx:new AudioContext(),history:[],round:0,pre:[],noise:.002,loud:0}
  tabs.forEach(tab=>tab.disabled=true)
  $('input').disabled=true
  $('log').replaceChildren()
  $('round').textContent=$('trace').textContent=$('metrics').textContent=''
  $('cancel').hidden=voice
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
    s.mic=new AudioContext({sampleRate:16000})
    await Promise.all([s.mic.resume(),s.mic.audioWorklet.addModule('/mic.js')])
    if (active!==s) return
    s.stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}})
    if (active!==s) return s.stream.getTracks().forEach(track=>track.stop())
    s.stream.getAudioTracks()[0].onended=()=>finish(s,'麦克风已断开')
    s.node=new AudioWorkletNode(s.mic,'capture')
    s.node.port.onmessage=({data})=>capture(s,data)
    s.mic.createMediaStreamSource(s.stream).connect(s.node).connect(s.mic.destination)
    $('mute').hidden=false
    $('mute').textContent='静音'
    const connected=performance.now()
    s.timer=setInterval(()=>{
      const seconds=Math.floor((performance.now()-connected)/1000)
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
  s.level=s.loud=0
  $('mute').textContent=s.muted?'取消静音':'静音'
  if (s.turn?.recording) commit(s.turn)
  if (!s.turn) listening(s)
}
$('go').onclick=()=>active?finish(active,'通话已结束'):start()
$('cancel').onclick=()=>finish(active,'已取消')
window.addEventListener('pagehide',()=>{if(active) finish(active,'已结束')})
