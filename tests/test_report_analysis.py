from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from docx import Document

from app.report_analysis import (
    build_excel_bytes,
    extract_import_fields,
    extract_report_metadata,
    get_docx_text,
    normalize_fault_cause,
)


class ReportAnalysisTests(unittest.TestCase):
    def test_extract_report_metadata_and_standardize_cause(self):
        text = (
            "解体时间：2026年5月1日\n"
            "故障线路：汇源G306线\n"
            "故障时间：2026年4月27日9时02分\n"
            "投运时间：2018年6月\n"
            "所属线路故障次数：3\n"
            "电缆运行环境：电缆井潮湿\n"
            "故障原因：中间接头制作工艺不良，运行中水汽进入接头。"
        )

        result = extract_report_metadata(text)

        self.assertEqual(result["故障线路"], "汇源G306线")
        self.assertEqual(result["电缆故障原因"], "制作工艺不良接头进水")

    def test_normalize_fault_cause_keeps_consistent_short_phrase(self):
        cause = normalize_fault_cause("施工时电缆外护套破损，电缆本体进水后绝缘击穿")

        self.assertEqual(cause, "施工时外护套破损本体进水")

    def test_extract_import_sections(self):
        text = "故障概况：线路跳闸并定位至电缆井。\n故障发生过程：保护动作后现场排查。"

        result = extract_import_fields(text)

        self.assertEqual(result["故障概况"], "线路跳闸并定位至电缆井")
        self.assertEqual(result["故障发生过程"], "保护动作后现场排查")

    def test_get_docx_text_reads_paragraphs_and_tables(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.docx"
            doc = Document()
            doc.add_paragraph("故障线路：汇源G306线")
            table = doc.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "电缆运行环境"
            table.cell(0, 1).text = "电缆井潮湿"
            doc.save(path)

            text = get_docx_text(path)

        self.assertIn("故障线路：汇源G306线", text)
        self.assertIn("电缆运行环境 电缆井潮湿", text)

    def test_build_excel_bytes_creates_xlsx_package(self):
        content = build_excel_bytes([{"报告标题": "测试报告", "故障线路": "汇源G306线"}])

        with zipfile.ZipFile(__import__("io").BytesIO(content)) as zf:
            self.assertIn("xl/worksheets/sheet1.xml", zf.namelist())


if __name__ == "__main__":
    unittest.main()
