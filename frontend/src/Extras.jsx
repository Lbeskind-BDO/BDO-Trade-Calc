import { useEffect, useRef, useState } from 'react'
import { api, IS_CLOUD } from './net.js'

/* 새 버전 알림 — 데스크톱: GitHub 릴리스의 설치 파일(검증 후 설치) / 웹앱: 새 빌드 감지 후 새로고침 */
export function UpdateBar({ busy }) {
  const [d, setD] = useState(null)         // 데스크톱 업데이트 상태
  const [webNew, setWebNew] = useState(false)
  const busyRef = useRef(busy); busyRef.current = busy

  useEffect(() => {
    if (IS_CLOUD) {
      let stop = false
      const check = async () => {
        try {
          const r = await fetch('/version.json', { cache: 'no-store', credentials: 'include' })
          const j = await r.json()
          if (!stop && j.b && j.b !== __BUILD_ID__) {
            setWebNew(true)
            if (document.visibilityState === 'visible' && document.hidden === false && !busyRef.current && sessionStorage.getItem('bdo-reloaded') !== j.b) {
              sessionStorage.setItem('bdo-reloaded', j.b); location.reload()          // 같은 버전으로 무한 새로고침 방지
            }
          }
        } catch {}
      }
      const t = setInterval(check, 5 * 60 * 1000)
      const onVis = () => { if (document.visibilityState === 'visible') check() }
      document.addEventListener('visibilitychange', onVis)
      check()
      return () => { stop = true; clearInterval(t); document.removeEventListener('visibilitychange', onVis) }
    }
    let stop = false
    const poll = () => api('/api/update').then((s) => { if (!stop) setD(s) }).catch(() => {})
    poll()
    const t = setInterval(poll, 60 * 1000)
    return () => { stop = true; clearInterval(t) }
  }, [])

  useEffect(() => {          // 다운로드 중에는 진행률을 자주 갱신
    if (!d || d.status !== 'downloading') return
    const t = setInterval(() => api('/api/update').then(setD).catch(() => {}), 800)
    return () => clearInterval(t)
  }, [d?.status])

  const [hide, setHide] = useState(false)
  if (IS_CLOUD) return webNew ? <div className="updbar" data-testid="upd-web"><span>🔄 새 버전이 있습니다</span><button className="btn primary" onClick={() => location.reload()}>새로고침</button></div> : null
  if (!d || hide || (!d.available && d.status !== 'error')) return null
  return (
    <div className="updbar" data-testid="upd-desktop">
      {d.status === 'idle' && <><span>🆕 새 버전 <b>v{d.latest}</b> (현재 v{d.current}) — 자동 설치 후 앱이 다시 시작됩니다</span>
        <button className="btn primary" onClick={() => api('/api/update/apply', { method: 'POST' }).then(setD).catch(() => {})}>지금 업데이트</button>
        <button className="btn" onClick={() => setHide(true)}>나중에</button></>}
      {d.status === 'downloading' && <span>⬇️ 내려받는 중… {d.progress}%</span>}
      {d.status === 'installing' && <span>⚙️ 설치를 시작합니다. 잠시 후 앱이 다시 실행됩니다…</span>}
      {d.status === 'error' && <><span className="bad">⚠️ {d.error}</span><button className="btn" onClick={() => setHide(true)}>닫기</button></>}
    </div>
  )
}

/* 폰에 설치(PWA): 안드로이드/크롬은 설치 버튼, 아이폰 사파리는 "홈 화면에 추가" 안내 */
export function InstallBtn() {
  const [ev, setEv] = useState(null)
  const [tip, setTip] = useState(false)
  const standalone = typeof matchMedia === 'function' && (matchMedia('(display-mode: standalone)').matches || navigator.standalone)
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
  useEffect(() => {
    const h = (e) => { e.preventDefault(); setEv(e) }
    window.addEventListener('beforeinstallprompt', h)
    return () => window.removeEventListener('beforeinstallprompt', h)
  }, [])
  if (!IS_CLOUD || standalone) return null
  if (ev) return <button className="lockbtn inst" onClick={async () => { ev.prompt(); await ev.userChoice.catch(() => {}); setEv(null) }} data-testid="install-btn">📲 앱으로 설치</button>
  if (ios) return <>
    <button className="lockbtn inst" onClick={() => setTip((v) => !v)} data-testid="install-ios">📲 홈 화면에 추가</button>
    {tip && <span className="instip">사파리 하단 <b>공유(□↑)</b> → <b>홈 화면에 추가</b></span>}</>
  return <button className="lockbtn inst" onClick={() => setTip((v) => !v)} data-testid="install-hint">📲 앱으로 설치{tip && <em className="instip"> 브라우저 메뉴(⋮) → '앱 설치' 또는 '홈 화면에 추가'</em>}</button>
}
