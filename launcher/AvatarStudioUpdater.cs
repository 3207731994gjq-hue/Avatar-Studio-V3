using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Threading;
using System.Windows.Forms;

internal static class AvatarStudioUpdater
{
    private static readonly string[] ProtectedPrefixes = {
        "voice-studio/models/", "voice-studio/jobs/", "voice-studio/output/",
        "voice-studio/cache/", "voice-studio/backups/", "voice-studio/downloads/",
        "voice-studio/.venv", "voice-studio/engines/", "voice-studio/runtime/",
        "data-location.txt"
    };

    [STAThread]
    private static void Main(string[] args)
    {
        if (args.Length < 3) return;
        bool noRestart = Array.IndexOf(args, "--no-restart") >= 0;
        int parentPid;
        Int32.TryParse(args[0], out parentPid);
        string zip = Path.GetFullPath(args[1]);
        string target = Path.GetFullPath(args[2]).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        string log = Path.Combine(target, "avatar-update.log");
        try
        {
            WaitForParent(parentPid);
            using (ZipArchive archive = ZipFile.OpenRead(zip))
            {
                foreach (ZipArchiveEntry entry in archive.Entries)
                {
                    string relative = entry.FullName.Replace('\\', '/').TrimStart('/');
                    if (String.IsNullOrWhiteSpace(relative) || IsProtected(relative)) continue;
                    string destination = Path.GetFullPath(Path.Combine(target, relative.Replace('/', Path.DirectorySeparatorChar)));
                    if (!destination.StartsWith(target, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("更新包包含不安全路径：" + relative);
                    if (String.IsNullOrEmpty(entry.Name))
                    {
                        Directory.CreateDirectory(destination);
                        continue;
                    }
                    Directory.CreateDirectory(Path.GetDirectoryName(destination));
                    CopyEntry(entry, destination);
                }
            }
            TryDelete(zip);
            File.AppendAllText(log, DateTime.Now.ToString("s") + " update completed" + Environment.NewLine);
            if (!noRestart)
            {
                string launcher = Path.Combine(target, "AvatarStudio.exe");
                Process.Start(new ProcessStartInfo(launcher, "--updated") { UseShellExecute = true, WorkingDirectory = target });
            }
        }
        catch (Exception error)
        {
            try { File.AppendAllText(log, DateTime.Now.ToString("s") + " " + error + Environment.NewLine); } catch { }
            MessageBox.Show(error.Message, "Avatar Studio V3 更新失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
        finally
        {
            ScheduleSelfCleanup();
        }
    }

    private static bool IsProtected(string relative)
    {
        foreach (string prefix in ProtectedPrefixes)
            if (relative.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) return true;
        return relative.EndsWith(".log", StringComparison.OrdinalIgnoreCase);
    }

    private static void WaitForParent(int pid)
    {
        if (pid <= 0) return;
        try { Process.GetProcessById(pid).WaitForExit(30000); } catch { }
    }

    private static void CopyEntry(ZipArchiveEntry entry, string destination)
    {
        Exception last = null;
        for (int attempt = 0; attempt < 20; attempt++)
        {
            try
            {
                using (Stream input = entry.Open())
                using (FileStream output = new FileStream(destination, FileMode.Create, FileAccess.Write, FileShare.None))
                    input.CopyTo(output);
                File.SetLastWriteTime(destination, entry.LastWriteTime.LocalDateTime);
                return;
            }
            catch (Exception error) { last = error; Thread.Sleep(300); }
        }
        throw new IOException("无法更新文件：" + destination, last);
    }

    private static void TryDelete(string path) { try { File.Delete(path); } catch { } }

    private static void ScheduleSelfCleanup()
    {
        try
        {
            string self = Process.GetCurrentProcess().MainModule.FileName;
            string temporaryRoot = Path.GetFullPath(Path.GetTempPath()).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            string fullSelf = Path.GetFullPath(self);
            if (!fullSelf.StartsWith(temporaryRoot, StringComparison.OrdinalIgnoreCase)
                || !Path.GetFileName(fullSelf).StartsWith("AvatarStudioUpdater-", StringComparison.OrdinalIgnoreCase)) return;
            string safeSelf = fullSelf.Replace("'", "''");
            string script = "Wait-Process -Id " + Process.GetCurrentProcess().Id + " -ErrorAction SilentlyContinue; Remove-Item -LiteralPath '" + safeSelf + "' -Force -ErrorAction SilentlyContinue";
            Process.Start(new ProcessStartInfo("powershell.exe", "-NoProfile -WindowStyle Hidden -Command \"" + script + "\"")
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden
            });
        }
        catch { }
    }

}
