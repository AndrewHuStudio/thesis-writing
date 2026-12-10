import mark from '../../assets/mediplan-mark.svg'
import { Icon } from '../../components/ComposerIcon'
import { WelcomeBackground } from './WelcomeBackground'
import { outpatientPrompt } from './shortcuts'
import './welcome.css'

export function Welcome({ onShortcut }: { onShortcut: (prompt: string) => void }) {
  return (
    <>
      <WelcomeBackground />
      <div className="welcome-intro">
        <header className="welcome-brand">
          <img src={mark} width="64" height="64" alt="" />
          <h1>MediPlan</h1>
        </header>
        <div className="welcome-shortcuts" role="group" aria-label="快捷入口">
          <button type="button" onClick={() => onShortcut(outpatientPrompt)}>
            <Icon name="plan" />生成门诊平面
          </button>
        </div>
      </div>
    </>
  )
}
