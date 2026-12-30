import react from '@vitejs/plugin-react'
import { build, defineConfig } from 'vite'

export default defineConfig(async ({ isPreview }) => {
  const config = { plugins: [react()], build: { emptyOutDir: false } }
  if (!isPreview) return config

  // Serve only this build. A failed build must stop before the preview server starts.
  const outDir = `../workspace/temp/frontend-preview-${crypto.randomUUID()}`
  await build({ ...config, configFile: false, build: { ...config.build, outDir } })
  return { appType: 'mpa' as const, build: { outDir } }
})
