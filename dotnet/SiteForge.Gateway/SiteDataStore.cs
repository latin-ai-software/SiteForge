using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using MySqlConnector;

public sealed class SiteDataStore
{
    private const string PostsKey = "data/posts_metadata.json";
    private const string SettingsKey = "data/settings.json";
    private const string EngineKey = "data/site_engine.json";
    private const string ThemeKey = "data/active_theme.txt";
    private const string IndexTextsKey = "data/index_texts.json";
    private const string CommentsKey = "data/comments.json";
    private readonly IConfiguration _configuration;
    private readonly PublicPageDataCache _cache;
    private readonly string _root;

    public SiteDataStore(
        IConfiguration configuration,
        IWebHostEnvironment environment,
        PublicPageDataCache cache)
    {
        _configuration = configuration;
        _cache = cache;
        _root = Environment.GetEnvironmentVariable("SITEFORGE_ROOT")
            ?? Path.GetFullPath(Path.Combine(environment.ContentRootPath, "..", ".."));
    }

    public async Task<SiteDocuments> LoadAsync(CancellationToken cancellationToken, bool includeComments = false)
    {
        return await _cache.GetOrCreateAsync(
            includeComments,
            token => LoadFromDatabaseAsync(token, includeComments),
            cancellationToken);
    }

    private async Task<SiteDocuments> LoadFromDatabaseAsync(
        CancellationToken cancellationToken,
        bool includeComments)
    {
        await using var connection = new MySqlConnection(BuildConnectionString());
        await connection.OpenAsync(cancellationToken);

        await using var command = connection.CreateCommand();
        command.CommandText = includeComments
            ? "SELECT document_key, payload FROM application_documents " +
              "WHERE document_key IN (@posts, @settings, @engine, @theme, @indexTexts, @comments)"
            : "SELECT document_key, payload FROM application_documents " +
              "WHERE document_key IN (@posts, @settings, @engine, @theme, @indexTexts)";
        command.Parameters.AddWithValue("@posts", PostsKey);
        command.Parameters.AddWithValue("@settings", SettingsKey);
        command.Parameters.AddWithValue("@engine", EngineKey);
        command.Parameters.AddWithValue("@theme", ThemeKey);
        command.Parameters.AddWithValue("@indexTexts", IndexTextsKey);
        if (includeComments)
        {
            command.Parameters.AddWithValue("@comments", CommentsKey);
        }

        var payloads = new Dictionary<string, string>(StringComparer.Ordinal);
        await using (var reader = await command.ExecuteReaderAsync(cancellationToken))
        {
            while (await reader.ReadAsync(cancellationToken))
            {
                payloads[reader.GetString(0)] = reader.GetString(1);
            }
        }

        var posts = Deserialize<Dictionary<string, PostDocument>>(payloads, PostsKey)
            ?.Values.ToList() ?? [];
        var settings = DeserializeSettings(payloads);
        var indexTexts = Deserialize<IndexTextsDocument>(payloads, IndexTextsKey)?.Texts ?? [];
        var activeTheme = Deserialize<string>(payloads, ThemeKey) ?? "";
        var comments = includeComments
            ? Deserialize<Dictionary<string, List<CommentDocument>>>(payloads, CommentsKey)
                ?? new Dictionary<string, List<CommentDocument>>(StringComparer.Ordinal)
            : new Dictionary<string, List<CommentDocument>>(StringComparer.Ordinal);

        return new SiteDocuments(posts, settings, activeTheme, indexTexts, comments);
    }

    private string BuildConnectionString()
    {
        var password = _configuration["SOPHIADB_PASSWORD"] ?? GetDerivedPassword(_root);
        var portValue = _configuration["SOPHIADB_PORT"] ?? "3306";
        if (!uint.TryParse(portValue, out var port) || port is 0 or > 65535)
        {
            throw new InvalidOperationException($"Invalid SophiaDB port: {portValue}");
        }

        var builder = new MySqlConnectionStringBuilder
        {
            Server = _configuration["SOPHIADB_HOST"] ?? "127.0.0.1",
            Port = port,
            Database = _configuration["SOPHIADB_DATABASE"] ?? "siteforge",
            UserID = _configuration["SOPHIADB_USER"] ?? "siteforge_app",
            Password = password,
            ConnectionTimeout = 3,
            Pooling = true
        };
        return builder.ConnectionString;
    }

    private static string GetDerivedPassword(string root)
    {
        var keyPath = Path.Combine(root, "data", ".sophiadb_auth_key");
        var key = File.ReadAllBytes(keyPath);
        if (key.Length != 32)
        {
            throw new InvalidDataException($"SophiaDB auth key at {keyPath} must contain exactly 32 bytes.");
        }

        using var hmac = new HMACSHA256(key);
        return Convert.ToHexString(
            hmac.ComputeHash(Encoding.UTF8.GetBytes("siteforge-sophiadb-mysql-password"))
        ).ToLowerInvariant();
    }

    private static T? Deserialize<T>(IReadOnlyDictionary<string, string> payloads, string key)
    {
        return payloads.TryGetValue(key, out var payload)
            ? JsonSerializer.Deserialize<T>(payload, JsonOptions)
            : default;
    }

    private static Dictionary<string, JsonElement> DeserializeSettings(
        IReadOnlyDictionary<string, string> payloads)
    {
        if (!payloads.TryGetValue(EngineKey, out var payload)
            && !payloads.TryGetValue(SettingsKey, out payload))
        {
            return new Dictionary<string, JsonElement>(StringComparer.Ordinal);
        }

        using var document = JsonDocument.Parse(payload);
        return document.RootElement.EnumerateObject()
            .ToDictionary(property => property.Name, property => property.Value.Clone(), StringComparer.Ordinal);
    }

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true
    };
}

public sealed class PostDocument
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("title")]
    public string? Title { get; init; }

    [JsonPropertyName("content")]
    public string? Content { get; init; }

    [JsonPropertyName("author")]
    public string? Author { get; init; }

    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("type")]
    public string? Type { get; init; }

    [JsonPropertyName("categories")]
    public List<string>? Categories { get; init; }

    [JsonPropertyName("tags")]
    public List<string>? Tags { get; init; }

    [JsonPropertyName("created_at")]
    public string? CreatedAt { get; init; }

    [JsonPropertyName("slug")]
    public string? Slug { get; init; }

    [JsonPropertyName("featured_image")]
    public string? FeaturedImage { get; init; }

    [JsonPropertyName("attachments")]
    public List<AttachmentDocument>? Attachments { get; init; }

    [JsonPropertyName("survey")]
    public SurveyDocument? Survey { get; init; }

    [JsonPropertyName("release_tag")]
    public string? ReleaseTag { get; init; }

    [JsonPropertyName("git_repository")]
    public string? GitRepository { get; init; }

    [JsonPropertyName("allow_comments")]
    public bool AllowComments { get; init; } = true;
}

public sealed class IndexTextsDocument
{
    [JsonPropertyName("texts")]
    public List<IndexTextDocument> Texts { get; init; } = [];
}

public sealed class IndexTextDocument
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("name")]
    public string? Name { get; init; }

    [JsonPropertyName("content")]
    public string? Content { get; init; }

    [JsonPropertyName("active")]
    public bool Active { get; init; }
}

public sealed class AttachmentDocument
{
    [JsonPropertyName("filename")]
    public string? Filename { get; init; }

    [JsonPropertyName("original_name")]
    public string? OriginalName { get; init; }

    [JsonPropertyName("size")]
    public long Size { get; init; }

    [JsonPropertyName("mime_type")]
    public string? MimeType { get; init; }
}

public sealed class SurveyDocument
{
    [JsonPropertyName("question")]
    public string? Question { get; init; }

    [JsonPropertyName("options")]
    public List<SurveyOptionDocument>? Options { get; init; }

    [JsonPropertyName("votes")]
    public Dictionary<string, string>? Votes { get; init; }
}

public sealed class SurveyOptionDocument
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("text")]
    public string? Text { get; init; }

    [JsonPropertyName("votes")]
    public int Votes { get; init; }
}

public sealed class CommentDocument
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("author")]
    public string? Author { get; init; }

    [JsonPropertyName("content")]
    public string? Content { get; init; }

    [JsonPropertyName("parent_id")]
    public string? ParentId { get; init; }

    [JsonPropertyName("created_at")]
    public string? CreatedAt { get; init; }

    [JsonPropertyName("status")]
    public string? Status { get; init; }
}

public sealed record SiteDocuments(
    List<PostDocument> Posts,
    Dictionary<string, JsonElement> Settings,
    string ActiveTheme,
    List<IndexTextDocument> IndexTexts,
    Dictionary<string, List<CommentDocument>> Comments);
