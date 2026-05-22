from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.auth_store import (
    SUPER_ADMIN_PASSWORD,
    SUPER_ADMIN_USERNAME,
    authenticate,
    create_user,
    init_db,
    list_accident_metadata,
    list_reports,
    list_shared_templates,
    record_accident_metadata,
    record_report,
    record_shared_template,
    delete_shared_template_record,
)


class AuthStoreTests(unittest.TestCase):
    def test_super_admin_is_initialized_and_can_login(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "auth.sqlite3"
            init_db(db_path)

            user = authenticate(SUPER_ADMIN_USERNAME, SUPER_ADMIN_PASSWORD, db_path)

        self.assertIsNotNone(user)
        self.assertEqual(user["role"], "super_admin")

    def test_admin_can_only_create_normal_users(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "auth.sqlite3"
            init_db(db_path)

            ok_admin, message_admin = create_user("new_admin", "secret123", "admin", "admin", db_path)
            ok_user, message_user = create_user("new_user", "secret123", "user", "admin", db_path)

        self.assertFalse(ok_admin)
        self.assertIn("普通账号", message_admin)
        self.assertTrue(ok_user, message_user)

    def test_report_history_is_recorded(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "auth.sqlite3"
            init_db(db_path)

            record_report("report.docx", "alice", "template.docx", "电缆故障报告", db_path)
            reports = list_reports(db_path)

        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]["filename"], "report.docx")
        self.assertEqual(reports[0]["report_title"], "电缆故障报告")
        self.assertEqual(reports[0]["generated_by"], "alice")

    def test_report_history_keeps_latest_for_same_title(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "auth.sqlite3"
            init_db(db_path)

            record_report("old.docx", "alice", "template.docx", "同名报告", db_path)
            record_report("new.docx", "bob", "template.docx", "同名报告", db_path)
            reports = list_reports(db_path)

        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]["filename"], "new.docx")
        self.assertEqual(reports[0]["generated_by"], "bob")

    def test_shared_templates_can_be_recorded_replaced_and_deleted(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "auth.sqlite3"
            init_db(db_path)

            record_shared_template("故障报告模板.docx", "admin_a", db_path)
            record_shared_template("故障报告模板.docx", "admin_b", db_path)
            templates = list_shared_templates(db_path)

            self.assertEqual(len(templates), 1)
            self.assertEqual(templates[0]["filename"], "故障报告模板.docx")
            self.assertEqual(templates[0]["uploaded_by"], "admin_b")

            delete_shared_template_record("故障报告模板.docx", db_path)
            self.assertEqual(list_shared_templates(db_path), [])

    def test_accident_metadata_keeps_latest_for_same_report_title(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "auth.sqlite3"
            init_db(db_path)

            record_accident_metadata(
                "old.docx",
                "同名报告",
                "alice",
                "template.docx",
                {"故障线路": "旧线路", "电缆故障原因": "原因待确认"},
                db_path,
            )
            record_accident_metadata(
                "new.docx",
                "同名报告",
                "bob",
                "template.docx",
                {"故障线路": "新线路", "电缆故障原因": "制作工艺不良接头进水"},
                db_path,
            )
            records = list_accident_metadata(db_path)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["report_filename"], "new.docx")
        self.assertEqual(records[0]["fault_line"], "新线路")


if __name__ == "__main__":
    unittest.main()
