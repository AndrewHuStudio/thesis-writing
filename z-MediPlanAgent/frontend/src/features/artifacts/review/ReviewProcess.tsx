import { useEffect, useState } from 'react'
import exampleUrl from '../../../../../contracts/examples/review-process.json?url'
import { loadProcess, type Run } from '../../../contracts/reviewProcess'
import { Process } from './Process'

export default function ReviewProcess() {
  const [runs, setRuns] = useState<Run[]>()
  const [failed, fail] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    fetch(exampleUrl, { signal: controller.signal }).then(async r => {
      if (!r.ok) throw Error('Missing review data')
      setRuns(loadProcess(await r.json()))
    }).catch(() => { if (!controller.signal.aborted) fail(true) })
    return () => controller.abort()
  }, [])
  return runs ? <Process cases={runs} /> : <p role="status">{failed ? '审查记录缺失或版本不一致。' : '正在载入设计过程…'}</p>
}
