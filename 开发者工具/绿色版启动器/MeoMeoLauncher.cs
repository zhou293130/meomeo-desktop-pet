using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("MeoMeo桌宠")]
[assembly: AssemblyProduct("MEOMEO · AI桌宠制作器")]
[assembly: AssemblyCompany("MEOMEO")]
[assembly: AssemblyDescription("MeoMeo桌宠绿色版启动器")]
[assembly: AssemblyVersion("1.0.2.0")]

internal static class MeoMeoLauncher
{
    [DllImport("user32.dll")]
    private static extern bool SetForegroundWindow(IntPtr windowHandle);

    [STAThread]
    private static int Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        bool isFirstInstance;
        using (var mutex = new Mutex(true, "Local\\MEOMEO.DesktopPet.GreenLauncher", out isFirstInstance))
        {
            if (!isFirstInstance)
            {
                MessageBox.Show("MeoMeo桌宠正在启动或已经打开，请稍候。", "MeoMeo桌宠", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return 0;
            }

            return LaunchApplication();
        }
    }

    private static int LaunchApplication()
    {
        string executablePath = Assembly.GetExecutingAssembly().Location;
        bool directRunner = string.Equals(
            Path.GetFileNameWithoutExtension(executablePath),
            "MEO桌宠运行器",
            StringComparison.OrdinalIgnoreCase
        );
        string projectDirectory = Path.GetDirectoryName(executablePath).TrimEnd(Path.DirectorySeparatorChar);
        string portablePythonRel = Path.Combine("runtime_python", "python.exe");
        string portableCertRel = Path.Combine("runtime_python", "Lib", "site-packages", "certifi", "cacert.pem");
        string venvPythonRel = Path.Combine(".venv", "Scripts", "python.exe");
        string venvCertRel = Path.Combine(".venv", "Lib", "site-packages", "certifi", "cacert.pem");

        bool usePortable = File.Exists(Path.Combine(projectDirectory, portablePythonRel))
            && File.Exists(Path.Combine(projectDirectory, portableCertRel));
        string pythonRel = usePortable ? portablePythonRel : venvPythonRel;
        string certRel = usePortable ? portableCertRel : venvCertRel;
        string pythonPath = Path.Combine(projectDirectory, pythonRel);
        string studioPath = Path.Combine(projectDirectory, "MiaoMiaoStudio.py");
        string certificatePath = Path.Combine(projectDirectory, certRel);
        string logsDirectory = Path.Combine(projectDirectory, "logs");
        string latestLog = Path.Combine(logsDirectory, "绿色版启动日志.txt");

        if (!File.Exists(pythonPath) || !File.Exists(studioPath) || !File.Exists(certificatePath))
        {
            MessageBox.Show(
                "绿色版运行文件不完整。\n\n请确认启动程序、runtime_python（或 .venv）文件夹和 MiaoMiaoStudio.py 仍在同一个目录中，且已完整解压压缩包。",
                "MeoMeo桌宠无法启动",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return 2;
        }

        Directory.CreateDirectory(logsDirectory);
        string runtimeLink = null;
        Form splash = null;

        try
        {
            // Qt WebEngine 在部分中文路径下会把资源路径错误地解析成问号。
            // 这里创建一个隐藏的英文目录入口，不复制文件，也不占用 Y/Z 等盘符。
            runtimeLink = CreateRuntimeLink(projectDirectory);
            string runtimePython = Path.Combine(runtimeLink, pythonRel);
            string runtimeStudio = Path.Combine(runtimeLink, "MiaoMiaoStudio.py");

            splash = CreateSplash(executablePath, directRunner);
            splash.Show();
            Application.DoEvents();

            using (var logWriter = new StreamWriter(latestLog, false, new UTF8Encoding(false)))
            using (var process = new Process())
            {
                object logLock = new object();
                logWriter.AutoFlush = true;
                logWriter.WriteLine("[{0:yyyy-MM-dd HH:mm:ss}] MeoMeo桌宠开始启动", DateTime.Now);
                logWriter.WriteLine("程序目录：{0}", projectDirectory);
                logWriter.WriteLine("无盘符运行入口：{0}", runtimeLink);

                process.StartInfo = new ProcessStartInfo
                {
                    FileName = runtimePython,
                    Arguments = "\"" + runtimeStudio + "\"" + (directRunner ? " --direct" : ""),
                    WorkingDirectory = runtimeLink,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    StandardOutputEncoding = Encoding.UTF8,
                    StandardErrorEncoding = Encoding.UTF8
                };
                process.StartInfo.EnvironmentVariables["PYTHONUTF8"] = "1";
                process.StartInfo.EnvironmentVariables["MEOMEO_PROJECT_DIR"] = projectDirectory;
                process.StartInfo.EnvironmentVariables["MEOMEO_INSTANCE_ID"] = Guid.NewGuid().ToString("N");
                // 显式使用真实项目路径中的证书，保证接口请求始终读取同一份文件。
                process.StartInfo.EnvironmentVariables["REQUESTS_CA_BUNDLE"] = certificatePath;
                process.StartInfo.EnvironmentVariables["SSL_CERT_FILE"] = certificatePath;
                process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs args)
                {
                    if (args.Data == null) return;
                    lock (logLock) logWriter.WriteLine(args.Data);
                };
                process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs args)
                {
                    if (args.Data == null) return;
                    lock (logLock) logWriter.WriteLine("[错误] " + args.Data);
                };

                if (!process.Start())
                {
                    throw new InvalidOperationException("Python 运行环境没有成功启动。");
                }
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();

                WaitForMainWindow(process, splash);
                splash.Close();
                splash.Dispose();
                splash = null;

                process.WaitForExit();
                logWriter.WriteLine("[{0:yyyy-MM-dd HH:mm:ss}] 程序已退出，代码：{1}", DateTime.Now, process.ExitCode);
                if (process.ExitCode != 0)
                {
                    MessageBox.Show(
                        "MeoMeo桌宠没有正常启动。\n\n错误详情已经写入：\n" + latestLog,
                        "MeoMeo桌宠启动失败",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                }
                return process.ExitCode;
            }
        }
        catch (Exception exception)
        {
            try
            {
                File.AppendAllText(latestLog, "\r\n[启动器异常] " + exception + "\r\n", new UTF8Encoding(false));
            }
            catch { }

            MessageBox.Show(
                "MeoMeo桌宠启动失败：\n\n" + exception.Message + "\n\n日志位置：\n" + latestLog,
                "MeoMeo桌宠启动失败",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return 1;
        }
        finally
        {
            if (splash != null)
            {
                splash.Close();
                splash.Dispose();
            }
            if (runtimeLink != null)
            {
                RemoveRuntimeLink(runtimeLink);
            }
        }
    }

    private static string CreateRuntimeLink(string projectDirectory)
    {
        string publicDirectory = Environment.GetEnvironmentVariable("PUBLIC");
        if (string.IsNullOrWhiteSpace(publicDirectory))
        {
            string systemDrive = Environment.GetEnvironmentVariable("SystemDrive") ?? "C:";
            publicDirectory = Path.Combine(systemDrive + Path.DirectorySeparatorChar, "Users", "Public");
        }

        string runtimeRoot = Path.Combine(publicDirectory, "MEOMEO_Runtime");
        Directory.CreateDirectory(runtimeRoot);
        try
        {
            File.SetAttributes(runtimeRoot, File.GetAttributes(runtimeRoot) | FileAttributes.Hidden);
        }
        catch { }

        string runtimeLink = Path.Combine(runtimeRoot, "Project_" + Process.GetCurrentProcess().Id);
        if (Directory.Exists(runtimeLink))
        {
            FileAttributes attributes = File.GetAttributes(runtimeLink);
            if ((attributes & FileAttributes.ReparsePoint) == 0)
            {
                throw new InvalidOperationException("英文运行入口被同名普通文件夹占用：" + runtimeLink);
            }
            Directory.Delete(runtimeLink, false);
        }

        string commandProcessor = Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe";
        using (var junctionProcess = new Process())
        {
            junctionProcess.StartInfo = new ProcessStartInfo
            {
                FileName = commandProcessor,
                Arguments = "/d /c mklink /J \"" + runtimeLink + "\" \"" + projectDirectory + "\"",
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true
            };
            junctionProcess.Start();
            string output = junctionProcess.StandardOutput.ReadToEnd();
            string error = junctionProcess.StandardError.ReadToEnd();
            junctionProcess.WaitForExit();
            if (junctionProcess.ExitCode != 0 || !Directory.Exists(runtimeLink))
            {
                throw new InvalidOperationException(
                    "无法创建无盘符的英文运行入口。\n" +
                    (string.IsNullOrWhiteSpace(error) ? output : error)
                );
            }
        }

        return runtimeLink;
    }

    private static void RemoveRuntimeLink(string runtimeLink)
    {
        try
        {
            if (!Directory.Exists(runtimeLink)) return;
            FileAttributes attributes = File.GetAttributes(runtimeLink);
            if ((attributes & FileAttributes.ReparsePoint) != 0)
            {
                Directory.Delete(runtimeLink, false);
            }
        }
        catch
        {
            // 即使系统正忙导致入口暂时未删除，也不会出现盘符或影响项目文件。
        }
    }

    private static Form CreateSplash(string executablePath, bool directRunner)
    {
        var form = new Form
        {
            Width = 360,
            Height = 118,
            StartPosition = FormStartPosition.CenterScreen,
            FormBorderStyle = FormBorderStyle.None,
            BackColor = Color.FromArgb(255, 248, 250),
            TopMost = true,
            ShowInTaskbar = false
        };

        var accent = new Panel
        {
            Dock = DockStyle.Left,
            Width = 7,
            BackColor = Color.FromArgb(244, 91, 125)
        };
        form.Controls.Add(accent);

        var iconBox = new PictureBox
        {
            Left = 24,
            Top = 27,
            Width = 62,
            Height = 62,
            SizeMode = PictureBoxSizeMode.Zoom
        };
        try
        {
            iconBox.Image = Icon.ExtractAssociatedIcon(executablePath).ToBitmap();
        }
        catch { }
        form.Controls.Add(iconBox);

        var title = new Label
        {
            Left = 104,
            Top = 29,
            Width = 225,
            Height = 28,
            Font = new Font("Microsoft YaHei UI", 13F, FontStyle.Bold),
            ForeColor = Color.FromArgb(67, 52, 56),
            Text = directRunner ? "MEO桌宠运行器正在启动…" : "MeoMeo桌宠正在启动…"
        };
        form.Controls.Add(title);

        var hint = new Label
        {
            Left = 105,
            Top = 63,
            Width = 225,
            Height = 22,
            Font = new Font("Microsoft YaHei UI", 9F, FontStyle.Regular),
            ForeColor = Color.FromArgb(126, 103, 110),
            Text = "稍等几秒，很快就好"
        };
        form.Controls.Add(hint);
        return form;
    }

    private static void WaitForMainWindow(Process process, Form splash)
    {
        DateTime launchStartedAt;
        try
        {
            launchStartedAt = process.StartTime;
        }
        catch
        {
            launchStartedAt = DateTime.Now.AddSeconds(-2);
        }

        var deadline = DateTime.UtcNow.AddSeconds(20);
        while (!process.HasExited && DateTime.UtcNow < deadline)
        {
            process.Refresh();
            IntPtr mainWindow = process.MainWindowHandle;
            if (mainWindow == IntPtr.Zero)
            {
                // venv 的 python.exe 可能只负责转交启动，真正的 Qt 窗口属于子 Python 进程。
                // 因此不能只盯着外层进程，要按窗口标题找到本次刚启动的主窗口。
                mainWindow = FindMeoMeoMainWindow(launchStartedAt);
            }
            if (mainWindow != IntPtr.Zero)
            {
                splash.Hide();
                Application.DoEvents();
                SetForegroundWindow(mainWindow);
                return;
            }
            Application.DoEvents();
            Thread.Sleep(100);
        }
    }

    private static IntPtr FindMeoMeoMainWindow(DateTime launchStartedAt)
    {
        DateTime earliestProcessTime = launchStartedAt.AddSeconds(-2);
        foreach (Process candidate in Process.GetProcesses())
        {
            try
            {
                candidate.Refresh();
                if (candidate.MainWindowHandle == IntPtr.Zero || candidate.StartTime < earliestProcessTime)
                {
                    continue;
                }

                string title = candidate.MainWindowTitle ?? string.Empty;
                if (title.IndexOf("MeoMeo桌宠", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    return candidate.MainWindowHandle;
                }
            }
            catch
            {
                // 系统进程可能拒绝读取属性，跳过即可。
            }
            finally
            {
                candidate.Dispose();
            }
        }
        return IntPtr.Zero;
    }
}
