# Chess Assistant – natív mobil app (Flutter)

Ez a `d:\sakkprogram.py` asztali program **natív Flutter** újraírása,
amely iOS-en és Androidon is fut. A korábban készült webes változat
(`D:\sakk_mobile`) változatlanul megmaradt, ez a projekt attól
független.

## Funkciók (ugyanazok, mint az asztali verzióban)

- **Asszisztens mód:** Stockfish-ajánlás minden lépés után, zöld
  mezőkkel jelölve.
- **Creative Mode:** szabad figuramozgatás, következő játékos választó,
  extra figura felhelyezése panelből (Vezér/Bástya/Futó/Huszár/Gyalog,
  fehér vagy fekete), gyalogátváltozási ablak az utolsó sorra
  lépéskor / felhelyezéskor.
- **Practice Mode:** játék a Stockfish ellen állítható nehézségi
  szinttel (0–20, kb. 400–2400+ Elo), edző minden lépés után
  osztályoz (★/✓/?/✕, cp-veszteség, legjobb lépés magyarázata),
  „Tipp kérése”, készségértékelés (ACPL, pontosság, becsült Elo,
  fókusz-tipp), a befejezett játékok története az eszközön tárolva.
- **Zöld lépésajánlás kapcsoló:** csak bekapcsolva látszanak a zöld
  mezők; kikapcsoláskor azonnal eltűnnek.
- **Interaktív edző chat:** az „Edző és értékelés” fülön kérdezhetsz
  (pl. „Miért ezt a lépést ajánlod?”), a Stockfish válaszol, és
  nyilakat rajzol a táblára (zöld = ajánlott lépés, narancssárga =
  valószínű folytatás).
- **Teljesen offline:** nincs hálózati hívás; a motor az eszközön fut.

## A motor (Stockfish) platformonként

- **Android:** a Stockfish natív binárisa az APK-ban kap helyet
  (`assets/stockfish/stockfish`), az app futásidőben kicsomagolja és
  UCI folyamatként indítja. A binárist a `tools\fetch_stockfish_android.ps1`
  szkript tölti le, vagy kézzel kell az `assets\stockfish\` mappába
  tenni egy arm64-v8a Android buildet.
- **iOS:** az Apple nem engedi külön futtatható fájl indítását, ezért
  ott a program az **automatikus tartalék Dart motort** használja
  (negamax, anyag+PST értékelés), amely minden funkcióval működik,
  csak gyengébben számol. A valódi Stockfish iOS-en FFI-en keresztül,
  statikus könyvtárként köthető be (ld. lent a megjegyzést).
- **Asztali fejlesztésnél** (Windows/macOS/Linux) a rendszer PATH-on
  lévő `stockfish` indul, vagy a `STOCKFISH_PATH` környezeti
  változóval adhatod meg.

Ha a Stockfish bináris hiányzik, az app nem áll meg: a tartalék
motor veszi át, és a Practice Mode nehézségi szintje továbbra is
beállítható (a tartalék motor ugyanazt a 0–20 skálát követi).

## Build lépések

Ehhez a projekthez Flutter SDK szükséges (a `lib/` mappa és a
`pubspec.yaml` kész; az `android/` és `ios/` platformmappákat az
első `flutter create` generálja le):

```
# 1) Platformmappák generálása (a meglévő lib/ és pubspec megmarad)
flutter create . --project-name chess_assistant

# 2) Stockfish Android bináris letöltése (kihagyható, lásd fent)
powershell -ExecutionPolicy Bypass -File tools\fetch_stockfish_android.ps1

# 3) Futtatás eszközön/emulátoron
flutter run

# 4) Kiadható Android csomag (APK / AAB)
flutter build apk --release
flutter build appbundle --release
```

### Android

- Szükséges: Android SDK + JDK 17 (pl. Android Studio). Az APK
  arm64 eszközökre készül; a Stockfish binárisnak is arm64-v8a-nak
  kell lennie, különben az app a tartalék motorra vált.

### iOS

- Szükséges: Mac + Xcode. Miután a `flutter create` legenerálta az
  `ios/` mappát: `flutter build ios` (vagy nyisd meg az
  `ios/Runner.xcworkspace`-t Xcode-ban).
- A valódi Stockfish bekötése iOS-re: a Stockfish motort statikus
  könyvtárként kell lefordítani iOS arm64-re, és a UCI ciklust
  FFI-híddal kell meghajtani (így működik pl. a Lichess mobil app
  megoldása is). A Dart oldali felület ehhez az `engine.dart`-ban
  lévő `ChessEngine` absztrakció: egy új `StockfishFfiEngine`
  osztályt kell megvalósítani, amely a meglévő UCI üzeneteket
  az FFI függvényeknek adja át. Addig is a tartalék motor szolgál
  ki minden funkciót iOS-en.

## Projektstruktúra

- `lib/main.dart` – képernyő, módok, Practice/Creative logika,
  edző, készségértékelés, chat
- `lib/board_widget.dart` – tábla rajzolása, kockák, jelölések,
  nyilak (CustomPainter)
- `lib/chess_logic.dart` – teljes sakkszabálymotor Dartban
  (lépésgenerálás, sáncolás, en passant, gyalogátváltozás, SAN,
  FEN, döntetlen-szabályok)
- `lib/engine.dart` – UCI motorfelület: Stockfish folyamat
  (Android/asztali) + beépített tartalék motor (isolate-ban fut)
- `lib/coach.dart` – lépésosztályozás, edzői tippek,
  Elo-becslés, kiértékelés formázása
- `assets/stockfish/` – ide kerül az Android Stockfish bináris
- `tools/fetch_stockfish_android.ps1` – bináris letöltő szkript
- `pubspec.yaml` – függőségek: csak Flutter SDK + `path_provider`
  (a készségértékelési előzmények helyi mentéséhez)

## Megjegyzés a tartalék motorról

A `FallbackEngine` egy saját, anyagértékeléses negamax kereső
(1–3 mélység, nehézségi szinttől függően véletlen gyengítéssel).
A felületet nem blokkolja, mert külön isolate-ban fut. Ahol a
Stockfish bináris elérhető, mindig az erősebb motor számol.


## Frissítések: Undo-javítás és támadás-nyilak

- **Practice Undo javítás:** a Visszavonás most a játékos utolsó
  lépése elé ugrik vissza (az engine válaszával együtt, ha az már
  megérkezett, vagy önmagában, ha az engine még gondolkodik), és
  biztonsági hálóval mindig az engine-t kéri lépésre, ha véletlenül
  az ő köre következne – a bot többé nem fagyhat ki visszavonáskor.
- **Piros támadás-nyilak:** hosszú nyomás (long-press) egy figurán a
  táblán be-/kikapcsolja az adott figura összes támadásának piros
  nyilát (pl. egy huszár fenyegetései). Hosszú nyomás üres mezőn,
  vagy a „Nyilak törlése” gomb minden piros nyilat töröl. A nyilak
  minden lépéskor/visszavonáskor/újrakezdéskor automatikusan
  törlődnek.
