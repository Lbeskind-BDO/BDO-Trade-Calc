import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import * as core from '../src/core.js'

const fx = JSON.parse(readFileSync(new URL('./fixtures.json', import.meta.url), 'utf8'))
const seed = JSON.parse(readFileSync(new URL('../../data/bdo_trade_db.seed.json', import.meta.url), 'utf8'))
const db = core.applyOverrides(seed, {})

test('레벨 번호가 파이썬과 동일', () => {
  for (const [k, v] of Object.entries(fx.level_map)) { const [t, s] = k.split(' '); assert.equal(core.levelNo(t, Number(s)), v, k) }
})

test('상자 순서가 파이썬과 동일', () => {
  for (const [cat, names] of Object.entries(fx.order)) assert.deepEqual(core.orderedBoxes(db, cat), names, cat)
})

test('경로 계산(수익/원가/수량/ok)이 파이썬과 동일', () => {
  for (const c of fx.cases) {
    const box = db[c.cat][c.name]
    const prices = Object.fromEntries(Object.entries(c.prices).map(([k, v]) => [Number(k), v]))
    assert.deepEqual([...core.boxIds(box)].sort((a, b) => a - b), c.ids, c.name)
    const rev = core.revenueOf(box, c.lvl, c.dist)
    assert.equal(rev, c.rev, c.name)
    const routes = core.evaluateBox(box, prices, rev)
    assert.equal(routes.length, c.routes.length, c.name)
    routes.forEach((r, i) => {
      const e = c.routes[i]
      assert.equal(r.label, e.label); assert.equal(r.cost, e.cost, c.name); assert.equal(r.ok, e.ok, c.name)
      assert.equal(r.profit, e.profit, c.name); assert.deepEqual(r.rows.map(({ id, ...x }) => x), e.rows, c.name)
      if (e.rate == null) assert.equal(r.rate, null); else assert.ok(Math.abs(r.rate - e.rate) <= 0.1, `${c.name} rate`)
    })
    assert.equal(core.bestIndex(routes), c.best, c.name)
  }
})

test('오버라이드: seed 대비 차이만 저장하고 다시 적용하면 동일', () => {
  const key = '광석류/강철 주괴 상자'
  const edited = JSON.parse(JSON.stringify(db['광석류']['강철 주괴 상자']))
  edited.basePrice = 12345; edited.materials[0].alt[0].id = 9999; edited.materials[0].alt[1].qty = 3
  const d = core.diffBox(seed['광석류']['강철 주괴 상자'], edited)
  assert.deepEqual(d, { basePrice: 12345, mats: { 0: { alt: { '고급|녹아내린 철 조각': { id: 9999 }, '고급|석탄': { qty: 3 } } } } })
  assert.deepEqual(core.applyOverrides(seed, { [key]: d })['광석류']['강철 주괴 상자'], edited)
  assert.equal(core.diffBox(seed['광석류']['강철 주괴 상자'], db['광석류']['강철 주괴 상자']), null)
})

test('재고 확인: 부족한 경로는 제외하고 다음 후보를 고른다 (Python apply_stock/rank_rows 와 동일 규칙)', async () => {
  const core = await import('../src/core.js')
  const box = { basePrice: 100000, bsp: 1, materials: [{ name: 'A', id: 1, amount: 10, alt: [{ tier: '일반', name: 'a', id: 2 }] }] }
  const prices = { 1: 1000, 2: 100, 4901: 100 }
  const routes = core.applyStock(core.evaluateBox(box, prices, 500000), { 1: 100, 2: 79 }, 10)   // 최종품 필요 100 (재고 100: 충분), 일반 필요 10*8*10=800 (재고 79: 부족)
  assert.equal(routes[0].short.length, 0); assert.equal(routes[1].short.length, 1); assert.equal(routes[1].rows[0].need, 800)
  const db = { 광석류: { X: box } }
  const skip = core.rankRows(db, '광석류', prices, { 1: 100, 2: 79 }, 150, 150, 10, true)[0]
  assert.equal(skip.route, '최종품'); assert.equal(skip.out, false)
  const none = core.rankRows(db, '광석류', prices, { 1: 5, 2: 5 }, 150, 150, 10, true)[0]
  assert.equal(none.out, true)
  const show = core.rankRows(db, '광석류', prices, { 1: 5, 2: 5 }, 150, 150, 10, false)[0]
  assert.equal(show.out, false); assert.ok(show.short.length > 0)
})
