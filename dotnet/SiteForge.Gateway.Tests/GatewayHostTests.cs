using System.Net;
using Microsoft.Extensions.DependencyInjection;
using Xunit;

public sealed class GatewayHostTests
{
    [Fact]
    public void ParseTrustedProxyAddressesRejectsInvalidInput()
    {
        var exception = Assert.Throws<InvalidOperationException>(
            () => GatewayOptions.ParseTrustedProxyAddresses("127.0.0.1,invalid"));

        Assert.Contains("invalid", exception.Message);
    }

    [Fact]
    public async Task CreateApplicationRegistersTheGatewayServices()
    {
        var repositoryRoot = FindRepositoryRoot();
        var originalRoot = Environment.GetEnvironmentVariable("SITEFORGE_ROOT");
        try
        {
            Environment.SetEnvironmentVariable("SITEFORGE_ROOT", repositoryRoot);
            await using var application = GatewayHost.CreateApplication(
                ["--urls=http://127.0.0.1:0"]);

            Assert.NotNull(application.Services.GetRequiredService<
                PublicPageRequestHandler>());
            Assert.NotNull(application.Services.GetRequiredService<
                GatewayHealthCheck>());
            Assert.Equal(
                repositoryRoot,
                application.Services.GetRequiredService<GatewayOptions>()
                    .RepositoryRoot);
        }
        finally
        {
            Environment.SetEnvironmentVariable(
                "SITEFORGE_ROOT",
                originalRoot);
        }
    }

    [Theory]
    [InlineData(HttpStatusCode.OK, true)]
    [InlineData(HttpStatusCode.ServiceUnavailable, false)]
    public async Task HealthCheckUsesTheBackendStatus(
        HttpStatusCode statusCode,
        bool expected)
    {
        using var client = new HttpClient(
            new StubHttpMessageHandler(statusCode))
        {
            BaseAddress = new Uri("http://127.0.0.1:5001")
        };
        var healthCheck = new GatewayHealthCheck(client);

        var ready = await healthCheck.IsBackendReadyAsync(
            CancellationToken.None);

        Assert.Equal(expected, ready);
    }

    private static string FindRepositoryRoot()
    {
        for (var directory = new DirectoryInfo(AppContext.BaseDirectory);
             directory is not null;
             directory = directory.Parent)
        {
            if (File.Exists(Path.Combine(directory.FullName, "README.md"))
                && Directory.Exists(Path.Combine(directory.FullName, "static")))
            {
                return directory.FullName;
            }
        }

        throw new DirectoryNotFoundException(
            "Could not locate the repository root.");
    }

    private sealed class StubHttpMessageHandler(
        HttpStatusCode statusCode) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request,
            CancellationToken cancellationToken)
        {
            return Task.FromResult(new HttpResponseMessage(statusCode));
        }
    }
}
