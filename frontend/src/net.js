// 데스크톱(FastAPI) / 웹앱(Cloudflare, 브라우저 내 계산) 공용 통신 계층. VITE_CLOUD=1 로 빌드하면 웹앱 모드.
export const IS_CLOUD = import.meta.env.VITE_CLOUD === '1'

// 데스크톱: 실행마다 새로 만들어지는 앱 토큰(주소의 t=)을 모든 API 요청에 실어 보낸다 (다른 웹사이트는 알 수 없음)
const TOKEN = (() => {
  try {
    const u = new URL(location.href), t = u.searchParams.get('t')
    if (t) { sessionStorage.setItem('bdo-t', t); u.searchParams.delete('t'); history.replaceState(null, '', u) }
    return sessionStorage.getItem('bdo-t') || ''
  } catch { return '' }
})()
const authHeaders = (h = {}) => (TOKEN ? { ...h, 'X-BDO-Token': TOKEN } : h)

const http = async (path, opts = {}) => {
  const r = await fetch(path, { ...opts, headers: authHeaders(opts.headers) })
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status)
  return r.json()
}

export const api = (path, opts) => (IS_CLOUD ? import('./cloud.js').then((m) => m.api(path, opts)) : http(path, opts))

export const post = (p, body, signal) =>
  IS_CLOUD
    ? import('./cloud.js').then((m) => m.post(p, body, signal))
    : http(p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal })

let selTimer
export const saveSel = (sel) => {
  if (IS_CLOUD) return import('./cloud.js').then((m) => m.saveSel(sel))
  clearTimeout(selTimer)                       // 데스크톱: 마지막 선택(마을/레벨/상자)을 PC에 저장 → 다음 실행 때 복원
  selTimer = setTimeout(() => fetch('/api/sel', { method: 'PUT', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(sel) }).catch(() => {}), 500)
}
