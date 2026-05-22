import unittest

from pathlib import Path

from app.router import _infer_report_title, _parse_uploaded_image_stem, _safe_filename_part


class DummyPlaceholder:
    def __init__(self, key, label):
        self.key = key
        self.label = label


class DummyStructure:
    def __init__(self, placeholders):
        self.placeholders = placeholders


class RouterHelperTests(unittest.TestCase):
    def test_parse_uploaded_image_stem_with_placeholder_index_and_original_name(self):
        result = _parse_uploaded_image_stem("p故障电缆铜屏蔽__1__现场图")

        self.assertEqual(result, ("p故障电缆铜屏蔽", 2, "现场图"))

    def test_parse_uploaded_image_stem_fallback(self):
        result = _parse_uploaded_image_stem("p故障电缆铜屏蔽")

        self.assertEqual(result, ("p故障电缆铜屏蔽", None, "p故障电缆铜屏蔽"))

    def test_safe_filename_part_removes_invalid_characters(self):
        result = _safe_filename_part("  A/B:C*报告  ")

        self.assertEqual(result, "ABC报告")

    def test_infer_report_title_prefers_title_placeholder(self):
        structure = DummyStructure([DummyPlaceholder("tx报告标题", "报告标题")])

        result = _infer_report_title(
            structure,
            generated_texts={},
            user_texts={"tx报告标题": "汇源G306线故障解体报告"},
            template_path=Path("template.docx"),
        )

        self.assertEqual(result, "汇源G306线故障解体报告")


if __name__ == "__main__":
    unittest.main()
