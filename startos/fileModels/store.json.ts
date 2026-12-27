import { FileHelper, z } from '@start9labs/start-sdk'
import { sdk } from '../sdk'

export const mediaSource = z.enum(['filebrowser', 'nextexplorer'])
export const connectedApp = z.enum(['radarr', 'sonarr', 'bazarr'])
export const censorStyle = z.enum(['length', 'asterisks', 'muted'])

const shape = z.looseObject({
  // Vulgarr's own hash format; the password itself is never stored.
  adminPasswordHash: z.string().nullable().catch(null),
  webhookToken: z.string().nullable().catch(null),
  mediaSources: z.array(mediaSource).catch([]),
  connectedApps: z.array(connectedApp).catch([]),
  // Missing on installs from before clean subtitles; default on.
  cleanSubsEnabled: z.boolean().catch(true),
  cleanSubsTitle: z.string().nullable().catch(null),
  cleanSubsLanguage: z.string().nullable().catch(null),
  cleanSubsCensorStyle: censorStyle.catch('length'),
  jellyfinUrl: z.string().nullable().catch(null),
  jellyfinApiKey: z.string().nullable().catch(null),
})

export const storeJson = FileHelper.json(
  { base: sdk.volumes.startos, subpath: '/store.json' },
  shape,
)

export type StoreType = z.infer<typeof shape>
