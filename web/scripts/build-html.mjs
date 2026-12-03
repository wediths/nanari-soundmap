// src/index.html → public/index.html : 배포본에서 주석(작업 메모)을 지운다.
import { readFileSync, writeFileSync } from 'node:fs'
let s = readFileSync('src/index.html', 'utf8')
s = s.replace(/<!--[\s\S]*?-->/g, '')
s = s.replace(/(<(style|script)\b[^>]*>)([\s\S]*?)(<\/\2>)/g, (m, open, tag, body, close) =>
  open + body.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\n\s*\n+/g, '\n') + close)
writeFileSync('public/index.html', s)
const left = (s.match(/\/\*|<!--/g) || []).length
console.log('public/index.html', s.length, 'bytes, comments left:', left)
