<div align="center">

# RenPy-Translator\_BB

![RenPy-Translator_BB](RenPy-Translator_BB/images/logo.png)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-purple)
![Python](https://img.shields.io/badge/Python-3.*-cyan)

**How to download: ** click the button [![Release](https://img.shields.io/github/v/release/BIG-Box-stm/RenPy-Translator_BB?color=brightgreen)](https://github.com/BIG-Box-stm/RenPy-Translator_BB/releases/latest), then download the «Source code (zip)» file.

**See the quick start guide: ** [![Quick Start en](https://img.shields.io/badge/Quick_Start_Guide-en-orange)](QUICKSTART-en.md) [![Quick Start ru](https://img.shields.io/badge/Quick_Start_Guide-ru-orange)](QUICKSTART-ru.md)

**Версия README на Русском языке: ** [![README-ru](https://img.shields.io/badge/README-ru-orange)](README-ru.md)
**Посмотрите мои уже готовые переводы Ren'Py на русский язык: ** [![Google Drive](https://img.shields.io/badge/Google_Drive-ru-00A876)](https://drive.google.com/drive/folders/1Bm7P3BoA91cWhSGhjkno40WBqQ_sy1J9?usp=sharing)

</div>

---

Have you ever wanted to play a visual novel built on the Ren'Py engine, only to discover that the language you need is missing?

RenPy-Translator\_BB is a multifunctional program for preparing and localizing games built with the Ren'Py engine using offline and online translators.

RenPy-Translator\_BB supports local neural language models, the local LibreTranslate dictionary, and the online Google Translate and DeepL translation services.

The program automates several localization steps: extracting `.rpa` game archives, decompiling `.rpyc` scripts, fixing syntax damaged during decompilation, creating Ren'Py translation files, translating text (screens, dialogue, and character names), automatic text check after translation and adding fonts that support the target language. It also includes a game save editor.

Previously, translating a game meant downloading and installing several different programs from various sources, running each one individually, figuring out what it did and what kind of output to expect, troubleshooting errors (for which solutions often couldn't be found), and manually translating everything via an online translator—which usually resulted in mediocre quality. I have consolidated all these steps into a single interface, added several custom scripts and functions, and integrated everything so that it works seamlessly together. Simply follow the guide below, and you’ll be able to translate any game built on the Ren'Py engine with just a few clicks.

> [!NOTE]
> Languages supported in the current version: **English, Russian, Ukrainian, German, French, Spanish, Italian, Polish, Portuguese, Chinese, Japanese, Korean, Turkish, Arabic, Hindi, Indonesian, and Vietnamese.**

> [!IMPORTANT]
> This program depends on separate files and components that are not included in the main ZIP archive (they are downloaded fully automatically with the user's consent). Their list is provided in [What Gets Installed](#what-gets-installed).

> [!IMPORTANT]
> The program does **not** collect or transmit any statistics, user data, or information about user activity. It accesses the internet only in the following two cases: when online translators Google or DeepL are used (see [Choosing a Translator](#choosing-a-translator)), and when required programs and translators are downloaded (see [What Gets Installed](#what-gets-installed)).

## Table of Contents

- [Features](#features)
- [How the Program Works](#how-the-program-works)
- [Requirements and Launch](#requirements-and-launch)
- [Initial Setup: Setup Wizard](#initial-setup-setup-wizard)
- [Preparing a Game](#preparing-a-game)
- [Creating Translation Files](#creating-translation-files)
- [Choosing a Translator](#choosing-a-translator)
- [Translation Settings](#translation-settings)
- [Starting and Stopping Translation](#starting-and-stopping-translation)
- [Localized Character Names](#localized-character-names)
- [Fonts and Enabling the Language in the Game](#fonts-and-enabling-the-language-in-the-game)
- [Translation Editor](#translation-editor)
- [Log, Cache, and Saving Settings](#log-cache-and-saving-settings)
- [Save Editor](#save-editor)
- [Privacy](#privacy)
- [Limitations and Recommendations](#limitations-and-recommendations)
- [Third-Party Components and Licenses](#third-party-components-and-licenses)

---

**This document has been automatically translated into English; the exact names of the buttons may differ slightly.**

## Features

The language-switching button is located in the upper-right part of the program. The interface and all program windows are currently translated into Russian, English, Simplified Chinese, Spanish, and Brazilian Portuguese.

### Game File Preparation

- Automatic extraction of `.rpa` archives.
- Downloads `unrpyc` when needed (with the user's consent) and decompiles `.rpyc` scripts into readable `.rpy` files.
- Option to decompile existing `.rpy` files again using the `--clobber` parameter.
- Deletes the original `.rpa` files after successful extraction, with a check that extraction is complete.
- Automatic repair of broken syntax during the decompilation of `.rpyc` files.
- Automatic correction of mismatches between block IDs and string identifiers in the generated files and those in the game.

### Localization Creation

- Generates translation files using the official Ren'Py SDK.
- Automatically selects the SDK based on the Ren'Py version detected in the game. Manual selection is available if needed.
- Experimental generation of translation files using the built-in tool without the SDK.
- Generating translation files by launching the game and intercepting the text strings that load along with it.
- Selection of source and target languages.
- Creates a separate localization folder at `game/tl/<translation-code>`.
- There is full support for the Arabic language (RTL), as well as for Japanese and Korean (line-breaking rules).

### Text Translation

Translation can be performed offline or online using one of the following translators:

- Google Translate without a key - unofficial integration with the web translator.
- Google Cloud Translation API - enabled by entering a Google API key.
- DeepL API - official API, a key is required.
- LibreTranslate - machine translation using a dictionary.
- Translate Gemma and Gemma 4 - local neural models - it is precisely these that are emphasized in this program.

### Additional Processing

- Preserves Ren'Py tags, substitutions, and special markers during translation.
- Caches results separately for each translator.
- Accounts for the speaker's gender and grammatical gender for languages where word forms vary depending on whether the speaker is male or female.
- Extracts character names for additional translation.
- Checking localized strings after translation.
- Verifying localized strings using Ren'Py Lint.
- Allows manual review and editing of translations.
- Exports and imports strings for additional translation outside the program.
- Copies fonts and adds a language selector to the game's menu.
- Edits save files.
- Automatic language activation in-game, with no need for manual switching.

Once the translation is complete, a brief summary of the translator's work will be provided. The issues flagged during the review process are not necessarily translation errors; this category includes any segments that appear suspicious - even those that do not actually require translation, such as an ellipsis ("...") within a line of dialogue.

---

## How to use the program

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
8. Launch the game and continue playing—it is now localized.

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
2. Click the «Update fonts, enable language" button; this will add the font to the game and include a new language-selection option in the game's settings menu. The target language (the language into which the game has been translated) is automatically activated when the game is launched. You **must** click this button; otherwise, the translation will not appear in the game.
3. «Apply localized names» checkbox (optional): check this box if you want character names to be translated in addition to the text itself; unchecking it will restore the original names.

---

## Requirements and Launch

- Operating system: Windows 10 (x64) or Windows 11 (x64). Older systems have not been tested, but should theoretically work.
- Python: Python 3 with the `tkinter` module is required. If it is missing, the program will offer to download and install it from the official website on first launch.
- Internet: required only in two cases: when using the online Google or DeepL translators (see [Privacy](#privacy)), and when downloading the required programs and translators (see [What Gets Installed](#what-gets-installed)).
- Graphics card (optional): helps provide higher-quality translation.
- Free disk space: the minimum required for operation is 40 MB (without the SDK) or 388 MB (with the SDK). For higher-quality translation, a neural translator is recommended, this option requires 6+ GB of free space.

### Launch

1. Download the program ZIP archive and extract it into a separate folder. Do not run the program directly from the ZIP archive.
2. Run `RenPy-Translator_BB.bat`.
3. If Python with `tkinter` is not detected, confirm automatic installation. If automatic installation fails or is cancelled, install Python manually from [python.org](https://www.python.org/downloads/), making sure to include Tcl/Tk (`tkinter`).
4. The «Setup Wizard» will open on first launch.

---

## Initial Setup: Setup Wizard

The wizard opens automatically on first launch. Later, you can open it using the «Setup Wizard» button in the main window.

### "Your System" Section

The wizard displays the detected system information:

- Windows version and architecture.
- Amount of RAM.
- Graphics card and amount of video memory.
- For NVIDIA: available driver and CUDA information.
- Detected Python version.

The «VRAM for recommendations, GB» field is used to select a suitable model. If the detected amount is incorrect, you can change it manually. The «Detect Again» button repeats the hardware check.

### "What to Install: Ren'Py SDK" Section

Here you can select one or more major SDK versions and the specific releases to download. It is recommended to download not only SDK version 8 (the newest at the time of writing), but also version 7, as games using this version are still fairly common.

The version list is retrieved from the [official Ren'Py release page](https://www.renpy.org/release_list.html). SDKs are installed in the `RenPy-Translator_BB\tools\RenPy SDK` folder next to the program.

### "What to Install: Translator" Section

Google Translate is shown as an online option and does not require a separate component to be installed. Select the other options using the checkboxes.

| Wizard option | Approximate VRAM requirement | Link and brief description |
| --- | --- | --- |
| LibreTranslate | No GPU required | [https://github.com/LibreTranslate/LibreTranslate](https://github.com/LibreTranslate/LibreTranslate). Local machine translation on the CPU, lower quality than language models. |
| TranslateGemma 4 Sub E4B Q4 | About 6 GB | [https://huggingface.co/17slever17/translate-gemma-4-sub-e4b-GGUF](https://huggingface.co/17slever17/translate-gemma-4-sub-e4b-GGUF). Acceptable quality at high speed, mostly preserves the meaning and style of the original. |
| Gemma 4 12B Q4 QAT | About 8 GB | [https://huggingface.co/unsloth/gemma-4-12B-it-qat-GGUF](https://huggingface.co/unsloth/gemma-4-12B-it-qat-GGUF). Good quality: coherent and generally natural translations. Conveys the main idea, emotional nuances, the speaker's intonation and tone, and handles wordplay. |
| Gemma 4 26B A4B Q4 | 12+ GB | [https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF](https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF). Similar to Gemma 4 12B Q4 QAT. The larger model handles emotions, wordplay, and jokes better, produces more natural sentences, avoids awkward calques, and follows instructions more closely. |

For a more detailed description of each model, see [Choosing a Translator](#choosing-a-translator).

> [!IMPORTANT]
> VRAM recommendations are approximate. The setup wizard will suggest a recommended translator type. You can choose a more demanding option, but translation will be significantly slower.

### «llama.cpp» Section

This section is required for the local Translate Gemma and Gemma 4 models.

- «llama.cpp folder» - select where the program should install `llama.cpp`. A `models` subfolder will be created there.
- «Install llama.cpp version» - enable this if you want to select a specific build. You can choose a version from the list or enter a build number manually. **Important:** if the list contains both `b...` and `v1...` options, choose the `b...` option.
- «Build type» - the type of executable files:
  - Auto - the program selects a suitable option based on your hardware.
  - CUDA 13 / CUDA 12 - builds for the corresponding NVIDIA CUDA versions.
  - Vulkan - a universal GPU option for supported hardware.
  - CPU - runs on the processor without GPU acceleration.

If needed, you can return to this menu and update `llama.cpp` by checking «Install llama.cpp version» again and selecting a newer version. This will not affect the translator model files.

### Installing the Selected Components

1. Select the required SDKs and translators.
2. Specify the `llama.cpp` installation folder if you selected a neural model.
3. Click «Install Selected».
4. The wizard will show the list of components, total download size, and available disk space.
5. Confirm the installation.
6. Monitor progress and the log at the bottom of the window.

The «Cancel» button interrupts the current operation. Components that have already been installed remain on disk. When you run the wizard again, it will check the installation status. «Save Log to File...» saves the wizard log to the `logs` folder.

### What Gets Installed

- Ren'Py SDK is downloaded from the official Ren'Py website.
- `llama.cpp` is downloaded from the [ggml-org/llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases).
- Models and their corresponding MTP files are downloaded from the selected repositories on Hugging Face.
- LibreTranslate is installed into the selected Python environment using `pip`.
- Google Translate is not installed, it is used as an online service.
- `unrpyc` is downloaded separately during game preparation if the tool is not already available.

---

## Preparing a Game

### Selecting a Folder

Click «Browse...» near the top of the program and select the game's root folder, which contains a `game` folder, or select the `game` folder itself.

After you select the folder, the program attempts to detect the Ren'Py version and shows which SDK will be used to generate translation files.

### «Prepare Game (extract .rpa / .rpyc)» Button

Click «Prepare Game (extract .rpa / .rpyc)» after selecting the game folder and before creating translation files. Preparation is performed in the following order:

1. The program finds and extracts `.rpa` game archives using its own tool. Extracting `.rpa` archives is a required step, without it, neither the Ren'Py SDK nor the experimental generator can create translation files.
2. If `unrpyc` is not yet installed in the program's tools folder, the program asks to download it. Confirm the request. `unrpyc` is used to decompile Ren'Py files such as `.rpyc`. Without this tool, the Ren'Py SDK will not be able to generate translation files later.
3. `unrpyc` decompiles compiled `.rpyc` scripts into readable `.rpy` files.
4. The program performs additional checks and applies targeted fixes for certain problems that may have appeared during decompilation.
5. Wait for the operation to finish. Progress and the result are shown in the log. Depending on your PC's specifications and the size of the game, this may take a considerable amount of time. In all cases, wait until the log reports that the operation has finished.

### «Overwrite already decompiled .rpy files (--clobber)» Checkbox

It is disabled by default. If a corresponding `.rpy` file already exists next to an `.rpyc` file, the program normally does not recreate it. Enable this checkbox only if you want to force decompilation again and replace the existing results. In most cases, if the game is working properly, there is no need to do this.

### «Delete packed .rpa files» Button

This button becomes available after you select a game folder. After archives are extracted, the game folder may double in size. The «Delete packed .rpa files» button frees up space by simply deleting the archives. This is safe for the game because the regular `.rpy` files are already available.

- The program compares the list of source archives with the extraction results.
- Archives for which all extracted files have been found can be deleted after confirmation.
- If extraction was incomplete for an archive, the program displays a separate warning and requires additional confirmation.

> [!IMPORTANT]
> Do not delete `.rpa` files until you have checked the log and confirmed that the program reported successful extraction and decompilation of the game files. Deleting an archive that was not fully extracted may damage the game and require you to download it again (save files are not affected).

---

## Creating Translation Files

The «Language Settings» section contains three fields: the language to translate from («Source Language»), the target language («Target Language»), and an informational value («Translation Code»), which is filled in automatically.

### «Generate Translation Files» Button

It is recommended that you create translation files using the official Ren'Py SDK - that is, with this button. This allows Ren'Py's own rules to be used when generating identifiers for translatable strings and ensures that the files are created correctly.

Check the source and target languages, make sure the SDK's major version matches the game's version, and click «Generate Translation Files». If the SDK is not found or the game version cannot be detected, a window will appear where you can manually select an installed SDK. Wait for generation to finish, progress and results are shown in the log. Depending on your PC's specifications and the size of the game, this may take some time (usually 1-5 minutes). In all cases, wait until the log reports that the operation has finished. If the SDK reports errors in some scripts, the program may try targeted automatic fixes and repeat generation. The results of these fixes are also written to the log. If a targeted fix does not work, the problematic file will be processed separately using the experimental generator instead of the SDK.

In cases where, for some reason, the SDK reports that it has completed successfully but no translation folder or files were created (most likely because the developer has protection against modifications to the game's files), the program will create the translation files by launching the game once.

The result will be placed in the game's `game/tl/<translation-code>/` folder. After successful generation, the program also attempts to collect character names into a separate `_character_names.txt` file inside the localization folder. This file is intended for additional translation of names.

### «Experimental - Create Without SDK» Button

This mode creates translation files by bypassing the Ren'Py SDK. In some games, the Ren'Py SDK may throw an error when attempting to generate translation files, or the game might include built-in anti-piracy protection (preventing it from launching unless started via a store launcher)—in such cases, the SDK will also fail to produce any results. This generator was created for these scenarios; it mimics the official toolset by parsing `.rpy` files independently while maintaining the original syntax. Although it may be slightly less precise, it is more versatile and supports a significantly wider range of games. It is based on the latest versions of the corresponding SDKs (Ren'Py SDK 6, 7, 8) and preserves both the identifiers of translation blocks and the file structure almost entirely.

This mode is not affiliated with the official SDK, and an exact match with SDK output is not guaranteed. The generator was developed by analyzing how the SDK transforms `.rpy` files and what output it produces.

The result is also placed in the game's `game/tl/<translation-code>/` folder. After successful generation, the program attempts to collect character names into a separate `_character_names.txt` file inside the localization folder for additional translation.

> [!IMPORTANT]
> At the time of writing this README, the results are nearly identical (with a discrepancy of approximately 6–10 lines in a file of 30,000 lines—based on average values ​​and testing across more than 30 games). Although this method eliminates the need to download an additional 300–600 MB SDK and is significantly faster, it should be used only as an alternative—specifically in cases where the standard SDK fails to generate the files—rather than as a permanent replacement for all games, to avoid potential errors.

### WMIC Compatibility

The `RenPy-Translator_BB\tools\wmic-compat` folder contains an adapter for games and Ren'Py SDK versions that call `wmic.exe`, a utility removed from newer versions of Windows (it used to be a standard Windows component, but Microsoft discontinued it in newer editions). In rare cases, the Ren'Py SDK or the game itself calls this utility, which can cause errors while the program is running. When launching the SDK, the program adds `wmic-compat` to the `PATH` of the SDK child process only. The adapter uses PowerShell and CIM/WMI for local read-only queries.

The process works as follows:

1. The game or Ren'Py SDK calls a command, for example: `wmic process get Description`.
2. `wmic.cmd` intercepts the legacy command through `PATH`.
3. `wmic.ps1` parses the arguments and selects the class and properties.
4. `Get-CimInstance` retrieves the actual Windows data.
5. The response is returned in the required WMIC format through stdout.

> [!IMPORTANT]
> The system `PATH` and Windows files are not modified, and administrator privileges are not required.

---
## Choosing a Translator

The «Translator» list in the main window contains the options currently available. The fields and buttons next to it change depending on the selected mode.

### Google Translate (online)

> [!TIP]
> *Quality is between LibreTranslate and TranslateGemma: calques do occur, but the translation is more natural than crude machine translation. It tries to use phrases and idiomatic expressions, although it often does so unsuccessfully. No special system resources are required.*

If the key field is empty, the program uses an unofficial integration with Google's web translator. No local components need to be installed. Long-term availability for automated processing is not guaranteed: because this integration is unofficial, Google's algorithms may suspend or block requests to the server for 1-24 hours (this does not affect the operation of https://translate.google.com/ in a browser) at any time. The restriction may occur after just a few requests or after 30,000 lines (several small games or one large game).

If you enter your own API key, the program switches to the official Google Cloud Translation API and sends official requests without these delays.

To use it, you need an API key and a configured Google Cloud project with the Cloud Translation API enabled. Terms and possible charges depend on your Google account and pricing plan.

### DeepL (online)

> [!TIP]
> *Quality is generally comparable to Google, but subjectively a little better. No special system resources are required.*

This works similarly to the Google Cloud Translation API, but uses DeepL as the translator. There is no unofficial free integration with the service, so this option works only with an API key.

DeepL does not support all languages in the program's general list. In the current code, language pairs involving Hindi (`hi`) and Vietnamese (`vi`) are rejected by the language support check. If DeepL reports that a language is not supported, select another language or another translator.

### LibreTranslate (offline)

> [!TIP]
> *Fast, but noticeably lower quality than other offline translators. It often translates roughly and literally, and may produce unnatural phrasing, errors in meaning, and formatting problems - classic machine translation. It has minimal system requirements.*

This mode uses a local LibreTranslate server. It is installed through the Setup Wizard and runs locally.

- «LibreTranslate Address» - the server address. The program uses `http://localhost:5000` by default, if necessary, you can specify a different address before starting the program.
- «Start LibreTranslate» - starts the server in a separate console window.

On first launch, the program checks whether Argos Translate language packages are available for the selected language pair. If they are not, the program downloads them automatically.

Wait for the message confirming successful startup in the opened window (`Running on http://...:...`), then click «Test Translator».

### Translate Gemma (offline)

> [!TIP]
> *Acceptable quality at high speed. It generally preserves the meaning and style of the original, handles literary descriptions, and phrases sentences better than LibreTranslate. Some literal and somewhat unnatural expressions may occur. Requires approximately 6 GB of VRAM.*

This mode uses an 8B-parameter neural language model specifically trained for dialogue and taking conversational context into account. It runs through `llama.cpp`. It is also installed through the Setup Wizard and runs locally.

- «Translate Gemma Address» - the API address of the running `llama-server`, the default is `http://127.0.0.1:8080`. If necessary, you can specify a different address before starting the program.
- «Start Translate Gemma» - starts the server in a separate console window. Set the [Translation Settings](#translation-settings) before starting it.

Wait for the successful startup message in the opened window (`server_on_li: listening on http://...:...`), then click «Test Translator».

### Gemma 4 (offline)

> [!TIP]
> *Good quality: translations are coherent and generally natural. The model conveys the main idea, emotional nuances, intonation, and the speaker's tone, and handles wordplay. Calques, awkward collocations, and grammatically imperfect constructions may occasionally occur. The text is closer to literary prose than to machine translation and is comfortable to read. Requires 8+ GB of VRAM.*

This mode uses a neural language model (12B or 26B parameters, depending on the installed model). It runs through `llama.cpp`. It is also installed through the Setup Wizard and runs locally.

- «Gemma 4 Address» - the API address of the running `llama-server`, the default is `http://127.0.0.1:8080`. If necessary, you can specify a different address before starting the program.
- «Start Gemma 4» - starts the server in a separate console window. Set the [Translation Settings](#translation-settings) before starting it.

Wait for the successful startup message in the opened window (`server_on_li: listening on http://...:...`), then click «Test Translator».

> [!IMPORTANT]
> If you want to use a different model (not necessarily Gemma), make sure you have enough VRAM and that the selected model supports running through `llama.cpp`. Specify your `.gguf` model in the file selection field, the program should work without any problems.

### «Test Translator» Button

Sends a test string to the selected translator and displays a brief readiness summary. The button does not launch any models, it is intended only to check whether the program is ready. Before clicking it, start the selected model or enter an API key.

---

## Translation Settings

### Local Model Settings

For Gemma-family neural translators, a separate `llama.cpp` settings section called «Translation Settings» is displayed.

| Field | Meaning | Recommendation |
| --- | --- | --- |
| `llama.cpp` folder | Folder containing `llama-server.exe` | Specify the folder of the installed build. If llama was installed by the program, the path will be filled in automatically. |
| `.gguf` model | Selected model file | Select a compatible GGUF file. If the `.gguf` file was installed by the program, the path will be filled in automatically. |
| GPU layers (`-ngl`) | Number of model layers offloaded to the GPU, affects GPU load | Leave the automatic value. |
| Number of slots (`-np`) | Number of parallel server slots, affects program speed | Do not increase it unnecessarily: the context is divided among the slots. |
| Context window (`-c`) | Server context size | Increase it if the test response is cut off or there is not enough context, account for distribution across `-np`. |
| Tokens in response (`-n`) | Maximum generation length | Increase it if the test indicates that the response is cut off by the limit. |
| MTP tokens to draft | MTP-head setting for a compatible model. Speeds up generation. | `0` disables MTP, allowed values are `0` to `4`. A corresponding MTP file is required for any non-zero value. |

> [!IMPORTANT]
> The number of slots (`-np`) and the number of MTP tokens may increase generation speed, but once a threshold is exceeded (the threshold must be determined experimentally for each system), overall speed begins to decrease - potentially becoming slower than the default baseline. If you understand what these values mean, you can tune them for your system. Otherwise, the program uses more conservative, universal values that are best left unchanged.

Numeric parameter fields can be left empty so that the program uses its internal default values. The Setup Wizard may fill in recommended parameters for the selected model.

After you click «Start ...», a separate console window opens. Do not close it while the server is running. To change the parameters, stop and restart the server.

### Translation Style: «Precise», «Balanced», «Free»

This setting is available only for Translate Gemma and Gemma 4. It changes the neural model's generation parameters.

- «Precise» - a more restrained translation, with more accurate wording and style. It may produce somewhat "clunky" phrasing or translate expressions in a very literal, "straight-on" way.
- «Balanced» - a compromise between accuracy and naturalness, recommended. The most restrained option: it offers more variety and a "human" touch, without excessive liberties that would cause the phrase to lose its meaning.
- «Free» - a more varied translation, with freer wording and style. Sometimes it can stray too far from the original idea and allow phrases to be restructured in a way that causes the sentence to lose its meaning.

To change this setting, stop and restart the server.

### Neural Model Prompts

A prompt is an instruction or input provided to a generative model. It tells the model what to do, how to behave, and what is expected of it.

The program reads `.txt` files from the `prompts` folder. Several prompt options are included with the program. You can edit them or load your own `.txt` file, the program will accept it. You can use `{SRC_LANG}` and `{DEST_LANG}` inside the prompt text. The program replaces them with the names of the languages selected in [Language Settings](#creating-translation-files), such as `English` and `Russian`. The folder can contain any number of prompt files.

I recommend leaving the default option - Prompt №1.

### Placeholder

The «Placeholder» field specifies a marker that the program uses to temporarily protect Ren'Py tags, variables, service codes, markers, and substitutions from being changed by the translator. If a translation file contains a construct such as `(/...)`, `[...]`, or another special expression, the program replaces it with the selected marker, for example `{TAG1}`, `{TAG2}`. Otherwise, the translator may distort, remove, or damage a game tag, which can negatively affect the translation.

I recommend keeping the default placeholder, `{tag{N}}`, as translators are least likely to confuse it. You can also specify your own tag in the program, it must contain `{N}` and have text both before and after it.

### Batches and Request Delay

For Google Translate, DeepL, and LibreTranslate, fields are available to adjust the speed and size of requests sent to the translator. Neural models translate line by line without delays, so these fields are hidden for them.

- «Lines per batch» - the number of lines sent in one batch.
- «Request delay, sec» - the pause between requests.

### Account for Speaker Gender

If word endings, prepositions, or other forms in your language depend on whether the speaker is male or female, you can enable the «Account for Speaker Gender» checkbox. This helps the translator identify who is speaking and use the correct word forms. If the main character in the game is female, also enable «Player Is Female».

If your language does not have this feature and you do not understand what this setting means, the field will be hidden for the selected «Target Language».

For Translate Gemma, the setting is called «Strict Gender Agreement» and uses a slightly different mechanism for translating lines. The model should generally be able to identify a character's gender on its own, but for some reason it occasionally gets it wrong. If you notice the same problem, enable this checkbox.

---

## Starting and Stopping Translation

Before starting, check the following:

1. The correct game folder is selected.
2. The game files have been prepared using «Prepare Game (extract .rpa / .rpyc)».
3. The localization folder has been created using the Ren'Py SDK or the experimental generator.
4. A translator is selected and all its parameters are set in «Translation Settings».
5. The correct source and target languages are selected in «Language Settings».
6. The required server is running and responding («Start ...» and «Test ...» buttons).

### «Overwrite Already Translated Lines» Checkbox

Disabled by default. In this mode, the program skips lines that already have a translation. Enable it if you want to translate the lines again using a different translator or perform the translation from scratch. Lines edited manually in the [Translation Editor](#translation-editor), or marked as not requiring translation, should not be overwritten by automatic translation.

### «Use Translation Cache» Checkbox

Enabled by default. Translations are saved to a cache inside the target-language folder. When you run the program again, it skips results that have already been obtained, so identical lines do not need to be translated again. The cache is saved as translation progresses, so lines that have already been translated should not be lost if the process is stopped or an error occurs. The cache is separate for each translator, one translator's results do not replace another's.

### «Start Translation» and «Stop» Buttons

«Start Translation» begins translating `.rpy` and `.txt` files in the selected `game/tl/<translation-code>` folder. While the process is running, the program displays the status, progress, additional information, and an estimated remaining time. When the task is complete, the log displays a brief summary.

«Stop» stops the current translation. Results that have already been saved are retained.

> [!TIP]
> Once the translation process is complete, it is recommended to select a different delimiter (for example, Zqtx{N}xtqZ) and run the game translation again. The tool will process ONLY those lines where an error occurred during the previous pass—specifically, instances where the delimiter was not preserved correctly. This step will help translate most of the remaining lines.

## Localized Character Names

While generating localization files, the program attempts to find character definitions in the source files and creates a corresponding file in the translation folder. This file is translated in the same way as the game itself.

To display localized names in the game, check «Apply Localized Names» after the translator has finished successfully. To restore the original names, uncheck it.

## Fonts and Enabling the Language in the Game

After translation is complete, be sure to click «Update Fonts, Enable Language». It performs several actions:

1. Copies a set of fonts from the program's `game/fonts` folder into the selected game.
2. Creates a separate file, `game/_RenPy-Translator-BB-font_styles_<translation-code>.rpy`, containing Ren'Py font settings and any custom styles discovered.
3. Locates the game's settings file—by filename and/or content—and adds a language selection button to the game's settings menu (this option can be placed anywhere on the screen or within any tab).
4. Creates a file `game/zz_translator_default_language.rpy` with reconfiguring the default language for the game. At launch, the game will already be in the target language.

Before doing this, select one of the fonts from the drop-down list below the button; this font will then be transferred into the game.

> [!IMPORTANT]
> Not all games include a font that supports the target language. The program includes a font that covers the largest possible number of languages (and, in my opinion, is suitable for a text-based game). For Arabic, Korean, and Hindi, the standard Noto Sans font is used. If you do not like the included font, choose another font that you prefer (the section below explains where to put fonts) and click «Update Fonts, Enable Language» again.

### Where to Put the Font Set

The font set is located in the program directory: `\RenPy-Translator_BB\game\fonts`.

The program identifies fonts by the `*-Regular` and `*-Bold` suffixes. The `*-Light` file is optional and is used as an additional option for character names if they have their own `who_font`. If you plan to play with translated character names, be sure to include a font with the `*-Light` suffix.

---

## Translation Editor

<p align="center">
  <img src="RenPy-Translator_BB/images/lines.png" width="800" alt="lines">
</p>

The «Translation Editor» tab opens a table containing problematic lines in the selected localization. After translating a game, the program may report untranslated lines, lines with suspicious lengths, missing placeholders, and other issues. This tab is intended for manually fixing lines if you want to review and adjust translations that were not handled automatically before playing the game. Manual edits are placed in a separate tab and protected from being translated again.

### «Show» Filter

- «Untranslated» - lines with no translation.
- «All Lines» - the complete list of game lines.
- «Manually Edited» - lines edited manually.
- «No Translation Required» - lines that do not need translation.
- «Suspicious» - lines that may contain a translation problem.
- «Names» - contents of the character names file, useful for editing names.
- «System» - lines from Ren'Py system files: settings, main menu, scenes, and so on.

### Editing and Status Markers

Double-click a row in the «Translation» column to open the translation editor. After making a manual correction, click «Apply» to save the line in memory.

Click «Correctly Translated» / «No Translation Required» to move a line into the corresponding group. Use Ctrl or Shift to select multiple lines.

Click «Refresh List» to update the list, or «Undo Last Edit» to undo the most recent action.

You can also open a context menu containing these items by right-clicking the table.

### Exporting/Importing Lines

The translation models included in the program are not as "smart" as cloud models such as ChatGPT, Claude, Gemini, and so on. The Translation Editor has an «Export/Import Lines» button that offers two actions:

1. «Export Lines to .txt / .XLSX» - saves the original text from the «Suspicious» and «Untranslated» groups, along with the prompt selected in the main program window, to a text document. You can upload this file to any language model, all the data and instructions are already included. The model will return a translated file.
2. «Import Translated .txt / .XLSX» - after the neural model returns a file containing the translated lines, click this button and load the file back into the program. Do not change the identifiers, structure, or order of the records. The program checks the translations against the instructions, lines that pass validation are applied and written to the game. The remaining lines are marked as «Note».

An option for cases where there are a great many lines, and you either can’t be bothered to edit them manually or simply have no desire to do so.

---

## Log, Cache, and Saving Settings

<p align="center">
  <img src="RenPy-Translator_BB/images/logs.png" width="500" alt="logs">
</p>

### Log

The message window at the bottom of the program displays information about game preparation, localization generation, translation, errors, and other messages showing the program's status and progress.

«Save Log to File...» exports the current log page to the `logs` folder in the program's root directory.

### Clearing the Cache

«Clear Translator Cache» deletes only the cache for the selected translator and current game. Existing translations in the `game/tl/<translation-code>` folder are not deleted.

### Saving Settings

The program settings are stored in the `_translator_settings.json` file in the `RenPy-Translator_BB` folder. It stores the selected settings, such as the current game, languages, translator type, model parameters, and checked boxes.

> [!IMPORTANT]
> The «Remember Key» checkbox is available for Google and DeepL. If enabled, the key is saved in the same settings file in **unencrypted** form. This file is stored locally on your computer and is not transmitted anywhere.

---

## Save Editor

This is a small utility for viewing and editing Ren'Py game save files. It allows you to change game parameters and values: money, resources, character stats, relationships, story flags, progress, and more.

Launch it using the «Save Editor» button at the top of the main program window. Select the required save (latest manual save, latest auto-save, or one from the full list), and the editor window will open.

### Editor Window

<p align="center">
  <img src="RenPy-Translator_BB/images/editor.png" width="500" alt="editor">
</p>

At the top are two fields for searching by variable name and value to find a specific entry. The «Hide internal (_name) variables» checkbox hides technical variables that are usually not needed for editing.

To change a value, double-click it with the left mouse button. Right-click to open the context menu.

The «My Edits» section on the right side of the window displays all modified variables, their original values, and their new values. You can restore the original value of an individual variable or revert selected/all edits.

**All Data tab:**
This tab displays all game variables and their values.

**Cheats tab:**
It has the same functionality and operation as the previous tab, but automatically finds the game parameters that are most interesting to change and sorts them into categories:

- Money.
- Resources and items.
- Stats and skills.
- Relationships and affection.
- Story and events.
- Experience, levels, and game progress.
- Flags and unlocks.
- Other numbers.

### Saving Changes

When you have finished editing, click «Save (Ctrl+S)». If you need to save the result to a separate file, click «Save As...». When saving, the program automatically creates a backup copy of the original file with the `.bak` extension.

After a save file is modified, Ren'Py may display a warning that the file was created on another device. This is normal: the program changes the save file's digital signature. Simply confirm the notification.

> [!IMPORTANT]
> Before editing, it is advisable to make a copy of the game save just in case (or perform the changes in a separate save slot). This will let you restore your progress if the modified save turns out to be broken.

---

## Privacy

Choose a translation method with the confidentiality of game text and the terms of the relevant service in mind. How text is processed depends on the selected translator:

- Translate Gemma / Gemma 4 - requests are processed by a local `llama.cpp` server on your computer, game strings are not sent to a cloud AI provider. No internet connection is required for this mode.
- LibreTranslate - requests are processed by your own local server on your computer, game strings are not sent to a cloud AI provider. No internet connection is required for this mode.
- Google Translate without an API key - requests are processed by Google, text is sent to the unofficial Google Translate web service. An internet connection is required.
- Google Translate with an API key - requests are processed by Google, text is sent to the official Google Cloud Translation API service. An internet connection is required.
- DeepL API - requests are processed by DeepL, text is sent to the official DeepL API service. An internet connection is required.

---

## Limitations and Recommendations

- Make a copy of the original game before processing it - the program may extract archives and create or modify game files. You can delete the copy after translation is complete.
- Successful decompilation of game files depends on the version and specific features of each game. Not all non-standard or damaged scripts can be processed, although the program attempts to repair damaged files.
- The built-in experimental translation-file generator does not recognize every Ren'Py construct, compatibility with a specific game is not guaranteed. For ordinary scripts, generation through the official SDK is preferable.
- Translation quality depends on the selected translator, model, prompt, language pair, and context.
- The unofficial Google Translate endpoint may restrict access and temporarily stop responding to requests.
- The program attempts to preserve Ren'Py tags and substitutions, but compatibility with every game and non-standard script packaging method is not guaranteed. If something does not work, please contact me or submit a bug report.
- Deleting or modifying files distributed with the program may cause incorrect operation and/or various errors.
- In the current version distributed as a ZIP archive, the program's Python files and BAT/PowerShell scripts are included, but some auxiliary resources are not.

---

## Third-Party Components and Licenses

RenPy-Translator\_BB uses third-party tools and services that may be downloaded separately at the user's request. Their list, authors, sources, and license information are provided in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

The program is distributed under the terms of the [MIT License](LICENSE). The main project's license does not replace the licenses of third-party programs, components, models, or fonts.
