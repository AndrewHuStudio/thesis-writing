import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { GraphScene, emptyGraphText, graphCounts } from './GraphScene';
import { forceLayout, graphBounds } from './layout';
import { graphModel, zones } from './model';
import './topology.css';

const identity = { x: 0, y: 0, scale: 1 };
const bridge = window.chrome?.webview;

function GraphView({ model }) {
  const [layout, setLayout] = useState(() => forceLayout(model));
  const [viewport, setViewport] = useState(identity);
  const [selected, setSelected] = useState(null);
  const [hovered, setHovered] = useState(null);
  const [zone, setZone] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [, redraw] = useState(0);
  const canvas = useRef(null);
  const camera = useRef(identity);
  const fitting = useRef(true);
  const gesture = useRef(null);

  function moveCamera(next) {
    camera.current = next;
    setViewport(next);
  }

  function fit(bodies = layout.bodies) {
    const { width, height } = canvas.current.getBoundingClientRect();
    if (!width || !height) return;
    const box = graphBounds(bodies);
    const pad = 30;
    const scale = Math.max(.01, Math.min(1.4, (width - 2 * pad) / box.width, (height - 2 * pad) / box.height));
    fitting.current = true;
    moveCamera({
      scale,
      x: width / 2 - (box.x + box.width / 2) * scale,
      y: height / 2 - (box.y + box.height / 2) * scale,
    });
  }

  function zoomBy(factor, x, y) {
    const previous = camera.current;
    const scale = Math.max(Math.min(.08, previous.scale), Math.min(5, previous.scale * factor));
    const ratio = scale / previous.scale;
    fitting.current = false;
    moveCamera({ scale, x: x - (x - previous.x) * ratio, y: y - (y - previous.y) * ratio });
  }

  function zoomCenter(factor) {
    const { width, height } = canvas.current.getBoundingClientRect();
    zoomBy(factor, width / 2, height / 2);
  }

  function select(id) {
    setSelected(previous => previous === id ? null : id);
  }

  function startGesture(event) {
    if (!event.isPrimary || event.button !== 0) return;
    const id = event.target.closest('[data-node]')?.dataset.node;
    gesture.current = {
      id: event.pointerId, clientX: event.clientX, clientY: event.clientY,
      body: layout.bodies.get(id), origin: camera.current, moved: false,
    };
    canvas.current.setPointerCapture(event.pointerId);
  }

  function moveGesture(event) {
    const active = gesture.current;
    if (active?.id !== event.pointerId) return;
    const dx = event.clientX - active.clientX, dy = event.clientY - active.clientY;
    if (!active.moved) {
      if (Math.hypot(dx, dy) < 4) return;
      active.moved = true;
      active.x = active.body?.x;
      active.y = active.body?.y;
      setDragging(true);
      fitting.current = false;
      if (active.body)
        layout.simulation.alpha(Math.max(.16, layout.simulation.alpha())).alphaTarget(.14).restart();
    }
    if (active.body) {
      active.body.fx = active.x + dx / camera.current.scale;
      active.body.fy = active.y + dy / camera.current.scale;
    } else {
      moveCamera({ ...active.origin, x: active.origin.x + dx, y: active.origin.y + dy });
    }
  }

  function endGesture(event) {
    const active = gesture.current;
    if (active?.id !== event.pointerId) return;
    gesture.current = null;
    setDragging(false);
    if (active.moved && active.body) layout.release(active.body, event.type === 'pointerup');
    if (active.moved) setHovered(null);
    if (!active.moved && event.type === 'pointerup') select(active.body?.id ?? null);
  }

  function reset() {
    const next = forceLayout(model);
    setLayout(next);
    setSelected(null);
    setHovered(null);
    setZone(null);
    fit(next.bodies);
  }

  useLayoutEffect(() => {
    const svg = canvas.current;
    const resize = new ResizeObserver(() => { if (fitting.current) fit(); });
    resize.observe(svg);
    fit();
    function wheel(event) {
      event.preventDefault();
      const { left, top } = svg.getBoundingClientRect();
      const delta = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 100 : 1);
      zoomBy(Math.exp(-delta * .0018), event.clientX - left, event.clientY - top);
    }
    svg.addEventListener('wheel', wheel, { passive: false });
    layout.simulation.on('tick', () => redraw(frame => frame + 1));
    return () => {
      layout.simulation.stop().on('tick', null);
      resize.disconnect();
      svg.removeEventListener('wheel', wheel);
    };
  }, [layout]);

  useEffect(() => { bridge?.postMessage({ type: 'drawn' }); }, []);

  const focus = dragging ? gesture.current?.body?.id : hovered || selected;
  const room = !dragging && layout.bodies.get(focus);
  const hasNodes = model.nodes.size > 0;
  function chooseZone(next) {
    setZone(next);
    setSelected(null);
    setHovered(null);
  }
  return <div className="topology-view" data-checksum={model.checksum}
    onKeyDown={event => { if (event.key === 'Escape') chooseZone(null); }}>
    <header className="topology-toolbar">
      <div className="topology-heading"><h1>空间拓扑图谱</h1><span>{graphCounts(model)}</span></div>
      <div className="topology-controls" aria-label="图谱视图">
        <div className="topology-zoom">
          <button disabled={!hasNodes} type="button" aria-label="缩小" onClick={() => zoomCenter(1 / 1.2)}>−</button>
          <output aria-label="当前缩放比例">{Math.round(viewport.scale * 100)}%</output>
          <button disabled={!hasNodes} type="button" aria-label="放大" onClick={() => zoomCenter(1.2)}>+</button>
        </div>
        <button disabled={!hasNodes} type="button" onClick={() => fit()}>适应窗口</button>
        <button disabled={!hasNodes} type="button" onClick={reset}>重置视图</button>
      </div>
    </header>
    {hasNodes && <div className="topology-filters" role="group" aria-label="功能分区">
      <button type="button" aria-pressed={zone == null} onClick={() => chooseZone(null)}>全部</button>
      {Object.entries(zones).map(([name, color]) => model.groups.has(name) &&
        <button key={name} type="button" aria-pressed={zone === name}
          onClick={() => chooseZone(zone === name ? null : name)}>
          <span className="topology-swatch" style={{ background: color }} />{name}
        </button>)}
      {model.edges.some(edge => edge.group === '分隔与禁直连') &&
        <span className="topology-relation-key"><span className="topology-constraint" />分隔与禁直连</span>}
    </div>}
    <main className="topology-workspace network-paper">
      <svg ref={canvas} className="topology-canvas" data-dragging={dragging}
        role="group" aria-label="空间关系图" onPointerDown={startGesture} onPointerMove={moveGesture}
        onPointerUp={endGesture} onPointerCancel={endGesture} onLostPointerCapture={endGesture}>
        <GraphScene model={model} bodies={layout.bodies} zoom={viewport.scale} selected={selected}
          focus={focus} zone={zone} onSelect={select} onFocus={setHovered}
          transform={`translate(${viewport.x} ${viewport.y}) scale(${viewport.scale})`} />
      </svg>
      {!hasNodes && <p className="topology-empty" role="status">{emptyGraphText(model)}</p>}
      {room && <div className="topology-room" role="tooltip" style={{
        '--point-x': `${viewport.x + room.x * viewport.scale}px`,
        '--point-y': `${viewport.y + room.y * viewport.scale}px`,
      }}>
        <strong><span className="topology-swatch" style={{ background: zones[room.zone] }} />{room.label}</strong>
        <span>{room.zone} · {room.id}</span>
        <span>{[
          room.area != null && `目标净面积 ${room.area} m²`,
          room.width != null && `计划净宽 ${room.width} m`,
          `${model.adjacent.get(room.id).size - Number(model.adjacent.get(room.id).has(room.id))} 个直接关联空间`,
        ].filter(Boolean).join(' · ')}</span>
      </div>}
    </main>
  </div>;
}

const root = createRoot(document.getElementById('topology'));
let loadCount = 0;
function receive({ data }) {
  try {
    root.render(<GraphView key={++loadCount} model={graphModel(data.graph)} />);
  } catch (error) {
    root.render(<p className="topology-empty" role="alert">无法显示图谱 · {error.message}</p>);
    bridge?.postMessage({ type: 'error', message: error.message });
  }
}
bridge?.addEventListener('message', receive);
window.addEventListener('pagehide', () => {
  bridge?.removeEventListener('message', receive);
  root.unmount();
}, { once: true });
bridge?.postMessage({ type: 'ready' });
