import { readFile, writeFile } from 'node:fs/promises'
import { build } from 'vite'
import react from '@vitejs/plugin-react'

// The offline copy and the V2 route render the same React components and frozen scenes.
const data = await readFile('../contracts/examples/review-process.json', 'utf8')
const result = await build({
  configFile: false,
  plugins: [react()],
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    write: false, minify: true,
    lib: { entry: 'src/features/artifacts/review/portable.tsx', formats: ['iife'], name: 'Reviewer' },
  },
})
const files = [result].flat().flatMap(r => r.output)
const js = files.find(f => f.type === 'chunk').code
const css = files.find(f => f.fileName.endsWith('.css')).source
const html = `<!doctype html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>首层流线审查与改案 · MediPlan</title>
<style>${css}</style></head><body><div id="root"></div>
<script id="review-data" type="application/json">${data.replaceAll('<','\\u003c')}</script>
<script>${js.replaceAll(/<\/script/gi, '<\\/script')}</script></body></html>`
await writeFile('../../docs/reviewer/Reviewer.html', html)
