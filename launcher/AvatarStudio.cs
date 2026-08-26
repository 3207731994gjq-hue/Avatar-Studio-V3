using System;
using System.Collections;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class AvatarStudio
{
    private const string LatestReleaseApi = "https://api.github.com/repos/3207731994gjq-hue/Avatar-Studio-V3/releases/latest";
    private const string ReleaseAssetName = "Avatar-Studio-V3-win-x64.zip";
    private const int Port = 8003;

    [STAThread]
    private static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        string root = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        bool skipUpdate = Array.IndexOf(args, "--skip-update") >= 0 || Array.IndexOf(args, "--updated") >= 0;
        try
        {
            if (!skipUpdate && TryOfferUpdate(root)) return;
            EnsureRuntime(root);
            StartServerAndOpen(root);
        }
        catch (Exception error)
        {
            MessageBox.Show(
                error.Message + "\r\n\r\n安装目录：" + root,
                "Avatar Studio V3 启动失败",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error);
        }
    }

    private static bool TryOfferUpdate(string root)
    {
        try
        {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            using (WebClient client = NewClient())
            {
                string json = client.DownloadString(LatestReleaseApi);
                IDictionary release = (IDictionary)new JavaScriptSerializer().DeserializeObject(json);
                string tag = Convert.ToString(release["tag_name"] ?? "").TrimStart('v');
                Version latest;
                Version current = ReadCurrentVersion(root);
                if (!Version.TryParse(tag, out latest) || latest <= current) return false;

                DialogResult answer = MessageBox.Show(
                    "发现 Avatar Studio V3 " + latest + " 更新。\r\n\r\n更新只替换程序文件，不会删除模型、参考素材、历史任务和成片。现在更新吗？",
                    "Avatar Studio V3 更新",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Information);
                if (answer != DialogResult.Yes) return false;

                string downloadUrl = FindAssetUrl(release, ReleaseAssetName);
                if (String.IsNullOrWhiteSpace(downloadUrl)) throw new InvalidOperationException("最新版缺少 Windows 更新包。");
                string zip = Path.Combine(Path.GetTempPath(), "Avatar-Studio-V3-" + latest + ".zip");
                client.DownloadFile(downloadUrl, zip);
                string updater = Path.Combine(root, "AvatarStudioUpdater.exe");
                if (!File.Exists(updater)) throw new FileNotFoundException("找不到安全更新器。", updater);
                string temporaryUpdater = Path.Combine(Path.GetTempPath(), "AvatarStudioUpdater-" + Guid.NewGuid().ToString("N") + ".exe");
                File.Copy(updater, temporaryUpdater, true);
                Process.Start(new ProcessStartInfo(temporaryUpdater, Quote(Process.GetCurrentProcess().Id.ToString()) + " " + Quote(zip) + " " + Quote(root))
                {
                    UseShellExecute = true,
                    WorkingDirectory = root
                });
                return true;
            }
        }
        catch
        {
            // Offline startup must remain usable. Update failures are retried next time.
            return false;
        }
    }

    private static void EnsureRuntime(string root)
    {
        string node = FindNode(root);
        string ffmpeg = FindFfmpeg(root);
        if (!String.IsNullOrEmpty(node) && !String.IsNullOrEmpty(ffmpeg)) return;

        string setup = Path.Combine(root, "SetupRuntime.ps1");
        if (!File.Exists(setup)) throw new FileNotFoundException("缺少运行环境安装脚本。", setup);
        DialogResult answer = MessageBox.Show(
            "首次运行需要安装便携 Node.js 与 FFmpeg（不会修改系统环境变量）。现在安装吗？",
            "Avatar Studio V3 首次运行",
            MessageBoxButtons.YesNo,
            MessageBoxIcon.Information);
        if (answer != DialogResult.Yes) throw new InvalidOperationException("运行环境尚未安装。");
        Process process = Process.Start(new ProcessStartInfo("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -File " + Quote(setup))
        {
            UseShellExecute = true,
            WorkingDirectory = root,
            WindowStyle = ProcessWindowStyle.Normal
        });
        process.WaitForExit();
        if (process.ExitCode != 0 || String.IsNullOrEmpty(FindNode(root)) || String.IsNullOrEmpty(FindFfmpeg(root)))
            throw new InvalidOperationException("便携运行环境安装未完成，请重新运行软件。");
    }

    private static void StartServerAndOpen(string root)
    {
        string statusUrl = "http://127.0.0.1:" + Port + "/api/digital-human/status";
        if (!ServerReady(statusUrl))
        {
            string node = FindNode(root);
            string server = Path.Combine(root, "avatar-server.js");
            string dataRoot = ReadDataRoot(root);
            if (!File.Exists(server)) throw new FileNotFoundException("缺少本地后端。", server);
            ProcessStartInfo start = new ProcessStartInfo(node, Quote(server) + " --port " + Port + " --data-root " + Quote(dataRoot))
            {
                WorkingDirectory = root,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden
            };
            Process.Start(start);
            for (int index = 0; index < 40 && !ServerReady(statusUrl); index++) Thread.Sleep(250);
        }
        if (!ServerReady(statusUrl)) throw new InvalidOperationException("本地服务未能在 8003 端口启动。");
        Process.Start(new ProcessStartInfo("http://127.0.0.1:" + Port + "/digital-human.html") { UseShellExecute = true });
    }

    private static string ReadDataRoot(string root)
    {
        string config = Path.Combine(root, "data-location.txt");
        try
        {
            if (File.Exists(config))
            {
                string configured = Environment.ExpandEnvironmentVariables(File.ReadAllText(config, Encoding.UTF8).Trim());
                if (!String.IsNullOrWhiteSpace(configured) && Directory.Exists(configured))
                    return Path.GetFullPath(configured);
            }
        }
        catch { }
        return root;
    }

    private static bool ServerReady(string url)
    {
        try
        {
            using (WebClient client = NewClient())
            {
                client.Encoding = Encoding.UTF8;
                string response = client.DownloadString(url);
                return response.Contains("\"ok\":true");
            }
        }
        catch { return false; }
    }

    private static WebClient NewClient()
    {
        WebClient client = new WebClient();
        client.Headers[HttpRequestHeader.UserAgent] = "Avatar-Studio-V3-Updater";
        client.Encoding = Encoding.UTF8;
        return client;
    }

    private static Version ReadCurrentVersion(string root)
    {
        try
        {
            string json = File.ReadAllText(Path.Combine(root, "version.json"), Encoding.UTF8);
            IDictionary data = (IDictionary)new JavaScriptSerializer().DeserializeObject(json);
            Version parsed;
            if (Version.TryParse(Convert.ToString(data["version"]), out parsed)) return parsed;
        }
        catch { }
        return new Version(0, 0, 0);
    }

    private static string FindAssetUrl(IDictionary release, string name)
    {
        object assetsValue;
        if (!release.Contains("assets") || (assetsValue = release["assets"]) == null) return "";
        object[] assets = assetsValue as object[];
        if (assets == null) return "";
        foreach (object value in assets)
        {
            IDictionary asset = value as IDictionary;
            if (asset != null && String.Equals(Convert.ToString(asset["name"]), name, StringComparison.OrdinalIgnoreCase))
                return Convert.ToString(asset["browser_download_url"]);
        }
        return "";
    }

    private static string FindNode(string root)
    {
        string bundled = Path.Combine(root, "runtime", "node.exe");
        if (File.Exists(bundled)) return bundled;
        return FindOnPath("node.exe");
    }

    private static string FindFfmpeg(string root)
    {
        string dataRoot = ReadDataRoot(root);
        string[] candidates = {
            Path.Combine(root, "ffmpeg.exe"),
            Path.Combine(root, "runtime", "ffmpeg", "bin", "ffmpeg.exe"),
            Path.Combine(dataRoot, "ffmpeg.exe")
        };
        foreach (string candidate in candidates) if (File.Exists(candidate)) return candidate;
        return FindOnPath("ffmpeg.exe");
    }

    private static string FindOnPath(string file)
    {
        foreach (string folder in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
        {
            try
            {
                string candidate = Path.Combine(folder.Trim(), file);
                if (File.Exists(candidate)) return candidate;
            }
            catch { }
        }
        return "";
    }

    private static string Quote(string value) { return "\"" + value.Replace("\"", "") + "\""; }
}
