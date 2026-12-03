# Manim Studio

Manim Studio is a small desktop editor and launcher for creating animations with
Manim Community Edition. It is version 2.34, copyright (c) SIGLABS, and is
available under the MIT License. See [LICENSE](LICENSE).

## Requirements

- Python 3.10 or later, using a version supported by the current Manim Community
  Edition release
- Manim Community Edition and CustomTkinter (listed in `requirements.txt`)
- FFmpeg and the other runtime requirements listed in the
  [Manim installation guide](https://docs.manim.community/en/stable/installation.html)
- A TeX distribution for `MathTex` and LaTeX rendering

Manim's rendering dependencies vary by Python version and operating system.
Follow the current official Manim installation guide for your platform. The
optional TinyTeX download button in this app is Windows-only; on other platforms,
install and configure a TeX distribution using your platform's package manager
or the TeX distribution's official installer.

## Run

1. Install Python and the system requirements from the Manim guide.
2. From this folder, run `python mathwiz.py`.
3. If Python packages are missing, the app lists them and asks before running
   pip. Declining exits without installing anything. You can install them
   yourself with `python -m pip install -r requirements.txt` and run the app
   again.
4. Edit the starter scene, select a render quality, and follow progress in the
   console. Rendered MP4 files are listed in the app and open with your default
   video player.

The app runs scenes with the same Python interpreter used to start it. It stores
the current scene and rendered media in a per-user application data folder:

- Windows: `%LOCALAPPDATA%\SIGLABS\ManimStudio\workspace`
- macOS: `~/Library/Application Support/SIGLABS/ManimStudio/workspace`
- Linux: `$XDG_DATA_HOME/SIGLABS/ManimStudio/workspace`, or
  `~/.local/share/SIGLABS/ManimStudio/workspace` when `XDG_DATA_HOME` is unset

## Example scene

Paste this into the editor and choose **Fast Draft Preview**:

```python
from manim import *


class ExampleScene(Scene):
    def construct(self):
        title = MathTex(r"E = mc^2")
        self.play(Write(title))
        self.wait(1)
```

The app writes the editor contents to `current_scene.py`, then invokes
`python -m manim` with the selected quality options and an app-managed media
directory. A scene is a class derived from `Scene`; its `construct()` method
creates objects and describes animations such as `self.play(Write(title))`.
`MathTex` needs a working TeX installation; use `Text("Hello")` for basic text
without LaTeX.

## Notes

- Scene scripts are Python programs executed locally, not sandboxed. Only run
  code you trust.
- Dependency installation, TinyTeX downloads, and opening the website need an
  internet connection. Normal scene rendering runs on your computer.
- Manim, CustomTkinter, FFmpeg, TeX, and other dependencies are third-party
  projects and remain under their respective licenses. This repository's MIT
  License applies to the Manim Studio project code.
- About page: [peterdeceuster.uk](https://peterdeceuster.uk)
