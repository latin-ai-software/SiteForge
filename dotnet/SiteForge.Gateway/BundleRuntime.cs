using System.Diagnostics;
using System.IO.Compression;
using System.Net.Sockets;
using System.Reflection;

public sealed record BundleLaunchOptions(
    string[] HostArguments,
    string[] PythonArguments,
    string? RuntimeDirectory,
    string? EnvironmentFile,
    int? GatewayPort);

public static class BundleRuntime
{
    private const string PayloadResourceName = "SiteForge.Payload.zip";
    private const string PayloadHashName = ".siteforge_payload_hash";

    public static bool ContainsPayload() =>
        Assembly.GetExecutingAssembly().GetManifestResourceNames().Contains(PayloadResourceName);

    public static BundleLaunchOptions ParseArguments(string[] arguments)
    {
        var hostArguments = new List<string>();
        var pythonArguments = new List<string>();
        string? runtimeDirectory = null;
        string? environmentFile = null;
        int? gatewayPort = null;
        var forwardToPython = false;

        for (var index = 0; index < arguments.Length; index++)
        {
            var argument = arguments[index];
            if (forwardToPython)
            {
                pythonArguments.Add(argument);
                continue;
            }

            if (argument == "--")
            {
                forwardToPython = true;
                continue;
            }

            var separator = argument.IndexOf('=');
            var option = separator < 0 ? argument : argument[..separator];
            var inlineValue = separator < 0 ? null : argument[(separator + 1)..];
            if (option is "--runtime-dir" or "--env-file" or "--port")
            {
                var value = inlineValue;
                if (value is null)
                {
                    if (++index >= arguments.Length)
                    {
                        throw new ArgumentException($"Missing value for {option}.");
                    }
                    value = arguments[index];
                }
                if (string.IsNullOrWhiteSpace(value))
                {
                    throw new ArgumentException($"A non-empty value is required for {option}.");
                }

                switch (option)
                {
                    case "--runtime-dir":
                        runtimeDirectory = Path.GetFullPath(value);
                        break;
                    case "--env-file":
                        environmentFile = Path.GetFullPath(value);
                        break;
                    case "--port":
                        gatewayPort = ParsePort(value, option);
                        break;
                }
                continue;
            }

            hostArguments.Add(argument);
        }

        if (gatewayPort.HasValue && hostArguments.Any(argument =>
            argument == "--urls" || argument.StartsWith("--urls=", StringComparison.Ordinal)))
        {
            throw new ArgumentException("Use either --port or --urls to configure the gateway listener, not both.");
        }

        return new BundleLaunchOptions(
            hostArguments.ToArray(),
            pythonArguments.ToArray(),
            runtimeDirectory,
            environmentFile,
            gatewayPort);
    }

    public static int GetPythonBackendPort(string[] arguments)
    {
        var port = 5001;
        for (var index = 0; index < arguments.Length; index++)
        {
            var argument = arguments[index];
            if (argument == "--port")
            {
                if (++index >= arguments.Length)
                {
                    throw new ArgumentException("Missing value for Python --port.");
                }
                port = ParsePort(arguments[index], "Python --port");
            }
            else if (argument.StartsWith("--port=", StringComparison.Ordinal))
            {
                port = ParsePort(argument["--port=".Length..], "Python --port");
            }
        }

        return port;
    }

    public static string? LoadConfiguredEnvironmentFile(string? configuredPath)
    {
        var path = configuredPath ?? Environment.GetEnvironmentVariable("SITEFORGE_ENV_FILE");
        if (string.IsNullOrWhiteSpace(path))
        {
            return null;
        }

        path = Path.GetFullPath(path);
        LoadEnvironmentFile(path);
        return path;
    }

    public static void LoadRuntimeEnvironmentFile(string runtimeRoot, string? alreadyLoadedPath)
    {
        if (alreadyLoadedPath is not null)
        {
            return;
        }

        var path = Path.Combine(runtimeRoot, ".env");
        if (File.Exists(path))
        {
            LoadEnvironmentFile(path);
        }
    }

    public static void ConfigureEnvironment(string root, int backendPort, int? gatewayPort)
    {
        Environment.SetEnvironmentVariable("SITEFORGE_ROOT", root);
        Environment.SetEnvironmentVariable("PYTHON_BACKEND_URL", $"http://127.0.0.1:{backendPort}");
        SetDefaultEnvironmentVariable("TRUSTED_PROXY_IPS", "127.0.0.1");
        SetDefaultEnvironmentVariable("ASPNETCORE_TRUSTED_PROXIES", "127.0.0.1");
        if (gatewayPort.HasValue)
        {
            Environment.SetEnvironmentVariable("ASPNETCORE_URLS", $"http://0.0.0.0:{gatewayPort.Value}");
        }
        else
        {
            SetDefaultEnvironmentVariable("ASPNETCORE_URLS", "http://0.0.0.0:5000");
        }
        SetDefaultEnvironmentVariable("PYTHONIOENCODING", "utf-8");
    }

    public static string Prepare(string? requestedRuntimeDirectory)
    {
        var root = requestedRuntimeDirectory
            ?? Environment.GetEnvironmentVariable("SITEFORGE_BUNDLE_DIRECTORY");
        if (string.IsNullOrWhiteSpace(root))
        {
            root = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrWhiteSpace(root))
            {
                root = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            }
            if (string.IsNullOrWhiteSpace(root))
            {
                throw new InvalidOperationException("Could not determine a writable SiteForge runtime directory.");
            }
            root = Path.Combine(root, "SiteForge", "runtime");
        }

        root = Path.GetFullPath(root);
        Directory.CreateDirectory(root);
        using var payload = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadResourceName)
            ?? throw new InvalidOperationException("The bundled SiteForge application payload is missing.");
        using var archive = new ZipArchive(payload, ZipArchiveMode.Read);
        var hashEntry = archive.GetEntry(PayloadHashName)
            ?? throw new InvalidOperationException("The bundled SiteForge application payload has no hash.");
        using var hashReader = new StreamReader(hashEntry.Open());
        var payloadHash = hashReader.ReadToEnd();
        var hashPath = Path.Combine(root, PayloadHashName);
        if (File.Exists(hashPath)
            && string.Equals(File.ReadAllText(hashPath), payloadHash, StringComparison.Ordinal))
        {
            return root;
        }

        archive.ExtractToDirectory(root, overwriteFiles: true);

        return root;
    }

    public static Process StartPythonBackend(string root, string[] pythonArguments)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = FindPythonExecutable(),
            WorkingDirectory = root,
            UseShellExecute = false
        };
        startInfo.ArgumentList.Add("app.py");
        startInfo.ArgumentList.Add("--port");
        startInfo.ArgumentList.Add("5001");
        foreach (var argument in pythonArguments)
        {
            startInfo.ArgumentList.Add(argument);
        }

        return Process.Start(startInfo)
            ?? throw new InvalidOperationException("Could not start the Python backend.");
    }

    public static async Task WaitForPythonBackendAsync(
        Process process,
        int port,
        CancellationToken cancellationToken)
    {
        var timeout = TimeProvider.System.GetUtcNow().AddSeconds(60);
        while (TimeProvider.System.GetUtcNow() < timeout)
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (process.HasExited)
            {
                throw new InvalidOperationException(
                    $"The Python backend exited during startup with code {process.ExitCode}.");
            }

            using var client = new TcpClient();
            try
            {
                await client.ConnectAsync("127.0.0.1", port, cancellationToken);
                return;
            }
            catch (SocketException)
            {
                await Task.Delay(TimeSpan.FromMilliseconds(250), cancellationToken);
            }
        }

        throw new TimeoutException($"The Python backend did not start listening on port {port} within 60 seconds.");
    }

    public static void StopPythonBackend(Process process)
    {
        if (!process.HasExited)
        {
            try
            {
                process.Kill(entireProcessTree: true);
                process.WaitForExit();
            }
            catch (InvalidOperationException) when (process.HasExited)
            {
            }
        }
        process.Dispose();
    }

    private static string FindPythonExecutable()
    {
        var virtualEnvironment = Environment.GetEnvironmentVariable("VIRTUAL_ENV");
        if (!string.IsNullOrWhiteSpace(virtualEnvironment))
        {
            var environmentPython = Path.Combine(
                virtualEnvironment,
                OperatingSystem.IsWindows() ? "Scripts" : "bin",
                OperatingSystem.IsWindows() ? "python.exe" : "python");
            if (File.Exists(environmentPython))
            {
                return environmentPython;
            }
        }

        return OperatingSystem.IsWindows() ? "python" : "python3";
    }

    private static int ParsePort(string value, string option)
    {
        if (!int.TryParse(value, out var port) || port is < 1 or > 65535)
        {
            throw new ArgumentException($"{option} must be a port number from 1 to 65535.");
        }

        return port;
    }

    private static void LoadEnvironmentFile(string path)
    {
        if (!File.Exists(path))
        {
            throw new FileNotFoundException($"Environment file was not found: {path}", path);
        }

        var lineNumber = 0;
        foreach (var rawLine in File.ReadLines(path))
        {
            lineNumber++;
            var line = rawLine.Trim();
            if (line.Length == 0 || line.StartsWith('#'))
            {
                continue;
            }
            if (line.StartsWith("export ", StringComparison.Ordinal))
            {
                line = line["export ".Length..].TrimStart();
            }

            var separator = line.IndexOf('=');
            if (separator <= 0)
            {
                throw new InvalidDataException($"Invalid environment assignment on line {lineNumber} of {path}.");
            }

            var name = line[..separator].Trim();
            if (!IsEnvironmentVariableName(name))
            {
                throw new InvalidDataException($"Invalid environment variable name on line {lineNumber} of {path}.");
            }

            var value = line[(separator + 1)..].Trim();
            if (value.StartsWith('"') || value.StartsWith('\''))
            {
                var quote = value[0];
                if (value.Length < 2 || value[^1] != quote)
                {
                    throw new InvalidDataException($"Unterminated environment value on line {lineNumber} of {path}.");
                }
                value = value[1..^1];
            }

            if (Environment.GetEnvironmentVariable(name) is null)
            {
                Environment.SetEnvironmentVariable(name, value);
            }
        }
    }

    private static bool IsEnvironmentVariableName(string name) =>
        name.Length > 0
        && (char.IsAsciiLetter(name[0]) || name[0] == '_')
        && name.All(character => char.IsAsciiLetterOrDigit(character) || character == '_');

    private static void SetDefaultEnvironmentVariable(string name, string value)
    {
        if (Environment.GetEnvironmentVariable(name) is null)
        {
            Environment.SetEnvironmentVariable(name, value);
        }
    }
}
