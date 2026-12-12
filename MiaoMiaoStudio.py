import os
import sys
import json
import socket
import time
import subprocess
import urllib.request
from urllib.parse import urlparse


# 始终从项目根目录运行。这样 Qt 可以使用只含 ASCII 的相对插件路径，
# 避免 Windows 版 Qt 5 在中文项目路径下把绝对路径错误转换成问号。
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJECT_DIR)


# ==================================================
# 解决 Windows 中文路径下 PyQt5 找不到平台插件和 WebEngine 组件的问题。
# 必须在导入任何 PyQt5 模块之前完成路径设置。
# ==================================================
try:
    import PyQt5
    pyqt5_dir = os.path.dirname(PyQt5.__file__)
    qt_root = os.path.join(pyqt5_dir, "Qt5")
    qt_bin = os.path.join(qt_root, "bin")
    qt_plugins = os.path.join(qt_root, "plugins")
    qt_platforms = os.path.join(qt_plugins, "platforms")
    qt_resources = os.path.join(qt_root, "resources")
    qt_locales = os.path.join(qt_root, "qtwebengine_locales")

    def qt_runtime_path(path):
        """项目内 Qt 组件使用 ASCII 相对路径，外部环境保留绝对路径。"""
        try:
            if os.path.commonpath([PROJECT_DIR, path]) == PROJECT_DIR:
                return os.path.relpath(path, PROJECT_DIR)
        except ValueError:
            pass
        return path
    
    # 1. 注入系统 PATH 环境变量
    os.environ["PATH"] = pyqt5_dir + ";" + qt_bin + ";" + os.environ.get("PATH", "")
    
    # 2. 显式指定平台插件、WebEngine 子进程、资源和语言包。
    os.environ["QT_PLUGIN_PATH"] = qt_runtime_path(qt_plugins)
    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = qt_runtime_path(qt_platforms)
    os.environ["QTWEBENGINEPROCESS_PATH"] = qt_runtime_path(os.path.join(qt_bin, "QtWebEngineProcess.exe"))
    os.environ["QTWEBENGINE_RESOURCES_PATH"] = qt_runtime_path(qt_resources)
    os.environ["QTWEBENGINE_LOCALES_PATH"] = qt_runtime_path(qt_locales)
    
    # 3. Python 3.8+ 必须调用 add_dll_directory 告知子进程加载器
    if hasattr(os, "add_dll_directory"):
        if os.path.exists(pyqt5_dir):
            os.add_dll_directory(pyqt5_dir)
        if os.path.exists(qt_bin):
            os.add_dll_directory(qt_bin)
except Exception as e:
    print(f"PyQt5 DLL 目录注入失败 (不影响非GUI逻辑): {e}")

from PyQt5.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QDialog, QMessageBox, QFrame
from PyQt5.QtCore import Qt, QUrl, QObject, pyqtSlot, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QIcon
from PyQt5.QtWebEngineWidgets import QWebEngineView, QWebEngineProfile, QWebEngineSettings, QWebEnginePage
from PyQt5.QtWebChannel import QWebChannel

# 导入配置管理器
from config_manager import MascotConfigManager

class DebugWebEnginePage(QWebEnginePage):
    def javaScriptConsoleMessage(self, *args):
        if len(args) == 4:
            level, message, line, source = args
        elif len(args) == 3:
            message, line, source = args
        else:
            message = str(args)
            line = 0
            source = ""
        msg = f"[JS CONSOLE] Line {line} in {source}: {message}"
        print(msg, flush=True)
        try:
            log_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "debug_js_console.txt")
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except:
            pass

class PyGate(QObject):
    """
    QWebChannel 桥梁：用于网页里的 JavaScript 调用 Python 原生方法
    """
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window

    @pyqtSlot(str, str, str, result=bool)
    def sync_action_from_url(self, zip_url, action_id, action_name):
        """
        从云端 URL 下载动作 ZIP 并自动安装重启桌宠
        """
        print(f"[桥接器接收信号] 收到云端同步下载请求: url={zip_url}, action_id={action_id}, action_name={action_name}")
        return self.main_window.handle_sync_from_url(zip_url, action_id, action_name)

    @pyqtSlot(result=str)
    def get_mascot_settings(self):
        """
        获取当前桌宠的本地配置设置（返回 JSON 字符串）
        """
        print("[桥接器接收信号] 请求获取本地桌宠设置...")
        return self.main_window.get_mascot_settings_json()

    @pyqtSlot(str, result=bool)
    def update_mascot_settings(self, settings_json):
        """
        网页配置表单提交，更新配置文件并重启桌宠
        """
        print(f"[桥接器接收信号] 收到桌宠设置更新请求: {settings_json}")
        return self.main_window.update_mascot_settings_from_json(settings_json)

    @pyqtSlot(result=str)
    def open_zip_dialog(self):
        """
        打开本地文件选择框，选择 ZIP 动作包并导入
        """
        print("[桥接器接收信号] 收到打开本地文件框请求...")
        return self.main_window.open_zip_file_dialog()

    @pyqtSlot(str)
    def change_language(self, lang):
        """
        通知客户端语言发生改变，同步原生窗口标题等界面
        """
        print(f"[桥接器接收信号] 语言已切换为: {lang}")
        self.main_window.change_language(lang)

    @pyqtSlot(str, result=bool)
    def open_external_url(self, url):
        """使用系统默认浏览器打开厂家教程或控制台，避免网页替换掉桌面程序界面。"""
        parsed_url = QUrl(url)
        if parsed_url.scheme() not in ("http", "https"):
            return False
        return QDesktopServices.openUrl(parsed_url)

    @pyqtSlot(result=bool)
    def start_desktop_pet(self):
        """从主页显眼入口直接启动（或重启）MEO桌宠运行器。"""
        return self.main_window.start_desktop_pet()


class StartupActionCard(QFrame):
    """启动页的整块可点击入口：标题与说明分层，并提供明确悬停、焦点和按下反馈。"""

    clicked = pyqtSignal()

    def __init__(self, object_name, title_text, description_text, parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setProperty("hovered", False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        # 固定卡片高度，避免 Qt 把入口无意义地纵向拉长，破坏启动页节奏。
        self.setFixedHeight(108)
        self.setFrameShape(QFrame.NoFrame)
        self.setAccessibleName(title_text)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 15)
        layout.setSpacing(6)
        title = QLabel(title_text)
        title.setObjectName("entry-card-title")
        description = QLabel(description_text)
        description.setObjectName("entry-card-description")
        description.setWordWrap(True)
        for label in (title, description):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addStretch(1)

    def _set_hovered(self, hovered):
        self.setProperty("hovered", hovered)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def enterEvent(self, event):
        self._set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._set_hovered(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class StartupChoiceDialog(QDialog):
    """绿色版打开后的两条清晰路径，避免小白不知道该点哪个程序。"""

    START_MASCOT = 1
    OPEN_STUDIO = 2

    def __init__(self, icon_path: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MeoMeo桌宠")
        self.setModal(True)
        self.setFixedSize(520, 266)
        self.setStyleSheet("""
            QDialog { background: #fff9fa; }
            QLabel#title { color: #3d2b31; font: 700 22px 'Microsoft YaHei UI'; }
            QLabel#copy { color: #765c65; font: 13px 'Microsoft YaHei UI'; }
            QFrame#entry-start, QFrame#entry-manage { border-radius: 12px; }
            QFrame#entry-start { background: #f65f84; border: 1px solid #f65f84; }
            QFrame#entry-start[hovered="true"] { background: #e94d73; border-color: #d93d63; }
            QFrame#entry-start:focus { border: 2px solid #74223e; }
            QFrame#entry-manage { background: #fffdfd; border: 1px solid #f1b6c6; }
            QFrame#entry-manage[hovered="true"] { background: #fff0f4; border-color: #e84e73; }
            QFrame#entry-manage:focus { border: 2px solid #b63e5d; }
            QLabel#entry-card-title { font: 700 16px 'Microsoft YaHei UI'; }
            QLabel#entry-card-description { font: 13px 'Microsoft YaHei UI'; }
            QFrame#entry-start QLabel#entry-card-title, QFrame#entry-start QLabel#entry-card-description { color: white; }
            QFrame#entry-manage QLabel#entry-card-title { color: #85314b; }
            QFrame#entry-manage QLabel#entry-card-description { color: #765c65; }
        """)
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 26, 30, 26)
        layout.setSpacing(11)
        title = QLabel("今天想和 TA 做什么？")
        title.setObjectName("title")
        copy = QLabel("选择一种方式开始，之后随时都能回来制作或管理新动作。")
        copy.setObjectName("copy")
        copy.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(copy)
        layout.addSpacing(9)

        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        start = StartupActionCard("entry-start", "启动 MEO桌宠", "让已做好的 TA 出现在桌面")
        start.clicked.connect(lambda: self.done(self.START_MASCOT))
        manage = StartupActionCard("entry-manage", "制作 / 管理动作", "上传照片，生成或整理新动作")
        manage.clicked.connect(lambda: self.done(self.OPEN_STUDIO))
        buttons.addWidget(start, 1)
        buttons.addWidget(manage, 1)
        layout.addLayout(buttons)


class MiaoMiaoStudio(QMainWindow):
    def __init__(self):
        super().__init__()
        self.project_dir = os.path.dirname(os.path.abspath(__file__))
        self.original_project_dir = os.environ.get("MEOMEO_PROJECT_DIR", self.project_dir)
        self.instance_id = os.environ.get("MEOMEO_INSTANCE_ID", "direct")
        self.config_mgr = MascotConfigManager(self.original_project_dir)
        self.server_process = None
        self.lang = "zh" # 初始默认语言为中文
        self.init_ui()

    def is_port_in_use(self, port):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                return s.connect_ex(('127.0.0.1', port)) == 0
        except:
            return False

    def get_server_health(self):
        """读取本地服务身份，避免把别的程序或上次残留进程当成当前后端。"""
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=0.8) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return payload if isinstance(payload, dict) else None
        except Exception:
            return None

    def find_listening_pid(self, port):
        """只从 Windows netstat 中查找指定本机监听端口的 PID。"""
        try:
            result = subprocess.run(
                ["netstat", "-ano", "-p", "tcp"],
                capture_output=True,
                text=True,
                timeout=4,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
            )
            for line in result.stdout.splitlines():
                parts = line.split()
                if len(parts) < 5 or parts[0].upper() != "TCP" or parts[3].upper() != "LISTENING":
                    continue
                if parts[1].rsplit(":", 1)[-1] == str(port):
                    return int(parts[4])
        except Exception as exc:
            print(f"[客户端自愈警告] 无法查询端口进程: {exc}", flush=True)
        return None

    def stop_process_tree(self, pid):
        """关闭当前 MeoMeo 启动的进程树，防止 Python 子进程残留。"""
        if not pid:
            return
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                timeout=8,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
            )
        except Exception as exc:
            print(f"[客户端自愈警告] 无法清理旧后端进程 {pid}: {exc}", flush=True)

    def ensure_local_server(self):
        """确保 8000 端口属于本次启动；发现旧版残留时先安全清理再重建。"""
        health = self.get_server_health()
        if health:
            if health.get("app") != "MEOMEO":
                print("[客户端错误] 8000 端口已被其他程序占用。", flush=True)
                return False
            if health.get("instance_id") == self.instance_id:
                return True

            stale_pid = health.get("process_id") or self.find_listening_pid(8000)
            print(f"[客户端自愈] 发现上次残留的 MeoMeo 后端，正在清理 PID={stale_pid}", flush=True)
            self.stop_process_tree(stale_pid)
            deadline = time.time() + 5
            while self.is_port_in_use(8000) and time.time() < deadline:
                time.sleep(0.1)
        elif self.is_port_in_use(8000):
            print("[客户端错误] 8000 端口已被无法识别的程序占用。", flush=True)
            return False

        self.auto_start_saas_server()
        return self.wait_for_server(timeout_ms=7000)

    def auto_start_saas_server(self):
        server_script = os.path.join(self.project_dir, "saas_server.py")
        if os.path.exists(server_script):
            print(f"[客户端自愈] 检测到后端服务未运行，正在自动拉起: {server_script}", flush=True)
            try:
                py_exe = sys.executable
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0
                self.server_process = subprocess.Popen(
                    [py_exe, "saas_server.py"],
                    cwd=self.project_dir,
                    startupinfo=startupinfo,
                    creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
                )
            except Exception as e:
                print(f"[客户端自愈警告] 自动拉起后端服务失败: {e}", flush=True)

    def wait_for_server(self, timeout_ms=4000):
        start_time = time.time()
        while (time.time() - start_time) * 1000 < timeout_ms:
            health = self.get_server_health()
            if health and health.get("app") == "MEOMEO" and health.get("instance_id") == self.instance_id:
                return True
            time.sleep(0.1)
        return False

    def init_ui(self):
        self.setWindowTitle("MeoMeo桌宠")
        self.resize(1160, 650)
        self.setMinimumSize(980, 620)
        icon_path = os.path.join(self.project_dir, "web_demo", "assets", "meomeo.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        
        # 主窗体全屏 Web 布局
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QVBoxLayout(main_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # HTTP 缓存和本地存储分目录保存。只清 HTTP 缓存，不删除 localStorage，
        # 这样用户填写的厂家、模型和 API Key 在下次启动时仍然存在。
        web_cache_dir = os.path.join(self.project_dir, ".web_cache")
        storage_dir = os.path.join(web_cache_dir, "storage")
        cache_dir = os.path.join(web_cache_dir, "cache")
        os.makedirs(storage_dir, exist_ok=True)
        os.makedirs(cache_dir, exist_ok=True)
        
        profile = QWebEngineProfile.defaultProfile()
        profile.setPersistentStoragePath(storage_dir)
        profile.setCachePath(cache_dir)
        profile.setHttpCacheType(QWebEngineProfile.NoCache) # 禁用 HTTP 缓存
        profile.clearHttpCache() # 强制清理任何残留的缓存内容
        
        self.web_view = QWebEngineView()
        self.web_page = DebugWebEnginePage(profile, self.web_view)
        self.web_view.setPage(self.web_page)
        
        settings = self.web_view.settings()
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.AllowRunningInsecureContent, False)
        
        # 注册 QWebChannel
        self.channel = QWebChannel(self.web_page)
        self.gate = PyGate(self)
        self.channel.registerObject("pyobj", self.gate)
        self.web_page.setWebChannel(self.channel)
        
        # 绑定加载完成事件监听器，实现自动检测连接错误并降级自愈的兜底机制
        self.web_view.loadFinished.connect(self.on_load_finished)
        
        # 1. 核验后端身份并自动清理上次异常退出遗留的旧服务。
        server_ready = self.ensure_local_server()
        if not server_ready:
            QMessageBox.critical(
                self,
                "MeoMeo桌宠本地服务异常",
                "生成服务没有启动成功。请关闭软件后重新打开；如果仍失败，请查看 logs/绿色版启动日志.txt。",
            )
        
        # 3. 始终加载本地 File 页面以确保 QWebChannel 完美桥接注入 (规避 HTTP 远程域下 window.qt 无法注入的限制)
        print("[客户端初始化] 载入本地 File 页面...", flush=True)
        self.load_fallback_local_file()
        
        main_layout.addWidget(self.web_view)
        print("[客户端初始化] 主窗口组件已就绪。", flush=True)

    def closeEvent(self, event):
        """只关闭由本窗口启动的本地服务，确保绿色启动器可以安全释放临时盘符。"""
        if self.server_process and self.server_process.poll() is None:
            self.stop_process_tree(self.server_process.pid)
        super().closeEvent(event)

    def on_load_finished(self, ok):
        """
        网页加载完成回调。用于检测 HTTP 加载失败情况并自动触发降级自愈
        """
        if not ok:
            current_url = self.web_view.url().toString()
            if current_url.startswith("http://127.0.0.1:8000"):
                print("[客户端警告] HTTP 页面加载失败(可能是网络握手受阻)，降级加载本地 HTML 页面...", flush=True)
                self.load_fallback_local_file()

    def load_fallback_local_file(self):
        """
        加载本地 HTML 文件作为兜底方案
        """
        html_path = os.path.join(self.project_dir, "web_demo", "index.html")
        print(f"[自愈启动] 降级载入本地界面: {html_path}", flush=True)
        self.web_view.load(QUrl.fromLocalFile(html_path))


    # ==================================================
    # 槽函数辅助实现
    # ==================================================
    def get_mascot_settings_json(self):
        """
        读取当前 XML / Properties 中的配置，组装为 JSON 传递给前端
        """
        scale_val = 1
        for prop_path in [self.config_mgr.settings_properties_path, self.config_mgr.imageset_properties_path]:
            if os.path.exists(prop_path):
                with open(prop_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        if "scale" in line.strip().lower() and "=" in line:
                            try:
                                scale_val = int(line.split("=")[1].strip())
                            except:
                                pass
        
        data = self.config_mgr.load_mapping_json()
        base_actions = data.get("base_actions", {})
        
        # 慢走数据
        walk_data = base_actions.get("Walk", {})
        walk_vel = abs(walk_data.get("velocity", [-2, 0])[0])
        walk_dur = walk_data.get("duration", 2)
        
        # 奔跑数据
        run_data = base_actions.get("Run", {})
        run_vel = abs(run_data.get("velocity", [-4, 0])[0])
        run_dur = run_data.get("duration", 1)
        
        custom_actions = data.get("custom_actions", [])
        
        settings = {
            "scale": scale_val,
            "walk_speed": walk_vel,
            "walk_dur": walk_dur,
            "run_speed": run_vel,
            "run_dur": run_dur,
            "custom_actions": custom_actions
        }
        return json.dumps(settings, ensure_ascii=False)

    def update_mascot_settings_from_json(self, settings_json):
        """
        从前端发来的 JSON 更新配置并重启
        """
        try:
            settings = json.loads(settings_json)
            scale_percent = int(settings.get("scale", 1)) * 100
            walk_speed = int(settings.get("walk_speed", 2))
            walk_dur = int(settings.get("walk_dur", 2))
            run_speed = int(settings.get("run_speed", 4))
            run_dur = int(settings.get("run_dur", 1))
            
            # 1. 保存大小与速度设置
            self.config_mgr.apply_settings(
                scale_percent=scale_percent,
                walk_speed=walk_speed,
                walk_dur=walk_dur,
                run_speed=run_speed,
                run_dur=run_dur
            )
            
            # 2. 保存自定义动作权重 (如存在)
            custom_weights = {}
            for act in settings.get("custom_actions", []):
                act_id = act.get("action_id")
                weight = act.get("trigger_weight", 60)
                custom_weights[f"MiaoMiao_Behavior_{act_id}"] = int(weight)
            
            if custom_weights:
                self.config_mgr.update_behavior_weights(custom_weights)
            
            # 3. 重启桌宠进程
            return self.config_mgr.restart_mascot()
        except Exception as e:
            print(f"[更新桌宠配置异常] {e}")
            return False

    def start_desktop_pet(self):
        """供主页入口调用；只操作当前项目记录的桌宠进程。"""
        try:
            return self.config_mgr.restart_mascot()
        except Exception as exc:
            print(f"[启动桌宠异常] {exc}", flush=True)
            return False

    def change_language(self, lang):
        """
        由前端通知，切换原生界面的语言显示
        """
        self.lang = lang
        if lang == 'zh':
            self.setWindowTitle("MeoMeo桌宠")
        else:
            self.setWindowTitle("MeoMeo桌宠")

    def open_zip_file_dialog(self):
        """
        调用本地 QFileDialog 选取 ZIP，调用导入逻辑并重启桌宠
        """
        from PyQt5.QtWidgets import QFileDialog
        
        if self.lang == 'zh':
            title = "选择本地桌宠动作包 (*.zip)"
            filter_str = "Zip 压缩文件 (*.zip)"
        else:
            title = "Select Local Mascot Action Package (*.zip)"
            filter_str = "Zip Archive (*.zip)"
            
        file_path, _ = QFileDialog.getOpenFileName(self, title, "", filter_str)
        if file_path:
            success = self.config_mgr.import_action_zip(file_path)
            if success:
                self.config_mgr.restart_mascot()
                return file_path
        return ""

    def handle_sync_from_url(self, zip_url, action_id, action_name):
        """
        下载网络动作 ZIP 压缩包并自动重载重启桌宠
        """
        print(f"正在从云端下载同步动作: {zip_url}")
        try:
            import urllib.request
            import tempfile

            parsed = urlparse(zip_url)
            if (
                parsed.scheme != "http"
                or parsed.hostname not in {"127.0.0.1", "localhost"}
                or parsed.port != 8000
                or not parsed.path.startswith("/static/generated/")
                or not parsed.path.lower().endswith(".zip")
            ):
                print("  [同步失败] 只允许从本机 MEOMEO桌宠 服务导入动作包。")
                return False
            
            with tempfile.TemporaryDirectory() as tmpdir:
                temp_zip = os.path.join(tmpdir, "downloaded_action.zip")
                
                # 开始下载，超时 15s
                urllib.request.urlretrieve(zip_url, temp_zip)
                
                if not os.path.exists(temp_zip) or os.path.getsize(temp_zip) < 100:
                    print("  [同步失败] 下载的文件为空或不存在")
                    return False
                    
                print(f"  下载完成，大小: {os.path.getsize(temp_zip)} 字节。开始导入动作包...")
                success = self.config_mgr.import_action_zip(temp_zip)
                if success:
                    # 重启桌宠以更新动作
                    self.config_mgr.restart_mascot()
                    return True
                else:
                    print("  [同步失败] 动作解包或 XML 映射注入出错")
                    return False
        except Exception as e:
            print(f"  [同步异常] 下载或安装报错: {e}")
            return False


if __name__ == "__main__":
    # 禁用容易造成目录锁定的 GPU 磁盘缓存，保留 Chromium 默认沙盒。
    sys.argv.extend(["--disable-gpu-shader-disk-cache", "--disable-gpu-program-cache"])
    print("[客户端启动] 正在创建 Qt 应用...", flush=True)
    app = QApplication(sys.argv)
    project_dir = os.path.dirname(os.path.abspath(__file__))
    real_project_dir = os.environ.get("MEOMEO_PROJECT_DIR") or project_dir
    icon_path = os.path.join(project_dir, "web_demo", "assets", "meomeo.ico")
    if "--direct" in sys.argv:
        print("[客户端启动] 已选择直接启动 MEO桌宠运行器。", flush=True)
        started = MascotConfigManager(real_project_dir).restart_mascot()
        if not started:
            QMessageBox.critical(None, "MEO桌宠运行器", "桌宠没有启动成功。请查看 logs 文件夹后重试。")
        sys.exit(0 if started else 1)

    choice = StartupChoiceDialog(icon_path).exec_()
    if choice == StartupChoiceDialog.START_MASCOT:
        print("[客户端启动] 用户选择启动 MEO桌宠运行器。", flush=True)
        started = MascotConfigManager(real_project_dir).restart_mascot()
        if not started:
            QMessageBox.critical(None, "MEO桌宠运行器", "桌宠没有启动成功。请查看 logs 文件夹后重试。")
        sys.exit(0 if started else 1)
    if choice != StartupChoiceDialog.OPEN_STUDIO:
        sys.exit(0)
    print("[客户端启动] 正在创建主窗口...", flush=True)
    studio = MiaoMiaoStudio()
    print("[客户端启动] 正在显示主窗口...", flush=True)
    studio.show()
    app.processEvents()
    print(
        f"[客户端启动] 主窗口状态: visible={studio.isVisible()} handle={int(studio.winId())}",
        flush=True,
    )
    sys.exit(app.exec_())
