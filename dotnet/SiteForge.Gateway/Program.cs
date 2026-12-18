using System.Net;
using System.Net.Http;
using System.Text;
using System.Threading.RateLimiting;
using Microsoft.AspNetCore.HttpOverrides;
using Microsoft.AspNetCore.RateLimiting;
using Microsoft.Extensions.FileProviders;
using MySqlConnector;
using Yarp.ReverseProxy.Configuration;
using Yarp.ReverseProxy.Forwarder;

var bundledRuntime = BundleRuntime.ContainsPayload();
var hostArguments = args;
var pythonArguments = Array.Empty<string>();
var pythonBackendPort = 5001;
var bundledRoot = (string?)null;
if (bundledRuntime)
{
    var launchOptions = BundleRuntime.ParseArguments(args);
    hostArguments = launchOptions.HostArguments;
    pythonArguments = launchOptions.PythonArguments;
    pythonBackendPort = BundleRuntime.GetPythonBackendPort(pythonArguments);
    var loadedEnvironmentFile = BundleRuntime.LoadConfiguredEnvironmentFile(launchOptions.EnvironmentFile);
    bundledRoot = BundleRuntime.Prepare(launchOptions.RuntimeDirectory);
    BundleRuntime.LoadRuntimeEnvironmentFile(bundledRoot, loadedEnvironmentFile);
    BundleRuntime.ConfigureEnvironment(bundledRoot, pythonBackendPort, launchOptions.GatewayPort);
}

var builder = WebApplication.CreateBuilder(hostArguments);
var repositoryRoot = bundledRoot
    ?? Environment.GetEnvironmentVariable("SITEFORGE_ROOT")
    ?? Path.GetFullPath(Path.Combine(builder.Environment.ContentRootPath, "..", ".."));
if (bundledRuntime)
{
    builder.Services.AddHostedService(serviceProvider =>
        new BundledPythonBackendService(
            repositoryRoot,
            pythonArguments,
            pythonBackendPort,
            serviceProvider.GetRequiredService<IHostApplicationLifetime>(),
            serviceProvider.GetRequiredService<ILogger<BundledPythonBackendService>>()));
}
var staticDirectory = Path.Combine(repositoryRoot, "static");
if (!Directory.Exists(staticDirectory))
{
    throw new DirectoryNotFoundException($"Static asset directory was not found: {staticDirectory}");
}

var backendAddress = Environment.GetEnvironmentVariable("PYTHON_BACKEND_URL")
    ?? "http://127.0.0.1:5001";
if (!Uri.TryCreate(backendAddress, UriKind.Absolute, out var backendUri)
    || (backendUri.Scheme != Uri.UriSchemeHttp && backendUri.Scheme != Uri.UriSchemeHttps))
{
    throw new InvalidOperationException("PYTHON_BACKEND_URL must be an absolute HTTP or HTTPS URL.");
}

builder.Services.AddSingleton<SiteDataStore>();
builder.Services.AddSingleton(new PublicPageRenderer(repositoryRoot));
builder.Services.AddHttpForwarder();
builder.Services.AddSingleton(new HttpMessageInvoker(new SocketsHttpHandler
{
    AllowAutoRedirect = false,
    UseCookies = false,
    PooledConnectionLifetime = TimeSpan.FromMinutes(2)
}));
builder.Services.Configure<ForwardedHeadersOptions>(options =>
{
    options.ForwardedHeaders = ForwardedHeaders.XForwardedFor | ForwardedHeaders.XForwardedProto;
    options.ForwardLimit = 1;
    options.KnownIPNetworks.Clear();
    options.KnownProxies.Clear();
    foreach (var address in (Environment.GetEnvironmentVariable("ASPNETCORE_TRUSTED_PROXIES") ?? "")
        .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
    {
        if (!IPAddress.TryParse(address, out var proxy))
        {
            throw new InvalidOperationException($"Invalid ASPNETCORE_TRUSTED_PROXIES address: {address}");
        }
        options.KnownProxies.Add(proxy);
    }
});
builder.Services.AddRateLimiter(options =>
{
    options.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
    options.AddPolicy("public-pages", context =>
        RateLimitPartition.GetSlidingWindowLimiter(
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
                    ["flask"] = new() { Address = backendUri.ToString().TrimEnd('/') + "/" }
                }
            }
        ]);

var app = builder.Build();

app.UseForwardedHeaders();
app.Use(async (context, next) =>
{
    context.Response.OnStarting(() =>
    {
        var headers = context.Response.Headers;
        headers["X-Frame-Options"] = "SAMEORIGIN";
        headers["X-Content-Type-Options"] = "nosniff";
        headers["X-XSS-Protection"] = "1; mode=block";
        headers["Referrer-Policy"] = "strict-origin-when-cross-origin";
        headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()";
        headers["Content-Security-Policy"] =
            "default-src 'self'; " +
            "script-src 'self' 'unsafe-inline' https://www.googletagmanager.com https://www.google-analytics.com https://cdn.quilljs.com https://cdn.jsdelivr.net; " +
            "script-src-elem 'self' 'unsafe-inline' https://www.googletagmanager.com https://www.google-analytics.com https://cdn.quilljs.com https://cdn.jsdelivr.net; " +
            "style-src 'self' 'unsafe-inline' https://cdn.quilljs.com https://cdn.jsdelivr.net; " +
            "style-src-elem 'self' 'unsafe-inline' https://cdn.quilljs.com https://cdn.jsdelivr.net; " +
            "img-src 'self' data: https: i.ytimg.com; " +
            "font-src 'self' data:; " +
            "connect-src 'self' https://www.google-analytics.com; " +
            "frame-ancestors 'self'; base-uri 'self'; form-action 'self';";
        if (context.Request.IsHttps || context.Request.Headers["X-Forwarded-Proto"] == "https")
        {
            headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains";
        }
        return Task.CompletedTask;
    });
    await next();
});
app.UseRateLimiter();

app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(staticDirectory),
    RequestPath = "/static"
});

var pythonAddress = backendUri.ToString().TrimEnd('/');
var sessionCookieName = Environment.GetEnvironmentVariable("SESSION_COOKIE_NAME") ?? "siteforge_session";
var logger = app.Logger;

app.MapGet("/", async (
    HttpContext context,
    SiteDataStore dataStore,
    PublicPageRenderer renderer,
    IHttpForwarder forwarder,
    HttpMessageInvoker httpClient) =>
{
    return await RenderOrForward(
        context,
        dataStore,
        renderer,
        forwarder,
        httpClient,
        pythonAddress,
        sessionCookieName,
        logger,
        documents => HtmlPage(renderer.RenderHome(documents)));
}).RequireRateLimiting("public-pages");

app.MapGet("/search", async (
    HttpContext context,
    SiteDataStore dataStore,
    PublicPageRenderer renderer,
    IHttpForwarder forwarder,
    HttpMessageInvoker httpClient) =>
{
    var query = context.Request.Query["q"].ToString().Trim();
    return await RenderOrForward(
        context,
        dataStore,
        renderer,
        forwarder,
        httpClient,
        pythonAddress,
        sessionCookieName,
        logger,
        documents => HtmlPage(renderer.RenderSearch(documents, query)));
}).RequireRateLimiting("public-pages");

app.MapGet("/category/{category}", async (
    HttpContext context,
    string category,
    SiteDataStore dataStore,
    PublicPageRenderer renderer,
    IHttpForwarder forwarder,
    HttpMessageInvoker httpClient) =>
{
    return await RenderOrForward(
        context,
        dataStore,
        renderer,
        forwarder,
        httpClient,
        pythonAddress,
        sessionCookieName,
        logger,
        documents => HtmlPage(renderer.RenderCategory(documents, category)));
}).RequireRateLimiting("public-pages");

app.MapGet("/post/{slug}", async (
    HttpContext context,
    string slug,
    SiteDataStore dataStore,
    PublicPageRenderer renderer,
    IHttpForwarder forwarder,
    HttpMessageInvoker httpClient) =>
{
    return await RenderOrForward(
        context,
        dataStore,
        renderer,
        forwarder,
        httpClient,
        pythonAddress,
        sessionCookieName,
        logger,
        documents =>
        {
            var post = documents.Posts.FirstOrDefault(candidate =>
                candidate.Id == slug || candidate.Slug == slug);
            return post is null || post.Status is not null and not "publish"
                ? Results.NotFound()
                : HtmlPage(renderer.RenderPost(documents, post));
        },
        includeComments: true);
}).RequireRateLimiting("public-pages");

app.MapReverseProxy();

app.Run();

static async Task<IResult> RenderOrForward(
    HttpContext context,
    SiteDataStore dataStore,
    PublicPageRenderer renderer,
    IHttpForwarder forwarder,
    HttpMessageInvoker httpClient,
    string pythonAddress,
    string sessionCookieName,
    ILogger logger,
    Func<SiteDocuments, IResult> render,
    bool includeComments = false)
{
    if (context.Request.Cookies.ContainsKey(sessionCookieName))
    {
        return await ForwardToPython(context, forwarder, httpClient, pythonAddress, logger);
    }

    SiteDocuments documents;
    try
    {
        documents = await dataStore.LoadAsync(context.RequestAborted, includeComments);
    }
    catch (Exception exception) when (exception is MySqlException or IOException)
    {
        logger.LogWarning(exception, "SophiaDB is unavailable; forwarding the public page to Flask.");
        return await ForwardToPython(context, forwarder, httpClient, pythonAddress, logger);
    }

    if (!documents.Settings.TryGetValue("setup_completed", out var setupCompleted)
        || setupCompleted.ValueKind != System.Text.Json.JsonValueKind.True)
    {
        return await ForwardToPython(context, forwarder, httpClient, pythonAddress, logger);
    }

    return render(documents);
}

static IResult HtmlPage(string html) =>
    Results.Content(html, "text/html; charset=utf-8", Encoding.UTF8);

static async Task<IResult> ForwardToPython(
    HttpContext context,
    IHttpForwarder forwarder,
    HttpMessageInvoker httpClient,
    string pythonAddress,
    ILogger logger)
{
    var error = await forwarder.SendAsync(
        context,
        pythonAddress,
        httpClient,
        new ForwarderRequestConfig(),
        HttpTransformer.Default);
    if (error != ForwarderError.None)
    {
        logger.LogWarning("Flask fallback proxy failed with {ForwarderError}.", error);
    }

    return Results.Empty;
}
