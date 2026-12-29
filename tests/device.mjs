import assert from 'node:assert/strict'
import {calculate, searchNotes, deviceResult} from '../clients/web/device.js'
assert.equal(calculate('1.5 × (4+2) - 2^3'), '1')
assert.equal(calculate('-2^2'), '-4')
assert.equal(calculate('0.1+0.2'), '0.3')
for (const expr of ['eval(1)', '1/0', '(2', '3 4', '2^500','1e3', '1+']) {
  assert.throws(()=>calculate(expr))
}
assert.equal(searchNotes('咖啡豆\n咖啡不加糖\n秘密', '咖啡 糖'), '咖啡不加糖\n咖啡豆')
assert.equal(deviceResult({name:'shell',id:'x'}, ['shell']).ok,false)
assert.equal(deviceResult({name:'calculator',arguments:{expression:'2+2'}}, []).ok,false)
