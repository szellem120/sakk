# Sakk Chess Assistant

A chess assistant application with Flutter (mobile), PWA (web), and desktop (Python/Local AI) components.

## Projects

### Flutter Mobile App (`sakk_flutter/`)
- **Platforms:** iOS and Android
- **Engine:** Stockfish (Android native binary), fallback Dart negamax engine
- **Features:**
  - Assistant mode: Stockfish recommendation after every move (green tiles)
  - Creative mode: Free piece movement, next player selector, piece placement panel
  - Practice mode: Play against Stockfish with adjustable difficulty (0-20, ~400-2400 Elo)
  - Green move suggestion toggle
  - Interactive coach chat
  - Fully offline: no network calls; engine runs locally

### Web PWA (`sakk_mobile/`)
- Standalone web version, independent from Flutter project
- Basic chess functionality

### Desktop (`local_ai/`)
- Local AI backend with Ollama integration
- Multiple model tiers (weak/medium/strong)
- Chat rooms, knowledge base, image/video generation

## Installation

### Flutter
```bash
# Generate platform files
flutter create . --project-name chess_assistant

# Download Stockfish Android binary (optional)
powershell -ExecutionPolicy Bypass -File tools/fetch_stockfish_android.ps1

# Run on device/emulator
flutter run

# Release build
flutter build apk --release
flutter build appbundle --release
```

### Desktop (Local AI)
```bash
# Start the Local AI desktop application
pythonw desktop_app.py
# Or use start.ps1
```

## Structure

- `sakk_flutter/` - Flutter chess assistant (mobile)
- `sakk_mobile/` - Web PWA version
- `sakkprogram.py` - Desktop Python chess program
- `local_ai/` - Local AI desktop application with Ollama, models, and backend

## License

MIT