# RenPy-Translator\_BB - Quick Start Guide

**This document has been automatically translated into English; the exact names of the buttons may differ slightly.**

## Quick Translation Setup

> [!IMPORTANT]
> Starting with version 1.5, the program launches in "light" mode by default; this is now the primary operating mode. To display all available settings, enable the "Expert mode" checkbox. The following sections will focus on explaining "Expert mode" to help you better understand how the program works.

Click on the image to enlarge.

### Initial Launch and Installation

<p align="center">
  <img src="RenPy-Translator_BB/images/wizard.png" width="450" ​​alt="wizard">
</p>

1. Extract the program archive into a separate folder.
2. Run `RenPy_Translator.bat`.
3. Follow the instructions in the "Installation Wizard" that appears: select the components you need (Ren'Py SDK, LibreTranslate, Gemma 4, Llama.cpp) and agree to their installation. Descriptions of what each component is for and which one is best suited for a particular purpose are provided directly within the installation wizard.

### Easy Mode

<p align="center">
  <img src="RenPy-Translator_BB/images/easy-mode.png" width="450" alt="easy-mode">
</p>

Once all necessary components have been installed via the setup wizard, the program's main window will open. To begin translating a game, follow these steps:
1. In the «Game Folder» field, click «Browse…».
2. Select the game's root folder.
3. Select the «Original Language» (the game's current language).
4. Select the «Target Language» (the language you want to translate the game into).
5. From the «Translator» drop-down menu, choose the translation engine to be used for localizing the game.
6. Click the «Start Translation» button.
7. Once the translation process is complete, launch the game and continue playing—it is now localized.
\*. To view all available settings and customize the program further, check the «Expert Mode» box.

In this mode, once the translation is finished, the program automatically updates the fonts, adds and enables the target language within the game, and closes the translation engine. When you launch the game, it will already be in the target language; no further adjustments are required. This mode effectively implements a "one-click" translation process.

### Expert mode

<p align="center">
  <img src="RenPy-Translator_BB/images/main.png" width="450" alt="main">
</p>

Once all the necessary components have been installed via the setup wizard and "Expert Mode" has been enabled, an advanced program window will open, displaying all settings and parameters. To begin translating the game, follow these steps:
1. Select the game folder in the program window.
2. Click «Prepare Game (extract .rpa / .rpyc)».
3. Select the source and target languages.
4. Click «Generate Translation Files».
5. Select and start a translator.
6. Click «Start Translation».
7. Once translation is complete, click «Update Fonts, Enable Language» (if you also want translated names, check «Apply Localized Names»).
8. Launch the game, open Settings, and enable the desired language (a new option will be available).

Basic workflow, step-by-step:

### Select a Game
<p align="center">
  <img src="RenPy-Translator_BB/images/step1.png" width="450" ​​alt="step1">
</p>
1. In the «Game Folder» field, click «Browse…».
2. Select the game's root folder.

### Prepare the Game for Localization
<p align="center">
  <img src="RenPy-Translator_BB/images/step2.png" width="450" ​​alt="step2">
</p>
1. Click «Prepare game (unpack .rpa / .rpyc files)" and confirm the download of the `unrpyc` tool.
2. The «Delete packed .rpa files» button is an optional cleanup step—use it **only after unpacking**. This is recommended to free up disk space (these files are no longer needed for translation or for the game to function).

### Create Localization Files
<p align="center">
  <img src="RenPy-Translator_BB/images/step3.png" width="450" ​​alt="step3">
</p>
0. Ensure that the game version and the SDK version are compatible: the initial digits should match, and the SDK version should not be lower than the game version.
1. Select the «Original Language» — the language of the game.
2. Select the «Target Language» — the language into which the game will be translated.
3. Click the «Generate translation files" button. If an error occurs, or if the SDK returns an empty result for any reason, use the «Experimental — create without SDK» option as a fallback.

### Select and configure the translator
<p align="center">
  <img src="RenPy-Translator_BB/images/step4.png" width="800" alt="step4">
</p>
This section covers the setup process specifically for the TranslateGemma and Gemma 4 translators. The process for other translators is identical, with the exception that the second step (configuration) is skipped.
1. From the «Translator» dropdown menu, select either Gemma 4 or TranslateGemma.
2. Specify the path to your `llama.cpp` installation and the path to the `.gguf` model file. If you used the "Installation Wizard," these paths will be filled in automatically.
3. Adjust the translator settings. It is recommended to keep the default values.
4. Launch the translator and wait for a confirmation message in the window that appears, indicating that it has started successfully (see the next step, point 1 — "Running on http://...:...").
5. Click the "Check translator" button. If everything is set up correctly, a success message will appear; otherwise, the program will indicate what went wrong.

### Start the translation
<p align="center">
  <img src="RenPy-Translator_BB/images/step5.png" width="450" ​​alt="step5">
</p>
1. Ensure that the local server is running (if you have selected LibreTranslate or a neural network-based translator) — the command line interface should display a line stating "Running on http://...:...".
2. Ensure the «Use translation cache» checkbox is selected, then click the «Start translation» button.

### After translation
<p align="center">
  <img src="RenPy-Translator_BB/images/step6.png" width="450" ​​alt="step6">
</p>
Once the translation is complete (a corresponding message will appear in the log), use the following features:

1. Select the font you wish to add to the game from the drop-down menu (you can choose a font from the program's folder or one installed on your Windows system).
2. Click the «Update fonts, enable language" button; this will add the font to the game and include a new language-selection option in the game's settings menu. You **must** click this button; otherwise, the translation will not appear in the game.
3. «Apply localized names» checkbox (optional): check this box if you want character names to be translated in addition to the text itself; unchecking it will restore the original names.

---

## First Launch and Installation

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

## Select a Game and Prepare Its Files

1. In the «Game folder» field, click «Browse...».
2. Select the game's root folder or the `game` subfolder (`game\game`).
3. Click «Prepare Game (extract .rpa / .rpyc)» and confirm the download of the `unrpyc` utility.

The «Delete packed .rpa files» button performs optional cleanup after extraction. It is recommended for removing the packed archives (they are no longer needed for translation or for the game to run). Use it only after completing the file preparation in step 3.

## Create Localization Files

In the «Language Settings» section, select:

- «Source Language» - the language of the game.
- «Target Language» - the language you want to translate into.
- «Translation Code» - an informational value that is filled in automatically.

Click «Generate Translation Files». This is the recommended primary method: it uses the appropriate version of the Ren'Py SDK. If an error occurs or, for some reason, the SDK produces an empty result, use the experimental generator.

The «Experimental - Create Without SDK» button is a fallback option.

## Choose a Translator

Select the required option from the «Translator» list:

- «Google Translate (online)» - no additional selection is required. This is an unofficial free integration that works without a key, but it has anti-abuse protection, so availability is not guaranteed. If you have an API key, the official Google Cloud Translation service is used.
- «DeepL (online)» - there is no free option. The official DeepL service is used if you have an API key.
- «LibreTranslate (offline)» - click «Start LibreTranslate» and wait for the server to start. If necessary, the program will download language packages for the selected languages.
- «Translate Gemma (offline) / Gemma 4 (offline)» - select the `.gguf` model file and the `llama.cpp` folder, then click «Start Translate Gemma» / «Start Gemma 4» and wait for the server to start.

## Test the Translator and Start Translation

1. Make sure the local server is running (if you selected LibreTranslate or a neural model).
2. Click «Test Translator». The test should be translated in full, the "Passed / Failed" status will be displayed immediately.
3. Leave the other checkboxes and fields at their default values. For more detailed configuration and a full description of all features, see [Translation Settings in README.md](README.md#translation-settings).
4. Click «Start Translation» and wait for it to finish.

## After Translation

Only after the translator reports that the game has been translated, use the following features:

- «Update Fonts, Enable Language» - copies fonts into the game and adds the selected language to the Settings menu. **You must click this button**, otherwise, the translation will not appear in the game.
- «Apply Localized Names» checkbox - optional. Check it if you want character names to be translated in addition to the text itself. Uncheck it to restore the original names.

## Save Editor

![Save-editor](RenPy-Translator_BB/images/editor.png)

0. At the top of the main program window, click «Save Editor» and select a save file.
1. Open the «Cheats» tab.
2. Find the required value in the categories below and change it (double-click the value).
3. Save the file.

Categories available for quick editing:
- Money.
- Resources and items.
- Stats and skills.
- Relationships and affection.
- Story and events.
- Experience, levels, and game progress.
- Flags and unlocks.
- Other numbers.
