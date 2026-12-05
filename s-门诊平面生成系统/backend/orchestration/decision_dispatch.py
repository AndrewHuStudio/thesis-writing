"""Validate host operation and decision receipts before returning control to Lead."""

import math
from uuid import uuid4

from domain.inputs import DesignError
from domain.site_capacity import site_context
from orchestration.human_decision import decision_input, decision_text


OPERATIONS = {
    "pick_site_redline": ("请选择当前 Rhino 文档中的用地红线", "选择用地红线"),
    "pick_setback": ("请选择当前 Rhino 文档中的建筑退线", "选择建筑退线"),
    "choose_redline": ("Rhino 选线与任务书边界不一致，请确认采用哪一个", ""),
}


class Dispatch:
    def __init__(self, source):
        self.source = source
        self.enabled = source.get("decision_dispatch") is True
        self.pending = source.get("dispatch_decision") if self.enabled else None
        self.receipt = source.get("dispatch_receipt") if self.enabled else None
        self.ack = None
        self.answers = []
        self.adoption = None
        self.updated_pending = None

    def before_turn(self):
        if not self.pending and not self.receipt:
            operation = self.source.get("site_pick")
            message = self.source.get("message")
            if self.enabled and operation in ("pick_site_redline", "pick_setback") and not self.source.get("upload"):
                return self.site_decision(operation, decision_text(message, 2000), direct=True)
            if self.enabled and message == "请核对当前首层草稿中待采用的用地红线。":
                if ((self.source.get("floor") or {}).get("site") or {}).get("pending_redline_m"):
                    return self.site_decision("choose_redline", message, direct=True)
                return dict(status="completed", action="final", message="用地红线已核对。", suggestions=[])
            return None
        pending, receipt = self.pending, self.receipt
        if (not isinstance(pending, dict) or
                any(pending.get(key) is None or pending[key] != self.source.get(key)
                    for key in ("session_id", "document_id"))):
            raise DesignError("待决问题属于另一会话或 Rhino 文档。")
        keys = ("id", "version", "session_id", "document_id")
        if receipt is not None and (not isinstance(receipt, dict) or any(receipt.get(key) != pending.get(key) for key in keys)):
            raise DesignError("待决回执已过期，请从当前卡片提交。")
        request = decision_text(pending.get("request"), 2000)
        # Previously saved field questionnaires can be retired without losing answers already supplied.
        if pending.get("site_intake") or pending.get("site_briefing"):
            if receipt and isinstance(receipt.get("site_answers"), list):
                by_id = {row["id"]: row for row in pending.get("items", [])}
                self.answers = [self.inbox_answer(by_id[row["item_id"]], row) for row in receipt["site_answers"]
                                if isinstance(row, dict) and row.get("item_id") in by_id]
            elif receipt and pending.get("site_access_choice"):
                item = next((row for row in pending.get("items", []) if row["id"] == receipt.get("item_id")), None)
                if item:
                    self.answers = [self.inbox_answer(item, receipt)]
            self.answers = [*pending.get("answers", []), *self.answers]
            self.ack, self.pending = pending["id"], None
            if receipt or not self.source.get("message"):
                self.source = dict(self.source, message=request)
            return None
        if receipt is None:
            return None
        operation = pending.get("operation")
        if operation:
            if (pending.get("guided_site") and receipt.get("operation") == operation and
                    receipt.get("option_id") == "concept" and receipt.get("status") == "concept"):
                self.source = dict(self.source, concept_draft=True)
            elif immediate := self.site_receipt(operation):
                return immediate
        else:
            self.inbox_receipt()
        self.ack = pending["id"]
        self.pending = self.updated_pending
        self.source = dict(self.source, message=request, resumed_from_decision=True)
        return None

    def blocked_actions(self, state):
        if not self.enabled:
            return set()
        if self.pending and not self.pending.get("operation"):
            return {item["blocked_action"] for item in self.pending["items"]}
        return set()

    def describe(self, data):
        data["decision_dispatch"] = self.enabled
        if self.pending:
            data["pending_dispatch"] = {k: self.pending[k] for k in ("question", "items", "operation") if k in self.pending}
        answers = self.answers or (self.pending or {}).get("answers")
        if answers:
            data["answered_decisions"] = answers
        if self.adoption:
            data["boundary_receipt"] = self.adoption

    def finish(self, reply):
        if not self.enabled:
            return reply
        decision = reply.get("decision") or {}
        if "items" in decision and "version" not in decision:
            if self.pending:
                return self.wait(self.pending, "请先处理下方已有的待决事项。")
            reply["decision"] = self.bind(decision | {
                "question": "待决事项", "items": [dict(row, id=uuid4().hex) for row in decision["items"]],
                "answers": [],
            })
        if self.updated_pending:
            reply["decision"] = self.updated_pending
            if reply["status"] == "completed":
                reply["status"] = "awaiting_decision"
        if self.ack:
            reply["decision_acknowledged"] = self.ack
        if self.adoption:
            reply["boundary_receipt"] = self.adoption
        return reply

    def bind(self, decision):
        return dict(decision, version=uuid4().hex, session_id=self.source["session_id"],
                    document_id=self.source["document_id"])

    @staticmethod
    def wait(decision, message, error=None):
        return dict(status="awaiting_decision", action="request_decision", message=message, suggestions=[],
                    decision=decision, **({"decision_error": error} if error else {}))

    def site_decision(self, operation, goal, message=None, *, direct=False):
        question, label = OPERATIONS[operation]
        options = ([dict(id="current", label="保留已采用的红线", effect="沿用当前场地边界。"),
                    dict(id="rhino", label="采用 Rhino 红线", effect="校验并保存后更新场地边界。")]
                   if operation == "choose_redline" else
                   [dict(id="pick", label=label, effect="在 Rhino 中选择闭合的平面曲线。"),
                    dict(id="draw", label=f"绘制{label[2:]}", effect="在世界 XY 平面点选至少三个顶点，按 Enter 闭合。")])
        card = self.bind(dict(id=uuid4().hex, request=goal, question=question, operation=operation, options=options,
                              direct=direct))
        return self.wait(card, message or question + "。")

    def intercept(self, action, goal, message):
        if self.enabled and action in {"pick_site_redline", "pick_setback"}:
            return self.site_decision(action, goal, message)
        if self.enabled and action == "request_decision" and self.pending:
            return self.wait(self.pending, message)
        return None

    def site_receipt(self, operation):
        receipt, pending = self.receipt, self.pending
        if receipt.get("operation") != operation or operation not in OPERATIONS:
            raise DesignError("场地回执与当前操作不匹配。")
        status = receipt.get("status")
        if status in {"cancelled", "rejected"}:
            self.ack = pending["id"]
            reason = decision_text(receipt.get("reason"), 400)
            message = ("本次 Rhino 选线已取消，保留当前场地边界。" if status == "cancelled"
                       else f"已收到轮廓，但因以下原因未采用。{reason}")
            return dict(self.wait(self.bind(pending), message, reason), boundary_operation_status=status)
        if status == "choice_required" and operation == "pick_site_redline":
            if not ((self.source.get("floor") or {}).get("site") or {}).get("pending_redline_m"):
                raise DesignError("未收到已保存的候选红线。")
            self.ack = pending["id"]
            return self.site_decision("choose_redline", pending["request"], direct=pending.get("direct") is True)
        if operation == "choose_redline" and (receipt.get("option_id") not in ("current", "rhino") or
                ((self.source.get("floor") or {}).get("site") or {}).get("pending_redline_m")):
            raise DesignError("未收到已保存的红线采用结果。")
        geometry = site_context(self.source)
        area = geometry.get("buildable_area_m2" if operation == "pick_setback" else "site_area_m2")
        measured = receipt.get("area_m2")
        if (status != "adopted" or area is None or type(measured) not in (int, float) or
                not math.isclose(measured, area, rel_tol=1e-9, abs_tol=1e-10)):
            raise DesignError("回执缺少已校验并保存的场地边界。")
        self.adoption = dict(operation=operation, area_m2=area, status=status)
        if pending.get("direct") is True:
            self.ack = pending["id"]
            label = "建筑退线" if operation == "pick_setback" else "用地红线"
            return dict(status="completed", action="final", message=f"已采用{label}，面积 {area:g} m²。", suggestions=[])
        return None

    def inbox_receipt(self):
        pending, receipt = self.pending, self.receipt
        items = pending.get("items")
        if not isinstance(items, list) or not 1 <= len(items) <= 4:
            raise DesignError("待决列表格式无效。")
        selected = next((item for item in items if item["id"] == receipt.get("item_id")), None)
        if not selected:
            raise DesignError("这项答复已记录或不在当前列表中。")
        self.answers = [*pending.get("answers", []), self.inbox_answer(selected, receipt)]
        remaining = [item for item in items if item is not selected]
        if remaining:
            self.updated_pending = self.bind(dict(pending, items=remaining, answers=self.answers))

    @staticmethod
    def inbox_answer(item, receipt):
        # Reuse the single decision's option and text validation.
        _, answer = decision_input(dict(decision_cards=True, pending_decision=item,
                                        decision_answer=dict(receipt, id=item["id"])))
        return dict(answer, question=item["question"], action=item["blocked_action"])
