using System;
using System.Collections;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class AvatarStudioSetup
{
    private const string LatestReleaseApi = "https://api.github.com/repos/3207731994gjq-hue/Avatar-Studio-V3/releases/latest";
    private const string AssetName = "Avatar-Studio-V3-win-x64.zip";
    private static readonly string[] ProtectedPrefixes = {
        "voice-studio/models/", "voice-studio/jobs/", "voice-studio/output/",
        "voice-studio/cache/", "voice-studio/backups/", "voice-studio/downloads/",
        "voice-studio/.venv", "voice-studio/engines/", "voice-studio/runtime/",
        "data-location.txt"
    };

    [STAThread]
    private static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        string target = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AvatarStudioV3");
        try
        {
            Directory.CreateDirectory(target);
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            string zip = Path.Combine(Path.GetTempPath(), "Avatar-Studio-V3-latest.zip");
            using (WebClient client = new WebClient())
            {
                client.Headers[HttpRequestHeader.UserAgent] = "Avatar-Studio-V3-Setup";
                client.Encoding = Encoding.UTF8;
                IDictionary release = (IDictionary)new JavaScriptSerializer().DeserializeObject(client.DownloadString(LatestReleaseApi));
                string url = FindAssetUrl(release);
                if (String.IsNullOrWhiteSpace(url)) throw new InvalidOperationException("GitHub 最新版本中没有 Windows 安装包。");
                client.DownloadFile(url, zip);
            }
            ExtractSafely(zip, target);
            TryDelete(zip);
            TryUseLegacyData(target);
            CreateShortcut(target);
            string runtimeSetup = Path.Combine(target, "SetupRuntime.ps1");
            Process runtime = Process.Start(new ProcessStartInfo("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -File \"" + runtimeSetup + "\"")
            {
                UseShellExecute = true,
                WorkingDirectory = target,
                WindowStyle = ProcessWindowStyle.Normal
            });
            runtime.WaitForExit();
            if (runtime.ExitCode != 0) throw new InvalidOperationException("便携运行环境安装未完成。");
            MessageBox.Show(
                "Avatar Studio V3 已安装。\r\n\r\nAI 模型和用户数据会保存在安装目录中，软件更新不会删除它们。",
                "安装完成",
                MessageBoxButtons.OK,
                MessageBoxIcon.Information);
            Process.Start(new ProcessStartInfo(Path.Combine(target, "AvatarStudio.exe"), "--skip-update") { UseShellExecute = true, WorkingDirectory = target });
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "Avatar Studio V3 安装失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private static string FindAssetUrl(IDictionary release)
    {
        object[] assets = release["assets"] as object[];
        if (assets == null) return "";
        foreach (object value in assets)
        {
            IDictionary asset = value as IDictionary;
            if (asset != null && String.Equals(Convert.ToString(asset["name"]), AssetName, StringComparison.OrdinalIgnoreCase))
                return Convert.ToString(asset["browser_download_url"]);
        }
        return "";
    }

    private static void ExtractSafely(string zip, string targetRoot)
    {
        string root = Path.GetFullPath(targetRoot).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        using (ZipArchive archive = ZipFile.OpenRead(zip))
        {
            foreach (ZipArchiveEntry entry in archive.Entries)
            {
                string relative = entry.FullName.Replace('\\', '/').TrimStart('/');
                if (String.IsNullOrWhiteSpace(relative) || IsProtected(relative)) continue;
                string destination = Path.GetFullPath(Path.Combine(root, relative.Replace('/', Path.DirectorySeparatorChar)));
                if (!destination.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("安装包路径不安全。");
                if (String.IsNullOrEmpty(entry.Name)) { Directory.CreateDirectory(destination); continue; }
                Directory.CreateDirectory(Path.GetDirectoryName(destination));
                using (Stream input = entry.Open())
                using (FileStream output = new FileStream(destination, FileMode.Create, FileAccess.Write, FileShare.None)) input.CopyTo(output);
            }
        }
    }

    private static bool IsProtected(string relative)
    {
        foreach (string prefix in ProtectedPrefixes)
            if (relative.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) return true;
        return relative.EndsWith(".log", StringComparison.OrdinalIgnoreCase);
    }

    private static void CreateShortcut(string target)
    {
        string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
        string link = Path.Combine(desktop, "Avatar Studio V3.lnk");
        string command = "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:AVATAR_LINK);$s.TargetPath=$env:AVATAR_TARGET;$s.WorkingDirectory=$env:AVATAR_WORKDIR;$s.Save()";
        string encoded = Convert.ToBase64String(Encoding.Unicode.GetBytes(command));
        ProcessStartInfo info = new ProcessStartInfo("powershell.exe", "-NoProfile -NonInteractive -EncodedCommand " + encoded)
        {
            UseShellExecute = false,
            CreateNoWindow = true
        };
        info.EnvironmentVariables["AVATAR_LINK"] = link;
        info.EnvironmentVariables["AVATAR_TARGET"] = Path.Combine(target, "AvatarStudio.exe");
        info.EnvironmentVariables["AVATAR_WORKDIR"] = target;
        Process shortcut = Process.Start(info);
        shortcut.WaitForExit();
        if (shortcut.ExitCode != 0 || !File.Exists(link))
            throw new InvalidOperationException("桌面快捷方式创建失败，但软件文件已经安装完成。");
    }

    private static void TryUseLegacyData(string target)
    {
        string config = Path.Combine(target, "data-location.txt");
        if (File.Exists(config)) return;
        string documents = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
        string legacy = Path.Combine(documents, "音效翻译软件");
        string marker = Path.Combine(legacy, "voice-studio", "models", "echomimic-v3", "EchoMimicV3", "echomimicv3-flash-pro", "diffusion_pytorch_model.safetensors");
        if (File.Exists(marker))
            File.WriteAllText(config, legacy + Environment.NewLine, new UTF8Encoding(false));
    }

    private static void TryDelete(string path) { try { File.Delete(path); } catch { } }
}
