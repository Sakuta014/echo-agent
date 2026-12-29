// Keep this allowlist small. No eval, shell, filesystem or remote module loading.
export function calculate(input) {
  if (typeof input !== 'string' || input.length > 160) throw Error('算式过长')
  const source = input.replaceAll('×','*').replaceAll('÷','/').replaceAll('**','^')
  const tokens = source.match(/\d+(?:\.\d*)?|\.\d+|\S/g) || []
  let i = 0
  const priority = {'+':1, '-':1, '*':2, '/':2, '^':3}
  function checked(x) {
    if (!Number.isFinite(x) || Math.abs(x)>Number.MAX_SAFE_INTEGER) throw Error('超出范围')
    return x
  }
  function parse(min) {
    const token=tokens[i++]
    let value
    if (token==='(') {
      value=parse(1)
      if (tokens[i++]!==')') throw Error('括号不匹配')
    } else if (token==='-' || token==='+') {
      value=(token==='-'?-1:1)*parse(3)
    } else {
      value=checked(Number(token))
    }
    while (priority[tokens[i]]>=min) {
      const op=tokens[i++]
      const right=parse(priority[op]+(op==='^'?0:1))
      if (op==='^' && (!Number.isInteger(right) || Math.abs(right)>100)) throw Error('指数无效')
      value=checked({'+':()=>value+right,'-':()=>value-right,'*':()=>value*right,
        '/':()=>value/right,'^':()=>value**right}[op]())
    }
    return value
  }
  const result=parse(1)
  if (i!==tokens.length) throw Error('无效算式')
  return String(Number.isInteger(result)?result:Number(result.toPrecision(14)))
}

const key='echo.personal.notes.v1'
export function readNotes() {
  try { return localStorage.getItem(key) || '' } catch { return '' }
}
export function saveNotes(text) {
  if (text.trim()) localStorage.setItem(key,text.trim())
  else localStorage.removeItem(key)
}

export function searchNotes(notes,query) {
  const normalize=s=>s.normalize('NFKC').toLowerCase()
  const terms=[...new Set(normalize(query).match(/[\p{L}\p{N}]+/gu))]
  return notes.split(/\r?\n/).map(line=>line.trim().slice(0,300)).filter(Boolean)
    .map(line=>({line,score:terms.filter(t=>normalize(line).includes(t)).length}))
    .filter(hit=>hit.score).sort((a,b)=>b.score-a.score)
    .slice(0,3).map(hit=>hit.line).join('\n') || '没有匹配的本机记忆。'
}

export function deviceResult(event,allowed) {
  const result={type:'device.result',id:event.id,ok:false}
  if (!allowed.includes(event.name)) return result
  try {
    if (event.name==='calculator') result.result=calculate(event.arguments.expression)
    else if (event.name==='memory_search') {
      const query=event.arguments.query
      if (typeof query!=='string' || !query.trim() || query.length>100) return result
      result.result=searchNotes(readNotes(),query)
    } else return result
    result.ok=true
  } catch { /* Return a failure without local exception details. */ }
  return result
}
