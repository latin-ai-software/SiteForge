using Yarp.ReverseProxy.Configuration;

public static class PublicPageEndpoints
{
    public static void Map(WebApplication application)
    {
        application.MapGet("/health", () =>
            Results.Ok(new { status = "healthy" }));

        application.MapGet("/ready", async (
            HttpContext context,
            GatewayHealthCheck healthCheck) =>
        {
            var ready = await healthCheck.IsBackendReadyAsync(
                context.RequestAborted);
            return ready
                ? Results.Ok(new { status = "ready" })
                : Results.Json(
                    new { status = "not-ready" },
                    statusCode: StatusCodes.Status503ServiceUnavailable);
        });

        application.MapGet("/post/{slug}", async (
            HttpContext context,
            BackendProxy proxy) =>
            await proxy.ForwardAsync(context));

        application.MapReverseProxy();
    }
}
