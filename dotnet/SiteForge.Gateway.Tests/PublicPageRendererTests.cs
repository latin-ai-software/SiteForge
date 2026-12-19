using System.Text.Json;
using Xunit;

public sealed class PublicPageRendererTests
{
    private readonly PublicPageRenderer _renderer =
        new(FindRepositoryRoot());

    [Fact]
    public void RenderHomeIncludesOnlyPublishedPostsAndEncodesPostText()
    {
        var documents = CreateDocuments(
        [
            new PostDocument
            {
                Title = "<script>alert(1)</script>",
                Content = "safe excerpt",
                Author = "author",
                Status = "publish",
                Type = "post",
                CreatedAt = "2026-01-02T00:00:00",
                Slug = "published"
            },
            new PostDocument
            {
                Title = "Draft post",
                Status = "draft",
                Type = "post",
                CreatedAt = "2026-01-03T00:00:00",
                Slug = "draft"
            },
            new PostDocument
            {
                Title = "Static page",
                Status = "publish",
                Type = "page",
                CreatedAt = "2026-01-04T00:00:00",
                Slug = "page"
            }
        ]);

        var html = _renderer.RenderHome(documents);

        Assert.Contains("&lt;script&gt;alert(1)&lt;/script&gt;", html);
        Assert.DoesNotContain("Draft post", html);
        Assert.DoesNotContain("Static page", html);
        Assert.Contains("href=\"/post/published\"", html);
        Assert.Contains("href=\"/static/engine.css\"", html);
        Assert.Contains("engine-layout-feed", html);
        Assert.Contains("class=\"home-posts\"", html);
    }

    [Fact]
    public void RenderSearchMatchesPostContentAndEscapesTheQuery()
    {
        var documents = CreateDocuments(
        [
            new PostDocument
            {
                Title = "A story",
                Content = "contains searchable phrase",
                Author = "author",
                Status = "publish",
                Type = "post",
                CreatedAt = "2026-01-02T00:00:00",
                Slug = "story"
            },
            new PostDocument
            {
                Title = "Draft",
                Content = "searchable phrase",
                Status = "draft",
                Type = "post",
                CreatedAt = "2026-01-03T00:00:00",
                Slug = "draft"
            }
        ]);

        var html = _renderer.RenderSearch(documents, "<script>");
        var contentMatches = _renderer.RenderSearch(documents, "SEARCHABLE PHRASE");

        Assert.Contains("&lt;script&gt;", html);
        Assert.DoesNotContain("<script>alert", html);
        Assert.Contains("A story", contentMatches);
        Assert.DoesNotContain("Draft", contentMatches);
    }

    [Fact]
    public void RenderCategoryIncludesOnlyPublishedPostsInThatCategory()
    {
        var documents = CreateDocuments(
        [
            new PostDocument
            {
                Title = "Matching post",
                Status = "publish",
                Type = "post",
                Categories = ["news"],
                CreatedAt = "2026-01-02T00:00:00",
                Slug = "matching"
            },
            new PostDocument
            {
                Title = "Other category",
                Status = "publish",
                Type = "post",
                Categories = ["other"],
                CreatedAt = "2026-01-03T00:00:00",
                Slug = "other"
            },
            new PostDocument
            {
                Title = "Draft in category",
                Status = "draft",
                Type = "post",
                Categories = ["news"],
                CreatedAt = "2026-01-04T00:00:00",
                Slug = "draft"
            }
        ]);

        var html = _renderer.RenderCategory(documents, "news");

        Assert.Contains("Matching post", html);
        Assert.DoesNotContain("Other category", html);
        Assert.DoesNotContain("Draft in category", html);
    }

    [Fact]
    public void RenderPostPreservesHtmlAndShowsOnlyApprovedEscapedComments()
    {
        var documents = CreateDocuments(
        [
            new PostDocument
            {
                Id = "story",
                Slug = "story",
                Title = "A story",
                Content = "<p>Formatted <strong>content</strong></p>",
                Author = "author",
                Status = "publish",
                CreatedAt = "2026-01-02T00:00:00",
                AllowComments = true
            }
        ]);
        documents.Comments["story"] =
        [
            new CommentDocument
            {
                Id = "1",
                Author = "<script>author</script>",
                Content = "<img src=x onerror=alert(1)>",
                Status = "approved",
                CreatedAt = "2026-01-02T00:00:00"
            },
            new CommentDocument
            {
                Id = "2",
                Author = "unapproved",
                Content = "hidden",
                Status = "pending",
                CreatedAt = "2026-01-03T00:00:00"
            }
        ];

        var html = _renderer.RenderPost(documents, documents.Posts[0]);

        Assert.Contains("<p>Formatted <strong>content</strong></p>", html);
        Assert.Contains("&lt;script&gt;author&lt;/script&gt;", html);
        Assert.Contains("&lt;img src=x onerror=alert(1)&gt;", html);
        Assert.DoesNotContain("unapproved", html);
        Assert.DoesNotContain("<img src=x onerror=alert(1)>", html);
    }

    private static SiteDocuments CreateDocuments(List<PostDocument> posts)
    {
        using var settingsDocument = JsonDocument.Parse(
            """{"site_title":"Test Site","site_language":"de","setup_completed":true}""");
        var settings = settingsDocument.RootElement.EnumerateObject()
            .ToDictionary(property => property.Name, property => property.Value.Clone());

        return new SiteDocuments(posts, settings, "", [], new Dictionary<string, List<CommentDocument>>());
    }

    private static string FindRepositoryRoot()
    {
        for (var directory = new DirectoryInfo(AppContext.BaseDirectory);
             directory is not null;
             directory = directory.Parent)
        {
            if (File.Exists(Path.Combine(directory.FullName, "translations", "messages.de.yaml")))
            {
                return directory.FullName;
            }
        }

        throw new DirectoryNotFoundException("Could not locate the repository translations directory.");
    }
}
