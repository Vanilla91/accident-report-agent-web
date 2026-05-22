from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from datetime import datetime

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt
from PIL import Image
from fastapi.testclient import TestClient

from app.docx_generator import generate_report
from app.main import app
from app.docx_parser import parse_template
from app.models import PlaceholderType
from app.placeholder import classify_placeholder, make_label


class WordTemplateTests(unittest.TestCase):
    def test_parse_template_reads_tables_headers_and_footers(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "template.docx"
            doc = Document()
            doc.sections[0].header.paragraphs[0].text = "页眉 [t报告编号]"
            doc.add_paragraph("一、事故概况")
            doc.add_paragraph("[t事故经过]")
            table = doc.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "图片"
            table.cell(0, 1).text = "[p电缆外观]"
            doc.sections[0].footer.paragraphs[0].text = "页脚 [t审核人]"
            doc.save(path)

            structure = parse_template(path)

        placeholders = {p.key: p for p in structure.placeholders}
        self.assertIn("t报告编号", placeholders)
        self.assertIn("t事故经过", placeholders)
        self.assertIn("p电缆外观", placeholders)
        self.assertIn("t审核人", placeholders)
        self.assertEqual(placeholders["p电缆外观"].type, PlaceholderType.IMAGE)
        self.assertEqual(placeholders["p电缆外观"].label, "电缆外观")
        self.assertEqual(placeholders["t事故经过"].heading_context, "一、事故概况")

    def test_generate_report_replaces_tables_headers_footers_and_images(self):
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            template_path = tmp_path / "template.docx"
            image_path = tmp_path / "site.png"

            Image.new("RGB", (100, 60), color="red").save(image_path)

            doc = Document()
            doc.sections[0].header.paragraphs[0].text = "编号：[t报告编号]"
            doc.add_paragraph("一、事故概况")
            doc.add_paragraph("经过：[t事故经过]")
            table = doc.add_table(rows=1, cols=1)
            table.cell(0, 0).text = "现场：[p电缆外观]"
            doc.sections[0].footer.paragraphs[0].text = "审核：[t审核人]"
            doc.save(template_path)

            output_path = generate_report(
                template_path=template_path,
                generated_texts={
                    "t报告编号": "A-001",
                    "t事故经过": "设备运行过程中发生异常。",
                    "t审核人": "张三",
                },
                image_paths={"p电缆外观": image_path},
                output_filename="unit-test-report",
            )

            result = Document(str(output_path))

        self.assertIn("编号：A-001", result.sections[0].header.paragraphs[0].text)
        self.assertIn("经过：设备运行过程中发生异常。", result.paragraphs[1].text)
        self.assertIn("现场：", result.tables[0].cell(0, 0).text)
        self.assertNotIn("[p电缆外观]", result.tables[0].cell(0, 0).text)
        self.assertIn("审核：张三", result.sections[0].footer.paragraphs[0].text)
        captions = [
            p.text
            for p in result.tables[0].cell(0, 0).paragraphs
            if p.text.startswith("图 ")
        ]
        self.assertEqual(captions, [])

    def test_multiline_text_becomes_word_paragraphs(self):
        with TemporaryDirectory() as tmp:
            template_path = Path(tmp) / "template.docx"
            doc = Document()
            doc.add_paragraph("一、故障概况")
            doc.add_paragraph("[t故障概况]")
            doc.save(template_path)

            output_path = generate_report(
                template_path=template_path,
                generated_texts={"t故障概况": "第一段。\n\n第二段。"},
                image_paths={},
                output_filename="unit-test-multiline",
            )

            result = Document(str(output_path))

        texts = [p.text for p in result.paragraphs]
        self.assertIn("第一段。", texts)
        self.assertIn("第二段。", texts)

    def test_one_image_placeholder_accepts_multiple_images(self):
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            template_path = tmp_path / "template.docx"
            image_a = tmp_path / "a.png"
            image_b = tmp_path / "b.png"

            Image.new("RGB", (100, 60), color="red").save(image_a)
            Image.new("RGB", (100, 60), color="blue").save(image_b)

            doc = Document()
            doc.add_paragraph("一、外观检查")
            placeholder_para = doc.add_paragraph()
            placeholder_run = placeholder_para.add_run("[p外观检查]")
            placeholder_run.bold = True
            placeholder_run.font.size = Pt(14)
            doc.save(template_path)

            output_path = generate_report(
                template_path=template_path,
                generated_texts={},
                image_paths={"p外观检查": [image_a, image_b]},
                image_captions={"p外观检查": ["电缆外观检查", "绝缘层检查"]},
                output_filename="unit-test-multi-image-placeholder",
            )

            result = Document(str(output_path))

        self.assertEqual(len(result.inline_shapes), 2)
        captions = [p for p in result.paragraphs if p.text.startswith("图 ")]
        self.assertEqual([p.text for p in captions], ["图 1 电缆外观检查"])
        self.assertTrue(all(p.alignment == WD_ALIGN_PARAGRAPH.CENTER for p in captions))
        self.assertTrue(all(not (p.runs and p.runs[0].italic) for p in captions))
        self.assertTrue(captions[0].runs[0].bold)
        self.assertEqual(captions[0].runs[0].font.size, Pt(14))
        self.assertEqual(result.inline_shapes[0].width, result.inline_shapes[1].width)
        self.assertEqual(result.inline_shapes[0].height, result.inline_shapes[1].height)

    def test_prefixed_placeholders_are_classified(self):
        self.assertEqual(classify_placeholder("p电缆外观"), PlaceholderType.IMAGE)
        self.assertEqual(classify_placeholder("p绝缘层"), PlaceholderType.IMAGE)
        self.assertEqual(classify_placeholder("t线路名称"), PlaceholderType.TEXT)
        self.assertEqual(classify_placeholder("tx报告日期"), PlaceholderType.TEXT)
        self.assertEqual(make_label("tx报告日期"), "报告日期")

    def test_tx_placeholder_requires_user_input(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "template.docx"
            doc = Document()
            doc.add_paragraph("[tx报告日期]")
            doc.save(path)

            structure = parse_template(path)

        self.assertTrue(structure.placeholders[0].requires_user_input)
        self.assertEqual(structure.placeholders[0].label, "报告日期")

    def test_extra_images_are_inserted_into_heading_and_renumbered(self):
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            template_path = tmp_path / "template.docx"
            placeholder_image = tmp_path / "placeholder.png"
            extra_image = tmp_path / "extra.png"

            Image.new("RGB", (100, 60), color="red").save(placeholder_image)
            Image.new("RGB", (100, 60), color="blue").save(extra_image)

            doc = Document()
            doc.add_paragraph("一、事故概况")
            doc.add_paragraph("[p现场照片]")
            doc.add_paragraph("图1 现场照片")
            doc.add_paragraph("二、原因分析")
            doc.save(template_path)

            output_path = generate_report(
                template_path=template_path,
                generated_texts={},
                image_paths={"p现场照片": placeholder_image},
                extra_images=[{
                    "path": extra_image,
                    "title": "绝缘层破损",
                    "heading": "二、原因分析",
                }],
                output_filename="unit-test-extra-images",
            )

            result = Document(str(output_path))

        captions = [p.text for p in result.paragraphs if p.text.startswith("图 ")]
        self.assertEqual(captions, ["图 1 现场照片", "图 2 绝缘层破损"])

    def test_upload_template_endpoint_parses_docx(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "template.docx"
            doc = Document()
            doc.add_paragraph("一、事故概况")
            doc.add_paragraph("[t事故经过]")
            doc.save(path)

            client = TestClient(app)
            progress_response = client.get("/api/progress/not-found")
            with path.open("rb") as template_file:
                response = client.post(
                    "/api/upload-template",
                    files={
                        "file": (
                            "template.docx",
                            template_file,
                            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        )
                    },
                )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(progress_response.json()["status"], "unknown")
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(len(data["structure"]["placeholders"]), 1)

    def test_generate_endpoint_rejects_missing_tx_required_input(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "template.docx"
            doc = Document()
            doc.add_paragraph("[tx报告日期]")
            doc.save(path)

            client = TestClient(app)
            with path.open("rb") as template_file:
                upload_response = client.post(
                    "/api/upload-template",
                    files={
                        "file": (
                            "template.docx",
                            template_file,
                            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        )
                    },
                )
            filename = upload_response.json()["filename"]
            response = client.post(
                "/api/generate",
                data={
                    "template_filename": filename,
                    "enabled_placeholders": '["tx报告日期"]',
                    "placeholder_texts": "{}",
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("报告日期", response.text)

    def test_generate_endpoint_uses_date_and_report_title_filename(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "template.docx"
            doc = Document()
            doc.add_paragraph("[tx报告标题]")
            doc.save(path)

            client = TestClient(app)
            with path.open("rb") as template_file:
                upload_response = client.post(
                    "/api/upload-template",
                    files={
                        "file": (
                            "template.docx",
                            template_file,
                            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        )
                    },
                )
            filename = upload_response.json()["filename"]
            response = client.post(
                "/api/generate",
                data={
                    "template_filename": filename,
                    "enabled_placeholders": '["tx报告标题"]',
                    "placeholder_texts": '{"tx报告标题":"汇源G306线故障解体报告"}',
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        expected = f"{datetime.now().strftime('%Y%m%d')}_汇源G306线故障解体报告.docx"
        self.assertEqual(response.json()["output_filename"], expected)


if __name__ == "__main__":
    unittest.main()
