from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

from semantic_dsl_lab.models.diff import FragmentDiff
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.services.fragment_identity_service import FragmentIdentityService


@dataclass(frozen=True)
class _FragmentMatch:
    old_index: int
    new_index: int
    similarity: float


class FragmentDiffService:
    """Fragment 差分を文書表現差分として計算する。"""

    def compare(
        self,
        old_fragments: list[AnalysisFragment],
        new_fragments: list[AnalysisFragment],
    ) -> list[FragmentDiff]:
        diffs: list[FragmentDiff] = []
        matched_old: set[int] = set()
        matched_new: set[int] = set()

        for old_index, new_index in self._pair_exact_fingerprint(old_fragments, new_fragments):
            matched_old.add(old_index)
            matched_new.add(new_index)
            old_fragment = old_fragments[old_index]
            new_fragment = new_fragments[new_index]
            location_changed = old_fragment.heading_path != new_fragment.heading_path
            diff_type = self._exact_match_diff_type(old_fragment, new_fragment)
            diffs.append(
                FragmentDiff(
                    diff_id=f"FD-{len(diffs) + 1:03d}",
                    old_fragment_id=old_fragment.fragment_id,
                    new_fragment_id=new_fragment.fragment_id,
                    old_fragment_key=old_fragment.fragment_key,
                    new_fragment_key=new_fragment.fragment_key,
                    diff_type=diff_type,
                    content_changed=False,
                    location_changed=location_changed,
                    old_heading_path=old_fragment.heading_path,
                    new_heading_path=new_fragment.heading_path,
                    similarity=1.0,
                    evidence=[
                        "source_fingerprint_match",
                        "heading_path_changed" if location_changed else "heading_path_unchanged",
                    ],
                )
            )

        for match in self._pair_by_similarity(
            old_fragments,
            new_fragments,
            matched_old,
            matched_new,
        ):
            matched_old.add(match.old_index)
            matched_new.add(match.new_index)
            old_fragment = old_fragments[match.old_index]
            new_fragment = new_fragments[match.new_index]
            diffs.append(
                FragmentDiff(
                    diff_id=f"FD-{len(diffs) + 1:03d}",
                    old_fragment_id=old_fragment.fragment_id,
                    new_fragment_id=new_fragment.fragment_id,
                    old_fragment_key=old_fragment.fragment_key,
                    new_fragment_key=new_fragment.fragment_key,
                    diff_type="text_changed" if match.similarity >= 0.8 else "possibly_same",
                    content_changed=True,
                    location_changed=old_fragment.heading_path != new_fragment.heading_path,
                    old_heading_path=old_fragment.heading_path,
                    new_heading_path=new_fragment.heading_path,
                    similarity=match.similarity,
                    evidence=[
                        f"content_similarity:{match.similarity:.3f}",
                        *(
                            ["content_key_match"]
                            if old_fragment.content_key == new_fragment.content_key
                            else []
                        ),
                    ],
                )
            )

        for index, fragment in enumerate(old_fragments):
            if index in matched_old:
                continue
            diffs.append(
                FragmentDiff(
                    diff_id=f"FD-{len(diffs) + 1:03d}",
                    old_fragment_id=fragment.fragment_id,
                    old_fragment_key=fragment.fragment_key,
                    diff_type="removed",
                    content_changed=True,
                    location_changed=False,
                    old_heading_path=fragment.heading_path,
                    evidence=["missing_in_new_document"],
                )
            )

        for index, fragment in enumerate(new_fragments):
            if index in matched_new:
                continue
            diffs.append(
                FragmentDiff(
                    diff_id=f"FD-{len(diffs) + 1:03d}",
                    new_fragment_id=fragment.fragment_id,
                    new_fragment_key=fragment.fragment_key,
                    diff_type="added",
                    content_changed=True,
                    location_changed=False,
                    new_heading_path=fragment.heading_path,
                    evidence=["missing_in_old_document"],
                )
            )

        return diffs

    def _pair_exact_fingerprint(
        self,
        old_fragments: list[AnalysisFragment],
        new_fragments: list[AnalysisFragment],
    ) -> list[tuple[int, int]]:
        new_by_fingerprint: dict[str, list[int]] = {}
        for index, fragment in enumerate(new_fragments):
            new_by_fingerprint.setdefault(fragment.source_fingerprint, []).append(index)

        pairs: list[tuple[int, int]] = []
        for old_index, fragment in enumerate(old_fragments):
            candidates = new_by_fingerprint.get(fragment.source_fingerprint, [])
            if not candidates:
                continue
            preferred = self._best_heading_match(fragment, new_fragments, candidates)
            new_index = candidates.pop(preferred)
            pairs.append((old_index, new_index))
        return pairs

    @staticmethod
    def _exact_match_diff_type(
        old_fragment: AnalysisFragment,
        new_fragment: AnalysisFragment,
    ) -> Literal["unchanged", "moved", "heading_changed"]:
        if old_fragment.heading_path == new_fragment.heading_path:
            return "unchanged"
        if old_fragment.sequence == new_fragment.sequence:
            return "heading_changed"
        return "moved"

    @staticmethod
    def _best_heading_match(
        old_fragment: AnalysisFragment,
        new_fragments: list[AnalysisFragment],
        candidates: list[int],
    ) -> int:
        for position, index in enumerate(candidates):
            if new_fragments[index].heading_path == old_fragment.heading_path:
                return position
        return 0

    def _pair_by_similarity(
        self,
        old_fragments: list[AnalysisFragment],
        new_fragments: list[AnalysisFragment],
        matched_old: set[int],
        matched_new: set[int],
    ) -> list[_FragmentMatch]:
        candidates: list[_FragmentMatch] = []
        for old_index, old_fragment in enumerate(old_fragments):
            if old_index in matched_old:
                continue
            old_text = FragmentIdentityService.normalize_text(old_fragment.text)
            for new_index, new_fragment in enumerate(new_fragments):
                if new_index in matched_new:
                    continue
                new_text = FragmentIdentityService.normalize_text(new_fragment.text)
                similarity = SequenceMatcher(a=old_text, b=new_text).ratio()
                if old_fragment.content_key == new_fragment.content_key:
                    similarity = max(similarity, 0.95)
                if similarity >= 0.6:
                    candidates.append(_FragmentMatch(old_index, new_index, similarity))

        pairs: list[_FragmentMatch] = []
        used_old: set[int] = set()
        used_new: set[int] = set()
        for match in sorted(candidates, key=lambda item: item.similarity, reverse=True):
            if match.old_index in used_old or match.new_index in used_new:
                continue
            used_old.add(match.old_index)
            used_new.add(match.new_index)
            pairs.append(match)
        return pairs
