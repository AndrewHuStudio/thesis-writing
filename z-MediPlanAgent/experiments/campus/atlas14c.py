"""14C. Pages derived from structured tool artifacts only, no Layout input."""
from . import sheets14 as sh
from .sheets14 import new,word,mid,box,line,sec,dot,para,R,I,S,T,L,paper,fitz
from .report14 import mobile
from .replay14c import *
import html
from math import hypot

n=int(sys.argv[1])
intact()
results=read(root/f'readback{n}.json')
with closing(sqlite3.connect((root/'study.sqlite3').resolve().as_uri()+'?mode=ro',uri=True))as con:
    versions={(k,j):json.loads(v)for k,j,v in con.execute('select key,revision,value from artifact_revisions')}
rooms=versions[BRIEF,1]['problem']['rooms']
graphs={j:versions[ORG,j]['graph_preview']['graph'] for j in range(1,n+1)}
solver={j:versions[STUDY,j]['search'][0]['solver'] for j in graphs}
labels={'HALL':'入口门厅','IMH':'内科候诊','SUH':'外科候诊','ENTB':'耳鼻喉',
        'ARR':'医技分流','MAINW':'门诊主街','RET_CARE':'回科联络','CAREH':'护理前厅',
        'LABG':'采血支廊','WRX':'药事前区','VERT':'公共核心','DXG':'影像候诊',
        'BK_STAFF':'员工通道','BK_LOG':'清洁补给','BK_WASTE':'污物收运',
        '@main':'公众入口','@staff':'员工入口','@waste':'污物出口','@logistics':'补给入口'}
def label(k,g):return labels.get(k,rooms.get(k,g['nodes'].get(k,{})).get('name',k))
style={'open':(R,3.5,()),'door':('#747D80',1.5,()),'interface':(I,2,(4,2)),'window':(T,2.7,()),
       'wall':('#9F722E',2.8,(6,2)),'reachable':('#4D86A6',1.4,(4,3)),'near':('#A1669A',1.5,(2,3))}
kind=dict(open='公共通路',door='通行门',interface='外部口',window='服务窗',wall='共墙',
          reachable='可达',near='邻近')
tints=dict(CARE='#FAE4DD',LAB='#DCEEE5',DX='#E4EAF2',RX='#FBEECB',SU='#F8E5E4',
           IM='#E7E6F2',ENT='#F4E6D6',TEAM='#E3E9E9',CORE='#E6E7E8',PUB='#F9F6EE')
marks=[]
def frame(tag,title,sub):
    marks.append(tag)
    word(52,59,'MEDIPLAN    /    14C',21,R,'B')
    word(1028,59,f'离线工程验证    /    {tag}    /    {len(marks):02d}',20,I,'B','r')
    line(52,80,1028,80,I,2)
    word(50,149,title,45,I,'B',width=976)
    word(52,199,sub,21,S,width=973)
    line(52,1337,1028,1337,I,1.5)
    word(52,1380,'冻结 80 间    /    研究者模拟决策    /    本机工具实算    /    无外部调用',18,R,'B')
    word(1028,1380,'2026.12.24',18,S,'R','r')
def end():sh.c.showPage()
def row(y,cells,values,heading=False):
    line(52,y-34,1028,y-34,L)
    for x,m,v in zip(cells,cells[1:]+[1040],values):word(x,y,v,19,R if heading else I,'B' if heading else 'R',width=m-x-12)
def positions(g):
    net=nx.Graph([(r['a'],r['b'])for r in g['relations']])
    net.add_nodes_from(g['nodes'])
    q=nx.spring_layout(net,seed=14,iterations=220)
    limits=[(min(p[j]for p in q.values()),max(p[j]for p in q.values()))for j in (0,1)]
    out={}
    # Display grid is independent of plan units and never imported by the search.
    slots={(98+89*j,335+47*i)for i in range(21) for j in range(11)}
    for k in sorted(q,key=lambda h:(-net.degree[h],h)):
        x,y=[(q[k][j]-lo)/(hi-lo) for j,(lo,hi) in enumerate(limits)]
        z=min(slots,key=lambda t:((t[0]-98-890*x)**2+(t[1]-335-940*y)**2,t))
        out[k]=z
        slots.remove(z)
    return out
def network(j):
    g=graphs[j]
    frame('图谱'+str(j),f"A{j}　{len(g['nodes'])} 个节点，{len(g['relations'])} 条关系",
          '全部 80 间及辅助节点    /    四个外部来向另计    /    位置只用于阅读，线路交叉处不连通')
    counts=Counter(r['type']for r in g['relations'])
    for i,(k,fmt)in enumerate(style.items()):
        x=52+140*i
        line(x,252,x+28,252,*fmt)
        word(x+34,258,kind[k]+' '+str(counts[k]),16,width=103)
    p=positions(g)
    for t in ['reachable','near','door','window','wall','interface','open']:
        for a in g['relations']:
            if a['type']==t:line(*p[a['a']],*p[a['b']],*style[t])
    for k,(x,y)in p.items():
        group=g['nodes'].get(k,{}).get('group')
        ink=R if group=='public' else T if group=='back' else I
        fill=tints.get(rooms[k]['service'],paper)if k in rooms else '#F9EDE8' if ink==R else '#F6F6F3'
        box(x-40,y-17,80,34,fill,ink,1.5 if k not in rooms else .6)
        mid(x,y-1,label(k,g),13,ink,True,76)
        mid(x,y+12,k,10.8,S,False,76)
    end()
def phone_details(j):
    g=graphs[j]
    idx={}
    for r in g['relations']:
        for k,z in ((r["a"],r["b"]),(r["b"],r["a"])):
            t=f"{r['id']}　{kind[r['type']]}　{label(z,g)} {z}　{r['level']}　"+' / '.join(r.get('roles',[]))
            idx.setdefault(k,[]).append('<div class="item">'+html.escape(t)+'</div>')
    assert set(rooms)<=set(idx)
    out='<h2>逐间查看 A'+str(j)+'</h2><p>图谱关系仅表达设计要求。must 为必须，prefer 为偏好。请展开节点核对。</p>'
    for k in sorted(idx):
        out+='<details><summary>'+html.escape(k+'　'+label(k,g))+'</summary>'+''.join(idx[k])+'</details>'
    return out

from shapely import box as rect,Polygon,union_all,get_parts
def strip(r,f,depth):
    z=list(r)
    z[(f+2)%4]=z[f]
    z[f]+=(-depth if f<2 else depth)
    return z
def measure_trials():
    rows=[]
    for j,q in solver.items():
        for t in q["events"]:
            if 'boxes' not in t["position"]:continue
            p=t["position"]
            boxes=p["boxes"]
            assert set(rooms)<=set(boxes)
            union=union_all([rect(*r) for r in boxes.values()])
            holes=union_all([Polygon(r)for part in get_parts(union) for r in part.interiors])
            gaps=union_all([Polygon(k["outline"],k["holes"])for k in t.get("gaps",[])])
            def area(r):return (r[2]-r[0])*(r[3]-r[1])
            assert isclose(sum(map(area,boxes.values())),union.area,abs_tol=.01)
            protection={}
            for a in q["geometry_input"]["exterior_uses"]:
                key=a["node"]
                cell=rect(*strip(boxes[key],a['side'],a['depth']))
                protection[key]=dict(prescribed=round(cell.area,2),occupied=round(union.intersection(cell).area,3),
                    within_raw_hole=round(cell.intersection(holes).area,2),
                    intersect_later_gap_coordinates=round(cell.intersection(gaps).area,2))
            k=boxes["CARE05"]
            touch=lambda r,s:round(rect(*boxes[r]).boundary.intersection(rect(*boxes[s]).boundary).length,2)
            rows.append(dict(study=j,turn=t['turn'],source='position before repair, no issued door schedule',
                aggregate=t.get('aggregate_area'),axis_union=round(union.area,2),raw_rooms=len(set(rooms)&set(boxes)),
                other_slots=len(set(boxes)-set(rooms)),room_axes=round(sum(area(boxes[k])for k in rooms),2),
                nonroom_axes=round(sum(area(m)for k,m in boxes.items()if k not in rooms),2),
                minimum_plus_fixed_other=round(versions[BRIEF,1]['problem']['brief']['balance']['area']['screen_minimum']+sum(area(m)for k,m in boxes.items()if k not in rooms),2),
                staff_outer=[round(boxes["BK_STAFF"][i+2]-boxes["BK_STAFF"][i],1)for i in (0,1)],
                staff_area=round(area(boxes['BK_STAFF']),2),
                care_outer=[round(k[2]-k[0],1),round(k[3]-k[1],1)],care_nominal_clear=round((k[2]-k[0]-.2)*(k[3]-k[1]-.2),2),
                walls={a+' / '+b:touch(a,b) for a,b in [('CARE05','CAREH'),('CARE05','BK_WASTE'),('LAB02','LABG'),
                    ('LAB02','BK_WASTE'),('BK_LOG','_dispense'),('RET_CARE','CAREH'),('RET_CARE','LABG')]},
                soft={m['id']:touch(m['a'],m['b'])for m in q['prefer']},
                declared=protection,after_repair_gaps=[k["axis_m2"]for k in t.get("gaps",[])],
                actual_errors=t['errors'],coords_sha=fingerprint(boxes)))
    return rows
from math import isclose
measured=measure_trials()

def diagnostic(j,p,sub,caption,phase,macro=False):
    z=p['boxes']
    frame(phase,'A'+str(j)+'　'+sub,'按本轮求解器原始矩形绘制    /    北向上    /    仅供诊断，无正式门表及落柱')
    site=versions['project',1]['layout_site']
    def pt(x,y):return 64+8.6*x,1018-8.6*y
    def draw(r,fill=None,stroke=None,lw=1):
        x,y=pt(r[0],r[3]);w=(r[2]-r[0])*8.6;h=(r[3]-r[1])*8.6
        box(x,y,w,h,fill,stroke,lw)
        return x,y,w,h
    for a,d in [(site['boundary'],()),(site['buildable_areas'][0],(5,3))]:
        pts=a['polygon']['exterior']
        for u,v in zip(pts,pts[1:]):line(*pt(*u),*pt(*v),S,1.2,d)
    g=graphs[j]
    if not macro:
        holes=[Polygon(b)for a in get_parts(union_all([rect(*r)for r in z.values()]))for b in a.interiors]
        for hole in holes:
            path=sh.c.beginPath()
            for i,(x,y) in enumerate(hole.exterior.coords):
                X,Y=pt(x,y);(path.moveTo if i==0 else path.lineTo)(X,1410-Y)
            path.close()
            sh.c.setFillColor(sh.C('#FBE0DF'))
            sh.c.drawPath(path,fill=1,stroke=0)
    for u in solver[j]['geometry_input']['exterior_uses']:
        draw(strip(z[u['node']],u['side'],u['depth']),'#D9E9D7','#7BA183',1)
    for k,v in z.items():
        unit=solver[j]["geometry_input"]["form"]["units"].get(k,[k])
        q=next((rooms[t]['service']for t in unit if t in rooms),None)
        back=k.startswith('BK_')
        public=g['nodes'].get(k,{}).get('group')=='public'
        care='CARE05' in unit
        fill=('#EDD0CB'if care else '#E3EBE9'if back else '#F0EDE5'if public else tints.get(q,'#FAFAF8'))
        x,y,w,h=draw(v,fill,R if care else I,2.2 if care else .9)
        name=(q if q and macro else label(k,g))
        if name.startswith('_'):name='组内'
        text1=name if macro or k not in rooms else rooms[k]['activity']
        l=max(w,h);b1=min(w,h)
        if l<15:continue
        sh.c.saveState()
        sh.c.translate(x+w/2,1410-y-h/2)
        if h>w*1.28:sh.c.rotate(90)
        else:l,b1=w,h
        sh.c.setFillColor(sh.C(R if public or care else T if back else I))
        s=min(15 if public else 12, b1*.45 if macro else b1*.37,(l-3)/max(1,len(text1)))
        sh.c.setFont('B'if public or care else'R',max(4,s))
        sh.c.drawCentredString(0,-s*.32 if macro or k not in rooms else s*.1,text1)
        if not macro and k in rooms:
            sh.c.setFont('R',min(9.5,b1*.36,(l-2)/(len(k)*.65)))
            sh.c.drawCentredString(0,-min(11,b1*.41),k)
        sh.c.restoreState()
    for key,(v,i)in p.get("gates",{}).items():
        k=key.split('/')[1];a=versions[ORG,j]["intent"]["gates"][k]
        x,y=pt(*([z[a][i],v]if i in (0,2)else[v,z[a][i]]))
        dot(x,y,5.4,R)
    line(960,347,960,277,I,2);line(960,277,953,293,I,2);line(960,277,967,293,I,2);mid(960,266,'北',17)
    line(819,1020,991,1020,I,2)
    for i in range(3):line(819+i*86,1014,819+i*86,1027,I,2);mid(819+i*86,1047,str(i*10)+' m',14,S)
    word(52,1080,'绿底为三处室外保护范围，红点为接口变量。'+('字母表示组团包络。'if macro else '粉红底空区为修复前的封闭孔洞，深红框为换药。'),18,S,width=973)
    line(52,1112,1028,1112,L)
    para(52,1166,caption,972,22,37)
    end()

def explanation():
    frame("构思","同一房表，改动的是分配关系","300 床    /    全院约 4 万 ㎡    /    门诊层 1,500–2,500 ㎡    /    8 m 参考柱跨")
    sec(294,"A","两案共同保留")
    para(52,351,"冻结 80 间房的原面积区间、接诊假设和本层来向。入口前场 12 m、主街南侧 4 m 保护带及采血支廊北侧 6 m 凹口均保留。原 5 跨东西主街与 2 跨门厅不变。",972,22,36)
    sec(533,"B","从整层锁定改为组团控制")
    para(52,595,"取消护理、内科、外科、医技四段必须从西到东依次排开的要求。用各科自己的服务节点约束组团深度，外科三跨只管本组接入单元。保留门厅在医技厅以西、药事在采血以西两项分区关系。",972,22,36)
    sec(784,"C","分开供给、回科与污物路径")
    for i,(title,chain,col) in enumerate([('清洁补给',['补给入口','补给通道','药事工作廊','药库 RX04'],T),
            ('患者回科',['护理前厅','回科联络','采血支廊'],R),('污物收运',['换药或采血','污物专用段','污物出口'],I)]):
        y=866+97*i
        word(52,y+12,title,21,col,'B')
        for h,name in enumerate(chain):
            x=201+h*214
            if h:mid(x-19,y+11,'—',19,col)
            box(x,y-28,174,61,paper)
            mid(x+87,y+11,name,20,col,True,155)
    para(52,1192,"两案各保留 113 条涉及功能房的必须关系。其他公共段之间无需借护理前厅中转。换药与采血对患者和污物分别设接面。以上为图谱要求，未核验为建成动线。",974,20,34,S)
    end()
def outcome_table():
    frame('核对','从整体预留到房间拼合','沿用种子 20260407    /    每案预留预算 4    /    联合拼合最多 5 轮，每轮预算 4，按求解器确定性时间计')
    sec(284,'A','简化检查、整体预留及局部解')
    cols=[55,182,360,538,714,869]
    row(363,cols,['方案','相对关系','含尺寸','整层预留','单元合格','工具时长'],True)
    for i,m in enumerate(results['studies']):
        j=i+1
        checks=read(root/f"projection{j}.json")['control']
        row(428+i*63,cols,[f'A{j}',*[x['status']for x in checks],m['coarse'],f"{m['with_inventory']} / {m['local']}",f"{read(root/f'result{j}.json')['seconds']:.1f} s"])
    sec(593,'B','联合求解状态与后续审核')
    cols=[55,174,326,496,685]
    row(664,cols,['方案','内部轮号','总量预控','拼合','实际退回原因'],True)
    a=0
    for m in results['studies']:
        for t in m['attempted']:
            err=t['errors']
            why='预算内未决'if t['status']=='UNKNOWN' else '本轮条件互斥' if t['status']=='INFEASIBLE' else '　'.join(err[:2]) if err else '进入下一环节'
            row(721+48*a,cols,[f"A{m['revision']}",t['turn'],'开' if t['aggregate'] else '关',t['status'],why])
            a+=1
    para(52,1248,'OPTIMAL 在可行性问题中表示当前约束找到解。柱网、围合和正式交付另行检查。总量预控关闭的轮次仍需通过最终面积审核。',971,18,29,S)
    end()
def evidence():
    frame("量测","分开核对两类空间占用","矩形并集按墙中线量测    /    只针对每轮原始 position    /    不代表修复后净面积或最终建筑面积")
    sec(287,"A","房间、交通及辅助节点")
    cols=[54,202,347,515,698,863]
    row(364,cols,['初排','80 间 ㎡','其他 ㎡','并集 ㎡','换药外边 m','换药估算 ㎡'],True)
    for i,t in enumerate(measured):
        a,b1=t['care_outer']
        row(418+48*i,cols,[f"A{t['study']} · {t['turn']}",t['room_axes'],t['nonroom_axes'],t['axis_union'],f'{a:g} × {b1:g}',t['care_nominal_clear']])
    y=462+48*len(measured)
    para(52,y,"换药原目标区间为 18–22 ㎡。表中按两向各扣 0.2 m 粗估，未扣柱，不可充当净空核验。8.8 m 是上轮简化模型的条件下界，本轮未用作换药尺寸。",975,20,33,S)
    sec(y+137,"B","保护带和空隙需要一起复核")
    para(52,y+201,"A1 第 4 号记录的后续围合检查报告最大空区 755.88 ㎡。按坐标叠合，其与初排主街南侧 46.5 × 4 m 保护带重合 186 ㎡。其余区域仍需说明用途。",975,21,34)
    para(52,y+320,"保留带是指定的室外用途。初排与后续修复阶段不同，不能据此认定修复后的实际空隙减少了 186 ㎡。需要同一版本的复核矩形与保护边界。",975,20,32,S)
    end()

assert results["versions"][FLOOR]['revision']==0
assert [(r['study'],r['turn'])for r in measured]==[(1,3),(1,4),(2,3),(2,4)]
assert all(r['raw_rooms']==80 and r['minimum_plus_fixed_other']>2500 and not r['aggregate'] for r in measured)
assert all(max(q['occupied'] for q in r["declared"].values())==0 for r in measured)
assert all(not any(r["soft"].values())for r in measured)
def front():
    frame('结论','原接口冲突已解除，整层仍未交付','两案均从空坐标求解    /    第 14 轮同一匿名门诊任务    /    原库、14B 证明及容量依据保留')
    sec(293,'01','两版均已通过预留')
    para(52,357,'原先卡在四段顺序、跨区接入与全层翼深。修订后，相对关系与含尺寸的两项简化检查均可行。两次整体预留均有解，25 个单元均有局部候选，两案各留下两份全房间初排。',974,22,37)
    sec(565,'02','护理回科形成局部联系')
    para(52,625,'A1 让西门厅直接分出药事，采血与护理另有回科通路。A2 将护理、药事归到医技厅，耳鼻喉从主街分出，门厅服务组团靠北。第二案换药与收运段贴合，药库由清洁补给侧接入。',974,22,37)
    sec(841,'03','四份初排均不能发布')
    para(52,905,'一份在柱网复核失败，另外三份未通过围合检查。另查到四份初排的交通与辅助空间均超出可用余量，必须重新分配。尚无最终门表，无法认定真实行程、医疗安全或建筑品质通过。',976,22,37)
    box(52,1118,976,153,paper)
    word(78,1171,'独立重开　任务书 1 版　　组织 2 版　　试排 2 版　　平面 0 版',25,R,'B',width=924)
    para(78,1222,'研究者给出组织决策。未重新调用大模型，未触发新的实际验收。',902,21,34)
    end()
def detailed():
    frame("护理局部","A2　回科与污物收运各有去向","取自 A2 第 3 号原始坐标    /    红色为换药    /    墙段相贴尚需实际门表确认")
    data=solver[2]['events'][3]['position']['boxes']
    field=rect(68,34,96,60)
    for k,r in data.items():
        piece=rect(*r).intersection(field)
        if piece.area<.01:continue
        x,y,u,v=piece.bounds
        x0,y0=90+(x-68)*32,1090-(v-34)*32
        w,h=32*(u-x),32*(v-y)
        col='#F7D9CE' if k=='CARE05' else '#D9E9E4' if k=='BK_WASTE' else '#F5E8D1' if k=='RET_CARE' else paper if k not in rooms else '#F4F7FA'
        box(x0,y0,w,h,col,I,1.6)
        if min(w,h)<28:continue
        mid(x0+w/2,y0+h/2-2,label(k,graphs[2]),18,R if k=='CARE05' else I,True,w-7)
        mid(x0+w/2,y0+h/2+16,k,14,S,False,w-7)
    para(52,1160,'上方采血 LAB02 与下方换药 CARE05 分别贴着污物段。换药南面接护理前厅，北面接污物段，东西向宽 3.3 m，南北向深 6.3 m。左侧单独的回科段联系护理与采血，患者无须穿过换药室。',974,21,35)
    end()
def budget():
    frame('瓶颈','固定其余空间时，缩小房间也不够','条件下界    /    只用于证伪四份原始摆位    /    未对冻结房表做任何缩减')
    sec(288,'A','扣除功能房后还占多少')
    para(52,345,'取 80 间房现有功能筛查净面积下限合计 1,027.14 ㎡。在 2,500 ㎡ 上界内，最多剩 1,472.86 ㎡ 给其余节点和墙柱。对每份初排固定其他 21 个节点，逐项核算。',974,21,34)
    cols=[54,192,419,623,823]
    row(505,cols,['记录','其余节点面积 ㎡','加房间下限 ㎡','至少超出 ㎡','员工段面积 ㎡'],True)
    for i,t in enumerate(measured):
        total=t['minimum_plus_fixed_other']
        row(564+59*i,cols,[f"A{t['study']} · {t['turn']}",t["nonroom_axes"],total,round(total-2500,2),t["staff_area"]])
    para(52,823,'所有原始矩形互不重叠。上述试算按中线矩形加功能净面积下限，尚未追加功能房墙厚与外墙。超额为保守下界，不能据此推断新组织也无解。',971,20,34,S)
    sec(998,'B','需要前移的检查')
    para(52,1056,'第 0 号联合拼合启用总量预控，但两案都在预算内未决。其余轮次不启用同一预控。A2 员工段短边达 19.8 m，现有公共空间净跨控制没有覆盖后台节点。',972,21,35)
    para(52,1205,'建议先让同一总量预算和后台支承要求贯穿预留、拼合与换库存。不得压低医疗下限，也不能用面积指标代替围合与使用复核。',972,20,32,R)
    end()
def outcome():
    frame('读回','只确认工程进展，暂不进入实测','保存版本、反馈摘要及原始试排    /    两案均未进入合法选案    /    不接入 Rhino')
    sec(287,'A','程序与角色分别做了什么')
    notes=[('Analyst','用已保存的发布参数重建冻结任务书，复核原供需与面积。没有重估客流。'),
           ('Topology','研究者改归属、回科和局部进深。A2 引用 A1 反馈摘要重发，不带坐标。'),
           ('Frequency','82 个候选不变。三项偏好在四份初排均无共同墙段。'),
           ('Layout','预留、局部批量与联合求解实际执行。所有初排均在后续复核被拒。'),
           ('Lead','未发现可选候选，未执行选案。两份试排可回查，第一份已过期。'),
           ('Core','沿用正式角色权限、工具注册和存储。没有修改调度或直接写入平面。')]
    for i,(k,v)in enumerate(notes):
        y=363+93*i
        line(52,y-33,1028,y-33,L);word(52,y,k,21,I,'B')
        para(236,y,v,786,20,31)
    sec(987,'B','下一轮建议，待确认')
    para(52,1049,'冻结本轮图谱和工位。将辅助空间占用和可支承跨度加入联合拼合的前置检查，把经授权的室外保护与未解释余隙按同一版几何复核。先查原失败记录，再在同预算内验证。',971,21,37)
    para(52,1210,'验收须覆盖 80 间、总面积、场地、三处留空、围合与柱网、四类来向、门表、实际行程和独立重开交付状态。',971,20,33,R)
    end()

def build():
    folder=root/sys.argv[2]
    folder.mkdir()
    pdf=folder/'测试平面图.pdf'
    new(pdf)
    sh.c.setTitle('14C · 结构修订与整层预留 · 仅供离线诊断')
    front();explanation();outcome_table()
    texts={
        (1,3):'初排后进入柱网复核。回执 no bay 指向参考网格 (1,2) 至 (2,2)，员工段与主街被列为复核对象。换药沿收运段一侧达到 10 m，约 49 ㎡，存在为接面而扩张的问题。',
        (1,4):'初排中清洁补给段沿南侧横向展开，西侧药事与东侧护理之间包围一大片空白。经局部调整后仍有三处未通过围合，最大一处 755.88 ㎡。不能将其直接标作庭院。',
        (2,3):'入口与前台在西，东侧护理与检验已就近。员工段却扩为 33.6 × 19.8 m。复核最大未解释空区为 303.84 ㎡，涉及主街、药事、补给及耳鼻喉支路。',
        (2,4):'沿用已满足的换药、采血与回科段等位置，邻域调整涉及 33 间房。围合仍有 5 处问题，最大 326.68 ㎡，涉及医技分配、采血、主街及外科一带。'}
    for j in (1,2):
        network(j)
        q=solver[j]
        l=results['studies'][j-1]
        diagnostic(j,q["coarse"],"整体预留通过，尚未精排",
          f"40 个宏观矩形，包含 25 个求解单元。换药的初始包络 {l['care_outer'][0]} × {l['care_outer'][1]} m。预留仅检验主要接口与形体，不保证整层面积或实际入口合格。",f'预留{j}',True)
        for turn in (3,4):
            diagnostic(j,q['events'][turn]['position'],f'第 {turn} 号房间初排，未通过',
                       texts[j,turn],f'A{j}·{turn}')
    detailed();evidence();budget();outcome()
    sh.c.save()
    with fitz.open(pdf)as doc:
        assert len(doc)==len(marks)==15
        for j,p in enumerate(doc,1):
            assert '14C' in p.get_text()
            p.get_pixmap(matrix=fitz.Matrix(.5,.5)).save(folder/f'page{j}.png')
    info='<h2>两案的关键区别</h2><p>第一案从入口分出药事。第二案从医技厅分出药事与护理，将护理与采血的联系收在局部。两案均保持三处室外保护和 113 条涉及房间的必须关系。</p>'
    info+='<h2>换药的组织有改善</h2><p>A2 换药外边为 3.3 × 6.3 米，患者面和收运面相对，患者回科另走 RET_CARE。图为拼合坐标，尚无最终门表。</p>'
    info+='<h2>剩余问题</h2><p>四份初排中，固定其他节点并把房间仅计至现有功能下界，仍超出 2,500 ㎡ 上界 234.83 至 584.49 ㎡。一份未通过柱网，三份未通过围合。需在同一版上区分受保护室外和无用途空隙。</p>'
    info+='<h2>原始工具记录</h2><p>两份组织均为本地脚本决策，使用真实工具及求解器。第二案引用第一案试排回执。两版均无正式平面，未进行新收费验收。</p>'
    info+=phone_details(1)+phone_details(2)
    phone=folder/'手机报告.html'
    mobile(pdf,phone,marks,'<b>14C　离线结构核验，未交付平面</b><br>点“护理局部”查看回科变化，点“瓶颈”核对面积。A1、A2 各有两张被退回的初排。下方可逐间查阅图谱。',info)
    src=phone.read_text('utf8').replace('第 14 专项','第 14C 专项').replace('MEDIPLAN　 /　 14<','MEDIPLAN　 /　 14C<').replace('<span>14</span>','<span>14C</span>').replace('<h1>中型综合医院门诊层</h1>','<h1>整层预留与回科组织</h1>')
    phone.write_text(src,'utf8')
    with (folder/'measurements.json').open('x',encoding='utf8')as f:json.dump(measured,f,indent=2,ensure_ascii=False)
    print(marks,len(measured),src.count('class="item"'))
    intact()
if __name__=="__main__":build()
