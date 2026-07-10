# 10. UI/UX Specification

## 1. Navigation

Left navigation:

1. **Analyze**
2. **Queue**
3. **Library**
4. **Site Rules**
5. **Settings**
6. **Diagnostics**

Top bar shows toolchain health, active browser profile, and global activity indicator.

## 2. Analyze page

### URL section

- URL text box with paste button.
- Analyze button.
- Browser analysis dropdown: `Automatic`, `Always open browser`, `Fast analysis only`.
- Browser profile selector.
- Inline validation message.

### Analysis progress

A vertical stage timeline:

```text
✓ URL validation
✓ yt-dlp probe — no supported extractor
✓ static inspection — 1 weak candidate
● browser monitoring — waiting for playback
○ candidate ranking
○ manifest inspection
```

Every failed stage has **Details** without exposing secrets.

### Browser instruction card

Displayed during interactive mode:

- current browser/profile state;
- “Sign in manually if required”;
- “Start the target video”;
- primary action **Playback started – collect media**;
- secondary actions **Finish collection**, **Cancel analysis**.

### Candidate list

Candidate cards show:

- confidence label and score;
- source type;
- safe host/path;
- detected title/duration;
- protection status;
- evidence summary;
- formats count;
- select action.

Weak candidates are collapsed under **Other detected media**.

### Format selection

Grid columns:

- select;
- type;
- resolution/FPS;
- video codec;
- audio codec/language;
- container;
- bitrate;
- estimated size and basis;
- source/extractor ID.

Separate video/audio selections show a visual join and final container recommendation.

### Output panel

- output folder;
- filename preview;
- container;
- subtitle save/embed options;
- audio-only option;
- metadata/thumbnail toggles;
- **Add to queue** and **Download now**.

Protected media disables this panel and shows the exact protection category.

## 3. Queue page

Rows show phase, percent or indeterminate state, speed, ETA, source host, output name, and actions.

Actions by state:

| State | Actions |
|---|---|
| Queued | start now, move, cancel |
| Downloading | cancel; pause only if engine supports |
| Failed | details, reanalyze and retry, remove |
| Interrupted | resume/retry, remove |
| Completed | open file, open folder, remove history |

## 4. Library page

Search/filter by title, source host, date, output type, and status. History never probes the internet automatically. Thumbnail loading is from local cached files only.

## 5. Site Rules page

- list local declarative rules;
- enabled state;
- validation result;
- matched hosts;
- priority/version;
- open containing folder;
- reload rules;
- show validation errors.

No in-app arbitrary script editor.

## 6. Settings page

Sections:

- Downloads: folder, concurrency, filename template, collision policy.
- Quality: maximum resolution/FPS, preferred audio/subtitle languages.
- Browser profiles: create, rename, open, delete, size.
- Tools: paths, versions, health check.
- Privacy: retention, clear history/logs/diagnostics.
- Advanced: timeouts, candidate threshold, developer fixture-mode toggle.

## 7. Diagnostics page

- recent analysis jobs and stage outcomes;
- toolchain health;
- safe logs;
- create redacted diagnostic ZIP;
- open log folder;
- no raw secret view.

## 8. Dialogs

Required dialogs:

- delete browser profile;
- overwrite file confirmation;
- insecure HTTP warning;
- protected media information;
- toolchain missing/invalid;
- delete downloaded file;
- first-run privacy and scope explanation.

## 9. Error presentation

Every user-facing error contains:

1. plain-language summary;
2. error code;
3. affected stage;
4. safe recommended action;
5. expandable redacted technical details;
6. copy-safe-details button.

Do not show raw child-process command lines.

## 10. Accessibility and localization

- All controls have accessible names.
- Keyboard shortcuts: Ctrl+L focus URL, Ctrl+V paste, Enter analyze, Esc cancel current dialog, Ctrl+J queue.
- Do not rely on color alone for state.
- Minimum body text 13 px equivalent.
- Strings stored in `.resx`; no user-visible literals in ViewModels.
- Korean initial resources and English fallback.

## 11. Window behavior

- Remember size/position only when on a valid monitor.
- Minimum 1180×720; responsive stacking below width threshold.
- Closing with active jobs prompts: continue in tray is not implemented in release 1.0; user chooses cancel and exit or keep app open.
- Single instance; second launch forwards URL argument to first instance.
