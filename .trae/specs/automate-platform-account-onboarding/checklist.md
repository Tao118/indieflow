# Checklist

## 模型与迁移
- [x] Account 模型新增 credentials_encrypted、auth_type、refresh_token_encrypted、token_expires_at、account_status 字段
- [x] 迁移脚本可正确执行（新增字段 + 旧数据迁移）— 独立 SQLAlchemy 脚本（项目未使用 Alembic）
- [x] 旧 access_token_encrypted 数据已迁移为 credentials_encrypted Fernet 加密格式
- [x] AccountRepository.get_credentials 返回解密后的 dict
- [x] AccountRepository.update_credentials 加密后存储
- [x] AccountRepository.update_status 更新账号状态

## 凭证加解密
- [x] CredentialManager.encrypt_credentials 对 dict 做 JSON 序列化 + Fernet 加密
- [x] CredentialManager.decrypt_credentials 解密 + JSON 反序列化还原 dict
- [x] CredentialManager.mask_credentials 脱敏展示（token→***1234、cookies→已保存）
- [x] 数据库中不存在明文凭证

## OAuth 授权码流程
- [x] 公众号 OAuth authorize_url 正确生成（含 redirect_uri、scope、state）
- [x] 微博 OAuth authorize_url 正确生成
- [x] B站 OAuth authorize_url 正确生成
- [x] 抖音企业号 OAuth authorize_url 正确生成
- [x] OAuth callback 正确用 code 换取 access_token + refresh_token
- [x] state 参数校验通过（Redis 存储 state→user_id，TTL 10 分钟）
- [x] state 不匹配时拒绝回调并重定向到错误页（307 重定向到 /settings?oauth=error，浏览器 OAuth 流程的标准做法）
- [x] 获取的 token 加密存入 Account.credentials_encrypted
- [x] token_expires_at 正确设置

## Cookie 导入
- [x] parse_cookie_string 正确解析 `key=value; key2=value2` 格式
- [x] validate_cookies 调用适配器只读 API 验证有效性
- [x] cookies 加密存入 Account.credentials_encrypted
- [x] detect_cookie_expiry 正确识别 401/403/重定向登录页为过期

## 视频号扫码登录
- [x] Playwright 打开视频号助手页面
- [x] 扫码状态轮询返回 waiting/scanned/success/timeout
- [x] 登录成功后 cookies 加密存储
- [x] Playwright 不可用时优雅降级

## 平台账号路由
- [x] GET /platforms/{platform}/oauth/authorize 返回授权 URL
- [x] GET /platforms/oauth/callback 处理回调并存储凭证
- [x] POST /platforms/{platform}/cookies 接收并存储 cookies
- [x] POST /platforms/{platform}/test 真正调用适配器验证凭证
- [x] POST /platforms/shipinhao/qrcode-login 启动扫码
- [x] GET /platforms/shipinhao/qrcode-status 轮询状态
- [x] GET /platforms/accounts/{user_id} 返回账号列表（含状态与脱敏凭证）
- [x] DELETE /platforms/accounts/{account_id} 断开账号

## 分发凭证注入修复
- [x] MatrixManager._dispatch_to_account 从 Account 解密凭证
- [x] 不再从 content.get("access_token") 取明文 token
- [x] 公众号适配器收到 access_token
- [x] B站适配器收到 cookies（SESSDATA + bili_jct）
- [x] 抖音适配器收到 access_token
- [x] 小红书适配器收到 cookies
- [x] account_status 非 active 时跳过分发并告警

## Token 自动刷新
- [x] Celery 定时任务每小时扫描即将过期的 token
- [x] refresh_token 刷新成功后更新 credentials_encrypted + token_expires_at
- [x] refresh_token 失败时标记 needs_reauth
- [x] scheduler.py 注册 token 刷新定时任务

## 前端接入向导
- [x] OAuth 平台向导：说明页 → 开始授权跳转 → 回调成功页
- [x] Cookie 平台向导：操作指引 → cookies 输入 → 保存测试
- [x] 视频号向导：点击扫码 → 轮询状态 → 成功页
- [x] 账号状态展示：active（绿）、expired（黄）、needs_reauth（红）
- [x] 测试连接按钮调用 POST /platforms/{platform}/test
- [x] 断开按钮调用 DELETE /platforms/accounts/{account_id}

## 安全
- [x] 所有凭证（token/cookies/refresh_token/app_secret）均 Fernet 加密存储
- [x] API 响应中不返回明文凭证（仅返回脱敏信息）
- [x] OAuth state 防 CSRF
- [x] 凭证解密仅在 Agent 调用时发生，不记录到日志
