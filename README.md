# MEOMEO · AI 桌宠制作器（免费开源）

> **Make Your Pet Move.**  
> 传 1 张自家猫、狗或其他宠物照片，AI 自动生成丝滑动作视频、自动切成 30 帧透明序列图，一键装进 Windows 电脑桌面！  
> **纯免费开源 · 免装 Python · 免敲命令行 · 动作生成完日常本地离线跑、0 Token 消耗。**

---

## 📦 小白直接下载（Windows 绿色免安装版）

不想折腾代码的同学，直接点右上角 **[Releases](../../releases/latest)** 下载：

1. **`MeoMeo桌宠-Windows绿色免安装版-v1.0.0.zip`**
   - 已内置独立 Python 运行环境、Java 运行环境、橘猫「苗苗」全套 28 个成品动作素材！
   - 解压整个压缩包到一个文件夹后，**不用安装 Python、不用配置环境、不依赖任何外部 AI 客户端**：
     - 平时吸猫：直接双击 **`MEO桌宠运行器.exe`**（本地离线运行，0 Token 消耗，右键随时切换动作）；
     - 换自家猫狗 / 新增动作：双击 **`MeoMeo桌宠.exe`** → 选择「制作 / 管理桌宠动作」。
2. **`免费福利包-猫狗28动作提示词+12月爆火桌宠一键指令.zip`**
   - 也可以直接在仓库 [`docs/`](./docs/) 目录下在线阅读：
     - [猫狗28动作防崩坏提示词合集](./docs/猫狗28动作防崩坏提示词合集.md)
     - [2026年12月爆火开源桌宠一键部署指令合集](./docs/2026年12月爆火开源桌宠一键部署指令合集.md)

> ⚠️ **注意**：移动软件时请移动**整个解压后的文件夹**，不要只单独拖出 `.exe` 文件。

---

## 🚀 3 步把自家猫狗装进电脑

1. **上传照片**：传至少 1 张自家猫、狗或其他宠物的清晰正面照（支持补传侧面/背面参考图）。
2. **选动作模板**：内置 **猫咪 28 项 + 狗狗 10 项 + 其他宠物 3 项** 防崩坏动作模板，也支持随时新建自定义动作。
3. **填自己的 API Key 一键生成**：
   - 默认支持 **MiniMax H3（海螺）** 与 **火山方舟 Seedance 2.0**；
   - 点击 **「让 TA 动起来」** 自动生成动作视频，预览满意后点 **「一键做成桌宠」**，自动切 30 帧并安装重启桌宠！

### 🔑 API Key 与费用透明说明（BYOK 模式）

- **软件本身 100% 开源免费**，不收会员费、不抽中间差价。
- API Key 由你直接向视频模型官网申请，软件仅把 Key 保存在本机浏览器存储中，由本机直连官方接口；**费用由模型厂家直接从你的官方账号扣除**。
- **动作生成完成后，平时双击 `MEO桌宠运行器.exe` 陪伴干活完全在本地离线运行，不消耗任何 Token 或接口费用！**
- 官方申请入口（软件界面内也可一键打开）：
  - MiniMax：[新手准备文档](https://platform.minimaxi.com/docs/guides/quickstart-preparation) · [获取 API Key](https://platform.minimaxi.com/user-center/basic-information/interface-key)
  - 火山方舟：[新手文档](https://www.volcengine.com/docs/82379/1795150) · [获取 API Key](https://console.volcengine.com/ark/region:ark+cn-beijing/apikey)

---

## 🛠️ 开发者从源码运行

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe MiaoMiaoStudio.py
```

### 目录结构

- `MiaoMiaoStudio.py`：PyQt5 + WebEngine 桌面外壳与本机服务调度
- `saas_server.py`：本机 FastAPI 后端（生成视频、下载、切 30 帧、动作库管理）
- `providers/`：视频模型厂家适配器（MiniMax / 火山方舟），扩展方法见 [如何新增视频厂家.md](./如何新增视频厂家.md)
- `action_library.py` / `action_library.json`：猫狗多动作模板库
- `convert_videos.py` / `config_manager.py`：自动抠图切帧与 Shimeji 配置安全导入
- `web_demo/index.html`：中英文双语前端界面
- `开发者工具/绿色版启动器/`：C# 无黑框绿色版启动器源码与编译脚本
- `docs/`：猫狗 28 动作防崩坏提示词 + 2026 年 12 月热门开源桌宠一键部署指令合集

---

## 📄 开源许可

本项目自研 Python / HTML / CSS / JavaScript / C# 启动器源码采用 **MIT License**（见 [LICENSE](./LICENSE)）。  
绿色发行包中随附的 ShimejiEE 与 OpenJDK 运行时遵循其各自上游许可证，详见 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
