import { sdk } from '../sdk'
import { rebuildCleanSubtitles, cleanSubtitles } from './cleanSubtitles'
import { connectApps } from './connectApps'
import { mediaStorage } from './mediaStorage'
import { setAdminPassword } from './setAdminPassword'
import { webhookAddresses } from './webhookAddresses'
import { wordList } from './wordList'

export const actions = sdk.Actions.of()
  .addAction(setAdminPassword)
  .addAction(mediaStorage)
  .addAction(connectApps)
  .addAction(wordList)
  .addAction(cleanSubtitles)
  .addAction(rebuildCleanSubtitles)
  .addAction(webhookAddresses)
