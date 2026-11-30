// 웹앱 모드: 계산은 브라우저에서, 시세는 arsha.io에서 직접 조회, 상자 수정값(소유자만 편집)·선택값은 Cloudflare(D1)에 동기화
import seed from '../../data/bdo_trade_db.seed.json'
import META from './meta.js'
import * as core from './core.js'

const TTL = 60_000
const CHUNK = 40
const priceCache = new Map() // id -> {p, t}
let state = null
let db = null

async function server(path, opts) {
  const r = await fetch(path, { credentials: 'same-origin', ...opts })
  if (r.status === 401 || r.status === 403) throw new Error('접근 권한이 없습니다. 초대 링크로 다시 접속해 주세요.')
  if (!r.ok) throw new Error(`서버 오류 (${r.status})`)
  return r.json()
}

let rev = 0
const setBoxes = (res) => {
  rev = res.rev || 0
  state.boxes = Object.fromEntries(Object.entries(res.boxes || {}).filter(([, d]) => d))
  db = core.applyOverrides(seed, state.boxes)
}

async function ready() {
  if (state) return
  const [st, bx] = await Promise.all([server('/api/state'), server('/api/boxes')])
  state = st
  setBoxes(bx)
}

async function ownerCall(path, method, body) {       // 오류 메시지를 그대로 보여주기 위한 별도 호출
  const r = await fetch(path, { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) })
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(j.error || `서버 오류 (${r.status})`)
  return j
}

const parseItems = (data) => {
  const out = {}, stock = {}
  for (const o of Array.isArray(data) ? data : data && typeof data === 'object' ? [data] : []) {
    if (!o || o.id == null || (o.sid ?? 0) !== 0 || o.id in out) continue
    out[o.id] = Number(o.basePrice) || 0
    if (Number.isFinite(o.currentStock)) stock[o.id] = o.currentStock
  }
  return { prices: out, stock }
}

async function fetchChunk(ids, signal) {
  for (const v of ['v2', 'v1']) {
    try {
      const r = await fetch(`https://api.arsha.io/${v}/kr/item?id=${ids.join(',')}`, { signal })
      if (!r.ok) continue
      const got = parseItems(await r.json())
      if (Object.keys(got.prices).length) return got
    } catch (e) { if (e.name === 'AbortError') throw e }
  }
  return { prices: {}, stock: {}, failed: true }       // v2·v1 모두 실패(접속 불가 등)
}

async function getPrices(idSet, force, signal) {
  const now = Date.now()
  const need = [...idSet].filter((i) => force || !(priceCache.get(i)?.t > now - TTL))   // 새로고침해도 옛 시세는 남겨 둠(접속 실패 시 대체)
  const chunks = []
  for (let i = 0; i < need.length; i += CHUNK) chunks.push(need.slice(i, i + CHUNK))
  const results = await Promise.all(chunks.map((c) => fetchChunk(c, signal)))
  const failed = results.some((g) => g.failed)
  const t = Date.now()
  results.forEach((got, k) => {
    for (const id of chunks[k]) if (id in got.prices) priceCache.set(id, { p: got.prices[id], s: got.stock[id], t })
  })
  const prices = {}, stocks = {}
  const have = [...idSet].filter((id) => priceCache.has(id))
  if (failed && !have.length) throw new Error('시세 서버(arsha.io)에 연결하지 못했습니다. 인터넷 연결을 확인한 뒤 "시세 새로고침"을 눌러 주세요.')
  const warn = failed ? `시세 서버에 연결하지 못해 마지막으로 받은 시세(${new Date(Math.max(...have.map((id) => priceCache.get(id).t))).toTimeString().slice(0, 8)})를 사용 중입니다.` : ''
  for (const id of idSet) { prices[id] = priceCache.get(id)?.p || 0; const st = priceCache.get(id)?.s; if (st != null) stocks[id] = st }
  return { prices, stocks, warn }
}

const clock = () => new Date().toTimeString().slice(0, 8)
const getBox = (cat, name) => {
  const b = db[cat]?.[name]
  if (!b) throw new Error('상자를 찾을 수 없음')
  return b
}
const params = (s) => {
  let lvl
  try { lvl = core.levelNo(s.level_title, s.level_sub) } catch { throw new Error('잘못된 무역 레벨') }
  return [lvl, core.distanceBonus(s.dept, s.dest)]
}

export async function api(path, opts = {}) {
  await ready()
  const url = new URL(path, 'http://x')
  const p = url.pathname
  const method = (opts.method || 'GET').toUpperCase()
  if (p === '/api/meta') {
    return {
      villages: META.villages, dests: META.dests, categories: META.categories, level_counts: META.level_counts,
      distance: META.distance, boxes: Object.fromEntries(META.categories.map((c) => [c, core.orderedBoxes(db, c)])),
      saved_sel: state.sel || null,
    }
  }
  if (p === '/api/owner/status') {                    // 관리자 여부 + 다른 기기(PC)의 수정 반영
    const [o, bx] = await Promise.all([server('/api/owner/status'), server('/api/boxes')])
    if ((bx.rev || 0) !== rev) setBoxes(bx)
    return { owner: o.owner, version: rev }
  }
  if (p === '/api/owner/unlock') return ownerCall('/api/owner/unlock', 'POST', JSON.parse(opts.body))
  if (p === '/api/owner/lock') return ownerCall('/api/owner/lock', 'POST')
  if (p === '/api/box' && method === 'GET') return structuredClone(getBox(url.searchParams.get('cat'), url.searchParams.get('name')))
  if (p === '/api/box' && method === 'PUT') {
    const b = JSON.parse(opts.body)
    const box = getBox(b.cat, b.name)
    if (b.materials.length !== box.materials.length) throw new Error('재료 개수는 변경할 수 없음')
    const edited = structuredClone(box)
    Object.assign(edited, { box_id: b.box_id, basePrice: b.basePrice, bsp: b.bsp })
    b.materials.forEach((m, i) => {
      Object.assign(edited.materials[i], { name: m.name, id: m.id, amount: m.amount })
      if (m.alt) edited.materials[i].alt = m.alt.map((a) => ({ tier: a.tier, name: a.name, id: Number(a.id || 0), ...(a.qty ? { qty: Number(a.qty) } : {}) }))
    })
    const diff = core.diffBox(structuredClone(seed[b.cat][b.name]), edited)
    const key = `${b.cat}/${b.name}`
    const res = await ownerCall('/api/owner/box', 'PUT', { key, diff })
    if (diff) state.boxes[key] = diff; else delete state.boxes[key]
    rev = res.rev || rev
    db = core.applyOverrides(seed, state.boxes)
    return structuredClone(db[b.cat][b.name])
  }
  if (p === '/api/codex-price') return { price: 0 }
  throw new Error('지원하지 않는 요청: ' + p)
}

export async function post(path, s, signal) {
  await ready()
  const [lvl, dist] = params(s)
  if (path === '/api/calc') {
    const box = getBox(s.cat, s.box)
    const rev = core.revenueOf(box, lvl, dist)
    const { prices, stocks, warn } = await getPrices(core.boxIds(box), s.force, signal)
    const routes = core.applyStock(core.evaluateBox(box, prices, rev, core.TIER_LABEL[core.crateTier(s.cat, s.box, box)] || '최종품'), stocks, s.count || 10)
    return { revenue: rev, base_missing: (box.basePrice || 0) === 0, routes, best: core.bestIndex(routes), at: clock(), warn }
  }
  if (path === '/api/rank') {
    const { prices, stocks, warn } = await getPrices(core.allIds(db, META.categories), s.force, signal)
    const rows = META.categories.flatMap((c) => core.rankRows(db, c, prices, stocks, lvl, dist, s.count || 10, s.skip_short !== false))
    rows.sort((a, b) => ((b.ok && !b.out) - (a.ok && !a.out)) || ((b.profit || 0) - (a.profit || 0)))
    return { rows, at: clock(), warn }
  }
  if (path === '/api/top') {
    const { prices, stocks, warn } = await getPrices(core.allIds(db, META.categories), s.force, signal)
    const cats = {}
    for (const c of META.categories) {
      const rows = core.rankRows(db, c, prices, stocks, lvl, dist, s.count || 10, s.skip_short !== false)
      cats[c] = { rows: rows.filter((r) => r.ok && !r.out).slice(0, 10), missing: rows.filter((r) => !r.ok).length, out: rows.filter((r) => r.out).length }
    }
    return { cats, at: clock(), warn }
  }
  throw new Error('지원하지 않는 요청: ' + path)
}

let selTimer
export function saveSel(sel) {
  clearTimeout(selTimer)
  selTimer = setTimeout(() => {
    ready().then(() => server('/api/state/sel', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(sel) })).catch(() => {})
  }, 800)
}
