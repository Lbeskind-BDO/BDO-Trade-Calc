// BDO 가공무역 계산기 웹앱 서버: 초대 링크 접근 제어 + 기기 수 제한 + 사용자별 상태 동기화(D1)
// 모든 경로(정적 파일 포함)는 유효한 세션 쿠키가 있어야 열린다. 초대 링크(/i/<토큰>)로만 세션이 만들어진다.

const COOKIE = 'bdo_s'
const YEAR = 31536000
const enc = new TextEncoder()
const now = () => Math.floor(Date.now() / 1000)

const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
async function hmac(secret, msg) {
  const k = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'])
  return b64(await crypto.subtle.sign('HMAC', k, enc.encode(msg)))
}
function safeEq(a, b) {
  if (a.length !== b.length) return false
  let r = 0
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i)
  return r === 0
}
const rand = (n = 16) => b64(crypto.getRandomValues(new Uint8Array(n)))
const cookies = (req) => Object.fromEntries((req.headers.get('Cookie') || '').split(/;\s*/).filter(Boolean).map((c) => { const i = c.indexOf('='); return [c.slice(0, i), c.slice(i + 1)] }))

const SEC = {
  'X-Content-Type-Options': 'nosniff', 'X-Robots-Tag': 'noindex, nofollow, noarchive, nosnippet, noai, noimageai', 'Referrer-Policy': 'no-referrer',
  'X-Frame-Options': 'DENY', 'Cache-Control': 'private, no-store',
  'Strict-Transport-Security': 'max-age=31536000', 'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
  'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Resource-Policy': 'same-origin',
}
const CSP_APP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' https://api.arsha.io; manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; object-src 'none'"
const CSP_PAGE = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
const CSP_ADMIN = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
const CSP_JSON = "default-src 'none'; frame-ancestors 'none'"

const json = (o, status = 200, extra = {}) => new Response(JSON.stringify(o), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Content-Security-Policy': CSP_JSON, ...SEC, ...extra } })
const page = (title, body, status = 200) => new Response(
  `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>${title}</title>
<body style="background:#1e1c1a;color:#d9d2c2;font-family:'Malgun Gothic',system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;text-align:center"><div style="padding:24px;max-width:420px"><h2 style="color:#bba46d">${title}</h2><p>${body}</p></div>`,
  { status, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': CSP_PAGE, ...SEC } })

// ---- 세션: 쿠키 = <invite_id>.<did>.<hmac>. 폐기/기기 해제는 D1에서 확인 (짧게 캐시)
const sessCache = new Map()
async function session(req, env) {
  const c = cookies(req)[COOKIE]
  if (!c) return null
  const [iid, did, sig] = c.split('.')
  if (!iid || !did || !sig || !safeEq(sig, await hmac(env.SESSION_SECRET, `${iid}.${did}`))) return null
  const key = `${iid}.${did}`
  const hit = sessCache.get(key)
  if (hit && hit.exp > Date.now()) return hit.ok ? { iid: Number(iid), did } : null
  const row = await env.DB.prepare('SELECT 1 FROM invites i JOIN devices d ON d.invite_id=i.id WHERE i.id=?1 AND d.did=?2 AND i.revoked=0').bind(Number(iid), did).first()
  sessCache.set(key, { ok: !!row, exp: Date.now() + 5000 })
  if (row) await env.DB.prepare('UPDATE devices SET last_seen=?3 WHERE invite_id=?1 AND did=?2 AND last_seen<?3-600').bind(Number(iid), did, now()).run()
  return row ? { iid: Number(iid), did } : null
}

// GET /i/<토큰>: 메신저 링크 미리보기 봇이 기기 자리를 차지하지 못하도록, 사람이 버튼을 눌러야(POST) 등록된다.
async function claimGate(req, env, token) {
  const inv = await env.DB.prepare('SELECT id,revoked FROM invites WHERE token=?1').bind(token).first()
  if (!inv || inv.revoked) return page('접근할 수 없습니다', '유효하지 않거나 폐기된 초대 링크입니다.', 403)
  const ses = await session(req, env)
  if (ses && ses.iid === inv.id) return new Response(null, { status: 302, headers: { Location: '/', ...SEC } })
  return page('초대받은 앱 열기', `<form method="post"><button style="background:#bba46d;color:#1e1c1a;border:0;border-radius:8px;padding:12px 26px;font-size:16px;font-weight:700;cursor:pointer">앱 열기</button></form><p style="font-size:12px;color:#9d9484">이 기기를 등록하고 앱을 엽니다.</p>`)
}

// ---- 초대 링크 사용: 기기 등록(최대 max_devices) 후 세션 쿠키 발급
async function claim(req, env, token) {
  const inv = await env.DB.prepare('SELECT id,max_devices,revoked FROM invites WHERE token=?1').bind(token).first()
  if (!inv || inv.revoked) return page('접근할 수 없습니다', '유효하지 않거나 폐기된 초대 링크입니다.', 403)
  const ck = cookies(req)[COOKIE]
  let did = null
  if (ck) { const [iid, d, sig] = ck.split('.'); if (Number(iid) === inv.id && sig && safeEq(sig, await hmac(env.SESSION_SECRET, `${iid}.${d}`))) did = d }
  const mine = did && await env.DB.prepare('SELECT 1 FROM devices WHERE invite_id=?1 AND did=?2').bind(inv.id, did).first()
  if (!mine) {
    const { n } = await env.DB.prepare('SELECT COUNT(*) AS n FROM devices WHERE invite_id=?1').bind(inv.id).first()
    if (n >= inv.max_devices) return page('기기 수 초과', `이 초대 링크는 기기 ${inv.max_devices}대까지만 사용할 수 있습니다. 관리자에게 문의해 주세요.`, 403)
    did = rand(12)
    await env.DB.prepare('INSERT INTO devices(invite_id,did,first_seen,last_seen,ua) VALUES(?1,?2,?3,?3,?4)').bind(inv.id, did, now(), (req.headers.get('User-Agent') || '').slice(0, 160)).run()
  }
  sessCache.delete(`${inv.id}.${did}`)
  const sig = await hmac(env.SESSION_SECRET, `${inv.id}.${did}`)
  return new Response(null, { status: 303, headers: { Location: '/', ...SEC, 'Set-Cookie': `${COOKIE}=${inv.id}.${did}.${sig}; Max-Age=${YEAR}; Path=/; HttpOnly; Secure; SameSite=Lax` } })
}

// ---- 관리자 (ADMIN_KEY 헤더)
const adminOk = (req, env) => safeEq(req.headers.get('X-Admin-Key') || '', env.ADMIN_KEY || '\0')
async function admin(req, env, url) {
  if (!adminOk(req, env)) return json({ error: 'unauthorized' }, 401)
  const p = url.pathname
  if (p === '/api/admin/invites' && req.method === 'GET') {
    const { results } = await env.DB.prepare(`SELECT i.id,i.token,i.label,i.max_devices,i.created_at,i.revoked,
      (SELECT COUNT(*) FROM devices d WHERE d.invite_id=i.id) AS devices FROM invites i ORDER BY i.id DESC`).all()
    return json(results)
  }
  if (p === '/api/admin/invites' && req.method === 'POST') {
    const b = await req.json().catch(() => ({}))
    const label = String(b.label || '').trim().slice(0, 40)
    if (!label) return json({ error: 'label required' }, 400)
    const max = Math.min(Math.max(parseInt(b.max_devices) || 2, 1), 1000)
    const token = rand(24)
    const r = await env.DB.prepare('INSERT INTO invites(token,label,max_devices,created_at) VALUES(?1,?2,?3,?4)').bind(token, label, max, now()).run()
    return json({ id: r.meta.last_row_id, token, link: `${url.origin}/i/${token}` })
  }
  let m = p.match(/^\/api\/admin\/invites\/(\d+)$/)
  if (m && req.method === 'PATCH') {
    const b = await req.json().catch(() => ({}))
    if ('revoked' in b) await env.DB.prepare('UPDATE invites SET revoked=?2 WHERE id=?1').bind(Number(m[1]), b.revoked ? 1 : 0).run()
    if ('max_devices' in b) await env.DB.prepare('UPDATE invites SET max_devices=?2 WHERE id=?1').bind(Number(m[1]), Math.min(Math.max(parseInt(b.max_devices) || 2, 1), 1000)).run()
    sessCache.clear()
    return json({ ok: true })
  }
  m = p.match(/^\/api\/admin\/invites\/(\d+)\/devices$/)
  if (m && req.method === 'GET') {
    const { results } = await env.DB.prepare('SELECT did,first_seen,last_seen,ua FROM devices WHERE invite_id=?1 ORDER BY first_seen').bind(Number(m[1])).all()
    return json(results)
  }
  if (m && req.method === 'DELETE') {            // 해당 초대의 기기 전부 해제 (다시 등록 가능)
    await env.DB.prepare('DELETE FROM devices WHERE invite_id=?1').bind(Number(m[1])).run()
    sessCache.clear()
    return json({ ok: true })
  }
  return json({ error: 'not found' }, 404)
}

const ADMIN_PAGE = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>초대 관리</title>
<style>body{background:#1e1c1a;color:#d9d2c2;font-family:'Malgun Gothic',system-ui,sans-serif;max-width:720px;margin:0 auto;padding:14px}h2{color:#bba46d}
input,button{background:#3e3831;color:#d9d2c2;border:1px solid #5c4f3c;border-radius:4px;padding:7px 10px;font:inherit}button{cursor:pointer}button.p{background:#5c4f3c;color:#bba46d;font-weight:700}
.row{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}.card{background:#2a2622;border-radius:6px;padding:10px;margin:8px 0}.mut{color:#9d9484;font-size:12px}.rev{opacity:.5}code{word-break:break-all;font-size:12px}</style>
<h2>초대 관리</h2><div class="row"><input id="k" type="password" placeholder="관리자 키" style="flex:1"><button class="p" onclick="save()">확인</button></div>
<div id="sum" class="card"></div>
<div class="row"><button class="p" onclick="grp()" style="flex:1">+ 다음 100명용 초대 링크 만들기</button></div>
<details><summary class="mut">개별 링크 만들기</summary><div class="row"><input id="lb" placeholder="이름(받는 사람)" style="flex:1"><input id="mx" type="number" min="1" max="1000" value="2" style="width:70px" title="최대 기기 수"><button class="p" onclick="mk()">만들기</button></div></details>
<div id="out" class="mut"></div><div id="list"></div>
<script>
const $=id=>document.getElementById(id);$('k').value=localStorage.getItem('adm')||'';
const H=()=>({'X-Admin-Key':$('k').value,'Content-Type':'application/json'});
const f=async(u,o={})=>{const r=await fetch(u,{...o,headers:H()});if(!r.ok)throw new Error(r.status===401?'관리자 키가 올바르지 않습니다':r.status);return r.json()};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function save(){localStorage.setItem('adm',$('k').value);load()}
const G=i=>i.max_devices>=100;
function summ(L){const g=L.filter(G).sort((a,b)=>a.id-b.id),a=g.filter(i=>!i.revoked),cur=a.find(i=>i.devices<i.max_devices),used=a.reduce((s,i)=>s+i.devices,0),cap=a.reduce((s,i)=>s+i.max_devices,0);
let h='<b>100명 코드 현황</b><div>전체 사용 '+used+' / '+cap+' 자리 · 남은 자리 <b>'+(cap-used)+'</b></div>';
if(cur){const left=cur.max_devices-cur.devices;h+='<div>지금 배포 중: <b>'+esc(cur.label)+'</b> '+cur.devices+'/'+cur.max_devices+' (남은 '+left+')</div><div><code>'+location.origin+'/i/'+cur.token+'</code></div><div class="row"><button onclick="cp(\\\''+cur.token+'\\\')">이 링크 복사</button></div>'+(left<=10?'<div style="color:#e0b060">자리가 거의 찼습니다. 위의 “다음 100명용” 버튼으로 새 링크를 만들어 주세요.</div>':'')}
else h+='<div style="color:#e0b060">배포 중인 100명 코드가 없습니다. 위 버튼으로 만들어 주세요.</div>';
$('sum').innerHTML=h}
async function grp(){try{const L=await f('/api/admin/invites');const n=L.filter(G).length+1;const r=await f('/api/admin/invites',{method:'POST',body:JSON.stringify({label:'그룹 '+n+' (100명)',max_devices:100})});$('out').innerHTML='새 링크: <code>'+esc(r.link)+'</code>';load()}catch(e){$('out').textContent=e.message}}
async function load(){try{const L=await f('/api/admin/invites');$('out').textContent='';summ(L);L.sort((a,b)=>(G(b)-G(a))||b.id-a.id);$('list').innerHTML=L.map(i=>'<div class="card'+(i.revoked?' rev':'')+'"><b>'+esc(i.label)+'</b> <span class="mut">기기 '+i.devices+'/'+i.max_devices+(i.revoked?' · 폐기됨':'')+'</span><div><code>'+location.origin+'/i/'+i.token+'</code></div><div class="row"><button onclick="cp(\\''+i.token+'\\')">링크 복사</button><button onclick="rv('+i.id+','+(i.revoked?0:1)+')">'+(i.revoked?'폐기 취소':'폐기')+'</button><button onclick="rs('+i.id+')">기기 초기화</button></div><div class="row"><span class="mut" style="align-self:center">최대 기기 수</span><input id="md'+i.id+'" type="number" min="1" max="1000" value="'+i.max_devices+'" style="width:80px"><button onclick="sd('+i.id+')">저장</button></div></div>').join('')}catch(e){$('out').textContent=e.message}}
async function mk(){try{const r=await f('/api/admin/invites',{method:'POST',body:JSON.stringify({label:$('lb').value,max_devices:$('mx').value})});$('out').innerHTML='새 링크: <code>'+esc(r.link)+'</code>';$('lb').value='';load()}catch(e){$('out').textContent=e.message}}
const cp=t=>navigator.clipboard.writeText(location.origin+'/i/'+t).then(()=>$('out').textContent='복사했습니다');
const rv=async(id,v)=>{await f('/api/admin/invites/'+id,{method:'PATCH',body:JSON.stringify({revoked:v})});load()};
const sd=async id=>{const v=parseInt($('md'+id).value);if(!(v>=1&&v<=1000)){$('out').textContent='기기 수는 1~1000 사이로 입력해 주세요';return}try{await f('/api/admin/invites/'+id,{method:'PATCH',body:JSON.stringify({max_devices:v})});await load();$('out').textContent='기기 수를 '+v+'대로 저장했습니다'}catch(e){$('out').textContent=e.message}};
const rs=async id=>{if(confirm('이 링크에 등록된 기기를 모두 해제할까요?')){await f('/api/admin/invites/'+id+'/devices',{method:'DELETE'});load()}};
if($('k').value){load();setInterval(load,15000)}
</script>`

// ---- 소유자(관리자) 모드: 흑정령의 도서관과 같은 비밀번호(SHA-256 해시 비교). 상자 수정값은 모든 사용자에게 공유되고, 편집은 소유자만.
const ADMIN_COOKIE = 'bdo_a'
const sha256hex = async (t) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', enc.encode(t)))].map((b) => b.toString(16).padStart(2, '0')).join('')
const ownerHeaderOk = (req, env) => !!env.SYNC_KEY && env.SYNC_KEY.length >= 32 && safeEq(req.headers.get('X-Sync-Key') || '', env.SYNC_KEY)   // PC 앱 전용 무작위 키 (비밀번호 해시와 별개)
async function adminCookieOk(req, env, ses) {
  const c = cookies(req)[ADMIN_COOKIE]
  if (!c || !ses) return false
  const [iid, did, exp, sig] = c.split('.')
  if (Number(iid) !== ses.iid || did !== ses.did || Number(exp) < now() || !sig) return false
  return safeEq(sig, await hmac(env.SESSION_SECRET, `a.${iid}.${did}.${exp}`))
}
async function unlock(req, env, ses) {
  const row = await env.DB.prepare('SELECT fails,until FROM locks WHERE invite_id=?1').bind(ses.iid).first()
  if (row && row.until > now()) return json({ error: `시도 횟수 초과. ${row.until - now()}초 후 다시 시도하세요.` }, 429)
  const b = await req.json().catch(() => ({}))
  const ok = env.ADMIN_HASH && safeEq(await sha256hex('bdo-lib-v1:' + String(b.pw ?? '')), env.ADMIN_HASH)
  if (!ok) {
    const fails = (row?.fails || 0) + 1
    await env.DB.prepare('INSERT INTO locks(invite_id,fails,until) VALUES(?1,?2,?3) ON CONFLICT(invite_id) DO UPDATE SET fails=?2, until=?3').bind(ses.iid, fails >= 5 ? 0 : fails, fails >= 5 ? now() + 30 : 0).run()
    await new Promise((r) => setTimeout(r, 600))
    return json({ error: '비밀번호가 올바르지 않습니다.' }, 403)
  }
  await env.DB.prepare('DELETE FROM locks WHERE invite_id=?1').bind(ses.iid).run()
  const exp = now() + 43200
  const sig = await hmac(env.SESSION_SECRET, `a.${ses.iid}.${ses.did}.${exp}`)
  return json({ owner: true }, 200, { 'Set-Cookie': `${ADMIN_COOKIE}=${ses.iid}.${ses.did}.${exp}.${sig}; Max-Age=43200; Path=/; HttpOnly; Secure; SameSite=Lax` })
}
async function boxesGet(env) {
  const { results } = await env.DB.prepare('SELECT key,diff,rev FROM owner_boxes').all()
  const boxes = {}; let rev = 0
  for (const r of results) { boxes[r.key] = r.diff ? JSON.parse(r.diff) : null; rev = Math.max(rev, r.rev) }
  return json({ boxes, rev })
}
const NUM = (v) => typeof v === 'number' && Number.isFinite(v) && v >= 0 && v < 1e12
const STR = (v, n) => typeof v === 'string' && v.length <= n
const isObj = (v) => v && typeof v === 'object' && !Array.isArray(v)
function validDiff(d) {                                       // 알려진 필드/형식만 허용 (프로토타입 오염·임의 데이터 방지)
  if (!isObj(d)) return false
  for (const [k, v] of Object.entries(d)) {
    if (k === 'box_id' || k === 'basePrice' || k === 'bsp') { if (!NUM(v)) return false; continue }
    if (k !== 'mats' || !isObj(v)) return false
    for (const [i, md] of Object.entries(v)) {
      if (!/^\d{1,2}$/.test(i) || !isObj(md)) return false
      for (const [mk, mv] of Object.entries(md)) {
        if (mk === 'name') { if (!STR(mv, 60)) return false }
        else if (mk === 'id' || mk === 'amount') { if (!NUM(mv)) return false }
        else if (mk === 'alt' && isObj(mv)) {
          for (const [ak, ad] of Object.entries(mv)) {
            if (!/^(고급|일반)\|.{1,60}$/.test(ak) || !isObj(ad)) return false
            for (const [dk, dv] of Object.entries(ad)) if (!((dk === 'id' && NUM(dv)) || (dk === 'qty' && (dv === null || NUM(dv))))) return false
          }
        } else return false
      }
    }
  }
  return true
}
async function boxPut(req, env) {
  const b = await req.json().catch(() => null)
  if (!b || !/^(광석류|목재류|작물류|버섯류)\/.{1,60}$/.test(String(b.key))) return json({ error: 'bad request' }, 400)
  if (b.diff != null && (!validDiff(b.diff) || JSON.stringify(b.diff).length > 20000)) return json({ error: 'bad diff' }, 400)
  const d = b.diff ? JSON.stringify(b.diff) : null
  const next = '(SELECT COALESCE(MAX(rev),0)+1 FROM owner_boxes)'
  await env.DB.prepare(`INSERT INTO owner_boxes(key,diff,rev) VALUES(?1,?2,${next}) ON CONFLICT(key) DO UPDATE SET diff=?2, rev=${next}`).bind(b.key, d).run()
  const { rev } = await env.DB.prepare('SELECT MAX(rev) AS rev FROM owner_boxes').first()
  return json({ ok: true, rev })
}

// ---- 사용자 상태 (선택값)
const MAX_STATE = 200_000
async function readState(env, iid) {
  const r = await env.DB.prepare('SELECT json FROM state WHERE invite_id=?1').bind(iid).first()
  try { return r ? JSON.parse(r.json) : { sel: null, boxes: {} } } catch { return { sel: null, boxes: {} } }
}
async function writeState(env, iid, st) {
  const s = JSON.stringify(st)
  if (s.length > MAX_STATE) throw new Error('too large')
  await env.DB.prepare('INSERT INTO state(invite_id,json,updated_at) VALUES(?1,?2,?3) ON CONFLICT(invite_id) DO UPDATE SET json=?2, updated_at=?3').bind(iid, s, now()).run()
}
async function stateApi(req, env, url, ses) {
  const p = url.pathname
  if (p === '/api/boxes' && req.method === 'GET') return boxesGet(env)
  if (p === '/api/owner/status' && req.method === 'GET') return json({ owner: await adminCookieOk(req, env, ses) })
  if (p === '/api/owner/unlock' && req.method === 'POST') return unlock(req, env, ses)
  if (p === '/api/owner/lock' && req.method === 'POST') return json({ owner: false }, 200, { 'Set-Cookie': `${ADMIN_COOKIE}=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Lax` })
  if (p === '/api/owner/box' && req.method === 'PUT') return (await adminCookieOk(req, env, ses)) ? boxPut(req, env) : json({ error: '편집 권한이 없습니다.' }, 403)
  if (p === '/api/state' && req.method === 'GET') return json(await readState(env, ses.iid))
  const body = req.method === 'PUT' ? await req.json().catch(() => null) : null
  if (p === '/api/state/sel' && body && typeof body === 'object') {
    const st = await readState(env, ses.iid)
    const clean = (v) => (typeof v === 'string' ? v.slice(0, 60) : typeof v === 'number' && Number.isFinite(v) ? v : typeof v === 'boolean' ? v : null)
    st.sel = Object.fromEntries(['dept', 'dest', 'cat', 'box', 'lvTitle', 'lvSub', 'count', 'skipShort'].map((k) => [k, clean(body[k])]))
    await writeState(env, ses.iid, st)
    return json({ ok: true })
  }
  return json({ error: 'not found' }, 404)
}

// ---- PC 앱 기기 인증: 초대 코드 + 기기 고유값(해시) → 같은 PC 에서 다시 설치/실행해도 기기 자리를 더 쓰지 않음
const HW = /^[0-9a-f]{32}$/
const dtoken = async (env, iid, did) => `${iid}.${did}.${await hmac(env.SESSION_SECRET, `d.${iid}.${did}`)}`
async function deviceApi(req, env, p) {
  const b = await req.json().catch(() => ({}))
  if (p === '/api/device/activate') {
    const m = String(b.code || '').trim().match(/([A-Za-z0-9_-]{16,64})\/?$/)               // 초대 링크 전체 또는 코드만
    if (!m || !HW.test(String(b.hw || ''))) return json({ error: 'bad request' }, 400)
    const inv = await env.DB.prepare('SELECT id,label,max_devices,revoked FROM invites WHERE token=?1').bind(m[1]).first()
    if (!inv || inv.revoked) return json({ error: 'invalid' }, 403)
    const did = 'pc' + b.hw
    const mine = await env.DB.prepare('SELECT 1 FROM devices WHERE invite_id=?1 AND did=?2').bind(inv.id, did).first()
    if (!mine) {
      const { n } = await env.DB.prepare('SELECT COUNT(*) AS n FROM devices WHERE invite_id=?1').bind(inv.id).first()
      if (n >= inv.max_devices) return json({ error: 'limit', max: inv.max_devices }, 403)
      await env.DB.prepare('INSERT INTO devices(invite_id,did,first_seen,last_seen,ua) VALUES(?1,?2,?3,?3,?4)').bind(inv.id, did, now(), 'PC 앱').run()
    }
    return json({ ok: true, token: await dtoken(env, inv.id, did), label: inv.label, reused: !!mine })
  }
  if (p === '/api/device/check') {
    if (ownerHeaderOk(req, env)) return json({ ok: true, owner: true })                    // 개발자 PC(동기화 키)
    const [iid, did, sig] = String(b.token || '').split('.')
    if (!iid || !did || !sig || !HW.test(String(b.hw || '')) || did !== 'pc' + b.hw || !safeEq(sig, await hmac(env.SESSION_SECRET, `d.${iid}.${did}`))) return json({ error: 'invalid' }, 403)
    const row = await env.DB.prepare('SELECT 1 FROM invites i JOIN devices d ON d.invite_id=i.id WHERE i.id=?1 AND d.did=?2 AND i.revoked=0').bind(Number(iid), did).first()
    if (!row) return json({ error: 'revoked' }, 403)
    await env.DB.prepare('UPDATE devices SET last_seen=?3 WHERE invite_id=?1 AND did=?2').bind(Number(iid), did, now()).run()
    return json({ ok: true })
  }
  return json({ error: 'not found' }, 404)
}

// AI·크롤러 차단: robots.txt 로 전체 거부 + 알려진 AI/스크래퍼 User-Agent 는 403 (초대 링크·API 포함 모든 경로)
const BOT_UA = /GPTBot|ChatGPT|OAI-SearchBot|ClaudeBot|Claude-Web|anthropic-ai|Claude-User|PerplexityBot|Perplexity-User|CCBot|Google-Extended|GoogleOther|Bytespider|Amazonbot|Applebot-Extended|FacebookBot|meta-externalagent|cohere-ai|Diffbot|ImagesiftBot|Omgili|YouBot|DuckAssistBot|MistralAI|Timpibot|Scrapy|python-requests|aiohttp|httpx|curl\/|wget|Go-http-client|node-fetch|axios|HeadlessChrome|PhantomJS|Selenium|Playwright|Puppeteer|bot\b|crawler|spider|scraper/i
const ROBOTS = 'User-agent: *\nDisallow: /\n'
export default {
  async fetch(req, env) {
    const url = new URL(req.url)
    const p = url.pathname
    if (p === '/robots.txt') return new Response(ROBOTS, { headers: { 'Content-Type': 'text/plain; charset=utf-8', ...SEC } })
    const ua = req.headers.get('User-Agent') || ''
    if (!ua || BOT_UA.test(ua)) {
      if (!(p.startsWith('/api/owner/') && ownerHeaderOk(req, env))) return json({ error: 'forbidden' }, 403)   // PC 앱 동기화(관리 키 보유)만 예외
    }
    if (req.method !== 'GET' && req.method !== 'HEAD') {                 // CSRF 방어: 다른 사이트에서 온 변경 요청 거부 (Origin 없는 PC 앱/CLI 요청은 통과)
      const o = req.headers.get('Origin')
      if (o && req.headers.get('Sec-Fetch-Site') !== 'same-origin') { let oh = ''; try { oh = new URL(o).host } catch {} ; if (oh !== (req.headers.get('Host') || url.host)) return json({ error: 'forbidden' }, 403) }   // no-referrer 정책이면 같은 사이트 폼도 Origin:null 이므로 브라우저가 붙이는 Sec-Fetch-Site 로 구분
    }
    if (p === '/admin') return new Response(ADMIN_PAGE, { headers: { 'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': CSP_ADMIN, ...SEC } })
    if (p.startsWith('/api/admin/')) return admin(req, env, url)
    const m = p.match(/^\/i\/([A-Za-z0-9_-]{16,64})$/)
    if (m && req.method === 'GET') return claimGate(req, env, m[1])
    if (m && req.method === 'POST') return claim(req, env, m[1])
    if ((p === '/api/device/activate' || p === '/api/device/check') && req.method === 'POST') return deviceApi(req, env, p)
    if (p === '/api/owner/boxes' && req.method === 'GET' && ownerHeaderOk(req, env)) return boxesGet(env)        // PC 앱 동기화
    if (p === '/api/owner/box' && req.method === 'PUT' && ownerHeaderOk(req, env)) return boxPut(req, env)
    const ses = await session(req, env)
    if (!ses) {
      if (p.startsWith('/api/')) return json({ error: 'unauthorized' }, 401)
      return page('초대가 필요합니다', '이 앱은 초대 링크를 받은 사람만 사용할 수 있습니다.', 403)
    }
    if (p.startsWith('/api/')) return stateApi(req, env, url, ses)
    const res = await env.ASSETS.fetch(req)
    const h = new Headers(res.headers)
    for (const [k, v] of Object.entries(SEC)) h.set(k, v)
    h.set('Cache-Control', 'private, no-cache')
    if ((h.get('Content-Type') || '').includes('text/html')) h.set('Content-Security-Policy', CSP_APP)
    return new Response(res.body, { status: res.status, headers: h })
  },
}
