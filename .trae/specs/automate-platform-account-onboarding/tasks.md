# Tasks

- [x] Task 1: 扩展 Account 模型与数据库迁移
  - [x] SubTask 1.1: Account 模型新增字段（credentials_encrypted、auth_type、refresh_token_encrypted、token_expires_at、account_status）
  - [x] SubTask 1.2: 编写 Alembic 迁移脚本（新增字段 + 旧数据迁移：access_token_encrypted → credentials_encrypted）
  - [x] SubTask 1.3: AccountRepository 新增 get_credentials（解密）、update_credentials、update_status 方法
  - [x] SubTask 1.4: 单元测试：模型字段、迁移脚本、Repository 加解密

- [x] Task 2: 实现凭证加解密服务 CredentialManager
  - [x] SubTask 2.1: 新建 backend/app/services/credential_manager.py，复用 APIKeyManager Fernet 加密
  - [x] SubTask 2.2: encrypt_credentials(credentials: dict) -> str：JSON 序列化后加密
  - [x] SubTask 2.3: decrypt_credentials(encrypted: str) -> dict：解密后 JSON 反序列化
  - [x] SubTask 2.4: mask_credentials(credentials: dict) -> dict：脱敏展示（token→***1234、cookies→已保存）
  - [x] SubTask 2.5: 单元测试：加解密往返、脱敏格式、异常处理

- [x] Task 3: 实现 OAuth 2.0 授权码流程
  - [x] SubTask 3.1: 新建 backend/app/services/oauth_flow.py，定义 OAuthFlow 基类（authorize_url、handle_callback、refresh_token）
  - [x] SubTask 3.2: 实现微信公众号 OAuthFlow（mp.weixin.qq.com，scope=snsapi_userinfo）
  - [x] SubTask 3.3: 实现微博 OAuthFlow（api.weibo.com/oauth2）
  - [x] SubTask 3.4: 实现 B站 OAuthFlow（passport.bilibili.com）
  - [x] SubTask 3.5: 实现抖音企业号 OAuthFlow（developer.toutiao.com）
  - [x] SubTask 3.6: state 生成与校验（Redis 存储 state→user_id 映射，TTL 10 分钟，防 CSRF）
  - [x] SubTask 3.7: 单元测试：各平台 authorize_url 生成、callback 处理、state 校验、refresh 逻辑

- [x] Task 4: 实现 Cookie 引导导入服务
  - [x] SubTask 4.1: 新建 backend/app/services/cookie_importer.py
  - [x] SubTask 4.2: parse_cookie_string(cookie_str: str) -> dict：解析 `key=value; key2=value2` 格式
  - [x] SubTask 4.3: validate_cookies(platform: str, cookies: dict) -> bool：调用适配器只读 API 验证 cookies 有效性
  - [x] SubTask 4.4: detect_cookie_expiry(platform: str, response: dict) -> bool：根据平台响应判断 cookies 是否过期（401/403/重定向登录页）
  - [x] SubTask 4.5: 单元测试：cookie 解析、验证、过期检测

- [x] Task 5: 实现视频号扫码登录流程
  - [x] SubTask 5.1: 在 ShipinhaoAdapter 新增 async qrcode_login() -> dict：Playwright 打开视频号助手，等待扫码完成，提取 cookies
  - [x] SubTask 5.2: 扫码状态轮询：前端轮询 `/platforms/shipinhao/qrcode-status`，返回 waiting/scanned/success/timeout
  - [x] SubTask 5.3: 登录态持久化：cookies 加密存入 Account.credentials_encrypted
  - [x] SubTask 5.4: 单元测试：mock Playwright，测试扫码流程

- [x] Task 6: 扩展平台账号路由
  - [x] SubTask 6.1: 重写 backend/app/routers/platforms.py，新增完整路由
  - [x] SubTask 6.2: GET /platforms/{platform}/oauth/authorize：生成授权 URL 并返回（前端跳转）
  - [x] SubTask 6.3: GET /platforms/oauth/callback：处理 OAuth 回调（code→token→加密存储）
  - [x] SubTask 6.4: POST /platforms/{platform}/cookies：接收 cookies 字符串，解析+验证+加密存储
  - [x] SubTask 6.5: POST /platforms/{platform}/test：从 Account 解密凭证，调用适配器验证
  - [x] SubTask 6.6: POST /platforms/shipinhao/qrcode-login：启动扫码登录流程
  - [x] SubTask 6.7: GET /platforms/shipinhao/qrcode-status：轮询扫码状态
  - [x] SubTask 6.8: GET /platforms/accounts/{user_id}：列出博主所有平台账号（含状态与脱敏凭证）
  - [x] SubTask 6.9: DELETE /platforms/accounts/{account_id}：断开平台账号（删除凭证）
  - [x] SubTask 6.10: 单元测试：各路由端点 mock 依赖测试

- [x] Task 7: 修复 MatrixManager 分发凭证注入
  - [x] SubTask 7.1: 修改 _dispatch_to_account：从 Account 记录解密凭证，不再从 content.get("access_token") 取
  - [x] SubTask 7.2: 根据平台类型构造适配器参数（wechat→access_token、bilibili→cookies、douyin→access_token+browser）
  - [x] SubTask 7.3: 检查 account_status，非 active 状态跳过分发并记录告警
  - [x] SubTask 7.4: 适配器运行时注入：registry.get(platform) 获取适配器后，通过方法参数注入凭证
  - [x] SubTask 7.5: 单元测试：mock Account + CredentialManager，测试凭证注入链路

- [x] Task 8: 实现 Token 自动刷新定时任务
  - [x] SubTask 8.1: 新建 backend/app/workers/token_refresh.py
  - [x] SubTask 8.2: Celery 定时任务：每小时扫描 token_expires_at 距当前不足 1 小时的 Account
  - [x] SubTask 8.3: 调用对应平台 OAuthFlow.refresh_token 刷新凭证
  - [x] SubTask 8.4: 刷新成功更新 credentials_encrypted + token_expires_at；失败标记 needs_reauth
  - [x] SubTask 8.5: 在 scheduler.py 注册定时任务（每小时执行）
  - [x] SubTask 8.6: 单元测试：mock OAuthFlow，测试刷新逻辑与状态更新

- [x] Task 9: 前端平台接入向导
  - [x] SubTask 9.1: frontend/src/lib/api.ts 新增 platformAuthAPI（oauth/authorize、oauth/callback、cookies、test、qrcode-login、qrcode-status）
  - [x] SubTask 9.2: 重写 settings/page.tsx 平台账号区域为分步向导组件
  - [x] SubTask 9.3: OAuth 平台向导：说明页 → 「开始授权」跳转 → 回调后成功页
  - [x] SubTask 9.4: Cookie 平台向导：操作指引 → cookies 输入框 → 保存测试
  - [x] SubTask 9.5: 视频号向导：点击扫码 → 轮询状态 → 成功页
  - [x] SubTask 9.6: 账号状态展示：active（绿）、expired（黄）、needs_reauth（红）
  - [x] SubTask 9.7: 测试连接按钮 + 断开按钮

# Task Dependencies
- [Task 2] depends on [Task 1]（CredentialManager 需要新模型字段）
- [Task 3] depends on [Task 2]（OAuth 流程需要 CredentialManager 加密）
- [Task 4] depends on [Task 2]（Cookie 导入需要 CredentialManager 加密）
- [Task 5] depends on [Task 2]（扫码登录需要 CredentialManager 加密）
- [Task 6] depends on [Task 3, 4, 5]（路由层调用各服务）
- [Task 7] depends on [Task 1, 2]（分发修复需要新模型 + CredentialManager）
- [Task 8] depends on [Task 3]（Token 刷新需要 OAuthFlow）
- [Task 9] depends on [Task 6]（前端向导调用后端路由）
- [Task 1] 与 [Task 2] 可并行启动
