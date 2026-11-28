# Security

## Your credentials

This tool runs entirely on your computer and talks only to Google's APIs. It uses two
files that you must keep private. They are in the credentials folder (`%APPDATA%\yt-playlist-manager`
on Windows, `~/.config/yt-playlist-manager` on macOS and Linux; `yt-playlist-manager --help`
shows it):

| File | What it is |
| --- | --- |
| `client_secret.json` | The OAuth client of your Google Cloud project. |
| `youtube-token.json` | Your saved sign-in. It gives **full read/write access to your YouTube account** (scope `https://www.googleapis.com/auth/youtube`). On macOS and Linux it is saved readable only by you. |

In a clone, both names are in `.gitignore`. Do not commit, upload or share them.

### If they leak

1. Revoke the app's access at <https://myaccount.google.com/permissions>.
2. Delete (or reset the secret of) the OAuth client under
   *APIs & Services → Credentials* in the [Google Cloud Console](https://console.cloud.google.com/apis/credentials).
3. Delete `youtube-token.json`, create a new OAuth client, and sign in again.

If you committed them by accident, deleting them in a later commit is not enough, because
they stay in the git history. Revoke them as described above.

## Reporting a vulnerability

Please do **not** open a public issue for a security problem. Use GitHub's
[private vulnerability reporting](../../security/advisories/new) for this repository instead.
You will get an answer as soon as possible.
