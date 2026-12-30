import { lazy, Suspense } from 'react'
import { Shell } from './app/Shell'
import { useConversation } from './features/chat/useConversation'

const CrewDemo = lazy(() => import('./features/chat/CrewDemo'))

export default function App() {
  if (new URLSearchParams(location.search).get('demo') === 'crew') {
    return <Suspense fallback={<p role="status">正在载入本地演示…</p>}><CrewDemo /></Suspense>
  }
  return <Inspection />
}

function Inspection() {
  return <Shell session={useConversation()} />
}
