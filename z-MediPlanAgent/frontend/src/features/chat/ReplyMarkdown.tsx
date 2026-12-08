import { defaultRemarkPlugins, Streamdown } from 'streamdown'
import { useMemo } from 'react'
import type { ReactNode } from 'react'
import { referenceIds, remarkAnswerCitations } from '../answer/citation-markdown'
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
  a: ({ href, children }) => <MarkdownLink href={href}>{children}</MarkdownLink>,
  img: ({ alt }) => <span>{alt}</span>,
}

function MarkdownLink({ href, children }: { href?: string; children?: ReactNode }) {
  return /^https?:\/\//i.test(href ?? '')
    ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
    : <span>{children}</span>
}

const citationPlugins = [...Object.values(defaultRemarkPlugins), remarkAnswerCitations]

export function ReplyMarkdown({ text, streaming, renderCitation }: {
  text: string
  streaming: boolean
  renderCitation?: (ids: string[]) => ReactNode
}) {
  const renderers = useMemo<Components>(() => !renderCitation ? components : {
    ...components,
    a: ({ href, children }) => {
      const ids = referenceIds(href)
      return ids ? renderCitation(ids) : <MarkdownLink href={href}>{children}</MarkdownLink>
    },
  }, [renderCitation])
  const reduced = useReducedMotion()
  return <Streamdown className="reply-markdown" animated={reduced ? false : ink} isAnimating={streaming}
    controls={false} components={renderers} remarkPlugins={renderCitation ? citationPlugins : undefined}
    lineNumbers={false} skipHtml>{text}</Streamdown>
}
