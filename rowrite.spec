import sys

from PyInstaller.utils.hooks import collect_submodules

mac = sys.platform == "darwin"
name = "RoWrite Revival"
backend = "corebluetooth" if mac else "winrt"
analysis = Analysis(
    ["desktop.py"],
    datas=[("LICENSE", ".")],
    hiddenimports=collect_submodules("bleak.backends." + backend),
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive, analysis.scripts, [], exclude_binaries=True,
    name=name, console=False, upx=False,
)
folder = COLLECT(executable, analysis.binaries, analysis.datas, name=name, upx=False)
if mac:
    app = BUNDLE(
        folder, name=name + ".app", bundle_identifier="io.github.tr-arman.rowrite-revival",
        info_plist={
            "NSBluetoothAlwaysUsageDescription": "Find your RoWrite 2 and copy handwritten pages to this Mac.",
            "NSBluetoothPeripheralUsageDescription": "Connect to your RoWrite 2 notebook.",
            "NSHighResolutionCapable": True,
        },
    )
