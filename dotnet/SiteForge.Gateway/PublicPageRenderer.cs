using System.Collections.Concurrent;
using System.Globalization;
using System.Net;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.RegularExpressions;
using YamlDotNet.Serialization;

public sealed class PublicPageRenderer
{
    private static readonly ConcurrentDictionary<string, IReadOnlyDictionary<string, string>> TranslationCache = new();
    private static readonly Regex HtmlTags = new("<[^>]+>", RegexOptions.Compiled);
    private readonly string _root;
    private readonly IDeserializer _yamlDeserializer = new DeserializerBuilder().Build();

    public PublicPageRenderer(string root)
    {
        _root = Path.GetFullPath(root);
    }

    public string RenderHome(SiteDocuments documents)
    {
        var settings = new PageSettings(documents.Settings);
        var translator = GetTranslator(settings.Language);
        var title = settings.String("site_title", "SiteForge");
        var posts = documents.Posts
            .Where(post => post.Status == "publish" && post.Type == "post")
            .OrderByDescending(post => post.CreatedAt, StringComparer.Ordinal)
            .Take(10)
            .ToList();
        var categories = documents.Posts
            .SelectMany(post => post.Categories ?? [])
            .Distinct(StringComparer.Ordinal)
            .OrderBy(category => category, StringComparer.Ordinal)
            .ToList();
        var indexTexts = documents.IndexTexts;
        var activeText = indexTexts.FirstOrDefault(text => text.Active);
        var activeTheme = SafeFileName(documents.ActiveTheme);
        var html = new StringBuilder(16000);

        html.Append("<!doctype html><html lang=\"").Append(E(settings.Language)).Append("\"><head><meta charset=\"utf-8\">")
            .Append("<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">")
            .Append("<meta name=\"keywords\" content=\"").Append(E(settings.String("site_keywords", "keyword1, keyword2, keyword3"))).Append("\">")
            .Append("<meta name=\"description\" content=\"").Append(E(settings.String("site_description", "Add a short site description here"))).Append("\">")
            .Append("<title>").Append(E(title)).Append(" - ").Append(E(T("home", "Startseite", translator))).Append("</title>")
            .Append("<link rel=\"stylesheet\" href=\"/static/theme.css\">")
            .Append("<link rel=\"stylesheet\" href=\"/static/engine.css\">");
        if (activeTheme.Length > 0)
        {
            html.Append("<link rel=\"stylesheet\" href=\"/static/").Append(E(Uri.EscapeDataString(activeTheme))).Append("\">");
        }
        AppendAnalytics(html, settings);
        if (settings.Boolean("embed_favicon_in_html", true) && settings.String("favicon_filename").Length > 0)
        {
            html.Append("<link rel=\"icon\" href=\"/static/favicon.ico\">");
        }
        html        .Append("<style>.cookie-banner{position:fixed;bottom:20px;left:20px;right:20px;background:rgba(15,23,42,.96);color:#f8fafc;border-radius:14px;padding:18px;box-shadow:0 18px 40px rgba(0,0,0,.2);z-index:2000;display:none}.cookie-banner button{background:#2563eb;border:0;color:white;padding:10px 16px;border-radius:10px;cursor:pointer}.index-text-container{display:grid;grid-template-columns:1fr 200px;gap:20px}@media(max-width:768px){.index-text-container{grid-template-columns:1fr}}</style>")
        .Append("</head><body class=\"engine-layout-")
        .Append(E(settings.String("homepage_layout", "feed"))).Append("\">");
        AppendCookieBanner(html, settings, translator);
        html.Append("<nav class=\"navbar\"><div class=\"navbar-content\">");
        if (settings.Boolean(
            "show_logo",
            settings.Boolean("embed_favicon_in_html", true)))
        {
            html.Append("<img src=\"/static/favicon.ico\" alt=\"site logo\" width=\"140\" height=\"128\">");
        }
        html.Append("<a href=\"/\" class=\"navbar-brand\">").Append(E(title)).Append("</a><div class=\"navbar-nav\">")
            .Append("<a href=\"/\">").Append(E(T("home", "Startseite", translator))).Append("</a>")
            .Append("<a href=\"/feed\">").Append(E(T("rss_feed", "RSS-Feed", translator))).Append("</a>")
            .Append("<a href=\"/login\">").Append(E(T("login", "Anmelden", translator))).Append("</a>")
            .Append("<a href=\"/register\">").Append(E(T("register", "Registrieren", translator))).Append("</a>")
            .Append("</div></div></nav><div class=\"container\">");

        AppendHero(html, settings, title);
        html.Append("<div style=\"background:white;border-radius:.5rem;padding:1.5rem;margin-bottom:2rem;box-shadow:var(--shadow)\">")
            .Append("<form action=\"/search\" method=\"get\" style=\"display:flex;gap:.5rem\">")
            .Append("<input type=\"text\" name=\"q\" class=\"form-input\" placeholder=\"")
            .Append(E(T("search_posts", "Beiträge durchsuchen...", translator)))
            .Append("\" required><button type=\"submit\" class=\"btn btn-primary\">")
            .Append(E(T("search", "Suchen", translator))).Append("</button></form></div>");

        if (activeText is not null)
        {
            var textSnippet = Truncate(HtmlTags.Replace(activeText.Content ?? "", ""), 300);
            html.Append("<section class=\"index-text-container\" style=\"margin-bottom:2rem\"><div class=\"index-text-content\"><h2>")
                .Append(E(activeText.Name ?? "Aktueller Text")).Append("</h2><p>")
                .Append(E(textSnippet)).Append("</p><a class=\"btn btn-primary btn-sm\" href=\"/index-text/")
                .Append(E(Uri.EscapeDataString(activeText.Id ?? ""))).Append("\">")
                .Append(E(T("read_more", "Weiterlesen", translator))).Append("</a></div>");
            if (indexTexts.Count > 0)
            {
                html.Append("<aside class=\"index-text-sidebar\"><h3>").Append(indexTexts.Count)
                    .Append(" Texte</h3><ul class=\"index-text-list\">");
                foreach (var text in indexTexts)
                {
                    html.Append("<li class=\"index-text-item\"><a href=\"/index-text/")
                        .Append(E(Uri.EscapeDataString(text.Id ?? ""))).Append("\">")
                        .Append(E(text.Name)).Append("</a></li>");
                }
                html.Append("</ul></aside>");
            }
            html.Append("</section>");
        }

        if (settings.String("youtube_channel_id").Length > 0)
        {
            html.Append("<section id=\"youtube-videos-section\"><h2>")
                .Append(E(T("latest_videos", "Neueste Videos", translator)))
                .Append("</h2><div id=\"youtube-videos-container\"><p>")
                .Append(E(T("loading_videos", "Videos werden geladen...", translator)))
                .Append("</p></div></section><script>fetch('/api/youtube/latest-videos?channel_id='+encodeURIComponent(")
                .Append(JsonSerializer.Serialize(settings.String("youtube_channel_id")))
                .Append(")).then(r=>r.json()).then(d=>{const c=document.getElementById('youtube-videos-container');c.textContent=(d.videos||[]).map(v=>v.title).join(', ')||")
                .Append(JsonSerializer.Serialize(T("no_videos_found", "Keine Videos gefunden", translator)))
                .Append("}).catch(()=>{});</script>");
        }

        html.Append("<div style=\"display:flex;gap:1rem;margin-bottom:2rem;flex-wrap:wrap\"><a href=\"/\" class=\"btn btn-primary btn-sm\">")
            .Append(E(T("all_posts", "Alle Beiträge", translator))).Append("</a>");
        if (settings.Boolean("newsletter_enabled"))
        {
            html.Append("<a href=\"/newsletter\" class=\"btn btn-secondary btn-sm\">")
                .Append(E(T("subscribe_to_newsletter", "Newsletter abonnieren", translator))).Append("</a>");
        }
        foreach (var category in categories)
        {
            html.Append("<a href=\"/category/").Append(E(Uri.EscapeDataString(category)))
                .Append("\" class=\"btn btn-secondary btn-sm\">").Append(E(category)).Append("</a>");
        }
        html.Append("</div><main>");
        if (posts.Count == 0)
        {
            html.Append("<div class=\"alert alert-info\"><strong>")
                .Append(E(T("no_posts", "Noch keine Beiträge", translator)))
                .Append("</strong> <a href=\"/login\">").Append(E(T("login", "Anmelden", translator))).Append("</a></div>");
        }
        else
        {
            html.Append("<div class=\"home-posts\" style=\"display:grid;gap:2rem\">");
            foreach (var post in posts)
            {
                AppendPostCard(html, post, translator, settings);
            }
            html.Append("</div>");
        }
        html.Append("</main></div>");
        AppendFooter(html, settings, title, translator);
        AppendCookieScript(html, settings, true);
        AppendSlideshowScript(html, settings);
        AppendAgeGate(html, settings, translator);
        html.Append("</body></html>");
        return html.ToString();
    }

    public string RenderSearch(SiteDocuments documents, string query)
    {
        var settings = new PageSettings(documents.Settings);
        var translator = GetTranslator(settings.Language);
        var title = settings.String("site_title", "SiteForge");
        var activeTheme = SafeFileName(documents.ActiveTheme);
        var matchingPosts = query.Length == 0
            ? []
            : documents.Posts
                .Where(post => post.Status == "publish" && Matches(post, query))
                .OrderByDescending(post => post.CreatedAt, StringComparer.Ordinal)
                .ToList();
        var html = new StringBuilder(8000);

        html.Append("<!doctype html><html lang=\"").Append(E(settings.Language)).Append("\"><head><meta charset=\"utf-8\">")
            .Append("<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>")
            .Append(E(T("search", "Suche", translator))).Append(": ").Append(E(query))
            .Append("</title><link rel=\"stylesheet\" href=\"/static/theme.css\">");
        if (activeTheme.Length > 0)
        {
            html.Append("<link rel=\"stylesheet\" href=\"/static/").Append(E(Uri.EscapeDataString(activeTheme))).Append("\">");
        }
        AppendAnalytics(html, settings);
        html.Append("</head><body>");
        AppendCookieBanner(html, settings, translator);
        html.Append("<nav class=\"navbar\"><div class=\"navbar-content\"><a href=\"/\" class=\"navbar-brand\">")
            .Append(E(title)).Append("</a><div class=\"navbar-nav\"><a href=\"/\">")
            .Append(E(T("home", "Startseite", translator))).Append("</a><a href=\"/feed\">")
            .Append(E(T("rss_feed", "RSS-Feed", translator))).Append("</a><a href=\"/login\">")
            .Append(E(T("login", "Anmelden", translator))).Append("</a><a href=\"/register\">")
            .Append(E(T("register", "Registrieren", translator))).Append("</a></div></div></nav>")
            .Append("<main class=\"container\"><h1>Suchergebnisse für: \"").Append(E(query)).Append("\"</h1>")
            .Append("<form action=\"/search\" method=\"get\"><input type=\"text\" name=\"q\" value=\"")
            .Append(E(query)).Append("\" placeholder=\"")
            .Append(E(T("search_ppp", "Suchbegriff", translator)))
            .Append("\" required><button type=\"submit\">").Append(E(T("search", "Suchen", translator))).Append("</button></form>");

        if (matchingPosts.Count > 0)
        {
            html.Append("<p>").Append(matchingPosts.Count).Append(" Ergebnisse gefunden:</p><ul>");
            foreach (var post in matchingPosts)
            {
                html.Append("<li><strong>").Append(E(post.Title)).Append("</strong> by ")
                    .Append(E(post.Author)).Append("<br><small>").Append(E(post.CreatedAt)).Append("</small><br>");
                if (post.Categories is { Count: > 0 })
                {
                    html.Append("Kategorien: ").Append(E(string.Join(", ", post.Categories))).Append("<br>");
                }
                if (post.Tags is { Count: > 0 })
                {
                    html.Append("Tags: ").Append(E(string.Join(", ", post.Tags))).Append("<br>");
                }
                html.Append("<a href=\"/post/").Append(E(Uri.EscapeDataString(post.Slug ?? ""))).Append("\">")
                    .Append(E(T("read_more", "Weiterlesen", translator))).Append("</a></li>");
            }
            html.Append("</ul>");
        }
        else if (query.Length > 0)
        {
            html.Append("<p>Keine Ergebnisse für \"").Append(E(query)).Append("\" gefunden.</p>");
        }
        html.Append("<p><a href=\"/\">").Append(E(T("back_to_homepage", "Zurück zur Startseite", translator)))
            .Append("</a></p></main>");
        AppendCookieScript(html, settings, false);
        html.Append("</body></html>");
        return html.ToString();
    }

    public string RenderCategory(SiteDocuments documents, string category)
    {
        var settings = new PageSettings(documents.Settings);
        var translator = GetTranslator(settings.Language);
        var activeTheme = SafeFileName(documents.ActiveTheme);
        var matchingPosts = documents.Posts
            .Where(post => post.Status == "publish"
                && (post.Categories ?? []).Contains(category, StringComparer.Ordinal))
            .OrderByDescending(post => post.CreatedAt, StringComparer.Ordinal)
            .ToList();
        var html = new StringBuilder(4000);

        html.Append("<!doctype html><html lang=\"").Append(E(settings.Language)).Append("\"><head><meta charset=\"utf-8\"><title>")
            .Append("Posts in Kategorie: ").Append(E(category)).Append("</title>");
        if (activeTheme.Length > 0)
        {
            html.Append("<link rel=\"stylesheet\" href=\"/static/").Append(E(Uri.EscapeDataString(activeTheme))).Append("\">");
        }
        html.Append("</head><body><h1>Posts in Kategorie: ").Append(E(category)).Append("</h1>");
        if (matchingPosts.Count > 0)
        {
            html.Append("<ul>");
            foreach (var post in matchingPosts)
            {
                html.Append("<li><strong>").Append(E(post.Title)).Append("</strong> by ")
                    .Append(E(post.Author)).Append("<br><small>").Append(E(post.CreatedAt)).Append("</small><br><a href=\"/post/")
                    .Append(E(Uri.EscapeDataString(post.Slug ?? ""))).Append("\">")
                    .Append(E(T("read_more", "Weiterlesen", translator))).Append("</a></li>");
            }
            html.Append("</ul>");
        }
        else
        {
            html.Append("<p>").Append(E(T("no_posts_in_this_category", "Keine Beiträge in dieser Kategorie.", translator))).Append("</p>");
        }
        html.Append("<p><a href=\"/\">").Append(E(T("back_to_homepage", "Zurück zur Startseite", translator)))
            .Append("</a></p></body></html>");
        return html.ToString();
    }

    public string RenderPost(SiteDocuments documents, PostDocument post)
    {
        var settings = new PageSettings(documents.Settings);
        var translator = GetTranslator(settings.Language);
        var activeTheme = SafeFileName(documents.ActiveTheme);
        var title = settings.String("site_title", "SiteForge");
        var postId = post.Id ?? post.Slug ?? "";
        var comments = documents.Comments.TryGetValue(postId, out var savedComments)
            ? savedComments
                .Where(comment => comment.Status == "approved")
                .OrderBy(comment => comment.CreatedAt, StringComparer.Ordinal)
                .ToList()
            : [];
        var topLevelComments = comments.Where(comment => string.IsNullOrEmpty(comment.ParentId)).ToList();
        var html = new StringBuilder(16000);

        html.Append("<!doctype html><html lang=\"").Append(E(settings.Language)).Append("\"><head><meta charset=\"utf-8\">")
            .Append("<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>")
            .Append(E(post.Title)).Append(" | ").Append(E(title))
            .Append("</title><link rel=\"stylesheet\" href=\"/static/theme.css\">");
        if (activeTheme.Length > 0)
        {
            html.Append("<link rel=\"stylesheet\" href=\"/static/").Append(E(Uri.EscapeDataString(activeTheme))).Append("\">");
        }
        AppendAnalytics(html, settings);
        if (settings.Boolean("embed_favicon_in_html") && settings.String("favicon_filename").Length > 0)
        {
            html.Append("<link rel=\"icon\" href=\"/static/favicon.ico\">");
        }
        html.Append("<style>.page-shell{display:grid;grid-template-columns:1fr 320px;gap:1.5rem}.card,.sidebar-card{background:white;border-radius:1rem;padding:1.75rem;box-shadow:0 18px 40px rgba(15,23,42,.08)}.post-content{line-height:1.85;color:#1f2937}.post-content img,.post-content iframe{max-width:100%;height:auto}.post-featured-image{width:100%;max-height:420px;object-fit:cover}.comment-item,.reply-item{padding:1rem;border:1px solid #e5e7eb;border-radius:.75rem;margin:.75rem 0}@media(max-width:800px){.page-shell{grid-template-columns:1fr}}</style>")
            .Append("</head><body>");
        AppendCookieBanner(html, settings, translator);
        html.Append("<nav class=\"navbar\"><div class=\"navbar-content\"><a href=\"/\" class=\"navbar-brand\">")
            .Append(E(title)).Append("</a><div class=\"navbar-nav\"><a href=\"/\">")
            .Append(E(T("home", "Startseite", translator))).Append("</a><a href=\"/feed\">")
            .Append(E(T("rss_feed", "RSS-Feed", translator))).Append("</a><a href=\"/login\">")
            .Append(E(T("login", "Anmelden", translator))).Append("</a></div></div></nav>")
            .Append("<div class=\"container\"><div class=\"page-shell\"><article class=\"card\"><h1>")
            .Append(E(post.Title)).Append("</h1><p class=\"post-meta\">")
            .Append(E(T("by", "von", translator))).Append(" <strong>").Append(E(post.Author))
            .Append("</strong> on ").Append(E(post.CreatedAt)).Append("</p><div class=\"tags\">");
        foreach (var category in post.Categories ?? [])
        {
            html.Append("<a class=\"label-pill\" href=\"/category/").Append(E(Uri.EscapeDataString(category)))
                .Append("\">").Append(E(category)).Append("</a>");
        }
        foreach (var tag in post.Tags ?? [])
        {
            html.Append("<span class=\"label-pill tag\">#").Append(E(tag)).Append("</span>");
        }
        html.Append("</div>");
        var featuredImage = SafeImageUrl(post.FeaturedImage);
        if (featuredImage.Length > 0)
        {
            html.Append("<img class=\"post-featured-image\" src=\"").Append(E(featuredImage))
                .Append("\" alt=\"").Append(E(post.Title)).Append("\">");
        }
        html.Append("<div class=\"post-content\">").Append(post.Content ?? "").Append("</div>");
        AppendAttachments(html, post, translator);
        AppendSurvey(html, post.Survey, translator);
        AppendComments(html, post, topLevelComments, comments, translator);
        html.Append("</article><aside class=\"sidebar-card\"><h3>")
            .Append(E(T("post_info", "Beitragsinformationen", translator))).Append("</h3><p><strong>")
            .Append(E(T("categories", "Kategorien", translator))).Append("</strong></p>");
        if (post.Categories is { Count: > 0 })
        {
            html.Append("<ul>");
            foreach (var category in post.Categories)
            {
                html.Append("<li><a href=\"/category/").Append(E(Uri.EscapeDataString(category))).Append("\">")
                    .Append(E(category)).Append("</a></li>");
            }
            html.Append("</ul>");
        }
        else
        {
            html.Append("<p>").Append(E(T("no_categories", "Keine Kategorien", translator))).Append("</p>");
        }
        if (!string.IsNullOrEmpty(post.ReleaseTag))
        {
            html.Append("<p><strong>").Append(E(T("release_tag_slash", "Release-Tag:", translator)))
                .Append("</strong> ").Append(E(post.ReleaseTag)).Append("</p>");
        }
        if (!string.IsNullOrEmpty(post.GitRepository))
        {
            html.Append("<p><strong>").Append(E(T("git_repo_dp", "Git-Repository:", translator)))
                .Append("</strong> <a href=\"/git/repos\" target=\"_blank\" rel=\"noopener\">")
                .Append(E(post.GitRepository)).Append("</a></p>");
        }
        html.Append("<hr><p><strong>").Append(E(T("more_links", "Weitere Links", translator)))
            .Append("</strong></p><ul><li><a href=\"/\">")
            .Append(E(T("back_to_homepage", "Zurück zur Startseite", translator)))
            .Append("</a></li><li><a href=\"/feed\">").Append(E(T("rss_feed", "RSS-Feed", translator)))
            .Append("</a></li></ul></aside></div></div>");
        AppendCookieScript(html, settings, false);
        html.Append("</body></html>");
        return html.ToString();
    }

    private void AppendHero(StringBuilder html, PageSettings settings, string title)
    {
        var headerStyle = settings.String("header_style", "gradient");
        if (settings.Boolean("slideshow_enabled") || headerStyle == "slideshow")
        {
            html.Append("<header class=\"hero\" style=\"position:relative;overflow:hidden;margin-bottom:3rem;border-radius:1rem\">")
                .Append("<div class=\"hero-layer\" style=\"position:absolute;inset:0;z-index:0;background:#0f172a;background-size:cover;background-position:center;");
            var slides = settings.Strings("slideshow_images").Select(SafeFileName).Where(name => name.Length > 0).ToList();
            if (slides.Count > 0)
            {
                html.Append("background-color:#0f172a;");
            }
            else if (settings.String("slideshow_background_image").Length > 0)
            {
                html.Append("background-image:url('/static/slideshow/")
                    .Append(E(Uri.EscapeDataString(SafeFileName(settings.String("slideshow_background_image"))))).Append("');");
            }
            else if (settings.Boolean("header_background_enabled"))
            {
                html.Append("background-image:url('/static/header-background.jpg');");
            }
            html.Append("\"></div>");
            for (var index = 0; index < slides.Count; index++)
            {
                html.Append("<div class=\"slideshow-slide\" style=\"position:absolute;inset:0;background:url('/static/slideshow/")
                    .Append(E(Uri.EscapeDataString(slides[index]))).Append("') no-repeat center/cover;opacity:")
                    .Append(index == 0 ? "1" : "0").Append(";transition:opacity .8s ease\"></div>");
            }
            html.Append("<div class=\"hero-copy\" style=\"position:relative;z-index:1;padding:4rem 2rem;text-align:center;color:white\">")
                .Append("<h1 class=\"title-main-index\">").Append(E(title)).Append("</h1>");
            if (settings.String("slideshow_header").Length > 0)
            {
                html.Append("<p class=\"subtitle\">").Append(E(settings.String("slideshow_header"))).Append("</p>");
            }
            var subtitle = settings.String("slideshow_subtitle", settings.String("site_description"));
            if (subtitle.Length > 0)
            {
                html.Append("<p class=\"subtitle\">").Append(E(subtitle)).Append("</p>");
            }
            html.Append("</div></header>");
            return;
        }

        html.Append("<header class=\"hero hero--").Append(E(headerStyle))
            .Append("\" style=\"text-align:center;margin-bottom:3rem;");
        if (headerStyle == "image" && settings.Boolean("header_background_enabled"))
        {
            html.Append("background:url('/static/header-background.jpg') no-repeat center/cover;padding:4rem 2rem;color:white;text-shadow:0 2px 4px rgba(0,0,0,.5);");
        }
        html.Append("\"><h1 class=\"title-main-index\">").Append(E(title)).Append("</h1>");
        if (settings.String("site_description").Length > 0)
        {
            html.Append("<p class=\"subtitle\">").Append(E(settings.String("site_description"))).Append("</p>");
        }
        html.Append("</header>");
    }

    private void AppendPostCard(
        StringBuilder html,
        PostDocument post,
        IReadOnlyDictionary<string, string> translator,
        PageSettings settings)
    {
        html.Append("<article class=\"card\"><div class=\"card-body\"><h2><a href=\"/post/")
            .Append(E(Uri.EscapeDataString(post.Slug ?? ""))).Append("\" style=\"color:var(--primary-color)\">")
            .Append(E(post.Title)).Append("</a></h2><div class=\"text-muted\">By <strong>")
            .Append(E(post.Author)).Append("</strong> on <time>")
            .Append(E(post.CreatedAt is { Length: >= 10 } date ? date[..10] : "Unknown"))
            .Append("</time></div>");
        var categories = settings.Boolean("show_categories", true)
            ? post.Categories ?? []
            : [];
        var tags = settings.Boolean("show_tags", true)
            ? post.Tags ?? []
            : [];
        if (categories.Count > 0 || tags.Count > 0)
        {
            html.Append("<div style=\"margin-bottom:1rem\">");
            foreach (var category in categories)
            {
                html.Append("<span class=\"post-category\">").Append(E(category)).Append("</span>");
            }
            foreach (var tag in tags)
            {
                html.Append("<span class=\"post-tag\"># ").Append(E(tag)).Append("</span>");
            }
            html.Append("</div>");
        }
        var content = post.Content ?? "";
        var excerpt = content.Length > 250 ? content[..250] + "..." : content;
        html.Append("<p>").Append(E(excerpt)).Append("</p><a class=\"btn btn-primary btn-sm\" href=\"/post/")
            .Append(E(Uri.EscapeDataString(post.Slug ?? ""))).Append("\">")
            .Append(E(T("read_full_article", "Ganzen Beitrag lesen", translator)))
            .Append("</a></div></article>");
    }

    private static void AppendAttachments(
        StringBuilder html,
        PostDocument post,
        IReadOnlyDictionary<string, string> translator)
    {
        if (post.Attachments is not { Count: > 0 })
        {
            return;
        }

        html.Append("<section class=\"card\" style=\"margin-top:1.5rem\"><h2>")
            .Append(E(T("attachments", "Anhänge", translator)))
            .Append("</h2><ul style=\"list-style:none;padding:0;display:grid;gap:.9rem\">");
        foreach (var attachment in post.Attachments)
        {
            var fileName = Path.GetFileName(attachment.Filename ?? "");
            if (fileName.Length == 0)
            {
                continue;
            }
            html.Append("<li><a href=\"/uploads/").Append(E(Uri.EscapeDataString(fileName)))
                .Append("\" target=\"_blank\" rel=\"noopener\">📎 ").Append(E(attachment.OriginalName))
                .Append("</a><div>").Append((attachment.Size / 1024d / 1024d).ToString("F1", CultureInfo.InvariantCulture))
                .Append(" MB · ").Append(E(attachment.MimeType)).Append("</div></li>");
        }
        html.Append("</ul></section>");
    }

    private static void AppendSurvey(
        StringBuilder html,
        SurveyDocument? survey,
        IReadOnlyDictionary<string, string> translator)
    {
        if (survey is null)
        {
            return;
        }

        var options = survey.Options ?? [];
        var totalVotes = survey.Votes?.Count ?? 0;
        html.Append("<section class=\"card\" style=\"margin-top:1.5rem\"><h2>")
            .Append(E(T("survey", "Umfrage", translator))).Append("</h2><p><strong>")
            .Append(E(survey.Question)).Append("</strong></p><p>")
            .Append(E(T("logged_in_requirements_i", "Bitte melden Sie sich an, um abzustimmen.", translator)))
            .Append(" <a href=\"/login\">").Append(E(T("login", "Anmelden", translator)))
            .Append("</a></p><p>Ergebnisse (").Append(totalVotes).Append(" Stimmen):</p><ul>");
        foreach (var option in options)
        {
            var percent = totalVotes > 0 ? Math.Round(option.Votes * 100d / totalVotes) : 0;
            html.Append("<li><strong>").Append(E(option.Text)).Append("</strong> — ")
                .Append(option.Votes).Append(" (").Append(percent.ToString(CultureInfo.InvariantCulture)).Append("%)</li>");
        }
        html.Append("</ul></section>");
    }

    private static void AppendComments(
        StringBuilder html,
        PostDocument post,
        IReadOnlyList<CommentDocument> topLevelComments,
        IReadOnlyList<CommentDocument> allComments,
        IReadOnlyDictionary<string, string> translator)
    {
        if (!post.AllowComments)
        {
            html.Append("<section class=\"comment-section\"><p>Comments are disabled for this post.</p></section>");
            return;
        }

        html.Append("<section class=\"comment-section\" style=\"margin-top:1.75rem\"><h2>")
            .Append(E(T("comments", "Kommentare", translator))).Append("</h2>");
        if (topLevelComments.Count == 0)
        {
            html.Append("<div class=\"comment-box\"><p>")
                .Append(E(T("no_comments_yet", "Noch keine Kommentare", translator))).Append("</p></div>");
        }
        foreach (var comment in topLevelComments)
        {
            AppendComment(html, comment);
            foreach (var reply in allComments.Where(candidate => candidate.ParentId == comment.Id))
            {
                html.Append("<div class=\"reply-item\">");
                AppendComment(html, reply);
                html.Append("</div>");
            }
        }
        html.Append("<div class=\"comment-box\"><h3>")
            .Append(E(T("new_comment_write", "Neuen Kommentar schreiben", translator)))
            .Append("</h3><p>").Append(E(T("logged_in_requirements_i", "Zum Kommentieren bitte", translator)))
            .Append(" <a href=\"/login\">").Append(E(T("login", "anmelden", translator)))
            .Append("</a> ").Append(E(T("login_requirement_iii_comment", "anmelden.", translator)))
            .Append("</p></div></section>");
    }

    private static void AppendComment(StringBuilder html, CommentDocument comment)
    {
        html.Append("<div class=\"comment-item\"><h4>").Append(E(comment.Author)).Append("</h4><small>")
            .Append(E(comment.CreatedAt)).Append("</small><p>").Append(E(comment.Content)).Append("</p></div>");
    }

    private static void AppendFooter(
        StringBuilder html,
        PageSettings settings,
        string title,
        IReadOnlyDictionary<string, string> translator)
    {
        html.Append("<footer style=\"background:var(--gray-900);color:var(--gray-100);padding:3rem var(--spacing-lg);margin-top:4rem;text-align:center\"><div class=\"container\">")
            .Append("<p>&copy; 2024 ").Append(E(title)).Append(". Powered by SiteForge.</p><p>")
            .Append(E(T("siteforge_branding", "Powered by SiteForge", translator))).Append("</p>");
        if (settings.Boolean("imprint_enabled"))
        {
            html.Append("<p><a href=\"/static/imprint.html\" target=\"_blank\">")
                .Append(E(T("imprint", "Impressum", translator))).Append("</a></p>");
        }
        if (settings.Boolean("show_social_links"))
        {
            var twitter = settings.String("twitter_handle");
            var facebook = SafeHttpUrl(settings.String("facebook_page"));
            if (twitter.Length > 0)
            {
                html.Append("<a href=\"https://twitter.com/").Append(E(Uri.EscapeDataString(twitter)))
                    .Append("\" target=\"_blank\">Twitter</a> ");
            }
            if (facebook.Length > 0)
            {
                html.Append("<a href=\"").Append(E(facebook)).Append("\" target=\"_blank\">Facebook</a>");
            }
        }
        if (settings.String("site_rating") is { Length: > 0 } rating && rating != "G")
        {
            html.Append("<p>Website-Bewertung: ").Append(E(rating)).Append("</p>");
        }
        html.Append("</div></footer>");
    }

    private static void AppendCookieBanner(
        StringBuilder html,
        PageSettings settings,
        IReadOnlyDictionary<string, string> translator)
    {
        html.Append("<div id=\"cookieConsentBanner\" class=\"cookie-banner\"><div id=\"cookieConsentMessage\">");
        var message = settings.String("cookie_consent_message");
        html.Append(message.Length > 0
            ? message
            : $"<p>{E(T("cookie_message_shown", "Diese Seite verwendet Cookies.", translator))}</p>");
        html.Append("</div><button onclick=\"acceptCookies()\">")
            .Append(E(T("allow_cookies", "Cookies erlauben", translator))).Append("</button></div>");
    }

    private static void AppendCookieScript(StringBuilder html, PageSettings settings, bool defaultConsentRequired)
    {
        html.Append("<script>function updateCookieBanner(){const b=document.getElementById('cookieConsentBanner');if(!b)return;")
            .Append("b.style.display=").Append(settings.Boolean("require_cookie_consent", defaultConsentRequired)
                ? "localStorage.getItem('cookieConsentAccepted')==='true'?'none':'block'"
                : "'none'")
            .Append("}function acceptCookies(){localStorage.setItem('cookieConsentAccepted','true');fetch('/consent/analytics',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({consent:true})}).then(updateCookieBanner)}updateCookieBanner();</script>");
    }

    private static void AppendAgeGate(
        StringBuilder html,
        PageSettings settings,
        IReadOnlyDictionary<string, string> translator)
    {
        if (!settings.Boolean("age_restriction_enabled") || settings.String("site_rating") != "18+")
        {
            return;
        }

        html.Append("<div id=\"ageGateOverlay\" style=\"position:fixed;inset:0;background:rgba(15,23,42,.95);color:white;display:none;z-index:99999;align-items:center;justify-content:center;text-align:center;padding:2rem\"><div style=\"max-width:520px;margin:auto;background:rgba(17,24,39,.98);border:1px solid #374151;border-radius:16px;padding:2rem\">")
            .Append("<h2>").Append(E(T("age_verification_required", "Altersverifikation erforderlich", translator))).Append("</h2><p>")
            .Append(E(T("age_over_eighteen_required", "Sie müssen mindestens 18 Jahre alt sein.", translator)))
            .Append("</p><p>")
            .Append(E(T("ethical_quidelines_age_verification_required_content_disclaimer", "Bitte lesen Sie die Hinweise zu altersbeschränkten Inhalten.", translator)))
            .Append("</p><button onclick=\"acceptAgeGate()\">")
            .Append(E(T("consent_to_being_eighteen_or_older", "Ich bin mindestens 18 Jahre alt", translator)))
            .Append("</button> <button onclick=\"rejectAgeGate()\">")
            .Append(E(T("leabe_site", "Seite verlassen", translator)))
            .Append("</button></div></div><script>function acceptAgeGate(){localStorage.setItem('ageGateAccepted18Plus','true');document.getElementById('ageGateOverlay').style.display='none'}")
            .Append("function rejectAgeGate(){window.location.href='https://www.google.com/search?q=adult+content'}")
            .Append("if(localStorage.getItem('ageGateAccepted18Plus')!=='true')document.getElementById('ageGateOverlay').style.display='flex';</script>");
    }

    private static void AppendSlideshowScript(StringBuilder html, PageSettings settings)
    {
        var slides = settings.Strings("slideshow_images").Where(name => SafeFileName(name).Length > 0).ToList();
        if (!settings.Boolean("slideshow_enabled") || slides.Count < 2)
        {
            return;
        }

        var interval = settings.Integer("slideshow_interval", 10);
        html.Append("<script>(()=>{const slides=[...document.querySelectorAll('.slideshow-slide')];let i=0;setInterval(()=>{slides.forEach((s,n)=>s.style.opacity=n===(i=(i+1)%slides.length)?'1':'0')},")
            .Append(Math.Clamp(interval, 1, 120) * 1000).Append(")})();</script>");
    }

    private static void AppendAnalytics(StringBuilder html, PageSettings settings)
    {
        var trackingId = settings.String("analytics_tracking_id");
        if (!settings.Boolean("enable_analytics") || settings.String("analytics_provider") != "google" || trackingId.Length == 0)
        {
            return;
        }

        var jsonTrackingId = JsonSerializer.Serialize(trackingId);
        html.Append("<script async src=\"https://www.googletagmanager.com/gtag/js?id=")
            .Append(E(Uri.EscapeDataString(trackingId)))
            .Append("\"></script><script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments)}gtag('js',new Date());gtag('config',")
            .Append(jsonTrackingId).Append(");</script>");
    }

    private IReadOnlyDictionary<string, string> GetTranslator(string language)
    {
        var normalized = Regex.IsMatch(language, "^[a-z]{2}$", RegexOptions.CultureInvariant) ? language : "de";
        return TranslationCache.GetOrAdd(normalized, key =>
        {
            var path = Path.Combine(_root, "translations", $"messages.{key}.yaml");
            if (!File.Exists(path))
            {
                path = Path.Combine(_root, "translations", "messages.de.yaml");
            }

            using var reader = File.OpenText(path);
            return _yamlDeserializer.Deserialize<Dictionary<string, string>>(reader)
                ?? new Dictionary<string, string>(StringComparer.Ordinal);
        });
    }

    private static bool Matches(PostDocument post, string query)
    {
        var needle = query.ToLower(CultureInfo.CurrentCulture);
        return (post.Title ?? "").ToLower(CultureInfo.CurrentCulture).Contains(needle)
            || (post.Content ?? "").ToLower(CultureInfo.CurrentCulture).Contains(needle)
            || (post.Slug ?? "").ToLower(CultureInfo.CurrentCulture).Contains(needle)
            || (post.Categories ?? []).Any(value => value.ToLower(CultureInfo.CurrentCulture).Contains(needle))
            || (post.Tags ?? []).Any(value => value.ToLower(CultureInfo.CurrentCulture).Contains(needle));
    }

    private static string T(string key, string fallback, IReadOnlyDictionary<string, string> translator)
    {
        return translator.TryGetValue(key, out var value) && !value.StartsWith("[STUB:", StringComparison.Ordinal)
            ? value
            : fallback;
    }

    private static string SafeFileName(string name)
    {
        var fileName = Path.GetFileName(name);
        return string.Equals(name, fileName, StringComparison.Ordinal) ? fileName : "";
    }

    private static string SafeHttpUrl(string value)
    {
        return Uri.TryCreate(value, UriKind.Absolute, out var uri)
            && (uri.Scheme == Uri.UriSchemeHttp || uri.Scheme == Uri.UriSchemeHttps)
                ? value
                : "";
    }

    private static string SafeImageUrl(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return "";
        }
        if (Uri.TryCreate(value, UriKind.Absolute, out var uri))
        {
            return uri.Scheme is "http" or "https" ? value : "";
        }
        return value.StartsWith('/')
            && !value.StartsWith("//", StringComparison.Ordinal)
            && !value.Contains('\\')
                ? value
                : "";
    }

    private static string Truncate(string value, int maxLength)
    {
        return value.Length > maxLength ? value[..maxLength] + "..." : value;
    }

    private static string E(string? value) => HtmlEncoder.Default.Encode(value ?? "");

    private sealed class PageSettings
    {
        private readonly IReadOnlyDictionary<string, JsonElement> _values;

        public PageSettings(IReadOnlyDictionary<string, JsonElement> values)
        {
            _values = values;
        }

        public string Language
        {
            get
            {
                var language = String("site_language", "de");
                return language == "auto" ? "de" : language;
            }
        }

        public string String(string key, string fallback = "")
        {
            if (!_values.TryGetValue(key, out var value))
            {
                return fallback;
            }
            return value.ValueKind switch
            {
                JsonValueKind.String => value.GetString() ?? fallback,
                JsonValueKind.True => "true",
                JsonValueKind.False => "false",
                JsonValueKind.Number => value.ToString(),
                _ => fallback
            };
        }

        public bool Boolean(string key, bool fallback = false)
        {
            if (!_values.TryGetValue(key, out var value))
            {
                return fallback;
            }
            return value.ValueKind switch
            {
                JsonValueKind.True => true,
                JsonValueKind.False => false,
                JsonValueKind.String when bool.TryParse(value.GetString(), out var parsed) => parsed,
                JsonValueKind.Number when value.TryGetInt32(out var number) => number != 0,
                _ => fallback
            };
        }

        public int Integer(string key, int fallback)
        {
            return _values.TryGetValue(key, out var value) && value.TryGetInt32(out var number)
                ? number
                : fallback;
        }

        public List<string> Strings(string key)
        {
            return _values.TryGetValue(key, out var value) && value.ValueKind == JsonValueKind.Array
                ? value.EnumerateArray().Where(item => item.ValueKind == JsonValueKind.String)
                    .Select(item => item.GetString() ?? "").ToList()
                : [];
        }
    }
}
