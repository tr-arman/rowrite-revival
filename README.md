# RoWrite Revival

Copy handwritten pages from a Royole RoWrite 2 to your computer over Bluetooth.
Browse them offline or export a page as PDF, SVG or PNG. No account or cloud
service is required. This is an independent project, not a Royole product.

![Handwritten on my RoWrite 2: Hello World! This device has been resurrected by TR-ARMAN, followed by a smiley face.](handwriting.png)

## Why I made this

After Royole went bankrupt, I couldn't use the original app to get my notes
off my RoWrite 2. The pen still worked. The notebook still recorded every
stroke. It made no sense to retire perfectly good hardware just because I
couldn't sign in to an app.

I wanted to open my notebook, write on paper and get a copy on my computer.
The note above is what that looks like now.

## Install

Download the ZIP for your computer from [Releases](https://github.com/tr-arman/rowrite-revival/releases).

- **Mac with Apple silicon:** unzip, move RoWrite Revival to Applications and
  open it. Allow Bluetooth access when prompted.
- **Windows x64:** extract the entire ZIP, then open `RoWrite Revival.exe`
  inside the extracted folder. Keep the supporting files alongside it.
  The app opens on Windows, but Bluetooth sync hasn't been verified there yet.

These are preview builds. They have no verified publisher signature or Apple
notarization. If your computer blocks the app, use the source instructions below
or check with your administrator. Don't disable system security.

## Copy your pages

1. Turn Bluetooth on. Open the notebook cover and disconnect any other client.
2. Click **Find notebooks**. Select your notebook if more than one appears.
3. If you've linked the notebook to an account, enter its [device password](#device-password),
   not your Royole account password. Otherwise leave the field blank.
4. Click **Connect & sync**. Keep the pen off the paper until sync finishes.
5. Select a page to preview or export it. To save PDFs after each sync, choose
   an auto-PDF folder for this session.

**Changing sheets:** while the notebook is awake and disconnected, lift the
pen and briefly press the power button. Two flashes confirm a new digital
page. Turning the paper alone won't separate your notes.

If discovery misses the notebook, wake it during the scan and check Bluetooth
permissions. Discovery looks for the RoWrite 2 transfer service and an `RY02`
name. Sync requires file mode. Live writing isn't supported.

## Device password

If you never changed the connection password, look for the serial number on
your notebook or its original packaging. Royole used the **last six characters**
as the initial password. Keep any letters and leading zeros exactly as printed.
The name in **Find notebooks** may match the serial, but it can be renamed.
Don't post your serial number or a screenshot showing it.

If you changed the password and still have access to the original app, look
under **Settings > RoWrite Device > Reset RoWrite Connection Password**.
RoWrite Revival can't change or recover a forgotten password.

**A hardware reset erases all pages stored on the notebook.** Don't reset it
if it holds the only copy of your notes. First open your exported files and
make sure you have everything you need.

As a last resort, Royole's original instructions say to press the recessed
reset button in the small hole beside the power button with a suitable pin.
I haven't verified whether this also clears the account binding or restores
the initial password on every firmware version.

## Your data

Sync leaves the originals on the notebook. Unchanged pages aren't duplicated;
writing more on an existing page saves a new version. The local archive includes
raw handwriting and the local Bluetooth identifier. Passwords aren't saved.
Back up `rowrite.sqlite3` while the app is closed:

- macOS: `~/Library/Application Support/RoWrite Revival/`
- Windows: `%LOCALAPPDATA%\RoWrite Revival\`

The archive isn't encrypted by this app. Choose a private export folder.

## Run from source

Use Python 3.13 with Tk. From the project directory:

```sh
python -m venv .venv
```

Activate with `source .venv/bin/activate` on macOS or
`.venv\Scripts\activate.bat` in Windows Command Prompt. On macOS the initial
Python command may be `python3` instead of `python`.

```sh
python -m pip install -r requirements.txt
python desktop.py
```

To build for the current platform, run `python -m PyInstaller rowrite.spec`.
The application appears in `dist/`.
