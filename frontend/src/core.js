// 검은사막 가공무역 계산기 - 순수 계산 로직 (backend/core.py의 JS 포팅. 동일성은 frontend/tests로 검증)
import META from './meta.js'

export const BSP_ID = META.bsp_id
export const RATIO = META.ratio

export function levelNo(title, sub) {
  let i = 0
  for (const [t, n] of Object.entries(META.level_counts)) {
    if (t === title) {
      if (sub < 1 || sub > n) throw new Error('잘못된 무역 레벨')
      return i + sub
    }
    i += n
  }
  throw new Error('잘못된 무역 레벨')
}

export const distanceBonus = (dept, dest) => META.distance[dept]?.[dest] ?? 150.0

export const revenueOf = (box, level, dist) =>
  Math.floor((box.basePrice || 0) * (1 + dist / 100) * (1 + level / 200 + 0.05))

export function boxIds(box) {
  const ids = new Set([BSP_ID])
  for (const m of box.materials || []) {
    ids.add(m.id || 0)
    for (const a of m.alt || []) ids.add(a.id || 0)
  }
  ids.delete(0)
  return ids
}

export const TIER_LABEL = { 일반: '일반', 고급: '고급', 최상급: '특상품' }

// 가공 없이 같은 등급 재료 10개로 만드는 상자의 등급(가공 경로가 있으면 null).
// 작물·버섯은 상자 이름이 곧 등급, 광석·목재는 가공(alt)이 없는 상자(원석/원목 10개)만 일반.
export function crateTier(cat, name, box) {
  if (cat === '작물류' || cat === '버섯류') return name.startsWith('특상품') ? '최상급' : name.startsWith('고급 ') ? '고급' : '일반'
  if (box && !(box.materials || []).some((m) => (m.alt || []).length)) return '일반'
  return null
}

export function orderedBoxes(db, cat) {
  const names = Object.keys(db[cat] || {})
  const norm = new Map(names.map((n) => [n.replace(/ /g, ''), n]))
  const first = []
  for (const want of META.first_boxes[cat] || []) {
    const n = norm.get(want.replace(/ /g, ''))
    if (n && !first.includes(n)) {
      first.push(n)
      if ((cat === '작물류' || cat === '버섯류') && !n.startsWith('특상품') && !n.startsWith('고급 ')) {
        for (const pre of ['고급 ', '특상품 ']) {
          const twin = norm.get((pre + n).replace(/ /g, ''))
          if (twin && !first.includes(twin)) first.push(twin)
        }
      }
    }
  }
  return [...first, ...names.filter((n) => !first.includes(n))]
}

const round1 = (x) => Math.round(x * 10) / 10

export function evaluateBox(box, prices, revenue, finalLabel = '최종품') {
  const bspP = prices[BSP_ID] || 0
  const bspAmt = box.bsp ?? 1
  const mats = box.materials || []
  const plans = [[`${finalLabel} 구매`, null]]
  for (const [label, tier] of [['고급 가공', '고급'], ['일반 가공', '일반']]) {
    if (mats.some((m) => (m.alt || []).some((a) => a.tier === tier))) plans.push([label, tier])
  }
  return plans.map(([label, tier]) => {
    const rows = []
    let total = 0
    let ok = true
    const add = (name, id, qty) => {
      const price = id > 0 ? prices[id] || 0 : 0
      if (price <= 0) ok = false
      rows.push({ id, name, price, qty, sub: price * qty })
      total += price * qty
    }
    for (const m of mats) {
      if (tier === null) { add(m.name, m.id || 0, m.amount); continue }
      const alts = (m.alt || []).filter((a) => a.tier === tier)
      if (!alts.length) { add(`${m.name} (직접 구매)`, m.id || 0, m.amount); continue }
      for (const a of alts) add(`${a.name} (${tier})`, a.id || 0, m.amount * (a.qty ?? RATIO[tier]))
    }
    if (bspP <= 0) ok = false
    rows.push({ id: BSP_ID, name: '블랙스톤 가루', price: bspP, qty: bspAmt, sub: bspP * bspAmt })
    total += bspP * bspAmt
    const profit = revenue - total
    return { label, tier, rows, cost: total, ok, profit, rate: total > 0 ? round1((profit / total) * 100) : null }
  })
}

export function bestIndex(routes) {
  let best = 0, bp = -Infinity
  routes.forEach((r, i) => { if (r.ok && r.profit > bp) { bp = r.profit; best = i } })
  return best
}

// 거래소 재고(currentStock)로 각 재료가 상자 count개 분량이 되는지 표시. 재고를 모르면(undefined) 부족으로 보지 않는다.
export function applyStock(routes, stocks, count = 1) {
  for (const r of routes) {
    r.short = []
    for (const row of r.rows) {
      const st = stocks?.[row.id]
      row.stock = st ?? null
      row.need = row.qty * count
      row.short = st != null && row.id > 0 && row.id !== BSP_ID && st < row.need   // 블랙스톤 가루는 거래소 재고가 0 으로 내려와도 부족 판정에서 제외
      if (row.short) r.short.push(row.name)
    }
    // 이 경로의 병목 재료(재고÷필요수량 최소)의 거래소 재고 개수 — 일반/고급/최상급별 표시용
    const known = r.rows.filter((x) => x.id !== BSP_ID && x.id > 0 && x.qty > 0 && x.stock != null)
    const low = known.length ? known.reduce((a, c) => (c.stock / c.qty < a.stock / a.qty ? c : a)) : null
    r.limitStock = low ? low.stock : null
  }
  return routes
}

// ---- 카테고리 순위 / TOP 10
export function rankRows(db, cat, prices, stocks, lvl, dist, count = 10, skip = true) {
  const rows = []
  for (const n of orderedBoxes(db, cat)) {
    const b = db[cat][n]
    if ((b.basePrice || 0) <= 0) continue
    const ct = crateTier(cat, n, b)
    const routes = applyStock(evaluateBox(b, prices, revenueOf(b, lvl, dist), TIER_LABEL[ct] || '최종품'), stocks, count)
    const stk = { 일반: null, 고급: null, 최상급: null}
    const tk = (t) => t || ct || '최상급'
    for (const r of routes) stk[tk(r.tier)] = { n: r.limitStock, short: r.short.length > 0 }
    const okr = routes.filter((r) => r.ok)
    const avail = okr.filter((r) => !r.short.length)
    const pool = skip && avail.length ? avail : okr
    if (pool.length) {
      const r = pool.reduce((a, c) => (c.profit > a.profit ? c : a))
      rows.push({ box: n, route: r.label.split(' ')[0], cost: r.cost, profit: r.profit, rate: r.rate, ok: true, short: r.short, stk, rt: tk(r.tier), out: !!(skip && !avail.length), cat })
    } else rows.push({ box: n, route: null, cost: null, profit: null, rate: null, ok: false, short: [], stk, rt: null, out: false, cat })
  }
  return rows.sort((a, b) => ((b.ok && !b.out) - (a.ok && !a.out)) || ((b.profit || 0) - (a.profit || 0)))
}

export const allIds = (db, cats) => {
  const ids = new Set()
  for (const c of cats) for (const n of orderedBoxes(db, c)) for (const i of boxIds(db[c][n])) ids.add(i)
  return ids
}

// ---- 사용자 수정값(오버라이드): seed 대비 달라진 필드만 저장 → seed가 갱신돼도 수정하지 않은 값은 최신 seed를 따름
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

export function diffBox(seedBox, edited) {
  const d = {}
  for (const k of ['box_id', 'basePrice', 'bsp']) if (edited[k] !== seedBox[k]) d[k] = edited[k]
  const mats = {}
  edited.materials.forEach((m, i) => {
    const sm = seedBox.materials[i]
    if (!sm) return
    const md = {}
    for (const k of ['name', 'id', 'amount']) if (m[k] !== sm[k]) md[k] = m[k]
    const alt = {}
    for (const a of m.alt || []) {
      const sa = (sm.alt || []).find((x) => x.tier === a.tier && x.name === a.name)
      if (!sa) continue
      const ad = {}
      if ((a.id || 0) !== (sa.id || 0)) ad.id = a.id || 0
      if ((a.qty ?? null) !== (sa.qty ?? null)) ad.qty = a.qty ?? null
      if (Object.keys(ad).length) alt[`${a.tier}|${a.name}`] = ad
    }
    if (Object.keys(alt).length) md.alt = alt
    if (Object.keys(md).length) mats[i] = md
  })
  if (Object.keys(mats).length) d.mats = mats
  return Object.keys(d).length ? d : null
}

export function applyOverrides(seed, boxes) {
  const db = JSON.parse(JSON.stringify(seed))
  delete db._meta
  for (const [key, d] of Object.entries(boxes || {})) {
    const [cat, ...rest] = key.split('/')
    const box = db[cat]?.[rest.join('/')]
    if (!box) continue
    for (const k of ['box_id', 'basePrice', 'bsp']) if (k in d) box[k] = d[k]
    for (const [i, md] of Object.entries(d.mats || {})) {
      const m = box.materials[i]
      if (!m) continue
      for (const k of ['name', 'id', 'amount']) if (k in md) m[k] = md[k]
      for (const [ak, ad] of Object.entries(md.alt || {})) {
        const [tier, ...nm] = ak.split('|')
        const a = (m.alt || []).find((x) => x.tier === tier && x.name === nm.join('|'))
        if (!a) continue
        if ('id' in ad) a.id = ad.id
        if ('qty' in ad) { if (ad.qty == null) delete a.qty; else a.qty = ad.qty }
      }
    }
  }
  return db
}

export { same }
