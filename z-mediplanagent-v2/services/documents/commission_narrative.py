"""Classify complete notes in a planning table. Never turn a note into a load or a room count."""
import re

# These notes can coexist with a valid demand table. A second obligation in
# the same clause must still reach the literal parser or remain unresolved.
OPERATING = re.compile(
    r"必须|要求|禁止|不得|不允许|撤销|取消|增设|需设|须设|应设|需提供|须提供|另设|设置|不设|"
    r"日量|每日|开诊|峰时|每人次|每工位|接诊量|人次|首诊|至少|不少于|不超过|"
    r"[0-9一二两三四五六七八九十]+(?:间|室|个房间)")
REFERENCE = re.compile(
    r"(?:现)?委托[^,]{1,14}完成[^,]{1,30}方案设计"
    r"|[^,]{1,22}(?:地级市|县级市)(?:,[^,]{1,16}(?:平坦|密布|湿润|便利)){0,4}"
    r"|据[^,]{1,40}(?:公报|年鉴|统计),[^,]{0,12}人口约?[\d.]+万?人"
    r"|[^,]{0,16}(?:治疗位|观察位|床位)另计"
    r"|(?:面积|方案)如有调整,请(?:说明|注明)(?:原因|理由)"
    r"|[^,]{1,16}占[^,]{1,16}的?[\d.]+%(?:[~至-][\d.]+%)?(?:,[^,]{0,8}取约?[\d.]+%)?"
    r"|[^,]{0,10}总建筑面积另含[^,]{1,28}"
    r"|以[^,]{1,24}为坐标原点(?:,向[东西南北]为[XY]轴正向){1,2},单位为米"
    r"|[^,]{0,10}边界依次经过(?:[A-Z]\d*\(-?[\d.]+,-?[\d.]+\)、?){3,}并闭合"
    r"|(?:图示说明)?[^,]{1,15}参照《[^》]+》设定"
    r"|(?:[^,]{1,24}道路红线宽度,)?[^,]{0,20}退距(?:从|由)[^,]{1,24}量取"
    r"|(?:路宽|道路宽度)[和与及]退距均为[^,]{0,12}暂定条件"
    r"|可使用附图[A-Za-z0-9_-]+配套的(?:米制)?CAD底图")
MOVEMENT = re.compile(
    r"[^,]{0,20}实线为[^,]{1,15}边界,[^,]{1,16}为建议[^,]{0,20}(?:位置|接驳点)"
    r"|[^,]{1,18}(?:组织候诊|分别候诊)(?:,[^,]{0,12}可共用[^,]{1,18})?"
    r"|[^,]{1,20}从[^,]{1,12}前往[^,]{1,16}时,应能避开[^,]{1,24}(?:队列|人群)"
    r"|[^,]{1,16}留出[^,]{1,16}(?:陪护|转移|转弯|停留)空间"
    r"|(?:上午|下午)[^,]{0,16}(?:复诊|转诊|就诊)[^,]{0,8}(?:集中|增多)"
    r"(?:,(?:上午|下午)[^,]{0,16}(?:复诊|转诊|就诊)[^,]{0,8}(?:集中|增多))?")
WAITING_EXAMPLE = re.compile(r"若\d+名[^,]{1,12}各由[一二两\d]+名[^,]{1,10}陪同,\d+人同时(?:候诊|等候)至少需[\d.]+(?:m2|平方米)")
STOPPING = re.compile(r"沿途设置(?:休息[与和及])?(?:轮椅|推床|婴儿车)(?:停留|停放)位置")
PARKING = re.compile(r"([^,]{0,24}分流至[^,]{1,14}),另设((?:轮椅|推床|婴儿车|担架)停放处)")


# A list in a drawing or operating instruction is not a room schedule.
# Keep its source for review. A second mandate stays with the literal parser.
SIMULATED_SCOPE = re.compile(
    r"(?:项目)?(?:地块|服务人口|建设规模|业务量|接诊量)(?:[、和及与](?:地块|服务人口|建设规模|业务量|接诊量))+"
    r"均为(?:本次)?模拟委托(?:的设定值|条件)")
LIST_REVIEW = re.compile(
    r"(?:请)?(?:标明|标注)[一-鿿、]{1,72}"
    r"|(?:请)?提交(?:PDF|CAD|DXF|可编辑图纸|图纸|表格)(?:[、及和与](?:PDF|CAD|DXF|可编辑图纸|图纸|表格))+"
    r"|(?:首层|本层)?重点满足[一-鿿、]{1,48}需求"
    r"|按(?:使用|操作|业务)需求安排[一-鿿、]{1,48}")


def note(text):
    if SIMULATED_SCOPE.fullmatch(text):
        return "context"
    if STOPPING.fullmatch(text) or WAITING_EXAMPLE.fullmatch(text):
        return "review"
    if OPERATING.search(text):
        return None
    if LIST_REVIEW.fullmatch(text) and not re.search("另建|必设|应提供|供给|新设|设有|设立|设[一-鿿]{1,8}室", text):
        return "review"
    if REFERENCE.fullmatch(text):
        return "context"
    if MOVEMENT.fullmatch(text):
        return "review"
