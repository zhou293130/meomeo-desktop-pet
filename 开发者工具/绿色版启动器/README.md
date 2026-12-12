# MeoMeo桌宠绿色版启动器

根目录的 `MeoMeo桌宠.exe` 是普通用户唯一入口。它不会安装软件，也不会运行 pip。

启动器会临时把当前中文项目目录映射为一个空闲的英文盘符，然后静默运行 `.venv\Scripts\python.exe MiaoMiaoStudio.py`。窗口关闭后，盘符会自动释放；启动输出写入 `logs\绿色版启动日志.txt`。

修改 HTML 或 Python 源码后不需要重新构建 EXE，关闭软件并重新打开即可生效。只有修改 `MeoMeoLauncher.cs` 本身时，才需要运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\开发者工具\绿色版启动器\构建绿色启动器.ps1
```

当前测试阶段依赖项目内已经存在的 `.venv`。正式上传绿色压缩包前，应再制作独立可迁移的 Python 运行目录，不能直接把绑定本机 Python 的 `.venv` 当作最终发行包。
