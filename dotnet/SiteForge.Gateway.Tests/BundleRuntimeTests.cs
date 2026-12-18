using Xunit;

public sealed class BundleRuntimeTests
{
    [Fact]
    public void ParseArgumentsSeparatesGatewayOptionsFromPythonArguments()
    {
        var runtimeDirectory = Path.Combine(Path.GetTempPath(), "SiteForge", "instance");
        var environmentFile = Path.Combine(runtimeDirectory, ".env");

        var options = BundleRuntime.ParseArguments(
        [
            "--runtime-dir", runtimeDirectory,
            "--env-file", environmentFile,
            "--port=8080",
            "--logging:LogLevel:Default=Debug",
            "--",
            "--prod",
            "--port", "5012"
        ]);

        Assert.Equal(Path.GetFullPath(runtimeDirectory), options.RuntimeDirectory);
        Assert.Equal(Path.GetFullPath(environmentFile), options.EnvironmentFile);
        Assert.Equal(8080, options.GatewayPort);
        Assert.Equal(["--logging:LogLevel:Default=Debug"], options.HostArguments);
        Assert.Equal(["--prod", "--port", "5012"], options.PythonArguments);
        Assert.Equal(5012, BundleRuntime.GetPythonBackendPort(options.PythonArguments));
    }

    [Fact]
    public void EnvironmentFileLoadsValuesWithoutReplacingExistingEnvironment()
    {
        var path = Path.GetTempFileName();
        var loadedVariable = $"SITEFORGE_TEST_{Guid.NewGuid():N}";
        var existingVariable = $"SITEFORGE_TEST_{Guid.NewGuid():N}";
        var originalExistingValue = Environment.GetEnvironmentVariable(existingVariable);
        try
        {
            Environment.SetEnvironmentVariable(existingVariable, "from-process");
            File.WriteAllText(path, $"{loadedVariable}=\"from-file value\"\n{existingVariable}=from-file\n");

            BundleRuntime.LoadConfiguredEnvironmentFile(path);

            Assert.Equal("from-file value", Environment.GetEnvironmentVariable(loadedVariable));
            Assert.Equal("from-process", Environment.GetEnvironmentVariable(existingVariable));
        }
        finally
        {
            Environment.SetEnvironmentVariable(loadedVariable, null);
            Environment.SetEnvironmentVariable(existingVariable, originalExistingValue);
            File.Delete(path);
        }
    }
}
