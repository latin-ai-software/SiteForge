using System.Net;

public sealed record GatewayOptions(
    string RepositoryRoot,
    Uri BackendAddress,
    string SessionCookieName,
    IReadOnlyList<IPAddress> TrustedProxyAddresses)
{
    public string StaticDirectory => Path.Combine(RepositoryRoot, "static");

    public static GatewayOptions FromEnvironment(string repositoryRoot)
    {
        var root = Path.GetFullPath(repositoryRoot);
        var backendAddress = Environment.GetEnvironmentVariable("PYTHON_BACKEND_URL")
            ?? "http://127.0.0.1:5001";
        if (!Uri.TryCreate(backendAddress, UriKind.Absolute, out var uri)
            || (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps))
        {
            throw new InvalidOperationException(
                "PYTHON_BACKEND_URL must be an absolute HTTP or HTTPS URL.");
        }

        var sessionCookieName = Environment.GetEnvironmentVariable("SESSION_COOKIE_NAME")
            ?? "siteforge_session";
        if (string.IsNullOrWhiteSpace(sessionCookieName))
        {
            throw new InvalidOperationException(
                "SESSION_COOKIE_NAME must not be empty.");
        }

        return new GatewayOptions(
            root,
            uri,
            sessionCookieName,
            ParseTrustedProxyAddresses(
                Environment.GetEnvironmentVariable("ASPNETCORE_TRUSTED_PROXIES")));
    }

    public static IReadOnlyList<IPAddress> ParseTrustedProxyAddresses(string? value)
    {
        var addresses = new List<IPAddress>();
        foreach (var entry in (value ?? "").Split(
                     ',',
                     StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            if (!IPAddress.TryParse(entry, out var address))
            {
                throw new InvalidOperationException(
                    $"Invalid ASPNETCORE_TRUSTED_PROXIES address: {entry}");
            }
            addresses.Add(address);
        }
        return addresses;
    }
}
