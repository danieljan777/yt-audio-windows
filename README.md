# yt-audio dla Windows

**Domowa płytoteka z YouTube:** wklejasz link, dostajesz plik audio z okładką i tagami, a potem słuchasz go w oknie aplikacji.

*A Windows desktop app that saves audio from YouTube into a tagged music library and plays it. Polish UI.*

Inne wersje: [Linux](https://github.com/danieljan777/yt-audio) · [Android](https://github.com/danieljan777/yt-audio-android)

## Możliwości

- Pobieranie najlepszej dostępnej ścieżki audio, z okładką i tagami
- Playlisty: wybór utworów i odsłuch przed pobraniem
- Kolekcja z wyszukiwarką i odtwarzaczem
- Radio z podobnymi utworami, dobieranymi przez YouTube
- Własne okno, ikona w zasobniku i opcjonalny autostart
- Wybór folderu na muzykę
- Cotygodniowa aktualizacja `yt-dlp`

## Instalacja

Wymagany jest 64-bitowy Windows. Instalator nie potrzebuje uprawnień administratora i zawiera Pythona, ffmpeg oraz deno.

Instalator powstaje ze źródeł:

1. Zainstaluj [Git](https://git-scm.com/), [Python 3.13](https://www.python.org/downloads/) z launcherem `py` oraz Inno Setup:

   ```powershell
   winget install --exact --id JRSoftware.InnoSetup --version 6.7.3
   ```

2. Pobierz projekt i zbuduj instalator (potrzebny internet):

   ```powershell
   git clone https://github.com/danieljan777/yt-audio-windows.git
   cd yt-audio-windows
   powershell -ExecutionPolicy Bypass -File installer\build.ps1
   ```

3. Uruchom plik `yt-audio-setup-*.exe` z folderu `dist`.

Instalator nie jest podpisany cyfrowo, więc Windows może pokazać ostrzeżenie SmartScreen.

## Konto YouTube i Firefox

Aplikacja korzysta z ciasteczek przeglądarki **Firefox**, żeby mieć dostęp do Twoich playlist i polubionych. Przy zwykłym uruchomieniu:

- jeśli Firefoxa nie ma, **aplikacja instaluje go przez `winget`**,
- jeśli nie jesteś w nim zalogowany do YouTube, otwiera stronę logowania.

Pobrania odbywają się wtedy w imieniu Twojego konta. YouTube może ograniczyć konto, z którego pobiera się dużo.

W Windows obsługiwany jest tylko Firefox. Aplikacja nie ma przełącznika, który wyłącza korzystanie z konta.

## Gdzie są dane

| Co | Gdzie |
|---|---|
| Muzyka | systemowy folder „Muzyka” lub folder wybrany w ustawieniach |
| Ustawienia, kolejka, logi | `%LOCALAPPDATA%\yt-audio` |

Aplikacja nasłuchuje tylko na tym komputerze (`127.0.0.1:8765`). Odinstalowanie nie usuwa muzyki ani danych.

## Dla programistów

```powershell
py -3.13 -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python tray.py
.venv\Scripts\pytest
```

Uruchomienie ze źródeł wymaga `ffmpeg` oraz `deno` lub `node` w `PATH`.

## Zastrzeżenie

Projekt do użytku osobistego. Pobieraj tylko treści, do których masz prawo. Pobieranie z YouTube może naruszać jego regulamin; odpowiedzialność za sposób użycia spoczywa na użytkowniku. Projekt nie jest powiązany z YouTube ani Google.

## Licencja

Kod: [MIT](LICENSE). Krój Bricolage Grotesque: [SIL Open Font License](static/fonts/OFL.txt). Instalator zawiera programy na własnych licencjach, m.in. ffmpeg (GPL) i deno (MIT); ich teksty trafiają do folderu `licenses`.
