import { connectedApp, storeJson } from '../fileModels/store.json'
import { i18n } from '../i18n'
import { sdk } from '../sdk'

const { InputSpec, Value } = sdk

const inputSpec = InputSpec.of({
  connectedApps: Value.multiselect({
    name: i18n('Apps'),
    description: i18n(
      '- Radarr: where Vulgarr finds your movies\n- Sonarr: where it finds your TV episodes\n- Bazarr: optional, fetches missing subtitles. Copy its API key into Vulgarr’s settings yourself.\n- Jellyfin: optional, rescans its library when Vulgarr writes a Clean subtitle file',
    ),
    values: {
      radarr: 'Radarr',
      sonarr: 'Sonarr',
      bazarr: 'Bazarr',
      jellyfin: 'Jellyfin',
    } satisfies Record<(typeof connectedApp.options)[number], string>,
    default: ['radarr'],
  }),
})

export const connectApps = sdk.Action.withInput(
  'connect-apps',

  async () => ({
    name: i18n('Connect Apps'),
    description: i18n(
      'Choose which apps on this server Vulgarr works with. Their addresses and API keys are filled in and kept up to date for you, except Bazarr’s key. Changing the selection restarts Vulgarr, which interrupts anything being processed.',
    ),
    warning: null,
    allowedStatuses: 'any',
    group: null,
    visibility: 'enabled',
  }),

  inputSpec,

  async () => {
    const connectedApps = await storeJson.read((s) => s.connectedApps).once()
    return connectedApps?.length ? { connectedApps } : null
  },

  async ({ effects, input: { connectedApps } }) =>
    storeJson.merge(effects, { connectedApps }),
)
