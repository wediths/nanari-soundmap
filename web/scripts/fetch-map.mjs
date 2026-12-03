// 공개 중인 지도 데이터(/api/map)를 정적 사본 public/map.json 으로 받는다 (ID-06: API가 안 될 때 화면이 쓰는 사본).
// 사용: npm run fetch-map [-- <주소>]   기본 https://soundmap-api.nanari.today/api/map
import { writeFileSync } from 'node:fs'
const url = process.argv[2] || 'https://soundmap-api.nanari.today/api/map'
const r = await fetch(url)
if (!r.ok) { console.error('받지 못함:', r.status, url); process.exit(1) }
const d = await r.json()
if (d.schema !== 'soundmap.map/1' || !Array.isArray(d.songs) || !d.songs.length) { console.error('형식이 맞지 않음:', d.schema); process.exit(1) }
writeFileSync('public/map.json', JSON.stringify(d))
console.log('public/map.json', d.songs.length, '곡,', d.version && d.version.label, '·', r.headers.get('x-snapshot-id') ? '판 ' + r.headers.get('x-snapshot-id') : '')
