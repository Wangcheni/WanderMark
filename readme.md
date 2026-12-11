# WanderMark

> 创建时间：2026-12-10 10:55:50 +0800
>
> 最近更新：2026-12-11 15:52:00 +0800

## 1. 项目简介

WanderMark 是一款本机运行的个人探索地图，用于记录去过的店铺、公园和景区。它支持附近搜索、平面与立体地图、手绘带批注的路线、图片日志、区域离线包和 SVG 导出。GPS 实时记录安排在后续版本。

## 2. 项目架构

| 模块 | 职责 |
|---|---|
| `templates/`、`static/wandermark/` | 地图、地点和路线工作台，以及 Markdown 日志和表单。 |
| `wandermark/` | Django 会话登录、地点搜索代理、数据接口、Markdown 渲染、图片处理和 SQLite 迁移。 |
| `Dockerfile`、`scripts/install_map_assets.py` | 从软件镜像源构建镜像，校验地图静态资源，以 Waitress 启动服务。 |

## 3. 核心接口

地图页通过同源 JSON 接口管理地点和路线。写入需要登录会话和 CSRF 校验。

## 4. 环境与依赖

宿主机需要 Docker Engine。应用使用 Python 3.12、Django 5.2 LTS、SQLite、MapLibre GL JS 和 Pillow。默认使用 DaoCloud 的 Python 镜像、清华 PyPI 镜像和 npmmirror。

## 5. 使用方法

发布后可克隆 `v0.1.0` 的源码。将 `YOUR_GITHUB_USERNAME` 换成仓库所有者的用户名。

```bash
git clone --branch v0.1.0 --depth 1 https://github.com/YOUR_GITHUB_USERNAME/WanderMark.git
cd WanderMark
```

在项目目录构建并启动容器。容器会在启动时执行数据库迁移。

```bash
docker build -t wandermark:v0.1.0 .
docker run -d --name wandermark --restart unless-stopped \
  -p 127.0.0.1:8000:8000 -v wandermark-data:/data wandermark:v0.1.0
```

如果需要从其他设备访问，启动时将 `-p 127.0.0.1:8000:8000` 换成 `-p 0.0.0.0:8000:8000`，并在镜像名前添加 `-e WANDERMARK_ALLOWED_HOSTS=192.168.1.50`。将示例地址替换成宿主机局域网 IP。多个 IP 用逗号分隔，IP 后不附带端口。同一局域网内的设备可打开 `http://宿主机IP:8000/`。

用 `docker ps --filter name=wandermark` 查看容器状态。新数据卷显示 `healthy` 后创建本机账号。复用现有数据卷时可继续用原账号。

```bash
docker exec -it wandermark python manage.py create_local_user explorer
```

按提示设置账号密码后，在本机浏览器打开 [127.0.0.1:8000](http://127.0.0.1:8000)。`wandermark-data` 卷保存 SQLite、会话和签名密钥。日常重启用 `docker restart wandermark`，查看日志用 `docker logs wandermark`。升级镜像时，用新版镜像重建容器并挂载同一个数据卷。

在新机器上首次使用空数据卷时，创建自己的账号，再按需下载离线地图。

### 地图和记录

- 工作台打开即显示浅色地图。工具按钮用图标显示，鼠标悬停或键盘聚焦时可读到工具名称。用左侧的记录图标可以打开地点与路线列表。
- 悬停图钉或路线可看便签，包含名称、探索日期和标签。点击图钉或路线打开详情，手机上可直接点按。编辑记录时，用逗号或顿号分隔标签，每条记录最多 16 个标签，每个最多 24 个字符。
- 在顶部输入地名、道路或店铺名称，按 Enter 搜索。默认在当前地图中心约 30 公里内查找在线地点，按距离排序。使用离线底图时也能联网搜索。可选「全部地区」搜索其他城市，或选「仅我的地点」查个人图钉。 [Photon 搜索接口](https://github.com/komoot/photon/blob/master/docs/api-v1.md)
- 默认起点是河海大学江宁校区。「设为起点」把当前地图中心和缩放保存到账号，之后可以用「回到起点」复位。用「平面」和「立体」切换俯视和倾斜视角。立体建筑取决于该地区的底图数据。
- 开始绘制后仍可拖地图和缩放，单击才落点。地点草稿可直接拖图钉微调。用「撤销点位」、Ctrl+Z 或 macOS 的 ⌘Z 撤销。输入框内的快捷键仍用于撤销文字。
- 路线上的每个落点都会显示为节点。编辑路线时，选中节点可写批注或从「关联到图钉」选择已有地点。绘制中直接点击图钉也可吸附。关联后图钉移动时节点随之移动，删除图钉后保留节点最后的位置和批注。
- 图钉采用白底图案，放大到街区时会变大，缩小到城市时会收小。编辑地点时打开图标选择器，可选择 28 种图案或让图案跟随地点类型。编辑路线可选预设颜色或自定义颜色。店铺更名时，可在个人地标中编辑名称、图标和日志。
- 桌面端在右侧编辑和查看日志，手机端从地图底部打开面板。点击「插入图片」或粘贴图片可加入日志。支持 JPG、PNG 和 WebP，单张上传不超过 8 MB。图片随账号记录存于本机数据卷。
- 矢量底图在瓦片含有地点名称时优先摆放店铺、餐饮和景点。南京的多数商铺数据从 14 级开始。离线下载时，选择支持 14 级的区域可保留这些店名。公共地图数据随供应方更新。 [OpenMapTiles 缩放说明](https://openmaptiles.org/docs/terminology/minzoom/) · [更正 OpenStreetMap 数据](https://www.openstreetmap.org/fixthemap)

### 离线地图与导出

1. 点击地图工具栏的「离线地图」，输入城市、区县或地标。选择搜索结果后，可查看每个细节级别预计需要的瓦片数，再点「下载区域」。也可选「使用当前地图视野」。最高 14 级是当前来源的原生瓦片上限，在浏览器中仍可继续放大查看。
2. 在已保存的包旁点「使用离线」，浏览器会从宿主机读取地图。缩小可查看整个已选区域。拖出区域后点靶心图标可返回，想看更大范围可点「切回在线」。离线包保存在 `wandermark-data` 卷的 `/data/offline/` 中，刷新浏览器或重启 Docker 后仍可使用。其他设备仍需能连到运行 WanderMark 的电脑。
3. 在「离线地图」中打开「管理离线地图」，或登录后直接打开 `/offline-maps/`。列表显示每个包的状态、瓦片数量和大小。「保存 MBTiles」可下载独立的矢量底图包。「删除」经确认后移除服务器上的地图包。备份整个 Docker 数据卷可同时保存账号、图钉、路线、图片和离线包。
4. 点击「导出 SVG」可把当前视野中的矢量底图、图钉、路线和节点批注保存为静态矢量图。适合插入笔记。栅格底图下可导出探索记录的矢量图。

离线下载由用户发起。每包最多 3,000 张瓦片、50 MB。更大的范围可分区下载，也可以降低最高细节。已保存的瓦片可续传，地图内容以包的下载日期为准。 [OpenFreeMap 离线下载约定](https://openfreemap.org/tos/#offline-downloads) · [MBTiles 格式](https://github.com/mapbox/mbtiles-spec/blob/master/1.3/spec.md)

### 管理后台

管理员登录后可点击地图右上角的用户图标，或打开同一服务地址下的 `/admin/`。后台可以搜索、创建用户，并查看姓名、邮箱、账号状态和最近登录时间。通过网页创建的账号使用普通用户权限。

在用户资料页可查看地点笔记和路线批注，并按单条记录或按用户下载 UTF-8 Markdown。导出按探索日期从新到旧排列，包含统一的标题、日期、类型、标签和笔记区块。地点笔记正文会保留，上传图片在文件中以后台链接引用，打开时需要管理员会话。

在空实例上，可用交互式命令创建首个管理员。

```bash
docker exec -it wandermark python manage.py create_local_user admin-name --staff
```

### 容器配置

常用环境变量通过 `docker run -e 名称=值` 设置。

| 变量 | 用途 |
|---|---|
| `WANDERMARK_ALLOWED_HOSTS` | 额外允许的宿主机地址，以逗号分隔。本机回环地址始终可用。 |
| `WANDERMARK_MAP_LAT`、`WANDERMARK_MAP_LNG`、`WANDERMARK_MAP_ZOOM` | 未保存个人起点时采用的初始视野。默认河海大学江宁校区（纬度 31.9164367、经度 118.7810077），缩放 14.7。 |
| `WANDERMARK_VECTOR_STYLE_URL` | OpenFreeMap 矢量底图样式，默认 Liberty。底图访问超时后页面显示重试入口。 |
| `WANDERMARK_TILE_URL` | 显式指定 WGS 84 兼容的 Web Mercator 栅格瓦片模板以替换矢量底图。空值显示网格。 |
| `WANDERMARK_TILE_ATTRIBUTION`、`WANDERMARK_TILE_ATTRIBUTION_URL` | 使用自定义栅格底图时配置供应方署名和链接。 |
| `WANDERMARK_GEOCODER_URL` | Photon 兼容搜索接口，默认公共服务。设为空时只搜索本机记录和预设校园位置。 |

如果当前镜像或包源不可达，可以用构建参数切换来源。

```bash
docker build -t wandermark:v0.1.0 \
  --build-arg PYTHON_IMAGE=python:3.12-slim-bookworm \
  --build-arg PYPI_INDEX=https://pypi.org/simple \
  --build-arg NPM_REGISTRY=https://registry.npmjs.org .
```

在独立容器里检查 Django 配置、模型迁移和测试。此命令使用单独的测试数据库。

```bash
docker run --rm wandermark:v0.1.0 sh -c \
  'python manage.py check && python manage.py makemigrations --check --dry-run && python manage.py test -v 2'
```

## 6. 开发与交接

项目在 `main` 上维护，发布版本用 Git 标签标记。新协作者或 Agent 先读 [prompt.md](prompt.md)，再查看 [最近的项目交接](vibecoding/project_handover.md#3-交接记录)。具体提交和发布步骤见 [项目操作记录](vibecoding/project_skills.md#在-main-上开发和发布)。

## 7. 变更记录

| 时间 | 修改内容 |
|---|---|
| 2026-12-10 10:55:50 +0800 | 初始化项目文档 |
| 2026-12-10 11:11:27 +0800 | 补齐项目简介、规划架构和首版方案入口。 |
| 2026-12-10 11:45:10 +0800 | 补充首版功能、Docker 部署和验证命令。 |
| 2026-12-10 12:38:09 +0800 | 补充局域网部署、南京初始视野和新底图配置。 |
| 2026-12-10 15:33:21 +0800 | 记录首次测试后的地图、标记和图片日志操作。 |
| 2026-12-10 16:54:54 +0800 | 补充附近搜索、离线地图包、SVG 导出和路线节点。 |
| 2026-12-10 18:36:42 +0800 | 补充离线地图管理和删除操作。 |
| 2026-12-10 19:11:55 +0800 | 整理 `v0.1.0` 源码下载和 Docker 启动命令。 |
| 2026-12-10 21:35:46 +0800 | 补充单一主分支和项目交接入口。 |
| 2026-12-11 11:14:21 +0800 | 补充图标工具、图钉、路线便签和标签使用说明。 |
| 2026-12-11 15:09:19 +0800 | 补充日常重启、下载包范围和离线底图上的联网搜索。 |
| 2026-12-11 15:34:09 +0800 | 补充后台用户管理、管理员初始化和 Markdown 导出用法。 |
| 2026-12-11 15:52:00 +0800 | 补充店铺名称显示和按地名查找下载区域。 |
