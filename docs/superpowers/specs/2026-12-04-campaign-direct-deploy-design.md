# Campaign direct deployment design

## Intent

Reduce time spent recognizing a populated campaign board. At the start of each GUI tool session, recall the full deployed team once and place the proposed Tatari by dragging each roster card into its target cell. Start Auto Battle after the team is placed. During Auto Battle, retain the current screen polling interval and do not inspect the deployed team between maps.

## Behavior

- The first deployment screen in a tool session triggers one recall-all action and a full direct deployment, even if the existing board looks correct.
- Remember the team that was successfully placed as its family and board coordinates, independent of stage number.
- After defeat, compare the current proposed team with that remembered team. If they match, restart Auto Battle without recall or board recognition, even though that same team just lost. If they differ, recall all and place the new team directly.
- If the roster cannot supply the exact requested tier, report the available tier and stop. Never start Auto Battle with an unconfirmed partial team.
- Keep the current battle screen polling and defeat retry limit.
- When the chapter map displays its yellow `Chiến Đấu` button, click it once and wait for the next screen using the existing poll interval.
- Preserve manual formation selection before a rebuild and leave the CLI campaign commands unchanged.

## Approach

The GUI owns the session state and decision to rebuild. A focused campaign deployment function handles recall-all, roster filtering, and direct drag. It reads the deployed count once after all drags, without scanning the board or confirming each drag. If the final count is wrong, it records the count, drag coordinates, card state, and cells whose pixels changed for diagnosis. Existing roster recognition and board grid geometry are reused.

The roster card cache loads once when the worker starts, keyed by AVD profile. On a cache miss, recognize the card family and exact tier, then save the visible card crop immediately. The crop includes the star area, so evolution or star changes invalidate the match and trigger recognition again.

## Limits

The recall-all control and roster-to-cell drag are game UI actions. Live AVD checks confirmed entry from the chapter map and three direct drags. The AVD roster contains Synthhog T2 but the stage recommendation requires Sonarbat T3, so the complete recommended team and battle entry could not be exercised on that device.
