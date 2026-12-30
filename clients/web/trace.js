// Render user and tool data as text only. No storage, network or HTML interpolation.
export function renderTrace(trace, label) {
  const names = {
    thinker:'Thinker 请求', 'thinker.done':'Thinker 完成',
    'opener.skipped':'跳过非候选开场', 'talker.opener':'Talker 开场', 'talker.think':'Talker 分段', 'talker.final':'Talker 收尾',
    'tool.start':'调用工具', 'tool.end':'工具完成', 'tool.error':'工具失败',
    'segment.accepted':'采纳分段', 'tts.input':'TTS 读取首段', 'pcm.first':'服务端收到首包 PCM'
  }
  const node=(parent,tag,text)=>{
    const el=document.createElement(tag)
    if (text!==undefined) el.textContent=text
    parent.append(el)
    return el
  }
  const box=document.createElement('details')
  box.className='turnTrace'
  const events=trace.events
  const end=events.find(e=>e.phase==='thinker.done')
  const pcm=events.find(e=>e.phase==='pcm.first')
  const first=events.find(e=>e.phase.startsWith('talker.'))
  const title=label+' · '+(trace.serial?'串行':trace.first_segment==='speak_first'?'Talker First':'Thinker First')+' · '+events[0].messages.at(-1).content.slice(0,45)
  node(box,'summary',title)
  if (end && first && pcm) {
    const gap=(a,b)=>a.ms<b.ms?'提前 '+(b.ms-a.ms):a.ms>b.ms?'晚 '+(a.ms-b.ms):'相差 0'
    node(box,'p','相对 Thinker 完成，Talker 启动'+gap(first,end)+' ms，PCM 首包'+gap(pcm,end)+' ms。')
  }
  if (!trace.live && first?.phase==='talker.opener') {
    const next=events.find(e=>e.phase==='talker.think' || e.phase==='talker.final')
    const accepted=events.find(e=>e.phase==='segment.accepted')
    const used=accepted && (!next || events.indexOf(accepted)<events.indexOf(next))
    node(box,'p',used?'开场已采纳　'+accepted.text:'开场未采纳')
  }
  for (const e of events) {
    const row=node(box,'div')
    row.className='traceRow'
    node(row,'span',e.ms+' ms')
    const body=node(row,'div')
    node(body,'strong',names[e.phase]+(e.name?' · '+e.name:''))
    if (e.text) node(body,'p',e.text)
    if (!e.messages) continue
    const meta=[e.model]
    if (e.first_ms!=null) meta.push('首字 +'+(e.first_ms-e.ms)+' ms')
    if (!trace.live && e.end_ms==null) meta.push('流未自然结束')
    node(body,'small',meta.join(' · '))
    if (e.phase.startsWith('talker.')) {
      const input=JSON.parse(e.messages.at(-1).content)
      node(body,'p','要点（'+input['回答要点'].length+' 字）　'+input['回答要点'])
      node(body,'p','已说　'+(input['已说']||'空'))
      if (e.available_notes!==input['回答要点']) node(body,'p','调用时累计要点　'+e.available_notes)
    }
    const raw=node(body,'details')
    node(raw,'summary','查看完整 messages 和工具定义')
    node(raw,'pre',JSON.stringify({messages:e.messages,tools:e.tools},null,2))
  }
  if (!trace.live) node(box,'p','提交合成的回复　'+trace.reply)
  return box
}
