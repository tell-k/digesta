# digesta

English | [日本語](README.ja.md)

An [Agent Skill](https://agentskills.io/) that turns a meeting or study-session recording and its transcript into minutes, a graphic recording, and a digest video. The name is Latin for "things arranged and summarized".

- **Minutes**: decisions, action items, and the key points of each talk or agenda item
  - Markdown, optionally docx (`<name>_summary.md`)
- **Graphic recording**: a one-page visual summary
  - PNG (`<name>_graphic_4k.png`, `_1920.png`)
- **Digest video**: a few minutes of clips in the speakers' own voices, with subtitles, narrated title/recap cards, and background music
  - mp4 (`<name>_digest.mp4`, 1920x1080)
  - Subtitles as SRT / VTT next to the mp4 (`<name>_digest.srt`, `.vtt`), with the same text and timing as the burned-in subtitles, for uploading to YouTube and the like
- **Vertical shorts** (on request): a scene from the recording as a 1080x1920 video, either with the slide above the speaker or cropped to follow the speaker's face, with captions that change color as the words are spoken (`<name>_short_<scene>.mp4`)
- **Slide deck** (on request): a handout with the summary, the evidence for each point, and decisions and action items
  - A pptx whose text, tables and shapes stay editable in PowerPoint, plus a PDF (`<name>_deck.pptx`, `.pdf`)

> **Note:** digesta is built for Japanese meetings. The skill instructions, the generated minutes, subtitles, narration, and the script messages are in Japanese.

Styles (switch with the `style` setting; the same content can be re-rendered in another style):

- `doodle`: hand-drawn, with characters (for study sessions)
- `business`: white background, sans-serif, straight lines, no characters (for meetings and reports)
- `pop`: colorful minutes-style layout; character illustrations are generated with Gemini
- `mono`: yellow, black and gray only
- `breeze`: business-like but brighter and more casual; pale blue-gray background, white rounded panels, yellow highlighter, rounded sans-serif, no characters
- `civic`: clean, public-briefing look; white with a single deep blue and warm beige panels, Noto Sans JP, no characters. Colors and type are based on the Digital Agency Design System (DADS) of Japan (source: https://design.digital.go.jp/dads/, adapted by digesta; not made by the Digital Agency)
- `cozy`: soft, diagram-like look; cream paper, thick black rounded outlines, extra-bold sans-serif, yellow / mint / light blue / navy panels, flat outlined pictograms and characters (SVG line art).
- `sorbet`: bright and light; pale pink paper, coral / amber / sky-blue accents with dark gray text, bold sans-serif, three small colored dots, a thin rule under headings, tinted boxes with colored number tiles; line pictograms, no characters.
- `lilac`: clean and easy to read; pale blue-violet background with large rounded white cards, dark navy text with a single lilac-purple accent, the part of a heading after the Japanese comma in purple, purple number tiles, pale purple boxes and one filled purple box for the conclusion; line pictograms, no characters.

The same fictional study session (`skills/digesta/assets/examples/study/`) as a graphic recording in each style (sources: `previews/<style>.html`; doodle: `examples/study/grareco.html`):

| doodle | business |
|---|---|
| ![doodle](previews/doodle.png) | ![business](previews/business.png) |
| **pop** | **mono** |
| ![pop](previews/pop.png) | ![mono](previews/mono.png) |
| **breeze** (a fictional product meeting, `previews/breeze.html`) | **civic** (the same meeting, `previews/civic.html`) |
| ![breeze](previews/breeze.png) | ![civic](previews/civic.png) |
| **cozy** (the same meeting, `previews/cozy.html`) | **sorbet** (the same meeting, `previews/sorbet.html`) |
| ![cozy](previews/cozy.png) | ![sorbet](previews/sorbet.png) |
| **lilac** (the same meeting, `previews/lilac.html`) | |
| ![lilac](previews/lilac.png) | |

Rebuilding:

- Everything is kept as editable text (minutes, narration script, cut list, rules)
- Edit the text and run the same command again; only the affected parts are rebuilt

## Architecture

![Architecture diagram. The numbers follow the flow from a request to the finished deliverables](docs/img/architecture.svg)

The numbers follow the flow from naming a meeting to getting the minutes, the graphic recording and the video.

| No. | Flow | What happens |
|---|---|---|
| 1 | You → agent | Name the meeting folder and what to make (minutes, image, video, slide deck) |
| 2 | Meeting folder → import | The transcript is converted, and audio and a contact sheet of frames are taken from the recording. Without a transcript, faster-whisper transcribes on your machine |
| 3 | Import → agent | The agent reads the transcript and looks at the frames |
| 4 | Agent → source texts | Minutes, graphic recording, cut list, narration script and so on are written to `digest/` |
| 5 | Source texts → build | `digest.py` builds what you asked for. For a video, it also reads the clips from the recording |
| 6 | Build ⇄ Gemini API | For videos only: the narration script and the music prompt are sent, audio comes back |
| 7 | Build → output | Minutes, images, video and slide deck are written to `output/` |
| 8 | Output → agent | The agent checks figures and names, text in the image, narration readings and clip boundaries, then reports |

Reading the diagram:

- The recording is processed on your machine and is not sent to the Gemini API. The transcript and frames the agent reads do go to that agent's model provider.
- Step 6 runs only with `external_api: allow`. With `deny`, macOS speech is used and there is no BGM. With `allow`, the synthesized narration is also sent in step 8 to check its readings.
- The dashed line is for later changes. Edit the texts and rebuild, and only the changed parts are redone.
- Not shown: characters for the `pop` style and the wipe are also generated with Gemini. See "External services" for what is sent.

## Requirements

### Required

- **An agent that supports Agent Skills**
  - Tested with [Claude Code](https://code.claude.com/); Codex and others should work (they need to run shell commands and read images)
- **macOS**
  - The only tested OS (Intel and Apple silicon). Linux may work but is untested
  - Narration with `say` is macOS-only
- **[uv](https://docs.astral.sh/uv/)** (`brew install uv`)
  - Runs the Python scripts; their dependencies (PyYAML, Playwright, Pillow, faster-whisper, imageio-ffmpeg) are installed automatically
- **[ffmpeg](https://ffmpeg.org/)** (`brew install ffmpeg`)
  - Audio/video processing
  - Homebrew's build lacks libass, which burned-in subtitles need. In that case digesta uses the ffmpeg bundled with imageio-ffmpeg, which uv installs automatically, so no extra setup is needed
- **Gemini API key**
  - Narration (Gemini TTS) and background music (Lyria). Lyria needs a key with billing enabled
  - Without it: set `external_api: deny` (narration with macOS `say`, no BGM), or `narration: voicevox` / `bgm: none`
  - Not needed for minutes or the graphic recording. Setup: step 1 of "Usage"

### Optional

- **[pandoc](https://pandoc.org/)** (`brew install pandoc`)
  - Importing docx transcripts (e.g. Gemini notes, Teams transcripts) and exporting minutes as docx
- **[LibreOffice](https://www.libreoffice.org/)** (`brew install --cask libreoffice`)
  - PDF output of the slide deck. Without it, only the pptx is written
- **Docker + [VOICEVOX engine](https://voicevox.hiroshiba.jp/)**
  - Local Japanese narration (`narration: voicevox`; a credit line is required)
  - Install: `docker run -d --name voicevox_digesta -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-latest`

## Installation

- digesta is a standard Agent Skill (`skills/digesta/SKILL.md`), so it works with Claude Code, Codex, and other agents that support skills
- Install it only one way per agent; with both, Claude Code shows two copies of the skill

### Any agent: `npx skills`

With the [skills CLI](https://github.com/vercel-labs/skills):

```
npx skills add tell-k/digesta                 # into the current project (choose agents interactively)
npx skills add tell-k/digesta -g -a codex     # globally for Codex (~/.agents/skills/)
npx skills add tell-k/digesta -g -a claude-code
```

### Claude Code: plugin

Add the marketplace [tell-k/agent-skills](https://github.com/tell-k/agent-skills), then install the plugin.

```
/plugin marketplace add tell-k/agent-skills
/plugin install digesta@tell-k
```

- Update: `/plugin marketplace update tell-k`, then update from `/plugin`
- Load a local clone directly: `claude --plugin-dir /path/to/digesta`

## Usage

### 1. Set the Gemini API key

Used for video narration and BGM (not needed for minutes and the graphic recording only). Create `.env` in the project folder (the repository root, e.g. `tech-lunch/`):

```
GEMINI_API_KEY=your-key
```

- If it is under git, add `.env` to `.gitignore`
- Do not paste the key into the chat

### 2. Invoke the skill

Open the project folder that contains your meeting folders (e.g. `tech-lunch/`) in your agent and invoke the skill.

- Claude Code: `/digesta` (installed with `npx skills`) or `/digesta:digesta` (installed as a plugin)
- Codex and others: mention the skill (e.g. `$digesta`)
- Plain language works too, e.g. "make the minutes for 012" or "I edited the narration, update the video"

```
/digesta <meeting-dir> [minutes|image|video|all] [--fresh] [what to change]
```

Examples:

- `/digesta tech-lunch/012`
  - Builds minutes, image, and video
- `/digesta tech-lunch/012 minutes`
  - Minutes only
- `/digesta tech-lunch/012 minutes,image`
  - Minutes and image
- `/digesta tech-lunch/012 image split by chapter too`
  - Also outputs a 16:9 image per chapter (`<name>_graphic_chN.png`), for posting one chapter per Slack thread reply
- `/digesta tech-lunch/012 video`
  - Video only; also used to rebuild after editing the text
- `/digesta tech-lunch/012 minutes also as docx`
  - Also exports the minutes as docx
- `/digesta tech-lunch/012 deck`
  - Slide deck for handing out (pptx and PDF)
- `/digesta tech-lunch/012 video make the BGM quieter`
  - Describe the change in plain words
- `/digesta tech-lunch/012 --fresh`
  - Discards the existing text and rewrites it from the source material

Rough timings:

- Minutes: a few minutes
- Image: 10–20 minutes
- Video, first build: 40–60 minutes, including reading the material and choosing cuts (the build alone is 20–30 minutes)
- Video, rebuild after a text edit: 2–10 minutes
- **Without a transcript**: the recording is transcribed from scratch first, which adds at least the length of the recording
  - A 50-minute meeting took over an hour on an Intel Mac; Apple silicon is faster
  - Bring the transcript or captions from Zoom / Teams / Google Meet whenever you can
  - They carry speaker names, so attendees and speakers in the minutes can be checked against them, and fewer names end up "to be confirmed" (要確認)

Keeping token usage low:

- Start a new session for each meeting; continuing a long session re-reads the whole conversation on every turn
- The skill delegates writing the cut list, writing the graphic recording, and checking the result to subagents when the agent supports them (`references/agents.md`)
- Transcripts and frames are read from saved files, only the parts needed

## Input

Put the following in the folder for one meeting:

- **Recording** (optional): mp4 / mov / m4v / mkv / webm, or audio only (m4a / mp3 / wav)
- **Transcript or notes**: docx (e.g. Gemini notes from Google Meet), vtt / srt (Zoom or Teams captions), txt, md
  - Without one, the whole recording is transcribed on your machine first (faster-whisper). Slow, and speakers are not distinguished

Without a video recording:

- All three deliverables can be made from a transcript or notes alone
- The digest video uses a slide per topic with narration and subtitles instead of clips of the speakers (`references/slides.md`, "1. 録画がない話題")
- For a video made only of full-screen slides, with no frame and no cards (a product intro, for example), set `layout: full` ("2c. 枠なしの全画面")

## Folder layout

```
<project>/                     e.g. tech-lunch/
├── digesta.md                 Settings, rules and glossary shared by the project   ← edited by people
└── <meeting>/                 e.g. 012/
    ├── recording & transcript Source material. Never modified
    ├── digesta.md             Settings, rules and glossary for this meeting      ← edited by people
    ├── digest/
    │   ├── minutes.md         The minutes (source of truth)                      ← edited by people
    │   ├── grareco.html       The graphic recording                              ← edited by people
    │   ├── icons.js           Extra illustrations for this meeting               ← edited by people
    │   ├── episode.yaml       Text on the video cards                            ← edited by people
    │   ├── cuts.yaml          Video cut list and subtitles                       ← edited by people
    │   ├── narration.md       Narration script                                   ← edited by people
    │   ├── deck.yaml          Content of the slide deck (on request)             ← edited by people
    │   ├── shorts.yaml        Content of the vertical shorts (on request)        ← edited by people
    │   ├── lib/               Rendering library (generated; do not edit)
    │   └── work/              Intermediate files and caches (safe to delete)
    └── output/                Deliverables
```

- `digest/` and the project/meeting `digesta.md` files are created on the first run

## Making changes

Edit the source text and run the same command again (or ask the agent in plain language).

- **Wording of the minutes**
  - Edit `digest/minutes.md`, run `minutes`
- **Wording or layout of the graphic recording**
  - Edit `digest/grareco.html`, run `image`
- **Narration wording or pronunciation**
  - Edit `digest/narration.md`, run `video`
- **Subtitles, which scenes are cut, clipped words**
  - Edit `digest/cuts.yaml`, run `video`
- **Card text (title, recap, closing notice)**
  - Edit `digest/episode.yaml`, run `video`
- **Fewer cards, so the recording starts sooner**
  - Set `compact: true` in `digesta.md`. Chapter names become a band over the recording, and one recap card at the end replaces the per-chapter ones (write `summary` in `episode.yaml` and `## summary` in `narration.md`)
- **Recording captions that change color as the words are spoken**
  - Set `karaoke: true` in `digesta.md`, run `video`
- **Zoom in on whoever is speaking in an interview or online meeting**
  - Write each person's area under `speakers` in the meeting's `digesta.md`, and `follow: speakers` in a clip of `digest/cuts.yaml`, run `video`. If the captions have no speaker names, list the switch times and names under `follow` instead
- **Voice, BGM on/off or volume, minutes format**
  - Edit the settings in the meeting or project `digesta.md`, run `video` / `minutes`
- **Style (hand-drawn ↔ business)**
  - Change the `style` setting and rewrite the graphic recording for that style (`grareco.<style>.html`), run `image` → `video`

Notes:

- The video rebuilds only what changed. Editing one narration sentence redoes only that card's audio and frames
- When editing YAML by hand, quote values that contain ` #` (space + hash) or `: `. Otherwise the rest of the value is lost

## Rules and settings

Rules are free-form Markdown in three layers; later layers take precedence.

| Layer | File | What goes there |
|---|---|---|
| Skill | `references/rules.md` | Rules for every meeting: handling of facts, wording, confidential information |
| Project | `<project>/digesta.md` | Meeting type, minutes format, video length, closing notice, material not to use. A final `## 用語集` (glossary) section with spellings, readings, and common mis-transcriptions of names and terms |
| Meeting | `<meeting>/digesta.md` | Same format, for conditions specific to one meeting, e.g. "don't use 12:30–14:00, a customer's screen is shown" |

Each file starts with a settings block between `---` lines. Meeting settings override project settings.

| Key | Values | Default | Description |
|---|---|---|---|
| `style` | `doodle` / `business` / `pop` / `mono` / `breeze` / `civic` / `cozy` / `sorbet` / `lilac`, or a style found in `styles_path` | `business` (council / ceremony), `breeze` (conference), `doodle` (other genres) | Visual style |
| `styles_path` | Folder paths (`:`-separated or a list) | empty | Extra folders to search for styles. See "Custom styles" below |
| `image_model` | Model ID | `gemini-3.1-flash-image` | Used to generate `pop` characters |
| `external_api` | `ask` / `allow` / `deny` | `ask` | Whether narration scripts etc. may be sent to Gemini. See "External services" |
| `minutes_format` | `md` / `docx` / `both` | `md` | Output format of the minutes |
| `narration` | `gemini` / `voicevox` / `say` / `none` | `gemini` | How the narration is made |
| `voice` | Voice name | `Leda` | Gemini voice |
| `voice_style` | English text | A bright young narrator | Speaking-style instruction for Gemini |
| `narration_speed` | 0.5–2.0 | `1.0` | Narration speed (multiplier); the pitch does not change. When you ask for a given length, the script is sized for this speed |
| `bgm` | `lyria` / `none` / file path | `lyria` | Background music. Paths are relative to the meeting folder |
| `bgm_gain` | Number | `0.166` | Base BGM level (when nobody is speaking); under speech it ducks automatically until it is barely audible |
| `bgm_prompt` | English text | Style default | Music prompt for Lyria (doodle: laid-back ukulele, business: calm piano). All are slow with no percussion, so they hold up at 1.5x / 2x playback |
| `clean_audio` | `true` / `false` | `true` | Light cleanup of the source audio (low-cut, mild denoise, mild compression) |
| `credit` | String | empty | Credit line at the bottom of the closing card |
| `compact` | `true` / `false` | `false` | Fewer cards, so the recording starts sooner: chapter names become a band over the recording, and there is a single recap card at the end. Suits ceremonies and events where the recording is the main attraction |
| `karaoke` | `true` / `false` | `false` | Captions over the recording change color up to the word being spoken. Only captions that have word timings from the transcription and nearly match what was said are colored this way; paraphrased ones keep a single color |
| `speakers` | `name: width:height:left:top` pairs | empty | Where each person appears, for zooming in on whoever is speaking (`follow` in `cuts.yaml` and `shorts.yaml`). In pixels of the recording |
| `output_dir` | Path | `output` | Where deliverables go |
| `file_names` | `en` / `ja` | `en` | Deliverable file names. `en`: `_digest.mp4` / `_summary.md` / `_graphic_4k.png` / `_thumbnail.png`; `ja`: `_ダイジェスト.mp4` / `_要約.md` / `_グラレコ_4k.png` / `_サムネイル.png` |
| `video` | File name | auto | Which recording to use when there are several |
| `asr_prompt` | String | empty | Proper-noun hints for transcription |

## External services

- **Minutes and images**: nothing is sent out
  - The material is read by your agent session itself; what that session sends to its model provider depends on the agent
- **Video**: by default the narration script (about ten sentences summarizing the meeting) goes to Gemini TTS and the music prompt to Lyria
- **`pop` characters**: only the English appearance/pose descriptions in `digest/chars.yaml` go to Gemini image generation (no names or meeting content)
- **Wipe character** (setting `wipe`): only the English appearance description in `wipe.yaml` and the character images made from it go to Gemini image generation/editing (no meeting content)
- **Consent**: asked once, the first time a project builds a video; the answer is stored as `external_api` in `digesta.md`
- **With `deny`**: narration uses macOS speech and there is no BGM. For a natural local voice, use `narration: voicevox`

## Terms and credits

- **VOICEVOX**: requires a credit (e.g. `VOICEVOX:四国めたん`) in the video or the post
  - Even for private internal use
  - The build stops if `credit` is empty
- **Gemini TTS / Lyria**: no attribution requirement was found (as of 2026-10)
  - Generated audio carries an inaudible SynthID watermark
- **Fonts** (Yusei Magic, Zen Kurenaido, Klee One, Zen Maru Gothic, Mochiy Pop One): SIL Open Font License
- **rough.js** (hand-drawn lines): MIT License, bundled as `assets/styles/*/rough.js`

## Caveats

- Automatic transcription often gets names wrong. Names that rest only on the transcript are reported as "to be confirmed" (要確認); check them
- The agent cannot hear
  - Narration pronunciation is verified by re-transcribing
  - Intonation, BGM level, and audio cleanup need a human ear
- Gemini TTS varies slightly between runs; rebuilding gives a different take of the same script
- To keep a BGM you like, copy it out of `work/` and pin it with `bgm: <path>`; setting or skill updates then won't regenerate it
- Deleting `digest/work/` clears the caches; the next video build starts from scratch (narration and BGM are regenerated)

## Custom styles

- Keep private styles (e.g. company branding) in a separate folder or repository
  - Same layout as the bundled styles (`<style>/style.yaml`, …)
- Add it to the search path in the project's `digesta.md`:

```yaml
---
styles_path: ~/src/my-digesta-themes/styles
style: mybrand
---
```

- The `DIGESTA_STYLES_PATH` environment variable works too
- Search order: `styles_path` → `DIGESTA_STYLES_PATH` → bundled styles
- How to build a style: "新しいスタイルを追加する" in `skills/digesta/references/styles.md`

## Contents

```
digesta/
├── .claude-plugin/plugin.json   Plugin manifest
├── README.md                    This file (README.ja.md: Japanese)
└── skills/digesta/
    ├── SKILL.md                 Instructions the agent follows
    ├── scripts/
    │   ├── digest.py            Build tool (init / status / minutes / image / video / narration / bgm / voices / sheet / grid / crop / frames / plan / storyboard / deck / short)
    │   ├── digestlib/           Its implementation, one module per stage (common / prepare / browser / image / narration / chars / bgm / edit / slides / story / deck / check / video / words / captions / turns / avoid / shorts)
    │   ├── asr.py               Transcription (finding cut points, verifying audio)
    │   ├── faces.py             Face and scene-cut detection (for vertical shorts and keeping telops off faces)
    │   └── usage.py             Token usage report for a session (Claude Code only)
    ├── references/
    │   ├── rules.md             Common rules
    │   ├── agents.md            Work delegated to subagents
    │   ├── genres.md            Editing by genre (sources other than meetings)
    │   ├── minutes-guide.md     How to write minutes
    │   ├── grareco-guide.md     How to make the graphic recording (doodle)
    │   ├── styles.md            Choosing, switching and adding styles; business-style graphic recordings
    │   ├── video-guide.md       How to make the digest video
    │   ├── storyline.md         Planning slides: headline statements, choosing diagrams, the storyboard
    │   ├── slides.md            Slides and diagrams for topics without a recording; full-screen layout
    │   ├── shorts.md            How to make vertical short videos
    │   ├── deck-guide.md        How to make the handout deck (pptx / PDF)
    │   ├── effects.md           Telops and lower thirds, transitions and effects, the wipe
    │   └── audio-internals.md   Audio timestamps and playback on sharing services
    └── assets/
        ├── styles/
        │   ├── doodle/          Hand-drawn style (illustrations, cards, video frame, graphic-recording template)
        │   ├── business/        Business style (same parts; single-color line pictograms)
        │   ├── pop/             Colorful minutes style (characters generated with Gemini)
        │   ├── mono/            Yellow / black / gray style
        │   ├── breeze/          Bright business style (rounded panels, yellow highlighter)
        │   ├── civic/           Public-briefing style (DADS blue and beige, Noto Sans JP)
        │   ├── cozy/            Soft diagram-like style (cream paper, thick black outlines, yellow / mint / navy)
        │   ├── sorbet/          Bright, light style (pale pink paper, coral / amber / sky blue)
        │   └── lilac/           Clean, readable style (pale blue-violet background, white cards, lilac purple)
        ├── faces/               Face detection model (YuNet)
        ├── templates/           Templates (rules, minutes, the three video texts)
        ├── examples/            A fictional study session (study/)
        └── reference.docx       Style reference for docx minutes
```

The scripts also work standalone (`<digesta>` is where this repository lives):

```bash
uv run <digesta>/skills/digesta/scripts/digest.py --help
uv run <digesta>/skills/digesta/scripts/digest.py status tech-lunch/012
uv run <digesta>/skills/digesta/scripts/digest.py minutes tech-lunch/012 --format both
uv run <digesta>/skills/digesta/scripts/digest.py video tech-lunch/012
```

- A `digesta.md` is created in the project on the first run; add your meeting type and naming conventions there

## Troubleshooting

- **Stops with "外部 API に内容を送る。…まだ確認が取れていない"** (not yet confirmed to send to an external API)
  - Set `external_api` in `digesta.md` to `allow` or `deny`
- **"Gemini の API キーがない"** (no Gemini API key)
  - Put `GEMINI_API_KEY=...` in the project's `.env`; check the source with `digest.py status`
- **Lyria returns HTTP 429 or a billing error**
  - Use a key with billing enabled, or set `bgm: none`
- **"Chromium がない"** (Chromium not found)
  - `uv run --with playwright playwright install chromium-headless-shell`
- **"VOICEVOX エンジンに繋がらない"** (cannot reach VOICEVOX)
  - Start Docker and run `docker run -d --name voicevox_digesta -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-latest`
- **"録画ファイルが 2 個ある"** (two recordings found)
  - Add `video: <file name>` to the meeting's `digesta.md` settings
- **Card text is cut off**
  - A YAML value contains ` #` or `: `; quote it
- **The start or end of a word is clipped**
  - In `digest/cuts.yaml`, move `start` earlier / `end` later by 0.2–0.4 s
- **Transcription is slow**
  - Slower than real time on Intel Macs. The skill transcribes only candidate ranges; use full transcription (`asr.py full`) only when needed
  - If it is interrupted, running it again resumes where it stopped (`--force` starts over)

## License

- MIT License (see `LICENSE`)
- Bundled rough.js and face detection model (YuNet): MIT License
- Fonts downloaded on first run: SIL Open Font License
