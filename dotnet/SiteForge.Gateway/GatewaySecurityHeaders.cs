public static class GatewaySecurityHeaders
{
    public static IApplicationBuilder UseSiteForgeSecurityHeaders(
        this IApplicationBuilder application)
    {
        return application.Use(async (context, next) =>
        {
            context.Response.OnStarting(() =>
            {
                var headers = context.Response.Headers;
                headers["X-Frame-Options"] = "SAMEORIGIN";
                headers["X-Content-Type-Options"] = "nosniff";
                headers["X-XSS-Protection"] = "1; mode=block";
                headers["Referrer-Policy"] =
                    "strict-origin-when-cross-origin";
                headers["Permissions-Policy"] =
                    "geolocation=(), microphone=(), camera=()";
                headers["Content-Security-Policy"] =
                    "default-src 'self'; " +
                    "script-src 'self' 'unsafe-inline' " +
                    "https://www.googletagmanager.com " +
                    "https://www.google-analytics.com " +
                    "https://cdn.quilljs.com https://cdn.jsdelivr.net; " +
                    "script-src-elem 'self' 'unsafe-inline' " +
                    "https://www.googletagmanager.com " +
                    "https://www.google-analytics.com " +
                    "https://cdn.quilljs.com https://cdn.jsdelivr.net; " +
                    "style-src 'self' 'unsafe-inline' " +
                    "https://cdn.quilljs.com https://cdn.jsdelivr.net; " +
                    "style-src-elem 'self' 'unsafe-inline' " +
                    "https://cdn.quilljs.com https://cdn.jsdelivr.net; " +
                    "img-src 'self' data: https: i.ytimg.com; " +
                    "font-src 'self' data:; " +
                    "connect-src 'self' " +
                    "https://www.google-analytics.com; " +
                    "frame-ancestors 'self'; base-uri 'self'; " +
                    "form-action 'self';";
                if (context.Request.IsHttps
                    || context.Request.Headers["X-Forwarded-Proto"] == "https")
                {
                    headers["Strict-Transport-Security"] =
                        "max-age=31536000; includeSubDomains";
                }
                return Task.CompletedTask;
            });
            await next();
        });
    }
}
