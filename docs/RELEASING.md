# Releasing CleanFrame on GitHub

## 1. Prepare

1. Update the version in `cleanframe/__init__.py`, `pyproject.toml` and `packaging/version_info.txt`.
2. Add a section to `CHANGELOG.md`.
3. Run the full test suite: `python -m pytest`. Every test must pass.
4. Do a manual smoke test with a real video (see the checklist below).

## 2. Build

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

This runs the tests, renders the icon, builds `dist\CleanFrame\`, and writes
`dist\CleanFrame-<version>-win64.zip` and `.sha256`.

Launch `dist\CleanFrame\CleanFrame.exe` on a machine **without Python installed** (or a clean VM)
and repeat the smoke test.

## 3. Tag and publish

```powershell
git tag -a v0.1.0 -m "CleanFrame 0.1.0"
git push origin v0.1.0
gh release create v0.1.0 dist\CleanFrame-0.1.0-win64.zip dist\CleanFrame-0.1.0-win64.zip.sha256 `
   --title "CleanFrame 0.1.0" --notes-file docs\release-notes\v0.1.0.md
```

## Manual smoke-test checklist

- [ ] Import an MP4 with audio, a MOV, and an MKV; check that clip info is correct
- [ ] Play, pause, step frames, scrub the timeline, Home/End
- [ ] Rectangle, brush, eraser, Alt-erase, undo/redo, clear, save and reload the mask
- [ ] Restored and Split views show a restored frame; dragging the split divider works
- [ ] Set an in/out range; export; only frames in the range change
- [ ] Exported file plays in another player, and audio is present and in sync
- [ ] Cancel an export: no partial file is left behind
- [ ] Batch export of 3 files, one of them corrupt: the other two succeed and the failure is reported
- [ ] Settings: wrong FFmpeg path shows a warning; the automatic fallback still works
- [ ] LaMa (if AI is bundled): model download, preview, export
- [ ] Memory stays flat during a long export (Task Manager)

## Release notes template

```markdown
## CleanFrame X.Y.Z

### Highlights
- ...

### Fixes
- ...

### Known limitations
- ...

### Downloads
- `CleanFrame-X.Y.Z-win64.zip`: Windows 10/11 x64, FFmpeg included
- SHA256: see the attached `.sha256` file

CleanFrame is meant for restoring footage you own or have permission to edit.
```
