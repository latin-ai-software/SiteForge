using Microsoft.Extensions.Caching.Memory;
using Xunit;

public sealed class PublicPageDataCacheTests
{
    [Fact]
    public async Task ConcurrentLoadsUseOneFactoryCall()
    {
        using var memoryCache = new MemoryCache(
            new MemoryCacheOptions());
        var cache = new PublicPageDataCache(
            memoryCache,
            TimeSpan.FromMinutes(1));
        var factoryCalls = 0;
        var documents = CreateDocuments();

        async Task<SiteDocuments> Factory(CancellationToken cancellationToken)
        {
            Interlocked.Increment(ref factoryCalls);
            await Task.Delay(20, cancellationToken);
            return documents;
        }

        var loads = Enumerable.Range(0, 20)
            .Select(_ => cache.GetOrCreateAsync(
                false,
                Factory,
                CancellationToken.None))
            .ToArray();
        var results = await Task.WhenAll(loads);

        Assert.Equal(1, factoryCalls);
        Assert.All(results, result => Assert.Same(documents, result));
    }

    [Fact]
    public async Task CommentAndListingLoadsUseSeparateCacheEntries()
    {
        using var memoryCache = new MemoryCache(
            new MemoryCacheOptions());
        var cache = new PublicPageDataCache(
            memoryCache,
            TimeSpan.FromMinutes(1));
        var factoryCalls = 0;

        Task<SiteDocuments> Factory(CancellationToken cancellationToken)
        {
            Interlocked.Increment(ref factoryCalls);
            return Task.FromResult(CreateDocuments());
        }

        await cache.GetOrCreateAsync(false, Factory, CancellationToken.None);
        await cache.GetOrCreateAsync(true, Factory, CancellationToken.None);

        Assert.Equal(2, factoryCalls);
    }

    private static SiteDocuments CreateDocuments()
    {
        return new SiteDocuments(
            [],
            new Dictionary<string, System.Text.Json.JsonElement>(),
            "",
            [],
            new Dictionary<string, List<CommentDocument>>());
    }
}
