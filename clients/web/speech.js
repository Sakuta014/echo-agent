import * as ort from '/vad/ort.wasm.min.mjs'

ort.env.wasm.numThreads=1
ort.env.wasm.wasmPaths=new URL('/vad/',location.href).href
const model=await ort.InferenceSession.create('/vad/silero_vad_v5.onnx',{executionProviders:['wasm']})
const rate=new ort.Tensor('int64',BigInt64Array.of(16000n),[])
const input=new Float32Array(64+512)
let state
function reset() {
  input.fill(0)
  state=new ort.Tensor('float32',new Float32Array(256),[2,1,128])
}
async function infer({frame,epoch}) {
  if (!frame) return reset()
  for (let i=0;i<512;i++) input[64+i]=frame[i]/32768
  const result=await model.run({input:new ort.Tensor('float32',input,[1,576]),sr:rate,state})
  state=result.stateN
  input.copyWithin(0,512)
  postMessage({frame,epoch,probability:result.output.data[0]},[frame.buffer])
}
reset()
// Keep recurrent state in capture order, including mute resets.
let queue=Promise.resolve()
onmessage=({data})=>{
  queue=queue.then(()=>infer(data)).catch(()=>postMessage({error:true}))
}
postMessage({ready:true})
