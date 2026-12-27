# 让所有人都能访问 · 部署说明

本项目现在是只监听 `127.0.0.1:8765` 的本地网页。`127.0.0.1` 表示“只有运行服务的这台电脑自己”，所以把本地地址发给别人一定打不开。

要让朋友、同事或客户通过一个网址访问，需要把程序部署到公网服务器。代码已经准备好容器配置，**运行不需要安装任何第三方 Python 包**。

## 方案一：Render 托管（最省事，适合先分享演示）

Render 可以从代码仓库自动构建 Docker 容器，并提供 `https://` 公网地址，不用自己维护服务器。

1. 注册 GitHub，新建一个仓库，把本项目根目录下的文件上传进去。至少需要：

   ```text
   server.py
   Dockerfile
   render.yaml
   agent/
   data/
   web/
   ```

2. 注册并登录 [Render](https://render.com/)，选择 **New → Blueprint**，连接刚才的 GitHub 仓库。Render 会读取 [render.yaml](<render.yaml>)，创建一个免费 Docker Web Service。

   如果手动创建，也可以选 **New → Web Service**，Runtime 选 **Docker**，根目录保持项目根目录，健康检查路径填 `/api/health`。

3. 等待构建完成，Render 会给一个类似 `https://你的服务名.onrender.com` 的地址。这个地址就是任何人、任何设备都能打开的公网网址。

部署后的服务会自动读取平台提供的 `PORT` 环境变量并监听 `0.0.0.0`。不需要把你的 DeepSeek 密钥填进去，默认本地规则引擎即可完整使用。

注意：

- 免费实例空闲一段时间会休眠，下一位访客首次打开可能要等冷启动；配额和休眠规则以 Render 当前官网为准。
- 从中国大陆访问境外托管平台的速度和稳定性不保证；正式面向大陆用户建议选境内或香港/新加坡服务器。
- 每个访客的最近会话只保存在自己的浏览器 `localStorage`，不会上传到服务器，也不会互相看到。
- 不要一开始就给公网服务配置大模型密钥：当前版本没有账号与接口限流，公开的 AI 接口可能被滥用消耗额度。

## 方案二：自己的云服务器 / VPS（长期稳定）

准备一台带公网 IP 的 Linux 云服务器，安装 Docker，把项目上传到服务器后执行：

```bash
docker build -t lingnan-trip-agent .
docker run -d --name lingnan-trip-agent -p 8765:8765 --restart unless-stopped lingnan-trip-agent
```

或使用附带编排文件：

```bash
docker compose up -d --build
```

然后在云厂商控制台的**防火墙 / 安全组**放行 TCP `8765`，别人就能访问：

```text
http://你的公网IP:8765
```

正式使用建议再绑定域名，用 Caddy 或 Nginx 反向代理并自动配置 HTTPS，这样访问地址就是 `https://你的域名`，不用在网址里带端口。

- 中国大陆地域的服务器对外提供网站服务通常涉及 ICP 备案，购买前请查看云厂商当前规则。
- 只想尽快给海外或港澳朋友演示，可选香港、新加坡等低延迟地域。
- 这是单进程演示级服务，没有账号、限流、管理后台和数据库；正式商用前应按访问量加固。

## 方案三：先临时开一条公网隧道（只适合自己演示）

临时分享可以在自己的电脑上运行 Cloudflare Tunnel，把本机端口临时映射成公网地址：

```powershell
# 先从 Cloudflare 官方发布页安装 cloudflared，然后在本项目目录执行
cloudflared tunnel --url http://127.0.0.1:8765
```

终端会打印一个临时的 `https://….trycloudflare.com` 地址，把它发给别人即可。

如果 Cloudflare 临时分配接口限流，也可以直接用 Windows 自带的 OpenSSH 通过 localhost.run 开临时隧道：

```powershell
ssh -T -o StrictHostKeyChecking=accept-new -R 80:127.0.0.1:8765 nokey@localhost.run
```

连接成功后终端会打印一个临时的 `https://….lhr.life` 地址。注意这里要写 `127.0.0.1:8765`，不要写 `localhost:8765`，否则可能先解析到 IPv6 回环地址而连不上只监听 IPv4 的本地服务。免费隧道可能限速、延迟或定期更换域名。

这种方式不需要云服务器，但限制明显：

- 你的电脑和本地服务必须一直开着；
- 地址是随机临时的，关掉隧道就失效；
- 不适合长期、正式或商业使用，也不要处理敏感数据。

当前工作区没有安装 `cloudflared`、`ngrok` 或 Docker；云托管发布还需要你的 GitHub / Render 等账号，因此尚未生成公网网址。

## 检查部署是否成功

部署完成后，用手机使用移动网络（不要连同一 Wi-Fi）打开公网网址，或访问：

```text
https://你的公网地址/api/health
```

正常应返回类似：

```json
{"ok": true, "service": "lingnan-trip-agent", "version": "1.0.0"}
```

本地回归测试仍可运行：

```powershell
py -3 -m unittest discover -s tests -v
```
