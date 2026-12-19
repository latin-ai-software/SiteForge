using System.Collections.Concurrent;
using Microsoft.Extensions.Caching.Memory;

public sealed class PublicPageDataCache
{
    private readonly IMemoryCache _cache;
    private readonly TimeSpan _expiration;
    private readonly ConcurrentDictionary<
        string,
        Lazy<Task<SiteDocuments>>> _loads = new(StringComparer.Ordinal);

    public PublicPageDataCache(
        IMemoryCache cache,
        TimeSpan? expiration = null)
    {
        _cache = cache;
        _expiration = expiration ?? TimeSpan.FromSeconds(5);
    }

    public async Task<SiteDocuments> GetOrCreateAsync(
        bool includeComments,
        Func<CancellationToken, Task<SiteDocuments>> factory,
        CancellationToken cancellationToken)
    {
        var key = includeComments
            ? "siteforge:public-page-data:comments"
            : "siteforge:public-page-data";
        if (_cache.TryGetValue(key, out SiteDocuments? cached)
            && cached is not null)
        {
            return cached;
        }

        var load = _loads.GetOrAdd(
            key,
            _ => new Lazy<Task<SiteDocuments>>(
                () => factory(cancellationToken),
                LazyThreadSafetyMode.ExecutionAndPublication));
        try
        {
            var documents = await load.Value.WaitAsync(cancellationToken);
            _cache.Set(key, documents, _expiration);
            return documents;
        }
        finally
        {
            _loads.TryRemove(key, out _);
        }
    }
}
