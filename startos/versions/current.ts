import { IMPOSSIBLE, VersionInfo } from '@start9labs/start-sdk'

export const current = VersionInfo.of({
  version: '2.8.1:3',
  releaseNotes: {
    en_US:
      'After Vulgarr adds a Clean audio track, a matching censored subtitle file is written next to the movie or episode. Existing titles can be filled in with Backfill Clean Subtitles.\n\nMP4 movies with chapters can be processed, and a Clean track can be made from 8-channel audio layouts the AAC encoder used to reject. The original audio track is still copied unchanged.\n\n[Vulgarr 2.8.1 release notes](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)',
    es_ES:
      'Cuando Vulgarr añade una pista de audio Clean, se escribe junto a la película o el episodio un archivo de subtítulos censurado. Los títulos existentes se pueden completar con Rellenar subtítulos Clean.\n\nSe pueden procesar películas MP4 con capítulos, y se puede crear una pista Clean a partir de disposiciones de audio de 8 canales que el codificador AAC rechazaba. La pista de audio original se sigue copiando sin cambios.\n\n[Notas de la versión de Vulgarr 2.8.1](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)',
    de_DE:
      'Nachdem Vulgarr eine Clean-Tonspur hinzufügt, wird neben dem Film oder der Folge eine passende zensierte Untertiteldatei geschrieben. Vorhandene Titel lassen sich mit Clean-Untertitel nachziehen ergänzen.\n\nMP4-Filme mit Kapiteln können verarbeitet werden, und eine Clean-Spur kann aus 8-Kanal-Audio-Layouts erzeugt werden, die der AAC-Encoder bisher abgelehnt hat. Die Originaltonspur wird weiterhin unverändert kopiert.\n\n[Versionshinweise zu Vulgarr 2.8.1](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)',
    pl_PL:
      'Gdy Vulgarr doda ścieżkę dźwiękową Clean, obok filmu lub odcinka zapisywany jest ocenzurowany plik napisów. Istniejące tytuły można uzupełnić przez Uzupełnij napisy Clean.\n\nMożna przetwarzać filmy MP4 z rozdziałami i utworzyć ścieżkę Clean z układów dźwięku 8-kanałowego, które koder AAC wcześniej odrzucał. Oryginalna ścieżka dźwiękowa nadal jest kopiowana bez zmian.\n\n[Informacje o wydaniu Vulgarr 2.8.1](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)',
    fr_FR:
      'Après que Vulgarr a ajouté une piste audio Clean, un fichier de sous-titres censuré correspondant est écrit à côté du film ou de l’épisode. Les titres existants peuvent être complétés avec Compléter les sous-titres Clean.\n\nLes films MP4 avec chapitres peuvent être traités, et une piste Clean peut être créée à partir de dispositions audio 8 canaux que l’encodeur AAC refusait. La piste audio d’origine est toujours copiée sans modification.\n\n[Notes de version de Vulgarr 2.8.1](https://github.com/dpresti/vulgarr/releases/tag/v2.8.1)',
  },
  migrations: {
    up: async ({ effects }) => {},
    down: IMPOSSIBLE,
  },
})
