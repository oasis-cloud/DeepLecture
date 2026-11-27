# DeepLecture

在本机把一节课程视频变成可以跟着画面学的材料：文稿、幻灯片和练习。文稿、幻灯片和回答里的时间码都能跳回那一秒。

时间戳笔记、划选再问、错题本、掌握程度，以及长视频先出大纲，这些用法参考了 [DeepTutor](https://github.com/HKUDS/DeepTutor)。DeepLecture 是本地课程视频工具，不是 DeepTutor 的分支。

[English](README.md)

## 网页版

需要 Python 3.11 和 ffmpeg。yt-dlp 会随依赖一起安装。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.main
```

打开 <http://127.0.0.1:8765>。

已经订阅 Cursor、不想再买一家模型接口时：

```bash
pip install -r requirements-optional.txt
```

`cursor-sdk` 调用 Cursor。`faster-whisper` 在本机转写。Cursor 没有单独的语音接口，所以选 Cursor 时默认走本地转写；视频自带字幕时直接用字幕。

## 三个安装包

安装包打开的是同一套本机网页。课程放在用户目录的 `DeepLecture` 文件夹里，换包不会清掉已下载的课。ffmpeg 仍要装在系统里。

| 安装包 | 构建环境 |
| --- | --- |
| [macOS Apple Silicon](.github/workflows/package.yml) | `macos-14` |
| [macOS Intel](.github/workflows/package.yml) | `macos-13` |
| [Windows x64](.github/workflows/package.yml) | `windows-latest` |

运行 `packages` 工作流，或推送 `v*` 标签。从那次构建下载 zip。还没有 GitHub Release 时，上面的链接指向构建说明。

## 模型来源

- **Cursor 账号。** 在 [Cursor Dashboard 的 API Keys](https://cursor.com/dashboard) 创建用户密钥。用量和 IDE 共用订阅，记录里标成 SDK。
- **OpenAI 兼容接口。** 填写地址、密钥和模型名。有向量模型时，检索会把关键词和向量融合；没有就只用全文检索。

密钥写在本机 `data/settings.json`，或放在环境变量里。环境变量优先。

| 变量 | 作用 |
| --- | --- |
| `LLM_PROVIDER` | `cursor` 或 `openai` |
| `CURSOR_API_KEY` / `CURSOR_MODEL` | Cursor 用户密钥和模型，默认 `composer-2.5` |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` / `LLM_VISION_MODEL` | 兼容接口 |
| `EMBEDDING_MODEL` | 可选向量模型 |
| `ASR_MODE` | `auto`、`local` 或 `api` |
| `WHISPER_MODEL` | 本地转写模型，默认 `small` |
| `UI_LANGUAGE` | `zh` 或 `en` |
| `RESPONSE_LANGUAGE` | 模型书写语言，`zh` 或 `en` |

界面语言和回答语言分开设置，和 DeepTutor 一样。这一版只有完整的中文和英文。缺翻译时回退英文。

## 上一节课

1. 粘贴任意 `http` 或 `https` 视频链接，或上传 mp4、mkv、webm、mov。哔哩哔哩、YouTube 以及其他 yt-dlp 支持的站点走同一步下载。需要登录的视频，选择你已经登录的浏览器。Cookie 留在本机。
2. 流水线会下载（本地已有则跳过）、转写、抽帧、看画面、整理大纲。超过 15 分钟会停下来等你确认章节。页面写出预计还要调用多少次。中途停掉再开会从已保存的步骤继续。
3. 打开课程。左边是视频，右边是文稿、幻灯片、练习、对话和笔记。点时间码就跳到那一秒。
4. 划选文字，点「针对这段问」。笔记记在当前进度，也会进入知识库。
5. 导出 PPTX。时间码链回学习页。
6. 知识库可以搜索，也可以针对一门课或全部课对话。答错的题会在 1 天、3 天、7 天后再次出现。知识点会记成未知、不稳或会了。

课程文件在 `data/{编号}/`，知识库在 `data/kb.sqlite`。重跑同一集时会换掉模型生成的片段，笔记、错题和掌握记录会留下。

## 边界

只处理你自己能看的视频。下载若提示要登录，就改用浏览器 Cookie，而不是绕过限制。这一版是文字对话，不做语音、多用户和知识图谱。
