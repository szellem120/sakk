# Chess Assistant – mobil verzió (iOS + Android)

Ez a `d:\sakkprogram.py` asztali program mobilra készült másolata.
Ugyanazokat a funkciókat tartalmazza:

- **Asszisztens mód:** Stockfish-ajánlás a lépéseidhez.
- **Creative Mode:** szabad figuramozgatás, extra figura felhelyezése
  panelből (Vezér/Bástya/Futó/Huszár/Gyalog, fehér vagy fekete),
  gyalogátváltozási ablak az utolsó sorra lépéskor.
- **Practice Mode:** játék közvetlenül a Stockfish ellen,
  állítható nehézségi szint (0–20), edzői értékelés minden lépésedre,
  „Tipp kérése”, készségértékelés (ACPL, pontosság, becsült Elo,
  fejlődéstörténet a böngésző helyi tárolójában).
- **Zöld lépésajánlás kapcsoló:** ki-be kapcsolható, kikapcsoláskor
  a zöld mezők azonnal eltűnnek.
- **Interaktív edző chat:** kérdezz rá a lépésre (pl. „Miért ezt a
  lépést ajánlod?”), a Stockfish válaszol, és nyilakat rajzol a
  táblára (zöld = ajánlott lépés, narancssárga = folytatás).

## Teljesen offline

A motor a Stockfish 16 lite (single-thread WASM) buildje, amely
helyben fut a telefonon/böngészőben. A sakkszabályokat a helyi
`chess.js` kezeli. Nincs semmilyen hálózati hívás: az első betöltés
után a service worker minden fájlt gyorsítótáraz, így a program
internete nélkül is korlátlanul használható (PWA-ként telepítve is).

## Futtatás fejlesztéshez / kipróbáláshoz

A böngésző biztonsági okokból fájlrendszerből (file://) nem engedi
a modult és a WASM motort betölteni, ezért helyi szervert kell
használni. A `sakk_mobile` mappában:

```
python -m http.server 8000
```

majd nyisd meg: http://localhost:8000

## Telepítés telefonra (PWA, iOS és Android)

1. Tedd közzé ezt a mappát egy statikus hosztingon (pl. GitHub Pages,
   Netlify, Cloudflare Pages), vagy futtasd a fenti szervert a helyi
   hálózaton (`python -m http.server 8000`, a telefon ugyanazon a
   Wi-Fi-n legyen; a címet pl. `http://192.168.1.50:8000`).
2. **Android (Chrome):** nyisd meg az oldalt → menü (⋮) →
   „Alkalmazás telepítése” / „Hozzáadás a kezdőképernyőhöz”.
3. **iPhone (Safari):** nyisd meg az oldalt → Megosztás →
   „Hozzáadás a Főképernyőhöz”.
4. Ezután ikonnal indul, teljes képernyőn, internet nélkül is.

## Natív iOS/Android app készítése (Capacitor)

A mappában található `capacitor.config.json` alapján:

```
npm init -y
npm install @capacitor/core @capacitor/cli
npx cap init --web-dir .
npx cap add android
npx cap sync
# Android APK/AAB: nyisd meg az "android" mappát Android Studio-ban,
# majd Build > Build App Bundle / APK.
```

iOS-hez Mac és Xcode szükséges:

```
npx cap add ios
npx cap sync
# iOS: nyisd meg az "ios" mappát Xcode-ban, majd Product > Archive.
```

Megjegyzés: az iOS-es build csak Mac gépen végezhető el (az Apple
korlátozása), Windowson csak az Android és a PWA készül el.

## Fájlok

- `index.html`, `style.css`, `app.js` – a felület és a játéklogika
- `chess.js` – sakkszabályok (chess.js 1.0, helyi másolat)
- `stockfish-nnue-16-single.js`, `stockfish-nnue-16-single.wasm` – Stockfish 16 lite motor (helyi)
- `manifest.webmanifest`, `service-worker.js`, `icon.svg` – PWA/offline
- `capacitor.config.json` – natív csomagoláshoz

Ha a Stockfish WASM egy adott böngészőben nem indulna el (régi
eszköz), a program automatikusan a beépített tartalék motorra vált,
így minden funkció akkor is működik.
