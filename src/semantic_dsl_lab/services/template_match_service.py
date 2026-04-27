from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.template import (
    TemplateBinding,
    TemplateCandidateScore,
    TemplateDefinition,
    TemplateMatchResult,
)


class TemplateMatchService:
    """CandidateGraph の特徴から template を選ぶ service。"""

    @staticmethod
    def _describe_missing(requirement: str) -> str:
        """不足要件を人が読みやすい文に変換する。"""
        descriptions = {
            "has_exception_clause": "ただし書きが検出できない",
            "has_exclusion": "除外表現が検出できない",
            "exception_target": "例外対象の slot が取れていない",
            "has_locked_state": "ロック状態の表現が検出できない",
            "has_permission": "許可表現が検出できない",
            "actor=C_ADMIN": "管理者 actor が確定していない",
            "has_success_condition": "成功条件が検出できない",
            "has_update_action": "更新動作が検出できない",
            "attribute": "更新対象の属性 slot が取れていない",
            "has_consecutive": "連続条件が検出できない",
            "count": "回数 slot が取れていない",
            "event_action=C_LOGIN": "ログイン action が確定していない",
            "event_result=RESULT_FAILURE": "失敗 result が確定していない",
            "action=C_LOCK": "ロック action が確定していない",
        }
        return descriptions.get(requirement, f"{requirement} が不足している")

    @staticmethod
    def _has_signal(candidate_graph: CandidateGraph, name: str) -> bool:
        """前処理で立てた signal の有無を確認する。"""
        return any(signal.name == name and signal.value for signal in candidate_graph.signals)

    @staticmethod
    def _has_slot(candidate_graph: CandidateGraph, name: str, value: str | None = None) -> bool:
        """resolved slot の存在、または特定値への一致を確認する。"""
        return any(
            slot.name == name and (value is None or slot.value == value)
            for slot in candidate_graph.resolved_slots
        )

    @staticmethod
    def _find_slot(candidate_graph: CandidateGraph, name: str) -> TemplateBinding | None:
        """resolved slot を binding へ変換する。"""
        for slot in candidate_graph.resolved_slots:
            if slot.name == name:
                return TemplateBinding(
                    name=name,
                    value=slot.value,
                    source=slot.source,
                    score=slot.score,
                    evidence_refs=slot.evidence_refs,
                )
        return None

    def _build_result(
        self,
        candidate_graph: CandidateGraph,
        template_id: str,
        reasons: list[str],
        binding_names: list[str],
        candidate_scores: list[TemplateCandidateScore],
    ) -> TemplateMatchResult:
        """選ばれた template に対する binding と不足情報をまとめる。"""
        bindings = [
            binding
            for binding_name in binding_names
            if (binding := self._find_slot(candidate_graph, binding_name)) is not None
        ]
        missing_bindings = [
            binding_name
            for binding_name in binding_names
            if not any(binding.name == binding_name for binding in bindings)
        ]
        score = 1.0 if not missing_bindings else max(0.0, 1.0 - 0.1 * len(missing_bindings))
        return TemplateMatchResult(
            template_id=template_id,
            matched=True,
            score=score,
            reasons=reasons,
            bindings=bindings,
            missing_bindings=missing_bindings,
            candidate_scores=candidate_scores,
        )

    def match(
        self,
        candidate_graph: CandidateGraph,
        templates: list[TemplateDefinition],
    ) -> TemplateMatchResult:
        """生テキストではなく CandidateGraph の特徴から template を選ぶ。"""
        priorities = [
            (
                "T003",
                [
                    (
                        "has_exception_clause",
                        self._has_signal(candidate_graph, "has_exception_clause"),
                        "exception clause detected",
                    ),
                    (
                        "has_exclusion",
                        self._has_signal(candidate_graph, "has_exclusion"),
                        "exclusion target resolved",
                    ),
                    (
                        "exception_target",
                        self._has_slot(candidate_graph, "exception_target"),
                        "exception target slot available",
                    ),
                ],
                ["exception clause detected", "exclusion target resolved"],
                ["exception_target"],
            ),
            (
                "T005",
                [
                    (
                        "has_locked_state",
                        self._has_signal(candidate_graph, "has_locked_state"),
                        "locked state detected",
                    ),
                    (
                        "has_permission",
                        self._has_signal(candidate_graph, "has_permission"),
                        "permission expression detected",
                    ),
                    (
                        "actor=C_ADMIN",
                        self._has_slot(candidate_graph, "actor", "C_ADMIN"),
                        "admin actor resolved",
                    ),
                ],
                ["locked state detected", "permission expression detected"],
                ["target", "state", "actor", "action", "object"],
            ),
            (
                "T004",
                [
                    (
                        "has_success_condition",
                        self._has_signal(candidate_graph, "has_success_condition"),
                        "success condition detected",
                    ),
                    (
                        "has_update_action",
                        self._has_signal(candidate_graph, "has_update_action"),
                        "update action detected",
                    ),
                    (
                        "attribute",
                        self._has_slot(candidate_graph, "attribute"),
                        "attribute slot available",
                    ),
                ],
                ["success condition detected", "update action detected"],
                ["event_action", "event_result", "actor", "attribute", "target"],
            ),
            (
                "T001",
                [
                    (
                        "has_consecutive",
                        self._has_signal(candidate_graph, "has_consecutive"),
                        "consecutive condition detected",
                    ),
                    ("count", self._has_slot(candidate_graph, "count"), "count slot available"),
                    (
                        "event_action=C_LOGIN",
                        self._has_slot(candidate_graph, "event_action", "C_LOGIN"),
                        "login action resolved",
                    ),
                    (
                        "event_result=RESULT_FAILURE",
                        self._has_slot(candidate_graph, "event_result", "RESULT_FAILURE"),
                        "failure event resolved",
                    ),
                    (
                        "action=C_LOCK",
                        self._has_slot(candidate_graph, "action", "C_LOCK"),
                        "lock action resolved",
                    ),
                ],
                [
                    "consecutive condition detected",
                    "failure event resolved",
                    "lock action resolved",
                ],
                ["event_action", "event_result", "actor", "action", "object", "count"],
            ),
            (
                "T002",
                [
                    (
                        "has_permission",
                        self._has_signal(candidate_graph, "has_permission"),
                        "permission expression detected",
                    )
                ],
                ["permission expression detected"],
                ["actor", "action", "object"],
            ),
        ]
        candidate_scores: list[TemplateCandidateScore] = []
        # 優先度順に最初に成立した template を採用する。
        for template_id, checks, reasons, binding_names in priorities:
            missing_requirements = [name for name, matched, _ in checks if not matched]
            matched = not missing_requirements
            score = len([1 for _, ok, _ in checks if ok]) / len(checks)
            candidate_scores.append(
                TemplateCandidateScore(
                    template_id=template_id,
                    matched=matched,
                    score=score,
                    reasons=[reason for _, ok, reason in checks if ok],
                    missing_requirements=[
                        self._describe_missing(requirement) for requirement in missing_requirements
                    ],
                )
            )
            if matched:
                template = next(
                    (template for template in templates if template.template_id == template_id),
                    None,
                )
                if template is None:
                    continue
                return self._build_result(
                    candidate_graph,
                    template.template_id,
                    reasons,
                    binding_names,
                    candidate_scores,
                )
        return TemplateMatchResult(
            reasons=["no template matched"], candidate_scores=candidate_scores
        )
