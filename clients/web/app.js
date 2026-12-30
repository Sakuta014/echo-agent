import {Endpoint} from '/endpoint.js'
import {renderTrace} from '/trace.js'
import {deviceResult, readNotes, saveNotes} from '/device.js'
const $ = id => document.getElementById(id)
const tabs = [...document.querySelectorAll('nav button')]
let mode, active
const config = await fetch('/api/config').then(r => r.json())
if (!config.smart_turn) {
  $('endpoint').value='fixed'
  $('endpoint').options[0].disabled=true
  $('endpointStatus').textContent='Smart Turn 未加载，使用固定判停'
}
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
const desktop=new URLSearchParams(location.search).get('desktop')==='1'
if (desktop) {
  document.title='Echo · 桌面通话'
  document.body.classList.add('desktop')
  $('compact').hidden=$('shortcuts').hidden=false
  $('compact').onclick=()=>{
    const mini=document.body.classList.toggle('compact')
    $('compact').textContent=mini?'完整视图':'精简视图'
    window.resizeTo(mini?420:980,mini?660:840)
  }
  window.addEventListener('keydown',e=>{
    if (e.repeat || e.isComposing || e.target.tagName==='TEXTAREA') return
    if (e.altKey && e.key==='Enter' && mode==='voice') $('go').click()
    if (e.altKey && e.code==='KeyM' && !$('mute').hidden) $('mute').click()
    if (e.key==='Escape' && !$('cancel').hidden) $('cancel').click()
  })
}
function capabilities() {
  if (!config.tools_enabled) return []
  return readNotes()?['calculator','memory_search']:['calculator']
}
function showTools() {
  if (!config.tools_enabled) {
    $('deviceInfo').textContent='服务端已关闭工具调用'
    return
  }
  $('deviceInfo').textContent='本机 · '+capabilities().join(' / ')+'　服务端 · '+config.server_tools.join(' / ')
}
$('notes').value=readNotes()
showTools()
$('saveNotes').onclick=()=>{
  try {
    saveNotes($('notes').value)
    showTools()
    $('noteState').textContent=readNotes()?'已保存，下轮可检索':'已清空'
  } catch { $('noteState').textContent='保存失败，请检查本机存储权限' }
}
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
  if (desktop) $('compact').hidden=mode!=='voice'
  const voice = mode==='voice'
  $('visual').hidden = $('clock').hidden = !voice
  $('input').hidden = voice
  $('input').disabled = $('go').disabled = false
  $('mute').hidden = $('cancel').hidden = true
  $('go').className = ''
  $('go').textContent = {voice:'开始通话',text:'发送并朗读',preview:'合成并播放'}[mode]
  $('hint').textContent = voice ? (config.continuous ? '持续识别已开启，静音时长也可能计费' : '停顿后自动回复，等待时可补充，播放时可插话') : ''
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
function updateStrategy() {
  const serial=$('serial').checked
  $('firstSegment').disabled=serial
  $('strategy').textContent=serial?'串行':$('firstSegment').value==='speak_first'?'Talker First':'Thinker First'
}
$('serial').onchange=$('firstSegment').onchange=updateStrategy
updateStrategy()
let traceEpoch=0, textTraceCount=0
$('clearTraces').onclick=()=>{
  traceEpoch++
  textTraceCount=0
  $('promptTraces').replaceChildren()
  $('judgeEvents').replaceChildren()
  $('judgePanel').hidden=true
}
$('inspectPrompts').onchange=()=>{
  $('traceNotice').hidden=!$('inspectPrompts').checked
  if ($('traceNotice').hidden) $('clearTraces').click()
}
function startRow(t, round) {
  const row = $('rounds').insertRow(0)
  row.className='live'
  row.insertCell().textContent=round
  t.cells={}
  t.timings={}
  for (const key of ['asr','silence','asrFinal','harness','tools','harness_done','talker_start','talker_lead','talker','tts','total']) {
    t.cells[key]=row.insertCell()
    t.cells[key].textContent='—'
  }
  $('rounds').closest('.scroll').scrollTop=0
}
function mark(t,key,ms) {
  const cell=t.cells[key]
  if (!cell || key in t.timings || !Number.isFinite(ms)) return
  t.timings[key]=Math.round(ms)
  cell.textContent=t.timings[key]
  if (key==='harness_done' || key==='talker_start') {
    const {harness_done, talker_start}=t.timings
    if (harness_done!=null && talker_start!=null) {
      t.cells.talker_lead.textContent=harness_done-talker_start
    }
  }
}
function endTurn(s, interrupted=false, merged=false) {
  const t = s.turn
  if (!t) return
  s.turn = null
  if (mode==='voice') {
    $('cancel').hidden=true
    $('hint').textContent='停顿后自动回复，等待时可补充，播放时可插话'
  }
  const row=t.cells.total.parentNode
  row.className=interrupted?'cut':''
  if (interrupted) row.cells[0].textContent+='*'
  const probing=!!s.probe
  s.probe=null
  if (probing && active===s) s.ctx.resume()
  if (mode==='voice' && interrupted && (!t.done || probing) && active===s && t.ws.readyState===1) {
    // Ignore old PCM until the server has cancelled synthesis and drained this turn.
    t.ws.cancels = (t.ws.cancels || 0) + 1
    t.ws.send(JSON.stringify({type:'cancel'}))
  } else if (mode!=='voice' || !t.done) t.ws.close()
  for (const src of t.sources) src.stop()
  if (!merged && t.question && mode==='voice') {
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
  if (s.turn!==t || s.probe || !t.done || t.sources.size) return
  endTurn(s)
  if (mode==='voice') listening(s)
  else finish(s,'播放完成')
}
function play(s,t,data) {
  if (!t.next) {
    if (mode==='voice') $('hint').textContent='等待时可补充，播放时可插话'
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
function callSocket() {
  const path='/api/turn?persistent=1&trace=1'+(config.continuous?'&continuous=1':'')
  return new WebSocket(new URL(path,location.href.replace(/^http/,'ws')))
}
function begin(s,text='',merged=false) {
  endTurn(s,true,merged)
  const transcribed=mode==='voice' && !!text
  if (mode!=='voice') {
    s.socket=new WebSocket(new URL('/api/turn?trace=1',location.href.replace(/^http/,'ws')))
  } else if (!s.socket || s.socket.readyState>WebSocket.OPEN) {
    s.socket=callSocket()
  }
  const ws=s.socket
  const t = s.turn = {ws,user:bubble('user'),sources:new Set(),played:0,start:performance.now(),
    pending:[],packet:[],frames:0,sentPackets:0,quiet:0,recording:mode==='voice' && !transcribed,question:text,answer:''}
  if (t.recording) {
    t.endpoint=new Endpoint(config.smart_turn && $('endpoint').value==='smart')
    $('endpointStatus').textContent=t.endpoint.label+' · 正在听'
  }
  show(t.user,text || '…')
  $('round').textContent='第 '+(++s.round)+' 轮'
  startRow(t,s.round)
  const inspect_prompts=$('inspectPrompts').checked
  const serial=$('serial').checked
  const first_segment=serial?'think_first':$('firstSegment').value
  const opening=first_segment==='speak_first'
  const epoch=traceEpoch
  if (mode!=='preview') t.cells.total.parentNode.cells[0].append(serial?' 串行':opening?' 先说':' 先想')
  $('metrics').textContent=''
  $('trace').textContent=mode==='preview'?'语音试听':$('strategy').textContent
  status(t.recording?'正在听你说':'连接中…')
  ws.binaryType='arraybuffer'
  ws.onopen=()=>{
    if (s.turn!==t) return
    t.allowed=capabilities()
    ws.send(JSON.stringify({mode:transcribed?'text':mode,text,history:s.history,device_tools:t.allowed,inspect_prompts,serial,first_segment}))
    for (const data of t.pending) send(t,data)
    t.pending=[]
  }
  if (ws.readyState===WebSocket.OPEN) ws.onopen()
  ws.onmessage=({data})=>{
    if (ws.cancels) {
      if (typeof data==='string' && JSON.parse(data).type==='cancelled') ws.cancels--
      return
    }
    if (s.turn!==t) return
    if (data instanceof ArrayBuffer) return play(s,t,data)
    const e=JSON.parse(data)
    if ((e.type==='partial' || e.type==='transcript') && e.text.trim())
      mark(t,'asr',performance.now()-t.firstInput)
    switch(e.type) {
      case 'endpoint.score':
        if (t.recording && t.endpoint.result(e,t.quiet)) commit(t)
        break
      case 'overlap.partial':
        if (s.probe) {
          if (e.text.trim()) s.probe.asr ??= performance.now()-s.probe.firstInput
          if (e.decision==='speech' || e.decision==='stop') s.ctx.suspend()
          status('正在听插话 · '+e.text)
        }
        break
      case 'overlap.final':
        if (s.probe) resolveOverlap(s,t,e)
        break
      case 'transport':
        if (!t.next) status(e.phase==='sent'?'模型请求已发出，等待首字':'连接超时，正在重连')
        break
      case 'prompt_input':
      case 'prompt_trace': {
        if (inspect_prompts && epoch===traceEpoch && $('inspectPrompts').checked) {
          const list=$('promptTraces')
          const live=e.type==='prompt_input'
          if (live) (t.inputs ||= []).push(e.event)
          const snapshot=live?{serial,first_segment,events:t.inputs,live}:e
          t.traceLabel ||= mode==='text'?'文字 · 第 '+(++textTraceCount)+' 次':'语音 · 第 '+s.round+' 轮'
          const box=renderTrace(snapshot,t.traceLabel)
          box.open=t.traceBox?.open ?? true
          if (t.traceBox) {
            const expanded=[...t.traceBox.querySelectorAll('details')].map(el=>el.open)
            box.querySelectorAll('details').forEach((el,i)=>el.open=!!expanded[i])
            t.traceBox.replaceWith(box)
          } else list.prepend(box)
          t.traceBox=box
          while (list.childElementCount>12) list.lastElementChild.remove()
        }
        break
      }
      case 'latency': mark(t,e.role,e.ms); break
      case 'transcript':
        if (t.endpoint) mark(t,'asrFinal',performance.now()-t.start)
        t.question=e.text
        show(t.user,e.text)
        break
      case 'partial': show(t.user,e.text); break
      case 'device.call':
        send(t,JSON.stringify(deviceResult(e,t.allowed)))
        break
      case 'tool': {
        const action={'tool.start':'调用','tool.end':'完成','tool.error':'失败'}[e.phase]
        if (e.phase!=='tool.start') {
          t.toolMs=(t.toolMs||0)+e.ms
          t.cells.tools.textContent=t.toolMs
        }
        const place=e.location==='device'?'本机':'服务端'
        const elapsed=e.phase==='tool.start'?'':' '+e.ms+' ms'
        $('trace').textContent+=' · '+place+action+' '+e.name+elapsed
        break
      }
      case 'tws': {
        if (!t.next && (e.phase==='harness.start' || e.phase.startsWith('talker.')))
          status(e.phase==='harness.start'?'正在连接要点模型':'正在连接回复模型')
        const labels={'harness.start':'生成要点','talker.opener':'并行开场','talker.think':'分段表达','harness.done':'要点完成','talker.final':'收尾表达'}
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
        if (s.probe && mode==='voice') {
          t.done=true
          t.failure=e.stage.toUpperCase()+' · '+e.message
          status('上一轮未完成，正在听补充')
          break
        }
        if (mode==='voice' && e.stage==='asr' && e.message.includes('45000081')) {
          $('metrics').textContent='浏览器发送 '+t.sentPackets+' 包 · '+e.message
          show(t.user,'识别等包超时，请再说一次')
          endTurn(s)
          listening(s)
        } else if (mode==='voice' && e.stage==='asr' && /^(未识别到语音|ASR 连接中断)/.test(e.message)) {
          show(t.user,'没听清，请再说一次')
          endTurn(s)
          listening(s)
        } else finish(s,e.stage.toUpperCase()+' · '+e.message)
    }
  }
  ws.onclose=()=>{ if (s.turn===t && (!t.done || s.probe)) finish(s,'连接已断开，请重试') }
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
// The main request keeps running while this ASR-only utterance is classified.
// Acknowledgements never reach the LLM or enter conversation history.
function probeSpeech(s,t) {
  const p=s.probe={ws:t.ws,packet:[],frames:0,sentPackets:0,quiet:0,recording:true,
    pending:t.pending,waiting:s.beforeReply,buffer:[],epoch:traceEpoch,inspect:$('inspectPrompts').checked}
  if (p.waiting) s.ctx.suspend()
  send(p,JSON.stringify({type:'overlap',judge:$('overlapJudge').value}))
  status(p.waiting?'正在听补充':'正在听插话')
  return p
}
function logOverlap(p,e,action) {
  if (!p.inspect || p.epoch!==traceEpoch || !$('inspectPrompts').checked) return
  const j=e.judge
  const parts=[p.waiting?'等待期':'播放期',e.text || '无转写']
  if (j) {
    if (j.mode==='v3en') {
      parts.push('V3EN '+j.lang,'打断分数 '+j.score.toFixed(4),'阈值 '+j.threshold.toFixed(4),
        '判定依据 '+(j.source==='judge'?'分类器与过滤条件':'优先规则'))
    } else parts.push(j.mode==='fallback'?'模型不可用，回退规则':'纯规则')
    parts.push('判断 '+j.ms+' ms')
  }
  parts.push(action)
  const row=document.createElement('div')
  row.textContent=parts.join(' · ')
  const list=$('judgeEvents')
  list.prepend(row)
  while (list.childElementCount>12) list.lastElementChild.remove()
  $('judgePanel').hidden=false
}
function resolveOverlap(s,t,e) {
  const p=s.probe
  if (p.recording) send(p,'stop') // ASR failed before local VAD finished.
  s.probe=null
  if (e.decision==='speech') {
    const combined=p.waiting && t.question ? t.question+'\n'+e.text : ''
    const merge=!!combined && combined.length<=2000
    const next=begin(s,merge?combined:e.text,merge)
    next.start=p.start
    next.firstInput=p.firstInput
    mark(next,'asr',p.asr)
    $('metrics').textContent=merge?'已合并补充内容':'已打断并转入新问题'
  } else if (e.decision==='stop') {
    endTurn(s,true)
    listening(s)
    $('metrics').textContent='语音叫停'
  } else {
    $('metrics').textContent=e.decision==='backchannel'?'附和 · '+e.text+' · 继续回复':'插话未识别 · 继续回复'
    status(t.next?'Echo 正在说话':'等待回复')
    complete(s,t)
    if (t.failure) $('metrics').textContent=t.failure
  }
  logOverlap(p,e,$('metrics').textContent)
  s.ctx.resume()
  for (const [frame,probability] of p.buffer) capture(s,frame,probability)
}
function commit(t) {
  flush(t)
  t.recording=false
  t.start=performance.now()
  $('cancel').hidden=false
  $('hint').textContent='等待时可继续补充，点「打断」可取消'
  if (t.endpoint) {
    const silence=t.quiet*32
    mark(t,'silence',silence)
    $('endpointStatus').textContent=t.endpoint.label+' · 静音 '+silence+' ms'
    t.cells.total.parentNode.cells[0].title=$('endpointStatus').textContent
  }
  if (t.endpoint?.smart) send(t,JSON.stringify({type:'endpoint.stop',silence_ms:t.quiet*32}))
  else send(t,'stop')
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
const END_SILENCE_FRAMES = 16 // 512 ms at 32 ms per Silero frame
function capture(s,frame,probability) {
  if (active!==s || s.muted) return
  $('vad').textContent='Silero · 人声 '+Math.round(probability*100)+'%'
  let energy=0
  for (const x of frame) energy+=x*x
  const rms=Math.sqrt(energy/frame.length)/32768
  s.inputRms=rms
  s.level=Math.min(1,rms*14)
  const t=s.probe || s.turn
  if (s.probe && !t.recording) {
    // Preserve another sentence spoken while the probe waits for ASR final.
    if (t.buffer.length<1870) t.buffer.push([frame,probability])
    return
  }
  if (t?.recording) {
    append(t,frame)
    t.quiet=probability<.35 ? t.quiet+1 : 0
    // OverlapJudge keeps its fixed window so brief acknowledgements aren't split.
    const action=t.endpoint?t.endpoint.frame(t.quiet):(t.quiet>=END_SILENCE_FRAMES?'stop':null)
    if (action==='stop' || t.frames>=1870) commit(t)
    else if (action==='check') {
      flush(t)
      send(t,JSON.stringify({type:'endpoint.check',id:t.endpoint.id}))
    }
    return
  }
  // Keep pre-roll even while waiting for ASR, tools, or the first PCM packet.
  s.pre.push(frame)
  if (s.pre.length>13) s.pre.shift()
  const playing=Boolean(t?.next)
  s.speechFrames=probability >= (playing ? .8 : .6) ? s.speechFrames+1 : 0
  if (s.speechFrames===1) s.beforeReply=!!t && !playing
  if (s.speechFrames<(playing && !s.beforeReply?7:4)) return
  const next=t?probeSpeech(s,t):begin(s)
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
    if (config.continuous) s.socket=callSocket()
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
      const t=s.probe || s.turn
      if (t?.recording) {
        const now=performance.now()
        $('metrics').textContent='已发送 '+t.sentPackets+' 包 · 待传 '+t.ws.bufferedAmount+' 字节'
        if (now-s.lastMic>3500 || now-s.lastVad>3500) {
          const source=now-s.lastMic>3500?'麦克风采集':'VAD 处理'
          commit(t)
          status(source+'中断，正在转写已录片段')
        }
      }
      if (!s.probe && t && !t.recording && !t.next)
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
  const recording=s.probe || s.turn
  if (recording?.recording) commit(recording)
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
