from semantic_dsl_lab.models.fragment import AnalysisFragment


class ParseService:
    """形態素解析器の置き換え点になる薄い解析 service。"""

    def parse(self, fragment: AnalysisFragment) -> dict[str, object]:
        """将来の形態素解析器の差し替え場所。今は最小の token 化だけ行う。"""
        tokens = fragment.text.replace("、", " ").replace("。", "").split()
        return {
            "fragment_id": fragment.fragment_id,
            "text": fragment.text,
            "tokens": tokens,
        }
