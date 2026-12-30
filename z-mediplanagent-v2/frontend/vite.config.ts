import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { build, defineConfig } from 'vite'
import { localInspection } from './dev/inspect.ts'

const root = fileURLToPath(new URL('../', import.meta.url))
const local = { host: '127.0.0.1', cors: false as const }
export default defineConfig(async ({ isPreview }) => {
  const config = { base: './', plugins: [react(), localInspection(root)], server: {
    ...local, fs: { allow: ['.', '../../m-MediGraph/datasets/taxonomy.json'] },
  }, preview: local }
  if (!isPreview) return config

  const outDir = `../workspace/temp/frontend-preview-${crypto.randomUUID()}`
  await build({ ...config, configFile: false, build: { outDir, emptyOutDir: false } })
  return { ...config, appType: 'mpa' as const, build: { outDir } }
})
