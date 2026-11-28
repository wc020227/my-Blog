# 留白手记服务器部署手册

以下步骤以一台有公网地址的 Ubuntu 服务器、一个博客域名和 SSH 登录权限为例。使用 Docker Compose v2 部署。示例中的 `blog.example.com`、`ubuntu` 和 `SERVER_IP` 均需换成你的值。日常发文和改资料从工作台操作，部署只用于安装、更新代码或恢复数据。

## 1. 登录并准备服务器

从自己的电脑连接服务器。

```bash
ssh ubuntu@SERVER_IP
```

在服务器上检查系统和空间。

```bash
cat /etc/os-release
free -h
df -h
```

按 Docker 官方说明为你的 Ubuntu 版本设置软件源，安装 Docker Engine 和 Compose 插件。随后在服务器上执行以下命令。当前账号如果需要 `sudo`，把本手册里的 `docker` 命令统一改为 `sudo docker`。 [Docker Engine 安装步骤](https://docs.docker.com/engine/install/ubuntu/)

```bash
docker version
docker compose version
docker info
```

在域名面板给 `blog.example.com` 添加 A 记录，指向服务器公网 IPv4。服务器拥有可用公网 IPv6 时可同时添加 AAAA。在云安全组和系统防火墙放行 TCP 80、443，并保留现有 SSH 端口的访问权限。Compose 也映射 UDP 443，开放该端口可使用 HTTP/3。

```bash
getent ahosts blog.example.com
sudo ss -ltnp
```

确认解析结果属于你的服务器，并确定 80、443 是否已被其他服务占用。这套配置由 Caddy 监听这两个端口并自动申请证书。 [Caddy 自动 HTTPS](https://caddyserver.com/docs/automatic-https)

## 2. 把源码传到服务器

如果已把源码提交到自己的 Git 仓库，可以在服务器克隆到 `~/liubai-blog`。也可以从当前的 Windows 工作区打包。以下 PowerShell 命令只选中上线需要的源码和文档。

```powershell
tar.exe -czf "$env:TEMP/liubai-source.tgz" config journal templates static docs manage.py requirements.txt Dockerfile compose.yaml Caddyfile .dockerignore .gitignore .env.example README.md
scp "$env:TEMP/liubai-source.tgz" ubuntu@SERVER_IP:liubai-source.tgz
```

在服务器解包。

```bash
mkdir -p ~/liubai-blog
tar -xzf ~/liubai-source.tgz -C ~/liubai-blog
cd ~/liubai-blog
```

`.venv`、`data` 和本机数据库不在这个源码归档里。如果你已经在本地录入了要上线的真实内容，先关掉本地运行的 Django 服务，在项目目录另打包持久数据，并把它当作第 6 节的恢复归档使用。这份归档也会带走本地站主账号及示例内容。使用过 `BLOG_DATA_DIR` 时，应把 `data` 换为实际目录。

```powershell
tar.exe -czf "$env:TEMP/liubai-local-data.tgz" -C data .
scp "$env:TEMP/liubai-local-data.tgz" ubuntu@SERVER_IP:liubai-local-data.tgz
```

## 3. 配置域名、密钥和时区

首次安装在服务器项目目录执行以下命令，保留之后生成的 `.env`。

```bash
umask 077
cp .env.example .env
openssl rand -hex 48
nano .env
```

设置 `BLOG_DOMAIN` 为实际域名，不带协议或尾部斜杠。`DJANGO_SECRET_KEY` 填入刚生成的随机值。`BLOG_TIME_ZONE` 默认是 `Asia/Hong_Kong`，归档按这个时区分月，后台定时发布也使用这个时区。把 `.env` 保存在服务器和受保护的备份中，避免随源码上传或提交到 Git。

```bash
chmod 600 .env
docker compose config --quiet
```

使用工作台 AI 写作时，在现有 `.env` 填入对应的供应商密钥和模型名。Compose 会把变量传给 Django。首次调用和常见错误见 [AI 写作教程](PORTFOLIO-AND-AI.md)。

## 4. 启动、建站主账号并验收

```bash
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 web caddy
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py check --deploy
```

第一次构建可能需要等待下载依赖。`web` 启动时自动应用数据库迁移，健康检查成功后 Caddy 才启动。`check --deploy` 可能提示 HSTS 尚未覆盖子域及未开启预加载。这份配置初始 HSTS 只针对本站主机名。

```bash
curl -fsS https://blog.example.com/healthz/
curl -fsSI https://blog.example.com/
curl -fsS https://blog.example.com/feed.xml
curl -fsS https://blog.example.com/sitemap.xml
```

`healthz` 应返回 `{"status": "ok"}`。RSS 和站点地图应包含实际 HTTPS 域名。用手机移动网络打开首页，检查样式和导航。在工作台建一篇公开文章和一篇私密笔记，再用无痕窗口逐项验证详情、搜索、归档、RSS 和站点地图。保留一份可用的 PDF 测试附件，检查站主能下载、访客只有在勾选公开后能下载。此版上线后从空库开始，通常直接录入自己的资料。

## 5. 备份数据库和附件

持久数据在 `blog_data` 卷的 `/app/data` 下，包括 `blog.sqlite3` 与 `uploads/`。下面的命令应在服务器项目目录执行。它短暂停止 `web`，将整个数据目录压缩后验证，再恢复服务。文件名按 UTC 日期生成。

```bash
(
  set -eu
  umask 077
  mkdir -p "$HOME/liubai-backups"
  archive="$HOME/liubai-backups/blog-$(date -u +%Y%m%dT%H%M%SZ).tgz"
  docker compose stop web
  trap 'docker compose start web >&2' EXIT
  docker compose run --rm --no-deps -T --entrypoint tar web -czf - -C /app/data . > "$archive.partial"
  tar -tzf "$archive.partial" > /dev/null
  mv "$archive.partial" "$archive"
  printf '%s\n' "$archive"
)
```

将完成的归档复制到服务器之外的私有备份位置。`.env` 另行保存，Caddy 的证书数据卷 `caddy_data` 可按你的备份策略另存。发布前和修改数据模型前都备份，并定期按下面的方法验证归档能恢复。

## 6. 恢复到独立数据卷

在服务器项目目录确认 `.env` 和源码版本。使用一个此前未用过的 `restore_project` 项目名，Compose 会为它创建独立的数据卷。将 `archive` 指向刚验证过的归档。以下命令只运行恢复用的一次性容器，对外站点端口仍归当前生产服务。Windows 上传的归档使用相同的步骤。

```bash
restore_project=liubai-restore-01
archive="$HOME/liubai-backups/实际文件名.tgz"
tar -tzf "$archive"
docker compose -p "$restore_project" build web
docker compose -p "$restore_project" run --rm --no-deps -T --entrypoint tar web -xzf - -C /app/data < "$archive"
docker compose -p "$restore_project" run --rm --no-deps -T web python manage.py migrate --noinput
docker compose -p "$restore_project" run --rm --no-deps -T web python manage.py shell -c 'from journal.models import Article, Profile; print("articles:", Article.objects.count(), "profiles:", Profile.objects.count())'
```

核对记录数和归档中是否有预期附件。真正切换时，停止原项目服务以释放端口，再用同一个恢复项目名启动新服务。切换后继续用 `-p "$restore_project"` 管理该实例。保留原数据卷到验证完毕。

```bash
docker compose stop caddy web
docker compose -p "$restore_project" up -d
docker compose -p "$restore_project" ps
```

从公网复查 HTTPS、登录、文章和附件下载。如果新实例启动失败，可以先停止恢复实例，再用 `docker compose up -d` 重新启动原实例。Docker 数据卷的生命周期与容器分开，执行带 `-v` 的 `docker compose down` 会移除该项目声明的数据卷。 [Docker 数据卷备份与恢复](https://docs.docker.com/engine/storage/volumes/#back-up-restore-or-migrate-data-volumes)

## 7. 更新和回滚

1. 在本机跑测试并保存当前线上代码版本。用 Git 时记录完整提交 ID。用归档部署时保留上一版源码归档和本次上传的归档。
2. 按第 5 节备份线上数据。传入本次源码和迁移，保留生产 `.env`。修改 `Caddyfile` 时，部署后需要重载运行配置。
3. 在正在使用的 Compose 项目中构建并执行迁移。若服务是恢复流程创建的，给所有 Compose 命令加上实际的 `-p` 项目参数。

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 web caddy
curl -fsS https://blog.example.com/healthz/
```

```bash
docker compose exec caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
```

上面两条 Caddy 命令用于修改了 `Caddyfile` 的情况。确认首页、工作台和本次变更涉及的功能。若新代码兼容现有数据库，可切回上一版源码并重新构建。若迁移改变了旧代码需要的表或字段，用上一版源码和升级前归档走第 6 节的恢复流程。回滚到旧备份会回到备份时点，排查时保留失败实例的数据卷和日志。

## 8. 常见故障

| 表现 | 先检查 |
| --- | --- |
| 域名打不开或证书失败 | 核对 A/AAAA、TCP 80/443 和端口占用。查看 `docker compose logs --tail=100 caddy` |
| `web` 容器启动失败、返回 502 或显示 `unhealthy` | 查看 `docker compose ps` 和 `docker compose logs --tail=100 web`。重点看密钥、迁移错误和数据卷权限 |
| Django 返回 400 | 浏览器域名应与 `BLOG_DOMAIN` 一致。改环境变量后运行 `docker compose up -d` 让容器按新配置重建 |
| 登录提交 403，或出现 HTTPS 重定向循环 | 从配置的 HTTPS 域名访问，检查 Caddy 的转发和 `BLOG_USE_REVERSE_PROXY`。排查期间保留 CSRF 校验 |
| 新 CSS 上线后没变化 | 查本次镜像是否构建成功，浏览器网络面板查看实际加载的版本化静态资源 |
| 上传返回 413 | 核对 Caddy 的 22 MB 请求上限及应用的 ZIP 20 MiB、PDF 10 MiB 限制 |
| 响应变慢或磁盘紧张 | 用 `docker stats --no-stream`、`df -h` 和 `docker system df` 确认内存、磁盘和镜像空间。先对照日志确认瓶颈 |

此配置以单站主、较低写入并发为目标。它使用一个 Gunicorn 进程和四个线程，SQLite 使用 WAL。服务器实际容量要根据 `docker stats`、请求响应和日志判断。
