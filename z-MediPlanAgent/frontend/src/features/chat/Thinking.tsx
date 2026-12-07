import { TextShimmer } from '../../components/TextShimmer'

export function Thinking({ label }: { label: string }) {
  return <TextShimmer active role="status" className="chat-thinking">{label}</TextShimmer>
}
