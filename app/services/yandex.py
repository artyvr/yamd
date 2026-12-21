from __future__ import annotations

import re
from collections.abc import Callable, Generator, Iterable
from typing import Any
from urllib.parse import urlparse

from yandex_music import Album, Track

from ..schemas import DownloadRequest

TRACK_RE = re.compile(r"track/(\d+)")
ALBUM_RE = re.compile(r"album/(\d+)$")
ARTIST_RE = re.compile(r"artist/(\d+)$")
PLAYLIST_USER_RE = re.compile(r"users/([^/]+)/playlists/(\d+)")
PLAYLIST_RE = re.compile(r"playlists/(.+)$")
FETCH_PAGE_SIZE = 10


def normalize_url_line(line: str) -> str:
    line = line.strip().lstrip("\ufeff")
    if not line:
        return ""
    line = line.strip().strip('"').strip("'")
    if "," in line and line.lower().startswith("http"):
        first = line.split(",", 1)[0].strip().strip('"').strip("'")
        if first.lower().startswith("http"):
            return first
    return line


def extract_urls(payload: Any) -> list[str]:
    candidates: list[str] = []
    single = getattr(payload, "url", "")
    if single and single.strip():
        candidates.append(single.strip())
    candidates.extend(getattr(payload, "urls", None) or [])
    text = getattr(payload, "urls_text", "")
    if text:
        candidates.extend(text.splitlines())

    urls: list[str] = []
    seen: set[str] = set()
    for raw in candidates:
        line = normalize_url_line(raw)
        if not line or line.startswith("#"):
            continue
        if line.lower() in {"url", "urls", "link", "links", "ссылка", "ссылки"}:
            continue
        if line not in seen:
            seen.add(line)
            urls.append(line)
    return urls


def parse_target(url: str) -> dict[str, str]:
    path = urlparse(url).path
    if match := ARTIST_RE.search(path):
        return {"artist_id": match.group(1)}
    if match := ALBUM_RE.search(path):
        return {"album_id": match.group(1)}
    if match := TRACK_RE.search(path):
        return {"track_id": match.group(1)}
    if match := PLAYLIST_USER_RE.search(path):
        return {"playlist_owner": match.group(1), "playlist_kind": match.group(2)}
    if match := PLAYLIST_RE.search(path):
        return {"playlist_id": match.group(1)}
    raise ValueError(f"Не удалось распознать URL: {url}")


def _album_tracks(
    client: Any,
    album_ids: Iterable[Any],
    should_stop: Callable[[], bool],
) -> Generator[Track, None, None]:
    for album_id in album_ids:
        if should_stop():
            return
        album = client.albums_with_tracks(album_id)
        if album and album.volumes:
            for volume in album.volumes:
                for track in volume:
                    if track.albums:
                        track.albums[0].volumes = album.volumes
                    yield track


def collect_tracks(
    client: Any,
    target: dict[str, str],
    req: DownloadRequest,
    log: Callable[[str], None],
    should_stop: Callable[[], bool],
) -> tuple[Iterable[Track], int | None]:
    def album_filter(album: Album) -> bool:
        title = album.title
        if album.id is None or not album.available:
            log(f'Альбом "{title}" недоступен')
        elif getattr(req, "only_music", False) and album.meta_type != "music":
            log(f'Альбом "{title}" пропущен (не музыка)')
        elif (
            getattr(req, "stick_to_artist", False)
            and album.artists
            and album.artists[0].id != int(target["artist_id"])
        ):
            log(f'Альбом "{title}" пропущен (stick-to-artist)')
        else:
            return True
        return False

    total: int | None = None

    if artist_id := target.get("artist_id"):
        def album_ids() -> Generator[int, None, None]:
            nonlocal total
            page = 0
            while not should_stop():
                info = client.artists_direct_albums(artist_id, page)
                if not info:
                    break
                for album in info.albums:
                    if album_filter(album) and album.id:
                        yield album.id
                    elif album.track_count and total is not None:
                        total -= album.track_count
                if pager := info.pager:
                    page = pager.page + 1
                    if pager.per_page * page >= pager.total:
                        break
                else:
                    break

        artist = client.artists(artist_id)[0]
        if counts := artist.counts:
            total = counts.tracks
        log(f"Исполнитель: {artist.name} (треков: {total or 'неизвестно'})")
        return _album_tracks(client, album_ids(), should_stop), total

    if album_id := target.get("album_id"):
        album = client.albums_with_tracks(album_id)
        if album:
            total = album.track_count
            log(f"Альбом: {album.title} (треков: {total or 'неизвестно'})")
        return _album_tracks(client, (album_id,), should_stop), total

    if track_id := target.get("track_id"):
        tracks = client.tracks(track_id)
        if tracks:
            artists = ", ".join(a.name for a in tracks[0].artists if a.name)
            log(f"Трек: {artists} - {tracks[0].title}")
        return tracks, 1

    owner = target.get("playlist_owner")
    kind = target.get("playlist_kind")
    playlist_id = target.get("playlist_id")
    playlist = None
    label = ""
    if owner and kind:
        playlist = client.users_playlists(kind, owner)
        label = f"{owner}/{kind}"
    elif playlist_id:
        label = playlist_id
        if "/" in playlist_id:
            owner, kind = playlist_id.split("/", 1)
            playlist = client.users_playlists(kind, owner)
        else:
            playlists = client.playlists_list(playlist_id)
            playlist = playlists[0] if isinstance(playlists, list) and playlists else None
    if playlist is None:
        raise ValueError("Не удалось получить плейлист")

    total = playlist.track_count
    log(f"Плейлист: {getattr(playlist, 'title', label)} (треков: {total or 'неизвестно'})")

    def playlist_tracks() -> Generator[Track, None, None]:
        tracks = playlist.fetch_tracks()
        for i in range(0, len(tracks), FETCH_PAGE_SIZE):
            if should_stop():
                return
            batch = client.tracks([t.id for t in tracks[i : i + FETCH_PAGE_SIZE]])
            yield from batch

    return playlist_tracks(), total
