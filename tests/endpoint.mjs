import assert from 'node:assert/strict'
import {Endpoint} from '../clients/web/endpoint.js'

const fixed=new Endpoint(false)
assert.equal(fixed.frame(7),null)
assert.equal(fixed.frame(16),'stop')
const e=new Endpoint(true)
assert.equal(e.frame(7),'check')
const stale=e.id
e.frame(0)
assert.equal(e.frame(7),'check')
assert.equal(e.result({id:stale,score:.99},8),false)
assert.equal(e.result({id:e.id,score:.8},9),true)
e.frame(0)
e.frame(7)
assert.equal(e.result({id:e.id,score:.2},9),false)
assert.notEqual(e.frame(16),'stop')
assert.equal(e.frame(19),'check')
assert.equal(e.result({id:e.id,score:.7},21),true)
e.frame(0)
e.frame(7)
assert.equal(e.frame(16),'stop')
e.frame(0)
e.frame(7)
assert.equal(e.result({id:e.id,score:null},9),false)
assert.equal(e.frame(16),'stop')
e.frame(0)
for (const quiet of [7,19]) {
  e.frame(quiet)
  assert.equal(e.result({id:e.id,score:.01},quiet+2),false)
}
assert.equal(e.frame(32),'stop')
