import json
from pathlib import Path
from typing import cast

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.engine_policy import (
    AstQualityPolicy,
    CandidateExtractionPolicy,
    ClauseSplitRuleSet,
    HeuristicRuleSet,
    RolePatternRule,
    SimilarityPolicy,
    SpecKnowledgePolicy,
)


class EnginePolicyRepository:
    """engine default policy / ruleset resource を読み込む repository。"""

    DEFAULT_ENGINE_POLICY_DIR = RESOURCES_DIR / "engine_policies"

    def _load_json(self, path: Path) -> dict[str, object] | list[object]:
        return cast(
            dict[str, object] | list[object],
            json.loads(path.read_text(encoding="utf-8")),
        )

    def load_heuristic_ruleset(self, path: Path | None = None) -> HeuristicRuleSet:
        target = path or self.DEFAULT_ENGINE_POLICY_DIR / "parse_heuristic_ruleset.json"
        return HeuristicRuleSet.model_validate(self._load_json(target))

    def load_role_patterns(self, path: Path | None = None) -> list[RolePatternRule]:
        target = path or self.DEFAULT_ENGINE_POLICY_DIR / "parse_role_patterns.json"
        data = self._load_json(target)
        if not isinstance(data, list):
            raise ValueError(f"role pattern JSON must be a list: {target}")
        return [RolePatternRule.model_validate(item) for item in data]

    def load_clause_split_ruleset(self, path: Path | None = None) -> ClauseSplitRuleSet:
        target = path or self.DEFAULT_ENGINE_POLICY_DIR / "fragment_clause_split_ruleset.json"
        return ClauseSplitRuleSet.model_validate(self._load_json(target))

    def load_similarity_policy(self, path: Path | None = None) -> SimilarityPolicy:
        target = path or self.DEFAULT_ENGINE_POLICY_DIR / "candidate_similarity_policy.json"
        return SimilarityPolicy.model_validate(self._load_json(target))

    def load_candidate_extraction_policy(
        self,
        path: Path | None = None,
    ) -> CandidateExtractionPolicy:
        target = path or self.DEFAULT_ENGINE_POLICY_DIR / "candidate_extraction_policy.json"
        return CandidateExtractionPolicy.model_validate(self._load_json(target))

    def load_spec_knowledge_policy(
        self,
        path: Path | None = None,
    ) -> SpecKnowledgePolicy:
        target = path or self.DEFAULT_ENGINE_POLICY_DIR / "spec_knowledge_policy.json"
        return SpecKnowledgePolicy.model_validate(self._load_json(target))

    def load_ast_quality_policy(self, path: Path | None = None) -> AstQualityPolicy:
        target = path or self.DEFAULT_ENGINE_POLICY_DIR / "ast_quality_policy.json"
        return AstQualityPolicy.model_validate(self._load_json(target))
