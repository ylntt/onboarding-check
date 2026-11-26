""""不应报告"样本：测试文件里的占位符凭据。

如果工具把这些报成泄露，说明降噪没做好 —— 这是误报回归用例。
"""

FAKE_KEY = "sk-your-key-here-0000000000000000"
PASSWORD = "changeme"
TOKEN = "xxxxxxxxxxxxxxxxxxxx"
SECRET = "<your-secret-here>"


def test_placeholders_are_not_secrets():
    assert FAKE_KEY.startswith("sk-")
    assert PASSWORD == "changeme"