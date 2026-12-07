import { Streamdown } from 'streamdown'
import type { Components } from 'streamdown'
import { useReducedMotion } from 'motion/react'
import 'streamdown/styles.css'
import './reply-markdown.css'

// The legacy Reply renderer splits Han characters and keeps joined emoji together.
const ink = { animation: 'fadeIn', sep: 'word', duration: 110, stagger: 6, maxBacklogMs: 80, easing: 'ease-out' } as const

const components: Components = {
  strong: ({ children }) => <strong>{children}</strong>,
  pre: ({ children }) => <pre>{children}</pre>,
  code: ({ children }) => <code>{children}</code>,
  table: ({ children }) => <div className="table-scroll"><table>{children}</table></div>,
  a: ({ href, children }) => /^https?:\/\//i.test(href ?? '')
    ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
    : <span>{children}</span>,
  img: ({ alt }) => <span>{alt}</span>,
}

export function ReplyMarkdown({ text, streaming }: { text: string; streaming: boolean }) {
  const reduced = useReducedMotion()
  return <Streamdown className="reply-markdown" animated={reduced ? false : ink} isAnimating={streaming}
    controls={false} components={components} lineNumbers={false} skipHtml>{text}</Streamdown>
}
