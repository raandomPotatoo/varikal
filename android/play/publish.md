# Putting Varikal on Google Play

You need a [Play Console account](https://play.google.com/console/signup). To sell the app you also need a payments profile there.
Google changes its forms now and then; where they differ from this page, follow Google.

## 1. Make your upload key, once

Only you should ever have this file and its password. Keep a copy somewhere safe, and never put it on GitHub.
Install a [JDK](https://adoptium.net/), open a terminal in the folder with `Varikal-1.0.0-unsigned.aab`, and run:

```bash
keytool -genkeypair -v -keystore varikal-upload.jks -alias varikal -keyalg RSA -keysize 4096 -validity 10000
```

## 2. Sign the app

```bash
jarsigner -sigalg SHA256withRSA -digestalg SHA-256 -keystore varikal-upload.jks -signedjar Varikal-1.0.0.aab Varikal-1.0.0-unsigned.aab varikal
```

`Varikal-1.0.0.aab` is what you upload. Let Google manage the app signing key when it offers to.

If you build it yourself instead, make `android/keystore.properties` with `storeFile`, `storePassword`, `keyAlias` and `keyPassword`, and run
`./gradlew bundleRelease`. That file is ignored by git.

## 3. Create the app

*Create app*: App, Paid (or Free; a free app cannot become paid later), default language English. The app's ID, `app.varikal.studio`, is fixed after
the first upload.

## 4. Fill in the forms

| Form | Answer |
|---|---|
| Privacy policy | Put [privacy.md](privacy.md) on a public web page with your contact details, and give its address |
| App access | Everything is available without an account |
| Ads | No |
| Data safety | Collects no data, shares no data. Everything is processed on the device. The link to the PC is started by the user, encrypted, and goes only to the user's own computer |
| Content rating | Utility. No violence, no user content shared inside the app |
| Target audience | 18 and over, or 13 and over. Not for children |
| Category | Video Players & Editors, or Music & Audio |

**Permissions:** camera (filming yourself while singing, being the PC's camera, and scanning its code), microphone (recording your voice) and
internet (the two files, and the PC). There is no permission for photos and videos, because Android's own picker is used, and no
foreground service, so neither needs a declaration.

**Pictures** are in this folder: `icon-512.png`, `feature-1024x500.png` and the phone screenshots. The text is in [listing.md](listing.md).

## 5. Test, then publish

1. Upload to *Internal testing* first, and install it on your own phone from there.
2. A personal account made after 13 November 2023 must then run a [closed test with at least 12 people for 14 days in a row](https://support.google.com/googleplay/android-developer/answer/14151465?hl=en) before it can publish.
3. Then apply for production access and publish.

## For every update

Raise `versionCode` by one and set `versionName` in `app/build.gradle.kts`, build, sign with the same key and upload.
