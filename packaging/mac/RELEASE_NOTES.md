**Early alpha build for macOS. It has not been tested on real Macs yet.**

| File | For |
| --- | --- |
| `...-apple-silicon.zip` | Macs with an M1 chip or newer |
| `...-intel.zip` | older Intel Macs |

Both need macOS 12 Monterey or newer.

### First launch
The app is not signed with an Apple developer certificate, so macOS blocks it the first time.

1. Unzip and move the app to Applications.
2. Double-click it. macOS shows a warning. Close the warning.
3. Open **System Settings > Privacy & Security**, scroll down, click **Open Anyway**.
   On macOS 12: System Preferences > Security & Privacy > General.
4. Open the app again and confirm.

If macOS asks for access to removable volumes, allow it so KumoCam can read the camera card.

### Known limits
- Keep another copy of your files until you trust this build. Please do not use "delete from camera" or "Free up" yet.
- Convert uses the Mac video encoder at a fixed high bitrate. The quality setting has no effect.
- The x264 and x265 encoders are not included. To use them, run `brew install ffmpeg` and point Settings to that FFmpeg.
- Some fonts and details look different from the Windows version.

FFmpeg is bundled under the LGPL. See `bin/LICENSE.txt` and `bin/SOURCE.txt` inside the app.

Problems? [Open an issue](https://github.com/kumodot/kumocam/issues) with your Mac model and macOS version.
