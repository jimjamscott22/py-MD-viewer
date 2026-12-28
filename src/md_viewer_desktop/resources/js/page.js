// Runs inside every rendered document page (mdview://doc/...).
// Renders Mermaid and KaTeX from the vendored copies and lets the Qt side
// switch themes without a reload via window.mdviewSetTheme(name).
// window.mdviewRendering is true while Mermaid is drawing (print waits on it);
// mdviewHeadings()/mdviewScrollTo(id)/mdviewReading() back the Contents panel;
// mdviewWords is the word count for the status bar.
(function () {
    "use strict";

    var root = document.documentElement;
    var container = document.getElementById("view-container");

    // Counted before math and diagrams replace their source text.
    window.mdviewWords = container ? (container.textContent.match(/\S+/g) || []).length : 0;

    function cssVar(name) {
        return getComputedStyle(root).getPropertyValue(name).trim();
    }

    function mermaidConfig() {
        var theme = root.getAttribute("data-theme") || "";
        if (theme === "light") return { startOnLoad: false, theme: "default" };
        if (theme === "jamielab") {
            return {
                startOnLoad: false,
                theme: "base",
                themeVariables: {
                    background: cssVar("--ground"),
                    primaryColor: cssVar("--panel"),
                    primaryTextColor: cssVar("--ink"),
                    primaryBorderColor: cssVar("--edge"),
                    lineColor: cssVar("--ink-muted"),
                    secondaryColor: cssVar("--panel"),
                    tertiaryColor: cssVar("--ground"),
                    fontFamily: '"IBM Plex Mono", ui-monospace, monospace'
                }
            };
        }
        return { startOnLoad: false, theme: "dark" };
    }

    function renderMermaid() {
        if (!window.mermaid || !container) return;
        var nodes = Array.prototype.slice.call(container.querySelectorAll(".mermaid"));
        if (!nodes.length) return;
        nodes.forEach(function (node) {
            if (node.dataset.source === undefined) {
                node.dataset.source = node.textContent;
            } else {
                node.removeAttribute("data-processed");
                node.textContent = node.dataset.source;
            }
        });
        window.mermaid.initialize(mermaidConfig());
        window.mdviewRendering = true;
        Promise.resolve(window.mermaid.run({ nodes: nodes })).then(done, done);
        function done() { window.mdviewRendering = false; }
    }

    function renderMath() {
        if (!window.renderMathInElement || !container) return;
        window.renderMathInElement(container, {
            delimiters: [
                { left: "\\[", right: "\\]", display: true },
                { left: "\\(", right: "\\)", display: false }
            ],
            throwOnError: false
        });
    }

    window.mdviewSetTheme = function (theme) {
        if (theme) {
            root.setAttribute("data-theme", theme);
        } else {
            root.removeAttribute("data-theme");
        }
        renderMermaid();
    };

    function headingNodes() {
        if (!container) return [];
        var nodes = container.querySelectorAll("h1, h2, h3, h4, h5, h6");
        return Array.prototype.filter.call(nodes, function (node) { return node.id; });
    }

    window.mdviewHeadings = function () {
        return headingNodes().map(function (node) {
            return [Number(node.tagName.charAt(1)), node.id, node.textContent.trim()];
        });
    };

    // A clicked heading stays current until the page scrolls again: near the
    // end of a document it can't reach the top of the window.
    var pinned = null;
    var pinnedAt = null;

    function unpin() { pinned = pinnedAt = null; }

    ["wheel", "mousedown", "touchstart", "keydown"].forEach(function (name) {
        window.addEventListener(name, unpin, { passive: true });
    });
    window.addEventListener("scrollend", function () {
        if (pinned && pinnedAt === null) pinnedAt = window.scrollY;
    });

    window.mdviewScrollTo = function (id) {
        var node = document.getElementById(id);
        if (!node) return;
        pinned = id;
        pinnedAt = null;
        node.scrollIntoView({ block: "start" });
    };

    // [index of the current heading, fraction of its section read, at the end].
    // The reading point moves from the top of the window to the bottom as the
    // page scrolls, so every heading gets its turn, including the last ones.
    window.mdviewReading = function () {
        var nodes = headingNodes();
        var y = window.scrollY;
        var range = root.scrollHeight - window.innerHeight;
        var atEnd = y >= range - 1;
        if (!nodes.length) return [-1, 0, atEnd];
        if (pinned && pinnedAt !== null && Math.abs(y - pinnedAt) > 2) unpin();
        if (pinned) {
            var index = nodes.findIndex(function (node) { return node.id === pinned; });
            if (index >= 0) return [index, 0.5, atEnd];
        }
        if (range <= 1) return [0, 1, true];
        var point = y + window.innerHeight * Math.min(Math.max(y / range, 0), 1);
        var tops = nodes.map(function (node) { return node.getBoundingClientRect().top + y; });
        var current = 0;
        while (current + 1 < tops.length && tops[current + 1] <= point) current++;
        var end = current + 1 < tops.length ? tops[current + 1] : root.scrollHeight;
        var fraction = (point - tops[current]) / Math.max(end - tops[current], 1);
        return [current, Math.min(Math.max(fraction, 0), 1), atEnd];
    };

    window.mdviewRendering = false;
    renderMath();
    renderMermaid();
})();
