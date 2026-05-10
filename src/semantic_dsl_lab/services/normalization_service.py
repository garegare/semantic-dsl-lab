import re
from pathlib import Path

from semantic_dsl_lab.models.normalization import (
    NormalizationCluster,
    NormalizationForm,
    NormalizationTarget,
)
from semantic_dsl_lab.repositories.normalization_repository import NormalizationRepository


class NormalizationService:
    """cross-layer 名寄せ cluster を引く service。"""

    TARGETS: tuple[NormalizationTarget, ...] = (
        "concept",
        "result",
        "template",
        "profile",
        "extract",
    )

    def __init__(
        self,
        clusters: list[NormalizationCluster] | None = None,
        *,
        normalization_path: Path | None = None,
        normalization_repository: NormalizationRepository | None = None,
    ) -> None:
        repository = normalization_repository or NormalizationRepository()
        self.clusters = clusters or repository.load(normalization_path)
        self.cluster_by_id = {cluster.cluster_id: cluster for cluster in self.clusters}
        self.clusters_by_target: dict[NormalizationTarget, list[NormalizationCluster]] = {
            target: [] for target in self.TARGETS
        }
        for cluster in self.clusters:
            for target in cluster.targets:
                self.clusters_by_target[target].append(cluster)

    @staticmethod
    def _normalize_key(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    @staticmethod
    def _dedupe_preserve(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))

    @classmethod
    def _cluster_surfaces(cls, cluster: NormalizationCluster) -> list[str]:
        return cls._dedupe_preserve(
            [
                cluster.canonical,
                *cluster.aliases,
                cluster.action_canonical or "",
                cluster.result_canonical or "",
            ]
        )

    def find_cluster(
        self,
        text: str,
        target: NormalizationTarget,
    ) -> NormalizationCluster | None:
        normalized_text = self._normalize_key(text)
        if not normalized_text:
            return None
        for cluster in self.clusters_by_target[target]:
            if normalized_text in {
                self._normalize_key(surface) for surface in self._cluster_surfaces(cluster)
            }:
                return cluster
        return None

    def normalize_surface(
        self,
        text: str,
        target: NormalizationTarget,
        *,
        form: NormalizationForm = "canonical",
    ) -> str:
        cluster = self.find_cluster(text, target)
        if cluster is None:
            return text.strip()
        if form == "action":
            return cluster.action_canonical or cluster.canonical
        if form == "result":
            return cluster.result_canonical or cluster.canonical
        return cluster.canonical

    def cluster_id_for_surface(
        self,
        text: str,
        target: NormalizationTarget,
    ) -> str | None:
        cluster = self.find_cluster(text, target)
        return None if cluster is None else cluster.cluster_id

    def get_cluster(self, cluster_id: str | None) -> NormalizationCluster | None:
        if cluster_id is None:
            return None
        return self.cluster_by_id.get(cluster_id)

    def expand_aliases(
        self,
        surfaces: list[str],
        target: NormalizationTarget,
    ) -> list[str]:
        expanded = self._dedupe_preserve(surfaces)
        normalized_inputs = {
            self._normalize_key(surface) for surface in surfaces if self._normalize_key(surface)
        }
        for cluster in self.clusters_by_target[target]:
            cluster_surfaces = self._cluster_surfaces(cluster)
            normalized_cluster_surfaces = {
                self._normalize_key(surface) for surface in cluster_surfaces if surface
            }
            if not normalized_inputs.intersection(normalized_cluster_surfaces):
                continue
            expanded.extend(cluster_surfaces)
        return self._dedupe_preserve(expanded)

    def bridge_action_to_result(self, text: str) -> str | None:
        for target in ("concept", "extract"):
            cluster = self.find_cluster(text, target)
            if cluster is not None and cluster.result_canonical is not None:
                return cluster.result_canonical
        return None

    def bridge_result_to_action(self, text: str) -> str | None:
        for target in ("result", "extract"):
            cluster = self.find_cluster(text, target)
            if cluster is not None and cluster.action_canonical is not None:
                return cluster.action_canonical
        return None
