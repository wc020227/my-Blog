import json
import logging
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db.models import Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from .models import Track
from .views import owner, owner_required

logger = logging.getLogger(__name__)
_URL_VALIDATOR = URLValidator(schemes=["http", "https"])
_GDSTUDIO_API = "https://music-api.gdstudio.xyz/api.php"
_GDSTUDIO_SOURCES = {
    "netease": "网易云",
    "kuwo": "酷我",
    "joox": "JOOX",
}


def _normalize_media_url(url):
    value = str(url or "").strip()
    if value.startswith("http://") and "music.126.net" in value:
        return "https://" + value[len("http://"):]
    return value[:500]


def _serialize_track(track):
    return {
        "id": f"local-{track.pk}",
        "db_id": track.pk,
        "title": track.title,
        "artist": track.artist,
        "album": track.album,
        "playlist": track.playlist or "站主精选",
        "cover_url": track.cover_url,
        "audio_url": track.stream_url,
        "duration_seconds": track.duration_seconds,
        "note": track.note,
        "source": "local",
        "source_label": track.playlist or "站主精选",
        "is_preview": False,
        "needs_resolve": False,
    }


def _client_ip(request):
    address = request.META.get("REMOTE_ADDR", "local")
    if settings.USE_REVERSE_PROXY:
        address = request.META.get("HTTP_X_REAL_IP", address)
    return address


def _bump_rate_limit(key, limit=30, timeout=60):
    cache.add(key, 0, timeout)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.add(key, 1, timeout)
        count = 1
    return count <= limit


def _fetch_json(url, timeout=8):
    req = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) LiubaiMusic/2.0",
            "Accept": "application/json",
        },
    )
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _search_gdstudio(query, source="netease", limit=18):
    if source not in _GDSTUDIO_SOURCES:
        source = "netease"
    params = urlencode({
        "types": "search",
        "source": source,
        "name": query,
        "count": limit,
        "pages": 1,
    })
    data = _fetch_json(f"{_GDSTUDIO_API}?{params}")
    if not isinstance(data, list):
        return []
    label = _GDSTUDIO_SOURCES[source]
    results = []
    for item in data:
        if not isinstance(item, dict):
            continue
        track_id = str(item.get("id") or "").strip()
        if not track_id:
            continue
        artists = item.get("artist")
        if isinstance(artists, list):
            artist_text = " / ".join(str(a).strip() for a in artists if str(a).strip())
        else:
            artist_text = str(artists or "未知歌手").strip()
        results.append({
            "id": f"{source}-{track_id}",
            "db_id": None,
            "remote_id": track_id,
            "pic_id": str(item.get("pic_id") or track_id),
            "lyric_id": str(item.get("lyric_id") or track_id),
            "remote_source": str(item.get("source") or source),
            "title": str(item.get("name") or "未知曲目")[:160],
            "artist": (artist_text or "未知歌手")[:140],
            "album": str(item.get("album") or "")[:140],
            "playlist": f"全网 · {label}",
            "cover_url": "",
            "audio_url": "",
            "duration_seconds": 0,
            "note": f"免费全网音源（{label}）· 点击即时解析播放",
            "source": "online",
            "source_label": label,
            "is_preview": False,
            "needs_resolve": True,
        })
    return results


def _search_itunes(query, limit=15):
    params = urlencode({
        "term": query,
        "media": "music",
        "entity": "song",
        "limit": limit,
        "country": "cn",
    })
    data = _fetch_json(f"https://itunes.apple.com/search?{params}")
    results = []
    for item in data.get("results", []):
        preview = item.get("previewUrl") or ""
        if not preview:
            continue
        artwork = (item.get("artworkUrl100") or "").replace("100x100bb", "300x300bb")
        results.append({
            "id": f"itunes-{item.get('trackId', len(results))}",
            "db_id": None,
            "title": (item.get("trackName") or "未知曲目")[:160],
            "artist": (item.get("artistName") or "未知歌手")[:140],
            "album": (item.get("collectionName") or "")[:140],
            "playlist": "iTunes 试听",
            "cover_url": artwork[:500],
            "audio_url": preview[:500],
            "duration_seconds": max(0, int((item.get("trackTimeMillis") or 0) // 1000)),
            "note": "iTunes 试听片段",
            "source": "online",
            "source_label": "iTunes",
            "is_preview": True,
            "needs_resolve": False,
        })
    return results


def _search_custom_music_api(query):
    base = settings.BLOG_MUSIC_API_URL
    if not base:
        return []
    url = f"{base}{quote(query)}" if ("=" in base or base.endswith("/")) else f"{base}?q={quote(query)}"
    data = _fetch_json(url)
    items = data.get("tracks") or data.get("results") or []
    results = []
    for index, item in enumerate(items[:18]):
        audio = item.get("audio_url") or item.get("url") or ""
        if not audio:
            continue
        results.append({
            "id": f"custom-{index}-{item.get('id', index)}",
            "db_id": None,
            "title": str(item.get("title") or "未知曲目")[:160],
            "artist": str(item.get("artist") or "未知歌手")[:140],
            "album": str(item.get("album") or "")[:140],
            "playlist": "自定义曲库",
            "cover_url": str(item.get("cover_url") or "")[:500],
            "audio_url": str(audio)[:500],
            "duration_seconds": max(0, int(item.get("duration_seconds") or 0)),
            "note": str(item.get("note") or "自定义全网曲库")[:240],
            "source": "online",
            "source_label": "自定义源",
            "is_preview": bool(item.get("is_preview", False)),
            "needs_resolve": False,
        })
    return results


@require_safe
def music_page(request):
    tracks = list(Track.objects.filter(is_public=True))
    playlists = []
    seen = set()
    for item in tracks:
        name = item.playlist or "站主精选"
        if name not in seen:
            seen.add(name)
            playlists.append(name)
    serialized = [_serialize_track(item) for item in tracks if item.stream_url]
    return render(request, "journal/music.html", {
        "tracks": tracks,
        "playlists": playlists,
        "tracks_payload": serialized,
    })


@never_cache
@require_safe
def track_audio(request, pk):
    qs = Track.objects.all() if owner(request.user) else Track.objects.filter(is_public=True)
    track = get_object_or_404(qs, pk=pk)
    if not track.audio_file:
        raise Http404
    suffix = Path(track.audio_file.name).suffix.lower()
    mime_types = {
        ".mp3": "audio/mpeg",
        ".m4a": "audio/mp4",
        ".ogg": "audio/ogg",
        ".wav": "audio/wav",
    }
    content_type = mime_types.get(suffix, "application/octet-stream")
    try:
        return FileResponse(track.audio_file.open("rb"), content_type=content_type)
    except FileNotFoundError as error:
        raise Http404 from error


@require_safe
def music_search_api(request):
    query = request.GET.get("q", "").strip()[:100]
    source = request.GET.get("source", "auto").strip().lower()
    if source not in ("auto", "netease", "kuwo", "joox", "itunes"):
        source = "auto"
    if not _bump_rate_limit(f"music-search:{_client_ip(request)}", limit=30, timeout=60):
        return JsonResponse({"error": "搜索过于频繁，请稍后再试。"}, status=429)

    local_qs = Track.objects.filter(is_public=True)
    if query:
        local_qs = local_qs.filter(
            Q(title__icontains=query)
            | Q(artist__icontains=query)
            | Q(album__icontains=query)
            | Q(playlist__icontains=query)
        )
    tracks = [_serialize_track(item) for item in local_qs[:20] if item.stream_url]
    online_unavailable = False

    if query:
        online = []
        if settings.BLOG_MUSIC_API_URL:
            try:
                online = _search_custom_music_api(query)
            except (URLError, TimeoutError, ValueError, OSError) as error:
                logger.warning("Custom music search failed: %s", type(error).__name__)
                online_unavailable = True
        elif source == "itunes":
            try:
                online = _search_itunes(query)
            except (URLError, TimeoutError, ValueError, OSError) as error:
                logger.warning("iTunes search failed: %s", type(error).__name__)
                online_unavailable = True
        elif source in _GDSTUDIO_SOURCES:
            try:
                online = _search_gdstudio(query, source=source)
            except (URLError, TimeoutError, ValueError, OSError) as error:
                logger.warning("GDStudio(%s) search failed: %s", source, type(error).__name__)
                online_unavailable = True
        else:
            # auto 模式：依次尝试网易云、酷我完整版聚合音源，不可达时回退到 iTunes
            for candidate in ("netease", "kuwo"):
                try:
                    online = _search_gdstudio(query, source=candidate)
                    if online:
                        break
                except (URLError, TimeoutError, ValueError, OSError) as error:
                    logger.warning("GDStudio(%s) search failed: %s", candidate, type(error).__name__)
            if not online:
                try:
                    online = _search_itunes(query)
                except (URLError, TimeoutError, ValueError, OSError) as error:
                    logger.warning("Fallback iTunes search failed: %s", type(error).__name__)
                    online_unavailable = True
        tracks.extend(online)

    return JsonResponse({
        "query": query,
        "source": source,
        "tracks": tracks,
        "online_unavailable": online_unavailable,
    })


@require_safe
def music_resolve_api(request):
    source = request.GET.get("source", "").strip().lower()
    track_id = request.GET.get("id", "").strip()[:80]
    pic_id = request.GET.get("pic_id", "").strip()[:80] or track_id
    lyric_id = request.GET.get("lyric_id", "").strip()[:80] or track_id
    if source not in _GDSTUDIO_SOURCES or not track_id:
        return JsonResponse({"error": "无效的音源参数。"}, status=400)
    if not _bump_rate_limit(f"music-resolve:{_client_ip(request)}", limit=45, timeout=60):
        return JsonResponse({"error": "请求过于频繁，请稍后再试。"}, status=429)

    cache_key = f"music-resolve:{source}:{track_id}:{pic_id}:{lyric_id}"
    if cached := cache.get(cache_key):
        return JsonResponse(cached)

    audio_url = ""
    chosen_br = "320"
    for br in ("320", "192", "128"):
        try:
            url_data = _fetch_json(
                f"{_GDSTUDIO_API}?{urlencode({'types': 'url', 'source': source, 'id': track_id, 'br': br})}"
            )
            candidate = _normalize_media_url(url_data.get("url") if isinstance(url_data, dict) else "")
            if candidate:
                audio_url = candidate
                chosen_br = str(url_data.get("br") or br)
                break
        except (URLError, TimeoutError, ValueError, OSError) as error:
            logger.warning("GDStudio url(%s,%s,%s) failed: %s", source, track_id, br, type(error).__name__)

    if not audio_url:
        return JsonResponse({"error": "该歌曲暂无免费可用音源，请换一个音源或搜索其他版本。"}, status=404)

    cover_url = ""
    try:
        pic_data = _fetch_json(
            f"{_GDSTUDIO_API}?{urlencode({'types': 'pic', 'source': source, 'id': pic_id, 'size': 500})}",
            timeout=5,
        )
        if isinstance(pic_data, dict):
            cover_url = _normalize_media_url(pic_data.get("url") or "")
    except (URLError, TimeoutError, ValueError, OSError):
        pass

    lyric = ""
    tlyric = ""
    try:
        lrc_data = _fetch_json(
            f"{_GDSTUDIO_API}?{urlencode({'types': 'lyric', 'source': source, 'id': lyric_id})}",
            timeout=5,
        )
        if isinstance(lrc_data, dict):
            lyric = str(lrc_data.get("lyric") or "")
            tlyric = str(lrc_data.get("tlyric") or "")
    except (URLError, TimeoutError, ValueError, OSError):
        pass

    payload = {
        "audio_url": audio_url,
        "cover_url": cover_url,
        "lyric": lyric,
        "tlyric": tlyric,
        "br": chosen_br,
    }
    cache.set(cache_key, payload, 600)
    return JsonResponse(payload)


@owner_required
@require_POST
def desk_save_online_track(request):
    title = request.POST.get("title", "").strip()[:160]
    artist = request.POST.get("artist", "").strip()[:140]
    album = request.POST.get("album", "").strip()[:140]
    playlist = request.POST.get("playlist", "").strip()[:60] or "站主精选"
    cover_url = _normalize_media_url(request.POST.get("cover_url", ""))
    audio_url = _normalize_media_url(request.POST.get("audio_url", ""))
    try:
        duration_seconds = max(0, int(request.POST.get("duration_seconds") or 0))
    except ValueError:
        duration_seconds = 0

    if not title or not artist or not audio_url:
        return JsonResponse({"error": "曲目名称、歌手和音频链接不能为空。"}, status=400)
    try:
        _URL_VALIDATOR(audio_url)
        if cover_url:
            _URL_VALIDATOR(cover_url)
    except ValidationError:
        return JsonResponse({"error": "音频或封面链接格式不正确。"}, status=400)

    track = Track.objects.create(
        title=title,
        artist=artist,
        album=album,
        playlist=playlist,
        cover_url=cover_url,
        audio_url=audio_url,
        duration_seconds=duration_seconds,
        note="来自全网音乐搜索收藏",
        is_public=True,
    )
    return JsonResponse({"saved": True, "id": track.pk, "track": _serialize_track(track)})
