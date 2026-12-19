public sealed class GatewayHealthCheck
{
    private readonly HttpClient _client;

    public GatewayHealthCheck(HttpClient client)
    {
        _client = client;
    }

    public async Task<bool> IsBackendReadyAsync(CancellationToken cancellationToken)
    {
        try
        {
            using var response = await _client.GetAsync(
                "/health",
                cancellationToken);
            return response.IsSuccessStatusCode;
        }
        catch (HttpRequestException)
        {
            return false;
        }
        catch (TaskCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            return false;
        }
    }
}
