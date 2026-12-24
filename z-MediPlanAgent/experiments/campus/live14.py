"""14 · One new anonymous commission. No model access outside the metered live entry."""
from pathlib import Path
import os, sys, ssl, http.client, json, datetime, threading, sqlite3, re
from contextlib import closing, redirect_stdout, redirect_stderr
from hashlib import sha256
from unittest.mock import patch

W = Path(__file__).resolve().parents[2] / 'workspace/acceptance/14-1224'
R = W / 'run'
DB = R / 'project.sqlite3'
MODEL = "deepseek-v4.1-flash-1214/bd3"
ENDPOINT = "https://tokease.cn/v1"
CAP = 2_000_000_000
GOAL = (
    "依本次匿名中型医院门诊委托从空房表独立设计。请让 Analyst 按场地、功能和规模自主提出本层房表，"
    "在同一高峰小时说明独立到诊、仅检查人数、分科首接与额外复诊、诊室生产率及利用率。模拟研究假设自动采用，注明待核实项。"
    "委托 Topology 读取本版 Frequency 和建筑组织类型，按实际分工比较备选、提出整层公共结构、组团及科内联系。"
    "让 Layout 依发布的图谱试排，检查公共入口、功能配对与空间分配。按真实失败回执修正，首次发布不填 feedback。"
    "Lead 只从当前工具验证的候选中选案，说明风险，完成正式交付。无需人为增加候选。每次调用一个工具。"
    "工作上限 68 步。遇到工具拒绝根据具体原因有效改动，同样错误连续三次没有进展时向上游明确说明阻塞，避免空转。"
)
os.environ.update(
    MEDIPLAN_BUILDING_EXPERIMENT="brief09", MEDIPLAN_HANDOFF_EXPERIMENT="decisions13",
    MEDIPLAN_ACCESS_MODEL="Frequency", MEDIPLAN_ROOM_TARGETS="programme-area/1",
    LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false", MEDIPLAN_SCALE_RUN="authorized",
)
permit = threading.local()
live = False


def protect(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo', 'http.client.connect', 'urllib.Request'):
        if not (live and getattr(permit,'active',False)):
            raise PermissionError("network disabled")
        if event in ("http.client.connect","socket.getaddrinfo"):
            host, port = args[1:3] if event == 'http.client.connect' else args[:2]
            if host != 'tokease.cn' or port != 443:
                raise PermissionError("unauthorized route")
    if event == "sqlite3.connect" and str(args[0]) != ":memory:" and "14-1224" not in str(args[0]):
        raise PermissionError("non-project store")
    if event == 'open' and isinstance(args[0],str):
        parts = Path(args[0]).parts
        if ('acceptance' in parts and '14-1224' not in parts) or '平面生成' in parts or '13-1224' in parts:
            raise PermissionError('historical results disabled')


sys.addaudithook(protect)
import mediplan
from core.model import ApiyiModel, ModelError, streamed_message, verified_message, encode
from core.context import CONTEXT_LIMIT
from agents.scale_design import safe_payload, target, RestrictedTransport
from agents import brief_design
from tools.group_brief import ALL, PROJECT, BRIEF
from core import runtime
from core.task import intake

def read(p):
    return json.loads(p.read_bytes())

def save(p,x):
    with p.open('x', encoding='utf8') as f:
        f.write(encode(x))

def digest(p):
    return sha256(p.read_bytes()).hexdigest()

def canonical(p):
    return sha256(json.dumps(p,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

case = read(W/'commission.json')['project']
source = canonical(case)
status_original = brief_design.status

def now():
    return str(datetime.datetime.now())


def log(msg):
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(now() + " " + msg + "\n\n")


def record(file, **data):
    with (R / file).open("a", encoding="utf8") as f:
        f.write(encode(dict(at=now(), **data)) + "\n")
        f.flush()
        os.fsync(f.fileno())


def require(ok, reason):
    if not ok:
        raise ModelError(reason, retryable=False)


def quote(n, limit):
    return (n + 1024) * 700 + limit * 2800


def account(u):
    require(isinstance(u, dict), "usage_missing")
    i, o, total = (u.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
    require(all(type(v) == int and v > 0 for v in (i, o, total)) and total >= i + o, "usage_unknown")
    reasoning = (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
    require(type(reasoning) == int and reasoning >= 0, "reasoning_unknown")
    bill = max(total - i, o, reasoning)
    return dict(input=i, output=o, total=total, reasoning=reasoning), i * 700 + bill * 2800


def validate(m, raw):
    require(
        m.base_url == ENDPOINT and m.name == MODEL and m.custom_config and target(m) == "tokease.cn",
        "route",
    )
    require(len(raw) <= CONTEXT_LIMIT and 1 <= m.max_output_tokens <= 9000, "context_limit")
    require(
        m.key.encode() not in raw
        and not re.search(
            r"(?i)https?://|[a-z]:\\\\|bearer\s|sk-[a-z0-9_-]{9}|[\w.\-]+@[\w.-]+\.\w+|原始图像|身份证号|病历号|(?<!\d)1[3-9]\d{9}(?!\d)|\.py\b|def \w+\(|[市县区省][\u4e00-\u9fa5]{0,8}医院|[\u4e00-\u9fa5]+大学附属|<script|data:image|\.env\b|\.sqlite|用户姓名|真实姓名|annotation\.json|polygon_px|thesis-writing",
            raw.decode(),
        ),
        "scope",
    )


def allow(used, count, cost):
    require(count < 68, "attempt_limit")
    require(used + cost < CAP, "projected_threshold")



def project_status(store, state):
    obs = status_original(store, state)
    if 'proposal' in obs:
        p, b = (store.describe(ALL)[key] for key in (PROJECT, BRIEF))
        require(p[0]==1 and not p[2] and p[1]==case and b[0]>0 and not b[2], 'source_version')
        require(b[1]['sources']=={PROJECT:1} and obs['revisions'][BRIEF]==b[0]
                and obs['revisions'][PROJECT]==1,'proposal_version')
        value = obs['proposal']
        require(value==b[1]['proposed'] and value['source']==canonical(p[1])==source,'source_unknown')
        obs=obs|dict(proposal={k:v for k,v in value.items() if k!='source'})
    require(source not in encode(obs),'source_leak')
    return obs


def strict(m,messages,tools):
    safe_payload(messages,tools)
    body=m.request_body(messages,tools)
    raw=encode(body).encode()
    validate(m,raw)
    require(not m.max_input_tokens or len(raw)+1024<=m.max_input_tokens,'input_limit')
    require(body['model']==MODEL and body['max_tokens']==9000 and body['thinking']=={'type':'disabled'}
            and body['stream_options']=={'include_usage':True},'body_limit')
    require(source not in raw.decode() and not any(t in raw.decode() for t in
        ('"boxes":','"columns":','13-1224','workspace/acceptance','offline-mass','手机报告.html')),'private_source')
    for msg in messages:
        require(type(msg.get('content','')) in (str,type(None)),'nontext')
        require(not set(msg)&{'reasoning_content','reasoning','images','audio'},'private_field')
    require(not re.search(r"(?i)(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)|"
                         r"(?<!\d)\d{17}[0-9x](?!\d)|BEGIN [A-Z ]*PRIVATE KEY|家庭住址|联系人电话",
                         raw.decode()),'private_data')
    return raw


def revisions():
    with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)) as c:
        return dict(c.execute('select key,max(revision) from artifact_revisions group by key'))


class Meter:
    def __init__(self):
        self.used=0
        self.lock=threading.Lock()
        self.seen=set()
        self.stopped=False

    def execute(self,m,messages,tools,publish):
        require(self.lock.acquire(False),'concurrent')
        try:
            require(live and not self.stopped,'dispatch_blocked')
            raw=strict(m,messages,tools)
            sig=sha256(raw).hexdigest()
            require(sig not in self.seen,'duplicate_request')
            hold=quote(len(raw),m.max_output_tokens)
            allow(self.used,len(self.seen),hold)
            n=len(self.seen)+1
            state=revisions()
            record('meter.jsonl',stage='reserved',n=n,model=MODEL,host='tokease.cn',digest=sig,
                   versions=state,bytes=len(raw),pre_nano=hold,prior_nano=self.used,
                   tools=[t['function']['name'] for t in tools],privacy='checked',messages=len(messages))
            self.seen.add(sig)
            answer=once(m,raw,publish)
            usage,actual=account(answer.get('usage'))
            self.used+=actual
            record('meter.jsonl',stage='usage',n=n,usage=usage,estimate_nano=actual,total_nano=self.used)
            require(self.used<CAP,'usage_threshold')
            actions=[dict(call_id=t['id'],name=t['function']['name'],arguments=t['function']['arguments'])
                     for t in answer.get('tool_calls',[])]
            record('decisions.jsonl',n=n,actions=actions,versions=state)
            log(f"请求 {n}，动作 {', '.join(x['name'] for x in actions) or '文本'}，输入 {usage['input']}，输出 {usage['output']}，累计预估 {self.used/1e9:.7f} 元。")
            return answer
        except Exception as exc:
            self.stopped=True
            reason=str(exc) if isinstance(exc,ModelError) and re.fullmatch('[a-z_0-9]+',str(exc)) else type(exc).__name__
            record('meter.jsonl',stage='stop',n=len(self.seen),reason=reason,known_nano=self.used)
            log('停止请求，原因 '+reason+'。不重发。费用不明部分未计入已知估算。')
            raise ModelError(reason,retryable=False) from None
        finally:
            self.lock.release()

meter=Meter()

class Paid(ApiyiModel):
    def complete(self,messages,tools,publish):
        return meter.execute(self,messages,tools,publish)

class Sink:
    def __init__(self):
        self.buf=''
    def flush(self):
        pass
    def write(self,value):
        self.buf+=value
        while '\n' in self.buf:
            line,self.buf=self.buf.split('\n',1)
            if not line.startswith('{'):continue
            try:e=json.loads(line)
            except ValueError:continue
            if e.get('kind') not in ('task_started','model_request','model_finished','tool_started','tool_result',
                   'completion_checked','delegated','model_failed','step_budget_exhausted'):continue
            data={k:e[k]for k in ('kind','task_id','model','agent','tool','specialist','verified','attempt','budget','call_id')if k in e}
            if e['kind']=='tool_result':
                rc=e['receipt']
                data['receipt']=rc
                payload=rc.get('data') or {}
                code=(rc.get('error')or {}).get('code','')
                rev=payload.get('revision','') if isinstance(payload,dict)else ''
                log(f"工具 {e.get('agent')} / {rc.get('tool')}，成功 {rc.get('ok')}，{code} {rev}。")
            record('events.jsonl',n=len(meter.seen),**data)
        return len(value)


def once(m, raw, publish):
    conn = http.client.HTTPSConnection("tokease.cn", 443, timeout=120, context=ssl.create_default_context())
    try:
        permit.active = True
        conn.request(
            "POST",
            "/v1/chat/completions",
            body=raw,
            headers={
                "Authorization": "Bearer " + m.key,
                "Content-Type": "application/json",
                "Connection": "close",
            },
        )
        permit.active = False
        res = conn.getresponse()
        require(res.status == 200, "http_" + str(res.status))
        if res.headers.get_content_type() == "application/json":
            payload = json.loads(res.read(1048577))
            ch = payload["choices"][0]
            return verified_message(ch["message"], ch.get("finish_reason")) | {
                "usage": payload.get("usage")
            }
        require(res.headers.get_content_type() == "text/event-stream", "unknown_response")
        return streamed_message(res, publish)
    finally:
        permit.active = False
        conn.close()



class Captured(Exception):
    pass


def check(db, *, preflight):
    require(digest(W/'commission.json')==read(W/'inputs.json')['commission'],'input_changed')
    require(set(read(W/'commission.json'))=={'project'} and 'rooms' not in case
            and case['commission09']['beds']==300 and case['gross']==[1500,2500]
            and case['commission09']['total_m2']==40000,'project')
    require('74 passed' in (W/'regression/pytest.txt').read_text('utf8'),'regression')
    require(not db.exists() and not live,'db_exists')
    safe_payload([case],[])
    model=Paid.from_agent_config(mediplan.settings())
    strict(model,[dict(role='user',content=GOAL)],[])
    for fn in (lambda:allow(CAP-1,1,1),lambda:allow(0,68,1),lambda:account(None),
               lambda:strict(model,[dict(role='user',content=source)],[]),
               lambda:strict(model,[dict(role='user',content='138'+'0'*8)],[]),
               lambda:strict(model,[dict(role='user',content='x'*CONTEXT_LIMIT)],[])):
        try:fn()
        except ModelError as exc:require(not exc.retryable,'retry')
        else:raise AssertionError('guard')
    require(account(dict(prompt_tokens=100,completion_tokens=20,total_tokens=120))[1]==126000,'usage')
    require(mediplan.main(['--db',str(db),'seed',str(W/'commission.json')])==0,'seed')
    store=mediplan.Store(db)
    rev={key:store.read([key])[key][0]for key in ALL}
    require(mediplan.group_project(store) and list(rev.values())==[1,0,0,0,0,0],'not_empty')
    detail=dict(model=MODEL,endpoint=ENDPOINT,input=model.max_input_tokens,output=model.max_output_tokens,
                commission=digest(W/'commission.json'),new_db=True,seed_versions=rev,cap_nano=CAP)
    if not preflight:return detail
    runtimes=[]
    original=brief_design.Night.graph
    def capture(self,entry,**kw):
        if entry=='lead':runtimes.append(self)
        return original(self,entry,**kw)
    with patch.object(brief_design.Night,'graph',capture):
        mediplan.mediplan(model,store)
    rt,=runtimes
    require(isinstance(rt.model,RestrictedTransport) and isinstance(rt.model.model,Paid),'transport')
    detail['roles']={name:dict(prompt=a.prompt,tools=list(a.tools)) for name,a in rt.agents.items()}
    require(rt.agents['topology'].prompt=='group/decisions13_topology','role')
    analyst=rt.tools['program_ground_floor']
    topo=rt.tools['organize_ground_floor']
    p=topo.parameters['properties']
    require('capacity' in analyst.parameters['required'] and 'feedback' not in topo.parameters['required']
            and 'network' in p['concept']['required'] and 'respond_to' not in p,'schema')
    detail['contracts']={name:canonical(t.parameters) for name,t in rt.tools.items()}
    detail['required']=dict(analyst=analyst.parameters['required'],topology=topo.parameters['required'],
                            concept=p['concept']['required'])
    a=rt.agents['lead']
    task=dict(goal=GOAL,task_type='ground_delivery',task_scope=dict(operation='design'),task_budget=68)
    state=task|intake(rt,a,False,task,{})
    tools=rt.scoped_tools(state,rt.registry(a,True))
    original_prepare=runtime.prepare_turn
    def before(*args,**kw):
        messages,defs,metrics=original_prepare(*args,**kw)
        raw=strict(model,messages,defs)
        names=sorted(t['function']['name'] for t in defs)
        require(names==['delegate','finish'] and [m['role'] for m in messages]==['system','user'],'entry')
        spec=json.loads(messages[0]['content'].split('Current task completion standard: ')[-1])
        view=spec['project_work']
        require(view['revisions']==rev and view['commission']==case['commission09'] and
                not set(view)&{'layout_response','feedback','plan_id','proposal','selection','allocation'},'history')
        detail['initial_keys']=sorted(view)
        detail.update(step_limit=state['task_step_limit'],first_bytes=len(raw),
                      first_quote_nano=quote(len(raw),9000),tools=names)
        raise Captured
    with patch.object(runtime,'prepare_turn',before),patch.object(Paid,'complete',side_effect=AssertionError) as spy:
        try:rt.choose(state,a,tools)
        except Captured:pass
        spy.assert_not_called()
    require(detail['step_limit']==68 and not (rt.task_budget.inspect(state)or{}).get('used'),'steps')
    # Synthetic field-level privacy check only. No model answer or artifact saved.
    from types import SimpleNamespace
    from layout_engine.validation import fingerprint
    require(source==fingerprint(case),'local_digest')
    def projection(tag):
        proposal={'source':tag,'rows':[]}
        fake=SimpleNamespace(describe=lambda keys:{PROJECT:(1,case,False),
             BRIEF:(1,{'sources':{PROJECT:1},'proposed':proposal},False)})
        with patch.dict(globals(),status_original=lambda store,state:{'proposal':proposal,'revisions':{PROJECT:1,BRIEF:1}}):
            return project_status(fake,{})
    require(projection(source)['proposal']=={'rows':[]},'source_projection')
    try:projection('0'*64)
    except ModelError as exc:require(str(exc)=='source_unknown','source')
    else:raise AssertionError('digest')
    detail['privacy']=['verified_source_omitted','fake_rejected','phone_rejected','source_leak_rejected']
    detail['preflight_attempts']=len(meter.seen)
    detail['script']=digest(Path(__file__))
    return detail


def start():
    global live
    proof=read(W/'free/gate.json')
    require(proof['script']==digest(Path(__file__)) and proof['commission']==digest(W/'commission.json')
            and proof['preflight_attempts']==0 and proof['step_limit']==68,'preflight')
    R.mkdir()
    seed=check(DB,preflight=False)
    save(R/'seed.json',seed)
    log('锁定本次唯一新任务，项目库只有匿名委托 r1。按输入字节加 1024、预留 9000 输出计费，实耗按 usage 逐次记录。')
    mediplan.ApiyiModel=Paid
    result='interrupted'
    try:
        with (R/'result.json').open('x',encoding='utf8')as out,redirect_stdout(out),redirect_stderr(Sink()):
            live=True
            result=mediplan.main(['--db',str(DB),'--local-research','--events','start',GOAL,'--task-steps','68'])
    finally:
        live=False
        save(R/'end.json',dict(at=now(),attempts=len(meter.seen),known_nano=meter.used,versions=revisions(),
                               stopped=meter.stopped,result=result))
        log(f'唯一真实任务退出。尝试 {len(meter.seen)} 次，已知用量预估 {meter.used/1e9:.7f} 元，版本 {revisions()}。')
    print('exit',result,len(meter.seen),meter.used,revisions())


if __name__=='__main__':
    with patch.object(brief_design,'status',project_status):
        if sys.argv[1:]==['check']:
            (W/'free').mkdir(exist_ok=True)
            require(not R.exists(),'already_started')
            phase=W/'free'
            db=phase/('probe'+str(len(list(phase.glob('probe*.sqlite3'))))+'.sqlite3')
            result=check(db,preflight=True)
            save(phase/'gate.json',result)
            print(result['roles'],result['first_bytes'],result['step_limit'],result['input'])
            log('免费预检通过。74 项回归通过，真实 CLI 的 Lead 初始投影仅含新委托，四角色合同注册正确。无付费请求。')
        elif sys.argv[1:]==['single-actual-bd3']:
            start()
        else:raise SystemExit('no action')
