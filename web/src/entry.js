/* 데이터를 먼저 받은 뒤 지도를 연다. 받지 못하면 '지도를 불러오지 못했습니다' 화면 */
import { inject } from '@vercel/analytics'
import { loadMap } from './data.js'
import { track } from './track.js'

inject()

loadMap()
  .then(() => { track('visit'); return import('./main.js') })
  .catch(() => { if (window.__smFail) window.__smFail('load') })
