"""数据隐私合规机制单元测试。

覆盖：
- test_hash_fan_id: 哈希结果为 64 字符十六进制
- test_hash_deterministic: 相同输入相同输出
- test_mask_phone: 138****1234 格式
- test_mask_email: z***@example.com 格式
- test_mask_name: 张** 格式
- test_is_mainland_storage: localhost→True、google.com→False
- test_anonymize_fan_profile: 脱敏后无原始 PII
- test_compliance_checker: mock 检查项，测试报告生成
- test_retention_policy: mock repository，测试清理逻辑

使用 pytest + pytest-asyncio。
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.privacy import PrivacyService


# ---------------------------------------------------------------------------
# 粉丝 ID 哈希
# ---------------------------------------------------------------------------
def test_hash_fan_id_returns_64_char_hex() -> None:
    """哈希结果应为 64 字符十六进制字符串。"""
    h = PrivacyService.hash_fan_id("fan_12345")
    assert isinstance(h, str)
    assert len(h) == 64
    int(h, 16)  # 校验为合法十六进制


def test_hash_deterministic() -> None:
    """相同输入应产生相同哈希。"""
    h1 = PrivacyService.hash_fan_id("fan_12345")
    h2 = PrivacyService.hash_fan_id("fan_12345")
    assert h1 == h2


def test_hash_different_inputs_produce_different_hashes() -> None:
    """不同输入应产生不同哈希。"""
    h1 = PrivacyService.hash_fan_id("fan_12345")
    h2 = PrivacyService.hash_fan_id("fan_67890")
    assert h1 != h2


def test_hash_with_salt_changes_result() -> None:
    """带盐值应改变哈希结果。"""
    h1 = PrivacyService.hash_fan_id("fan_12345", salt="creatorflow")
    h2 = PrivacyService.hash_fan_id("fan_12345", salt="other_salt")
    assert h1 != h2


def test_hash_pii_returns_64_char_hex() -> None:
    """通用 PII 哈希应返回 64 字符十六进制。"""
    h = PrivacyService.hash_pii("zhangsan@example.com")
    assert isinstance(h, str)
    assert len(h) == 64
    int(h, 16)


# ---------------------------------------------------------------------------
# 手机号脱敏
# ---------------------------------------------------------------------------
def test_mask_phone_standard_format() -> None:
    """手机号脱敏应为 138****1234 格式。"""
    assert PrivacyService.mask_phone("13812341234") == "138****1234"


def test_mask_phone_with_special_chars() -> None:
    """含特殊字符的手机号应提取数字后脱敏。"""
    assert PrivacyService.mask_phone("138-1234-1234") == "138****1234"


def test_mask_phone_short_number() -> None:
    """长度不足 7 位时全部掩码。"""
    result = PrivacyService.mask_phone("12345")
    assert "*" in result


def test_mask_phone_empty() -> None:
    """空字符串应原样返回。"""
    assert PrivacyService.mask_phone("") == ""


# ---------------------------------------------------------------------------
# 邮箱脱敏
# ---------------------------------------------------------------------------
def test_mask_email_standard_format() -> None:
    """邮箱脱敏应为 z***@example.com 格式。"""
    assert PrivacyService.mask_email("zhangsan@example.com") == "z***@example.com"


def test_mask_email_single_char_local() -> None:
    """单字符本地名应保留首字符。"""
    assert PrivacyService.mask_email("z@example.com") == "z***@example.com"


def test_mask_email_no_at_sign() -> None:
    """无 @ 符号应全部掩码。"""
    result = PrivacyService.mask_email("notanemail")
    assert "*" in result


def test_mask_email_empty() -> None:
    """空字符串应原样返回。"""
    assert PrivacyService.mask_email("") == ""


# ---------------------------------------------------------------------------
# 姓名脱敏
# ---------------------------------------------------------------------------
def test_mask_name_chinese() -> None:
    """中文姓名脱敏应为 张** 格式。"""
    assert PrivacyService.mask_name("张三丰") == "张**"


def test_mask_name_two_chars() -> None:
    """两字姓名脱敏应保留首字。"""
    assert PrivacyService.mask_name("张三") == "张*"


def test_mask_name_single_char() -> None:
    """单字姓名应掩码为 *。"""
    assert PrivacyService.mask_name("张") == "*"


def test_mask_name_empty() -> None:
    """空字符串应原样返回。"""
    assert PrivacyService.mask_name("") == ""


# ---------------------------------------------------------------------------
# 数据本地化校验
# ---------------------------------------------------------------------------
def test_is_mainland_storage_localhost() -> None:
    """localhost 应视为境内。"""
    assert PrivacyService.is_mainland_storage("localhost") is True


def test_is_mainland_storage_loopback_ip() -> None:
    """127.0.0.1 应视为境内。"""
    assert PrivacyService.is_mainland_storage("127.0.0.1") is True


def test_is_mainland_storage_full_url_localhost() -> None:
    """完整 URL 指向 localhost 应视为境内。"""
    url = "postgresql+asyncpg://user:pass@localhost:5432/db"
    assert PrivacyService.is_mainland_storage(url) is True


def test_is_mainland_storage_internal_ip_10() -> None:
    """10.x 内网 IP 应视为境内。"""
    assert PrivacyService.is_mainland_storage("10.0.0.5") is True


def test_is_mainland_storage_internal_ip_192() -> None:
    """192.168.x 内网 IP 应视为境内。"""
    assert PrivacyService.is_mainland_storage("192.168.1.100") is True


def test_is_mainland_storage_internal_ip_172() -> None:
    """172.16-31.x 内网 IP 应视为境内。"""
    assert PrivacyService.is_mainland_storage("172.16.0.1") is True


def test_is_mainland_storage_google_com() -> None:
    """google.com 应视为境外。"""
    assert PrivacyService.is_mainland_storage("google.com") is False


def test_is_mainland_storage_aws_domain() -> None:
    """AWS 域名应视为境外。"""
    url = "postgresql://user:pass@mydb.abc123.us-east-1.rds.amazonaws.com:5432/db"
    assert PrivacyService.is_mainland_storage(url) is False


def test_is_mainland_storage_overseas_tld() -> None:
    """境外顶级域名后缀应视为境外。"""
    assert PrivacyService.is_mainland_storage("mydb.supabase.co") is False


def test_is_mainland_storage_empty() -> None:
    """空字符串应视为境内（无出境风险）。"""
    assert PrivacyService.is_mainland_storage("") is True


# ---------------------------------------------------------------------------
# 跨境数据校验
# ---------------------------------------------------------------------------
def test_validate_no_cross_border_clean_data() -> None:
    """无出境标记的数据应通过校验。"""
    data = {"user_id": 1, "name": "test", "items": [{"id": 1}]}
    assert PrivacyService.validate_no_cross_border(data) is True


def test_validate_no_cross_border_with_cn_region() -> None:
    """region=CN 应通过校验。"""
    data = {"region": "CN", "payload": {"x": 1}}
    assert PrivacyService.validate_no_cross_border(data) is True


def test_validate_no_cross_border_with_us_region() -> None:
    """region=US 应不通过校验。"""
    data = {"region": "US", "payload": {"x": 1}}
    assert PrivacyService.validate_no_cross_border(data) is False


def test_validate_no_cross_border_nested() -> None:
    """嵌套结构中的出境标记应被检测。"""
    data = {"outer": {"inner": {"destination": "SG"}}}
    assert PrivacyService.validate_no_cross_border(data) is False


def test_validate_no_cross_border_in_list() -> None:
    """列表中的出境标记应被检测。"""
    data = {"items": [{"region": "CN"}, {"region": "EU"}]}
    assert PrivacyService.validate_no_cross_border(data) is False


def test_validate_no_cross_border_custom_allowed() -> None:
    """自定义允许区域列表。"""
    data = {"region": "HK"}
    assert PrivacyService.validate_no_cross_border(data, ["CN", "HK"]) is True


# ---------------------------------------------------------------------------
# 粉丝画像脱敏
# ---------------------------------------------------------------------------
def test_anonymize_fan_profile_no_raw_pii() -> None:
    """脱敏后无原始 PII。"""
    profile = {
        "fan_id": "fan_12345",
        "nickname": "张三丰",
        "location": "广东省深圳市南山区",
        "age": 28,
        "phone": "13812341234",
        "email": "zhangsan@example.com",
    }

    anonymized = PrivacyService.anonymize_fan_profile(profile)

    # fan_id 应被哈希
    assert "fan_id" not in anonymized
    assert "fan_id_hash" in anonymized
    assert len(anonymized["fan_id_hash"]) == 64

    # 原始 fan_id 不应出现在任何值中
    serialized = str(anonymized)
    assert "fan_12345" not in serialized

    # 昵称脱敏
    assert anonymized["nickname"] != "张三丰"
    assert anonymized["nickname"].startswith("张")
    assert "*" in anonymized["nickname"]

    # 位置仅保留省级
    assert anonymized["location"] == "广东省"

    # 年龄转为年龄段
    assert anonymized["age"] == "25-34"

    # 手机号脱敏
    assert anonymized["phone"] == "138****1234"

    # 邮箱脱敏
    assert anonymized["email"] == "z***@example.com"


def test_anonymize_fan_profile_preserves_original() -> None:
    """脱敏不应修改原对象。"""
    profile = {"fan_id": "fan_12345", "nickname": "张三丰"}
    PrivacyService.anonymize_fan_profile(profile)
    assert profile["fan_id"] == "fan_12345"
    assert profile["nickname"] == "张三丰"


def test_anonymize_fan_profile_age_buckets() -> None:
    """年龄应正确分段。"""
    assert PrivacyService.anonymize_fan_profile({"age": 15})["age"] == "0-17"
    assert PrivacyService.anonymize_fan_profile({"age": 20})["age"] == "18-24"
    assert PrivacyService.anonymize_fan_profile({"age": 30})["age"] == "25-34"
    assert PrivacyService.anonymize_fan_profile({"age": 40})["age"] == "35-44"
    assert PrivacyService.anonymize_fan_profile({"age": 50})["age"] == "45-54"
    assert PrivacyService.anonymize_fan_profile({"age": 60})["age"] == "55+"


def test_anonymize_fan_profile_municipality() -> None:
    """直辖市位置应保留。"""
    result = PrivacyService.anonymize_fan_profile({"location": "北京市朝阳区"})
    assert result["location"] == "北京市"


def test_anonymize_fan_profile_autonomous_region() -> None:
    """自治区位置应保留。"""
    result = PrivacyService.anonymize_fan_profile({"location": "广西壮族自治区南宁市"})
    assert result["location"] == "广西壮族自治区"


# ---------------------------------------------------------------------------
# 合规检查器
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_compliance_checker_report_generation() -> None:
    """测试合规报告生成（mock 检查项结果）。"""
    from app.services.compliance import ComplianceChecker

    checker = ComplianceChecker()
    # Mock 检查项结果
    checker._results = {
        "data_localization": True,
        "pii_hashing": True,
        "consent_mechanism": True,
        "data_minimization": True,
        "retention_policy": False,
        "cross_border_review": True,
        "deletion_rights": True,
        "access_rights": True,
    }

    report = checker.get_report()
    assert report["total"] == 8
    assert report["passed"] == 7
    assert report["failed"] == 1
    assert len(report["items"]) == 8

    # 验证 items 结构
    for item in report["items"]:
        assert "id" in item
        assert "name" in item
        assert "required" in item
        assert "passed" in item

    # 验证失败项
    failed_items = [item for item in report["items"] if not item["passed"]]
    assert len(failed_items) == 1
    assert failed_items[0]["id"] == "retention_policy"


@pytest.mark.asyncio
async def test_compliance_checker_all_pass() -> None:
    """全部通过时报告应为全绿。"""
    from app.services.compliance import ComplianceChecker

    checker = ComplianceChecker()
    checker._results = {item["id"]: True for item in ComplianceChecker.CHECKLIST}

    report = checker.get_report()
    assert report["failed"] == 0
    assert report["passed"] == report["total"]


@pytest.mark.asyncio
async def test_compliance_checker_checklist_integrity() -> None:
    """检查清单应包含所有必需项。"""
    from app.services.compliance import ComplianceChecker

    expected_ids = {
        "data_localization",
        "pii_hashing",
        "consent_mechanism",
        "data_minimization",
        "retention_policy",
        "cross_border_review",
        "deletion_rights",
        "access_rights",
    }
    actual_ids = {item["id"] for item in ComplianceChecker.CHECKLIST}
    assert actual_ids == expected_ids

    # 所有项都应为 required
    for item in ComplianceChecker.CHECKLIST:
        assert item["required"] is True


@pytest.mark.asyncio
async def test_compliance_checker_check_pii_hashing() -> None:
    """check_pii_hashing 应验证 FanProfile.fan_id_hash 字段。"""
    from app.services.compliance import ComplianceChecker

    checker = ComplianceChecker()
    result = await checker.check_pii_hashing()
    assert isinstance(result, bool)
    assert result is True  # FanProfile 模型有 fan_id_hash 字段


@pytest.mark.asyncio
async def test_compliance_checker_check_retention_policy() -> None:
    """check_retention_policy 应验证 RetentionPolicy.cleanup_expired 存在。"""
    from app.services.compliance import ComplianceChecker

    checker = ComplianceChecker()
    result = await checker.check_retention_policy()
    assert result is True


@pytest.mark.asyncio
async def test_compliance_checker_check_deletion_rights() -> None:
    """check_deletion_rights 应验证删除 API 存在。"""
    from app.services.compliance import ComplianceChecker

    checker = ComplianceChecker()
    result = await checker.check_deletion_rights()
    assert result is True


# ---------------------------------------------------------------------------
# 留存策略
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_retention_policy_cleanup_logic() -> None:
    """测试留存策略清理逻辑（mock session）。"""
    from app.workers.retention import RetentionPolicy

    # Mock session：execute 返回带 rowcount 的结果
    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.rowcount = 5
    mock_session.execute = AsyncMock(return_value=mock_result)

    policy = RetentionPolicy(session=mock_session)
    result = await policy.cleanup_expired()

    assert "deleted" in result
    deleted = result["deleted"]
    assert "content_metrics" in deleted
    assert "fan_profiles" in deleted
    assert "comments" in deleted
    assert "logs" in deleted

    # content_metrics 与 fan_profiles 应有删除调用
    assert mock_session.execute.call_count >= 2
    # 注入 session 时不应自行 commit/close
    mock_session.commit.assert_not_called()
    mock_session.close.assert_not_called()


@pytest.mark.asyncio
async def test_retention_policy_retention_days_config() -> None:
    """留存期限配置应包含所有必需表。"""
    from app.workers.retention import RetentionPolicy

    expected_keys = {"content_metrics", "fan_profiles", "comments", "logs"}
    assert set(RetentionPolicy.RETENTION_DAYS.keys()) == expected_keys
    assert RetentionPolicy.RETENTION_DAYS["content_metrics"] == 365
    assert RetentionPolicy.RETENTION_DAYS["fan_profiles"] == 730
    assert RetentionPolicy.RETENTION_DAYS["comments"] == 180
    assert RetentionPolicy.RETENTION_DAYS["logs"] == 90


@pytest.mark.asyncio
async def test_retention_policy_archive_old_data() -> None:
    """测试归档旧数据逻辑（mock session）。"""
    from app.workers.retention import RetentionPolicy

    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar.return_value = 10
    mock_session.execute = AsyncMock(return_value=mock_result)

    policy = RetentionPolicy(session=mock_session)
    result = await policy.archive_old_data(days=180)

    assert "archived" in result
    assert result["days"] == 180
    assert mock_session.execute.call_count >= 2


# ---------------------------------------------------------------------------
# 路由集成（轻量验证）
# ---------------------------------------------------------------------------
def test_privacy_router_routes_registered() -> None:
    """隐私路由应注册所有必需端点。"""
    from app.routers.privacy import router

    paths = {route.path for route in router.routes}
    # 聚合同一路径下的所有 HTTP 方法（GET/DELETE 共享 /user-data/{user_id}）
    methods_by_path: dict[str, set[str]] = {}
    for route in router.routes:
        if hasattr(route, "methods") and route.methods:
            methods_by_path.setdefault(route.path, set()).update(route.methods)

    assert "/privacy/status" in paths
    assert "/privacy/fan-hash" in paths
    assert "/privacy/user-data/{user_id}" in paths

    assert "GET" in methods_by_path.get("/privacy/status", set())
    assert "POST" in methods_by_path.get("/privacy/fan-hash", set())
    assert "DELETE" in methods_by_path.get("/privacy/user-data/{user_id}", set())
    assert "GET" in methods_by_path.get("/privacy/user-data/{user_id}", set())
