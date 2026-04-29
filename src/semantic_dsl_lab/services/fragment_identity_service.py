from __future__ import annotations

import hashlib
import re


class FragmentIdentityService:
    """fragment matching 用の安定 metadata を生成する。"""

    PUNCTUATION_RE = re.compile(r"[、。,.!?:;()\[\]{}「」『』【】\-_/]")

    @staticmethod
    def normalize_text(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    @classmethod
    def build_source_fingerprint(cls, text: str) -> str:
        normalized = cls.normalize_text(text)
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @classmethod
    def build_content_key(cls, text: str) -> str:
        normalized = cls.normalize_text(text)
        compact = cls.PUNCTUATION_RE.sub("", normalized)
        compact = re.sub(r"\s+", "", compact)
        return hashlib.sha256(compact.encode("utf-8")).hexdigest()

    @classmethod
    def build_location_key(cls, heading_path: list[str], sequence: int) -> str:
        normalized_path = [cls.normalize_text(item) for item in heading_path]
        payload = "|".join([*normalized_path, str(sequence)])
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @classmethod
    def build_fragment_key(cls, fragment_kind: str, content_key: str) -> str:
        payload = f"{fragment_kind}:{content_key}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
