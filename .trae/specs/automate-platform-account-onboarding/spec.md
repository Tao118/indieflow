# 自动化平台账号接入 Spec

## Why
当前平台账号接入存在三个核心断层：① `access_token_encrypted` 字段名暗示加密但全链路无加密（明文落库）；② 分发时 `MatrixManager._dispatch_to_account` 从 `content.get("access_token")` 取 token，完全未从 Account 记录解密读取；③ Account 模型只有单一 `access_token_encrypted` 字段，无法存储多字段凭证（AppID/AppSecret/cookies/open_id 等）。博主需要手动获取 token 再粘贴，门槛高、易出错。需要实现自动化接入：OAuth 授权码流程、Cookie 引导导入、凭证加密存储与分发时解密使用、Token 刷新与过期检测、连接测试。

## What Changes
- **新增 OAuth 2.0 授权码流程**：公众号、微博、B站、抖音企业号支持「点击授权 → 平台回调 → 自动获取 token」，无需手动复制
- **新增 Cookie 引导导入**：小红书、B站（个人号）支持「打开登录页 → 用户登录 → 自动提取 cookies → 加密存储」
- **新增视频号扫码登录流程**：RPA 打开视频号助手 → 用户扫码 → 持久化登录态
- **修复凭证加密断层**：所有平台凭证（token/cookies/app_secret）统一使用 APIKeyManager Fernet 加密后存储，分发时解密注入适配器
- **修复分发断管断层**：`MatrixManager._dispatch_to_account` 从 Account 记录解密凭证并注入适配器，不再从 content 取明文 token
- **扩展 Account 模型**：新增 `credentials_encrypted`（JSON 加密存储多字段凭证）、`token_expires_at`（token 过期时间）、`auth_type`（oauth/cookies/qrcode）、`refresh_token_encrypted`（OAuth 刷新令牌）
- **新增 Token 刷新机制**：OAuth 平台 token 过期前自动刷新；Cookie 平台检测过期并通知博主重新登录
- **新增连接测试 API**：`POST /platforms/{platform}/test` 真正调用适配器验证凭证有效性
- **新增前端接入向导**：设置页平台卡片改为分步向导（选择平台 → 授权方式 → 授权/登录 → 验证 → 完成）
- **BREAKING**：`Account.access_token_encrypted` 字段废弃，迁移至 `credentials_encrypted`（JSON 加密）

## Impact
- Affected specs: 平台集成层（platforms/）、多账号矩阵（matrix）、设置页（settings）
- Affected code:
  - `backend/app/memory/models.py` — Account 模型扩展
  - `backend/app/memory/repositories.py` — AccountRepository 增加凭证解密方法
  - `backend/app/services/matrix_manager.py` — 修复分发时凭证注入
  - `backend/app/services/credential_manager.py` — 新增凭证加解密服务
  - `backend/app/services/oauth_flow.py` — 新增 OAuth 授权码流程
  - `backend/app/services/cookie_importer.py` — 新增 Cookie 引导导入
  - `backend/app/routers/platforms.py` — 扩展为完整平台账号路由
  - `backend/app/routers/matrix.py` — 适配新凭证模型
  - `backend/app/platforms/registry.py` — 运行时按账号注入凭证
  - `frontend/src/app/settings/page.tsx` — 平台卡片改为分步向导
  - `frontend/src/lib/api.ts` — 新增 OAuth/Cookie/Test API

## ADDED Requirements

### Requirement: OAuth 2.0 授权码流程
系统 SHALL 为支持 OAuth 2.0 的平台（公众号、微博、B站、抖音企业号）提供完整的授权码流程：博主点击「授权接入」→ 系统生成授权 URL 并跳转 → 平台回调携带 code → 系统用 code 换取 access_token + refresh_token → 加密存储 → 自动跳回设置页显示「已接入」。

#### Scenario: OAuth 授权成功
- **WHEN** 博主在设置页点击公众号「授权接入」
- **THEN** 系统生成微信开放平台授权 URL（含 redirect_uri、scope、state）
- **AND** 浏览器跳转到微信授权页
- **AND** 博主扫码确认后微信回调 `/platforms/oauth/callback?code=xxx&state=xxx`
- **AND** 系统用 code 调用微信 API 换取 access_token + refresh_token
- **AND** token 加密后存入 Account.credentials_encrypted
- **AND** 前端跳回设置页，公众号卡片显示「已接入」

#### Scenario: OAuth 授权失败
- **WHEN** 平台回调返回 error 或 code 交换失败
- **THEN** 系统记录错误日志
- **AND** 前端跳回设置页显示错误提示「授权失败：{原因}」

#### Scenario: state 校验
- **WHEN** OAuth 回调的 state 参数与发起时不匹配
- **THEN** 拒绝该回调，返回 400 错误（防 CSRF）

### Requirement: Cookie 引导导入
系统 SHALL 为无公开 API 的平台（小红书、B站个人号）提供 Cookie 引导导入：系统打开平台登录页 → 博主在浏览器中登录 → 系统自动提取 cookies → 加密存储。

#### Scenario: Cookie 导入成功
- **WHEN** 博主在小红书卡片点击「导入 Cookies」
- **THEN** 系统返回登录页 URL 和操作指引
- **AND** 博主在浏览器中登录小红书
- **AND** 博主将浏览器 cookies 复制粘贴到输入框（或通过浏览器扩展自动提取）
- **AND** 系统加密存储 cookies 到 Account.credentials_encrypted
- **AND** 卡片显示「已接入」

#### Scenario: Cookie 过期检测
- **WHEN** Agent 使用 cookies 调用小红书 API 返回 401/403
- **THEN** 系统标记 Account 状态为「凭证过期」
- **AND** 通知博主重新导入 cookies

### Requirement: 视频号扫码登录
系统 SHALL 为视频号提供 RPA 扫码登录流程：Agent 用 Playwright 打开视频号助手 → 博主扫码 → 登录态持久化。

#### Scenario: 扫码登录成功
- **WHEN** 博主在视频号卡片点击「扫码接入」
- **THEN** Agent 用 Playwright 打开 channels.weixin.qq.com
- **AND** 前端显示「请扫码」提示
- **AND** 博主用手机微信扫码确认
- **AND** Agent 检测到登录成功，提取 cookies 并加密存储
- **AND** 卡片显示「已接入」

### Requirement: 凭证加密存储与解密使用
系统 SHALL 对所有平台凭证（access_token、refresh_token、cookies、app_secret）使用 APIKeyManager Fernet 加密后存储，分发 Agent 调用适配器时从 Account 记录解密凭证并注入。

#### Scenario: 凭证加密存储
- **WHEN** 通过 OAuth/Cookie/扫码任一方式获取到凭证
- **THEN** 凭证以 JSON 序列化后使用 APIKeyManager.encrypt() 加密
- **AND** 加密后存入 Account.credentials_encrypted 字段
- **AND** 数据库中不存在明文凭证

#### Scenario: 分发时解密注入
- **WHEN** 分发 Agent 需要向某平台发布内容
- **THEN** MatrixManager 从 Account 记录读取 credentials_encrypted
- **AND** 使用 APIKeyManager.decrypt() 解密获取凭证 JSON
- **AND** 将凭证注入适配器（access_token / cookies / extra_config）
- **AND** 适配器使用注入的凭证调用平台 API

### Requirement: Token 自动刷新
系统 SHALL 对 OAuth 平台的 access_token 设置过期检测，过期前 1 小时自动使用 refresh_token 刷新。

#### Scenario: Token 自动刷新
- **WHEN** 定时任务检测到某 Account 的 token_expires_at 距当前时间不足 1 小时
- **AND** 该 Account 有 refresh_token_encrypted
- **THEN** 系统用 refresh_token 调用平台刷新 API
- **AND** 更新 credentials_encrypted 和 token_expires_at
- **AND** 记录刷新日志

#### Scenario: Token 刷新失败
- **WHEN** refresh_token 也已过期或被撤销
- **THEN** 标记 Account 状态为「需重新授权」
- **AND** 通知博主重新进行 OAuth 授权

### Requirement: 连接测试
系统 SHALL 提供连接测试 API，真正调用适配器验证凭证有效性。

#### Scenario: 测试连接成功
- **WHEN** 博主点击「测试连接」
- **THEN** 系统从 Account 解密凭证
- **AND** 调用适配器的 get_post_status 或等效只读 API
- **AND** 返回 {ok: true, message: "连接正常", account_info: {...}}

#### Scenario: 测试连接失败
- **WHEN** 凭证无效或平台 API 返回错误
- **THEN** 返回 {ok: false, message: "连接失败：{错误详情}"}
- **AND** 建议博主重新授权

### Requirement: 前端接入向导
系统 SHALL 在设置页提供分步接入向导，替代当前的单一表单。

#### Scenario: OAuth 平台向导
- **WHEN** 博主点击公众号「去接入」
- **THEN** 显示步骤 1：说明页（将跳转到微信授权页）
- **AND** 点击「开始授权」后跳转 OAuth URL
- **AND** 回调后显示步骤 2：成功页（账号信息 + 测试连接按钮）

#### Scenario: Cookie 平台向导
- **WHEN** 博主点击小红书「去接入」
- **THEN** 显示步骤 1：操作指引（打开登录页 + F12 提取 cookies 教程）
- **AND** 步骤 2：粘贴 cookies 输入框
- **AND** 步骤 3：保存并测试

## MODIFIED Requirements

### Requirement: Account 模型
Account 模型扩展为支持多字段凭证、OAuth 刷新、过期检测。

**原模型**：仅有 `access_token_encrypted` 单字段。
**新模型**：
- `credentials_encrypted: Text` — JSON 格式多字段凭证加密存储（替代 access_token_encrypted）
- `auth_type: String(16)` — 接入方式（oauth / cookies / qrcode / manual）
- `refresh_token_encrypted: Text` — OAuth 刷新令牌加密存储
- `token_expires_at: DateTime` — Token 过期时间
- `account_status: String(16)` — 账号状态（active / expired / needs_reauth / error）
- 保留：id, user_id, platform, account_name, account_id, positioning, follower_count, is_active, created_at, updated_at

### Requirement: MatrixManager 分发逻辑
`MatrixManager._dispatch_to_account` 修改为从 Account 记录解密凭证注入适配器。

**原逻辑**：`token = content.get("access_token")`（从内容 dict 取明文 token）
**新逻辑**：
1. 从 AccountRepository 获取 Account 记录
2. 检查 account_status 是否为 active
3. 解密 credentials_encrypted 获取凭证 JSON
4. 根据平台类型构造适配器参数（access_token / cookies / extra_config）
5. 注入适配器并调用 create_post

## REMOVED Requirements

### Requirement: access_token_encrypted 字段
**Reason**: 单字段无法存储多字段凭证（AppID+AppSecret、SESSDATA+bili_jct 等），迁移至 credentials_encrypted JSON。
**Migration**: 数据库迁移脚本将旧 access_token_encrypted 值转为 `{"access_token": "旧值"}` JSON 后加密存入 credentials_encrypted。
