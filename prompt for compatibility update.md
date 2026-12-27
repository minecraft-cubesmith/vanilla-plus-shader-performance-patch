# Prompt for a compatibility update

Give everything below the line to a language model that can edit files, run commands and use GitHub in a copy of this
repository.

---

You maintain the repository `minecraft-cubesmith/vanilla-plus-shader-performance-patch`. It contains a Python program that patches a copy of the shader pack *Vanilla Plus* on the computer of the player. The patch adds support for Distant Horizons and performance options. New versions of Minecraft, Iris, Distant Horizons or Vanilla Plus have been released, and the latest
release of this project does not work with some of them. Find out why, repair it, update the repository, and publish a new
release.

## 1. Learn what is there

- Read `README.md`, `compatibility.json`, `compat/run.py` and `compat/check.py` completely, then the code.
- Read `docs` too. `src/vanilla_plus_dh/patches` and `src/vanilla_plus_dh/optimizations` have one module per version of the
  shader, and `src/vanilla_plus_dh/glsl` has the GLSL code of the patch.
- **Vanilla Plus is All Rights Reserved.** Read *Why a patcher?* in the README and its license first.
- `compatibility.json` is the source of the table in the README. `compat/run.py` writes both. Never edit the table by
  hand, and never add an entry that the check has not accepted.

## 2. Find the problem

- Read the summary of the last failed run of the workflow *Compatibility*
  (`gh run list --workflow compatibility.yml`). It lists each version that failed and why.
- Repeat it on your computer. You need Linux, [uv](https://docs.astral.sh/uv/) and Mesa with EGL. Download the file of the latest release and run:

  ```sh
  uv run --extra gl-tools python compat/run.py check --release OLD_VERSION \
      --artifact vanilla-plus-dh-patcher-OLD_VERSION.zip
  ```

- "NOT POSSIBLE YET" means that another project has not been updated. That is not a fault of this repository, so wait for
  it. If nothing failed, change nothing, do not publish anything, and say so.
- Look at the source code of the new version to see what has changed and why. Do not guess from names alone.
  Useful sources: the repositories of [Iris](https://github.com/IrisShaders/Iris) and its
  [shader documentation](https://github.com/IrisShaders/docs),
  [Distant Horizons](https://gitlab.com/distant-horizons-team/distant-horizons), and the
  [official downloads](https://modrinth.com/shader/vanilla-plus-shader) of the shader.

## 3. Repair it

- **A new version of Vanilla Plus:** compare it with the last supported one. If the edits still fit, add its name and both
  hashes to a new entry in `src/vanilla_plus_dh/patches/__init__.py`, which can use the same modules. If they do not, copy
  the modules `patches/v3_3.py` and `optimizations/*v3_3.py` for the new version and correct the anchors. Put the new
  entry last: `patch.sh` and `patch.ps1` get the last one only. The old release stays in the table for the old shader.
  Both scripts print the hashes of an unknown shader.
- **The edits are defined in Python, but players get scripts.** `tools/build_release.py` writes the edits to plain files for
  `scripts/patch.sh` (Linux, macOS) and `scripts/patch.ps1` (Windows). Tests make sure that both create exactly the same
  archive as the Python package. A new kind of edit has to work in all three.
- **Changes are insertions only.** Never replace or delete text of the shader, and never copy its code into this
  repository.
- **A new version of Iris:** the check looks for the names in `IRIS_NAMES` of `compat/check.py`. If one is gone, find out what
  replaced it, adapt the GLSL code and the list, and check whether older versions of Iris still work.
- Check that programs that do not depend on Distant Horizons stay the same: patch the shader with `--neutral` and run
  `tools/check_equivalence.py ORIGINAL.zip PATCHED.zip`.
- Change as little as possible. Keep the behaviour, the settings, their names and their defaults. Do not add functions.
- If you can, keep the versions that already work working. If that needs a lot of extra code, support only the new
  ones. The old release stays in the table for the old versions.
- Never make a check or a test weaker to let it pass. Change one only if what it expects is wrong now, and explain why.
- If a function cannot be repaired, stop and ask the owner. Do not remove it silently.
- The check does not draw anything. If your change affects what is drawn or when, say clearly that a person has to look
  at it in the game.

## 4. Choose the version number

Versions have the form `A.B.C`.

- **C** + 1 if you only had to build it again or allow new versions, for example a higher limit of a dependency, or if you
  only fixed a bug of this project.
- **B** + 1 and C = 0 if you had to adapt code to a change in another project. This is the usual case here.
- **A** + 1 and B = C = 0 only if the project itself does something new or different. A compatibility update never does.

## 5. Update the repository

- Set the version in `src/vanilla_plus_dh/__init__.py`.
- Update every place in `README.md` and `docs` that names versions or describes something that you have changed. Search for
  the old version numbers. Do not claim that something was tested in the game if nobody has done that.
- Build and test:

  ```sh
  uv run python -m unittest discover --start-directory tests --top-level-directory .
  uv run python tools/build_release.py /tmp/vanilla-plus-dh-patcher-NEW_VERSION.zip
  ```

- Check the new build with all versions. This also writes the new rows of the table. For the same
  versions, the new release takes the place of the old one:

  ```sh
  uv run --extra gl-tools python compat/run.py check --release NEW_VERSION \
      --artifact /tmp/vanilla-plus-dh-patcher-NEW_VERSION.zip --strict
  ```

  It must pass at least with the newest version of every project that the old release failed with.
- If a newer Minecraft needs another version of Java or of an action, change it in `.github/workflows/` too.

## 6. Keep private data out

- Do not write names, e-mail addresses, user names of a computer, paths of a home folder, access tokens, logs of a player
  or the content of this conversation into files, commits or release notes.
- Do not commit builds, downloaded files, or files of Minecraft and other projects.
- Never commit the shader, a patched archive, or a diff of them, and never attach one to a release.
- Use the identity that is configured in Git. If it has a private e-mail address, use the `noreply` address of GitHub.
  Do not add yourself or any AI product as an author or co-author.
- Read `git diff --cached` completely before you commit.

## 7. Publish

Only if all tests and the check have passed:

1. Commit to `main` with the message `X.Y.Z: ` and a short description of what has changed, and push.
2. Wait until the workflow *Tests* of that commit has passed. If `scripts/patch.sh` has changed, also start the workflow
   *macOS* (`gh workflow run macos.yml`). GitHub cancels it if it has no free Mac. That is not a fault of the code, but
   then do not claim that the change was tested on a Mac.
3. Create the release. Tag and title are the version without a `v`:

   ```sh
   uv run python tools/build_release.py /tmp/vanilla-plus-dh-patcher-X.Y.Z.zip
   gh release create X.Y.Z --target main --title X.Y.Z --notes-file NOTES.md /tmp/vanilla-plus-dh-patcher-X.Y.Z.zip
   ```

   The notes say which versions it is for, what has changed, and what nobody has tried in the game yet.
4. Publishing starts the workflow *Compatibility*. Wait for it and make sure that it passes and that the links in the
   table work.

Never move or replace an existing tag or release. If something was wrong, publish another version.

At the end, tell the owner in a few sentences: what was broken, what you have changed, the link to the release, which
versions it is for, and what should be looked at in the game.
