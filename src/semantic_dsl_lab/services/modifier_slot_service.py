from dataclasses import dataclass

from semantic_dsl_lab.models.candidate_graph import ResolvedSlot


@dataclass(frozen=True)
class ModifierRule:
    name: str
    value: str
    surfaces: tuple[str, ...]


class ModifierSlotService:
    """文面から modifier 向け resolved slot を抽出する service。"""

    FIXED_RULES: tuple[ModifierRule, ...] = (
        ModifierRule("medium", "C_CODE", ("コードで",)),
        ModifierRule("via", "C_API", ("API経由で", "APIを介して")),
        ModifierRule("using", "C_CODE", ("コードを使って", "コードを用いて")),
        ModifierRule("manner", "C_SAFELY", ("安全に",)),
        ModifierRule("purpose", "C_AUDIT", ("監査のために",)),
        ModifierRule("interface", "C_ADMIN_SCREEN", ("管理画面で",)),
        ModifierRule("location", "C_SERVER", ("サーバー上で", "サーバー上の", "サーバ側で")),
        ModifierRule("frequency", "C_PERIODICALLY", ("定期的に", "一定間隔で")),
        ModifierRule("constraint", "C_ENCRYPT", ("暗号化して", "暗号化した上で")),
    )
    DYNAMIC_SUFFIX_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("scope", ("に対して",)),
        ("sequence", ("後に",)),
        ("timing", ("前に", "時に", "際に")),
        ("condition", ("の場合に",)),
        ("purpose", ("のために",)),
    )

    @staticmethod
    def _append_slot(
        slots: list[ResolvedSlot],
        name: str,
        value: str,
        source_text: str,
        source: str,
    ) -> None:
        if any(slot.name == name and slot.value == value for slot in slots):
            return
        slots.append(
            ResolvedSlot(
                name=name,
                value=value,
                source=source,
                source_text=source_text,
                evidence_refs=[f"{source}:{name}={value}:{source_text}"],
            )
        )

    @staticmethod
    def _resolve_surface_value(
        surface: str,
        concept_surface_to_id: dict[str, str],
        result_surface_to_id: dict[str, str],
    ) -> str | None:
        if surface in concept_surface_to_id:
            return concept_surface_to_id[surface]
        if surface in result_surface_to_id:
            return result_surface_to_id[surface]
        return None

    def extract(
        self,
        text: str,
        concept_surface_to_id: dict[str, str],
        result_surface_to_id: dict[str, str],
        allowed_concept_ids: set[str] | None = None,
    ) -> tuple[list[ResolvedSlot], list[str]]:
        slots: list[ResolvedSlot] = []
        unresolved: list[str] = []
        known_concept_ids = allowed_concept_ids or set(concept_surface_to_id.values())

        for rule in self.FIXED_RULES:
            matched_surface = next((surface for surface in rule.surfaces if surface in text), None)
            if matched_surface is None:
                continue
            if rule.value not in known_concept_ids:
                unresolved.append(f"unresolved_modifier_concept:{rule.value}")
                continue
            self._append_slot(
                slots,
                rule.name,
                rule.value,
                matched_surface,
                "surface_rule",
            )

        known_surfaces = sorted(
            {**concept_surface_to_id, **result_surface_to_id}.keys(),
            key=len,
            reverse=True,
        )
        for name, suffixes in self.DYNAMIC_SUFFIX_RULES:
            for surface in known_surfaces:
                value = self._resolve_surface_value(
                    surface,
                    concept_surface_to_id,
                    result_surface_to_id,
                )
                if value is None:
                    continue
                for suffix in suffixes:
                    source_text = f"{surface}{suffix}"
                    if source_text not in text:
                        continue
                    self._append_slot(
                        slots,
                        name,
                        value,
                        source_text,
                        "dynamic_surface_rule",
                    )

        return slots, list(dict.fromkeys(unresolved))
