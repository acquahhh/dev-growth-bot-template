# Your projects

One folder per project. The bot picks a different project each post and
posts one snippet of it as a numbered series ("My Project build log #4").

To feed it:
1. Fill in `project.yaml` (real details only).
2. Drop screenshots into `screenshots/` (PNG/JPG). Each screenshot is used once,
   in filename order, so name them `01-...`, `02-...` to control the order.
   Optional: add a text file with the same name (`login.png` + `login.txt`)
   explaining what the screenshot shows or what was hard about it.
3. Add a new project by copying a folder.

Privacy: use demo/fake data in screenshots, especially for anything with health,
money or contact details. The AI checks every screenshot and skips
any that show personal info, but blur things yourself as well.

## Code snippets (`code/`)

Every other project post (`code_snippet_every` in config.yaml) shows a short piece
of real code as a dark "editor" image, next to the screen it powers.

- Put short excerpts (about 10-25 lines, lines under ~66 characters so they read on a phone)
  in `projects/<name>/code/`, named `01-...`, `02-...` for the order.
- Next to each one, a `.txt` with the same name:
  ```
  One or two sentences: what this code does and the decision it shows.
  screen: 01-dashboard.png           # optional: the screenshot shown with it
  file: src/lib/pricing.ts           # optional: the name on the code card
  ```
- Never paste config, env files, keys, auth or security code. Before anything is posted,
  the bot scans each excerpt for keys, tokens, emails, phone numbers, URLs and IP
  addresses, and the AI double-checks it. If either check fails, that excerpt is skipped for good.

## Music (`assets/music/`)

TikTok videos get background music. By default the bot composes a short,
original lo-fi loop for every video (no copyright issues). To use your own
tracks instead, put mp3/wav files in `assets/music/`; they're used in rotation.
Only add music you're allowed to use commercially. Trending TikTok sounds can't be
added through TikTok's API.
