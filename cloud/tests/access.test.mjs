// 접근 제어/소유자 모드 검증.
//  로컬: BASE=http://127.0.0.1:8799 ADMIN_KEY=... TEST_PW=... SYNC_KEY=... node tests/access.test.mjs   (.dev.vars 의 ADMIN_HASH = sha256('bdo-lib-v1:'+TEST_PW))
//  실서버: BASE=https://... ADMIN_KEY=... SYNC_KEY=... node tests/access.test.mjs      (비밀번호 없이 PC 동기화 키 경로까지만 검증)
import assert from 'node:assert/strict'
const BASE = process.env.BASE || 'http://127.0.0.1:8799'
const KEY = process.env.ADMIN_KEY
const PW = process.env.TEST_PW
const SYNC = process.env.SYNC_KEY
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
class Jar {
  c = new Map()
  async f(path, o = {}) {
    const ck = [...this.c].map(([k, v]) => `${k}=${v}`).join('; ')
    const r = await fetch(BASE + path, { redirect: 'manual', ...o, headers: { ...(o.headers || {}), ...(ck ? { Cookie: ck } : {}) } })
    for (const sc of r.headers.getSetCookie?.() || []) { const [kv] = sc.split(';'); const i = kv.indexOf('='); const v = kv.slice(i + 1); v ? this.c.set(kv.slice(0, i), v) : this.c.delete(kv.slice(0, i)) }
    return r
  }
  json(path, method, body, h = {}) { return this.f(path, { method, headers: { 'Content-Type': 'application/json', ...h }, body: body && JSON.stringify(body) }) }
}
const claim = async (jar, path) => { const g = await jar.f(path); return g.status === 200 ? jar.f(path, { method: 'POST' }) : g }   // GET=확인 화면, POST=기기 등록
const adm = (path, method = 'GET', body) => fetch(BASE + path, { method, headers: { 'X-Admin-Key': KEY, 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) })
let n = 0; let r; const ok = (m) => console.log('PASS', ++n, m)

assert.equal((await fetch(BASE + '/', { redirect: 'manual' })).status, 403); ok('초대 없이 접속 → 403')
assert.equal((await fetch(BASE + '/assets/app.js')).status, 403); ok('정적 파일도 초대 없이는 403')
assert.equal((await fetch(BASE + '/api/state')).status, 401); ok('API 초대 없이 → 401')
assert.equal((await fetch(BASE + '/api/boxes')).status, 401); ok('상자 수정값도 초대 없이 → 401')
assert.equal((await fetch(BASE + '/api/admin/invites', { headers: { 'X-Admin-Key': 'wrong' } })).status, 401); ok('관리자 키 틀리면 401')
assert.equal((await fetch(BASE + '/i/' + 'x'.repeat(20))).status, 403); ok('없는 초대 링크 → 403')
assert.equal((await fetch(BASE + '/api/owner/boxes', { headers: { 'X-Sync-Key': 'bad' } })).status, 401); ok('PC 동기화 경로: 잘못된 키 → 401')
r = await fetch(BASE + '/', { redirect: 'manual' }); assert.match(r.headers.get('content-security-policy') || '', /default-src/); assert.ok(r.headers.get('strict-transport-security')); ok('보안 헤더(CSP·HSTS) 적용')

const inv = await (await adm('/api/admin/invites', 'POST', { label: '테스트', max_devices: 2 })).json()
const path = new URL(inv.link).pathname
const A = new Jar(), B = new Jar(), C = new Jar()
assert.equal((await adm(`/api/admin/invites`)).status, 200)
const devs = async () => (await (await adm('/api/admin/invites')).json()).find((i) => i.id === inv.id).devices
const bot = new Jar(); r = await bot.f(path); assert.equal(r.status, 200); assert.match(await r.text(), /앱 열기/); assert.equal(await devs(), 0); ok('링크 미리보기(GET)만으로는 기기 자리를 차지하지 않음')
r = await fetch(BASE + path, { method: 'POST', headers: { Origin: 'https://evil.example' } }); assert.equal(r.status, 403); ok('다른 사이트에서 온 POST 거부(CSRF)')
r = await claim(A, path); assert.equal(r.status, 303); assert.equal(await devs(), 1); ok('기기 A 확인 버튼 → 등록 303')
r = await A.f('/'); assert.equal(r.status, 200); assert.match(await r.text(), /<div id="root">/); ok('기기 A 앱 열림')
assert.equal((await A.f('/assets/app.js')).status, 200); ok('기기 A 정적 파일 열림')
assert.equal((await claim(B, path)).status, 303); ok('기기 B(2번째) 허용')
r = await claim(C, path); assert.equal(r.status, 403); assert.match(await r.text(), /기기 수 초과/); ok('기기 C(3번째) 거부')
assert.equal((await claim(A, path)).status, 302); assert.equal(await devs(), 2); ok('기기 A 재사용은 슬롯 소모 없음')
assert.equal((await C.f('/')).status, 403); ok('거부된 기기는 앱 못 염')

assert.equal((await (await A.f('/api/state')).json()).sel, null); ok('초기 선택값 없음')
r = await A.json('/api/state/sel', 'PUT', { dept: '발렌시아', dest: '북포', cat: '목재류', box: 'x', lvTitle: '도인', lvSub: 3, evil: 1 }); assert.equal(r.status, 200)
const st = await (await B.f('/api/state')).json()
assert.equal(st.sel.lvSub, 3); assert.equal('evil' in st.sel, false); ok('선택값 동기화(허용 필드만)')

// ---- 소유자 모드
const KEYB = '광석류/강철 주괴 상자'
assert.equal((await A.json('/api/owner/box', 'PUT', { key: KEYB, diff: { basePrice: 777 } })).status, 403); ok('잠금 상태에서는 상자 수정 불가')
assert.equal((await (await A.f('/api/owner/status')).json()).owner, false); ok('초기에는 소유자 아님')
r = await A.json('/api/owner/unlock', 'POST', { pw: 'wrong-pw' }); assert.equal(r.status, 403); ok('틀린 비밀번호 거부')
if (PW) {
  r = await A.json('/api/owner/unlock', 'POST', { pw: PW }); assert.equal(r.status, 200); ok('올바른 비밀번호 → 소유자 모드')
  assert.equal((await (await A.f('/api/owner/status')).json()).owner, true); ok('소유자 상태 유지')
  assert.equal((await (await B.f('/api/owner/status')).json()).owner, false); ok('다른 기기는 여전히 잠금')
  r = await A.json('/api/owner/box', 'PUT', { key: KEYB, diff: { basePrice: 777 } }); assert.equal(r.status, 200); const rev1 = (await r.json()).rev; ok('소유자는 상자 수정 가능')
  let bx = await (await B.f('/api/boxes')).json(); assert.equal(bx.boxes[KEYB].basePrice, 777); assert.equal(bx.rev, rev1); ok('수정값이 다른 기기(비소유자)에 공유됨')
  assert.equal((await B.json('/api/owner/box', 'PUT', { key: KEYB, diff: { basePrice: 1 } })).status, 403); ok('비소유자는 수정 불가')
  r = await A.json('/api/owner/box', 'PUT', { key: KEYB, diff: { basePrice: 888 } }); assert.ok((await r.json()).rev > rev1); ok('수정할 때마다 rev 증가(즉시 연동 감지)')
  await A.json('/api/owner/box', 'PUT', { key: KEYB, diff: null }); bx = await (await B.f('/api/boxes')).json(); assert.equal(bx.boxes[KEYB], null); ok('되돌리기(삭제)도 공유됨')
  await A.json('/api/owner/lock', 'POST'); assert.equal((await A.json('/api/owner/box', 'PUT', { key: KEYB, diff: { basePrice: 5 } })).status, 403); ok('잠그면 다시 수정 불가')
}
if (SYNC) {
  const H = { 'X-Sync-Key': SYNC, 'Content-Type': 'application/json' }
  for (const bad of [{ key: 'x/y', diff: null }, { key: KEYB, diff: { basePrice: -1 } }, { key: KEYB, diff: { mats: { __proto__: 1, '0': { evil: 1 } } } }, { key: KEYB, diff: { mats: { '0': { name: 'x'.repeat(100) } } } }, { key: KEYB, diff: { hack: 1 } }]) {
    assert.equal((await fetch(BASE + '/api/owner/box', { method: 'PUT', headers: H, body: JSON.stringify(bad) })).status, 400)
  }
  ok('잘못된 형식/범위의 수정값 거부(검증)')
  r = await fetch(BASE + '/api/owner/box', { method: 'PUT', headers: H, body: JSON.stringify({ key: KEYB, diff: { basePrice: 4242 } }) }); assert.equal(r.status, 200); ok('PC 앱(해시) 수정 → 서버 저장')
  const bx = await (await fetch(BASE + '/api/owner/boxes', { headers: H })).json(); assert.equal(bx.boxes[KEYB].basePrice, 4242); ok('PC 앱이 서버 수정값 읽기')
  assert.equal((await (await B.f('/api/boxes')).json()).boxes[KEYB].basePrice, 4242); ok('PC 수정이 웹앱 기기에 즉시 반영')
  await fetch(BASE + '/api/owner/box', { method: 'PUT', headers: H, body: JSON.stringify({ key: KEYB, diff: null }) })
}

const other = await (await adm('/api/admin/invites', 'POST', { label: '다른 사람' })).json()
const D = new Jar(); await claim(D, new URL(other.link).pathname)
assert.equal((await (await D.f('/api/state')).json()).sel, null); ok('다른 초대의 선택값은 분리됨')
if (PW) { assert.equal((await (await D.f('/api/owner/status')).json()).owner, false); ok('다른 초대는 소유자 아님') }
for (let i = 0; i < 5; i++) await D.json('/api/owner/unlock', 'POST', { pw: 'nope' + i })
r = await D.json('/api/owner/unlock', 'POST', { pw: PW || 'x' }); assert.equal(r.status, 429); ok('5회 실패 후 잠금(올바른 비번도 30초간 거부)')

assert.equal((await adm(`/api/admin/invites/${inv.id}`, 'PATCH', { revoked: true })).status, 200)
await sleep(6000)
assert.equal((await A.f('/')).status, 403); assert.equal((await B.f('/api/state')).status, 401); ok('폐기 즉시 기존 기기도 차단')
assert.equal((await new Jar().f(path)).status, 403); ok('폐기된 링크는 새 기기도 거부')
await adm(`/api/admin/invites/${inv.id}`, 'PATCH', { revoked: false }); await sleep(6000)
assert.equal((await A.f('/')).status, 200); ok('폐기 취소하면 복구')
await adm(`/api/admin/invites/${inv.id}/devices`, 'DELETE'); await sleep(6000)
assert.equal((await A.f('/')).status, 403); assert.equal((await claim(new Jar(), path)).status, 303); ok('기기 초기화 후 새 기기 등록 가능')
assert.equal((await fetch(BASE + '/admin')).status, 200); ok('관리 페이지 로드')

// ---- PC 앱 기기 인증 (초대 코드 + 기기 고유값)
{
  const pc = await (await adm('/api/admin/invites', 'POST', { label: 'PC앱', max_devices: 2 })).json()
  const code = new URL(pc.link).pathname.split('/').pop()
  const post = (path, body, h = {}) => fetch(BASE + path, { method: 'POST', headers: { 'Content-Type': 'application/json', ...h }, body: JSON.stringify(body) })
  const hw1 = 'a'.repeat(32), hw2 = 'b'.repeat(32), hw3 = 'c'.repeat(32)
  const count = async () => (await (await adm('/api/admin/invites')).json()).find((i) => i.id === pc.id).devices
  assert.equal((await post('/api/device/activate', { code: 'x'.repeat(24), hw: hw1 })).status, 403); ok('PC앱: 없는 초대 코드 거부')
  assert.equal((await post('/api/device/activate', { code, hw: 'zz' })).status, 400); ok('PC앱: 형식이 틀린 기기값 거부')
  let r = await post('/api/device/activate', { code: pc.link, hw: hw1 }); let j = await r.json(); assert.equal(r.status, 200); assert.ok(j.token); assert.equal(await count(), 1); ok('PC앱: 초대 링크 전체로도 등록')
  r = await post('/api/device/activate', { code, hw: hw1 }); assert.equal(r.status, 200); assert.equal((await r.json()).reused, true); assert.equal(await count(), 1); ok('PC앱: 같은 PC 재설치/재등록은 기기 자리를 더 쓰지 않음')
  const tok1 = j.token
  assert.equal((await post('/api/device/check', { token: tok1, hw: hw1 })).status, 200); ok('PC앱: 기기 토큰 확인 통과')
  assert.equal((await post('/api/device/check', { token: tok1, hw: hw2 })).status, 403); ok('PC앱: 다른 PC 로 토큰을 옮겨도 거부')
  assert.equal((await post('/api/device/check', { token: tok1.slice(0, -2) + 'xx', hw: hw1 })).status, 403); ok('PC앱: 위조된 토큰 거부')
  assert.equal((await post('/api/device/activate', { code, hw: hw2 })).status, 200); assert.equal(await count(), 2)
  r = await post('/api/device/activate', { code, hw: hw3 }); assert.equal(r.status, 403); assert.equal((await r.json()).error, 'limit'); ok('PC앱: 기기 상한(2대) 초과 거부')
  if (SYNC) { assert.equal((await post('/api/device/check', { hw: hw3 }, { 'X-Sync-Key': SYNC })).status, 200); ok('PC앱: 개발자 PC(동기화 키)는 통과') }
  await adm(`/api/admin/invites/${pc.id}`, 'PATCH', { revoked: true })
  assert.equal((await post('/api/device/check', { token: tok1, hw: hw1 })).status, 403); ok('PC앱: 초대 폐기 시 설치된 앱도 잠김')
  await adm(`/api/admin/invites/${pc.id}`, 'PATCH', { revoked: false }); await adm(`/api/admin/invites/${pc.id}/devices`, 'DELETE')
  assert.equal((await post('/api/device/check', { token: tok1, hw: hw1 })).status, 403); ok('PC앱: 기기 초기화 시 잠김')
}

{ // 100명용 그룹 코드: 상한 100 저장 + 관리 페이지 제공
  const g = await (await adm('/api/admin/invites', 'POST', { label: '그룹테스트', max_devices: 100 })).json()
  const row = (await (await adm('/api/admin/invites')).json()).find((i) => i.id === g.id)
  assert.equal(row.max_devices, 100); ok('100명용 초대 코드 생성(상한 100)')
  await adm(`/api/admin/invites/${g.id}`, 'PATCH', { revoked: true })
  r = await fetch(BASE + '/admin'); assert.equal(r.status, 200); assert.match(await r.text(), /다음 100명용/); ok('관리 페이지에 100명 현황/생성 버튼')
}

console.log('ALL PASS')
