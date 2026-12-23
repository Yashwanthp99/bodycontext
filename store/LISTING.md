# BodyContext: Play Store listing and form answers

The files in this folder go into the Play Console listing:
- `icon-512.png`: the app icon (512×512).
- `feature-1024x500.png`: the feature graphic.
- `screenshots/`: seven 1080×1920 phone screenshots, taken with sample data.

## Store listing

**App name** (30 characters max): BodyContext

**Short description** (80 characters max):
Log food fast with AI and see it next to your Fitbit activity and body trends.

**Full description:**

BodyContext puts what you eat next to what your body is doing.

LOG FOOD IN SECONDS
• Type it, say it, or photograph the nutrition label. AI estimates the calories and macros, and you check them before saving.
• For home cooking, list what went into the batch and how much you ate. You get the full recipe maths.
• Quick Add learns the foods you eat most often, so the meals you repeat take a single tap.
• You can edit, move or delete any entry, and undo it if you change your mind.

SEE YOUR DAY AT A GLANCE
• Calorie and protein meters show your target range. They turn green when you're on track and red when you've gone over.
• The Summary tab breaks your day down by meal: a calorie ring, meal-by-meal strips for every macro, and steps, calories burned and sleep.

TRENDS THAT MEAN SOMETHING
• Calories eaten vs. calories burned, protein and steps, from 7 days up to your whole history.
• A consistency calendar shows which days you hit your targets.
• Body composition tracks weight, waist and body fat, and estimates lean and fat mass from your smart scale or your own entries.

ASK ABOUT YOUR DATA
• Chat answers questions such as "How was my protein this week?" using your own numbers.

WORKS WITH FITBIT
• You can connect your Fitbit data through Google Health. It's read-only and optional, and you can disconnect it any time.

PRIVATE BY DESIGN
• Your log belongs to your account alone. Export it to CSV or delete your account and all data from inside the app.
• Calorie, burn and body-composition numbers are estimates, not medical advice.

**Category:** Health & Fitness
**Contact email:** bodycontext.support@gmail.com
**Privacy policy URL:** https://bodycontext-api-887933246255.us-west1.run.app/privacy
**Account deletion URL:** https://bodycontext-api-887933246255.us-west1.run.app/delete-account

## App content forms

**Ads:** No ads.

**App access:** sign-in with Google is required.
- Reviewers need a test Google account added as a test user on the OAuth consent screen, while it's in Testing. Alternatively, publish the consent screen.
- Instructions to give reviewers: "Sign in with Google. Fitbit is optional (Settings → gear icon)."

**Content rating:** fill in the questionnaire as a "Health & Fitness / utility" app. It has no violence, sexual content, gambling or user-to-user communication. The AI chat only discusses the user's own data.

**Target audience:** 18+. The app is not designed for children.

**Health apps declaration:** the app's features are nutrition and diet tracking, activity and fitness tracking, and weight and body measurements. It is not a medical device.

**Data safety:**

| Data type | Collected | Shared | Purpose | Notes |
|---|---|---|---|---|
| Email address | Yes | No | Account management | Taken from Google sign-in |
| Health info (food log, weight, waist, body fat) | Yes | No | App functionality | Stored in the app's cloud database |
| Fitness info (steps, calories burned, sleep) | Yes | No | App functionality | Read from Google Health if the user connects it |
| Photos | Yes, processed ephemerally | No | App functionality | Label photos are sent for one AI estimate and not stored |
| App interactions / diagnostics | No | | | No analytics SDKs |

- **OpenAI** processes text, photos and summaries as a service provider. Under Play's definitions that doesn't count as "sharing". It is not stored (`store: false`) and is not used for training.
- **Encrypted in transit:** yes (HTTPS). The Fitbit refresh token is also encrypted at rest.
- **Users can request deletion:** yes, in the app (Settings → Delete account) and at the deletion URL.

## Release path (new personal developer account)

1. **Internal testing:** up to 100 testers, available within minutes. Use it to check the Play-signed build.
2. **Closed testing:** at least 12 testers opted in for 14 consecutive days. Google requires this before production on new personal accounts.
3. **Production:** apply in Play Console after the closed test.

## Google sign-in and Google Health

- **Android OAuth clients:** add one for the upload key's SHA-1 and one for each Play App Signing SHA-1 (Protected with Play → Play Store protection → Play app signing).
  - Play-installed builds were actually signed with a third certificate, `53:BE:E9:4D:B8:D1:33:17:49:87:45:0C:C8:44:02:25:D6:BF:E8:9F`, that the console didn't show. If sign-in silently does nothing, pull the installed APK (`adb shell pm path app.bodycontext`, then `adb pull`) and run `apksigner verify --print-certs` to get the real SHA-1.
- **OAuth consent screen:**
  - **In "Testing":** only the listed test users (up to 100) can sign in. That's fine for internal and closed testing, but every tester's Google account must be added.
  - **For production:** publish the consent screen. The Google Health scopes need Google's OAuth verification, which may include a security assessment, so start it early because it can take weeks.
