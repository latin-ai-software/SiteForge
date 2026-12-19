using Yarp.ReverseProxy.Forwarder;

public sealed class BackendProxy
{
    private readonly IHttpForwarder _forwarder;
    private readonly HttpMessageInvoker _httpClient;
    private readonly GatewayOptions _options;
    private readonly ILogger<BackendProxy> _logger;

    public BackendProxy(
        IHttpForwarder forwarder,
        HttpMessageInvoker httpClient,
        GatewayOptions options,
        ILogger<BackendProxy> logger)
    {
        _forwarder = forwarder;
        _httpClient = httpClient;
        _options = options;
        _logger = logger;
    }

    public async Task<IResult> ForwardAsync(HttpContext context)
    {
        var error = await _forwarder.SendAsync(
            context,
            _options.BackendAddress.ToString().TrimEnd('/'),
            _httpClient,
            new ForwarderRequestConfig(),
            HttpTransformer.Default);
        if (error != ForwarderError.None)
        {
            _logger.LogWarning(
                "Flask fallback proxy failed with {ForwarderError}.",
                error);
        }

        return Results.Empty;
    }
}
