import unittest

from app.llm_client import _clean_caption_text, _clean_generated_text, _extract_known_field, _scope_guidance


class LlmTextCleaningTests(unittest.TestCase):
    def test_extracts_device_name_as_short_field(self):
        text = "经现场解体确认，故障设备为北海路WI006电缆井内汇源G306线中间接头。该接头为10kV交联聚乙烯绝缘电力电缆中间接头。"

        result = _extract_known_field("设备名称", text)

        self.assertEqual(result, "北海路WI006电缆井内汇源G306线中间接头")

    def test_cleans_markdown_heading_and_repeated_label(self):
        result = _clean_generated_text(
            "## 1.1 故障概况\n\n故障概况：4月27日9:02，汇源G306线发生故障跳闸。",
            "故障概况",
            "1.1 故障概况",
        )

        self.assertEqual(result, "4月27日9:02，汇源G306线发生故障跳闸。")

    def test_external_inspection_scope_guidance(self):
        self.assertIn("不要写内部解体细节", _scope_guidance("外观检查", "2.1 外观检查"))

    def test_cleans_caption_number_and_prefix(self):
        result = _clean_caption_text("图1：电缆外观检查\n说明文字", "现场照片")

        self.assertEqual(result, "电缆外观检查")

    def test_cleans_caption_placeholder_prefix(self):
        result = _clean_caption_text("p故障电缆铜屏蔽", "p故障电缆铜屏蔽")

        self.assertEqual(result, "故障电缆铜屏蔽")

    def test_fault_overview_scope_excludes_disassembly_conclusion(self):
        guidance = _scope_guidance("故障发生过程", "1.1 故障发生过程")

        self.assertIn("不要写解体检查发现", guidance)
        self.assertIn("故障原因", guidance)

    def test_disassembly_conclusion_scope_excludes_fault_evolution(self):
        guidance = _scope_guidance("解体结论", "2.3 解体结论")

        self.assertIn("不要叙述故障发生经过", guidance)
        self.assertIn("保留图题", guidance)


if __name__ == "__main__":
    unittest.main()
