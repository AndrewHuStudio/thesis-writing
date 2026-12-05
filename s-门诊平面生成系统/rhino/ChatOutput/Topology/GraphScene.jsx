import { zones } from './model';
import './graph-scene.css';

function edgePath(edge, bodies) {
  const a = bodies.get(edge.source), b = bodies.get(edge.target);
  if (a === b) {
    const loop = 21 + Math.abs(edge.bend);
    return `M ${a.x - 5} ${a.y - 5} c ${-loop} ${-loop * 2} ${loop * 2} ${-loop * 2} ${loop} 0`;
  }
  const dx = b.x - a.x, dy = b.y - a.y;
  const distance = Math.hypot(dx, dy) || 1;
  const bend = edge.curveSide * Math.min(26, distance * .085) + edge.bend;
  const nudgeX = -dy / distance * bend, nudgeY = dx / distance * bend;
  const c1x = a.x + dx * .32 + nudgeX, c1y = a.y + dy * .32 + nudgeY;
  const c2x = b.x - dx * .32 + nudgeX, c2y = b.y - dy * .32 + nudgeY;
  return `M ${a.x} ${a.y} C ${c1x} ${c1y} ${c2x} ${c2y} ${b.x} ${b.y}`;
}

export function GraphScene({ model, bodies, transform, compact = false, zoom = 1, selected, focus, zone, onSelect, onFocus }) {
  const visible = focus ? new Set([focus, ...model.adjacent.get(focus)]) : new Set(model.groups.get(zone)?.map(node => node.id));
  const hasFocus = visible.size > 0;
  const labelScale = compact ? 1.3 : Math.max(1, Math.min(2.4, .66 / zoom));
  function showLabel(node, muted) {
    if (compact) return node.level !== 'room';
    if (focus === node.id || selected === node.id) return true;
    if (muted) return false;
    return zoom >= .9 || node.level === 'circulation' ||
      zoom >= .7 && model.overviewLabels.has(node.id) ||
      zoom >= .48 && (node.level === 'entry' || hasFocus);
  }
  return <g className="network-scene" transform={transform}>
    <g aria-hidden={compact || undefined}>
      {model.edges.map(edge => {
        const linked = focus ? edge.source === focus || edge.target === focus :
          visible.has(edge.source) || visible.has(edge.target);
        const highlighted = Boolean(focus && linked || zone && linked && visible.has(edge.source) && visible.has(edge.target));
        const label = `${model.nodes.get(edge.source).label} · ${edge.name} · ${model.nodes.get(edge.target).label}`;
        return <path key={edge.index} data-relation={edge.index} d={edgePath(edge, bodies)}
          className={`network-edge${highlighted ? ' is-linked' : hasFocus && !linked ? ' is-muted' : ''}`}
          stroke={edge.style?.stroke || '#9ca8b6'} strokeDasharray={edge.style?.dash}>
          {!compact && <title>{label}</title>}
        </path>;
      })}
    </g>
    <g>
      {[...bodies.values()].map(node => {
        const title = `${node.label} · ${node.zone} · ${node.id}`;
        const muted = hasFocus && !visible.has(node.id);
        const focused = focus === node.id;
        return <g key={node.id} data-node={node.id} data-zone={node.zone} data-level={node.level}
          className={`network-node${muted ? ' is-muted' : ''}${focused ? ' is-focused' : ''}${selected === node.id ? ' is-selected' : ''}`}
          transform={`translate(${node.x} ${node.y})`} tabIndex={compact ? undefined : 0}
          role={compact ? undefined : 'button'} aria-label={compact ? undefined : title}
          onPointerEnter={compact ? undefined : event => { if (event.pointerType !== 'touch') onFocus(node.id); }}
          onPointerLeave={compact ? undefined : () => onFocus(null)}
          onFocus={compact ? undefined : () => onFocus(node.id)} onBlur={compact ? undefined : () => onFocus(null)}
          aria-pressed={compact ? undefined : selected === node.id} onKeyDown={compact ? undefined : event => {
            if (event.key !== 'Enter' && event.key !== ' ') return;
            event.preventDefault();
            onSelect(node.id);
          }}>
          <circle className="network-node-dot" r={node.radius}
            style={{ '--node-color': zones[node.zone] }} />
          {showLabel(node, muted) && <text aria-hidden="true" textAnchor="middle"
            transform={`translate(0 ${node.radius + 14}) scale(${labelScale})`}>
            {node.lines.map((line, index) => <tspan key={index} x="0" y={16 * index}>{line}</tspan>)}
          </text>}
        </g>;
      })}
    </g>
  </g>;
}

export function graphCounts(model) {
  return `${model.nodes.size} 个空间 · ${model.edges.length} 条关系`;
}

export function emptyGraphText(model) {
  return model.pending ? `${model.pending} 项空间数量待定，暂未形成图谱` : '暂无空间节点';
}
