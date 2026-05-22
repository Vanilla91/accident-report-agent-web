import unittest

from frontend.helpers import unique_placeholders


class FrontendHelperTests(unittest.TestCase):
    def test_unique_placeholders_keeps_first_duplicate_key(self):
        placeholders = [
            {"key": "xxxx", "heading_context": "一、事故概况"},
            {"key": "xxxx", "heading_context": "二、原因分析"},
            {"key": "整改措施", "heading_context": "三、整改"},
        ]

        result = unique_placeholders(placeholders)

        self.assertEqual([item["key"] for item in result], ["xxxx", "整改措施"])
        self.assertEqual(result[0]["heading_context"], "一、事故概况")


if __name__ == "__main__":
    unittest.main()
