# RenPy-Translator\_BB - Quick Start Guide

**This document has been automatically translated into English; the exact names of the buttons may differ slightly.**

## Quick Translation Setup

Click on the image to enlarge:

<p align="center">
  <img src="RenPy-Translator_BB/images/wizard.png" width="400" alt="Wizard"> -> <img src="RenPy-Translator_BB/images/main.png" width="450" alt="Main-Window">
</p>

0. On the first launch, start the program, check Ren'Py SDK versions 7 and 8, choose a translator according to the recommendations, and confirm the download.
1. In the program window, select the game folder.
2. Click «Prepare Game (extract .rpa / .rpyc)».
3. Select the source and target languages.
4. Click «Generate Translation Files».
5. Select and start a translator.
6. Click «Start Translation».
7. Once translation is complete, click «Update Fonts, Enable Language» (if you also want translated character names, check «Apply Localized Names»).
8. Launch the game, open Settings, and enable the desired language (a new option will be available).

---

## 1. First Launch and Installation

1. Extract the program archive into a separate folder.
2. Run `RenPy_Translator.bat`.
3. If a suitable Python installation with `tkinter` is not found, agree to install it.
4. Follow the instructions in the «Setup Wizard that opens: select the components you need below and agree to install them. You can review the licenses and download sources of the software being installed in [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES.md).

| Component | Purpose |
| --- | --- |
| Ren'Py SDK | Required to generate translation files. Installing SDK versions 8 and 7 is recommended, as these are the most widely used versions. |
| llama.cpp + Gemma model | *Offline* translation using a neural language model. *If your computer has 6 GB or more of VRAM, this option is recommended.* Specify the installation folder and select a model. The Auto build type is usually suitable. |
| LibreTranslate | *Offline* dictionary-based translation. |
| Google Translate | No installation required. Uses Google's free translation endpoint. Works *online*. |

## 2. Select a Game and Prepare Its Files

1. In the «Game folder» field, click «Browse...».
2. Select the game's root folder or the `game` subfolder (`game\game`).
3. Click «Prepare Game (extract .rpa / .rpyc)» and confirm the download of the `unrpyc` utility.

The «Delete packed .rpa files» button performs optional cleanup after extraction. It is recommended for removing the packed archives (they are no longer needed for translation or for the game to run). Use it only after completing the file preparation in step 3.

## 3. Create Localization Files

In the «Language Settings» section, select:

- «Source Language» - the language of the game.
- «Target Language» - the language you want to translate into.
- «Translation Code» - an informational value that is filled in automatically.

Click «Generate Translation Files». This is the recommended primary method: it uses the appropriate version of the Ren'Py SDK. If an error occurs or, for some reason, the SDK produces an empty result, use the experimental generator.

The «Experimental - Create Without SDK» button is a fallback option.

## 4. Choose a Translator

Select the required option from the «Translator» list:

- «Google Translate (online)» - no additional selection is required. This is an unofficial free integration that works without a key, but it has anti-abuse protection, so availability is not guaranteed. If you have an API key, the official Google Cloud Translation service is used.
- «DeepL (online)» - there is no free option. The official DeepL service is used if you have an API key.
- «LibreTranslate (offline)» - click «Start LibreTranslate» and wait for the server to start. If necessary, the program will download language packages for the selected languages.
- «Translate Gemma (offline) / Gemma 4 (offline)» - select the `.gguf` model file and the `llama.cpp` folder, then click «Start Translate Gemma» / «Start Gemma 4» and wait for the server to start.

## 5. Test the Translator and Start Translation

1. Make sure the local server is running (if you selected LibreTranslate or a neural model).
2. Click «Test Translator». The test should be translated in full, the "Passed / Failed" status will be displayed immediately.
3. Leave the other checkboxes and fields at their default values. For more detailed configuration and a full description of all features, see [Translation Settings in README.md](README.md#translation-settings).
4. Click «Start Translation» and wait for it to finish.

## 6. After Translation

Only after the translator reports that the game has been translated, use the following features:

- «Update Fonts, Enable Language» - copies fonts into the game and adds the selected language to the Settings menu. **You must click this button**, otherwise, the translation will not appear in the game.
- «Apply Localized Names» checkbox - optional. Check it if you want character names to be translated in addition to the text itself. Uncheck it to restore the original names.

## 7. Save Editor

![Save-editor](RenPy-Translator_BB/images/editor.png)

0. At the top of the main program window, click «Save Editor» and select a save file.
1. Open the «Cheats» tab.
2. Find the required value in the categories below and change it (double-click the value).
3. Save the file.

- Money.
- Resources and items.
- Stats and skills.
- Relationships and affection.
- Story and events.
- Experience, levels, and game progress.
- Flags and unlocks.
- Other numbers.
