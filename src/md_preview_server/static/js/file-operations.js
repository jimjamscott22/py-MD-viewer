/**
 * File operations: upload (drag-drop), create, rename, delete.
 */
(function () {
    // --- Sidebar tree rendering ---
    var encodePath = window.mdvUtil.encodePath;
    var escapeHtmlStr = window.mdvUtil.escapeHtml;

    // File path of the sidebar row a button sits in.
    function rowPath(btn) {
        return btn.closest("[data-path]").getAttribute("data-path");
    }

    // --- Quick Access: Recent Files & Favorites ---

    function getRecentFiles() {
        try { return JSON.parse(localStorage.getItem('mdv-recent-files') || '[]'); } catch(e) { return []; }
    }

    function addToRecentFiles(path, name) {
        var recent = getRecentFiles().filter(function(f) { return f.path !== path; });
        recent.unshift({ path: path, name: name, timestamp: Date.now() });
        if (recent.length > 20) recent = recent.slice(0, 20);
        try { localStorage.setItem('mdv-recent-files', JSON.stringify(recent)); } catch(e) {}
    }

    function getFavorites() {
        try { return JSON.parse(localStorage.getItem('mdv-favorites') || '[]'); } catch(e) { return []; }
    }

    function toggleFavorite(path, name) {
        var favs = getFavorites();
        var idx = -1;
        for (var i = 0; i < favs.length; i++) { if (favs[i].path === path) { idx = i; break; } }
        if (idx >= 0) { favs.splice(idx, 1); } else { favs.unshift({ path: path, name: name }); }
        try { localStorage.setItem('mdv-favorites', JSON.stringify(favs)); } catch(e) {}
        renderQuickAccessSections();
    }

    function renderQuickSectionHTML(title, items, actionAttr, actionIcon, actionTitle) {
        var key = 'mdv-qa-' + title + '-collapsed';
        var collapsed = localStorage.getItem(key) === '1';
        var html = '<div class="sidebar-section sidebar-section-quick' + (collapsed ? ' collapsed' : '') + '">';
        html += '<h3 class="sidebar-section-heading" data-collapse-key="' + key + '">' + escapeHtmlStr(title) + '</h3>';
        html += '<ul class="file-tree quick-access-list">';
        items.forEach(function(f) {
            html += '<li class="file">';
            html += '<span class="icon file-icon"></span>';
            html += '<a href="/view/' + encodePath(f.path) + '" title="' + escapeHtmlStr(f.path) + '">' + escapeHtmlStr(f.name) + '</a>';
            html += '<span class="file-actions">';
            html += '<button class="file-action-btn" data-action="' + actionAttr + '" data-path="' + escapeHtmlStr(f.path) + '" title="' + actionTitle + '">' + actionIcon + '</button>';
            html += '</span></li>';
        });
        html += '</ul></div>';
        return html;
    }

    function renderQuickAccessSections() {
        var container = document.getElementById('sidebar-quick-access');
        if (!container) return;
        var html = '';
        var favs = getFavorites();
        if (favs.length > 0) html += renderQuickSectionHTML('Favorites', favs, 'remove-fav', '&#x2605;', 'Unpin');
        var recent = getRecentFiles();
        if (recent.length > 0) html += renderQuickSectionHTML('Recent', recent, 'remove-recent', '&times;', 'Remove');
        container.innerHTML = html;
        markPinned();
    }

    // The server renders every star empty; favorites live in localStorage.
    function markPinned() {
        var pinned = new Set(getFavorites().map(function (f) { return f.path; }));
        document.querySelectorAll(".pin-btn").forEach(function (btn) {
            var on = pinned.has(rowPath(btn));
            btn.textContent = on ? "\u2605" : "\u2606";
            btn.title = on ? "Unpin" : "Pin to favorites";
        });
    }

    // Folder paths the user collapsed, so a refresh doesn't open them again.
    function collapsedFolders() {
        var found = new Set();
        document.querySelectorAll("#sidebar-tree .directory.collapsed").forEach(function (el) {
            found.add(folderPath(el));
        });
        return found;
    }

    function folderPath(el) {
        var parts = [];
        for (; el; el = el.parentElement.closest(".directory")) {
            parts.unshift(el.querySelector(".name").textContent);
        }
        return parts.join("/");
    }

    function renderTreeHTML(tree, currentPath, collapsed, prefix) {
        var keys = Object.keys(tree).sort();
        var html = '<ul class="file-tree">';
        keys.forEach(function (name) {
            var node = tree[name];
            if (typeof node === "object" && node !== null) {
                var folder = prefix + name;
                html += '<li class="directory' + (collapsed.has(folder) ? ' collapsed' : '') + '">';
                html += '<span class="folder-toggle" onclick="this.parentElement.classList.toggle(\'collapsed\')">';
                html += '<span class="icon folder-icon"></span>';
                html += '<span class="name">' + escapeHtmlStr(name) + '</span>';
                html += '</span>';
                html += renderTreeHTML(node, currentPath, collapsed, folder + "/");
                html += '</li>';
            } else {
                var isActive = node === currentPath ? " active" : "";
                html += '<li class="file' + isActive + '" data-path="' + escapeHtmlStr(node) + '">';
                html += '<span class="icon file-icon"></span>';
                html += '<a href="/view/' + encodePath(node) + '">' + escapeHtmlStr(name) + '</a>';
                html += '<span class="file-actions">';
                html += '<button class="file-action-btn pin-btn" data-action="pin" title="Pin to favorites">&#x2606;</button>';
                html += '<button class="file-action-btn" data-action="rename" title="Rename">&#x270F;</button>';
                html += '<button class="file-action-btn" data-action="delete" title="Delete">&#x2716;</button>';
                html += '</span>';
                html += '</li>';
            }
        });
        html += '</ul>';
        return html;
    }

    function refreshSidebar() {
        fetch("/api/files")
            .then(function (r) { return r.json(); })
            .then(function (data) {
                var sidebarTree = document.getElementById("sidebar-tree");
                if (!sidebarTree) return;
                // Detect current filepath from the active file or URL
                var currentPath = window.mdvUtil.currentPath();
                var html = '<div class="sidebar-section"><h3>Files</h3>';
                if (data.tree && Object.keys(data.tree).length > 0) {
                    html += renderTreeHTML(data.tree, currentPath, collapsedFolders(), "");
                } else {
                    html += '<p class="empty-message">No markdown files found.</p>';
                }
                html += '</div>';
                sidebarTree.innerHTML = html;
                renderQuickAccessSections();
            })
            .catch(function (error) {
                console.warn("Sidebar refresh failed", error);
            });
    }

    // Deleting a folder or a git checkout sends an event per file.
    var _refreshTimer = null;
    function scheduleSidebarRefresh() {
        clearTimeout(_refreshTimer);
        _refreshTimer = setTimeout(refreshSidebar, 200);
    }

    // Expose globally for editor.js
    window.refreshSidebar = refreshSidebar;

    // --- Toast notifications ---
    window.showToast = function (message, type) {
        type = type || "info";
        var container = document.getElementById("toast-container");
        var toast = document.createElement("div");
        toast.className = "toast toast-" + type;
        toast.textContent = message;
        container.appendChild(toast);
        setTimeout(function () {
            toast.classList.add("toast-fade");
            setTimeout(function () { toast.remove(); }, 300);
        }, 3000);
    };

    // --- Modal helpers ---
    function openModal(id) {
        document.getElementById(id).style.display = "flex";
    }

    function closeModal(id) {
        document.getElementById(id).style.display = "none";
    }

    // Close modal buttons
    document.querySelectorAll("[data-modal]").forEach(function (btn) {
        btn.addEventListener("click", function () {
            closeModal(btn.getAttribute("data-modal"));
        });
    });

    // Close on overlay click
    document.querySelectorAll(".modal-overlay").forEach(function (overlay) {
        overlay.addEventListener("click", function (e) {
            if (e.target === overlay) {
                overlay.style.display = "none";
            }
        });
    });

    // --- New file ---
    var newFileBtn = document.getElementById("new-file-btn");
    if (newFileBtn) {
        newFileBtn.addEventListener("click", function () {
            document.getElementById("new-file-path").value = "";
            document.getElementById("new-file-content").value = "";
            openModal("new-file-modal");
            document.getElementById("new-file-path").focus();
        });
    }

    var createBtn = document.getElementById("create-file-btn");
    if (createBtn) {
        createBtn.addEventListener("click", function () {
            var path = document.getElementById("new-file-path").value.trim();
            var content = document.getElementById("new-file-content").value;
            if (!path) {
                showToast("Please enter a file path", "error");
                return;
            }
            fetch("/api/create", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ path: path, content: content }),
            })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (data.success) {
                        closeModal("new-file-modal");
                        showToast("Created " + data.path, "success");
                        window.location.href = "/view/" + encodePath(data.path);
                    } else {
                        showToast(data.error || "Failed to create file", "error");
                    }
                })
                .catch(function () {
                    showToast("Network error", "error");
                });
        });
    }

    // --- Rename ---
    var _renamePath = "";

    document.addEventListener("click", function (e) {
        var btn = e.target.closest("[data-action='rename']");
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();
        _renamePath = rowPath(btn);
        document.getElementById("rename-old-path").value = _renamePath;
        document.getElementById("rename-new-path").value = _renamePath;
        openModal("rename-modal");
        var input = document.getElementById("rename-new-path");
        input.focus();
        input.select();
    });

    var renameConfirmBtn = document.getElementById("rename-confirm-btn");
    if (renameConfirmBtn) {
        renameConfirmBtn.addEventListener("click", function () {
            var newPath = document.getElementById("rename-new-path").value.trim();
            if (!newPath) {
                showToast("Please enter a new path", "error");
                return;
            }
            fetch("/api/rename", {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ old_path: _renamePath, new_path: newPath }),
            })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (data.success) {
                        closeModal("rename-modal");
                        showToast("Renamed to " + data.new_path, "success");
                        window.location.href = "/view/" + encodePath(data.new_path);
                    } else {
                        showToast(data.error || "Failed to rename", "error");
                    }
                })
                .catch(function () {
                    showToast("Network error", "error");
                });
        });
    }

    // --- Delete ---
    var _deletePath = "";

    document.addEventListener("click", function (e) {
        var btn = e.target.closest("[data-action='delete']");
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();
        _deletePath = rowPath(btn);
        document.getElementById("delete-file-name").textContent = _deletePath;
        openModal("delete-modal");
    });

    var deleteConfirmBtn = document.getElementById("delete-confirm-btn");
    if (deleteConfirmBtn) {
        deleteConfirmBtn.addEventListener("click", function () {
            fetch("/api/delete", {
                method: "DELETE",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ paths: [_deletePath], confirm: true }),
            })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (data.success && data.deleted.length > 0) {
                        closeModal("delete-modal");
                        showToast("Deleted " + _deletePath, "success");
                        window.location.href = "/";
                    } else {
                        var errMsg = data.errors && data.errors.length > 0
                            ? data.errors[0].error
                            : (data.error || "Failed to delete");
                        showToast(errMsg, "error");
                    }
                })
                .catch(function () {
                    showToast("Network error", "error");
                });
        });
    }

    // --- Quick Access event delegation ---
    document.addEventListener("click", function(e) {
        // Section heading collapse toggle
        var heading = e.target.closest(".sidebar-section-heading");
        if (heading) {
            var section = heading.parentElement;
            var key = heading.getAttribute("data-collapse-key");
            section.classList.toggle("collapsed");
            if (key) localStorage.setItem(key, section.classList.contains("collapsed") ? "1" : "0");
            return;
        }
        // Pin / unpin from file tree
        var pinBtn = e.target.closest("[data-action='pin']");
        if (pinBtn) {
            e.preventDefault();
            e.stopPropagation();
            var pinPath = rowPath(pinBtn);
            toggleFavorite(pinPath, pinPath.split("/").pop());
            return;
        }
        // Remove from favorites
        var removeFav = e.target.closest("[data-action='remove-fav']");
        if (removeFav) {
            e.preventDefault();
            e.stopPropagation();
            var favs = getFavorites().filter(function(f) { return f.path !== removeFav.getAttribute("data-path"); });
            try { localStorage.setItem('mdv-favorites', JSON.stringify(favs)); } catch(e2) {}
            renderQuickAccessSections();
            return;
        }
        // Remove from recent
        var removeRecent = e.target.closest("[data-action='remove-recent']");
        if (removeRecent) {
            e.preventDefault();
            e.stopPropagation();
            var recent = getRecentFiles().filter(function(f) { return f.path !== removeRecent.getAttribute("data-path"); });
            try { localStorage.setItem('mdv-recent-files', JSON.stringify(recent)); } catch(e2) {}
            renderQuickAccessSections();
            return;
        }
    });

    // --- Drag-and-drop upload ---
    var dragCounter = 0;
    var overlay = document.getElementById("upload-overlay");

    // Only react to files from outside: text dragged inside the editor is its own.
    function hasFiles(e) {
        return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types, "Files") >= 0;
    }

    document.addEventListener("dragenter", function (e) {
        if (!hasFiles(e)) return;
        e.preventDefault();
        dragCounter++;
        if (dragCounter === 1) {
            overlay.style.display = "flex";
        }
    });

    document.addEventListener("dragleave", function (e) {
        if (!hasFiles(e)) return;
        e.preventDefault();
        dragCounter--;
        if (dragCounter === 0) {
            overlay.style.display = "none";
        }
    });

    document.addEventListener("dragover", function (e) {
        if (!hasFiles(e)) return;
        e.preventDefault();
    });

    document.addEventListener("drop", function (e) {
        if (!hasFiles(e)) return;
        e.preventDefault();
        dragCounter = 0;
        overlay.style.display = "none";

        var files = e.dataTransfer.files;
        if (!files || files.length === 0) return;

        var formData = new FormData();
        var count = 0;
        for (var i = 0; i < files.length; i++) {
            if (files[i].name.toLowerCase().endsWith(".md")) {
                formData.append("files", files[i]);
                count++;
            }
        }
        if (count === 0) {
            showToast("Only .md files can be uploaded", "error");
            return;
        }

        fetch("/api/upload", { method: "POST", body: formData })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (data.uploaded && data.uploaded.length > 0) {
                    showToast("Uploaded " + data.uploaded.length + " file(s)", "success");
                    refreshSidebar();
                }
                if (data.errors && data.errors.length > 0) {
                    data.errors.forEach(function (err) {
                        showToast(err.name + ": " + err.error, "error");
                    });
                }
            })
            .catch(function () {
                showToast("Upload failed", "error");
            });
    });

    // --- Shared SSE connection (used by live-reload.js too) ---
    function connectSSE() {
        var evtSource = new EventSource("/events");
        window._sharedSSE = evtSource;

        evtSource.onmessage = function (event) {
            var data = JSON.parse(event.data);

            if (data.type === "tree_changed") {
                scheduleSidebarRefresh();
                return;
            }

            // Delegate to live-reload handler if registered
            if (window._onSSEMessage) {
                window._onSSEMessage(data);
            }
        };

        evtSource.onerror = function () {
            evtSource.close();
            window._sharedSSE = null;
            setTimeout(connectSSE, 3000);
        };
    }

    // Auto-track current view page in recent files
    (function() {
        var path = window.mdvUtil.currentPath();
        if (path) {
            var name = path.split('/').pop();
            addToRecentFiles(path, name);
        }
        renderQuickAccessSections();
    })();

    connectSSE();
})();
