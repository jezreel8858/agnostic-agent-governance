// Windows x64, .NET Framework 4.8. No shell, working directory change or console output.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

internal static class Aag {
    public sealed class Selection {
        public int schema { get; set; }
        public string active { get; set; }
    }

    // Use a job for the child tree. Closing stdio normally still lets the MCP SDK shut down.
    [DllImport("kernel32.dll")] static extern IntPtr CreateJobObject(IntPtr security, string name);
    [DllImport("kernel32.dll")] static extern bool SetInformationJobObject(
        IntPtr job, int kind, byte[] data, uint length);
    [DllImport("kernel32.dll")] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);

    // Inverse of the Windows argv parser, including empty arguments and trailing slashes.
    static string Quote(string arg) {
        var result = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in arg) {
            if (c == '\\') { ++slashes; continue; }
            result.Append('\\', c == '"' ? slashes * 2 + 1 : slashes).Append(c);
            slashes = 0;
        }
        return result.Append('\\', 2 * slashes).Append('"').ToString();
    }

    static void Direct(string path) {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new IOException();
    }

    static int Main(string[] args) {
        try {
            var bin = new DirectoryInfo(AppDomain.CurrentDomain.BaseDirectory);
            var home = bin.Parent.FullName;
            var state = Path.Combine(home, "state");
            foreach (var path in new[] {home, bin.FullName, state, Path.Combine(state, "guard")})
                Direct(path);
            using (File.Open(Path.Combine(state, "guard"), FileMode.Open, FileAccess.Read, FileShare.Read)) {
                var receipt = Path.Combine(state, "standalone.json");
                Direct(receipt);
                var selection = new JavaScriptSerializer().Deserialize<Selection>(File.ReadAllText(receipt));
                if (selection.schema != 1 || !Regex.IsMatch(selection.active, @"\A[0-9a-f]{32}\z"))
                    throw new InvalidDataException();
                var exe = home;
                foreach (var part in new[] {"versions", selection.active, "python", "python.exe"}) {
                    exe = Path.Combine(exe, part);
                    Direct(exe);
                }
                bool stage = args.Length == 2 && args[0] == "--stage-aag-uninstall";
                if (File.Exists(Path.Combine(state, "installing.json")) ||
                    (!stage && File.Exists(Path.Combine(state, "removing.json"))))
                    throw new IOException();
                string command = stage ? "-m aag.adapters.standalone stage " + Quote(home) + " " + Quote(args[1])
                    : "-m aag " + String.Join(" ", args.Select(Quote));
                var start = new ProcessStartInfo(exe, "-I -B -X utf8 " + command) { UseShellExecute = false };
                start.EnvironmentVariables["AAG_CONFIG_FILE"] = Path.Combine(home, "config", "config.toml");
                start.EnvironmentVariables.Remove("AAG_RUNTIME_DIR");
                var job = CreateJobObject(IntPtr.Zero, null);
                try {
                    // JOBOBJECT_EXTENDED_LIMIT_INFORMATION on x64, KILL_ON_JOB_CLOSE.
                    var limits = new byte[144];
                    BitConverter.GetBytes(0x2000u).CopyTo(limits, 16);
                    if (!SetInformationJobObject(job, 9, limits, (uint)limits.Length))
                        throw new IOException();
                    Console.CancelKeyPress += (s, e) => e.Cancel = true;
                    using (var child = Process.Start(start)) {
                        if (!AssignProcessToJobObject(job, child.Handle) && !child.HasExited) {
                            child.Kill();
                            throw new IOException();
                        }
                        child.WaitForExit();
                        return child.ExitCode;
                    }
                } finally { CloseHandle(job); }
            }
        } catch (Exception) {
            Console.Error.WriteLine("AAG unavailable. Finish maintenance or run the trusted installer to repair.");
            return 70;
        }
    }
}
