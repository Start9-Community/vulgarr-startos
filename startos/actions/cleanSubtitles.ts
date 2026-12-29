import { censorStyle, storeJson } from '../fileModels/store.json'
import { i18n } from '../i18n'
import { sdk } from '../sdk'
import { dataMounts } from '../utils'

const { InputSpec, Value } = sdk

const inputSpec = InputSpec.of({
  cleanSubsEnabled: Value.toggle({
    name: i18n('Write Clean Subtitles'),
    description: i18n(
      'After Vulgarr adds a Clean audio track, write a censored subtitle file next to the movie or episode.',
    ),
    default: true,
  }),
  cleanSubsCensorStyle: Value.select({
    name: i18n('Censoring Style'),
    description: i18n('What replaces each word on your list.'),
    values: {
      length: i18n('One asterisk per letter'),
      asterisks: '****',
      muted: '[muted]',
    } satisfies Record<(typeof censorStyle.options)[number], string>,
    default: 'length',
  }),
})

export const cleanSubtitles = sdk.Action.withInput(
  'clean-subtitles',

  async () => ({
    name: i18n('Clean Subtitles'),
    description: i18n(
      'Choose whether Vulgarr also writes a censored subtitle file for each Clean audio track, and how it hides the words.',
    ),
    warning: i18n(
      'Saving restarts Vulgarr, which interrupts anything being processed.',
    ),
    allowedStatuses: 'any',
    group: null,
    visibility: 'enabled',
  }),

  inputSpec,

  async () =>
    storeJson
      .read(({ cleanSubsEnabled, cleanSubsCensorStyle }) => ({
        cleanSubsEnabled,
        cleanSubsCensorStyle,
      }))
      .once(),

  async ({ effects, input }) => storeJson.merge(effects, input),
)

export const rebuildCleanSubtitles = sdk.Action.withoutInput(
  'rebuild-clean-subtitles',

  async ({ effects }) => ({
    name: i18n('Rebuild Clean Subtitles'),
    description: i18n(
      'Write the Clean subtitle file again for every title that has a Clean audio track, using the current word list.',
    ),
    warning: i18n(
      'Replaces every Clean subtitle file, including any you edited by hand.',
    ),
    allowedStatuses: 'only-running',
    group: null,
    visibility: (await storeJson.read((s) => s.cleanSubsEnabled).const(effects))
      ? 'enabled'
      : { disabled: i18n('Turn on Write Clean Subtitles first.') },
  }),

  async ({ effects }) => {
    await sdk.SubContainer.withTemp(
      effects,
      { imageId: 'vulgarr' },
      dataMounts(),
      'rebuild-clean-subtitles',
      (sub) =>
        sub.execFail(
          [
            'sh',
            '-c',
            'mkdir -p /data/clean_subs && touch /data/clean_subs/rebuild',
          ],
          { user: '1000:1000' },
        ),
    )
    return {
      version: '1',
      title: i18n('Rebuilding Clean Subtitles'),
      message: i18n(
        'Vulgarr is writing the files now. If they do not appear in your player, scan its library.',
      ),
      result: null,
    }
  },
)
