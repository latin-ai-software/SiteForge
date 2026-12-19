(function () {
    "use strict";

    const BLOCKS = {
        paragraph: {
            label: "Paragraph",
            icon: "¶",
            html: "<p>Start writing your story...</p>",
            placeholder: "Write something..."
        },
        heading: {
            label: "Heading",
            icon: "H",
            html: "<h2>New heading</h2>",
            placeholder: "Write a heading..."
        },
        quote: {
            label: "Quote",
            icon: "“",
            html: "<blockquote><p>Write a quote...</p></blockquote>",
            placeholder: "Write a quote..."
        },
        list: {
            label: "List",
            icon: "≡",
            html: "<ul><li>List item one</li><li>List item two</li></ul>",
            placeholder: "List item..."
        },
        image: {
            label: "Image",
            icon: "▧",
            html: "<figure><div class=\"post-editor-media-placeholder\">Add an image URL or upload a file</div></figure>",
            placeholder: "Image URL..."
        },
        code: {
            label: "Code",
            icon: "</>",
            html: "<pre><code>const message = \"Hello world\";</code></pre>",
            placeholder: "Write code..."
        },
        embed: {
            label: "Embed",
            icon: "▶",
            html: "<div class=\"post-editor-media-placeholder\">Paste a video or embed URL</div>",
            placeholder: "Embed URL..."
        },
        gallery: {
            label: "Gallery",
            icon: "▦",
            html: "<div class=\"post-editor-media-placeholder\">Add image URLs, one per line</div>",
            placeholder: "Image URLs..."
        },
        separator: {
            label: "Separator",
            icon: "—",
            html: "<hr>",
            placeholder: ""
        }
    };

    function escapeHtml(value) {
        return String(value)
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;")
            .replaceAll("'", "&#039;");
    }

    function stripHtml(value) {
        const element = document.createElement("div");
        element.innerHTML = value || "";
        return element.textContent.replace(/\u00a0/g, " ").trim();
    }

    function safeHttpUrl(value) {
        try {
            const url = new URL(value);
            return url.protocol === "http:" || url.protocol === "https:"
                ? url.toString()
                : "";
        } catch (_error) {
            return "";
        }
    }

    function inferBlockType(element) {
        const tag = element.tagName.toLowerCase();
        if (tag === "h1" || tag === "h2" || tag === "h3" || tag === "h4") {
            return "heading";
        }
        if (tag === "blockquote") {
            return "quote";
        }
        if (tag === "ul" || tag === "ol") {
            return "list";
        }
        if (tag === "pre") {
            return "code";
        }
        if (tag === "img" || tag === "figure") {
            return "image";
        }
        if (tag === "iframe" || tag === "video" || tag === "audio") {
            return "embed";
        }
        if (tag === "hr") {
            return "separator";
        }
        return "paragraph";
    }

    function parseInitialContent(value) {
        const seed = String(value || "").trim();
        if (!seed) {
            return [];
        }

        const wrapper = document.createElement("div");
        wrapper.innerHTML = seed;
        const pieces = [];
        Array.from(wrapper.childNodes).forEach((node) => {
            if (node.nodeType === Node.ELEMENT_NODE) {
                pieces.push({
                    type: inferBlockType(node),
                    html: node.outerHTML
                });
                return;
            }
            if (node.nodeType === Node.TEXT_NODE && node.textContent.trim()) {
                pieces.push({
                    type: "paragraph",
                    html: `<p>${escapeHtml(node.textContent.trim())}</p>`
                });
            }
        });
        return pieces;
    }

    function createBlock(type, html, attributes) {
        const definition = BLOCKS[type] || BLOCKS.paragraph;
        const inferredAttributes = inferAttributes(type, html || definition.html);
        const mergedAttributes = {
            ...inferredAttributes,
            ...(attributes || {})
        };
        const block = document.createElement("article");
        block.className = "post-editor-block";
        block.dataset.type = BLOCKS[type] ? type : "paragraph";
        block.dataset.blockId = `block-${Date.now()}-${Math.random().toString(36).slice(2)}`;
        block.draggable = true;

        const toolbar = document.createElement("div");
        toolbar.className = "post-editor-block__toolbar";
        toolbar.innerHTML = `
            <button type="button" class="post-editor-block__handle" draggable="true" title="Drag block">
            :: ${definition.label}
            </button>
            <div class="post-editor-block__actions">
                <button type="button" class="post-editor-block__action" data-block-action="up" title="Move up">^</button>
                <button type="button" class="post-editor-block__action" data-block-action="down" title="Move down">v</button>
                <button type="button" class="post-editor-block__action" data-block-action="duplicate" title="Duplicate">dup</button>
                <button type="button" class="post-editor-block__action" data-block-action="delete" title="Delete">x</button>
            </div>
        `;

        const content = document.createElement("div");
        content.className = "post-editor-block__content";
        content.contentEditable = "true";
        content.setAttribute("role", "textbox");
        content.setAttribute("aria-label", `${definition.label} block`);
        content.dataset.placeholder = definition.placeholder;
        content.innerHTML = html || definition.html;

        block.appendChild(toolbar);
        block.appendChild(content);
        applyAttributes(block, mergedAttributes);
        return block;
    }

    function inferAttributes(type, html) {
        const wrapper = document.createElement("div");
        wrapper.innerHTML = html || "";
        const attributes = {};
        if (type === "heading") {
            const heading = wrapper.querySelector("h1, h2, h3, h4");
            if (heading) {
                attributes.headingLevel = heading.tagName.toLowerCase();
            }
        } else if (type === "list") {
            const list = wrapper.querySelector("ul, ol");
            if (list) {
                attributes.listType = list.tagName.toLowerCase();
            }
        } else if (type === "quote") {
            const cite = wrapper.querySelector("cite");
            if (cite) {
                attributes.cite = cite.textContent;
            }
        } else if (type === "code") {
            const code = wrapper.querySelector("code");
            if (code) {
                attributes.language = code.dataset.language || "";
            }
        } else if (type === "image") {
            const image = wrapper.querySelector("img");
            if (image) {
                attributes.url = image.src || "";
                attributes.alt = image.alt || "";
            }
        } else if (type === "embed") {
            const embed = wrapper.querySelector("iframe, video, audio");
            if (embed) {
                attributes.url = embed.src || "";
            }
        } else if (type === "gallery") {
            attributes.galleryUrls = Array.from(wrapper.querySelectorAll("img"))
                .map((image) => image.src)
                .join("\n");
        }
        return attributes;
    }

    function applyAttributes(block, attributes) {
        const content = block.querySelector(".post-editor-block__content");
        if (!content) {
            return;
        }

        const values = {
            align: attributes.align || "left",
            width: attributes.width || "full",
            background: attributes.background || "",
            color: attributes.color || "",
            headingLevel: attributes.headingLevel || "h2",
            listType: attributes.listType || "ul",
            cite: attributes.cite || "",
            language: attributes.language || "",
            url: attributes.url || "",
            alt: attributes.alt || "",
            galleryUrls: attributes.galleryUrls || ""
        };

        Object.entries(values).forEach(([key, value]) => {
            block.dataset[key] = value;
        });

        content.style.textAlign = values.align;
        content.style.maxWidth = values.width === "wide"
            ? "900px"
            : values.width === "narrow"
                ? "620px"
                : "none";
        content.style.marginLeft = values.width === "full" ? "0" : "auto";
        content.style.marginRight = values.width === "full" ? "0" : "auto";
        content.style.background = values.background;
        content.style.color = values.color;

        const type = block.dataset.type;
        if (type === "heading") {
            const heading = content.querySelector("h1, h2, h3, h4");
            if (heading) {
                const replacement = document.createElement(values.headingLevel);
                replacement.innerHTML = heading.innerHTML;
                heading.replaceWith(replacement);
            }
        }

        if (type === "list") {
            const list = content.querySelector("ul, ol");
            if (list && list.tagName.toLowerCase() !== values.listType) {
                const replacement = document.createElement(values.listType);
                replacement.innerHTML = list.innerHTML;
                list.replaceWith(replacement);
            }
        }

        if (type === "quote") {
            const existing = content.querySelector("cite");
            if (existing) {
                existing.remove();
            }
            if (values.cite) {
                const cite = document.createElement("cite");
                cite.textContent = values.cite;
                content.appendChild(cite);
            }
        }

        if (type === "code") {
            const code = content.querySelector("code");
            if (code) {
                code.dataset.language = values.language;
            }
        }

        if (type === "image") {
            const url = safeHttpUrl(values.url);
            if (url) {
                content.innerHTML = `<figure><img src="${escapeHtml(url)}" alt="${escapeHtml(values.alt)}"><figcaption>${escapeHtml(values.alt)}</figcaption></figure>`;
            }
        }

        if (type === "embed") {
            const url = safeHttpUrl(values.url);
            if (url) {
                content.innerHTML = `<iframe src="${escapeHtml(url)}" title="Embedded content" loading="lazy" referrerpolicy="strict-origin-when-cross-origin"></iframe>`;
            }
        }

        if (type === "gallery") {
            const urls = values.galleryUrls
                .split(/\r?\n/)
                .map(safeHttpUrl)
                .filter(Boolean);
            if (urls.length) {
                content.innerHTML = `<div class="post-editor-gallery">${urls.map((url) => `<img src="${escapeHtml(url)}" alt="">`).join("")}</div>`;
            }
        }
    }

    function attributesFromBlock(block) {
        return {
            align: block.dataset.align || "left",
            width: block.dataset.width || "full",
            background: block.dataset.background || "",
            color: block.dataset.color || "",
            headingLevel: block.dataset.headingLevel || "h2",
            listType: block.dataset.listType || "ul",
            cite: block.dataset.cite || "",
            language: block.dataset.language || "",
            url: block.dataset.url || "",
            alt: block.dataset.alt || "",
            galleryUrls: block.dataset.galleryUrls || ""
        };
    }

    async function uploadMediaFile(file) {
        const formData = new FormData();
        formData.append("file", file);
        const response = await fetch("/admin/posts/upload", {
            method: "POST",
            body: formData
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(payload.error || "Image upload failed");
        }
        return payload;
    }

    function renderInspector(block, inspector) {
        if (!block) {
            inspector.innerHTML = '<p class="post-editor-inspector__empty">Select a block to customize its content and appearance.</p>';
            return;
        }

        const type = block.dataset.type;
        const attributes = attributesFromBlock(block);
        const field = (label, property, control) => `
            <div class="post-editor-field">
                <label>${label}</label>
                ${control.replaceAll("data-block-property", `data-block-property="${property}"`)}
            </div>
        `;
        const common = [
            field("Alignment", "align", '<select data-block-property><option value="left">Left</option><option value="center">Center</option><option value="right">Right</option></select>'),
            field("Width", "width", '<select data-block-property><option value="full">Full</option><option value="wide">Wide</option><option value="narrow">Narrow</option></select>'),
            field("Background", "background", '<input data-block-property type="text" placeholder="#ffffff">'),
            field("Text color", "color", '<input data-block-property type="text" placeholder="#172033">')
        ].join("");
        let specific = "";

        if (type === "heading") {
            specific = field("Heading level", "headingLevel", '<select data-block-property><option value="h2">H2</option><option value="h3">H3</option><option value="h4">H4</option></select>');
        } else if (type === "list") {
            specific = field("List style", "listType", '<select data-block-property><option value="ul">Bullets</option><option value="ol">Numbers</option></select>');
        } else if (type === "quote") {
            specific = field("Citation", "cite", '<input data-block-property type="text" placeholder="Author or source">');
        } else if (type === "code") {
            specific = field("Language", "language", '<input data-block-property type="text" placeholder="javascript">');
        } else if (type === "image") {
            specific =
                field("Image URL", "url", '<input data-block-property type="url" placeholder="https://...">')
                + field("Alt text", "alt", '<input data-block-property type="text" placeholder="Describe the image">');
        } else if (type === "embed") {
            specific = field("Embed URL", "url", '<input data-block-property type="url" placeholder="https://...">');
        } else if (type === "gallery") {
            specific = field("Image URLs", "galleryUrls", '<textarea data-block-property placeholder="One URL per line"></textarea>');
        }

        inspector.innerHTML = `
            <h2>Block settings</h2>
            <p class="post-editor-inspector__empty">${BLOCKS[type].label} block</p>
            ${specific}
            ${common}
        `;

        inspector.querySelectorAll("[data-block-property]").forEach((control) => {
            const property = control.dataset.blockProperty;
            control.value = attributes[property] || "";
            control.addEventListener("input", () => {
                const next = attributesFromBlock(block);
                next[property] = control.value;
                applyAttributes(block, next);
            });
            control.addEventListener("change", () => {
                const next = attributesFromBlock(block);
                next[property] = control.value;
                applyAttributes(block, next);
            });
        });
    }

    function init() {
        const canvas = document.getElementById("blockList");
        const form = document.getElementById("post-form");
        const contentField = document.getElementById("content");
        const inspector = document.getElementById("block-inspector");
        if (!canvas || !form || !contentField || !inspector) {
            return;
        }

        let selectedBlock = null;
        let history = [];
        let historyIndex = -1;
        let historyTimer = null;

        function selectBlock(block) {
            canvas.querySelectorAll(".post-editor-block").forEach((item) => {
                item.classList.toggle("is-selected", item === block);
            });
            selectedBlock = block;
            renderInspector(block, inspector);
        }

        function snapshot() {
            const state = serializeBlocks();
            if (history[historyIndex] === state) {
                return;
            }
            history = history.slice(0, historyIndex + 1);
            history.push(state);
            historyIndex = history.length - 1;
            updateHistoryButtons();
        }

        function updateHistoryButtons() {
            document.querySelectorAll("[data-post-editor-undo]").forEach((button) => {
                button.disabled = historyIndex <= 0;
            });
            document.querySelectorAll("[data-post-editor-redo]").forEach((button) => {
                button.disabled = historyIndex >= history.length - 1;
            });
        }

        function restore(state) {
            canvas.replaceChildren();
            const wrapper = document.createElement("div");
            wrapper.innerHTML = state;
            Array.from(wrapper.children).forEach((node) => {
                const type = inferBlockType(node);
                const block = createBlock(type, node.outerHTML);
                canvas.appendChild(block);
                bindBlock(block);
            });
            selectBlock(null);
        }

        function undo() {
            if (historyIndex <= 0) {
                return;
            }
            historyIndex -= 1;
            restore(history[historyIndex]);
            updateHistoryButtons();
            refreshListView();
        }

        function redo() {
            if (historyIndex >= history.length - 1) {
                return;
            }
            historyIndex += 1;
            restore(history[historyIndex]);
            updateHistoryButtons();
            refreshListView();
        }

        function serializeBlocks() {
            return Array.from(canvas.querySelectorAll(".post-editor-block"))
                .map((block) => block.querySelector(".post-editor-block__content").innerHTML.trim())
                .filter(Boolean)
                .join("\n");
        }

        function refreshListView() {
            const list = document.getElementById("post-editor-list-items");
            if (!list) {
                return;
            }
            list.replaceChildren();
            canvas.querySelectorAll(".post-editor-block").forEach((block) => {
                const item = document.createElement("button");
                item.type = "button";
                item.className = "post-editor-list__item";
                item.dataset.blockId = block.dataset.blockId;
                const definition = BLOCKS[block.dataset.type] || BLOCKS.paragraph;
                item.innerHTML = `<span>${escapeHtml(definition.icon)}</span><strong>${escapeHtml(definition.label)}</strong>`;
                item.addEventListener("click", () => {
                    selectBlock(block);
                    block.scrollIntoView({ behavior: "smooth", block: "center" });
                });
                list.appendChild(item);
            });
        }

        function appendBlock(type, html, attributes, beforeBlock) {
            const block = createBlock(type, html, attributes);
            if (beforeBlock) {
                canvas.insertBefore(block, beforeBlock);
            } else {
                canvas.appendChild(block);
            }
            bindBlock(block);
            selectBlock(block);
            block.querySelector(".post-editor-block__content").focus();
            snapshot();
            refreshListView();
            return block;
        }

        function bindBlock(block) {
            const content = block.querySelector(".post-editor-block__content");
            block.addEventListener("click", (event) => {
                if (!event.target.closest(".post-editor-block__action")) {
                    selectBlock(block);
                }
            });

            block.addEventListener("dragstart", (event) => {
                event.dataTransfer.effectAllowed = "move";
                event.dataTransfer.setData("application/x-siteforge-block-id", block.dataset.blockId);
                block.classList.add("is-dragging");
            });
            block.addEventListener("dragend", () => {
                block.classList.remove("is-dragging");
                canvas.querySelectorAll(".post-editor-drop-target").forEach((item) => item.remove());
            });

            content.addEventListener("input", () => {
                window.clearTimeout(historyTimer);
                historyTimer = window.setTimeout(snapshot, 450);
            });

            content.addEventListener("dragover", (event) => {
                if (block.dataset.type === "image" || block.dataset.type === "gallery") {
                    event.preventDefault();
                    event.dataTransfer.dropEffect = "copy";
                }
            });
            content.addEventListener("drop", (event) => {
                if (block.dataset.type !== "image" && block.dataset.type !== "gallery") {
                    return;
                }
                event.preventDefault();
                const files = Array.from(event.dataTransfer.files || []);
                if (files.length) {
                    event.preventDefault();
                    uploadAndInsertFiles(files, block.nextElementSibling);
                }
            });

            content.addEventListener("keydown", (event) => {
                if (event.key === "/" && stripHtml(content.innerHTML) === "") {
                    event.preventDefault();
                    palette?.classList.add("is-open");
                    blockSearch?.focus();
                    return;
                }
                if (event.key === "Enter" && !event.shiftKey && ["paragraph", "heading", "quote"].includes(block.dataset.type)) {
                    event.preventDefault();
                    appendBlock("paragraph", null, null, block.nextElementSibling);
                }
            });

            block.querySelector(".post-editor-block__toolbar").addEventListener("click", (event) => {
                const action = event.target.closest("[data-block-action]");
                if (!action) {
                    return;
                }
                const command = action.dataset.blockAction;
                if (command === "delete") {
                    block.remove();
                    selectBlock(null);
                    refreshListView();
                } else if (command === "duplicate") {
                    appendBlock(block.dataset.type, content.innerHTML, attributesFromBlock(block), block.nextElementSibling);
                } else if (command === "up") {
                    const previous = block.previousElementSibling;
                    if (previous) {
                        canvas.insertBefore(block, previous);
                    }
                } else if (command === "down") {
                    const next = block.nextElementSibling;
                    if (next) {
                        canvas.insertBefore(next, block);
                    }
                }
                snapshot();
                refreshListView();
            });
        }

        function hydrate() {
            const pieces = parseInitialContent(window.siteForgePostEditorInitialContent);
            if (!pieces.length) {
                appendBlock("paragraph");
                return;
            }
            pieces.forEach((piece) => appendBlock(piece.type, piece.html));
            history = [serializeBlocks()];
            historyIndex = 0;
            selectBlock(canvas.querySelector(".post-editor-block"));
            updateHistoryButtons();
            refreshListView();
        }

        document.querySelectorAll("[data-add-block]").forEach((button) => {
            button.draggable = true;
            button.addEventListener("click", () => appendBlock(button.dataset.addBlock));
            button.addEventListener("dragstart", (event) => {
                event.dataTransfer.effectAllowed = "copy";
                event.dataTransfer.setData("application/x-siteforge-block-type", button.dataset.addBlock);
            });
        });

        canvas.addEventListener("dragover", (event) => {
            event.preventDefault();
            canvas.classList.add("is-drag-over");
            event.dataTransfer.dropEffect = event.dataTransfer.types.includes("application/x-siteforge-block-id")
                ? "move"
                : "copy";
        });

        canvas.addEventListener("dragleave", (event) => {
            if (!canvas.contains(event.relatedTarget)) {
                canvas.classList.remove("is-drag-over");
            }
        });

        canvas.addEventListener("drop", (event) => {
            event.preventDefault();
            canvas.classList.remove("is-drag-over");
            const target = event.target.closest(".post-editor-block");
            const blockId = event.dataTransfer.getData("application/x-siteforge-block-id");
            const blockType = event.dataTransfer.getData("application/x-siteforge-block-type");
            const droppedFiles = Array.from(event.dataTransfer.files || []);
            if (droppedFiles.length) {
                uploadAndInsertFiles(droppedFiles, target);
                return;
            }
            if (blockId) {
                const dragged = Array.from(canvas.querySelectorAll(".post-editor-block"))
                    .find((block) => block.dataset.blockId === blockId);
                if (dragged && dragged !== target) {
                    if (target) {
                        const rect = target.getBoundingClientRect();
                        const before = event.clientY < rect.top + rect.height / 2;
                        canvas.insertBefore(dragged, before ? target : target.nextElementSibling);
                    } else {
                        canvas.appendChild(dragged);
                    }
                    selectBlock(dragged);
                    snapshot();
                }
            } else if (blockType) {
                appendBlock(blockType, null, null, target);
            }
        });

        form.addEventListener("submit", () => {
            contentField.value = serializeBlocks();
        });

        const previewButton = document.querySelector("[data-post-editor-preview]");
        previewButton?.addEventListener("click", () => {
            const title = document.getElementById("title").value || "Untitled post";
            const preview = document.querySelector(".post-editor-preview");
            const frame = document.getElementById("post-editor-preview-frame");
            if (!preview || !frame) {
                return;
            }
            const design = window.siteForgePostEditorPreviewDesign || "classic-2000s";
            const css = window.siteForgePostEditorPreviewCss || "";
            let body;
            if (design === "terminal") {
                body = `<main class="terminal"><header><p>$ siteforge --view post</p><h1>${escapeHtml(title)}</h1></header><article class="post-content">${serializeBlocks()}</article></main>`;
            } else if (design === "newspaper") {
                body = `<div class="paper"><header class="paper-masthead"><h1>${escapeHtml(title)}</h1></header><main class="paper-grid"><section class="lead-story post-detail"><article class="post-content">${serializeBlocks()}</article></section></main></div>`;
            } else {
                body = `<div class="page"><header class="masthead"><h1><a href="#">${escapeHtml(title)}</a></h1></header><main><article class="post post-detail"><h1>${escapeHtml(title)}</h1><div class="post-content">${serializeBlocks()}</div></article></main></div>`;
            }
            frame.srcdoc =
                `<!doctype html><html><head><meta charset="utf-8">`
                + `<meta name="viewport" content="width=device-width,initial-scale=1">`
                + (css ? `<link rel="stylesheet" href="${escapeHtml(css)}">` : "")
                + `</head><body>${body}</body></html>`;
            preview.classList.add("is-open");
        });
        document.querySelector("[data-post-editor-preview-close]")
            ?.addEventListener("click", () => {
                document.querySelector(".post-editor-preview")?.classList.remove("is-open");
            });

        const palette = document.querySelector(".post-editor-palette");
        const listPanel = document.querySelector(".post-editor-list");
        const settingsPanel = document.querySelector(".post-editor-sidebar");
        document.querySelector("[data-post-editor-inserter]")
            ?.addEventListener("click", () => {
                palette?.classList.toggle("is-open");
                listPanel?.classList.remove("is-open");
                document.querySelector("[data-post-editor-inserter]")
                    ?.classList.toggle("is-active", palette?.classList.contains("is-open"));
            });
        document.querySelector("[data-post-editor-inserter-close]")
            ?.addEventListener("click", () => palette?.classList.remove("is-open"));
        document.querySelector("[data-post-editor-list]")
            ?.addEventListener("click", () => {
                refreshListView();
                listPanel?.classList.toggle("is-open");
                palette?.classList.remove("is-open");
            });
        document.querySelector("[data-post-editor-list-close]")
            ?.addEventListener("click", () => listPanel?.classList.remove("is-open"));
        document.querySelector("[data-post-editor-settings]")
            ?.addEventListener("click", () => settingsPanel?.classList.toggle("is-hidden"));
        document.querySelector("[data-post-editor-settings-close]")
            ?.addEventListener("click", () => settingsPanel?.classList.add("is-hidden"));

        document.querySelectorAll("[data-inspector-tab]").forEach((tab) => {
            tab.addEventListener("click", () => {
                document.querySelectorAll("[data-inspector-tab]").forEach((item) => {
                    item.classList.toggle("is-active", item === tab);
                });
                document.querySelectorAll("[data-inspector-panel]").forEach((panel) => {
                    panel.classList.toggle("is-active", panel.dataset.inspectorPanel === tab.dataset.inspectorTab);
                });
            });
        });

        const blockSearch = document.getElementById("block-search");
        blockSearch?.addEventListener("input", () => {
            const query = blockSearch.value.toLowerCase().trim();
            document.querySelectorAll("[data-block-search]").forEach((item) => {
                item.hidden = !item.dataset.blockSearch.includes(query);
            });
        });

        document.querySelector("[data-post-editor-empty-inserter]")
            ?.addEventListener("click", () => {
                palette?.classList.add("is-open");
                blockSearch?.focus();
            });

        const title = document.getElementById("title");
        title?.addEventListener("input", () => {
            title.style.height = "auto";
            title.style.height = `${Math.max(50, title.scrollHeight)}px`;
            const label = document.getElementById("post-editor-document-title");
            if (label) {
                label.textContent = title.value.trim() || "Untitled";
            }
        });
        title?.dispatchEvent(new Event("input"));

        document.querySelector("[data-post-editor-save-draft]")
            ?.addEventListener("click", () => {
                const status = document.querySelector('input[type="hidden"][name="status"]');
                if (status) {
                    status.value = "draft";
                }
                contentField.value = serializeBlocks();
                form.submit();
            });

        document.querySelectorAll("[data-toggle-field]").forEach((toggle) => {
            toggle.addEventListener("click", () => {
                const field = document.querySelector(`input[type="hidden"][name="${toggle.dataset.toggleField}"]`);
                if (!field) {
                    return;
                }
                const enabled = field.value === toggle.dataset.onValue;
                field.value = enabled ? toggle.dataset.offValue : toggle.dataset.onValue;
                toggle.classList.toggle("is-on", !enabled);
                if (toggle.dataset.toggleField === "status") {
                    const status = document.getElementById("post-editor-status");
                    if (status) {
                        const published = field.value === "publish";
                        status.textContent = published ? "Published" : "Draft";
                        status.classList.toggle("is-published", published);
                    }
                }
            });
        });

        document.querySelectorAll("[data-post-editor-undo]").forEach((button) => button.addEventListener("click", undo));
        document.querySelectorAll("[data-post-editor-redo]").forEach((button) => button.addEventListener("click", redo));
        document.addEventListener("keydown", (event) => {
            if (!(event.ctrlKey || event.metaKey)) {
                return;
            }
            if (event.key.toLowerCase() === "z") {
                event.preventDefault();
                event.shiftKey ? redo() : undo();
            } else if (event.key.toLowerCase() === "y") {
                event.preventDefault();
                redo();
            }
        });

        async function uploadAndInsertFiles(files, beforeBlock) {
            for (const file of files) {
                if (!file.type.startsWith("image/")) {
                    continue;
                }
                const placeholder = appendBlock(
                    "image",
                    `<figure><div class="post-editor-media-placeholder">Uploading ${escapeHtml(file.name)}...</div></figure>`,
                    null,
                    beforeBlock
                );
                try {
                    const payload = await uploadMediaFile(file);
                    const url = payload.url || "";
                    placeholder.querySelector(".post-editor-block__content").innerHTML =
                        `<figure><img src="${escapeHtml(url)}" alt="${escapeHtml(payload.filename || file.name)}"><figcaption>${escapeHtml(payload.filename || file.name)}</figcaption></figure>`;
                    applyAttributes(placeholder, {
                        ...attributesFromBlock(placeholder),
                        url,
                        alt: payload.filename || file.name
                    });
                    snapshot();
                    refreshListView();
                } catch (error) {
                    placeholder.querySelector(".post-editor-block__content").innerHTML =
                        `<figure><div class="post-editor-media-placeholder">${escapeHtml(error.message)}</div></figure>`;
                }
            }
        }

        const mediaInput = document.getElementById("attachments");
        mediaInput?.addEventListener("change", () => {
            const files = Array.from(mediaInput.files || []);
            if (!files.length) {
                return;
            }
            uploadAndInsertFiles(files, null);
        });

        const existingFiles = document.getElementById("existing_files");
        if (existingFiles) {
            fetch("/admin/media/api/list")
                .then((response) => response.ok ? response.json() : [])
                .then((files) => {
                    files.forEach((file) => {
                        const option = document.createElement("option");
                        option.value = file.filename;
                        option.textContent = file.original_name || file.filename;
                        existingFiles.appendChild(option);
                    });
                })
                .catch(() => {
                    existingFiles.innerHTML = '<option value="">No files available</option>';
                });
        }
        existingFiles?.addEventListener("change", () => {
            const selected = Array.from(existingFiles.selectedOptions).map((option) => option.value);
            if (selected.length) {
                appendBlock("gallery", null, {
                    galleryUrls: selected.map((filename) => `/uploads/${encodeURIComponent(filename)}`).join("\n")
                });
            }
        });

        hydrate();
    }

    window.SiteForgePostEditor = {
        init,
        parseInitialContent,
        serializeBlocks: (canvas) => Array.from(canvas.querySelectorAll(".post-editor-block"))
            .map((block) => block.querySelector(".post-editor-block__content").innerHTML.trim())
            .filter(Boolean)
            .join("\n")
    };

    document.addEventListener("DOMContentLoaded", init);
})();
