using System.Text.Json;
using MySqlConnector;

public sealed class PublicPageRequestHandler
{
    private readonly SiteDataStore _dataStore;
    private readonly PublicPageRenderer _renderer;
    private readonly BackendProxy _backendProxy;
    private readonly GatewayOptions _options;
    private readonly ILogger<PublicPageRequestHandler> _logger;

    public PublicPageRequestHandler(
        SiteDataStore dataStore,
        PublicPageRenderer renderer,
        BackendProxy backendProxy,
        GatewayOptions options,
        ILogger<PublicPageRequestHandler> logger)
    {
        _dataStore = dataStore;
        _renderer = renderer;
        _backendProxy = backendProxy;
        _options = options;
        _logger = logger;
    }

    public async Task<IResult> RenderOrForward(
        HttpContext context,
        Func<SiteDocuments, IResult> render,
        bool includeComments = false)
    {
        if (context.Request.Cookies.ContainsKey(_options.SessionCookieName))
        {
            return await _backendProxy.ForwardAsync(context);
        }

        SiteDocuments documents;
        try
        {
            documents = await _dataStore.LoadAsync(
                context.RequestAborted,
                includeComments);
        }
        catch (Exception exception) when (
            exception is MySqlException
                or IOException
                or JsonException
                or InvalidDataException)
        {
            _logger.LogWarning(
                exception,
                "SophiaDB is unavailable; forwarding the public page to Flask.");
            return await _backendProxy.ForwardAsync(context);
        }

        if (!documents.Settings.TryGetValue("setup_completed", out var setupCompleted)
            || setupCompleted.ValueKind != JsonValueKind.True)
        {
            return await _backendProxy.ForwardAsync(context);
        }

        return render(documents);
    }
}
