import assert from 'node:assert/strict'
import { test } from 'node:test'
import { collaborationVisual, executionIconPaths, executionStatus, toolVisual } from '../src/features/execution/tool-registry.ts'

test('uses the registered label and semantic icon for a tool key', () => {
  const expected = {
    retrieve_standards: 'BookOpen',
    recommend_cases: 'Globe',
    calculate_area: 'Calculator',
    draft_program: 'FileText',
    predict_connectivity: 'GitFork',
    design_topology: 'Workflow',
    generate_layout: 'LayoutGrid',
    analyze_site: 'Pentagon',
    measure: 'Ruler',
    analyze_circulation: 'Route',
    review_design: 'ShieldCheck',
    read_shared_state: 'Database',
    derive_geometry: 'Box',
  }
  for (const [key, icon] of Object.entries(expected)) {
    const visual = toolVisual({ key, name: 'raw event name' })
    assert.equal(visual.icon, icon, key)
    assert.match(visual.label, /[\p{Script=Han}]/u, key)
    assert.ok(executionIconPaths[visual.icon], icon)
  }
  assert.equal(collaborationVisual.icon, 'Network')
})

test('accepts unregistered tools, preserves their names, and handles absent labels', () => {
  assert.deepEqual(toolVisual({ key: 'unmapped', name: ' 整理出入口说明 ' }), { label: '整理出入口说明', icon: 'Wrench' })
  assert.deepEqual(toolVisual({ key: 'constructor' }), { label: '工具调用', icon: 'Wrench' })
  assert.deepEqual(toolVisual({ name: '旧工具显示名' }), { label: '旧工具显示名', icon: 'Wrench' })
})

test('uses retry visuals without losing the tool identity or its execution status', () => {
  assert.deepEqual(toolVisual({ key: 'predict_connectivity', retryOf: 'call-1' }),
    { label: '重试 GCN 推理', icon: 'RefreshCw' })
  assert.deepEqual(toolVisual({ key: 'unmapped', name: '归档结果', retryOf: 'call-2' }),
    { label: '重试 归档结果', icon: 'RefreshCw' })
  assert.deepEqual(Object.values(executionStatus).map(state => state.icon), ['Loader', 'Check', 'AlertCircle', 'X'])
})
