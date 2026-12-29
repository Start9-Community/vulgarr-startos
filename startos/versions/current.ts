import { IMPOSSIBLE, VersionInfo } from '@start9labs/start-sdk'

export const current = VersionInfo.of({
  version: '2.8.1:4',
  releaseNotes: {
    en_US: `- The original of each file the audio filter changes is now kept for the full number of days set in Vulgarr. Originals of older files used to be deleted within the hour.
- Jellyfin is now chosen in Connect Apps. If you had entered its address and API key under Clean Subtitles, choose it there again.
- The web interface no longer loads anything from other websites, and works without internet access.
- The video filter can process MP4 files with chapters.
- Clean subtitle files always use the track title and language set in Vulgarr.

[Vulgarr 2.8.1 release notes](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)`,
    es_ES: `- El original de cada archivo que modifica el filtro de audio se conserva ahora todos los días configurados en Vulgarr. Los originales de archivos antiguos se eliminaban en menos de una hora.
- Jellyfin se elige ahora en Conectar aplicaciones. Si había introducido su dirección y su clave API en Subtítulos Clean, selecciónelo de nuevo allí.
- La interfaz web ya no carga nada de otros sitios web y funciona sin acceso a internet.
- El filtro de vídeo puede procesar archivos MP4 con capítulos.
- Los archivos de subtítulos Clean usan siempre el título y el idioma de pista configurados en Vulgarr.

[Notas de la versión de Vulgarr 2.8.1](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)`,
    de_DE: `- Das Original jeder Datei, die der Audiofilter ändert, bleibt jetzt so viele Tage erhalten, wie in Vulgarr eingestellt ist. Originale älterer Dateien wurden bisher binnen einer Stunde gelöscht.
- Jellyfin wird jetzt unter Apps verbinden ausgewählt. Hatten Sie Adresse und API-Schlüssel unter Clean-Untertitel eingetragen, wählen Sie es dort erneut aus.
- Die Weboberfläche lädt nichts mehr von anderen Websites und funktioniert ohne Internetzugang.
- Der Videofilter kann MP4-Dateien mit Kapiteln verarbeiten.
- Clean-Untertiteldateien verwenden immer den in Vulgarr eingestellten Spurtitel und die dort eingestellte Sprache.

[Versionshinweise zu Vulgarr 2.8.1](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)`,
    pl_PL: `- Oryginał każdego pliku zmienionego przez filtr dźwięku jest teraz przechowywany przez pełną liczbę dni ustawioną w Vulgarr. Oryginały starszych plików były dotąd usuwane w ciągu godziny.
- Jellyfin wybiera się teraz w Połącz aplikacje. Jeśli jego adres i klucz API były wpisane w Napisy Clean, wybierz go tam ponownie.
- Interfejs WWW nie wczytuje już niczego z innych stron i działa bez dostępu do internetu.
- Filtr obrazu może przetwarzać pliki MP4 z rozdziałami.
- Pliki napisów Clean zawsze używają tytułu i języka ścieżki ustawionych w Vulgarr.

[Informacje o wydaniu Vulgarr 2.8.1](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)`,
    fr_FR: `- L’original de chaque fichier modifié par le filtre audio est désormais conservé pendant tout le nombre de jours réglé dans Vulgarr. Les originaux de fichiers anciens étaient supprimés dans l’heure.
- Jellyfin se choisit désormais dans Connecter les applications. Si vous aviez saisi son adresse et sa clé API dans Sous-titres Clean, sélectionnez-le à nouveau à cet endroit.
- L’interface web ne charge plus rien depuis d’autres sites et fonctionne sans accès à internet.
- Le filtre vidéo peut traiter les fichiers MP4 avec chapitres.
- Les fichiers de sous-titres Clean utilisent toujours le titre et la langue de piste réglés dans Vulgarr.

[Notes de version de Vulgarr 2.8.1](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)`,
  },
  migrations: {
    up: async ({ effects }) => {},
    down: IMPOSSIBLE,
  },
})
