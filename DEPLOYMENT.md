# 投资助手项目云服务器部署文档

## 一、服务器要求

- 推荐系统：**Ubuntu 20.04/22.04** 或 **CentOS 7/8**（Windows Server 也可，但推荐 Linux）
- 内存：2GB 及以上
- CPU：2核及以上
- 硬盘：20GB 及以上
- 网络：需能访问外网（用于 akshare、AI云API等）
- 端口：需开放 5000（Flask默认）、80（如用Nginx）

## 二、环境准备

### 1. 安装 Python3

```bash
sudo apt update
sudo apt install python3 python3-pip python3-venv -y
```

### 2. 安装 Node.js（如需前端本地构建，可选）

```bash
curl -fsSL https://deb.nodesource.com/setup_18.x | sudo -E bash -
sudo apt install -y nodejs
```

### 3. 安装 Git（用于拉取代码）

```bash
sudo apt install git -y
```

## 三、项目部署步骤

### 1. 拉取项目代码

```bash
cd /opt
sudo git clone <你的项目仓库地址> delivery_route_planner
cd delivery_route_planner
```

或通过 SFTP 上传本地代码到服务器 `/opt/delivery_route_planner` 目录。

### 2. 创建并激活虚拟环境

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. 安装依赖

```bash
pip install flask pandas numpy akshare openai requests
```

### 4. 配置 AI 云API密钥

在项目根目录新建 `config.py`，内容如下：

```python
QWEN_VL_API_KEY = '你的Qwen-VL云API密钥'
```

### 5. 启动 Flask 服务

如有 `app.py` 或 `invest_assistant.py`，推荐如下启动方式：

```bash
source venv/bin/activate
python app.py
```

如无 `app.py`，可在 `invest_assistant.py` 末尾添加：

```python
if __name__ == '__main__':
    from flask import Flask
    app = Flask(__name__)
    app.register_blueprint(invest_assistant_bp)
    app.run(host='0.0.0.0', port=5000, debug=True)
```

## 四、生产环境部署（推荐）

### 1. 使用 Gunicorn 启动

```bash
pip install gunicorn
source venv/bin/activate
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

### 2. 配置 Nginx 反向代理（可选）

```bash
sudo apt install nginx -y
sudo nano /etc/nginx/sites-available/invest_assistant
```

内容示例：

```
server {
    listen 80;
    server_name <你的服务器IP或域名>;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

启用配置：

```bash
sudo ln -s /etc/nginx/sites-available/invest_assistant /etc/nginx/sites-enabled/
sudo systemctl restart nginx
```

## 五、防火墙与安全

- 开放 80/5000 端口：

```bash
sudo ufw allow 80
sudo ufw allow 5000
sudo ufw enable
```

- 推荐使用 HTTPS（可用 Certbot 免费申请证书）

## 六、访问与测试

- 浏览器访问 `http://<你的服务器IP或域名>/invest-assistant/stock` 查看股票分析页面
- 访问 `http://<你的服务器IP或域名>/invest-assistant/cjzc` 查看财经早餐分析页面

## 七、常见问题

- **依赖安装失败**：检查 Python 版本，或用国内镜像 `pip install -i https://pypi.tuna.tsinghua.edu.cn/simple 包名`
- **端口未开放**：检查云服务器安全组和防火墙设置
- **AI分析不可用**：检查 `config.py` 密钥和网络
- **页面样式错乱**：确认 `static/` 和 `templates/` 文件夹完整

## 八、项目结构说明

```
delivery_route_planner/
├── app.py / invest_assistant.py
├── config.py
├── venv/
├── static/
├── templates/
├── cjzc_market_index.db
├── README.md
└── DEPLOYMENT.md
```

---

如遇问题可随时反馈！
