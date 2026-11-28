document.documentElement.classList.add("js");

const motion = window.matchMedia("(prefers-reduced-motion: reduce)");

// 主题切换（浅色 / 深色）
const themeToggle = document.querySelector("[data-theme-toggle]");
const themeColorMeta = document.querySelector('meta[name="theme-color"]');
const colorSchemeQuery = window.matchMedia("(prefers-color-scheme: dark)");

function applyTheme(theme, persist) {
  document.documentElement.dataset.theme = theme;
  if (themeColorMeta) {
    themeColorMeta.setAttribute("content", theme === "dark" ? "#0b1020" : "#f6f8fc");
  }
  if (themeToggle) {
    const label = theme === "dark" ? "切换到浅色模式" : "切换到深色模式";
    themeToggle.setAttribute("aria-label", label);
    themeToggle.setAttribute("aria-pressed", String(theme === "dark"));
  }
  if (persist) {
    try {
      localStorage.setItem("blog-theme", theme);
    } catch {}
  }
}

applyTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light", false);

themeToggle?.addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  applyTheme(next, true);
});

colorSchemeQuery.addEventListener("change", (event) => {
  try {
    if (localStorage.getItem("blog-theme")) return;
  } catch {}
  applyTheme(event.matches ? "dark" : "light", false);
});

// 全站鲸鱼娘背景透明度控制
const bgToggle = document.querySelector("[data-bg-toggle]");
const bgPopover = document.querySelector("[data-bg-popover]");
const bgRange = document.querySelector("[data-bg-range]");
const bgValue = document.querySelector("[data-bg-value]");
const bgReset = document.querySelector("[data-bg-reset]");

function applyBgOpacity(pct, persist) {
  const clamped = Math.max(0, Math.min(40, Math.round(Number(pct) || 0)));
  document.documentElement.style.setProperty("--bg-opacity", (clamped / 100).toFixed(2));
  if (bgRange) bgRange.value = String(clamped);
  if (bgValue) bgValue.textContent = `${clamped}%`;
  if (persist) {
    try {
      localStorage.setItem("blog-bg-opacity", String(clamped));
    } catch {}
  }
}

if (bgRange && bgValue) {
  let initialPct = 12;
  try {
    const stored = localStorage.getItem("blog-bg-opacity");
    if (stored !== null && stored !== "" && Number.isFinite(Number(stored))) {
      initialPct = Number(stored);
    }
  } catch {}
  applyBgOpacity(initialPct, false);

  bgRange.addEventListener("input", () => applyBgOpacity(bgRange.value, true));
  bgReset?.addEventListener("click", () => applyBgOpacity(12, true));
}

if (bgToggle && bgPopover) {
  const setOpen = (open) => {
    bgPopover.hidden = !open;
    bgToggle.setAttribute("aria-expanded", String(open));
  };
  bgToggle.addEventListener("click", (event) => {
    event.stopPropagation();
    setOpen(bgPopover.hidden);
  });
  document.addEventListener("click", (event) => {
    if (bgPopover.hidden) return;
    if (!bgPopover.contains(event.target) && event.target !== bgToggle) setOpen(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !bgPopover.hidden) setOpen(false);
  });
}

// 进入视口时播放一次，关闭动效或浏览器不支持时仍可直接阅读。
if ("IntersectionObserver" in window && !motion.matches) {
  const reveal = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("is-revealed");
      reveal.unobserve(entry.target);
    }
  }, {threshold: 0.09});
  for (const card of document.querySelectorAll("[data-reveal]")) reveal.observe(card);
}

const hero = document.querySelector("[data-hero]");
if (hero && window.matchMedia("(hover: hover) and (pointer: fine)").matches) {
  let heroFrame = 0;
  function resetPhoto() {
    window.cancelAnimationFrame(heroFrame);
    heroFrame = 0;
    hero.style.removeProperty("--hero-x");
    hero.style.removeProperty("--hero-y");
  }
  // 只移动照片，文字和链接保持原位。每帧最多更新一次。
  hero.addEventListener("pointermove", (event) => {
    if (motion.matches || heroFrame || event.pointerType !== "mouse") return;
    heroFrame = window.requestAnimationFrame(() => {
      const area = hero.getBoundingClientRect();
      hero.style.setProperty("--hero-x", `${((event.clientX - area.left) / area.width - .5) * 13}px`);
      hero.style.setProperty("--hero-y", `${((event.clientY - area.top) / area.height - .5) * 10}px`);
      heroFrame = 0;
    });
  });
  hero.addEventListener("pointerleave", resetPhoto);
  motion.addEventListener("change", resetPhoto);
}

const articleBody = document.querySelector("[data-article-body]");
const readingProgress = document.querySelector("[data-reading-progress]");
if (articleBody && readingProgress) {
  const header = document.querySelector(".site-header");
  let queued = false;
  function updateProgress() {
    queued = false;
    const article = articleBody.getBoundingClientRect();
    const end = Math.max(1, window.scrollY + article.bottom - window.innerHeight);
    const start = Math.max(0, Math.min(window.scrollY + article.top - header.offsetHeight, end - 100));
    const progress = Math.min(1, Math.max(0, (window.scrollY - start) / (end - start)));
    readingProgress.style.setProperty("--reading-progress", progress);
  }
  function scheduleProgress() {
    if (queued) return;
    queued = true;
    window.requestAnimationFrame(updateProgress);
  }
  readingProgress.hidden = false;
  window.addEventListener("scroll", scheduleProgress, {passive: true});
  window.addEventListener("resize", scheduleProgress);
  updateProgress();
}

const articleToc = document.querySelector("[data-article-toc]");
if (articleBody && articleToc) {
  const headings = articleBody.querySelectorAll("h2, h3");
  if (headings.length >= 2) {
    const items = articleToc.querySelector("ol");
    const details = articleToc.querySelector("details");
    const tocLinks = new Map();
    if (details && window.innerWidth < 1080 && headings.length > 5) {
      details.open = false;
    }
    headings.forEach((heading, index) => {
      heading.id = `section-${index + 1}`;
      const row = document.createElement("li");
      const link = document.createElement("a");
      if (heading.tagName === "H3") row.className = "toc-subsection";
      link.href = `#${heading.id}`;
      link.textContent = heading.textContent;
      row.append(link);
      items.append(row);
      tocLinks.set(heading.id, link);

      const anchor = document.createElement("a");
      anchor.className = "heading-anchor";
      anchor.href = `#${heading.id}`;
      anchor.textContent = "#";
      anchor.setAttribute("aria-label", "复制章节链接");
      anchor.addEventListener("click", async (event) => {
        const targetUrl = `${location.origin}${location.pathname}#${heading.id}`;
        if (navigator.clipboard?.writeText) {
          event.preventDefault();
          history.replaceState(null, "", `#${heading.id}`);
          try {
            await navigator.clipboard.writeText(targetUrl);
            anchor.textContent = "✓";
            window.setTimeout(() => { anchor.textContent = "#"; }, 1400);
          } catch {
            anchor.textContent = "#";
          }
        }
      });
      heading.append(anchor);
    });
    articleToc.hidden = false;
    if (location.hash.startsWith("#section-")) document.getElementById(location.hash.slice(1))?.scrollIntoView();

    if ("IntersectionObserver" in window) {
      let currentId = headings[0].id;
      const setActive = (id) => {
        tocLinks.get(currentId)?.classList.remove("is-active");
        currentId = id;
        tocLinks.get(currentId)?.classList.add("is-active");
      };
      setActive(currentId);
      const spy = new IntersectionObserver((entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) setActive(entry.target.id);
        }
      }, {rootMargin: "-88px 0px -65% 0px", threshold: 0});
      headings.forEach((heading) => spy.observe(heading));
    }
  }
}

// 代码块语言徽章与一键复制
for (const pre of document.querySelectorAll(".prose pre")) {
  const code = pre.querySelector("code");
  if (!code || pre.parentElement?.classList.contains("code-block")) continue;
  const match = code.className.match(/language-([a-z0-9+#-]+)/i);
  const lang = match ? match[1] : "code";

  const wrapper = document.createElement("div");
  wrapper.className = "code-block";

  const header = document.createElement("div");
  header.className = "code-block-header";

  const langBadge = document.createElement("span");
  langBadge.className = "code-lang";
  langBadge.textContent = lang;

  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "code-copy";
  copyBtn.textContent = "复制";
  copyBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      copyBtn.textContent = "已复制";
      copyBtn.classList.add("is-copied");
      window.setTimeout(() => {
        copyBtn.textContent = "复制";
        copyBtn.classList.remove("is-copied");
      }, 1800);
    } catch {
      copyBtn.textContent = "请手动复制";
    }
  });

  header.append(langBadge, copyBtn);
  pre.replaceWith(wrapper);
  wrapper.append(header, pre);
}

const nav = document.querySelector(".main-nav");
const menu = document.querySelector("[data-menu]");
menu?.addEventListener("click", () => {
  const open = nav.classList.toggle("is-open");
  menu.setAttribute("aria-expanded", String(open));
});

const dialog = document.querySelector("#search-dialog");
const searchKbd = document.querySelector("[data-search-kbd]");
if (searchKbd && /Mac|iPhone|iPad|iPod/i.test(navigator.platform || "")) {
  searchKbd.textContent = "⌘K";
}

function openSearchDialog() {
  if (!dialog?.showModal) return;
  if (dialog.open) {
    dialog.close();
    return;
  }
  dialog.showModal();
  dialog.querySelector("input")?.focus();
}

if (dialog?.showModal) {
  for (const trigger of document.querySelectorAll("[data-search-open]")) {
    trigger.addEventListener("click", (event) => {
      event.preventDefault();
      openSearchDialog();
    });
  }
  dialog.querySelector("[data-search-close]").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
  });
  document.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      openSearchDialog();
      return;
    }
    if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey) {
      const tag = event.target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || event.target?.isContentEditable) return;
      event.preventDefault();
      openSearchDialog();
    }
  });
}

// 回到顶部按钮
const backToTop = document.querySelector("[data-back-to-top]");
if (backToTop) {
  let topQueued = false;
  const syncTopButton = () => {
    topQueued = false;
    backToTop.hidden = window.scrollY <= 420;
  };
  window.addEventListener("scroll", () => {
    if (topQueued) return;
    topQueued = true;
    window.requestAnimationFrame(syncTopButton);
  }, {passive: true});
  syncTopButton();
  backToTop.addEventListener("click", () => {
    window.scrollTo({top: 0, behavior: motion.matches ? "auto" : "smooth"});
  });
}

// 文章图片灯箱预览
const lightbox = document.querySelector("#image-lightbox");
if (lightbox?.showModal) {
  const lightboxImg = lightbox.querySelector("img");
  const lightboxCaption = lightbox.querySelector("figcaption");
  document.addEventListener("click", (event) => {
    const img = event.target.closest?.(".prose img");
    if (!img) return;
    lightboxImg.src = img.currentSrc || img.src;
    lightboxImg.alt = img.alt || "";
    lightboxCaption.textContent = img.alt || "";
    lightbox.showModal();
  });
  lightbox.querySelector("[data-lightbox-close]")?.addEventListener("click", () => lightbox.close());
  lightbox.addEventListener("click", (event) => {
    if (event.target === lightbox) lightbox.close();
  });
}

for (const button of document.querySelectorAll("[data-preview]")) {
  const field = button.closest(".field");
  const input = field.querySelector("[data-markdown]");
  const result = field.querySelector("[data-preview-result]");
  const form = button.closest("form");
  button.hidden = false;
  button.addEventListener("click", async () => {
    if (!result.hidden) {
      result.hidden = true;
      button.setAttribute("aria-expanded", "false");
      return;
    }
    button.disabled = true;
    try {
      const response = await fetch(form.dataset.previewUrl, {
        method: "POST",
        body: new URLSearchParams({
          body: input.value,
          csrfmiddlewaretoken: form.elements.csrfmiddlewaretoken.value,
        }),
      });
      if (!response.ok || response.redirected) throw new Error("Preview unavailable");
      const preview = await response.json();
      result.innerHTML = preview.html;
      if (!result.textContent.trim() && !result.children.length) result.textContent = "暂无内容。";
    } catch {
      result.textContent = "暂时无法加载预览，请重试。";
    } finally {
      button.disabled = false;
      button.setAttribute("aria-expanded", "true");
      result.hidden = false;
    }
  });
  input.addEventListener("input", () => {
    result.hidden = true;
    button.setAttribute("aria-expanded", "false");
  });
}

// 杂谈点赞无刷新交互
for (const form of document.querySelectorAll("[data-like-form]")) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const btn = form.querySelector("button");
    const countEl = form.querySelector("[data-like-count]");
    try {
      const resp = await fetch(form.getAttribute("action"), {
        method: "POST",
        headers: {"X-Requested-With": "fetch"},
        body: new FormData(form),
      });
      if (resp.status === 401) {
        window.location.href = `/auth/github/login/?next=${encodeURIComponent(window.location.pathname)}`;
        return;
      }
      if (!resp.ok) return;
      const data = await resp.json();
      btn.classList.toggle("is-liked", Boolean(data.liked));
      if (countEl) countEl.textContent = String(data.count);
    } catch {
      form.submit();
    }
  });
}

// 文章评论回复锚点绑定
const commentForm = document.querySelector("[data-comment-form]");
if (commentForm) {
  const parentInput = commentForm.querySelector('input[name="parent_id"]');
  const banner = commentForm.querySelector("[data-reply-banner]");
  const targetName = commentForm.querySelector("[data-reply-target]");
  const cancelBtn = commentForm.querySelector("[data-reply-cancel]");
  const textarea = commentForm.querySelector("textarea");

  for (const btn of document.querySelectorAll("[data-reply-to]")) {
    btn.addEventListener("click", () => {
      if (parentInput) parentInput.value = btn.dataset.replyTo || "";
      if (targetName) targetName.textContent = `@${btn.dataset.replyAuthor || "用户"}`;
      if (banner) banner.hidden = false;
      textarea?.focus();
      commentForm.scrollIntoView({behavior: motion.matches ? "auto" : "smooth", block: "center"});
    });
  }

  cancelBtn?.addEventListener("click", () => {
    if (parentInput) parentInput.value = "";
    if (banner) banner.hidden = true;
  });
}
