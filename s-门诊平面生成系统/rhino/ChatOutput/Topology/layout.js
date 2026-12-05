import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from 'd3-force';
import { zones } from './model';

const nodeRadii = { room: 6, entry: 9, circulation: 12 };
const goldenAngle = Math.PI * (3 - Math.sqrt(5));

function nodeLabel(label, radius) {
  const characters = Array.from(label);
  const width = character => /[\x00-\x7f]/.test(character) ? 7 : 14;
  const lines = [];
  let line = '', lineWidth = 0, widest = 0;
  for (const character of characters) {
    if (lineWidth + width(character) > 112) {
      lines.push(line);
      widest = Math.max(widest, lineWidth);
      line = '';
      lineWidth = 0;
    }
    line += character;
    lineWidth += width(character);
  }
  lines.push(line);
  return { lines, halfWidth: Math.max(radius + 5, widest / 2, lineWidth / 2), bottom: radius + 4 + lines.length * 16 };
}

export function graphBounds(bodies, compact = false) {
  if (!bodies.size) return { x: -1, y: -1, width: 2, height: 2 };
  let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
  for (const body of bodies.values()) {
    const labelled = !compact || body.level !== 'room';
    const width = labelled ? Math.max(body.radius + 5, body.halfWidth * (compact ? 1.3 : 1)) : body.radius + 5;
    left = Math.min(left, body.x - width);
    right = Math.max(right, body.x + width);
    top = Math.min(top, body.y - body.radius - 5);
    bottom = Math.max(bottom, body.y + (labelled ? body.bottom + (compact ? 12 : 0) : body.radius + 5));
  }
  return { x: left, y: top, width: right - left, height: bottom - top };
}

export function forceLayout(model) {
  const activeZones = Object.keys(zones).filter(zone => model.groups.has(zone));
  const spread = activeZones.length > 1 ? 31 * Math.sqrt(model.nodes.size) : 0;
  const bodies = new Map();
  activeZones.forEach((zone, zoneIndex) => {
    const angle = (zoneIndex / activeZones.length - .25) * 2 * Math.PI;
    const groupX = 1.85 * Math.cos(angle) * spread;
    const groupY = .72 * Math.sin(angle) * spread;
    model.groups.get(zone).forEach((room, index) => {
      const radius = nodeRadii[room.level];
      const label = nodeLabel(room.label, radius);
      const offset = 27 * Math.sqrt(index);
      const anchor = room.level === 'circulation' ? .48 : 1;
      bodies.set(room.id, { ...room, ...label, radius, groupX: groupX * anchor, groupY: groupY * anchor,
        x: groupX * anchor + Math.cos(goldenAngle * index) * offset,
        y: groupY * anchor + Math.sin(goldenAngle * index) * offset });
    });
  });
  const distances = new Map();
  for (const edge of model.edges) {
    if (edge.source === edge.target || edge.group === '分隔与禁直连') continue;
    const key = JSON.stringify([edge.source, edge.target]);
    distances.set(key, { source: edge.source, target: edge.target });
  }
  const placements = new Map();
  const simulation = forceSimulation([...bodies.values()]).stop().velocityDecay(.45)
    .force('repel', forceManyBody().strength(node => -210 - node.radius * 13).distanceMax(420))
    .force('relate', forceLink([...distances.values()]).id(node => node.id)
      .distance(edge => edge.source.zone === edge.target.zone ? 85 : 160)
      .strength(edge => edge.source.zone === edge.target.zone ? .23 : .075))
    .force('zoneX', forceX(node => node.groupX).strength(.08))
    .force('zoneY', forceY(node => node.groupY).strength(.08))
    .force('separate', forceCollide(node => Math.max(34, Math.hypot(node.halfWidth, node.bottom) * .87))
      .strength(.92).iterations(2))
    .force('placement', alpha => {
      for (const [node, point] of placements) {
        node.vx += (point.x - node.x) * .34 * alpha;
        node.vy += (point.y - node.y) * .34 * alpha;
      }
    });
  simulation.tick(240);
  simulation.alphaDecay(.065);
  function release(body, keepPosition) {
    if (keepPosition) placements.set(body, { x: body.fx, y: body.fy });
    body.fx = body.fy = null;
    simulation.alphaTarget(0);
  }
  return { bodies, simulation, release };
}
