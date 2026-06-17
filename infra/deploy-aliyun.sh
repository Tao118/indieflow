#!/bin/bash
#=============================================================================
# CreatorFlow 一键部署脚本 - 阿里云 ECS (Alibaba Cloud Linux 3)
# 用法：bash deploy-aliyun.sh
#=============================================================================

set -e

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  CreatorFlow 一键部署脚本${NC}"
echo -e "${GREEN}  阿里云 ECS (Alibaba Cloud Linux 3)${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""

#---------- 检查 root 权限 ----------
if [ "$EUID" -ne 0 ]; then
  echo -e "${YELLOW}提示：建议用 root 用户执行，切换中...${NC}"
  sudo "$0" "$@"
  exit $?
fi

#---------- 1. 安装 Docker ----------
echo -e "${BLUE}[1/7] 安装 Docker...${NC}"
if command -v docker &> /dev/null; then
  echo -e "${GREEN}  ✓ Docker 已安装: $(docker --version)${NC}"
else
  dnf install -y dnf-utils
  dnf config-manager --add-repo https://mirrors.aliyun.com/docker-ce/linux/centos/docker-ce.repo
  dnf install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
  systemctl enable docker
  systemctl start docker
  echo -e "${GREEN}  ✓ Docker 安装完成: $(docker --version)${NC}"
fi

#---------- 2. 配置 Docker 镜像加速 ----------
echo -e "${BLUE}[2/7] 配置 Docker 镜像加速...${NC}"
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'EOF'
{
  "registry-mirrors": [
    "https://registry.cn-hangzhou.aliyuncs.com",
    "https://mirror.ccs.tencentyun.com"
  ],
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "100m",
    "max-file": "3"
  }
}
EOF
systemctl daemon-reload
systemctl restart docker
echo -e "${GREEN}  ✓ 镜像加速已配置${NC}"

#---------- 3. 安装 Git ----------
echo -e "${BLUE}[3/7] 安装 Git...${NC}"
dnf install -y git
echo -e "${GREEN}  ✓ Git: $(git --version)${NC}"

#---------- 4. 拉取代码 ----------
echo -e "${BLUE}[4/7] 拉取代码...${NC}"
INSTALL_DIR="/opt/indieflow"
if [ -d "$INSTALL_DIR" ]; then
  echo -e "${YELLOW}  目录已存在，更新代码...${NC}"
  cd "$INSTALL_DIR"
  git pull || echo -e "${YELLOW}  git pull 失败，使用现有代码${NC}"
else
  # 询问代码来源
  echo ""
  echo -e "${YELLOW}  请选择代码来源：${NC}"
  echo "  1) 从 GitHub 拉取（需要仓库地址）"
  echo "  2) 我稍后自己上传代码"
  echo ""
  read -p "  请输入 1 或 2: " CODE_SOURCE

  if [ "$CODE_SOURCE" = "1" ]; then
    read -p "  请输入 GitHub 仓库地址 (https://github.com/xxx/indieflow.git): " REPO_URL
    git clone "$REPO_URL" "$INSTALL_DIR"
  else
    echo -e "${YELLOW}  请稍后用 scp 上传代码到 $INSTALL_DIR${NC}"
    mkdir -p "$INSTALL_DIR"
    echo -e "${YELLOW}  上传命令（在你的本地电脑执行）：${NC}"
    echo "  scp -r ./indieflow/* root@你的服务器IP:$INSTALL_DIR/"
    echo ""
    echo -e "${RED}  代码上传后重新运行此脚本${NC}"
    exit 0
  fi
fi
cd "$INSTALL_DIR"
echo -e "${GREEN}  ✓ 代码就绪: $INSTALL_DIR${NC}"

#---------- 5. 配置环境变量 ----------
echo -e "${BLUE}[5/7] 配置环境变量...${NC}"
if [ ! -f ".env" ]; then
  cp .env.example .env
fi

# 交互式配置关键变量
echo ""
echo -e "${YELLOW}  需要配置以下关键参数（直接回车保持默认值）：${NC}"
echo ""

# 读取当前值
CURRENT_CLAUDE_KEY=$(grep "^CLAUDE_API_KEY=" .env | cut -d'=' -f2-)
CURRENT_ENCRYPTION_KEY=$(grep "^ENCRYPTION_KEY=" .env | cut -d'=' -f2-)
CURRENT_SECRET_KEY=$(grep "^SECRET_KEY=" .env | cut -d'=' -f2-)

# Claude API Key
read -p "  Claude API Key [$CURRENT_CLAUDE_KEY]: " INPUT_CLAUDE_KEY
if [ -n "$INPUT_CLAUDE_KEY" ]; then
  sed -i "s|^CLAUDE_API_KEY=.*|CLAUDE_API_KEY=$INPUT_CLAUDE_KEY|" .env
fi

# 自动生成加密密钥
if [ "$CURRENT_ENCRYPTION_KEY" = "change-this-32-byte-hex-key" ] || [ -z "$CURRENT_ENCRYPTION_KEY" ]; then
  NEW_ENC_KEY=$(openssl rand -hex 16)
  sed -i "s|^ENCRYPTION_KEY=.*|ENCRYPTION_KEY=$NEW_ENC_KEY|" .env
  echo -e "  ${GREEN}✓ 自动生成加密密钥${NC}"
fi

# 自动生成 Secret Key
if [ "$CURRENT_SECRET_KEY" = "change-this-in-production" ] || [ -z "$CURRENT_SECRET_KEY" ]; then
  NEW_SECRET=$(openssl rand -hex 16)
  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$NEW_SECRET|" .env
  echo -e "  ${GREEN}✓ 自动生成 Secret Key${NC}"
fi

# 修改数据库连接为 Docker 内部地址
sed -i "s|^DATABASE_URL=.*|DATABASE_URL=postgresql+asyncpg://creatorflow:creatorflow@postgres:5432/creatorflow|" .env
sed -i "s|^REDIS_URL=.*|REDIS_URL=redis://redis:6379/0|" .env
sed -i "s|^MILVUS_HOST=.*|MILVUS_HOST=milvus|" .env
sed -i "s|^NEXT_PUBLIC_API_URL=.*|NEXT_PUBLIC_API_URL=http://localhost:8000|" .env

echo -e "${GREEN}  ✓ 环境变量配置完成${NC}"

#---------- 6. 启动服务 ----------
echo -e "${BLUE}[6/7] 启动 Docker 服务（需要 3-5 分钟）...${NC}"
docker compose -f infra/docker-compose.yml up -d --build

echo -e "${GREEN}  ✓ 所有服务已启动${NC}"

#---------- 7. 等待健康检查 ----------
echo -e "${BLUE}[7/7] 等待服务就绪...${NC}"
echo -n "  "
for i in $(seq 1 30); do
  if curl -s http://localhost:8000/health > /dev/null 2>&1; then
    echo ""
    echo -e "${GREEN}  ✓ 后端服务就绪${NC}"
    break
  fi
  echo -n "."
  sleep 2
done

#---------- 获取公网 IP ----------
PUBLIC_IP=$(curl -s http://100.100.100.200/latest/meta-data/public-ipv4 2>/dev/null || curl -s ifconfig.me 2>/dev/null || echo "你的公网IP")

#---------- 安装 Nginx 反向代理（可选）----------
echo ""
echo -e "${YELLOW}  是否配置 Nginx 反向代理（用 80 端口访问，不用加 :3000）？${NC}"
read -p "  配置 Nginx？(y/n，默认 n): " SETUP_NGINX

if [ "$SETUP_NGINX" = "y" ] || [ "$SETUP_NGINX" = "Y" ]; then
  echo -e "${BLUE}  安装 Nginx...${NC}"
  dnf install -y nginx
  systemctl enable nginx

  # 配置 Nginx
  cat > /etc/nginx/conf.d/creatorflow.conf <<EOF
server {
    listen 80;
    server_name _;

    client_max_body_size 100m;

    # 前端
    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_cache_bypass \$http_upgrade;
    }

    # 后端 API
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    }

    # 后端文档
    location /docs {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
    }

    location /openapi.json {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
    }
}
EOF

  # 删除默认配置冲突
  rm -f /etc/nginx/default.d/*.conf 2>/dev/null || true
  
  nginx -t && systemctl restart nginx
  echo -e "${GREEN}  ✓ Nginx 配置完成${NC}"
  
  ACCESS_URL="http://$PUBLIC_IP"
else
  ACCESS_URL="http://$PUBLIC_IP:3000"
fi

#---------- 完成提示 ----------
echo ""
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  🎉 部署完成！${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo -e "${YELLOW}访问地址：${NC}"
echo -e "  前端界面：${GREEN}$ACCESS_URL${NC}"
echo -e "  后端 API：${GREEN}http://$PUBLIC_IP:8000${NC}"
echo -e "  API 文档：${GREEN}http://$PUBLIC_IP:8000/docs${NC}"
echo ""
echo -e "${YELLOW}安全组需开放端口：${NC}"
echo -e "  ${GREEN}80${NC}  - HTTP（Nginx）"
echo -e "  ${GREEN}443${NC} - HTTPS（如配 SSL）"
if [ "$SETUP_NGINX" != "y" ] && [ "$SETUP_NGINX" != "Y" ]; then
  echo -e "  ${GREEN}3000${NC} - 前端（未配 Nginx 时需要）"
  echo -e "  ${GREEN}8000${NC} - 后端 API"
fi
echo ""
echo -e "${YELLOW}常用命令：${NC}"
echo -e "  查看日志：  ${GREEN}docker compose -f infra/docker-compose.yml logs -f${NC}"
echo -e "  重启服务：  ${GREEN}docker compose -f infra/docker-compose.yml restart${NC}"
echo -e "  停止服务：  ${GREEN}docker compose -f infra/docker-compose.yml down${NC}"
echo -e "  查看状态：  ${GREEN}docker compose -f infra/docker-compose.yml ps${NC}"
echo ""
echo -e "${YELLOW}⚠️  安全提醒：${NC}"
echo -e "  1. 阿里云安全组不要开放 5432/6379/19530 端口"
echo -e "  2. 建议配置 HTTPS（阿里云免费 SSL 证书）"
echo -e "  3. 修改 SSH 默认端口 22"
echo ""
