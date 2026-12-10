import type { CSSProperties } from 'react'
import { pattern, WAVE } from './crew-shared'

export function AgentMark({ name, color, busy }: { name: string; color?: string; busy?: boolean }) {
  return <span className="ui-acrc__mark" data-busy={busy ? '' : undefined} aria-hidden="true"
    style={color ? { '--ui-acrc-c': color } as CSSProperties : undefined}>
    {pattern(name).map((on, index) => (
      <i key={index} data-on={on ? '' : undefined} style={{ animationDelay: busy ? `${WAVE[index]}ms` : undefined }} />
    ))}
  </span>
}
