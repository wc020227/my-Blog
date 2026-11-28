const studio = document.querySelector("[data-music-studio]");
if (studio) {
  const dataEl = document.getElementById("music-data");
  const localTracks = dataEl ? JSON.parse(dataEl.textContent || "[]") : [];
  const defaultCover = studio.dataset.defaultCover || "/static/whale-girl-avatar.png";
  const searchUrl = studio.dataset.searchUrl;
  const resolveUrl = studio.dataset.resolveUrl;
  const saveUrl = studio.dataset.saveUrl;

  let activeTracks = [...localTracks];
  let currentTrack = null;
  let currentIndex = -1;
  let playMode = "list"; // list | one | shuffle
  let activePlaylist = "";
  let activeSource = "auto";
  let parsedLyrics = [];
  let activeLyricIdx = -1;
  let playRequestSeq = 0;

  const audio = studio.querySelector("[data-audio-element]");
  const queueEl = studio.querySelector("[data-music-queue]");
  const queueHeading = studio.querySelector("[data-queue-heading]");
  const queueCount = studio.querySelector("[data-queue-count]");
  const disc = studio.querySelector("[data-music-disc]");
  const eq = studio.querySelector("[data-music-eq]");
  const coverEl = studio.querySelector("[data-player-cover]");
  const ambientEl = studio.querySelector("[data-player-ambient]");
  const sourceEl = studio.querySelector("[data-player-source]");
  const titleEl = studio.querySelector("[data-player-title]");
  const artistEl = studio.querySelector("[data-player-artist]");
  const noteEl = studio.querySelector("[data-player-note]");
  const statusEl = studio.querySelector("[data-player-status]");
  const lyricsEl = studio.querySelector("[data-player-lyrics]");
  const seekEl = studio.querySelector("[data-player-seek]");
  const timeCurEl = studio.querySelector("[data-time-current]");
  const timeTotalEl = studio.querySelector("[data-time-total]");
  const toggleBtn = studio.querySelector("[data-player-toggle]");
  const playIcon = toggleBtn.querySelector(".icon-play");
  const pauseIcon = toggleBtn.querySelector(".icon-pause");
  const prevBtn = studio.querySelector("[data-player-prev]");
  const nextBtn = studio.querySelector("[data-player-next]");
  const modeBtn = studio.querySelector("[data-player-mode]");
  const volEl = studio.querySelector("[data-player-volume]");
  const searchForm = studio.querySelector("[data-music-search-form]");
  const resetBtn = studio.querySelector("[data-music-reset]");
  const playlistBtns = studio.querySelectorAll("[data-playlist-filter]");
  const sourceBtns = studio.querySelectorAll("[data-source-filter]");
  const hotChips = studio.querySelectorAll("[data-hot-query]");
  const csrfToken = studio.querySelector('input[name="csrfmiddlewaretoken"]')?.value || "";
  const isOwner = studio.dataset.isOwner === "1";

  function formatTime(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${String(secs).padStart(2, "0")}`;
  }

  function setPlayingVisual(playing) {
    disc.classList.toggle("is-playing", playing);
    eq.classList.toggle("is-playing", playing);
    playIcon.hidden = playing;
    pauseIcon.hidden = !playing;
  }

  function setCoverImages(url) {
    const target = url || defaultCover;
    coverEl.src = target;
    if (ambientEl) ambientEl.src = target;
  }

  function parseLrc(raw) {
    if (!raw || typeof raw !== "string") return [];
    const lines = [];
    const timeRe = /\[(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?\]/g;
    for (const rawLine of raw.splitlines ? raw.splitlines() : raw.split(/\r?\n/)) {
      const matches = [...rawLine.matchAll(timeRe)];
      if (!matches.length) continue;
      const text = rawLine.replace(timeRe, "").trim();
      if (!text) continue;
      for (const m of matches) {
        const min = Number(m[1]);
        const sec = Number(m[2]);
        const fracRaw = m[3] || "0";
        const ms = Number(fracRaw) / (fracRaw.length === 3 ? 1000 : fracRaw.length === 2 ? 100 : 10);
        lines.push({time: min * 60 + sec + ms, text});
      }
    }
    lines.sort((a, b) => a.time - b.time);
    return lines;
  }

  function renderLyrics(rawLrc) {
    parsedLyrics = parseLrc(rawLrc);
    activeLyricIdx = -1;
    lyricsEl.replaceChildren();
    if (!parsedLyrics.length) {
      const p = document.createElement("p");
      p.className = "lyric-empty";
      p.textContent = currentTrack ? "暂无同步歌词，静静聆听旋律吧" : "播放歌曲后将在此同步显示滚动歌词";
      lyricsEl.append(p);
      return;
    }
    parsedLyrics.forEach((item, index) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "lyric-line";
      btn.dataset.lyricIndex = String(index);
      btn.textContent = item.text;
      btn.addEventListener("click", () => {
        if (Number.isFinite(audio.duration) && audio.duration > 0) {
          audio.currentTime = item.time;
          if (audio.paused) audio.play().catch(() => {});
        }
      });
      lyricsEl.append(btn);
    });
  }

  function syncLyricHighlight(currentTime) {
    if (!parsedLyrics.length) return;
    let nextIdx = -1;
    for (let i = 0; i < parsedLyrics.length; i += 1) {
      if (currentTime >= parsedLyrics[i].time) nextIdx = i;
      else break;
    }
    if (nextIdx === activeLyricIdx) return;
    if (activeLyricIdx >= 0) {
      lyricsEl.children[activeLyricIdx]?.classList.remove("is-active");
    }
    activeLyricIdx = nextIdx;
    if (activeLyricIdx >= 0) {
      const el = lyricsEl.children[activeLyricIdx];
      if (el) {
        el.classList.add("is-active");
        const top = el.offsetTop - lyricsEl.clientHeight / 2 + el.clientHeight / 2;
        lyricsEl.scrollTo({top: Math.max(0, top), behavior: "smooth"});
      }
    }
  }

  async function resolveTrack(track) {
    if (!track.needs_resolve || track.audio_url) return track;
    const params = new URLSearchParams({
      source: track.remote_source || "netease",
      id: track.remote_id || "",
      pic_id: track.pic_id || track.remote_id || "",
      lyric_id: track.lyric_id || track.remote_id || "",
    });
    const resp = await fetch(`${resolveUrl}?${params.toString()}`);
    const data = await resp.json();
    if (!resp.ok || !data.audio_url) {
      throw new Error(data.error || "该曲目暂无可用音源");
    }
    track.audio_url = data.audio_url;
    if (data.cover_url) track.cover_url = data.cover_url;
    if (data.lyric) track.lyric = data.lyric;
    if (data.br) track.br = data.br;
    track.needs_resolve = false;
    return track;
  }

  function renderQueue() {
    queueEl.replaceChildren();
    queueCount.textContent = `${activeTracks.length} 首`;
    if (!activeTracks.length) {
      const empty = document.createElement("div");
      empty.className = "empty";
      const p = document.createElement("p");
      p.textContent = "歌单里暂无曲目，可以在上方搜索全网歌曲免费收听，或由站主在工作台添加。";
      empty.append(p);
      queueEl.append(empty);
      return;
    }

    activeTracks.forEach((track, idx) => {
      const row = document.createElement("div");
      row.className = "track-row";
      if (currentTrack && currentTrack.id === track.id) {
        row.classList.add("is-playing");
      }

      const playArea = document.createElement("button");
      playArea.type = "button";
      playArea.className = "track-play-btn";
      playArea.addEventListener("click", () => playAt(idx));

      const num = document.createElement("span");
      num.className = "track-index";
      num.textContent = String(idx + 1).padStart(2, "0");

      const meta = document.createElement("div");
      meta.className = "track-info";
      const nameLine = document.createElement("strong");
      nameLine.textContent = track.title;
      const subLine = document.createElement("small");
      subLine.textContent = `${track.artist}${track.album ? ` · ${track.album}` : ""}`;
      meta.append(nameLine, subLine);

      const badge = document.createElement("span");
      badge.className = `status ${track.source === "online" ? "status-active" : "status-public"}`;
      badge.textContent = track.is_preview ? "试听片段" : (track.source_label || track.playlist || "精选");

      const dur = document.createElement("span");
      dur.className = "track-duration muted";
      dur.textContent = track.duration_seconds ? formatTime(track.duration_seconds) : (track.needs_resolve ? "完整" : "--:--");

      playArea.append(num, meta, badge, dur);
      row.append(playArea);

      if (isOwner && track.source === "online") {
        const saveBtn = document.createElement("button");
        saveBtn.type = "button";
        saveBtn.className = "button button-neutral track-save-btn";
        saveBtn.textContent = "收藏到歌单";
        saveBtn.addEventListener("click", async () => {
          saveBtn.disabled = true;
          saveBtn.textContent = "收藏中…";
          try {
            await resolveTrack(track);
            const resp = await fetch(saveUrl, {
              method: "POST",
              body: new URLSearchParams({
                csrfmiddlewaretoken: csrfToken,
                title: track.title,
                artist: track.artist,
                album: track.album || "",
                playlist: "站主精选",
                cover_url: track.cover_url || "",
                audio_url: track.audio_url,
                duration_seconds: String(track.duration_seconds || 0),
              }),
            });
            if (!resp.ok) throw new Error("save failed");
            const data = await resp.json();
            localTracks.unshift(data.track);
            saveBtn.textContent = "已收藏 ✓";
            statusEl.textContent = `已将《${track.title}》收藏到本站歌单。`;
          } catch (err) {
            saveBtn.disabled = false;
            saveBtn.textContent = "收藏到歌单";
            statusEl.textContent = err.message || "收藏失败，请重试。";
          }
        });
        row.append(saveBtn);
      }

      queueEl.append(row);
    });
  }

  function applyTrackUi(track) {
    titleEl.textContent = track.title;
    artistEl.textContent = `${track.artist}${track.album ? ` · ${track.album}` : ""}`;
    noteEl.textContent = track.note || "";
    const badgeParts = [track.source_label || track.playlist || "站主精选"];
    if (track.br) badgeParts.push(`${track.br}K`);
    else if (track.is_preview) badgeParts.push("试听");
    sourceEl.textContent = badgeParts.join(" · ");
    setCoverImages(track.cover_url);
    renderLyrics(track.lyric || "");
  }

  function loadTrack(index) {
    const track = activeTracks[index];
    if (!track) return;
    currentIndex = index;
    currentTrack = track;
    applyTrackUi(track);
    if (track.audio_url) {
      audio.src = track.audio_url;
    } else {
      audio.removeAttribute("src");
      audio.load();
    }
    seekEl.value = 0;
    timeCurEl.textContent = "0:00";
    timeTotalEl.textContent = track.duration_seconds ? formatTime(track.duration_seconds) : "0:00";
    statusEl.textContent = "";
    renderQueue();
  }

  async function playAt(index) {
    if (!activeTracks.length) return;
    const bounded = ((index % activeTracks.length) + activeTracks.length) % activeTracks.length;
    const seq = ++playRequestSeq;
    loadTrack(bounded);
    const track = activeTracks[bounded];

    if (track.needs_resolve && !track.audio_url) {
      statusEl.textContent = "正在解析全网高音质音源与歌词…";
      setPlayingVisual(false);
      try {
        await resolveTrack(track);
        if (seq !== playRequestSeq) return;
        applyTrackUi(track);
        audio.src = track.audio_url;
        statusEl.textContent = "";
      } catch (err) {
        if (seq !== playRequestSeq) return;
        setPlayingVisual(false);
        statusEl.textContent = err.message || "无法解析该歌曲音源，请换一首试试。";
        return;
      }
    }

    audio.play().catch(() => {
      setPlayingVisual(false);
      statusEl.textContent = "浏览器拦截了自动播放，请再次点击播放按钮。";
    });
  }

  function nextTrackIndex() {
    if (!activeTracks.length) return -1;
    if (playMode === "shuffle" && activeTracks.length > 1) {
      let next = Math.floor(Math.random() * activeTracks.length);
      if (next === currentIndex) next = (currentIndex + 1) % activeTracks.length;
      return next;
    }
    return (currentIndex + 1) % activeTracks.length;
  }

  toggleBtn.addEventListener("click", () => {
    if (!activeTracks.length) return;
    if (!currentTrack || (!audio.getAttribute("src") && currentTrack.needs_resolve)) {
      playAt(Math.max(0, currentIndex));
      return;
    }
    if (audio.paused) {
      audio.play().catch(() => {
        statusEl.textContent = "无法播放该音频流，请切换其他曲目。";
      });
    } else {
      audio.pause();
    }
  });

  prevBtn.addEventListener("click", () => {
    if (!activeTracks.length) return;
    playAt(currentIndex <= 0 ? activeTracks.length - 1 : currentIndex - 1);
  });

  nextBtn.addEventListener("click", () => {
    const idx = nextTrackIndex();
    if (idx >= 0) playAt(idx);
  });

  modeBtn.addEventListener("click", () => {
    const order = ["list", "one", "shuffle"];
    const labels = {list: "列表循环", one: "单曲循环", shuffle: "随机播放"};
    playMode = order[(order.indexOf(playMode) + 1) % order.length];
    modeBtn.title = `播放模式：${labels[playMode]}`;
    statusEl.textContent = `播放模式已切换为：${labels[playMode]}`;
  });

  audio.volume = Number(volEl.value);
  volEl.addEventListener("input", () => {
    audio.volume = Number(volEl.value);
  });

  audio.addEventListener("play", () => setPlayingVisual(true));
  audio.addEventListener("pause", () => setPlayingVisual(false));
  audio.addEventListener("ended", () => {
    if (playMode === "one") {
      audio.currentTime = 0;
      audio.play().catch(() => {});
    } else {
      const idx = nextTrackIndex();
      if (idx >= 0) playAt(idx);
    }
  });
  audio.addEventListener("loadedmetadata", () => {
    if (Number.isFinite(audio.duration) && audio.duration > 0) {
      timeTotalEl.textContent = formatTime(audio.duration);
    }
  });
  audio.addEventListener("timeupdate", () => {
    if (!Number.isFinite(audio.duration) || audio.duration <= 0) return;
    seekEl.value = String((audio.currentTime / audio.duration) * 100);
    timeCurEl.textContent = formatTime(audio.currentTime);
    syncLyricHighlight(audio.currentTime);
  });
  audio.addEventListener("error", () => {
    setPlayingVisual(false);
    if (audio.getAttribute("src")) {
      statusEl.textContent = "该曲目音频流加载受限，建议切换音源或点击下一首。";
    }
  });

  seekEl.addEventListener("input", () => {
    if (!Number.isFinite(audio.duration) || audio.duration <= 0) return;
    audio.currentTime = (Number(seekEl.value) / 100) * audio.duration;
  });

  async function runSearch(query) {
    if (!query) {
      resetBtn.click();
      return;
    }
    statusEl.textContent = `正在全网搜索「${query}」…`;
    try {
      const params = new URLSearchParams({q: query, source: activeSource});
      const resp = await fetch(`${searchUrl}?${params.toString()}`);
      if (!resp.ok) throw new Error("search failed");
      const data = await resp.json();
      activeTracks = data.tracks || [];
      queueHeading.textContent = `搜索结果：「${query}」`;
      resetBtn.hidden = false;
      statusEl.textContent = data.online_unavailable
        ? "在线音源暂不可达，已为你展示站内匹配曲目。"
        : (activeTracks.length ? `找到 ${activeTracks.length} 首曲目，点击任意一首即可免费播放。` : "未找到匹配歌曲，试试切换音源或关键词。");
      renderQueue();
    } catch {
      statusEl.textContent = "搜索失败，请稍后重试。";
    }
  }

  for (const btn of sourceBtns) {
    btn.addEventListener("click", () => {
      activeSource = btn.dataset.sourceFilter || "auto";
      for (const item of sourceBtns) {
        if (item === btn) item.setAttribute("aria-current", "true");
        else item.removeAttribute("aria-current");
      }
      const q = searchForm.elements.q.value.trim();
      if (q) runSearch(q);
    });
  }

  for (const chip of hotChips) {
    chip.addEventListener("click", () => {
      const q = chip.dataset.hotQuery || "";
      searchForm.elements.q.value = q;
      runSearch(q);
    });
  }

  for (const btn of playlistBtns) {
    btn.addEventListener("click", () => {
      activePlaylist = btn.dataset.playlistFilter || "";
      for (const item of playlistBtns) {
        if (item === btn) item.setAttribute("aria-current", "true");
        else item.removeAttribute("aria-current");
      }
      resetBtn.hidden = true;
      activeTracks = activePlaylist
        ? localTracks.filter((item) => (item.playlist || "站主精选") === activePlaylist)
        : [...localTracks];
      queueHeading.textContent = activePlaylist ? `歌单：${activePlaylist}` : "精选歌单";
      renderQueue();
    });
  }

  resetBtn.addEventListener("click", () => {
    searchForm.elements.q.value = "";
    resetBtn.hidden = true;
    activeTracks = activePlaylist
      ? localTracks.filter((item) => (item.playlist || "站主精选") === activePlaylist)
      : [...localTracks];
    queueHeading.textContent = activePlaylist ? `歌单：${activePlaylist}` : "精选歌单";
    statusEl.textContent = "";
    renderQueue();
  });

  searchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    runSearch(searchForm.elements.q.value.trim());
  });

  document.addEventListener("keydown", (event) => {
    if (event.code !== "Space") return;
    const tag = event.target?.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || tag === "BUTTON" || event.target?.isContentEditable) return;
    event.preventDefault();
    toggleBtn.click();
  });

  if (activeTracks.length) {
    loadTrack(0);
  } else {
    renderQueue();
  }
}
