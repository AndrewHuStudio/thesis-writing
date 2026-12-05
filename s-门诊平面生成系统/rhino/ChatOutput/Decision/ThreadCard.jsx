import { useMemo } from 'react';
import { GraphScene, emptyGraphText, graphCounts } from '../Topology/GraphScene';
import { forceLayout, graphBounds } from '../Topology/layout';
import { graphModel } from '../Topology/model';
import './thread-card.css';

function TopologyThumbnail({ graph, open }) {
  const preview = useMemo(() => {
    try {
      const model = graphModel(graph);
      const { bodies } = forceLayout(model);
      return { model, bodies, box: graphBounds(bodies, true) };
    } catch (error) {
      return { error: error.message };
    }
  }, [graph]);
  const { model, bodies, box, error } = preview;
  const pad = 16;
  return <button type="button" className="thread-preview" onClick={open} aria-label="打开空间拓扑图谱">
    <span className="thread-preview-header">
      <span className="thread-preview-name">
        <strong>空间拓扑图谱</strong>
        {model?.nodes.size > 0 && <small>{graphCounts(model)}</small>}
      </span>
      <span className="thread-preview-open" aria-hidden="true">展开 <span>↗</span></span>
    </span>
    {model?.nodes.size > 0 ?
      <svg className="thread-preview-graph network-paper" aria-hidden="true" data-checksum={model.checksum}
        viewBox={`${box.x - pad} ${box.y - pad} ${box.width + 2 * pad} ${box.height + 2 * pad}`}>
        <GraphScene model={model} bodies={bodies} compact />
      </svg> :
      <span className="thread-preview-empty">{error ? `图谱暂不可预览 · ${error}` : emptyGraphText(model)}</span>}
  </button>;
}

export function ThreadCard({ card, act }) {
  return <article className="thread-card">
    <TopologyThumbnail graph={card.graph} open={() => act('open')} />
    {card.generate && <div className="thread-actions">
      <button type="button" className="primary" onClick={() => act('generate')}>确认拓扑并生成平面</button>
    </div>}
  </article>;
}
