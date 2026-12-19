name: Render Karachi Sky

on:
  workflow_dispatch:
    inputs:
      quality:
        description: "preview = 12 seconds, full = 30 seconds"
        type: choice
        default: preview
        options:
          - preview
          - full

permissions:
  contents: read

jobs:
  render:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v6
        with:
          persist-credentials: false

      - name: Download Blender 4.3.2
        run: |
          curl --fail --location --retry 3 \
            https://download.blender.org/release/Blender4.3/blender-4.3.2-linux-x64.tar.xz \
            --output "$RUNNER_TEMP/blender.tar.xz"
          mkdir -p "$RUNNER_TEMP/blender"
          tar -xf "$RUNNER_TEMP/blender.tar.xz" -C "$RUNNER_TEMP/blender" --strip-components=1

      - name: Render the video
        env:
          QUALITY: ${{ inputs.quality }}
        run: |
          args=(--engine cycles --output render-output --render)
          if [[ "$QUALITY" == "preview" ]]; then
            args+=(--preview)
          fi
          "$RUNNER_TEMP/blender/blender" -b --python-exit-code 1 \
            --python Karachi_Sky_Blender.py -- "${args[@]}"

      - name: Save MP4
        uses: actions/upload-artifact@v7
        with:
          name: Karachi-Sky-MP4
          path: render-output/*.mp4
          if-no-files-found: error
