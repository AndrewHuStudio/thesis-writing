import { RolePreview } from '../crew/RolePreview'
import { roleNames } from '../../contracts/intake'
import type { Receipt } from '../../contracts/intake'
import './intake.css'

const headings = { checked: '委托与场地预检通过', pending: '需要补充或确认资料', blocked: '预检未通过' }
const states = { read: '已读取', reference: '仅参考', blocked: '需处理' }

export function IntakeReceipt({ receipt, hasNote }: { receipt: Receipt; hasNote: boolean }) {
  const { check, items } = receipt
  return (
    <section className="intake-receipt" aria-label="资料预检回执" data-state={check.state}>
      <h2>{headings[check.state]}</h2>
      <p>{check.detail}</p>
      {!!check.roles?.length && <RolePreview roles={check.roles} />}
      {items.map((item, index) => (
        <div key={index} className="intake-source" data-state={item.state}>
          <div className="intake-row">
            <span className="intake-kind">{roleNames[item.role]}</span>
            <strong>{item.name}</strong>
            <span className="intake-state">{states[item.state]}</span>
          </div>
          <p>{item.detail}</p>
          {item.preview && <details>
            <summary>查看提取的文字</summary>
            <p>{item.preview}</p>
          </details>}
        </div>
      ))}
      {hasNote && items.some(file => file.role === 'brief') &&
        <p className="intake-note">输入框文字作为本轮备注，未合并到任务书正文。</p>}
      <details className="intake-trace">
        <summary>核对文件与版本</summary>
        <dl>
          {check.build && <><dt>V2 构建</dt><dd>{check.build.slice(0, 12)}</dd></>}
          {check.project && <><dt>委托摘要</dt><dd>{check.project.slice(0, 12)}</dd></>}
          {items.map((item, i) => <div key={i}>
            <dt>附件 {i + 1} · {item.size.toLocaleString()} 字节</dt>
            <dd>SHA-256 {item.sha256}</dd>
          </div>)}
        </dl>
      </details>
    </section>
  )
}
