import { useLayoutEffect, useRef, useState } from 'react'

export function useGraphScale(width: number, height: number) {
  const ref = useRef<SVGSVGElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  useLayoutEffect(() => {
    const svg = ref.current!
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      setSize({ width, height })
    })
    observer.observe(svg)
    return () => observer.disconnect()
  }, [])
  const scale = size.width ? Math.min(size.width / width, size.height / height) : .6
  return { ref, scale }
}
