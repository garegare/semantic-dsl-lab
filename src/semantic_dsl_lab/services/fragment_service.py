import re

from semantic_dsl_lab.models.fragment import AnalysisFragment, ContextWindow, RawFragment, Span
from semantic_dsl_lab.models.profile import BaseProfile, DocumentProfile


class FragmentService:
    """入力文を raw / analysis fragment に分ける service。"""

    def create_fragments(
        self,
        source_ref: str,
        source_text: str,
        base_profile: BaseProfile,
        document_profile: DocumentProfile,
    ) -> tuple[list[RawFragment], list[AnalysisFragment]]:
        """source_text を raw_fragment と analysis_fragment に分ける。"""
        pieces = [part.strip() for part in re.split(r"(?<=。)", source_text) if part.strip()]
        raw_fragments: list[RawFragment] = []
        cursor = 0
        for index, piece in enumerate(pieces, start=1):
            # span は元文への逆引き用に必ず保持する。
            start = source_text.find(piece, cursor)
            end = start + len(piece)
            cursor = end
            raw_fragments.append(
                RawFragment(
                    fragment_id=f"F-{index:03d}",
                    source_ref=source_ref,
                    text=piece,
                    span=Span(start=start, end=end),
                    document_profile_id=document_profile.profile_id,
                    base_profile_version=base_profile.version,
                    applied_rules=[
                        rule.rule_id for rule in base_profile.rules + document_profile.rules
                    ],
                    sequence=index,
                )
            )

        analysis_fragments = [
            # MVP では 1 raw_fragment = 1 analysis_fragment とする。
            AnalysisFragment(
                fragment_id=f"AF-{index:03d}",
                source_ref=fragment.source_ref,
                text=fragment.text,
                raw_fragment_ids=[fragment.fragment_id],
                context_window=ContextWindow(
                    prev_fragment_id=(
                        raw_fragments[index - 2].fragment_id if index > 1 else None
                    ),
                    next_fragment_id=raw_fragments[index].fragment_id
                    if index < len(raw_fragments)
                    else None,
                ),
            )
            for index, fragment in enumerate(raw_fragments, start=1)
        ]
        return raw_fragments, analysis_fragments
