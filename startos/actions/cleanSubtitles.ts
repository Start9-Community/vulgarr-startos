import { censorStyle, storeJson } from '../fileModels/store.json'
import { i18n } from '../i18n'
import { sdk } from '../sdk'
import { dataMounts } from '../utils'

const { InputSpec, Value } = sdk

const inputSpec = InputSpec.of({
  cleanSubsEnabled: Value.toggle({
    name: i18n('Generate Clean Subtitles'),
    description: i18n(
      'When Vulgarr finishes a Clean audio track, write a matching censored .srt next to the movie or episode.',
    ),
    default: true,
  }),
  cleanSubsTitle: Value.text({
    name: i18n('Filename Title'),
    description: i18n(
      'Leave blank to use Vulgarr’s Clean track title. The sidecar is named <video>.<title>.<language>.srt.',
    ),
    required: false,
    default: null,
  }),
  cleanSubsLanguage: Value.text({
    name: i18n('Filename Language'),
    description: i18n(
      'Leave blank to use Vulgarr’s Clean track language tag, usually vol.',
    ),
    required: false,
    default: null,
  }),
  cleanSubsCensorStyle: Value.select({
    name: i18n('Censoring Style'),
    description: i18n(
      'How matched words appear in the Clean subtitle. Timing and line breaks stay the same.',
    ),
    values: {
      length: i18n('Asterisks matching each letter'),
      asterisks: i18n('Replace each match with ****'),
      muted: i18n('Replace each match with [muted]'),
    } satisfies Record<(typeof censorStyle.options)[number], string>,
    default: 'length',
  }),
  jellyfinUrl: Value.text({
    name: i18n('Jellyfin Address'),
    description: i18n(
      'Optional. After a Clean subtitle is written, ask this Jellyfin server to refresh its library. Leave blank to skip.',
    ),
    required: false,
    default: null,
  }),
  jellyfinApiKey: Value.text({
    name: i18n('Jellyfin API Key'),
    description: i18n(
      'Optional. Needed only when a Jellyfin address is set. Create a key in Jellyfin’s dashboard.',
    ),
    required: false,
    default: null,
    masked: true,
  }),
})

export const cleanSubtitles = sdk.Action.withInput(
  'clean-subtitles',

  async () => ({
    name: i18n('Clean Subtitles'),
    description: i18n(
      'Choose whether Vulgarr also writes a censored subtitle file after it adds a Clean audio track, and how those files are named.',
    ),
    warning: i18n(
      'Saving restarts Vulgarr, which interrupts anything being processed.',
    ),
    allowedStatuses: 'any',
    group: null,
    visibility: 'enabled',
  }),

  inputSpec,

  async () => {
    const store = await storeJson.read().once()
    return {
      cleanSubsEnabled: store?.cleanSubsEnabled ?? true,
      cleanSubsTitle: store?.cleanSubsTitle ?? null,
      cleanSubsLanguage: store?.cleanSubsLanguage ?? null,
      cleanSubsCensorStyle: store?.cleanSubsCensorStyle ?? 'length',
      jellyfinUrl: store?.jellyfinUrl ?? null,
      jellyfinApiKey: store?.jellyfinApiKey ?? null,
    }
  },

  async ({ effects, input }) => {
    await storeJson.merge(effects, {
      cleanSubsEnabled: input.cleanSubsEnabled,
      cleanSubsTitle: input.cleanSubsTitle,
      cleanSubsLanguage: input.cleanSubsLanguage,
      cleanSubsCensorStyle: input.cleanSubsCensorStyle,
      jellyfinUrl: input.jellyfinUrl,
      jellyfinApiKey: input.jellyfinApiKey,
    })
  },
)

export const backfillCleanSubtitles = sdk.Action.withoutInput(
  'backfill-clean-subtitles',

  async () => ({
    name: i18n('Backfill Clean Subtitles'),
    description: i18n(
      'Write Clean subtitle files for titles that already have a Clean audio track. Existing sidecar files are replaced.',
    ),
    warning: i18n(
      'This rewrites every Clean subtitle sidecar, including ones you edited by hand.',
    ),
    allowedStatuses: 'only-running',
    group: null,
    visibility: 'enabled',
  }),

  async ({ effects }) => {
    const enabled =
      (await storeJson.read((s) => s.cleanSubsEnabled).once()) ?? true
    if (!enabled)
      throw new Error(
        i18n('Turn on Generate Clean Subtitles before backfilling.'),
      )
    await sdk.SubContainer.withTemp(
      effects,
      { imageId: 'vulgarr' },
      dataMounts(),
      'clean-subs-backfill',
      async (sub) => {
        await sub.execFail(
          [
            'python',
            '-c',
            'from pathlib import Path; p=Path("/data/clean_subs"); p.mkdir(parents=True, exist_ok=True); (p/"backfill").write_text("1")',
          ],
          {
            user: '1000:1000',
            env: { PUID: '1000', PGID: '1000', TZ: 'Etc/UTC' },
          },
        )
      },
    )
    return {
      version: '1',
      title: i18n('Backfill Requested'),
      message: i18n(
        'Vulgarr will write Clean subtitle files for titles that already have a Clean track. Scan the library in your player afterwards if the new files do not appear.',
      ),
      result: null,
    }
  },
)
