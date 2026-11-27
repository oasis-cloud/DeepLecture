# DeepLecture

Turn a lecture video on your own computer into notes, slides, and questions you can study beside the video. Timestamps in the notes, slides, and answers jump back to that second.

The learning ideas — timestamped notes, ask about a selection, a wrong-answer book, mastery, and an outline before a long video — follow [DeepTutor](https://github.com/HKUDS/DeepTutor). DeepLecture is a local lecture tool, not a fork of DeepTutor.

[中文说明](README_zh.md)

## Use it on the web

You need Python 3.11 and ffmpeg. yt-dlp is installed with the Python dependencies.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.main
```

Open <http://127.0.0.1:8765>.

If you already pay for Cursor and do not want a second model bill:

```bash
pip install -r requirements-optional.txt
```

`cursor-sdk` calls Cursor. `faster-whisper` transcribes on this machine. Cursor has no separate speech API, so that source uses local transcription unless the video already has subtitles.

## Download a package

The three packages open the same local page. Lectures stay in your home `DeepLecture` folder, so replacing the app does not delete them. ffmpeg still has to be installed on the system.

| Package | Where it is built |
| --- | --- |
| [macOS Apple Silicon](.github/workflows/package.yml) | `macos-14` |
| [macOS Intel](.github/workflows/package.yml) | `macos-13` |
| [Windows x64](.github/workflows/package.yml) | `windows-latest` |

Run the `packages` workflow, or push a `v*` tag. Download the zip from that run. Until a GitHub Release exists, those links point at the workflow that builds them.

## Models

Pick a source on the home page.

- **Cursor account.** Create a user key under [Cursor Dashboard → API Keys](https://cursor.com/dashboard). Usage shares the IDE subscription and is tagged SDK.
- **OpenAI-compatible API.** Set the base URL, key, and model names. If an embedding model is set, search mixes keywords and vectors. Otherwise search is full text only.

Keys stay in `data/settings.json` or in the environment. Environment values win.

| Variable | Role |
| --- | --- |
| `LLM_PROVIDER` | `cursor` or `openai` |
| `CURSOR_API_KEY` / `CURSOR_MODEL` | Cursor user key and model, default `composer-2.5` |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` / `LLM_VISION_MODEL` | Compatible API |
| `EMBEDDING_MODEL` | Optional embeddings |
| `ASR_MODE` | `auto`, `local`, or `api` |
| `WHISPER_MODEL` | Local transcript model, default `small` |
| `UI_LANGUAGE` | `zh` or `en` |
| `RESPONSE_LANGUAGE` | Language the model writes in, `zh` or `en` |

Interface language and reply language are separate, the same way DeepTutor splits them. This version ships complete Chinese and English. Missing strings fall back to English.

## A lecture

1. Paste any `http` or `https` video link, or upload an mp4, mkv, webm, or mov file. Bilibili, YouTube, and other sites yt-dlp supports all use the same download step. For a login-only video, choose the browser you are already signed in to. Cookies stay on this machine.
2. The pipeline downloads (or skips that when the file is already here), transcribes, grabs frames, describes them, and drafts an outline. A video longer than 15 minutes waits until you confirm the chapters. The page shows how many model calls are still expected. Stopping and starting again continues from the saved step.
3. Open the lecture. The video is on the left. Notes, slides, quiz, chat, and your own notes are on the right. A timestamp seeks the video.
4. Select text and choose “Ask about this”. Notes are stored at the current time and enter the library.
5. Export PPTX. Each timestamp links back to the lecture page.
6. Search the library, or chat with one lecture or all of them. A wrong answer comes back after 1, 3, and 7 days. A point is marked unknown, unsteady, or known.

Files for a lecture live in `data/{id}/`. The library is `data/kb.sqlite`. Running the same lecture again replaces model-written chunks and keeps notes, wrong answers, and mastery.

## Limits

Only process videos you are allowed to watch. If a download asks for a login, use the browser cookies. Do not bypass a restriction. This version is text chat: no voice, no accounts, and no knowledge graph.
