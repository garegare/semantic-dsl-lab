import re

from semantic_dsl_lab.models.candidate_graph import CandidateSignal, ResolvedSlot


class CandidateGraphRuleHintService:
    """文面ベースの signal / direct slot を補う service。"""

    SIGNAL_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("has_exception_clause", ("ただし",)),
        ("has_exclusion", ("対象外",)),
        ("has_consecutive", ("連続",)),
        ("has_permission", ("できる",)),
        ("has_success_condition", ("成功",)),
        ("has_failure_condition", ("失敗",)),
        ("has_update_action", ("更新",)),
        ("has_set_action", ("設定", "有効化", "付与")),
        ("has_clear_action", ("解除", "無効化", "クリア")),
        ("has_locked_state", ("ロックされた",)),
        ("has_prohibition", ("してはならない", "禁止", "できない", "しないでください")),
        ("has_recommendation", ("望ましい", "べき", "推奨")),
        (
            "has_obligation",
            (
                "しなければならない",
                "必要がある",
                "ものとする",
                "してください",
                "する必要があります",
            ),
        ),
    )

    @staticmethod
    def _append_signal(signals: list[CandidateSignal], name: str, source: str) -> None:
        if any(signal.name == name for signal in signals):
            return
        signals.append(CandidateSignal(name=name, source=source))

    @staticmethod
    def _append_slot(
        resolved_slots: list[ResolvedSlot],
        name: str,
        value: str,
        source: str,
        *,
        source_text: str | None = None,
        score: float = 1.0,
        evidence_refs: list[str] | None = None,
    ) -> None:
        if any(slot.name == name and slot.value == value for slot in resolved_slots):
            return
        resolved_slots.append(
            ResolvedSlot(
                name=name,
                value=value,
                source=source,
                source_text=source_text,
                score=score,
                evidence_refs=list(evidence_refs or []),
            )
        )

    @staticmethod
    def _has_signal(signals: list[CandidateSignal], name: str) -> bool:
        return any(signal.name == name and signal.value for signal in signals)

    def apply(
        self,
        text: str,
        signals: list[CandidateSignal],
        resolved_slots: list[ResolvedSlot],
    ) -> None:
        for signal_name, patterns in self.SIGNAL_PATTERNS:
            if any(pattern in text for pattern in patterns):
                self._append_signal(signals, signal_name, "surface_rule")

        count_match = re.search(r"(\d+)回", text)
        if count_match:
            self._append_slot(
                resolved_slots,
                "count",
                count_match.group(1),
                "surface_rule",
                source_text=count_match.group(0),
                evidence_refs=[f"surface_rule:count={count_match.group(1)}"],
            )

        direct_slots: tuple[tuple[str, str, str, str], ...] = (
            ("ログイン", "event_action", "C_LOGIN", "dictionary:ログイン->C_LOGIN"),
            ("失敗", "event_result", "RESULT_FAILURE", "result_dictionary:失敗->RESULT_FAILURE"),
            ("成功", "event_result", "RESULT_SUCCESS", "result_dictionary:成功->RESULT_SUCCESS"),
            ("システム", "actor", "C_SYSTEM", "dictionary:システム->C_SYSTEM"),
            ("管理者", "actor", "C_ADMIN", "dictionary:管理者->C_ADMIN"),
            (
                "管理者アカウント",
                "exception_target",
                "C_ADMIN_ACCOUNT",
                "dictionary:管理者アカウント->C_ADMIN_ACCOUNT",
            ),
            (
                "最終ログイン日時",
                "attribute",
                "C_LAST_LOGIN_AT",
                "dictionary:最終ログイン日時->C_LAST_LOGIN_AT",
            ),
            ("ロックされた", "state", "LOCKED", "surface_rule:ロックされた->LOCKED"),
        )
        for surface, slot_name, value, evidence in direct_slots:
            if surface in text:
                self._append_slot(
                    resolved_slots,
                    slot_name,
                    value,
                    "surface_rule" if slot_name == "state" else "dictionary",
                    evidence_refs=[evidence],
                )

        if "アカウント" in text:
            for slot_name in ("object", "target"):
                self._append_slot(
                    resolved_slots,
                    slot_name,
                    "C_ACCOUNT",
                    "dictionary",
                    evidence_refs=["dictionary:アカウント->C_ACCOUNT"],
                )
        if "ロック解除" in text:
            self._append_slot(
                resolved_slots,
                "action",
                "C_UNLOCK",
                "dictionary",
                evidence_refs=["dictionary:ロック解除->C_UNLOCK"],
            )
        elif "ロック" in text:
            self._append_slot(
                resolved_slots,
                "action",
                "C_LOCK",
                "dictionary",
                evidence_refs=["dictionary:ロック->C_LOCK"],
            )
        if "最終ログイン日時" in text and "ログイン" in text:
            self._append_slot(
                resolved_slots,
                "target",
                "C_ACCOUNT",
                "heuristic",
                evidence_refs=["heuristic:最終ログイン日時+ログイン->C_ACCOUNT"],
            )

        if self._has_signal(signals, "has_prohibition"):
            self._append_slot(
                resolved_slots,
                "rule_op",
                "MUST_NOT",
                "surface_rule",
                evidence_refs=["surface_rule:prohibition->MUST_NOT"],
            )
        elif self._has_signal(signals, "has_permission"):
            self._append_slot(
                resolved_slots,
                "rule_op",
                "MAY",
                "surface_rule",
                evidence_refs=["surface_rule:permission->MAY"],
            )
        elif self._has_signal(signals, "has_recommendation"):
            self._append_slot(
                resolved_slots,
                "rule_op",
                "SHOULD",
                "surface_rule",
                evidence_refs=["surface_rule:recommendation->SHOULD"],
            )
        elif self._has_signal(signals, "has_obligation"):
            self._append_slot(
                resolved_slots,
                "rule_op",
                "SHALL",
                "surface_rule",
                evidence_refs=["surface_rule:obligation->SHALL"],
            )

        if self._has_signal(signals, "has_clear_action"):
            self._append_slot(
                resolved_slots,
                "update_op",
                "CLEAR",
                "surface_rule",
                evidence_refs=["surface_rule:clear_action->CLEAR"],
            )
        elif self._has_signal(signals, "has_set_action"):
            self._append_slot(
                resolved_slots,
                "update_op",
                "SET",
                "surface_rule",
                evidence_refs=["surface_rule:set_action->SET"],
            )
        elif self._has_signal(signals, "has_update_action"):
            self._append_slot(
                resolved_slots,
                "update_op",
                "UPDATE",
                "surface_rule",
                evidence_refs=["surface_rule:update_action->UPDATE"],
            )
