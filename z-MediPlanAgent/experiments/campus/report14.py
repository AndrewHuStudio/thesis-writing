"""Build only from commission and actual verified stage evidence."""
from .sheets14 import *

def mobile(pdf,dest,names,status,notes):
 with fitz.open(pdf) as doc:
  assert len(doc)==len(names)
  pages=['data:image/svg+xml;base64,'+base64.b64encode(p.get_svg_image(text_as_path=True).encode()).decode()for p in doc]
 tpl=(V/'mobile.html.in').read_text('utf8')
 final=tpl.replace('__STATUS__',status).replace('__NOTES__',notes).replace('__PAGES__',json.dumps(pages)).replace('__LABELS__',json.dumps(names,ensure_ascii=False))
 with dest.open('x',encoding='utf8')as f:f.write(final)

def parked():
 assert not RUN.exists()
 proof=read(V/'free/gate.json')
 assert proof['preflight_attempts']==0 and proof['step_limit']==68
 out=V/'预检记录';out.mkdir(exist_ok=True)
 pdf=out/'委托与预检.pdf'
 new(pdf);sitepage()
 page(2,'预检证据','真实请求尚未发出','截至本页生成时    /    实际模型请求 0 次    /    新增费用 0 元','模型未启动    /    仅记录项目初始化和本地预检')
 sec(286,'01','新项目与角色入口')
 para(52,345,'独立预检数据库只有匿名委托 r1。任务书、空间组织、试排和选案均为零版本。Lead 首次动态输入未带既有方案或布局回执。')
 for i,(title,t) in enumerate([('Analyst','容量校验入口已注册，尚无客流假设或房间表。'),('Topology','已注册本地 Frequency 与分层组织工具，尚无候选、评议或图谱。'),('Layout','已启用分段预留入口，尚无试排或房间几何。'),('Lead','选案工具已注册，尚无可交付版本。')]):
  y=478+69*i
  word(52,y,title,22,R,'B');word(222,y,t,21,I,width=792)
 sec(806,'02','预估费用与隐私检查')
 para(52,862,'最多 68 个工作步骤、68 次实际请求，每次输出不超过 9,000 tokens。预估达到 2 元前停止。缓存按普通输入估算，实际账户倍率未知。')
 para(52,974,'预检仅生成首个请求的本地投影。通过 74 项回归。核实的内部来源摘要只留在本机，伪造摘要与电话号码被拒绝。')
 sec(1112,'03','暂停位置')
 para(52,1174,'自动审批在启动前拒绝命令，要求明确确认外部服务与发送的数据范围。本次尚未创建真实运行库，未向外部发送任何委托内容。')
 word(52,1290,'本页没有采用任何以往方案或模拟回复填补空缺。',21,R)
 from .sheets14 import c
 c.showPage();c.save()
 log('预检图册与交互页单独保留在 预检记录/。没有生成模型平面或交付凭据。')
 render(pdf,1,V/'previews/round02.png')
 status='<b>真实验收待启动</b>　自动审批在外发前暂停。0 次请求，0 元新增费用。'
 notes='<h2>01　委托</h2><p>'+html.escape(case['demand'])+'</p><h2>02　实际状态</h2><p>匿名 M 场地只确定边界和来向。空项目与初始工具合同已核验，74 项回归通过。尚无已发布任务书、图谱、试排或选案。</p><p>自动审批要求明确外部服务及数据范围。预估费用达到 2 元前停止，未发生实际请求。</p>'
 mobile(pdf,out/'手机预检.html',['场地','预检'],status,notes)
 (out/'README.md').write_text('# 第 14 专项 · 启动前记录\n\n自动审批在进程启动前拒绝命令，原因是原问题未列出外部服务与外发数据范围。已查 run 目录不存在。零模型请求，新增费用为零。本目录仅代表当时的预检状态。\n\n[手机预检](手机预检.html) · [图册](委托与预检.pdf) · [入口检查](../free/gate.json) · [回归](../regression/pytest.txt) · [本轮进度](../progress.md)\n',encoding='utf8')

if __name__=='__main__' and sys.argv[1:]==['preflight']:parked()