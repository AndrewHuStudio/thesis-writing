import { useEffect, useRef } from 'react'
import { Shell } from '../../app/Shell'
import { shortcuts } from '../welcome/shortcuts'
import { useCrewDemo } from './useCrewDemo'

// This route uses the historical four-agent timeline. It never sends files to the inspector.
export default function CrewDemo() {
  const demo = useCrewDemo()
  const start = useRef(demo.send)
  useEffect(() => {
    const timer = window.setTimeout(() => start.current({ text: shortcuts[0].prompt, attachments: [] }), 0)
    return () => window.clearTimeout(timer)
  }, [])
  return <Shell demo session={{ ...demo, send: request => demo.send({ text: request.text, attachments: [] }) }} />
}
