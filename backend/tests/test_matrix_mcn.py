"""多账号矩阵（Task 15）与 MCN API（Task 16）单元测试。

覆盖：
- test_create_account：测试账号创建
- test_create_group：测试分组创建
- test_distribute_content：mock 平台适配器，测试内容分发
- test_matrix_overview：测试矩阵概览汇总
- test_mcn_create_org：测试 MCN 创建
- test_sign_blogger：测试签约
- test_batch_manage：mock 依赖，测试批量管理
- test_permission_check：测试权限层级（view < edit < admin）

使用 pytest + pytest-asyncio。Mock AsyncSession 与平台适配器。
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from app.services.matrix_manager import MatrixManager
from app.services.mcn_service import MCNService


# ---------------------------------------------------------------------------
# 辅助：构造 fake ORM 对象
# ---------------------------------------------------------------------------
class _FakeAccount:
    """模拟 Account ORM 对象。"""

    def __init__(
        self,
        id: UUID,
        user_id: UUID,
        platform: str = "wechat",
        account_name: str = "test_account",
        account_id: str = "platform_uid_1",
        positioning: str = "测试定位",
        follower_count: int = 1000,
        is_active: bool = True,
        access_token_encrypted: str | None = None,
        credentials_encrypted: str | None = None,
        account_status: str = "active",
        created_at=None,
        updated_at=None,
    ) -> None:
        from datetime import datetime

        self.id = id
        self.user_id = user_id
        self.platform = platform
        self.account_name = account_name
        self.account_id = account_id
        self.positioning = positioning
        self.follower_count = follower_count
        self.is_active = is_active
        self.access_token_encrypted = access_token_encrypted
        self.credentials_encrypted = credentials_encrypted
        self.account_status = account_status
        self.created_at = created_at or datetime.utcnow()
        self.updated_at = updated_at or datetime.utcnow()


class _FakeGroup:
    """模拟 AccountGroup ORM 对象。"""

    def __init__(
        self,
        id: UUID,
        user_id: UUID,
        group_name: str = "test_group",
        description: str = "",
        created_at=None,
    ) -> None:
        from datetime import datetime

        self.id = id
        self.user_id = user_id
        self.group_name = group_name
        self.description = description
        self.created_at = created_at or datetime.utcnow()


class _FakeMember:
    """模拟 AccountGroupMember ORM 对象。"""

    def __init__(self, group_id: UUID, account_id: UUID, created_at=None) -> None:
        from datetime import datetime

        self.group_id = group_id
        self.account_id = account_id
        self.created_at = created_at or datetime.utcnow()


class _FakeMetric:
    """模拟 ContentMetric ORM 对象。"""

    def __init__(
        self,
        views: int = 100,
        likes: int = 10,
        comments: int = 2,
        shares: int = 1,
        platform: str = "wechat",
    ) -> None:
        self.views = views
        self.likes = likes
        self.comments = comments
        self.shares = shares
        self.platform = platform


class _FakeOrg:
    """模拟 MCNOrganization ORM 对象。"""

    def __init__(
        self,
        id: UUID,
        name: str = "Test MCN",
        contact_email: str = "mcn@example.com",
        contact_phone: str = "13800000000",
        created_at=None,
    ) -> None:
        from datetime import datetime

        self.id = id
        self.name = name
        self.contact_email = contact_email
        self.contact_phone = contact_phone
        self.created_at = created_at or datetime.utcnow()


class _FakeMCNMember:
    """模拟 MCNMember ORM 对象。"""

    def __init__(
        self,
        id: UUID,
        mcn_id: UUID,
        user_id: UUID,
        role: str = "blogger",
        joined_at=None,
    ) -> None:
        from datetime import datetime

        self.id = id
        self.mcn_id = mcn_id
        self.user_id = user_id
        self.role = role
        self.joined_at = joined_at or datetime.utcnow()


class _FakePermission:
    """模拟 TeamPermission ORM 对象。"""

    def __init__(
        self,
        id: UUID,
        user_id: UUID,
        resource: str,
        permission: str,
        granted_by: UUID,
        granted_at=None,
    ) -> None:
        from datetime import datetime

        self.id = id
        self.user_id = user_id
        self.resource = resource
        self.permission = permission
        self.granted_by = granted_by
        self.granted_at = granted_at or datetime.utcnow()


# ---------------------------------------------------------------------------
# MatrixManager 测试
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_create_account() -> None:
    """测试账号创建：返回账号信息 dict。"""
    user_id = uuid4()
    account_id = uuid4()
    fake_account = _FakeAccount(id=account_id, user_id=user_id, platform="wechat")

    session = AsyncMock()
    manager = MatrixManager(session)
    manager.account_repo = AsyncMock()
    manager.account_repo.create = AsyncMock(return_value=fake_account)
    session.commit = AsyncMock()

    result = await manager.create_account(
        user_id=str(user_id),
        platform="wechat",
        account_name="test_account",
        positioning="测试定位",
    )

    assert result["id"] == str(account_id)
    assert result["platform"] == "wechat"
    assert result["account_name"] == "test_account"
    assert result["positioning"] == "测试定位"
    assert result["user_id"] == str(user_id)
    assert "access_token_encrypted" not in result  # 不暴露加密 token
    manager.account_repo.create.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_group() -> None:
    """测试分组创建：返回分组信息并添加成员。"""
    user_id = uuid4()
    group_id = uuid4()
    account_id_1 = uuid4()
    account_id_2 = uuid4()
    fake_group = _FakeGroup(
        id=group_id, user_id=user_id, group_name="主推组", description="主推账号分组"
    )

    session = AsyncMock()
    manager = MatrixManager(session)
    manager.group_repo = AsyncMock()
    manager.group_repo.create = AsyncMock(return_value=fake_group)
    manager.group_repo.add_member = AsyncMock(
        side_effect=lambda gid, aid: _FakeMember(group_id=gid, account_id=aid)
    )
    manager.group_repo.get_members = AsyncMock(
        return_value=[
            _FakeMember(group_id=group_id, account_id=account_id_1),
            _FakeMember(group_id=group_id, account_id=account_id_2),
        ]
    )
    session.commit = AsyncMock()

    result = await manager.create_group(
        user_id=str(user_id),
        group_name="主推组",
        account_ids=[str(account_id_1), str(account_id_2)],
        description="主推账号分组",
    )

    assert result["id"] == str(group_id)
    assert result["group_name"] == "主推组"
    assert result["description"] == "主推账号分组"
    assert result["member_count"] == 2
    assert manager.group_repo.add_member.await_count == 2
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_distribute_content() -> None:
    """测试内容分发：mock 平台适配器，验证分发结果。"""
    user_id = uuid4()
    group_id = uuid4()
    account_wechat = _FakeAccount(
        id=uuid4(), user_id=user_id, platform="wechat", is_active=True,
        access_token_encrypted="fake_wechat_token",
    )
    account_xhs = _FakeAccount(
        id=uuid4(), user_id=user_id, platform="xiaohongshu", is_active=True,
        access_token_encrypted="fake_xhs_token",
    )
    # 不活跃账号应被跳过
    account_inactive = _FakeAccount(
        id=uuid4(), user_id=user_id, platform="wechat", is_active=False,
        access_token_encrypted="fake_token",
    )
    # 不在 platforms 列表中的平台应被跳过
    account_other = _FakeAccount(
        id=uuid4(), user_id=user_id, platform="bilibili", is_active=True,
        access_token_encrypted="fake_bili_token",
    )

    session = AsyncMock()
    manager = MatrixManager(session)
    manager.account_repo = AsyncMock()
    manager.account_repo.get_by_group = AsyncMock(
        return_value=[account_wechat, account_xhs, account_inactive, account_other]
    )

    # mock 平台适配器
    wechat_adapter = AsyncMock()
    wechat_adapter.create_post = AsyncMock(
        return_value={"post_id": "wx_001", "status": "published", "url": "https://wx"}
    )
    wechat_adapter.extra_config = {}
    xhs_adapter = AsyncMock()
    xhs_adapter.create_post = AsyncMock(
        return_value={"post_id": "xhs_001", "status": "published", "url": "https://xhs"}
    )
    xhs_adapter.extra_config = {}

    fake_registry = MagicMock()
    fake_registry.get = MagicMock(
        side_effect=lambda p: {"wechat": wechat_adapter, "xiaohongshu": xhs_adapter}.get(p)
    )

    content = {"title": "测试标题", "body": "测试正文", "access_token": "tok"}

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        results = await manager.distribute_content(
            group_id=str(group_id),
            content=content,
            platforms=["wechat", "xiaohongshu"],
        )

    # 应只分发到 2 个活跃且在 platforms 列表中的账号
    assert len(results) == 2
    platforms_distributed = {r["platform"] for r in results}
    assert platforms_distributed == {"wechat", "xiaohongshu"}
    for r in results:
        assert r["status"] == "published"
        assert "result" in r
        assert r["result"]["post_id"] in ("wx_001", "xhs_001")

    wechat_adapter.create_post.assert_awaited_once()
    xhs_adapter.create_post.assert_awaited_once()


@pytest.mark.asyncio
async def test_distribute_content_adapter_not_registered() -> None:
    """适配器未注册时应优雅降级返回 error。"""
    user_id = uuid4()
    group_id = uuid4()
    account = _FakeAccount(
        id=uuid4(), user_id=user_id, platform="unknown_platform", is_active=True
    )

    session = AsyncMock()
    manager = MatrixManager(session)
    manager.account_repo = AsyncMock()
    manager.account_repo.get_by_group = AsyncMock(return_value=[account])

    fake_registry = MagicMock()
    fake_registry.get = MagicMock(return_value=None)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        results = await manager.distribute_content(
            group_id=str(group_id),
            content={"title": "x"},
            platforms=["unknown_platform"],
        )

    assert len(results) == 1
    assert results[0]["status"] == "error"
    assert "adapter not registered" in results[0]["result"]["detail"]


@pytest.mark.asyncio
async def test_distribute_content_adapter_raises() -> None:
    """适配器抛异常时应优雅降级返回 error。"""
    user_id = uuid4()
    group_id = uuid4()
    account = _FakeAccount(
        id=uuid4(), user_id=user_id, platform="wechat", is_active=True,
        access_token_encrypted="fake_token",
    )

    session = AsyncMock()
    manager = MatrixManager(session)
    manager.account_repo = AsyncMock()
    manager.account_repo.get_by_group = AsyncMock(return_value=[account])

    wechat_adapter = AsyncMock()
    wechat_adapter.create_post = AsyncMock(side_effect=RuntimeError("network error"))
    wechat_adapter.extra_config = {}

    fake_registry = MagicMock()
    fake_registry.get = MagicMock(return_value=wechat_adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        results = await manager.distribute_content(
            group_id=str(group_id),
            content={"title": "x"},
            platforms=["wechat"],
        )

    assert len(results) == 1
    assert results[0]["status"] == "error"
    assert "network error" in results[0]["result"]["detail"]


@pytest.mark.asyncio
async def test_matrix_overview() -> None:
    """测试矩阵概览汇总：账号数、粉丝数、互动率。"""
    user_id = uuid4()
    accounts = [
        _FakeAccount(id=uuid4(), user_id=user_id, platform="wechat", follower_count=1000),
        _FakeAccount(id=uuid4(), user_id=user_id, platform="xiaohongshu", follower_count=2000),
    ]
    groups = [_FakeGroup(id=uuid4(), user_id=user_id, group_name="g1")]
    metrics = [
        _FakeMetric(views=1000, likes=100, comments=20, shares=10, platform="wechat"),
        _FakeMetric(views=500, likes=50, comments=5, shares=5, platform="xiaohongshu"),
    ]

    session = AsyncMock()
    manager = MatrixManager(session)
    manager.account_repo = AsyncMock()
    manager.account_repo.get_by_user = AsyncMock(return_value=accounts)
    manager.group_repo = AsyncMock()
    manager.group_repo.get_by_user = AsyncMock(return_value=groups)
    manager.group_repo.get_members = AsyncMock(return_value=[_FakeMember(uuid4(), uuid4())])
    manager.metric_repo = AsyncMock()
    manager.metric_repo.get_by_user_range = AsyncMock(return_value=metrics)

    result = await manager.get_matrix_overview(str(user_id))

    assert result["total_accounts"] == 2
    assert result["total_followers"] == 3000
    # 互动率 = (100+20+10 + 50+5+5) / (1000+500) = 190/1500
    assert result["total_engagement"] == round(190 / 1500, 4)
    assert len(result["accounts"]) == 2
    assert len(result["groups"]) == 1
    assert result["groups"][0]["member_count"] == 1


@pytest.mark.asyncio
async def test_matrix_metrics() -> None:
    """测试矩阵指标汇总：按平台聚合。"""
    user_id = uuid4()
    accounts = [
        _FakeAccount(id=uuid4(), user_id=user_id, platform="wechat", follower_count=1000),
    ]
    metrics = [
        _FakeMetric(views=1000, likes=100, comments=20, shares=10, platform="wechat"),
        _FakeMetric(views=500, likes=50, comments=5, shares=5, platform="xiaohongshu"),
    ]

    session = AsyncMock()
    manager = MatrixManager(session)
    manager.account_repo = AsyncMock()
    manager.account_repo.get_by_user = AsyncMock(return_value=accounts)
    manager.metric_repo = AsyncMock()
    manager.metric_repo.get_by_user_range = AsyncMock(return_value=metrics)

    result = await manager.get_matrix_metrics(str(user_id), period="week")

    assert result["period"] == "week"
    assert result["total_views"] == 1500
    assert result["total_likes"] == 150
    assert result["total_comments"] == 25
    # by_platform 应包含 wechat 与 xiaohongshu
    platforms = {entry["platform"] for entry in result["by_platform"]}
    assert platforms == {"wechat", "xiaohongshu"}
    # by_account 应至少包含 wechat 账号
    assert any(entry["platform"] == "wechat" for entry in result["by_account"])


# ---------------------------------------------------------------------------
# MCNService 测试
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_mcn_create_org() -> None:
    """测试 MCN 创建：创建机构并将发起人添加为 owner。"""
    owner_id = uuid4()
    org_id = uuid4()
    fake_org = _FakeOrg(id=org_id, name="测试 MCN", contact_email="mcn@example.com")
    fake_member = _FakeMCNMember(
        id=uuid4(), mcn_id=org_id, user_id=owner_id, role="owner"
    )

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.create_org = AsyncMock(return_value=fake_org)
    service.mcn_repo.add_member = AsyncMock(return_value=fake_member)
    session.commit = AsyncMock()

    result = await service.create_organization(
        name="测试 MCN",
        contact_email="mcn@example.com",
        owner_user_id=str(owner_id),
        contact_phone="13800000000",
    )

    assert result["id"] == str(org_id)
    assert result["name"] == "测试 MCN"
    assert result["contact_email"] == "mcn@example.com"
    service.mcn_repo.create_org.assert_awaited_once()
    service.mcn_repo.add_member.assert_awaited_once()
    # 验证发起人被添加为 owner
    call_kwargs = service.mcn_repo.add_member.await_args.kwargs
    assert call_kwargs["role"] == "owner"
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_sign_blogger() -> None:
    """测试签约博主：返回成员信息。"""
    mcn_id = uuid4()
    user_id = uuid4()
    member_id = uuid4()
    fake_member = _FakeMCNMember(
        id=member_id, mcn_id=mcn_id, user_id=user_id, role="blogger"
    )

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.add_member = AsyncMock(return_value=fake_member)
    session.commit = AsyncMock()

    result = await service.sign_blogger(
        mcn_id=str(mcn_id),
        user_id=str(user_id),
    )

    assert result["id"] == str(member_id)
    assert result["mcn_id"] == str(mcn_id)
    assert result["user_id"] == str(user_id)
    assert result["role"] == "blogger"
    service.mcn_repo.add_member.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_signed_bloggers() -> None:
    """测试列出签约博主。"""
    mcn_id = uuid4()
    members = [
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4(), role="owner"),
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4(), role="blogger"),
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4(), role="blogger"),
    ]

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.get_members = AsyncMock(return_value=members)

    result = await service.list_signed_bloggers(str(mcn_id))

    assert len(result) == 3
    roles = {m["role"] for m in result}
    assert roles == {"owner", "blogger"}


@pytest.mark.asyncio
async def test_get_mcn_overview() -> None:
    """测试 MCN 概览：签约博主数、总粉丝量、总互动。"""
    mcn_id = uuid4()
    user_id_1 = uuid4()
    user_id_2 = uuid4()
    org = _FakeOrg(id=mcn_id, name="测试 MCN")
    members = [
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=user_id_1, role="blogger"),
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=user_id_2, role="blogger"),
    ]
    accounts_1 = [_FakeAccount(id=uuid4(), user_id=user_id_1, follower_count=1000)]
    accounts_2 = [_FakeAccount(id=uuid4(), user_id=user_id_2, follower_count=2000)]
    metrics_1 = [_FakeMetric(views=1000, likes=100, comments=10, shares=5, platform="wechat")]
    metrics_2 = [_FakeMetric(views=500, likes=50, comments=5, shares=5, platform="xiaohongshu")]

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.get_org = AsyncMock(return_value=org)
    service.mcn_repo.get_members = AsyncMock(return_value=members)
    service.account_repo = AsyncMock()
    service.account_repo.get_by_user = AsyncMock(side_effect=[accounts_1, accounts_2])
    service.metric_repo = AsyncMock()
    service.metric_repo.get_by_user_range = AsyncMock(side_effect=[metrics_1, metrics_2])

    result = await service.get_mcn_overview(str(mcn_id))

    assert result["mcn_id"] == str(mcn_id)
    assert result["name"] == "测试 MCN"
    assert result["blogger_count"] == 2
    assert result["total_followers"] == 3000
    # 互动率 = (100+10+5 + 50+5+5) / (1000+500) = 175/1500
    assert result["total_engagement"] == round(175 / 1500, 4)
    assert len(result["members"]) == 2


@pytest.mark.asyncio
async def test_get_mcn_overview_org_not_found() -> None:
    """MCN 不存在时应返回空概览（优雅降级）。"""
    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.get_org = AsyncMock(return_value=None)

    result = await service.get_mcn_overview(str(uuid4()))

    assert result["blogger_count"] == 0
    assert result["total_followers"] == 0
    assert result["total_engagement"] == 0.0
    assert result["members"] == []


@pytest.mark.asyncio
async def test_batch_manage_start_workflows() -> None:
    """测试批量启动工作流：mock workflow_runner。"""
    mcn_id = uuid4()
    members = [
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4()),
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4()),
    ]

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.get_members = AsyncMock(return_value=members)

    # mock workflow_runner
    workflow_runner = AsyncMock()
    workflow_runner.start = AsyncMock(side_effect=["wf_001", "wf_002"])
    service.workflow_runner = workflow_runner

    result = await service.batch_manage(
        mcn_id=str(mcn_id),
        action="start_workflows",
        params={"topic": "AI"},
    )

    assert result["action"] == "start_workflows"
    assert result["status"] == "ok"
    assert result["processed"] == 2
    assert len(result["results"]) == 2
    assert all(r["status"] == "started" for r in result["results"])
    workflow_ids = {r["workflow_id"] for r in result["results"]}
    assert workflow_ids == {"wf_001", "wf_002"}


@pytest.mark.asyncio
async def test_batch_manage_configure_rules() -> None:
    """测试批量配置规则：mock rule_configurer。"""
    mcn_id = uuid4()
    members = [
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4()),
    ]

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.get_members = AsyncMock(return_value=members)

    rule_configurer = AsyncMock()
    rule_configurer.apply = AsyncMock(return_value=None)
    service.rule_configurer = rule_configurer

    result = await service.batch_manage(
        mcn_id=str(mcn_id),
        action="configure_rules",
        params={"daily_limit": 5},
    )

    assert result["status"] == "ok"
    assert result["processed"] == 1
    assert result["results"][0]["status"] == "configured"
    rule_configurer.apply.assert_awaited_once()


@pytest.mark.asyncio
async def test_batch_manage_pull_data() -> None:
    """测试批量数据拉取：mock data_puller。"""
    mcn_id = uuid4()
    members = [
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4()),
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4()),
    ]

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.get_members = AsyncMock(return_value=members)

    data_puller = AsyncMock()
    data_puller.pull = AsyncMock(side_effect=[100, 200])
    service.data_puller = data_puller

    result = await service.batch_manage(
        mcn_id=str(mcn_id),
        action="pull_data",
        params={},
    )

    assert result["status"] == "ok"
    assert result["processed"] == 2
    records = [r["records"] for r in result["results"]]
    assert records == [100, 200]


@pytest.mark.asyncio
async def test_batch_manage_unknown_action() -> None:
    """未知 action 应返回 error 状态。"""
    mcn_id = uuid4()
    members = [
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4()),
    ]

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.get_members = AsyncMock(return_value=members)

    result = await service.batch_manage(
        mcn_id=str(mcn_id),
        action="unknown_action",
        params={},
    )

    assert result["status"] == "error"
    assert "unknown action" in result["results"][0]["detail"]


@pytest.mark.asyncio
async def test_batch_manage_runner_not_configured() -> None:
    """未注入 workflow_runner 时应优雅降级为 skipped。"""
    mcn_id = uuid4()
    members = [
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=uuid4()),
    ]

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.get_members = AsyncMock(return_value=members)
    # 不注入 workflow_runner

    result = await service.batch_manage(
        mcn_id=str(mcn_id),
        action="start_workflows",
        params={},
    )

    assert result["status"] == "ok"
    assert result["results"][0]["status"] == "skipped"
    assert "not configured" in result["results"][0]["detail"]


@pytest.mark.asyncio
async def test_batch_manage_user_ids_filter() -> None:
    """批量管理应支持 user_ids 过滤。"""
    mcn_id = uuid4()
    target_uid = uuid4()
    other_uid = uuid4()
    members = [
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=target_uid),
        _FakeMCNMember(id=uuid4(), mcn_id=mcn_id, user_id=other_uid),
    ]

    session = AsyncMock()
    service = MCNService(session)
    service.mcn_repo = AsyncMock()
    service.mcn_repo.get_members = AsyncMock(return_value=members)

    data_puller = AsyncMock()
    data_puller.pull = AsyncMock(return_value=50)
    service.data_puller = data_puller

    result = await service.batch_manage(
        mcn_id=str(mcn_id),
        action="pull_data",
        params={"user_ids": [str(target_uid)]},
    )

    # 只处理了过滤后的 1 个成员
    assert result["processed"] == 1
    assert len(result["results"]) == 1
    data_puller.pull.assert_awaited_once()


# ---------------------------------------------------------------------------
# 权限层级测试
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_permission_check_admin_satisfies_view_and_edit() -> None:
    """admin 权限应满足 view 与 edit 要求。"""
    user_id = uuid4()
    granted_by = uuid4()
    perm = _FakePermission(
        id=uuid4(),
        user_id=user_id,
        resource="matrix:overview",
        permission="admin",
        granted_by=granted_by,
    )

    session = AsyncMock()
    service = MCNService(session)
    service.permission_repo = AsyncMock()
    service.permission_repo.check = AsyncMock(return_value=perm)

    assert await service.check_permission(str(user_id), "matrix:overview", "view") is True
    assert await service.check_permission(str(user_id), "matrix:overview", "edit") is True
    assert await service.check_permission(str(user_id), "matrix:overview", "admin") is True


@pytest.mark.asyncio
async def test_permission_check_edit_satisfies_view_but_not_admin() -> None:
    """edit 权限应满足 view 但不满足 admin。"""
    user_id = uuid4()
    perm = _FakePermission(
        id=uuid4(),
        user_id=user_id,
        resource="content:draft",
        permission="edit",
        granted_by=uuid4(),
    )

    session = AsyncMock()
    service = MCNService(session)
    service.permission_repo = AsyncMock()
    service.permission_repo.check = AsyncMock(return_value=perm)

    assert await service.check_permission(str(user_id), "content:draft", "view") is True
    assert await service.check_permission(str(user_id), "content:draft", "edit") is True
    assert await service.check_permission(str(user_id), "content:draft", "admin") is False


@pytest.mark.asyncio
async def test_permission_check_view_does_not_satisfy_edit_or_admin() -> None:
    """view 权限不应满足 edit 或 admin。"""
    user_id = uuid4()
    perm = _FakePermission(
        id=uuid4(),
        user_id=user_id,
        resource="content:draft",
        permission="view",
        granted_by=uuid4(),
    )

    session = AsyncMock()
    service = MCNService(session)
    service.permission_repo = AsyncMock()
    service.permission_repo.check = AsyncMock(return_value=perm)

    assert await service.check_permission(str(user_id), "content:draft", "view") is True
    assert await service.check_permission(str(user_id), "content:draft", "edit") is False
    assert await service.check_permission(str(user_id), "content:draft", "admin") is False


@pytest.mark.asyncio
async def test_permission_check_no_permission_record() -> None:
    """无权限记录时应返回 False。"""
    session = AsyncMock()
    service = MCNService(session)
    service.permission_repo = AsyncMock()
    service.permission_repo.check = AsyncMock(return_value=None)

    assert await service.check_permission(str(uuid4()), "any:resource", "view") is False


@pytest.mark.asyncio
async def test_permission_check_invalid_required_permission() -> None:
    """未知的 required 权限应返回 False。"""
    perm = _FakePermission(
        id=uuid4(),
        user_id=uuid4(),
        resource="r",
        permission="admin",
        granted_by=uuid4(),
    )

    session = AsyncMock()
    service = MCNService(session)
    service.permission_repo = AsyncMock()
    service.permission_repo.check = AsyncMock(return_value=perm)

    assert await service.check_permission(str(uuid4()), "r", "superuser") is False


@pytest.mark.asyncio
async def test_assign_team_permission() -> None:
    """测试分配权限：返回权限记录。"""
    user_id = uuid4()
    granted_by = uuid4()
    perm_id = uuid4()
    fake_perm = _FakePermission(
        id=perm_id,
        user_id=user_id,
        resource="matrix:overview",
        permission="edit",
        granted_by=granted_by,
    )

    session = AsyncMock()
    service = MCNService(session)
    service.permission_repo = AsyncMock()
    service.permission_repo.grant = AsyncMock(return_value=fake_perm)
    session.commit = AsyncMock()

    result = await service.assign_team_permission(
        user_id=str(user_id),
        resource="matrix:overview",
        permission="edit",
        granted_by=str(granted_by),
    )

    assert result["id"] == str(perm_id)
    assert result["permission"] == "edit"
    assert result["resource"] == "matrix:overview"
    service.permission_repo.grant.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_assign_team_permission_invalid_permission() -> None:
    """非法权限值应抛 ValueError。"""
    session = AsyncMock()
    service = MCNService(session)
    service.permission_repo = AsyncMock()

    with pytest.raises(ValueError):
        await service.assign_team_permission(
            user_id=str(uuid4()),
            resource="r",
            permission="superuser",
            granted_by=str(uuid4()),
        )


# ---------------------------------------------------------------------------
# 路由注册验证
# ---------------------------------------------------------------------------
def test_matrix_router_routes_registered() -> None:
    """矩阵路由应注册所有必需端点。"""
    from app.routers.matrix import router

    paths = {route.path for route in router.routes}
    assert "/matrix/accounts" in paths
    assert "/matrix/groups" in paths
    assert "/matrix/groups/{group_id}/distribute" in paths
    assert "/matrix/overview" in paths
    assert "/matrix/metrics" in paths

    methods_by_path: dict[str, set[str]] = {}
    for route in router.routes:
        if hasattr(route, "methods") and route.methods:
            methods_by_path.setdefault(route.path, set()).update(route.methods)

    assert "POST" in methods_by_path.get("/matrix/accounts", set())
    assert "GET" in methods_by_path.get("/matrix/accounts", set())
    assert "POST" in methods_by_path.get("/matrix/groups", set())
    assert "POST" in methods_by_path.get("/matrix/groups/{group_id}/distribute", set())
    assert "GET" in methods_by_path.get("/matrix/overview", set())
    assert "GET" in methods_by_path.get("/matrix/metrics", set())


def test_mcn_router_routes_registered() -> None:
    """MCN 路由应注册所有必需端点。"""
    from app.routers.mcn import router

    paths = {route.path for route in router.routes}
    assert "/mcn/organizations" in paths
    assert "/mcn/{mcn_id}/sign" in paths
    assert "/mcn/{mcn_id}/bloggers" in paths
    assert "/mcn/{mcn_id}/overview" in paths
    assert "/mcn/{mcn_id}/batch" in paths
    assert "/mcn/permissions" in paths
    assert "/mcn/permissions/{user_id}" in paths

    methods_by_path: dict[str, set[str]] = {}
    for route in router.routes:
        if hasattr(route, "methods") and route.methods:
            methods_by_path.setdefault(route.path, set()).update(route.methods)

    assert "POST" in methods_by_path.get("/mcn/organizations", set())
    assert "POST" in methods_by_path.get("/mcn/{mcn_id}/sign", set())
    assert "GET" in methods_by_path.get("/mcn/{mcn_id}/bloggers", set())
    assert "GET" in methods_by_path.get("/mcn/{mcn_id}/overview", set())
    assert "POST" in methods_by_path.get("/mcn/{mcn_id}/batch", set())
    assert "POST" in methods_by_path.get("/mcn/permissions", set())
    assert "GET" in methods_by_path.get("/mcn/permissions/{user_id}", set())


def test_main_app_registers_matrix_and_mcn_routers() -> None:
    """主应用应注册 matrix 与 mcn 路由。"""
    from app.main import app

    paths = {route.path for route in app.routes}
    assert "/api/matrix/accounts" in paths
    assert "/api/matrix/groups" in paths
    assert "/api/matrix/groups/{group_id}/distribute" in paths
    assert "/api/matrix/overview" in paths
    assert "/api/matrix/metrics" in paths
    assert "/api/mcn/organizations" in paths
    assert "/api/mcn/{mcn_id}/sign" in paths
    assert "/api/mcn/{mcn_id}/bloggers" in paths
    assert "/api/mcn/{mcn_id}/overview" in paths
    assert "/api/mcn/{mcn_id}/batch" in paths
    assert "/api/mcn/permissions" in paths
    assert "/api/mcn/permissions/{user_id}" in paths
