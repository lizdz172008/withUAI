/**
 * Blog Vanilla — Frontend Script
 * TOC, search shortcut, theme toggle, share-copy, mobile nav,
 * reading progress, newsletter, reactions, code-copy, Prism theme sync.
 */
(function () {
    'use strict';

    // ── Theme Toggle ──
    // Shared with main site via localStorage key `blog_theme` and `data-theme` on <html>.
    // Default (no saved preference) is light — no OS auto-detect.
    var themeBtn = document.getElementById('blogThemeToggle');
    var savedTheme = (function(){ try { return localStorage.getItem('blog_theme'); } catch(e) { return null; } })();
    if (savedTheme === 'dark' || savedTheme === 'light') {
        document.documentElement.setAttribute('data-theme', savedTheme);
    }
    syncPrismTheme();
    syncThemeAria();

    if (themeBtn) {
        themeBtn.addEventListener('click', function () {
            var current = document.documentElement.getAttribute('data-theme');
            var next = current === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', next);
            try { localStorage.setItem('blog_theme', next); } catch(e) {}
            syncPrismTheme();
            syncThemeAria();
        });
    }

    function syncPrismTheme() {
        var isDark = document.documentElement.getAttribute('data-theme') === 'dark';
        var l = document.getElementById('prismLight');
        var d = document.getElementById('prismDark');
        if (l) l.disabled = isDark;
        if (d) d.disabled = !isDark;
    }

    function syncThemeAria() {
        if (!themeBtn) return;
        var isDark = document.documentElement.getAttribute('data-theme') === 'dark';
        themeBtn.setAttribute('aria-pressed', isDark ? 'true' : 'false');
    }

    // ── Mobile Nav ──
    var mobileToggle = document.getElementById('blogMobileToggle');
    var nav = document.getElementById('blogNav');
    if (mobileToggle && nav) {
        mobileToggle.addEventListener('click', function () { nav.classList.toggle('open'); });
    }

    // ── TOC Generation ──
    var articleContent = document.getElementById('articleContent');
    var tocNav = document.getElementById('blogTocNav');

    if (articleContent && tocNav) {
        var headings = articleContent.querySelectorAll('h2, h3');
        if (headings.length > 1) {
            var tocHtml = '';
            headings.forEach(function (heading, i) {
                var id = 'heading-' + i;
                heading.id = id;
                var level = heading.tagName.toLowerCase();
                var cls = level === 'h3' ? ' class="toc-h3"' : '';
                tocHtml += '<a href="#' + id + '"' + cls + '>' + heading.textContent + '</a>';
            });
            tocNav.innerHTML = tocHtml;

            var tocLinks = tocNav.querySelectorAll('a');
            var observer = new IntersectionObserver(function (entries) {
                entries.forEach(function (entry) {
                    if (entry.isIntersecting) {
                        tocLinks.forEach(function (l) { l.classList.remove('active'); });
                        var link = tocNav.querySelector('a[href="#' + entry.target.id + '"]');
                        if (link) link.classList.add('active');
                    }
                });
            }, { rootMargin: '-80px 0px -70% 0px' });
            headings.forEach(function (h) { observer.observe(h); });
        } else {
            var tocEl = document.getElementById('blogToc');
            if (tocEl) tocEl.style.display = 'none';
        }
    }

    // ── Hide hero image if empty ──
    var heroImg = document.getElementById('articleHeroImg');
    if (heroImg && !heroImg.getAttribute('src')) {
        heroImg.parentElement.style.display = 'none';
    }

    // ── Copy Link ──
    document.querySelectorAll('.blog-copy-link').forEach(function (btn) {
        btn.addEventListener('click', function () {
            var url = btn.getAttribute('data-url');
            copyText(url, function () { showToast(BLOG_LABELS.copied || 'Copied!'); });
        });
    });

    function copyText(text, onDone) {
        if (navigator.clipboard) {
            navigator.clipboard.writeText(text).then(onDone).catch(fallback);
        } else fallback();
        function fallback() {
            var ta = document.createElement('textarea');
            ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
            document.body.appendChild(ta); ta.select(); document.execCommand('copy'); document.body.removeChild(ta);
            onDone && onDone();
        }
    }

    function showToast(msg) {
        var existing = document.querySelector('.blog-copied-tooltip');
        if (existing) existing.remove();
        var toast = document.createElement('div');
        toast.className = 'blog-copied-tooltip';
        toast.textContent = msg;
        document.body.appendChild(toast);
        requestAnimationFrame(function () { toast.classList.add('show'); });
        setTimeout(function () { toast.classList.remove('show'); setTimeout(function () { toast.remove(); }, 300); }, 2000);
    }

    // ── Year in footer ──
    var yearEl = document.getElementById('blogYear');
    if (yearEl) yearEl.textContent = new Date().getFullYear();

    // ── Search focus shortcut (/) ──
    document.addEventListener('keydown', function (e) {
        if (e.key === '/' && !e.ctrlKey && !e.metaKey) {
            var active = document.activeElement;
            if (active && (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA')) return;
            e.preventDefault();
            var searchInput = document.querySelector('.blog-search-input');
            if (searchInput) searchInput.focus();
        }
    });

    // ── Reading progress bar (article pages only) ──
    var progress = document.getElementById('blogProgress');
    if (progress && articleContent) {
        var updateProgress = function () {
            var rect = articleContent.getBoundingClientRect();
            var total = articleContent.offsetHeight - window.innerHeight;
            var read = -rect.top;
            var pct = total > 0 ? Math.max(0, Math.min(100, (read / total) * 100)) : 0;
            progress.style.width = pct + '%';
        };
        window.addEventListener('scroll', updateProgress, { passive: true });
        window.addEventListener('resize', updateProgress);
        updateProgress();
    } else if (progress) {
        progress.style.display = 'none';
    }

    // ── Newsletter signup ──
    document.querySelectorAll('.blog-newsletter').forEach(function (box) {
        var form = box.querySelector('form');
        var input = box.querySelector('.blog-newsletter-input');
        var btn = box.querySelector('.blog-newsletter-btn');
        var msg = box.querySelector('.blog-newsletter-msg');
        var endpoint = box.getAttribute('data-endpoint');
        if (!form || !input || !btn || !endpoint) return;
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            var email = input.value.trim();
            if (!email) return;
            btn.disabled = true;
            var origText = btn.textContent;
            btn.textContent = '…';
            fetch(endpoint, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email: email })
            }).then(function (r) { return r.json(); }).then(function (data) {
                btn.disabled = false; btn.textContent = origText;
                if (data && data.success) {
                    form.style.display = 'none';
                    msg.className = 'blog-newsletter-msg success';
                    msg.textContent = data.message || (BLOG_LABELS.newsletterCheck || 'Check your inbox.');
                } else {
                    msg.textContent = (data && data.message) || 'Something went wrong. Try again later.';
                }
            }).catch(function () {
                btn.disabled = false; btn.textContent = origText;
                msg.textContent = 'Something went wrong. Try again later.';
            });
        });
    });

    // ── Reactions ──
    document.querySelectorAll('.blog-reactions').forEach(function (box) {
        var articleId = box.getAttribute('data-article-id');
        if (!articleId) return;
        // Mark already-acted buttons from localStorage
        box.querySelectorAll('button[data-reaction]').forEach(function (btn) {
            var type = btn.getAttribute('data-reaction');
            var key = 'blog_reacted_' + articleId + '_' + type;
            if (localStorage.getItem(key) === '1') btn.classList.add('acted');
            btn.addEventListener('click', function () {
                if (btn.classList.contains('acted')) return;
                btn.disabled = true;
                fetch('/blog/reaction/react'.replace('/blog/', getBlogDir() + '/'), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ article_id: Number(articleId), reaction_type: type })
                }).then(function (r) { return r.json(); }).then(function (data) {
                    btn.disabled = false;
                    if (data && data.success) {
                        localStorage.setItem(key, '1');
                        btn.classList.add('acted');
                        // Update all counts from server response
                        Object.keys(data.counts || {}).forEach(function (k) {
                            var b = box.querySelector('button[data-reaction="' + k + '"] .count');
                            if (b) b.textContent = data.counts[k];
                        });
                        (data.acted || []).forEach(function (k) {
                            var b = box.querySelector('button[data-reaction="' + k + '"]');
                            if (b) b.classList.add('acted');
                        });
                    }
                }).catch(function () { btn.disabled = false; });
            });
        });
    });

    function getBlogDir() {
        // Parse current blog directory from a known link (search form action)
        var sf = document.querySelector('.blog-search');
        if (sf) {
            var action = sf.getAttribute('action') || '';
            return action.replace(/\/search$/, '');
        }
        return '';
    }

    // ── Code block copy buttons ──
    document.querySelectorAll('.blog-article-content pre').forEach(function (pre) {
        if (pre.querySelector('.blog-code-copy')) return;
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'blog-code-copy';
        btn.textContent = BLOG_LABELS.codeCopy || 'Copy';
        btn.addEventListener('click', function () {
            var code = pre.querySelector('code');
            var text = (code ? code.innerText : pre.innerText) || '';
            copyText(text, function () {
                btn.textContent = BLOG_LABELS.codeCopied || 'Copied!';
                btn.classList.add('copied');
                setTimeout(function () {
                    btn.textContent = BLOG_LABELS.codeCopy || 'Copy';
                    btn.classList.remove('copied');
                }, 1500);
            });
        });
        pre.appendChild(btn);
    });
})();
