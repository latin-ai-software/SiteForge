using System.Net;
using System.Net.Http;
using System.Threading.RateLimiting;
using Microsoft.AspNetCore.HttpOverrides;
using Microsoft.AspNetCore.RateLimiting;
using Microsoft.Extensions.FileProviders;
using Yarp.ReverseProxy.Configuration;

public static class GatewayHost
{
    public static void Run(string[] arguments)
    {
        CreateApplication(arguments).Run();
    }

    public static WebApplication CreateApplication(string[] arguments)
    {
        var bundledRuntime = BundleRuntime.ContainsPayload();
        var hostArguments = arguments;
        var pythonArguments = Array.Empty<string>();
        var pythonBackendPort = 5001;
        string? bundledRoot = null;

        if (bundledRuntime)
        {
            var launchOptions = BundleRuntime.ParseArguments(arguments);
            hostArguments = launchOptions.HostArguments;
            pythonArguments = launchOptions.PythonArguments;
            pythonBackendPort = BundleRuntime.GetPythonBackendPort(
                pythonArguments);
            var loadedEnvironmentFile =
                BundleRuntime.LoadConfiguredEnvironmentFile(
                    launchOptions.EnvironmentFile);
            bundledRoot = BundleRuntime.Prepare(
                launchOptions.RuntimeDirectory);
            BundleRuntime.LoadRuntimeEnvironmentFile(
                bundledRoot,
                loadedEnvironmentFile);
            BundleRuntime.ConfigureEnvironment(
                bundledRoot,
                pythonBackendPort,
                launchOptions.GatewayPort);
        }

        var builder = WebApplication.CreateBuilder(hostArguments);
        var repositoryRoot = bundledRoot
            ?? Environment.GetEnvironmentVariable("SITEFORGE_ROOT")
            ?? Path.GetFullPath(
                Path.Combine(builder.Environment.ContentRootPath, "..", ".."));
        var options = GatewayOptions.FromEnvironment(repositoryRoot);
        if (!Directory.Exists(options.StaticDirectory))
        {
            throw new DirectoryNotFoundException(
                $"Static asset directory was not found: " +
                options.StaticDirectory);
        }

        ConfigureServices(
            builder,
            options,
            bundledRuntime,
            repositoryRoot,
            pythonArguments,
            pythonBackendPort);

        var application = builder.Build();
        ConfigurePipeline(application, options);
        PublicPageEndpoints.Map(application);
        return application;
    }

    private static void ConfigureServices(
        WebApplicationBuilder builder,
        GatewayOptions options,
        bool bundledRuntime,
        string repositoryRoot,
        string[] pythonArguments,
        int pythonBackendPort)
    {
        if (bundledRuntime)
        {
            builder.Services.AddHostedService(serviceProvider =>
                new BundledPythonBackendService(
                    repositoryRoot,
                    pythonArguments,
                    pythonBackendPort,
                    serviceProvider.GetRequiredService<IHostApplicationLifetime>(),
                    serviceProvider.GetRequiredService<
                        ILogger<BundledPythonBackendService>>()));
        }

        builder.Services.AddSingleton(options);
        builder.Services.AddMemoryCache();
        builder.Services.AddSingleton<PublicPageDataCache>();
        builder.Services.AddSingleton<SiteDataStore>();
        builder.Services.AddSingleton(new PublicPageRenderer(
            options.RepositoryRoot));
        builder.Services.AddSingleton<PublicPageRequestHandler>();
        builder.Services.AddSingleton<BackendProxy>();
        builder.Services.AddSingleton<GatewayHealthCheck>();
        builder.Services.AddHttpForwarder();
        builder.Services.AddSingleton(new HttpMessageInvoker(
            new SocketsHttpHandler
            {
                AllowAutoRedirect = false,
                UseCookies = false,
                PooledConnectionLifetime = TimeSpan.FromMinutes(2)
            }));
        builder.Services.AddSingleton(new HttpClient
        {
            BaseAddress = options.BackendAddress,
            Timeout = TimeSpan.FromSeconds(3)
        });

        builder.Services.Configure<ForwardedHeadersOptions>(forwarded =>
        {
            forwarded.ForwardedHeaders =
                ForwardedHeaders.XForwardedFor
                | ForwardedHeaders.XForwardedProto;
            forwarded.ForwardLimit = 1;
            forwarded.KnownIPNetworks.Clear();
            forwarded.KnownProxies.Clear();
            foreach (var address in options.TrustedProxyAddresses)
            {
                forwarded.KnownProxies.Add(address);
            }
        });

        builder.Services.AddRateLimiter(rateLimiter =>
        {
            rateLimiter.RejectionStatusCode =
                StatusCodes.Status429TooManyRequests;
            rateLimiter.AddPolicy(
                "public-pages",
                context => RateLimitPartition.GetSlidingWindowLimiter(
                    context.Connection.RemoteIpAddress?.ToString() ?? "unknown",
                    _ => new SlidingWindowRateLimiterOptions
                    {
                        PermitLimit = 100,
                        Window = TimeSpan.FromSeconds(60),
                        SegmentsPerWindow = 6,
                        QueueLimit = 0,
                        AutoReplenishment = true
                    }));
        });

        builder.Services
            .AddReverseProxy()
            .LoadFromMemory(
                [
                    new RouteConfig
                    {
                        RouteId = "flask-fallback",
                        ClusterId = "flask",
                        Match = new RouteMatch { Path = "{**catch-all}" }
                    }
                ],
                [
                    new ClusterConfig
                    {
                        ClusterId = "flask",
                        Destinations = new Dictionary<string, DestinationConfig>
                        {
                            ["flask"] = new()
                            {
                                Address = options.BackendAddress.ToString()
                                    .TrimEnd('/') + "/"
                            }
                        }
                    }
                ]);
    }

    private static void ConfigurePipeline(
        WebApplication application,
        GatewayOptions options)
    {
        application.UseForwardedHeaders();
        application.UseSiteForgeSecurityHeaders();
        application.UseRateLimiter();
        application.UseStaticFiles(new StaticFileOptions
        {
            FileProvider = new PhysicalFileProvider(options.StaticDirectory),
            RequestPath = "/static"
        });
    }
}
