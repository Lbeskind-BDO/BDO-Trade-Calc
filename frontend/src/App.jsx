import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import { api, post, saveSel, IS_CLOUD } from './net.js'
import { UpdateBar, InstallBtn } from './Extras.jsx'

const TIERS = ['일반', '고급', '최상급']

// 전체 순위 정렬: 헤더 클릭 = 방향 전환, ▲(오름차순)/▼(내림차순) 직접 클릭도 가능. 값이 없는 행('-')은 항상 맨 아래.
const CAT_ORDER = { 광석류: 0, 목재류: 1, 작물류: 2, 버섯류: 3 }
const ROUTE_ORDER = { 특상품: 0, 최종품: 0, 고급: 1, 일반: 2 }          // 최적 경로: 특상품(최종품) → 고급 → 일반 → '-'
const RANK_COLS = [
  { k: 'no', label: '#', get: (r, i) => i },
  { k: 'box', label: '상자', get: (r) => r.box, text: true },
  { k: 'cat', label: '분류', get: (r) => CAT_ORDER[r.cat] ?? 9 },
  { k: 'route', label: '최적 경로', get: (r) => (r.route == null ? null : ROUTE_ORDER[r.route] ?? 2) },
  ...TIERS.map((t) => ({ k: 'stk' + t, label: t + ' 재고', r: true, get: (r) => (r.stk?.[t] == null ? null : r.stk[t].n) })),
  { k: 'cost', label: '원가', r: true, get: (r) => r.cost },
  { k: 'profit', label: '순수익', r: true, get: (r) => (r.ok ? r.profit : null) },
  { k: 'rate', label: '수익률', r: true, get: (r) => r.rate },
]
function sortRank(rows, { k, d }) {
  const col = RANK_COLS.find((c) => c.k === k) || RANK_COLS[0]
  const list = rows.map((r, i) => ({ r, i, v: col.get(r, i) }))
  list.sort((a, b) => {
    const an = a.v == null, bn = b.v == null
    if (an || bn) return an === bn ? a.i - b.i : an ? 1 : -1
    const c = col.text ? String(a.v).localeCompare(String(b.v), 'ko') : a.v - b.v
    return (c !== 0 ? (d === 'asc' ? c : -c) : a.i - b.i)
  })
  return list
}
// 재고 개수 표기: 1만 미만은 정확한 수, 그 이상은 '12.3만' 식으로 줄임(마우스를 올리면 정확한 수)
const pfmt = (v) => `${Number(v).toLocaleString('ko-KR')}%`   // 수익률도 천 단위 쉼표
const UNK_TIP = '거래소 재고 수량을 알 수 없습니다 (재고 정보가 없는 재료라서 부족으로 판단하지 않습니다)'
const NONE_TIP = '이 등급으로 만드는 경로가 없는 상자입니다'
// 전체 순위 한 칸 — 폰에서는 재고 열을 숨기고 순수익을 앞에 둔다(분류·경로는 상자 이름 아래 작은 글씨)
const PHONE_COLS = ['no', 'box', 'profit', 'rate', 'cost']
function rankCell(k, r, i, phone) {
  const stkCell = (t) => (
    <td key={k} className={'r' + (r.stk?.[t]?.short ? ' bad' : '') + (r.rt === t ? ' best' : '')} title={r.stk?.[t] == null ? NONE_TIP : r.stk[t].n == null ? UNK_TIP : `${t} 재고 ${fmt(r.stk[t].n)}개`}>{r.stk?.[t] == null ? '-' : r.stk[t].n == null ? '?' : kfmt(r.stk[t].n)}</td>)
  if (k === 'no') return <td key={k}>{i + 1}</td>
  if (k === 'box') return <td key={k}>{r.box}{phone && <small className="sub">{r.cat} · {r.route || '-'}</small>}</td>
  if (k === 'cat') return <td key={k}>{r.cat}</td>
  if (k === 'route') return <td key={k}>{r.route || '-'}</td>
  if (k.startsWith('stk')) return stkCell(k.slice(3))
  if (k === 'cost') return <td key={k} className="r">{fmt(r.cost)}</td>
  if (k === 'profit') return <td key={k} className="r">{r.out && <span className="tag">재고 부족</span>}{!r.out && r.short?.length > 0 && <span className="tag" title={r.short.join(', ')}>⚠ 재고</span>}{r.ok ? fmt(r.profit) : '⚠️ ID/시세 필요'}</td>
  return <td key={k} className="r">{r.rate != null ? pfmt(r.rate) : '-'}</td>
}
// 폰(좁은 화면) 여부 — 순위 표를 폰용 구성으로 바꾸고, 상자를 고르면 결과 쪽으로 이동
function usePhone() {
  const q = '(max-width: 640px)'
  const [m, setM] = useState(() => typeof matchMedia === 'function' && matchMedia(q).matches)
  useEffect(() => {
    if (typeof matchMedia !== 'function') return
    const mq = matchMedia(q), f = () => setM(mq.matches)
    mq.addEventListener('change', f); return () => mq.removeEventListener('change', f)
  }, [])
  return m
}
const kfmt = (n) => (n >= 1e8 ? `${(n / 1e8).toFixed(1)}억` : n >= 1e4 ? `${(n / 1e4).toFixed(n >= 1e5 ? 0 : 1)}만` : n.toLocaleString('ko-KR'))
// 거래소 재고(개수)를 일반/고급/최상급으로 나눠 표시 — 병목 재료 기준, 부족한 등급은 빨강, 추천 경로 등급은 강조
function Stk({ stk, rt }) {
  return (
    <span className="stk3" title="등급별 거래소 재고(개수, 병목 재료 기준) · 빨강 = 필요 수량 부족">
      {TIERS.map((t) => (
        <span key={t} className={'s' + (stk?.[t]?.short ? ' bad' : '') + (rt === t ? ' best' : '')} title={stk?.[t] == null ? NONE_TIP : stk[t].n == null ? UNK_TIP : `${t} 재고 ${fmt(stk[t].n)}개`}>
          <i>{t}</i><b>{stk?.[t] == null ? '-' : stk[t].n == null ? '?' : kfmt(stk[t].n)}</b>
        </span>
      ))}
    </span>
  )
}
const fmt = (n) => (n == null ? '-' : n.toLocaleString('ko-KR'))
const iconUrl = (n) => `/icons/${encodeURIComponent(n === '남포무들마을' ? '남포 무들 마을' : n)}.webp`
export const SHELL = new URLSearchParams(location.search).has('shell')     // 데스크톱 앱(프레임리스 창)
const loadSel = () => { try { return JSON.parse(localStorage.getItem('bdo-sel') || '{}') } catch { return {} } }

function IconGrid({ items, value, onPick, cols = 5, testid }) {
  return (
    <div className="icons" style={{ '--cols': cols }} data-testid={testid}>
      {items.map((n) => (
        <button key={n} className={'icon' + (n === value ? ' on' : '')} onClick={() => onPick(n)} data-name={n}>
          <img src={iconUrl(n)} alt="" />
          <span>{n}</span>
        </button>
      ))}
    </div>
  )
}

const TG_URL = 'https://t.me/lunarhaloLIB'
// 문의 버튼 + 작은 플로팅 카드 (텔레그램). 데스크톱 앱은 기본 브라우저/텔레그램으로, 모바일은 텔레그램 앱(없으면 웹)으로 연결
function ContactBtn({ web }) {
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  const ref = useRef(null), cardRef = useRef(null)
  const [pos, setPos] = useState({ top: 40, right: 12 })
  const toggle = () => { const r = ref.current?.getBoundingClientRect(); if (r) setPos({ top: Math.round(r.bottom + 4), right: Math.max(8, Math.round(innerWidth - r.right)) }); setOpen((o) => !o) }
  useEffect(() => {
    if (!open) return
    const off = (e) => { if (!ref.current?.contains(e.target) && !cardRef.current?.contains(e.target)) setOpen(false) }
    const esc = (e) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('pointerdown', off); document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('pointerdown', off); document.removeEventListener('keydown', esc) }
  }, [open])
  const go = (e) => {
    const api = window.pywebview?.api
    if (SHELL && api?.open_url) { e.preventDefault(); api.open_url(TG_URL) }          // 앱 창 안에서 이동하지 않고 바깥(브라우저·텔레그램)으로
    setOpen(false)
  }
  const copy = () => { navigator.clipboard?.writeText(TG_URL).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) }).catch(() => {}) }
  return (
    <span className={'contact' + (web ? ' web' : '')} ref={ref}>
      <button className="contact-btn" onClick={toggle} aria-expanded={open} data-testid="contact-btn">
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 3h11a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H8l-3 2.5v-2.5H2.5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" /></svg>문의
      </button>
      {open && createPortal(
        <div className="contact-card" ref={cardRef} style={{ top: pos.top, right: pos.right }} role="dialog" aria-label="문의" data-testid="contact-card">
          <b>문의 · 건의</b>
          <p>사용 중 불편한 점이나 제안은 텔레그램으로 편하게 남겨 주세요.</p>
          <a className="contact-go" href={TG_URL} target="_blank" rel="noopener noreferrer" onClick={go} data-testid="contact-go">텔레그램으로 문의하기 <span aria-hidden="true">↗</span></a>
          <div className="contact-sub"><span>t.me/lunarhaloLIB</span><button onClick={copy}>{copied ? '복사됨' : '링크 복사'}</button></div>
        </div>, document.body)}
    </span>
  )
}

export function TitleBar({ onLogo }) {
  const [max, setMax] = useState(false)
  const call = (m) => window.pywebview?.api?.[m]?.()
  return (
    <>
    {!max && ['l', 'r', 't', 'b', 'lt', 'rt', 'lb', 'rb'].map((e) => (
      <div key={e} className={'rz rz-' + e} onPointerDown={(ev) => { ev.preventDefault(); window.pywebview?.api?.start_resize(e) }} />
    ))}
    <div className="titlebar pywebview-drag-region" onDoubleClick={() => call('toggle_max')?.then?.(setMax)}>
      <img src="/icons/image_10.png" alt="" className="tb-icon" onClick={onLogo} />
      <span className="tb-title">검은사막 가공무역 수익 계산기</span>
      <ContactBtn />
      <div className="wc">
        <button aria-label="최소화" onClick={() => call('minimize')}><svg viewBox="0 0 10 10"><path d="M1 5h8" /></svg></button>
        <button aria-label="최대화" onClick={() => call('toggle_max')?.then?.(setMax)}>
          {max ? <svg viewBox="0 0 10 10"><path d="M2.5 3.5h5v5h-5zM3.5 3.5v-2h5v5h-1" /></svg> : <svg viewBox="0 0 10 10"><path d="M1.5 1.5h7v7h-7z" /></svg>}
        </button>
        <button className="x" aria-label="닫기" onClick={() => call('close')}><svg viewBox="0 0 10 10"><path d="M1 1l8 8M9 1l-8 8" /></svg></button>
      </div>
    </div>
    </>
  )
}

function UnlockModal({ onDone, onClose }) {
  const [pw, setPw] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const go = async () => {
    if (!pw || busy) return
    setBusy(true); setErr('')
    try { await api('/api/owner/unlock', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pw }) }); onDone() }
    catch (e) { setErr(e.message); setPw('') }
    setBusy(false)
  }
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal small" data-testid="unlock-modal">
        <h3>🔒 관리자 확인</h3>
        <input type="password" autoFocus value={pw} placeholder="비밀번호" data-testid="pw-input"
               onChange={(e) => setPw(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && go()} />
        {err && <p className="bad">{err}</p>}
        <div className="actions"><button className="btn" onClick={onClose}>취소</button>
          <button className="btn primary" onClick={go} disabled={busy} data-testid="pw-ok">확인</button></div>
      </div>
    </div>
  )
}

export default function App() {
  const [meta, setMeta] = useState(null)
  const [sel, setSel] = useState(null)
  const [lvOpen, setLvOpen] = useState(() => localStorage.getItem('bdo-lv-open') === '1')     // 잘 안 건드리는 설정이라 기본은 접힘
  const toggleLv = () => setLvOpen((v) => { localStorage.setItem('bdo-lv-open', v ? '0' : '1'); return !v })
  const [tab, setTab] = useState('top')
  const cntFocus = useRef(false)
  const [cntText, setCntText] = useState('')                 // 필요 상자 입력 칸(비우고 다시 입력 가능, 천 단위 쉼표)
  const [top, setTop] = useState(null)
  const [calc, setCalc] = useState(null)
  const [rank, setRank] = useState(null)
  const [rsort, setRsort] = useState({ k: 'no', d: 'asc' })
  const [route, setRoute] = useState(0)
  const [status, setStatus] = useState('')
  const [note, setNote] = useState(null)                 // 시세 접속 실패/오래된 시세 안내 {kind:'err'|'warn', text}
  const phone = usePhone()
  const [tick, setTick] = useState(0)
  const [editing, setEditing] = useState(false)
  const [owner, setOwner] = useState(false)
  const [unlocking, setUnlocking] = useState(false)
  const clicks = useRef({ n: 0, t: 0 })
  const dbVer = useRef(null)
  const forceRef = useRef(false)

  const logoClick = useCallback(() => {          // 로고 4연속 클릭 → 관리자 확인 (흑정령의 도서관과 동일 방식)
    const c = clicks.current, now = Date.now()
    c.n = now - c.t < 1500 ? c.n + 1 : 1
    c.t = now
    if (c.n >= 4) { c.n = 0; if (!owner) setUnlocking(true) }
  }, [owner])

  useEffect(() => { if (sel && !cntFocus.current) setCntText(Number(sel.count).toLocaleString('ko-KR')) }, [sel?.count])
  useEffect(() => {                              // 관리자 상태 + 다른 기기(PC↔웹)의 수정 반영
    let stop = false
    const poll = () => api('/api/owner/status').then((r) => {
      if (stop) return
      setOwner(!!r.owner)
      if (dbVer.current != null && r.version !== dbVer.current) { setTick((t) => t + 1); reloadBoxes() }
      dbVer.current = r.version
    }).catch(() => {})
    const reloadBoxes = () => api('/api/meta').then((m) => setMeta((old) => old && { ...old, boxes: m.boxes })).catch(() => {})
    poll()
    const id = setInterval(poll, 10000)
    const onVis = () => document.visibilityState === 'visible' && poll()
    document.addEventListener('visibilitychange', onVis); window.addEventListener('focus', poll)
    return () => { stop = true; clearInterval(id); document.removeEventListener('visibilitychange', onVis); window.removeEventListener('focus', poll) }
  }, [])

  useEffect(() => {
    api('/api/meta').then((m) => {
      const s = m.saved_sel || loadSel()
      const cat = m.categories.includes(s.cat) ? s.cat : m.categories[0]
      const boxes = m.boxes[cat]
      const lvTitle = m.level_counts[s.lvTitle] ? s.lvTitle : '도인'
      setMeta(m)
      setSel({
        dept: m.villages.includes(s.dept) ? s.dept : '발렌시아',
        dest: m.dests.includes(s.dest) ? s.dest : m.dests[0],
        cat, box: boxes.includes(s.box) ? s.box : boxes[0],
        lvTitle, lvSub: Math.min(Number(s.lvSub) || 1, m.level_counts[lvTitle]),
        count: Math.min(Math.max(parseInt(s.count) || 10, 1), 9999), skipShort: s.skipShort !== false,
      })
    }).catch((e) => setStatus('⚠️ 서버 연결 실패: ' + e.message))
  }, [])

  useEffect(() => { if (sel) { localStorage.setItem('bdo-sel', JSON.stringify(sel)); saveSel(sel) } }, [sel])
  useEffect(() => { document.body.classList.toggle('shell', SHELL) }, [])

  useEffect(() => {
    if (!meta || !sel || !sel.box) return
    const ctrl = new AbortController()
    setStatus('⏳ 시세 불러오는 중...' + (tab !== 'calc' ? (tab === 'top' ? ' (전체 카테고리)' : ' (전체)') : ''))
    const t = setTimeout(async () => {
      const body = { dept: sel.dept, dest: sel.dest, level_title: sel.lvTitle, level_sub: Number(sel.lvSub),
                     cat: sel.cat, box: sel.box, force: forceRef.current, count: sel.count, skip_short: sel.skipShort }
      forceRef.current = false
      try {
        if (tab === 'calc') {
          const r = await post('/api/calc', body, ctrl.signal)
          setCalc(r); setRoute(r.best); setNote(r.warn ? { kind: 'warn', text: r.warn } : null); setStatus(r.warn ? '⚠️ 오래된 시세' : `✔ 시세 갱신 ${r.at} (캐시 60초)`)
        } else if (tab === 'top') {
          const r = await post('/api/top', body, ctrl.signal)
          setTop(r); setNote(r.warn ? { kind: 'warn', text: r.warn } : null); setStatus(r.warn ? '⚠️ 오래된 시세' : `✔ 전체 시세 갱신 ${r.at} (캐시 60초)`)
        } else {
          const r = await post('/api/rank', body, ctrl.signal)
          setRank(r.rows); setNote(r.warn ? { kind: 'warn', text: r.warn } : null); setStatus(r.warn ? '⚠️ 오래된 시세' : `✔ 시세 갱신 ${r.at} (캐시 60초)`)
        }
      } catch (e) {
        if (e.name !== 'AbortError') { setStatus('⚠️ ' + e.message); setNote({ kind: 'err', text: e.message }) }
      }
    }, 250)
    return () => { clearTimeout(t); ctrl.abort() }
  }, [meta, sel, tab, tick])

  if (!meta || !sel) return <div className="app"><p className="status">{status || '불러오는 중...'}</p></div>

  const set = (patch) => setSel((s) => ({ ...s, ...patch }))
  const setCat = (cat) => set({ cat, box: meta.boxes[cat][0] })
  const setTitle = (lvTitle) => set({ lvTitle, lvSub: Math.min(sel.lvSub, meta.level_counts[lvTitle]) })
  const bonus = meta.distance[sel.dept]?.[sel.dest] ?? 150
  const cur = calc?.routes?.[route]

  return (
    <>
    {SHELL && <TitleBar onLogo={logoClick} />}
    <div className={SHELL ? 'scroller scroll' : 'scroller'}>
    <div className="app">
    {!SHELL && <ContactBtn web />}
      <UpdateBar busy={editing || unlocking} />
      <div className="layout">
      <aside className="side">
      <h1><img src="/icons/image_10.png" alt="" className="logo" onClick={logoClick} data-testid="logo" />가공무역 수익 계산기</h1>
      <section>
        <h3>출발 마을</h3>
        <IconGrid items={meta.villages} value={sel.dept} onPick={(dept) => set({ dept })} testid="dept" />
      </section>

      <section>
        <div className="row"><h3>도착 마을</h3><b className="gold" data-testid="bonus">거리 보너스: {bonus}%</b></div>
        <div className={'dest-row' + (owner ? ' with-edit' : '')}>
          <IconGrid items={meta.dests} value={sel.dest} onPick={(dest) => set({ dest })} cols={2} testid="dest" />
          {owner && <button className="btn" onClick={() => setEditing(true)} data-testid="edit-btn">⚙️ 상자 ID/원가 수정</button>}
        </div>
      </section>

      <section>
        <h3>무역품 카테고리</h3>
        <IconGrid items={meta.categories} value={sel.cat} onPick={setCat} cols={4} testid="cat" />
      </section>

      <section>
        <h3>무역품 상자</h3>
        <div className="chips scroll" data-testid="chips">
          {meta.boxes[sel.cat].map((b) => (
            <button key={b} className={'chip' + (b === sel.box ? ' on' : '')} onClick={() => { set({ box: b }); if (phone) setTimeout(() => document.querySelector('.tabs')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80) }}>{b}</button>
          ))}
        </div>
      </section>

      <section className="fold">
        <button className="foldhead" onClick={toggleLv} aria-expanded={lvOpen} data-testid="lv-toggle">
          <span className="car">{lvOpen ? '▾' : '▸'}</span><h3>무역 레벨</h3>
          {!lvOpen && <span className="sum">{sel.lvTitle} {sel.lvSub}</span>}
        </button>
        {lvOpen && (
          <div className="level">
            <label>무역 레벨</label>
            <div className="lvgrid" data-testid="lv-title">
              {Object.keys(meta.level_counts).map((t) => (
                <button key={t} className={'chip sm' + (t === sel.lvTitle ? ' on' : '')} onClick={() => setTitle(t)}>{t}</button>
              ))}
            </div>
            <div className="lvnums" data-testid="lv-sub">
              {Array.from({ length: meta.level_counts[sel.lvTitle] }, (_, i) => i + 1).map((n) => (
                <button key={n} className={'chip sm' + (n === Number(sel.lvSub) ? ' on' : '')} onClick={() => set({ lvSub: n })}>{n}</button>
              ))}
            </div>
          </div>
        )}
      </section>

      </aside>
      <div className="main">

      <div className="tabs">
        <button className={tab === 'calc' ? 'on' : ''} onClick={() => setTab('calc')} data-testid="tab-calc">계산 결과</button>
        <button className={tab === 'top' ? 'on' : ''} onClick={() => setTab('top')} data-testid="tab-top">카테고리별 TOP 10</button>
        <button className={tab === 'rank' ? 'on' : ''} onClick={() => setTab('rank')} data-testid="tab-rank">전체 순위</button>
        <span className="tabopts" title="거래소 재고가 이 상자 수 분량에 못 미치면 재고 부족으로 표시합니다">
          <label>필요 상자 <input type="text" inputMode="numeric" className="cnt" value={cntText} data-testid="count"
                 onChange={(e) => { const d = e.target.value.replace(/\D/g, ''); if (!d) { setCntText(''); return } const n = Math.min(Math.max(parseInt(d, 10), 1), 9999); setCntText(n.toLocaleString('ko-KR')); set({ count: n }) }}
                 onFocus={() => { cntFocus.current = true }} onBlur={() => { cntFocus.current = false; setCntText(Number(sel.count).toLocaleString('ko-KR')) }} />개</label>
          <label className="chk"><input type="checkbox" checked={sel.skipShort} onChange={(e) => set({ skipShort: e.target.checked })} data-testid="skip-short" /> 재고 부족 제외</label>
        </span>
        <button className="tabrefresh" onClick={() => { forceRef.current = true; setTick((t) => t + 1) }} data-testid="refresh" title="거래소 시세·재고를 지금 다시 불러옵니다">🔄 <span className="lg">시세 </span>새로고침</button>
      </div>

      {note && <p className={'notebar ' + note.kind} role="alert" data-testid="price-note">{note.kind === 'err' ? '⚠️ ' : 'ℹ️ '}{note.text}{note.kind === 'err' && <button onClick={() => { forceRef.current = true; setTick((t) => t + 1) }}>다시 시도</button>}</p>}

      {tab === 'calc' && (
        <div className="panel" data-testid="calc-panel">
          {calc && cur && (
            <>
              <div className="summary">
                <div>
                  <div data-testid="revenue">💰 최종 판매가 : {fmt(calc.revenue)} 은화</div>
                  <div data-testid="cost">🔨 원가 ({cur.label}) : {fmt(cur.cost)} 은화</div>
                </div>
                <div className="profit">
                  <small>예상 순수익</small>
                  <b data-testid="profit" className={calc.base_missing || !cur.ok ? 'bad' : cur.profit >= 0 ? 'good' : 'bad'}>
                    {calc.base_missing ? '⚠️ 원가 수정 필요' : !cur.ok ? '⚠️ ID/시세 필요'
                      : `${fmt(cur.profit)} 은화${cur.profit < 0 ? ' (적자)' : ''}`}
                  </b>
                </div>
              </div>

              <h4>가공 경로 비교 (★ = 최고 수익)</h4>
              <table data-testid="routes">
                <thead><tr><th>경로</th><th className="r">원가</th><th className="r">순수익</th><th className="r">수익률</th></tr></thead>
                <tbody>
                  {calc.routes.map((r, i) => (
                    <tr key={r.label} className={(i === route ? 'sel ' : '') + (!r.ok ? 'warn' : r.profit >= 0 ? 'good' : 'bad')} onClick={() => setRoute(i)}>
                      <td>{i === calc.best && r.ok ? '★ ' : '   '}{r.label}</td>
                      <td className="r">{r.ok ? fmt(r.cost) : '-'}</td>
                      <td className="r">{r.ok ? fmt(r.profit) : '⚠️ ID/시세 필요'}</td>
                      <td className="r">{r.ok && r.rate != null ? pfmt(r.rate) : '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <h4>선택 경로 재료 내역</h4>
              <table data-testid="details">
                <thead><tr><th>재료</th><th className="r">단가</th><th className="r">수량</th><th className="r">소계</th><th className="r">거래소 재고</th></tr></thead>
                <tbody>
                  {cur.rows.map((r) => (
                    <tr key={r.name}><td>{r.name}</td>
                      <td className="r">{r.price > 0 ? fmt(r.price) : '⚠️ 필요'}</td>
                      <td className="r">{r.qty}</td>
                      <td className="r">{r.price > 0 ? fmt(r.sub) : '-'}</td>
                      <td className={'r' + (r.short ? ' bad' : '')} title={`필요 ${fmt(r.need)}개`}>{r.stock == null ? '-' : fmt(r.stock)}{r.short ? ' ⚠' : ''}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      )}

      {tab === 'top' && (
        <div className="panel" data-testid="top-panel">
          <p className="hint">선택한 출발/도착 마을·레벨 기준, 카테고리별 최적 경로 순수익 상위 10종 · 거래소 재고가 상자 {sel.count}개 분량에 못 미치는 경로는 {sel.skipShort ? '제외하고 다음 순위를 채웁니다' : '⚠로 표시합니다'} (눌러서 상세 계산)</p>
          {!top && <p className="hint">⏳ 전체 시세 불러오는 중...</p>}
          {top && (
            <div className="top-grid">
              {meta.categories.map((c) => (
                <div key={c} className="top-card" data-testid={'top-' + c}>
                  <h3>{c}{top.cats[c].missing > 0 && <small className="hint"> (ID/시세 필요 {top.cats[c].missing}종 제외)</small>}{top.cats[c].out > 0 && <small className="hint"> (재고 부족 {top.cats[c].out}종 제외)</small>}</h3>
                  {top.cats[c].rows.length === 0 && <p className="hint">계산 가능한 상자 없음</p>}
                  <ol className="toplist">
                    {top.cats[c].rows.map((r, i) => (
                      <li key={r.box} className={'toprow ' + (r.profit >= 0 ? 'good' : 'bad')}
                          onClick={() => { set({ cat: c, box: r.box }); setTab('calc') }}>
                        <span className="no">{i + 1}</span>
                        <span className="nm">{r.box}<small>{r.route} · 원가 {fmt(r.cost)} · {pfmt(r.rate)}</small></span>
                        <Stk stk={r.stk} rt={r.rt} />
                        <b className="pf">{fmt(r.profit)}</b>
                        {r.short?.length > 0 && <span className="warnrow">⚠ 재고 부족 : {r.short.join(', ')}</span>}
                      </li>
                    ))}
                  </ol>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === 'rank' && (
        <div className="panel" data-testid="rank-panel">
          <p className="hint">선택한 출발/도착 마을·레벨 기준, 모든 카테고리 상자의 최적 경로 순수익 순위 · 재고 = 등급별 거래소 재고 개수(병목 재료 기준, 빨강 = 부족){sel.skipShort ? ' · 재고가 부족한 상자는 목록에서 제외' : ''} (행 클릭 = 해당 상자 계산)</p>
          <div className="scroll rank-scroll">
            <table data-testid="rank-table">
              <thead><tr>{(phone ? PHONE_COLS.map((k) => RANK_COLS.find((c) => c.k === k)) : RANK_COLS).map((c) => (
                <th key={c.k} className={'sortable' + (c.r ? ' r' : '')} onClick={() => setRsort((p) => ({ k: c.k, d: p.k === c.k && p.d === 'asc' ? 'desc' : 'asc' }))} data-testid={'sort-' + c.k} title="클릭할 때마다 오름차순(▲) ↔ 내림차순(▼)으로 정렬합니다">
                  {c.label}
                  {rsort.k === c.k && <span className="sortarrow">{rsort.d === 'asc' ? '▲' : '▼'}</span>}
                </th>))}</tr></thead>
              <tbody>
                {sortRank((rank || []).filter((r) => !(sel.skipShort && r.out)), rsort).map(({ r, i }) => (
                  <tr key={r.box} className={!r.ok || r.out ? 'warn' : r.profit >= 0 ? 'good' : 'bad'}
                      onClick={() => { set({ cat: r.cat, box: r.box }); setTab('calc') }}>
                    {(phone ? PHONE_COLS : RANK_COLS.map((c) => c.k)).map((k) => rankCell(k, r, i, phone))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <footer><span className="status" data-testid="status">{status}</span>
        {owner && <button className="lockbtn" onClick={async () => { await api('/api/owner/lock', { method: 'POST' }); setOwner(false) }} data-testid="lock-btn">🔓 관리자 모드 · 잠그기</button>}
        <InstallBtn /><i>v{__APP_VERSION__} · by '달무리사서'</i></footer>
      </div>
      </div>

      {unlocking && <UnlockModal onClose={() => setUnlocking(false)} onDone={() => { setUnlocking(false); setOwner(true) }} />}
      {editing && <EditModal cat={sel.cat} name={sel.box} onClose={(saved) => { setEditing(false); if (saved) { forceRef.current = false; setTick((t) => t + 1) } }} />}
    </div>
    </div>
    </>
  )
}

function EditModal({ cat, name, onClose }) {
  const [box, setBox] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { api(`/api/box?cat=${encodeURIComponent(cat)}&name=${encodeURIComponent(name)}`).then(setBox).catch((e) => setErr(e.message)) }, [cat, name])
  if (!box) return <div className="modal-bg"><div className="modal">{err || '불러오는 중...'}</div></div>

  const num = (v) => (v === '' ? 0 : parseInt(v, 10) || 0)
  const top = (k, v) => setBox({ ...box, [k]: num(v) })
  const mat = (i, patch) => setBox({ ...box, materials: box.materials.map((m, j) => (j === i ? { ...m, ...patch } : m)) })
  const alt = (i, k, patch) => mat(i, { alt: box.materials[i].alt.map((a, j) => (j === k ? { ...a, ...patch } : a)) })

  const codex = async () => {
    if (box.box_id <= 0) return setErr('먼저 BDO Codex의 상자 ID를 입력해주세요.')
    const r = await api(`/api/codex-price?box_id=${box.box_id}`)
    r.price > 0 ? (setBox({ ...box, basePrice: r.price }), setErr('')) : setErr('Codex에서 원가를 불러오지 못했습니다.')
  }
  const save = async () => {
    try {
      await api('/api/box', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cat, name, box_id: box.box_id, basePrice: box.basePrice, bsp: box.bsp, materials: box.materials }) })
      onClose(true)
    } catch (e) { setErr(e.message) }
  }

  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose(false)}>
      <div className="modal scroll" data-testid="modal">
        <h3>📦 {name}</h3>
        <div className="form">
          <label>상자 고유 ID</label><input value={box.box_id} onChange={(e) => top('box_id', e.target.value)} data-testid="f-boxid" />
          <label>NPC 원가</label>
          <span className="inline"><input value={box.basePrice} onChange={(e) => top('basePrice', e.target.value)} data-testid="f-price" />
            {!IS_CLOUD && <button className="btn sm" onClick={codex}>🔍 Codex 원가 가져오기</button>}</span>
          <label>블랙스톤 가루</label><input value={box.bsp} onChange={(e) => top('bsp', e.target.value)} />
        </div>
        <h4>필요 재료 (이름 / 시세 ID / 수량) · 하위재료 줄: 이름 / 시세 ID / 1개당 수량</h4>
        {box.materials.map((m, i) => (
          <div key={i} className="mat">
            <div className="mat-row">
              <input value={m.name} onChange={(e) => mat(i, { name: e.target.value })} />
              <input className="n" value={m.id} onChange={(e) => mat(i, { id: num(e.target.value) })} />
              <input className="n s" value={m.amount} onChange={(e) => mat(i, { amount: num(e.target.value) })} />
            </div>
            {(m.alt || []).map((a, k) => (
              <div key={k} className="mat-row alt">
                <span className="tier">{a.tier}</span>
                <input value={a.name} onChange={(e) => alt(i, k, { name: e.target.value })} data-testid={`alt-name-${k}`} />
                <input className="n" value={a.id} onChange={(e) => alt(i, k, { id: num(e.target.value) })} data-testid={`alt-id-${k}`} />
                <input className="n s" value={a.qty ?? ''} placeholder={a.tier === '고급' ? '4' : '8'} title="최종품 1개당 필요 수량 (비우면 기본 고급 4 / 일반 8)"
                       onChange={(e) => alt(i, k, { qty: num(e.target.value) || undefined })} data-testid={`alt-qty-${k}`} />
              </div>
            ))}
          </div>
        ))}
        {err && <p className="bad">{err}</p>}
        <div className="actions"><button className="btn" onClick={() => onClose(false)}>닫기</button>
          <button className="btn primary" onClick={save} data-testid="save">💾 저장</button></div>
      </div>
    </div>
  )
}
