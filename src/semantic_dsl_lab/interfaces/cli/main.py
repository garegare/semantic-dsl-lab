import argparse
import json

from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline


def main() -> None:
    """最小の手動確認用 CLI。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["extract"])
    parser.add_argument("text")
    args = parser.parse_args()

    if args.command == "extract":
        # MVP では抽出結果をそのまま JSON で確認できれば十分。
        pipeline = ExtractionPipeline()
        result = pipeline.extract(source_ref="CLI", source_text=args.text)
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
