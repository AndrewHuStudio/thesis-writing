"""Run a controlled four-arm Topology pilot from one formal brief."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.model import ApiyiModel
from core.observability import settings
from core.store import Store
from core.tools import ToolError, object_schema
from experiments.phase09_topology import archive, copy_database, digest, read
import mediplan as app
from tools.design_brief import BRIEF_KEY
from tools.spatial_topology import TOPOLOGY_KEY
from tools.topology_gcn import FROZEN_RUN, MODELS, TOOL_NAME, predict_access_tool, prediction_receipt


ARMS = ('no-model', *MODELS)
BUDGET = 6
STEPS = 36
SCOPE = {'operation': 'design', 'brief_revision': 1}
GOAL = ('合成门诊任务。请交付正式任务书第1版的初次概念拓扑。委托 Topology 先使用本次提供的盲化候选工具读取一次'
        '任务书第1版的实例对建议，包括允许为空的对照，然后按正式房间表、关系与实际流线选择采纳或舍弃。'
        '明确入口通过公共走廊、候诊到诊室的路径，落实已确认的直通与禁止直通，保留所有房间的数量。'
        '先聚焦概念发布，交付证据与仍待核项。无需外部检索、用户追加确认或几何生成。')
SPACES = (
    ('entry', '入口', 'public', 'entrance', 'open_space', 'Z02', 1, 10),
    ('corridor', '公共走廊', 'public', 'corridor', 'unknown', 'Z02', 1, 30),
    ('wait', '候诊区', 'public', 'hall', 'open_space', 'Z02', 1, 24),
    ('exam', '普通诊室', 'clinical', 'consultation', 'room', 'Z02', 2, 18),
    ('second_exam', '复诊室', 'clinical', 'consultation', 'room', 'Z02', 1, 18),
)


def confirmed(value):
    return {'value': value, 'status': 'user_confirmed', 'basis': '合成项目任务书'}


def input_brief():
    positive = (('entry', 'corridor'), ('corridor', 'wait'), ('wait', 'exam'), ('wait', 'second_exam'))
    forbidden = (('entry', 'exam'), ('corridor', 'exam'), ('entry', 'second_exam'))
    return {'summary': '合成门诊入口、候诊与诊室任务书', 'project_revision': None, 'open_questions': [],
            'site': {'site_m2': confirmed(600), 'buildable_footprint_m2': confirmed(250),
                     'target_gross_floor_m2': confirmed(200)},
            'groups': [{'id': 'public', 'name': '公共组'}, {'id': 'clinical', 'name': '诊疗组'}],
            'rooms': [{'id': key, 'name': label, 'group_id': group, 'count': confirmed(count),
                       'unit_net_m2': confirmed(area)} for key, label, group, _, _, _, count, area in SPACES],
            'requirements': [],
            'relationships': [{'from_id': a, 'to_id': b, 'relation': kind, 'status': 'user_confirmed', 'basis': '合成项目确认'}
                              for kind, pairs in (('direct_access', positive), ('separate', forbidden)) for a, b in pairs]}


def prepare(folder):
    folder.mkdir(parents=True)
    db = folder / 'baseline.sqlite3'
    store = Store(db)
    args = {'brief_revision': 1, 'budget': BUDGET,
            'room_semantics': [{'room_id': key, 'semantics': {'type': kind, 'level': level, 'known': 'confirmed',
                                                            'scope': 'outpatient', 'functional_zone': zone}}
                               for key, _, _, kind, level, zone, _, _ in SPACES]}
    store.seed({BRIEF_KEY: input_brief()})
    receipts = {name: prediction_receipt(args | {'model': name}, store, frozen_run=FROZEN_RUN) for name in MODELS}
    fingerprint, = {row['input_sha256'] for row in receipts.values()}
    assert all(len(row['raw_candidates']) == row['budget'] == BUDGET for row in receipts.values())
    assert all(row['artifact'] == {'key': BRIEF_KEY, 'revision': 1} and row['topology_base_revision'] == 0
               for row in receipts.values())
    receipts['no-model'] = {'model': 'no-model', 'input_sha256': fingerprint, 'budget': BUDGET,
                            'raw_candidates': [], 'candidates': [], 'blocked_candidates': []}
    archive(folder / 'predictions.json', receipts)
    archive(folder / 'protocol.json', {'input': args, 'input_sha256': fingerprint, 'arms': ARMS, 'budget': BUDGET,
            'task_steps': STEPS, 'goal': GOAL, 'scope': SCOPE, 'language_model': ApiyiModel.from_env(settings()).name,
            'language_seed': None, 'baseline_sha256': digest(db), 'predictions_sha256': digest(folder / 'predictions.json'),
            'freeze_sha256': digest(FROZEN_RUN / 'freeze.json'), 'runner_sha256': digest(Path(__file__))})
    print({arm: (len(row['raw_candidates']), len(row['candidates']), len(row['blocked_candidates']))
           for arm, row in receipts.items()}, flush=True)


def controlled_tool(store, packet):
    def run(args):
        brief, _, stale = store.describe([BRIEF_KEY])[BRIEF_KEY]
        if stale or brief != args['brief_revision'] or brief != 1:
            raise ToolError('stale_artifact', 'The controlled input is formal brief revision 1')
        edges = [{key: row[key] for key in ('from_id', 'to_id', 'relation')} for row in packet['candidates']]
        return {'artifact': {'key': BRIEF_KEY, 'revision': 1}, 'budget': packet['budget'], 'candidates': edges,
                'review_scope': 'Advisory direct access; assess against the brief before using any edge.'}

    return replace(predict_access_tool(store),
                   description='Read the blinded advisory direct-access packet for formal brief revision 1. '
                               'The packet may be empty. Read it once before your initial concept publication.',
                   parameters=object_schema(brief_revision={'const': 1}), run=run)


def run_arm(folder, arm):
    protocol = read(folder / 'protocol.json')
    for path, key in ((folder / 'baseline.sqlite3', 'baseline_sha256'),
                      (folder / 'predictions.json', 'predictions_sha256'), (Path(__file__), 'runner_sha256')):
        if digest(path) != protocol[key]:
            raise ValueError(f'Controlled input changed: {path.name}')
    packet = read(folder / 'predictions.json')[arm]
    if packet['input_sha256'] != protocol['input_sha256'] or packet['budget'] != protocol['budget']:
        raise ValueError('Candidate packet does not match the fixed input or budget')
    model = ApiyiModel.from_env(settings())
    if model.name != protocol['language_model']:
        raise ValueError('The language model differs from the other arms')
    target = folder / arm
    target.mkdir()
    db = target / 'project.sqlite3'
    copy_database(folder / 'baseline.sqlite3', db)
    store = Store(db)
    config = app.graph_config(str(uuid4()))
    events = []
    with (SqliteSaver.from_conn_string(str(db)) as saver, tracing_context(enabled=False),
          patch.object(app, 'predict_access_tool', lambda target_store: controlled_tool(target_store, packet)),
          (target / 'events.jsonl').open('x', encoding='utf-8') as log):
        graph = app.mediplan(model, store, checkpointer=saver)
        for namespace, event in graph.stream({'goal': protocol['goal'], 'task_type': 'topology',
                                               'task_scope': protocol['scope'], 'task_budget': protocol['task_steps']},
                                             config, stream_mode='custom', subgraphs=True, durability='sync', version='v1'):
            event = event | {'namespace': list(namespace)}
            events.append(event)
            log.write(json.dumps(event, ensure_ascii=False, default=str) + '\n')
            log.flush()
        state = graph.get_state(config).values
    revision, topology, stale = store.describe([TOPOLOGY_KEY])[TOPOLOGY_KEY]
    calls = [(i, row['receipt']) for i, row in enumerate(events) if row['kind'] == 'tool_result']
    predicts = [i for i, row in calls if row['tool'] == TOOL_NAME and row['ok']]
    publishes = [i for i, row in calls if row['tool'] == 'publish_spatial_topology' and row['ok']]
    result = {'arm': arm, 'task_id': config['configurable']['thread_id'], 'state': state['status'],
              'completion': state.get('completion_result'), 'summary': state['result'],
              'prediction_before_initial_publication': len(predicts) == 1 and bool(publishes) and predicts[0] < publishes[0],
              'version': revision, 'stale': stale, 'final_topology': topology,
              'events_sha256': digest(target / 'events.jsonl')}
    archive(target / 'result.json', result)
    print(arm, state['status'], revision, result['prediction_before_initial_publication'], flush=True)
    if state['status'] != 'completed' or not result['prediction_before_initial_publication'] or stale:
        raise SystemExit('This arm did not meet the pilot acceptance conditions; evidence retained')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('arm', choices=('prepare', *ARMS))
    cli.add_argument('output', type=Path)
    args = cli.parse_args()
    folder = args.output.resolve()
    prepare(folder) if args.arm == 'prepare' else run_arm(folder, args.arm)


if __name__ == '__main__':
    main()
