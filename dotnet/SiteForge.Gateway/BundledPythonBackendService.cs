using System.Diagnostics;

public sealed class BundledPythonBackendService : IHostedService
{
    private readonly string _root;
    private readonly string[] _pythonArguments;
    private readonly int _pythonPort;
    private readonly IHostApplicationLifetime _applicationLifetime;
    private readonly ILogger<BundledPythonBackendService> _logger;
    private Process? _process;

    public BundledPythonBackendService(
        string root,
        string[] pythonArguments,
        int pythonPort,
        IHostApplicationLifetime applicationLifetime,
        ILogger<BundledPythonBackendService> logger)
    {
        _root = root;
        _pythonArguments = pythonArguments;
        _pythonPort = pythonPort;
        _applicationLifetime = applicationLifetime;
        _logger = logger;
    }

    public async Task StartAsync(CancellationToken cancellationToken)
    {
        _process = BundleRuntime.StartPythonBackend(_root, _pythonArguments);
        _process.EnableRaisingEvents = true;
        _process.Exited += (_, _) =>
        {
            if (!_applicationLifetime.ApplicationStopping.IsCancellationRequested)
            {
                _logger.LogError("The Python backend exited; stopping the SiteForge gateway.");
                _applicationLifetime.StopApplication();
            }
        };

        try
        {
            await BundleRuntime.WaitForPythonBackendAsync(_process, _pythonPort, cancellationToken);
        }
        catch
        {
            BundleRuntime.StopPythonBackend(_process);
            _process = null;
            throw;
        }
    }

    public Task StopAsync(CancellationToken cancellationToken)
    {
        if (_process is not null)
        {
            BundleRuntime.StopPythonBackend(_process);
            _process = null;
        }
        return Task.CompletedTask;
    }
}
