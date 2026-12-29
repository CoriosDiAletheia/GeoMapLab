# GeoMapLab 1.2.2 for phones

The calculation engine of desktop version 1.2.2, with a touch interface. The maps are calculated on the phone, without an account and without a server of ours.

| File | Size | What it is |
|---|---|---|
| `GeoMapLab-1.2.2-Android.apk` | 100 MB | **Recommended.** Everything, with the infrastructure of Mexico offline |
| `GeoMapLab-1.2.2-Android-light.apk` | 23 MB | Without the infrastructure of Mexico and without search by place name (coordinates do work) |
| `GeoMapLab-1.2.2-iOS-unsigned.ipa` | | Experimental, for people who can sign apps themselves. See below |

## Install on Android 8 or later

Open the `.apk` on the phone and allow your browser or file manager to install apps when Android asks. The app is not in Google Play, so Play Protect may show a warning. The two files are the same app: install one, and installing the other later replaces it and keeps your maps.

The first start takes longer than the next ones. Maps from Sentinel-2 can download 50 MB or more each: use Wi-Fi.

Every APK is signed with this certificate (SHA-256):

`5e5e205c98043762782358ae82ac0948cc18f6b442be46e8af909d7b85804cd1`

## iPhone and iPad (iOS 16.4 or later)

Apple only installs apps signed with an Apple developer account, and this file is not signed. It does not install by opening it: you need a tool that signs it with your own Apple account, or to build it from `mobile/ios` with Xcode. On an iPhone, keep the app open while it calculates.

## What is different from the desktop version

- The largest map depends on the memory of the phone: between 5 and 30 million pixels.
- Infrastructure lines are simplified, so their lengths differ by about 1 %.
- It adds your location, drawing areas by touch, sharing results, and on Android it keeps calculating with a notification when you leave the app.

## What was tested

- 49 of the 51 maps were compared with the desktop version on the same areas and give the same result, except for the infrastructure lengths. The topographic profile and the pipelines map (in a place that has pipelines) were not compared.
- Android was tested on an Android 16 emulator. The iPhone app was tested only in a simulator, where it made three maps and a report. Neither was tested on a real phone by us before publishing.
- The 5 m terrain of INEGI was not tested on the phone version.

Found a problem? [Open an issue](https://github.com/CoriosDiAletheia/GeoMapLab/issues) with your phone model and the map you were making.

## Build it

With Python 3.12 or later, Node 24, and JDK 21 with the Android SDK (or Xcode with XcodeGen):

```sh
python mobile/build.py                             # page, engine and libraries, in mobile/build/www
cd mobile/android && ./gradlew assembleRelease     # Android; without a signing file it makes an unsigned APK
cd mobile/ios && xcodegen                          # iPhone; then open GeoMapLab.xcodeproj
```

The infrastructure is packed from the database that desktop version 1.2.2 downloads: `python mobile/tools/infra.py infraestructura.sqlite mobile/build/infra.bin`. It is also inside the full APK, as `assets/infra.bin`. Without it, the app is built without that panel.

The Python engine of [`versions/1.2.2`](https://github.com/CoriosDiAletheia/GeoMapLab/tree/main/versions/1.2.2) runs unchanged on [Pyodide](https://pyodide.org). `engine/` adapts it to the phone, `web/` holds the touch interface, and `android/` and `ios/` are the two small native apps.

## License

[GPL-3.0](https://github.com/CoriosDiAletheia/GeoMapLab/blob/main/LICENSE). Components and data that travel inside the app: [THIRD-PARTY.md](https://github.com/CoriosDiAletheia/GeoMapLab/blob/main/THIRD-PARTY.md). The infrastructure is © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), under the [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
