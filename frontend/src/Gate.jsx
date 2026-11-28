import { useEffect, useState } from 'react'
import { api } from './net.js'
import App, { TitleBar, SHELL } from './App.jsx'

/* 데스크톱 앱 입장 화면: 초대 코드로 이 컴퓨터를 등록해야 앱이 열린다 (웹앱은 초대 링크로 입장) */
export default function Gate() {
  const [st, setSt] = useState(null)       // null = 확인 중
  const [code, setCode] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => { document.body.classList.toggle('shell', SHELL) }, [])
  useEffect(() => {
    let stop = false
    const poll = () => api('/api/license/status').then((s) => { if (!stop) setSt(s) }).catch(() => { if (!stop) setSt((p) => p ?? { licensed: false }) })
    poll()
    const t = setInterval(poll, 60 * 1000)           // 서버에서 초대가 폐기되면 곧바로 입장 화면으로
    return () => { stop = true; clearInterval(t) }
  }, [])

  const go = async () => {
    if (busy) return
    setBusy(true); setMsg('')
    try {
      const r = await api('/api/license/activate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code }) })
      if (r.ok) setSt(r); else setMsg(r.message)
    } catch (e) { setMsg('등록 중 오류가 발생했습니다: ' + e.message) }
    setBusy(false)
  }

  if (st === null) return <div className="gate-wait">{SHELL && <TitleBar onLogo={() => {}} />}</div>
  if (st.licensed) return <App />
  return (
    <>
      {SHELL && <TitleBar onLogo={() => {}} />}
      <div className={SHELL ? 'scroller scroll' : 'scroller'}>
        <div className="gate" data-testid="gate">
          <img src="/icons/image_10.png" alt="" className="gate-logo" />
          <h2>가공무역 수익 계산기</h2>
          <p>초대받은 분만 사용할 수 있습니다.<br />받으신 초대 코드(또는 초대 링크)를 입력해 이 컴퓨터를 등록해 주세요.</p>
          <input autoFocus value={code} placeholder="초대 코드 또는 링크" data-testid="gate-input" spellCheck={false}
                 onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && go()} />
          <button className="btn primary" onClick={go} disabled={busy || !code.trim()} data-testid="gate-ok">{busy ? '확인 중…' : '등록하고 시작'}</button>
          {msg && <div className="gate-msg" data-testid="gate-msg">{msg}</div>}
          <small className="hint">한 번 등록한 컴퓨터는 다시 설치해도 그대로 사용할 수 있고, 초대 코드의 기기 수가 더 줄지 않습니다.</small>
        </div>
      </div>
    </>
  )
}
