import { executionIconPaths } from './tool-registry'
import type { ExecutionIconName } from './tool-registry'

export function ExecutionIcon({ name }: { name: ExecutionIconName }) {
  return <svg data-icon={name} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={executionIconPaths[name]} /></svg>
}
