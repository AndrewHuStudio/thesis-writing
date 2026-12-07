"""Run the four real-model 09 Topology arms on isolated copies of one project."""

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from unittest.mock import patch
from uuid import uuid4

APP = Path(__file__).resolve().parents[1]
REPO = APP.parent
sys.path.insert(0, str(APP))

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.budget import TaskBudget
from core.model import ApiyiModel
from core.observability import settings
from core.store import Store
from core.tools import ToolError
import mediplan as application
from tools import topology_gcn


CASE = APP / 'workspace/acceptance/topology-02-20261207/topology.sqlite3'
RESEARCH = REPO / 'm-GCN模型'
INDEPENDENT = RESEARCH / 'experiments/phase09-independent'
PROTOCOL = RESEARCH / 'experiments/09Topology四组应用协议.md'
BASE = APP / 'workspace/acceptance/phase09-topology'
ARMS = ('no-model', 'Frequency', 'MLP', 'GCN')
KEYS = ('design_brief', 'spatial_topology')
STEPS = 40
SCOPE = {'operation': 'revise', 'brief_revision': 1}
GOAL = ('在同一份合成门诊任务书和现行正式拓扑第1版上，委派 Topology 修订诊疗单元的尽端组织。'
        '科内候诊是每间普通诊室唯一的直接通行入口，诊室不可串通或承担过路。保留候诊和诊室的直接通行、'
        '既有其余通行及门斗经公共走廊和候诊到达诊室的路径。以结构化 separate 表达公共走廊、挂号室和门斗'
        '分别禁止直通普通诊室。在发布前调用 predict_topology_access 读取候选，最多审查7条，列表为空时'
        '继续依据任务书和专业判断。说明建议是否已经满足、应排除或证据不足。保留房间、实例及任务书版本，'
        '用正式发布工具发布一次修订并回读 relations 和 connectivity。交代所依据的证据及后续仍需校验的事项。'
        '无需联网检索，也无需生成任何几何。')


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def archive(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write('\n')


def read(path):
    return json.loads(path.read_bytes())


def copy_database(source, destination):
    if destination.exists():
        raise FileExistsError(destination)
    with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as original, sqlite3.connect(destination) as copy:
        original.backup(copy)


def pair(a, b):
    return tuple(sorted((a, b)))


def concept_edges(topology, kind):
    return {pair(row['from_id'], row['to_id']) for row in topology['relations'] if row['kind'] == kind}


def count_candidates(candidates, lookup, positive, forbidden):
    edges = [pair(lookup[c['from_id']], lookup[c['to_id']]) for c in candidates]
    return {'total': len(edges), 'reference_access': sum(edge in positive for edge in edges),
            'prohibited': sum(edge in forbidden for edge in edges),
            'unreviewed': sum(edge not in positive | forbidden for edge in edges)}


def prepare(output):
    independent = INDEPENDENT / 'analysis/summary.json'
    predictions = INDEPENDENT / 'prediction/prediction-manifest.json'
    frozen = INDEPENDENT / 'frozen'
    checksum = read(INDEPENDENT / 'analysis/files.json')['summary.json']
    if (digest(independent) != checksum or read(independent)['manifest'] != read(predictions)
            or read(predictions)['evaluation_freeze_sha256'] != digest(frozen / 'evaluation-freeze.json')):
        raise ValueError('The 09 independent evaluation archive must be complete and verified')
    output.mkdir(parents=True)
    original = output / 'baseline.sqlite3'
    copy_database(CASE, original)
    state = Store(original).describe(KEYS)
    brief_rev, brief, brief_stale = state['design_brief']
    topo_rev, topology, topo_stale = state['spatial_topology']
    if (brief_rev, topo_rev, brief_stale, topo_stale, len(topology['instances'])) != (1, 1, False, False, 7):
        raise ValueError('Expected the archived seven-instance topology and brief at revision 1')
    request = {'taxonomy_version': topology['taxonomy_version'], 'spaces': topology['instances']}
    completed = subprocess.run([str(REPO / '.venv/gcn-win/Scripts/python.exe'), '-B', '-X', 'utf8', '-m',
                                'evaluation.phase09_topology_scores', str(frozen / '20261207')],
                               input=json.dumps(request), capture_output=True, encoding='utf-8',
                               cwd=RESEARCH, timeout=60, check=True)
    scores = json.loads(completed.stdout)
    scores['no-model'] = {'candidates': [], 'budget': 7, 'nodes': 7, 'scored_pairs': 0}
    lookup = {row['id']: row['node_id'] for row in topology['instances']}
    positive = concept_edges(topology, 'access')
    required_separations = {pair('consultation', node) for node in ('public_corridor', 'registration', 'vestibule')}
    forbidden = required_separations | {('consultation', 'consultation')}
    if len(positive) != 4 or positive & forbidden:
        raise ValueError('Unexpected reference direct-access relationships')
    for arm in ARMS:
        row = scores[arm]
        raw = row['candidates']
        if row['budget'] != 7 or len(raw) != (0 if arm == 'no-model' else 7):
            raise ValueError(f'{arm}: unexpected candidate budget')
        shown, blocked = topology_gcn.screen_separation(raw, topology, brief)
        row.update(candidate_audit={'raw': count_candidates(raw, lookup, positive, forbidden),
                                   'after_screen': count_candidates(shown, lookup, positive, forbidden),
                                   'blocked': count_candidates(blocked, lookup, positive, forbidden)},
                   screened_candidates=shown, blocked_candidates=blocked)
    archive(output / 'model-receipts.json', scores)
    archive(output / 'protocol.json', {'protocol_sha256': digest(PROTOCOL), 'script_sha256': digest(Path(__file__)),
            'scorer_sha256': digest(RESEARCH / 'evaluation/phase09_topology_scores.py'),
            'independent_summary_sha256': checksum, 'baseline_sha256': digest(original),
            'score_receipts_sha256': digest(output / 'model-receipts.json'), 'agent_model': ApiyiModel.from_env(settings()).name,
            'goal': GOAL, 'scope': SCOPE, 'step_budget': STEPS, 'candidate_budget': 7, 'study_arms': ARMS,
            'initial_state': dict(state), 'reference_access': sorted(positive),
            'forbidden_access': sorted(forbidden), 'required_separations': sorted(required_separations)})


def review(protocol, events, before, after):
    before_topology = before['spatial_topology'][1]
    revision, topo, stale = after['spatial_topology']
    positive, forbidden, required = (set(map(tuple, protocol[key])) for key in
                                     ('reference_access', 'forbidden_access', 'required_separations'))
    access, separate = concept_edges(topo, 'access'), concept_edges(topo, 'separate')
    receipts = [(i, event['receipt']) for i, event in enumerate(events) if event.get('kind') == 'tool_result']
    candidate = [i for i, item in receipts if item['tool'] == topology_gcn.TOOL_NAME and item['ok']]
    publications = [i for i, item in receipts if item['tool'] == 'publish_spatial_topology' and item['ok']]
    readbacks = [i for i, item in receipts if item['tool'] == 'read_artifact' and item['ok']]
    connectivity = topo['connectivity']
    return {'revision': revision, 'stale': stale, 'confirmed_brief_preserved': before['design_brief'] == after['design_brief'],
            'same_instances': before_topology['instances'] == topo['instances'],
            'all_reference_access_preserved': positive <= access, 'new_access': sorted(access - positive),
            'prohibited_access': sorted(access & forbidden), 'initial_required_separations': len(
                required & concept_edges(before_topology, 'separate')), 'required_separations': len(required & separate),
            'missing_explicit_separations': sorted(required - separate),
            'entry_via_preserved': any(row['kind'] == 'via' and row['from_id'] == 'vestibule'
                                       and row['to_id'] == 'consultation' and row['via_ids'] == ['public_corridor', 'waiting']
                                       for row in topo['relations']), 'connectivity': connectivity,
            'delegated_to_topology': any(e.get('kind') == 'delegated' and e.get('specialist') == 'topology' for e in events),
            'valid_candidate_reads': len(candidate), 'successful_publications': len(publications),
            'used_candidate_tool_before_publish': bool(candidate and publications and candidate[0] < publications[0]),
            'artifact_reads_after_publication': sum(i > publications[-1] for i in readbacks) if publications else 0}


def run_arm(output, arm):
    protocol = read(output / 'protocol.json')
    for name, fingerprint in (('baseline.sqlite3', 'baseline_sha256'), ('model-receipts.json', 'score_receipts_sha256')):
        if digest(output / name) != protocol[fingerprint]:
            raise ValueError(f'Frozen study input changed: {name}')
    if digest(PROTOCOL) != protocol['protocol_sha256'] or digest(Path(__file__)) != protocol['script_sha256']:
        raise ValueError('The application study implementation or protocol changed')
    model = ApiyiModel.from_env(settings())
    if model.name != protocol['agent_model']:
        raise ValueError('Use the same language model for all study arms')
    row = read(output / 'model-receipts.json')[arm]
    original_tool = topology_gcn.predict_access_tool

    def blinded_tool(store):
        real = original_tool(store)

        def tool_call(args):
            if args['revision'] != 1 or args.get('offset', 0) != 0:
                raise ToolError('outside_study_budget', 'Read the complete list once against baseline revision 1.')
            receipt = real.run(args)
            fields = ('from_id', 'to_id', 'relation')
            return {'artifact': receipt['artifact'], 'brief_revision': receipt['brief_revision'],
                    'budget': receipt['budget'], 'candidates': [{key: edge[key] for key in fields}
                                                               for edge in receipt['candidates']],
                    'candidate_count': receipt['candidate_count'], 'review_scope': receipt['review_scope']}

        return replace(real, run=tool_call, description='Read advisory direct-access candidates for baseline revision 1. '
                       'The list may be empty. Verify against the brief and professional evidence before changing design.')

    target = output / arm
    target.mkdir()
    db = target / 'project.sqlite3'
    copy_database(output / 'baseline.sqlite3', db)
    store = Store(db)
    before = store.describe(KEYS)
    config = application.graph_config(str(uuid4()))
    events = []
    with (SqliteSaver.from_conn_string(str(db)) as saver, tracing_context(enabled=False),
          patch.object(application, 'predict_access_tool', blinded_tool),
          patch.object(topology_gcn, 'score_instances', lambda topology: row | {'candidates': row['candidates']}),
          (target / 'events.jsonl').open('x', encoding='utf-8') as log):
        graph = application.mediplan(model, store, checkpointer=saver)
        graph_input = {'goal': protocol['goal'], 'task_type': 'topology', 'task_scope': protocol['scope'],
                       'task_budget': protocol['step_budget']}
        for namespace, event in graph.stream(graph_input, config, stream_mode='custom',
                                             subgraphs=True, durability='sync', version='v1'):
            event = dict(event, namespace=list(namespace))
            events.append(event)
            log.write(json.dumps(event, ensure_ascii=False, default=str) + '\n')
            log.flush()
        state = graph.get_state(config).values
    after = store.describe(KEYS)
    archive(target / 'result.json', {'arm': arm, 'language_model': model.name, 'task_id': config['configurable']['thread_id'],
            'status': state.get('status'), 'result': state.get('result'), 'stop_reason': state.get('stop_reason'),
            'completion': state.get('completion_result'), 'budget': TaskBudget(store).inspect(state),
            'candidate_audit': row['candidate_audit'], 'output_audit': review(protocol, events, before, after),
            'final_topology': after['spatial_topology'][1], 'events_sha256': digest(target / 'events.jsonl')})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('arm', choices=('prepare', *ARMS))
    parser.add_argument('--output', default=BASE, type=Path)
    args = parser.parse_args()
    if args.arm == 'prepare':
        prepare(args.output.resolve())
    else:
        run_arm(args.output.resolve(), args.arm)


if __name__ == '__main__':
    main()
